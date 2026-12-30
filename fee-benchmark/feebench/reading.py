"""Local document reading (CLI-US-028 to CLI-US-031).

PDF, Word, Excel, and OCR all run on this server. Nothing here calls an outside
service, and document text is never written to the application log.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import olefile
import pdfplumber
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from PIL import Image, ImageOps
from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError

from .olecompound import OleCompound

W_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
NS_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ReadFailure(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class PageRead:
    def __init__(self, page_number: int, body: str, page_kind: str, cells=None,
                 ocr_applied: bool = False, ocr_confidence=None, low_quality: bool = False,
                 rotation: int = 0):
        self.page_number = page_number
        self.body = body
        self.page_kind = page_kind
        self.cells = cells
        self.ocr_applied = ocr_applied
        self.ocr_confidence = ocr_confidence
        self.low_quality = low_quality
        self.rotation = rotation


class ReadResult:
    def __init__(self):
        self.pages: list[PageRead] = []
        self.tables: list[list[list[str]]] = []
        self.sheets: list[dict] = []
        self.hidden_notes: list[str] = []
        self.contains_tracked_changes = False
        self.pdf_copy: bytes | None = None
        self.ocr_chars = 0
        self.blocks: list[dict] = []
        self.deleted_snippets: list[str] = []


class DocumentReader:
    MIN_TEXT = 25
    OCR_FILE_MIN = 100
    LOW_QUALITY = 70

    @staticmethod
    def read(path: Path, original_name: str) -> ReadResult:
        ext = Path(original_name).suffix.lower()
        if ext == ".pdf":
            return DocumentReader._read_pdf(path)
        if ext == ".docx":
            return DocumentReader._read_word(path, legacy=False)
        if ext == ".doc":
            return DocumentReader._read_word(path, legacy=True)
        if ext == ".xlsx":
            return DocumentReader._read_xlsx(path)
        raise ReadFailure("Corrupt file")

    @staticmethod
    def _read_pdf(path: Path) -> ReadResult:
        DocumentReader._pdf_password_or_corrupt(path)
        result = ReadResult()
        try:
            with pdfplumber.open(path) as pdf:
                if not pdf.pages:
                    raise ReadFailure("Corrupt file")
                for index, page in enumerate(pdf.pages, start=1):
                    body = page.extract_text() or ""
                    cells = DocumentReader._pdf_cells(page)
                    kind = "Has text" if DocumentReader._text_len(body) >= DocumentReader.MIN_TEXT else "Needs OCR"
                    result.pages.append(PageRead(index, body, kind, cells=cells))
        except ReadFailure:
            raise
        except Exception as exc:
            raise ReadFailure("Corrupt file") from exc
        DocumentReader._ocr_needed_pages(path, result)
        return result

    @staticmethod
    def _pdf_password_or_corrupt(path: Path) -> None:
        try:
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                try:
                    opened = reader.decrypt("")
                except Exception as exc:
                    raise ReadFailure("Password protected") from exc
                if opened == 0:
                    raise ReadFailure("Password protected")
            _ = len(reader.pages)
        except ReadFailure:
            raise
        except FileNotDecryptedError as exc:
            raise ReadFailure("Password protected") from exc
        except (PdfReadError, Exception) as exc:
            message = str(exc).lower()
            if "password" in message or "encrypt" in message:
                raise ReadFailure("Password protected") from exc
            raise ReadFailure("Corrupt file") from exc

    @staticmethod
    def _pdf_tables(path: Path) -> list:
        tables = []
        try:
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    for table in page.extract_tables() or []:
                        tables.append([["" if cell is None else str(cell) for cell in row] for row in table])
        except Exception:
            return []
        return tables

    @staticmethod
    def _pdf_cells(page) -> list | None:
        try:
            tables = page.extract_tables() or []
        except Exception:
            return None
        if not tables:
            return None
        return tables

    @staticmethod
    def _ocr_needed_pages(path: Path, result: ReadResult) -> None:
        needed = [page for page in result.pages if page.page_kind == "Needs OCR"]
        if not needed:
            return
        images = DocumentReader._render_pages(path, [page.page_number for page in needed])
        ocr_chars = 0
        any_ocr = False
        for page in needed:
            image = images.get(page.page_number)
            if image is None:
                continue
            text, confidence, rotation, low_quality, raw_len = OcrEngine.read_image(image)
            page.body = text
            page.ocr_applied = True
            page.ocr_confidence = confidence
            page.rotation = rotation
            page.low_quality = bool(low_quality) or (confidence is not None and confidence < DocumentReader.LOW_QUALITY)
            # The empty-file rule counts what OCR produced, before unreliable
            # handwritten words are dropped from the saved page text.
            ocr_chars += raw_len
            any_ocr = True
        result.ocr_chars = ocr_chars
        if any_ocr and all(page.ocr_applied or page.page_kind == "Has text" for page in result.pages):
            whole = result.ocr_chars
            if whole < DocumentReader.OCR_FILE_MIN and all(page.page_kind == "Needs OCR" for page in result.pages):
                raise ReadFailure("No text found after OCR")

    @staticmethod
    def _render_pages(path: Path, numbers: list[int]) -> dict:
        from pdf2image import convert_from_path

        rendered = {}
        for number in numbers:
            try:
                images = convert_from_path(str(path), first_page=number, last_page=number, dpi=200)
            except Exception as exc:
                raise ReadFailure("Corrupt file") from exc
            if images:
                rendered[number] = images[0]
        return rendered

    @staticmethod
    def _read_word(path: Path, legacy: bool) -> ReadResult:
        if DocumentReader._office_password(path):
            raise ReadFailure("Password protected")
        work = path
        tmpdir = None
        try:
            if legacy:
                tmpdir = Path(tempfile.mkdtemp(prefix="cli-doc-"))
                converted = OfficeConvert.to_docx(path, tmpdir)
                if converted is None:
                    raise ReadFailure("Corrupt file")
                work = converted
            if DocumentReader._office_password(work):
                raise ReadFailure("Password protected")
            result = DocumentReader._parse_docx(work)
            pdf_dir = Path(tempfile.mkdtemp(prefix="cli-pdf-"))
            try:
                pdf_path = OfficeConvert.to_pdf(path if not legacy else work, pdf_dir)
                if pdf_path is None or not pdf_path.exists():
                    # Convert the original bytes when possible.
                    pdf_path = OfficeConvert.to_pdf(path, pdf_dir)
                if pdf_path is None or not pdf_path.exists():
                    raise ReadFailure("Corrupt file")
                result.pdf_copy = pdf_path.read_bytes()
                pdf_pages = DocumentReader._read_pdf(pdf_path)
                # Page numbers come from the PDF copy. Each saved page keeps only that
                # page's accepted Word text, so deleted tracked changes never come back
                # from the PDF and later pages are not repeated on page 1.
                result.pages = DocumentReader._word_pages(result.blocks, pdf_pages.pages)
                result.tables = result.tables or DocumentReader._pdf_tables(pdf_path)
                if not result.pages:
                    raise ReadFailure("Corrupt file")
            finally:
                shutil.rmtree(pdf_dir, ignore_errors=True)
            return result
        except ReadFailure:
            raise
        except Exception as exc:
            raise ReadFailure("Corrupt file") from exc
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)

    @staticmethod
    def _parse_docx(path: Path) -> ReadResult:
        result = ReadResult()
        try:
            with zipfile.ZipFile(path) as archive:
                xml = archive.read("word/document.xml")
        except Exception as exc:
            raise ReadFailure("Corrupt file") from exc
        try:
            root = ET.fromstring(xml)
        except ET.ParseError as exc:
            raise ReadFailure("Corrupt file") from exc
        body = root.find("w:body", W_NS)
        if body is None:
            raise ReadFailure("Corrupt file")
        blocks, tracked = DocumentReader._docx_blocks(body)
        tables = [block["table"] for block in blocks if block.get("table")]
        result.blocks = blocks
        result.tables = tables
        result.contains_tracked_changes = tracked or DocumentReader._xml_has_tracked(root)
        fallback = "\n".join(block["text"] for block in blocks if block.get("text"))
        result.pages = [PageRead(1, fallback, "Has text" if DocumentReader._text_len(fallback) >= 25 else "Needs OCR")]
        return result

    @staticmethod
    def _docx_blocks(body) -> tuple[list[dict], bool]:
        blocks = []
        tracked = False
        page_break_before = False
        for child in list(body):
            if child.tag == f"{NS_W}p":
                if child.find("w:pPr/w:pageBreakBefore", W_NS) is not None:
                    page_break_before = True
                pieces, saw, breaks = DocumentReader._paragraph_pieces(child)
                tracked = tracked or saw
                for index, piece in enumerate(pieces):
                    if piece:
                        blocks.append({"text": piece, "table": None,
                                       "break_before": page_break_before or (index > 0) or breaks[index]})
                        page_break_before = False
                    elif breaks[index] or page_break_before:
                        page_break_before = True
            elif child.tag == f"{NS_W}tbl":
                grid, saw = DocumentReader._table_grid(child)
                tracked = tracked or saw
                text = "\n".join(" ".join(cell for cell in row if cell) for row in grid)
                blocks.append({"text": text, "table": grid, "break_before": page_break_before})
                page_break_before = False
        return blocks, tracked

    @staticmethod
    def _paragraph_pieces(node) -> tuple[list[str], bool, list[bool]]:
        """Accepted paragraph text, split where the paragraph starts a new page."""
        pieces = [""]
        breaks = [False]
        tracked = False
        for child in node:
            if child.tag in (f"{NS_W}del", f"{NS_W}moveFrom"):
                tracked = True
                continue
            if child.tag in (f"{NS_W}ins", f"{NS_W}moveTo"):
                tracked = True
            if child.tag in (f"{NS_W}r", f"{NS_W}ins", f"{NS_W}moveTo", f"{NS_W}hyperlink"):
                text, saw, page_break = DocumentReader._run_pieces(child)
                tracked = tracked or saw
                if page_break and pieces[-1]:
                    pieces.append("")
                    breaks.append(True)
                pieces[-1] += text
                if page_break:
                    pieces.append("")
                    breaks.append(True)
        cleaned = []
        cleaned_breaks = []
        for piece, brk in zip(pieces, breaks):
            text = piece.strip()
            if text or brk:
                cleaned.append(text)
                cleaned_breaks.append(brk)
        if not cleaned:
            return [""], False, [False]
        return cleaned, tracked, cleaned_breaks

    @staticmethod
    def _run_pieces(node) -> tuple[str, bool, bool]:
        parts = []
        tracked = False
        page_break = False
        for child in node.iter():
            if child.tag == f"{NS_W}lastRenderedPageBreak":
                page_break = True
            if child.tag == f"{NS_W}br" and child.get(f"{NS_W}type") == "page":
                page_break = True
            if child.tag in (f"{NS_W}del", f"{NS_W}moveFrom"):
                tracked = True
        if node.tag == f"{NS_W}r":
            parts.append(DocumentReader._run_own_text(node))
        else:
            text, saw = DocumentReader._run_text(node)
            tracked = tracked or saw
            parts.append(text)
        return "".join(parts), tracked, page_break

    @staticmethod
    def _word_pages(blocks, pdf_pages) -> list[PageRead]:
        page_count = max(1, len(pdf_pages))
        grouped = DocumentReader._align_blocks(blocks, pdf_pages, page_count)
        pages = []
        for number in range(1, page_count + 1):
            source = pdf_pages[number - 1] if number - 1 < len(pdf_pages) else None
            body = "\n".join(part for part in grouped[number - 1] if part)
            body = "\n".join(line for line in body.splitlines() if line.strip())
            # An image-only Word page has no accepted XML text. Keep the OCR
            # text that the PDF copy already produced for that page.
            if source is not None and source.ocr_applied and DocumentReader._text_len(body) < DocumentReader.MIN_TEXT:
                body = source.body or body
            kind = "Has text" if DocumentReader._text_len(body) >= DocumentReader.MIN_TEXT else "Needs OCR"
            if source is not None and source.ocr_applied and DocumentReader._text_len(source.body or "") >= DocumentReader._text_len(body):
                kind = source.page_kind if DocumentReader._text_len(body) < DocumentReader.MIN_TEXT else kind
            pages.append(PageRead(
                number, body, kind,
                cells=None if source is None else source.cells,
                ocr_applied=False if source is None else source.ocr_applied,
                ocr_confidence=None if source is None else source.ocr_confidence,
                low_quality=False if source is None else source.low_quality,
                rotation=0 if source is None else source.rotation,
            ))
        return pages

    @staticmethod
    def _align_blocks(blocks, pdf_pages, page_count: int) -> list[list[str]]:
        """Place accepted Word text on the PDF copy's real pages.

        A paragraph can flow across several PDF pages, so alignment walks
        accepted words in order and lets each PDF page take the next matching
        words. Extra words on the PDF page, such as deleted tracked changes,
        are skipped and never copied into the saved text.
        """
        document, spans = DocumentReader._accepted_document(blocks)
        grouped = [[] for _ in range(page_count)]
        cursor = 0
        page_starts = []
        for index in range(page_count):
            pdf_words = DocumentReader._words(pdf_pages[index].body) if index < len(pdf_pages) else []
            start = cursor
            pdf_index = 0
            while cursor < len(spans) and pdf_index < len(pdf_words):
                current = spans[cursor][2]
                if current == pdf_words[pdf_index]:
                    cursor += 1
                    pdf_index += 1
                    continue
                # The PDF page may still show a deleted word that accepted text skipped.
                lookahead = pdf_words[pdf_index + 1: pdf_index + 4]
                if current in lookahead:
                    pdf_index += 1
                    continue
                next_accepted = [spans[item][2] for item in range(cursor + 1, min(len(spans), cursor + 3))]
                if pdf_words[pdf_index] in next_accepted:
                    cursor += 1
                    continue
                pdf_index += 1
            page_starts.append(start)
        # Save the original accepted slice for each page, including punctuation,
        # Unicode, paragraph breaks, and standalone symbols such as a leading §.
        # Tokens are only used to find the split. A symbol before the first word
        # of a page stays on that page, including at the start of the document.
        content_pages = [index for index in range(page_count)
                         if (page_starts[index + 1] if index + 1 < page_count else len(spans)) > page_starts[index]]
        for index in content_pages:
            start = page_starts[index]
            end = page_starts[index + 1] if index + 1 < page_count else len(spans)
            previous = [item for item in content_pages if item < index]
            if not previous:
                left = 0
            else:
                prev_end = page_starts[previous[-1] + 1] if previous[-1] + 1 < page_count else len(spans)
                left = DocumentReader._page_boundary(document, spans[prev_end - 1][1], spans[start][0])
            later = [item for item in content_pages if item > index]
            if not later:
                right = len(document)
            else:
                next_start = page_starts[later[0]]
                right = DocumentReader._page_boundary(document, spans[end - 1][1], spans[next_start][0])
            grouped[index].append(document[left:right].strip("\n"))
        if not any(grouped) and document.strip():
            grouped[0].append(document)
        return grouped

    @staticmethod
    def _page_boundary(document: str, previous_end: int, next_start: int) -> int:
        """Split symbols between two pages at the paragraph break.

        A symbol after the last word, such as ***, stays on that page. A symbol
        that starts the next paragraph, such as §, stays on the next page.
        """
        between = document[previous_end:next_start]
        newline = between.rfind("\n")
        if newline >= 0:
            return previous_end + newline + 1
        return previous_end

    @staticmethod
    def _accepted_document(blocks) -> tuple[str, list[tuple[int, int, str]]]:
        parts = []
        spans = []
        offset = 0
        for index, block in enumerate(blocks):
            if index:
                parts.append("\n")
                offset += 1
            text = block.get("text") or ""
            parts.append(text)
            for start, end, key in DocumentReader._align_spans(text):
                spans.append((offset + start, offset + end, key))
            offset += len(text)
        return "".join(parts), spans

    @staticmethod
    def _align_spans(text: str) -> list[tuple[int, int, str]]:
        import re
        spans = []
        for match in re.finditer(r"\S+", text or ""):
            key = DocumentReader._align_key(match.group())
            if key:
                spans.append((match.start(), match.end(), key))
        return spans

    @staticmethod
    def _align_key(token: str) -> str:
        import re
        # Alignment ignores punctuation. Saved text does not use this key.
        return re.sub(r"[^\w$%./-]+", "", token or "", flags=re.UNICODE).casefold()

    @staticmethod
    def _words(text: str) -> list[str]:
        return [key for _start, _end, key in DocumentReader._align_spans(text)]

    @staticmethod
    def _overlap(needles: list[str], haystack: list[str]) -> float:
        if not needles:
            return 0.0
        available = list(haystack)
        hits = 0
        for word in needles:
            if word in available:
                available.remove(word)
                hits += 1
        return hits / len(needles)

    @staticmethod
    def _xml_has_tracked(root) -> bool:
        return any(root.find(f".//{tag}", W_NS) is not None
                   for tag in ("w:ins", "w:del", "w:moveFrom", "w:moveTo"))

    @staticmethod
    def _paragraph_text(node) -> tuple[str, bool]:
        parts = []
        tracked = False
        for child in node.iter():
            if child.tag == f"{NS_W}del":
                tracked = True
            if child.tag == f"{NS_W}ins":
                tracked = True
        for child in node:
            if child.tag in (f"{NS_W}del", f"{NS_W}moveFrom"):
                tracked = True
                continue
            if child.tag in (f"{NS_W}ins", f"{NS_W}moveTo"):
                tracked = True
                text, saw = DocumentReader._run_text(child)
                tracked = tracked or saw
                parts.append(text)
                continue
            if child.tag == f"{NS_W}r":
                parts.append(DocumentReader._run_own_text(child))
            elif child.tag == f"{NS_W}hyperlink":
                text, saw = DocumentReader._paragraph_text(child)
                tracked = tracked or saw
                parts.append(text)
        return "".join(parts).strip(), tracked

    @staticmethod
    def _run_text(node) -> tuple[str, bool]:
        parts = []
        tracked = False
        for child in node:
            if child.tag in (f"{NS_W}del", f"{NS_W}moveFrom"):
                tracked = True
                continue
            if child.tag == f"{NS_W}r":
                parts.append(DocumentReader._run_own_text(child))
            else:
                text, saw = DocumentReader._run_text(child)
                tracked = tracked or saw
                parts.append(text)
        return "".join(parts), tracked

    @staticmethod
    def _run_own_text(run) -> str:
        bits = []
        for child in run:
            if child.tag == f"{NS_W}delText":
                continue
            if child.tag == f"{NS_W}t" and child.text:
                bits.append(child.text)
            elif child.tag == f"{NS_W}tab":
                bits.append("\t")
            elif child.tag in (f"{NS_W}br", f"{NS_W}cr"):
                bits.append("\n")
        return "".join(bits)

    @staticmethod
    def _table_grid(tbl) -> tuple[list[list[str]], bool]:
        grid = []
        tracked = False
        for row in tbl.findall("w:tr", W_NS):
            cells = []
            for cell in row.findall("w:tc", W_NS):
                bits = []
                for para in cell.findall("w:p", W_NS):
                    text, saw = DocumentReader._paragraph_text(para)
                    tracked = tracked or saw
                    if text:
                        bits.append(text)
                cells.append(" ".join(bits))
            grid.append(cells)
        return grid, tracked

    @staticmethod
    def _read_xlsx(path: Path) -> ReadResult:
        if DocumentReader._office_password(path):
            raise ReadFailure("Password protected")
        result = ReadResult()
        try:
            book = load_workbook(path, data_only=True, read_only=False)
        except Exception as exc:
            message = str(exc).lower()
            if "password" in message or "encrypt" in message:
                raise ReadFailure("Password protected") from exc
            raise ReadFailure("Corrupt file") from exc
        try:
            any_data = False
            for sheet in book.worksheets:
                hidden = sheet.sheet_state != "visible"
                if hidden:
                    result.hidden_notes.append(f"Hidden sheet not read: {sheet.title}")
                    result.sheets.append({"name": sheet.title, "hidden": True, "grid": None, "merged": []})
                    continue
                grid, merged, has_data = DocumentReader._sheet_grid(sheet)
                if has_data:
                    any_data = True
                result.sheets.append({"name": sheet.title, "hidden": False, "grid": grid, "merged": merged})
            if not any_data:
                raise ReadFailure("No data found")
        finally:
            book.close()
        # One synthetic page so the text view has something to show.
        lines = []
        for sheet in result.sheets:
            if sheet["hidden"]:
                continue
            lines.append(sheet["name"])
            for row in sheet["grid"] or []:
                lines.append("\t".join("" if cell is None else str(cell) for cell in row))
        body = "\n".join(lines)
        result.pages = [PageRead(1, body, "Has text")]
        return result

    @staticmethod
    def _sheet_grid(sheet) -> tuple[list[list], list[str], bool]:
        merged_ranges = [str(item) for item in sheet.merged_cells.ranges]
        merged_value = {}
        for item in sheet.merged_cells.ranges:
            merged_value[(item.min_row, item.min_col)] = sheet.cell(item.min_row, item.min_col).value
        max_row = sheet.max_row or 0
        max_col = sheet.max_column or 0
        grid = []
        has_data = False
        for r in range(1, max_row + 1):
            row = []
            for c in range(1, max_col + 1):
                value = sheet.cell(r, c).value
                if (r, c) in merged_value:
                    value = merged_value[(r, c)]
                elif DocumentReader._in_merge_but_not_origin(sheet, r, c):
                    value = None
                if value is not None and str(value).strip() != "":
                    has_data = True
                row.append(value)
            grid.append(row)
        return grid, merged_ranges, has_data

    @staticmethod
    def _in_merge_but_not_origin(sheet, row: int, col: int) -> bool:
        for item in sheet.merged_cells.ranges:
            if item.min_row <= row <= item.max_row and item.min_col <= col <= item.max_col:
                return not (row == item.min_row and col == item.min_col)
        return False

    @staticmethod
    def source_ref(sheet_name: str, row: int, start_col: int = 1, end_col: int | None = None) -> str:
        end_col = end_col or start_col
        return f"{sheet_name}!{get_column_letter(start_col)}{row}:{get_column_letter(end_col)}{row}"

    @staticmethod
    def _office_password(path: Path) -> bool:
        with open(path, "rb") as handle:
            head = handle.read(8)
        if head.startswith(OleCompound.SIGNATURE):
            return OleCompound.contains_stream(path, "EncryptedPackage")
        if head.startswith(b"PK"):
            try:
                with zipfile.ZipFile(path) as archive:
                    names = set(archive.namelist())
                return "EncryptedPackage" in names
            except zipfile.BadZipFile:
                return False
        try:
            if olefile.isOleFile(str(path)):
                return OleCompound.contains_stream(path, "EncryptedPackage")
        except Exception:
            return False
        return False

    @staticmethod
    def _text_len(body: str) -> int:
        return len("".join((body or "").split()))


class OfficeConvert:
    @staticmethod
    def to_pdf(source: Path, out_dir: Path) -> Path | None:
        return OfficeConvert._convert(source, out_dir, "pdf")

    @staticmethod
    def to_docx(source: Path, out_dir: Path) -> Path | None:
        return OfficeConvert._convert(source, out_dir, "docx")

    @staticmethod
    def _convert(source: Path, out_dir: Path, target: str) -> Path | None:
        out_dir.mkdir(parents=True, exist_ok=True)
        profile = Path(tempfile.mkdtemp(prefix="cli-lo-"))
        env = dict(os.environ)
        env["HOME"] = str(profile)
        try:
            completed = subprocess.run(
                ["soffice", "--headless", "--norestore", "--nolockcheck",
                 f"-env:UserInstallation=file://{profile}",
                 "--convert-to", target, "--outdir", str(out_dir), str(source)],
                check=False, capture_output=True, env=env, timeout=120)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            shutil.rmtree(profile, ignore_errors=True)
            return None
        shutil.rmtree(profile, ignore_errors=True)
        if completed.returncode != 0:
            return None
        ext = target.split(":", 1)[0]
        produced = out_dir / (source.stem + "." + ext)
        if produced.exists():
            return produced
        matches = list(out_dir.glob(f"*.{ext}"))
        return matches[0] if matches else None


class OcrEngine:
    """Local Tesseract only. English language data is installed with the app."""

    @staticmethod
    def read_image(image: Image.Image) -> tuple[str, float | None, int, bool, int]:
        import pytesseract

        upright, rotation = OcrEngine._upright(image)
        data = pytesseract.image_to_data(upright, lang="eng", output_type=pytesseract.Output.DICT)
        words = []
        confs = []
        lines = {}
        count = len(data.get("text", []))
        for index in range(count):
            token = (data["text"][index] or "").strip()
            try:
                score = float(data["conf"][index])
            except (TypeError, ValueError):
                score = -1
            if not token:
                continue
            line_key = OcrEngine._line_key(data, index, count)
            box = (
                int(data.get("left", [0] * count)[index]),
                int(data.get("top", [0] * count)[index]),
                int(data.get("width", [0] * count)[index]),
                int(data.get("height", [0] * count)[index]),
            )
            words.append((token, score, line_key, box))
            lines.setdefault(line_key, []).append((token, score, box))
            if score >= 0:
                confs.append(score)
        confidence = (sum(confs) / len(confs)) if confs else 0.0
        raw = " ".join(token for token, _score, _line, _box in words)
        drop_lines = OcrEngine._handwritten_lines(upright, lines)
        margin_drop = set()
        if confidence >= 80:
            margin_drop = OcrEngine._right_margin_tokens(upright, lines, words)
        if drop_lines or margin_drop:
            kept = []
            for index, (token, _score, line, _box) in enumerate(words):
                if line in drop_lines:
                    continue
                if index in margin_drop:
                    continue
                kept.append(token)
            if not kept:
                kept = [token for token, _score, line, _box in words if line not in drop_lines]
            body = " ".join(kept)
        else:
            # Low confidence alone never drops words. Degraded printed pages stay intact.
            body = raw
        # Flag-only signals never drop text. Line dropping stays limited to
        # pages that are predominantly handwritten.
        low_quality = (
            bool(drop_lines)
            or confidence < 70
            or OcrEngine._margin_note(upright, lines)
            or OcrEngine._margin_ink(upright, lines)
            or OcrEngine._right_margin_close(upright, lines)
            or OcrEngine._short_weak_line(lines)
            or OcrEngine._degraded_lines(lines)
        )
        handwriting_signal = (
            bool(drop_lines)
            or OcrEngine._margin_note(upright, lines)
            or OcrEngine._margin_ink(upright, lines)
            or OcrEngine._right_margin_close(upright, lines)
            or OcrEngine._short_weak_line(lines)
            or OcrEngine._degraded_lines(lines)
        )
        footer_only = (
            confidence >= 85
            and OcrEngine._clean_marks_only(upright, lines, confidence)
            and not drop_lines
            and not OcrEngine._right_margin_close(upright, lines)
            and not OcrEngine._short_weak_line(lines)
            and not OcrEngine._degraded_lines(lines)
            and not OcrEngine._margin_note_outside_footer(upright, lines)
            and OcrEngine._ink_only_footer_or_logo(upright, lines)
        )
        if low_quality and footer_only:
            low_quality = False
        return body, confidence, rotation, low_quality, DocumentReader._text_len(raw)

    @staticmethod
    def _neutral_token(token: str) -> bool:
        import re
        text = token.strip().strip(".,;:!?")
        if not text:
            return True
        if re.fullmatch(r"[\W_]+", text):
            return True
        if re.fullmatch(r"\d+\([A-Za-z0-9]+\)", text):
            return True
        if re.fullmatch(r"\(?[A-Za-z0-9]{1,3}\)?[.)]?", text) and any(char.isdigit() for char in text):
            return True
        if re.fullmatch(r"\(?[a-z]\)", text, flags=re.IGNORECASE):
            return True
        if re.fullmatch(r"§?\d+(\.\d+)*", text):
            return True
        if re.fullmatch(r"[$€£]?\d[\d,]*(\.\d+)?%?", text):
            return True
        if re.fullmatch(r"\d{1,4}([/-]\d{1,2}){1,2}", text):
            return True
        if re.fullmatch(r"\d+(\.\d+)?%", text):
            return True
        if re.fullmatch(r"[$€£]?\d[\d,]*(\.\d+)?/\w+", text):
            return True
        if len(text) == 1 and text.isalpha():
            return True
        return False

    @staticmethod
    def _handwritten_lines(image, lines) -> set:
        """Drop a line only when it looks handwritten beside the printed lines.

        Low OCR confidence alone never drops a line. Degraded or smudged print
        can be unreadable and still stay on the page. If a line cannot be told
        apart from degraded print, it is kept.
        """
        printed = []
        stats_by_key = {}
        for key, items in lines.items():
            stats = OcrEngine._line_stats(image, items)
            stats_by_key[key] = stats
            if stats["printed"] or stats["heading"]:
                printed.append(stats)
        if not lines:
            return set()
        handwriting_like = [key for key, stats in stats_by_key.items()
                            if not stats["printed"] and not stats["heading"]
                            and (stats["confidence"] < 80 or stats["words"] <= 3)]
        # Mixed, smudged, blurred, and heading pages keep every line.
        if len(handwriting_like) <= len(lines) / 2:
            return set()
        # No clean printed line means the page may be degraded print.
        # Drop nothing and let the caller mark Low-quality when confidence is low.
        if len(printed) < 1:
            return set()
        printed_height = sorted(item["height"] for item in printed)[len(printed) // 2]
        printed_ink = sorted(item["ink"] for item in printed)[len(printed) // 2]
        if printed_height <= 0 or printed_ink < 0.12:
            return set()
        drop = set()
        for key in handwriting_like:
            stats = stats_by_key[key]
            taller = stats["height"] >= printed_height * 1.32
            thinner = stats["ink"] <= printed_ink * 0.78
            if taller and thinner:
                drop.add(key)
        return drop

    @staticmethod
    def _line_key(data, index: int, count: int) -> tuple:
        return (
            data.get("block_num", [0] * count)[index],
            data.get("par_num", [0] * count)[index],
            data.get("line_num", [0] * count)[index],
        )

    @staticmethod
    def _margin_ink(image, lines) -> bool:
        """Flag meaningful handwriting ink outside the printed text column.

        The column comes from OCR word boxes. Tiny specks, edge shadows, and
        the header and footer bands are ignored. A short printed margin token,
        such as a section number, does not flag the page. Printed text stays.
        """
        gray = image.convert("L")
        width, height = gray.size
        top = 4
        bottom = height - 4
        body = []
        margin_tokens = []
        line_spans = []
        explained = []
        for items in lines.values():
            line_boxes = []
            wide_weak = []
            for token, score, box in items:
                margin_tokens.append((token, score, box))
                if score >= 80:
                    explained.append(box)
                # A smudged full line can be low confidence and still belongs
                # to the printed column. A short margin note does not.
                if score < 85 and box[2] < width * 0.28:
                    continue
                if score >= 85:
                    body.append(box)
                    line_boxes.append(box)
                elif box[2] >= width * 0.28:
                    wide_weak.append(box)
            span_boxes = line_boxes or wide_weak
            if span_boxes:
                line_spans.append((
                    min(box[0] for box in span_boxes),
                    max(box[0] + box[2] for box in span_boxes),
                    len(span_boxes),
                    min(box[1] for box in span_boxes),
                    max(box[1] + box[3] for box in span_boxes),
                ))
        if len(body) < 4:
            return False
        # A body line is wide or has several words. A short side note does not
        # widen the printed column. Tokens that sit in the outer right band are
        # treated as possible margin notes even when OCR merged them onto a line.
        column_lines = [span for span in line_spans if span[2] >= 4 or span[1] - span[0] >= width * 0.28]
        if not column_lines:
            column_lines = line_spans
        left = min(span[0] for span in column_lines)
        right = max(span[1] for span in column_lines)
        if right - left < 40:
            return False
        body_top = min(span[3] for span in column_lines) - 8
        body_bottom = max(span[4] for span in column_lines) + 8
        ignore = list(explained)
        short_margin_tokens = 0
        for token, score, box in margin_tokens:
            center = box[0] + box[2] / 2
            short = len(token.strip(".,;:§ ")) <= 6
            if short and (center < left - 8 or center > right + 8):
                short_margin_tokens += 1
                # A printed page number or section mark can OCR poorly and
                # still be a short margin token, not a handwritten note.
                ignore.append(box)
        pixels = gray.load()
        seen = set()
        step = 1
        kept_area = 0
        kept_parts = 0
        for y in range(top, bottom, step):
            for x in range(4, width - 4, step):
                in_column = left - 18 <= x <= right + 18
                in_body = body_top <= y <= body_bottom
                if in_column and in_body:
                    continue
                if (x, y) in seen or pixels[x, y] >= 185:
                    continue
                area, box = OcrEngine._component(
                    pixels, width, height, x, y, seen, step, left, right, body_top, body_bottom)
                if area < 12:
                    continue
                box_w = box[2] - box[0]
                box_h = box[3] - box[1]
                if box_w < 4 or box_h < 6:
                    continue
                # Page borders are thin rules outside the text column.
                if box_h > height * 0.35 and box_w < 18:
                    continue
                if box_w > width * 0.35 and box_h < 18:
                    continue
                # A compact header-corner mark is a logo, not handwriting.
                center_y = (box[1] + box[3]) / 2
                center_x = (box[0] + box[2]) / 2
                if center_y < height * 0.16 and (center_x < width * 0.22 or center_x > width * 0.78) and box_w < width * 0.22:
                    continue
                density = area / max(1, box_w * box_h)
                if density < 0.08 or density > 0.90:
                    continue
                if any(OcrEngine._boxes_overlap(box, other) for other in ignore):
                    continue
                kept_area += area
                kept_parts += 1
        # A lone short printed mark, such as a page number, stays Normal.
        if short_margin_tokens <= 1 and kept_parts <= 2 and kept_area < 160:
            return False
        # One short margin word is enough. Isolated specks are not.
        return kept_parts >= 2 or kept_area >= 80

    @staticmethod
    def _component(pixels, width, height, start_x, start_y, seen, step, left, right, body_top, body_bottom):
        stack = [(start_x, start_y)]
        seen.add((start_x, start_y))
        area = 0
        min_x = max_x = start_x
        min_y = max_y = start_y
        while stack:
            x, y = stack.pop()
            area += 1
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)
            for nx, ny in ((x + step, y), (x - step, y), (x, y + step), (x, y - step)):
                if nx < 4 or ny < 4 or nx >= width - 4 or ny >= height - 4:
                    continue
                if left - 18 <= nx <= right + 18 and body_top <= ny <= body_bottom:
                    continue
                if (nx, ny) in seen or pixels[nx, ny] >= 185:
                    continue
                seen.add((nx, ny))
                stack.append((nx, ny))
        return area, (min_x, min_y, max_x, max_y)

    @staticmethod
    def _boxes_overlap(component, box) -> bool:
        left, top, right, bottom = component
        return not (right < box[0] or left > box[0] + box[2] or bottom < box[1] or top > box[1] + box[3])

    @staticmethod
    def _right_margin_tokens(image, lines, words) -> set:
        """Hold back a token only when it is clearly separated from printed lines.

        A token on a printed line stays, even if it sits toward the right edge.
        The return value is indexes into the OCR word list.
        """
        printed_rights = []
        printed_lines = 0
        for items in lines.values():
            stats = OcrEngine._line_stats(image, items)
            if stats["printed"] or stats["heading"]:
                printed_lines += 1
                lefts = [box[0] for _token, _score, box in items]
                if lefts and min(lefts) > image.size[0] * 0.55:
                    continue
                rights = [box[0] + box[2] for _token, score, box in items if score >= 80]
                if rights:
                    printed_rights.append(max(rights))
        if printed_lines < 2 or not printed_rights:
            return set()
        column_right = sorted(printed_rights)[len(printed_rights) // 2]
        drop = set()
        by_line = {}
        for index, (token, score, line, box) in enumerate(words):
            by_line.setdefault(line, []).append((index, token, score, box))
        tails = []
        printed_height = 0
        heights = []
        for items in lines.values():
            stats = OcrEngine._line_stats(image, items)
            if stats["printed"]:
                heights.append(stats["height"])
        if heights:
            printed_height = sorted(heights)[len(heights) // 2]
        for line, items in by_line.items():
            ordered = sorted(items, key=lambda item: item[3][0])
            previous_end = None
            tail = []
            for item in ordered:
                _index, token, score, box = item
                # A speck is not the end of the printed line.
                if score < 60 and box[2] < 16 and box[3] < 16:
                    continue
                if previous_end is not None and box[0] > previous_end + 40:
                    tail.append(item)
                elif not tail:
                    previous_end = box[0] + box[2]
                else:
                    tail.append(item)
            # A short line that starts in the right margin is a note, not a column.
            margin_line = False
            if not tail and ordered and min(item[3][0] for item in ordered) > column_right + 40:
                stats = OcrEngine._line_stats(image, [(token, score, box) for _index, token, score, box in ordered])
                taller_line = printed_height and stats["height"] >= printed_height * 1.25
                if taller_line or any(item[2] < 80 for item in ordered):
                    tail = list(ordered)
                    margin_line = True
            if tail:
                tails.append((tail, margin_line))
        # A repeated right-hand column of printed amounts or billing words stays.
        column_hits = {}
        for tail, _margin_line in tails:
            if all(OcrEngine._printed_column_token(item[1]) or item[2] >= 80 for item in tail):
                left = min(item[3][0] for item in tail)
                column_hits[left // 30] = column_hits.get(left // 30, 0) + 1
        for tail, margin_line in tails:
            left = min(item[3][0] for item in tail)
            printed_column = column_hits.get(left // 30, 0) >= 2
            weak = any(item[2] < 80 for item in tail)
            heights = [item[3][3] for item in tail if item[3][3] > 0]
            taller = bool(printed_height and heights and max(heights) >= printed_height * 1.25)
            confident_print = all(item[2] >= 90 for item in tail)
            for index, token, score, _box in tail:
                if OcrEngine._printed_amount(token):
                    continue
                if OcrEngine._neutral_token(token) and score >= 80:
                    continue
                if printed_column and score >= 75 and not (margin_line and taller):
                    continue
                # Weak OCR score is handwriting evidence. A taller stroke counts
                # when it is a margin line, or when the tail is not confident print.
                if weak or (taller and (margin_line or not confident_print)):
                    drop.add(index)
        return drop

    @staticmethod
    def _printed_amount(token: str) -> bool:
        import re
        text = (token or "").strip().strip("().,;:")
        return bool(re.fullmatch(r"[$€£]?\d[\d,]*(\.\d+)?%?", text))

    @staticmethod
    def _printed_column_token(token: str) -> bool:
        folded = (token or "").strip("().,;:").casefold()
        return OcrEngine._printed_amount(token) or folded in {
            "monthly", "annually", "yearly", "hourly", "included", "cost", "at",
            "per", "page", "letter", "month", "year", "hour", "notice", "each",
        }

    @staticmethod
    def _right_margin_close(image, lines) -> bool:
        """Flag right-margin handwriting that sits close to long printed lines.

        OCR can merge a short right-margin note into the printed line beside it.
        The page is still Low-quality. Printed words stay in the saved text.
        """
        gray = image.convert("L")
        width, height = gray.size
        printed_right = []
        printed_lines = 0
        width, _height = image.size
        for items in lines.values():
            scores = [score for _token, score, _box in items if score >= 0]
            ordered = sorted(items, key=lambda item: item[2][0])
            # A right-margin note is separated from the printed line by a wide gap.
            for index, (left, right_token) in enumerate(zip(ordered, ordered[1:])):
                gap = right_token[2][0] - (left[2][0] + left[2][2])
                tail = "".join(item[0] for item in ordered[index + 1:])
                letters = sum(ch.isalpha() for ch in tail)
                # A short margin number is not a handwritten note.
                if gap > 40 and right_token[2][0] > width * 0.55 and letters >= 4:
                    return True
            if len(items) >= 4 and scores and sorted(scores)[len(scores) // 2] >= 80:
                printed_lines += 1
                # Measure the contiguous printed run, not a merged margin note.
                run_right = None
                previous = None
                for _token, score, box in ordered:
                    if score < 80:
                        continue
                    if previous is not None and box[0] - previous > 40:
                        break
                    run_right = box[0] + box[2]
                    previous = run_right
                if run_right is not None:
                    printed_right.append(run_right)
        if printed_lines < 2 or not printed_right:
            return False
        column_right = sorted(printed_right)[len(printed_right) // 2]
        explained = [box for items in lines.values() for _token, score, box in items if score >= 70]
        pixels = gray.load()
        ink = 0
        parts = 0
        seen = set()
        start_x = min(width - 8, int(column_right + 10))
        for y in range(int(height * 0.16), int(height * 0.86), 2):
            for x in range(start_x, width - 6, 2):
                if (x, y) in seen or pixels[x, y] >= 170:
                    continue
                if any(box[0] - 3 <= x <= box[0] + box[2] + 3 and box[1] - 3 <= y <= box[1] + box[3] + 3 for box in explained):
                    continue
                area = 0
                stack = [(x, y)]
                seen.add((x, y))
                min_x = max_x = x
                min_y = max_y = y
                while stack:
                    cx, cy = stack.pop()
                    area += 1
                    min_x, max_x = min(min_x, cx), max(max_x, cx)
                    min_y, max_y = min(min_y, cy), max(max_y, cy)
                    for nx, ny in ((cx + 2, cy), (cx - 2, cy), (cx, cy + 2), (cx, cy - 2)):
                        if nx < start_x or ny < 8 or nx >= width - 4 or ny >= height - 8:
                            continue
                        if (nx, ny) in seen or pixels[nx, ny] >= 170:
                            continue
                        seen.add((nx, ny))
                        stack.append((nx, ny))
                box_w = max_x - min_x
                box_h = max_y - min_y
                # A page border or stamp edge is a thin rule, not a handwritten note.
                if box_w <= 12 or box_h <= 12:
                    continue
                if box_h > box_w * 4 and box_w < 24:
                    continue
                if box_w > box_h * 4 and box_h < 24:
                    continue
                density = area / max(1, box_w * box_h)
                # Outlines, borders, and stamp boxes are sparse. Handwriting is denser.
                if density < 0.08:
                    continue
                # A short printed margin number is small. Handwritten notes are larger.
                if area >= 40 and box_w >= 14 and box_h >= 16:
                    ink += area
                    parts += 1
        return parts >= 3 or ink >= 140

    @staticmethod
    def _clean_marks_only(image, lines, confidence) -> bool:
        """True only for a geometric footer page mark or a compact corner logo.

        The exclusion is based on position and size, not on fixture words.
        """
        if confidence is not None and confidence < 85:
            return False
        width, height = image.size
        tokens = []
        for items in lines.values():
            for token, score, box in items:
                tokens.append((token, score, box))
        if len(tokens) < 4:
            return False
        body = [item for item in tokens if height * 0.14 <= item[2][1] <= height * 0.86]
        if len(body) < 4:
            return False
        scores = [score for _token, score, _box in body if score >= 0]
        if not scores or sorted(scores)[len(scores) // 2] < 80:
            return False
        footer_marks = 0
        for token, _score, box in tokens:
            center_y = box[1] + box[3] / 2
            center_x = box[0] + box[2] / 2
            small = box[2] < width * 0.22 and box[3] < height * 0.06
            footer = center_y > height * 0.88
            centered = width * 0.30 < center_x < width * 0.70
            if footer and small and centered:
                footer_marks += 1
        logo = OcrEngine._corner_logo(image, tokens)
        # A page is a clean-mark page only when the extra ink is the footer or logo
        # and no body token sits in the side margin.
        side_notes = any(
            box[0] > width * 0.78 or box[0] + box[2] < width * 0.12
            for _token, score, box in tokens
            if height * 0.16 < box[1] < height * 0.84 and score < 85
        )
        if side_notes:
            return False
        return footer_marks >= 1 or logo

    @staticmethod
    def _corner_logo(image, tokens) -> bool:
        """A compact mark in a header corner, separate from the printed text column."""
        gray = image.convert("L")
        width, height = gray.size
        pixels = gray.load()
        band = max(8, int(height * 0.16))
        corner_w = max(8, int(width * 0.22))
        ink = 0
        for y in range(4, band):
            for x in list(range(4, corner_w)) + list(range(width - corner_w, width - 4)):
                if pixels[x, y] < 150:
                    ink += 1
        if ink < 30 or ink > 12000:
            return False
        # Printed header words that span the text column are not a logo.
        for _token, score, box in tokens:
            if box[1] < band and box[2] > width * 0.28 and score >= 80:
                return False
        return True

    @staticmethod
    def _margin_note(image, lines) -> bool:
        """Flag a printed page that also has a handwriting-like margin line.

        The line stays in the saved text. Clean, smudged, and heading pages
        do not match this signal.
        """
        printed = []
        stats_by_key = {}
        for key, items in lines.items():
            stats = OcrEngine._line_stats(image, items)
            stats_by_key[key] = stats
            if stats["printed"] or stats["heading"]:
                printed.append(stats)
        if not printed:
            return False
        printed_height = sorted(item["height"] for item in printed)[len(printed) // 2]
        printed_left = sorted(item["left"] for item in printed)[len(printed) // 2]
        if printed_height <= 0:
            return False
        for stats in stats_by_key.values():
            if stats["printed"] or stats["heading"] or stats["confidence"] >= 85:
                continue
            taller = stats["height"] >= printed_height * 1.25
            shifted = abs(stats["left"] - printed_left) >= 30
            irregular = stats["baseline"] >= 6 or stats["confidence"] < 85
            if taller and shifted and irregular:
                return True
        return False

    @staticmethod
    def _ink_only_footer_or_logo(image, lines) -> bool:
        """True when margin ink is only a footer mark or a compact header logo."""
        if not OcrEngine._margin_ink(image, lines):
            return True
        gray = image.convert("L")
        width, height = gray.size
        pixels = gray.load()
        explained = [box for items in lines.values() for _token, score, box in items if score >= 85]
        for y in range(int(height * 0.10), int(height * 0.88), 3):
            for x in range(4, width - 4, 3):
                if pixels[x, y] >= 170:
                    continue
                if any(box[0] - 3 <= x <= box[0] + box[2] + 3 and box[1] - 3 <= y <= box[1] + box[3] + 3 for box in explained):
                    continue
                logo_corner = y < height * 0.16 and (x < width * 0.22 or x > width * 0.78)
                if logo_corner:
                    continue
                return False
        return True

    @staticmethod
    def _margin_note_outside_footer(image, lines) -> bool:
        """A margin-note signal counts only when the odd line is not a footer mark."""
        height = image.size[1]
        printed = []
        stats_by_key = {}
        for key, items in lines.items():
            stats = OcrEngine._line_stats(image, items)
            stats_by_key[key] = stats
            if stats["printed"] or stats["heading"]:
                printed.append(stats)
        if not printed:
            return False
        printed_height = sorted(item["height"] for item in printed)[len(printed) // 2]
        printed_left = sorted(item["left"] for item in printed)[len(printed) // 2]
        if printed_height <= 0:
            return False
        for key, stats in stats_by_key.items():
            if stats["printed"] or stats["heading"] or stats["confidence"] >= 85:
                continue
            top = min(box[1] for _token, _score, box in lines[key])
            if top > height * 0.88:
                continue
            taller = stats["height"] >= printed_height * 1.25
            shifted = abs(stats["left"] - printed_left) >= 30
            irregular = stats["baseline"] >= 6 or stats["confidence"] < 85
            if taller and shifted and irregular:
                return True
        return False

    @staticmethod
    def _short_weak_line(lines) -> bool:
        """Flag a page that has printed lines plus a short, very weak fragment.

        The fragment stays in the saved text unless it also looks handwritten.
        """
        printed = 0
        weak_short = 0
        for items in lines.values():
            scores = [score for _token, score, _box in items if score >= 0]
            if len(items) >= 4 and scores and sorted(scores)[len(scores) // 2] >= 88:
                printed += 1
            text = "".join(token for token, _score, _box in items)
            # A smudged printed line can be one long low-confidence string.
            # Handwriting fragments stay short.
            if (len(items) <= 3 and len(text) <= 24
                    and any(0 <= score < 40 for token, score, _box in items)):
                weak_short += 1
        return printed >= 1 and weak_short >= 1

    @staticmethod
    def _degraded_lines(lines) -> bool:
        weak_lines = 0
        for items in lines.values():
            scores = [score for _token, score, _box in items if score >= 0]
            text = "".join(token for token, _score, _box in items)
            if scores and sorted(scores)[len(scores) // 2] < 40 and len(text) <= 24:
                weak_lines += 1
        return weak_lines >= 2

    @staticmethod
    def _line_stats(image, items) -> dict:
        heights = [box[3] for _token, _score, box in items if box[3] > 0]
        bases = [box[1] + box[3] for _token, _score, box in items]
        scores = [score for _token, score, _box in items if score >= 0]
        height = sorted(heights)[len(heights) // 2] if heights else 0
        baseline = 0.0
        if len(bases) >= 2:
            mean = sum(bases) / len(bases)
            baseline = (sum((value - mean) ** 2 for value in bases) / len(bases)) ** 0.5
        confidence = sorted(scores)[len(scores) // 2] if scores else 0
        left = min(box[0] for _token, _score, box in items)
        ink = OcrEngine._line_ink(image, items)
        printed = (
            len(items) >= 4
            and confidence >= 88
            and baseline <= 6
            and height > 0
        )
        heading = len(items) <= 3 and confidence >= 88 and height > 0
        return {
            "height": height,
            "baseline": baseline,
            "confidence": confidence,
            "left": left,
            "ink": ink,
            "words": len(items),
            "printed": printed,
            "heading": heading,
        }

    @staticmethod
    def _line_ink(image, items) -> float:
        gray = image.convert("L")
        pixels = gray.load()
        width, height = gray.size
        ratios = []
        for _token, _score, box in items:
            left, top, box_w, box_h = box
            dark = 0
            total = 0
            ink_cut = 200
            for y in range(max(0, top), min(height, top + box_h)):
                for x in range(max(0, left), min(width, left + box_w)):
                    total += 1
                    if pixels[x, y] < ink_cut:
                        dark += 1
            if total:
                ratios.append(dark / total)
        if not ratios:
            return 0.0
        return sorted(ratios)[len(ratios) // 2]

    @staticmethod
    def _stroke_irregularity(image) -> float:
        """0 for even printed lines, higher when strokes wander like handwriting."""
        gray = image.convert("L")
        width, height = gray.size
        if width < 20 or height < 20:
            return 0.0
        pixels = gray.load()
        row_ink = []
        step_y = max(1, height // 80)
        step_x = max(1, width // 120)
        for y in range(0, height, step_y):
            ink = 0
            for x in range(0, width, step_x):
                if pixels[x, y] < 180:
                    ink += 1
            row_ink.append(ink)
        if not row_ink or max(row_ink) == 0:
            return 0.0
        mean = sum(row_ink) / len(row_ink)
        variance = sum((value - mean) ** 2 for value in row_ink) / len(row_ink)
        return min(1.0, (variance ** 0.5) / (mean + 1.0) / 2.0)

    @staticmethod
    def _upright(image: Image.Image) -> tuple[Image.Image, int]:
        import pytesseract

        rotation = 0
        try:
            osd = pytesseract.image_to_osd(image)
            for line in osd.splitlines():
                if line.startswith("Rotate:"):
                    rotation = int(line.split(":", 1)[1].strip()) % 360
        except Exception:
            rotation = OcrEngine._best_rotation(image)
        if rotation:
            # Tesseract reports the clockwise turn needed to stand the page up.
            # Pillow rotates counter-clockwise, so the sign is reversed.
            image = image.rotate(-rotation, expand=True)
        image = ImageOps.exif_transpose(image) or image
        return image, rotation

    @staticmethod
    def _best_rotation(image: Image.Image) -> int:
        import pytesseract

        best_angle = 0
        best_score = -1.0
        for angle in (0, 90, 180, 270):
            candidate = image.rotate(angle, expand=True) if angle else image
            try:
                data = pytesseract.image_to_data(candidate, lang="eng", output_type=pytesseract.Output.DICT)
            except Exception:
                continue
            scores = []
            for conf in data.get("conf", []):
                try:
                    score = float(conf)
                except (TypeError, ValueError):
                    continue
                if score >= 0:
                    scores.append(score)
            mean = (sum(scores) / len(scores)) if scores else 0.0
            if mean > best_score:
                best_score = mean
                best_angle = angle
        # best_angle is the counter-clockwise Pillow turn that stood the page up.
        # _upright expects the clockwise turn, the same convention Tesseract OSD uses.
        return (360 - best_angle) % 360
