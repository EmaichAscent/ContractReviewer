"""Find fees in tables, sentences, lists, and tier blocks (CLI-US-033 to CLI-US-035).

Only Agreement files are extracted. Every created fee stays Proposed.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal

from .amounts import AmountRules
from .db import all_rows, one, run, scalar
from .fees import FeeBook
from .matching import FeeMatcher
from .names import NameNorm
from .timeutil import now

FEE_WORDS = re.compile(r"\b(fee|fees|charge|charged|rate|cost|billed|billing|per)\b", re.IGNORECASE)
TIER_LINE = re.compile(
    r"\$?\s*([\d,]+(?:\.\d+)?)\s*(?:to|-|–)\s*\$?\s*([\d,]+(?:\.\d+)?)\s*[:\-]\s*(\d+(?:\.\d+)?)\s*%"
    r"|\$?\s*([\d,]+(?:\.\d+)?)\s*(?:and over|or more|\+)\s*[:\-]\s*(\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)
CONDITION = re.compile(r"\b(reduced|if an architect|condition)\b", re.IGNORECASE)
HEADER_FEE = re.compile(r"\b(fee|fees|service|description|item|name)\b", re.IGNORECASE)
HEADER_AMOUNT = re.compile(r"\b(amount|rate|price|cost)\b", re.IGNORECASE)
HEADER_UNIT = re.compile(r"\b(unit|basis|billing|per)\b", re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


class FoundFee:
    def __init__(self, **fields):
        self.name_as_written = fields.get("name_as_written") or ""
        self.amount_kind = fields.get("amount_kind") or "Other (text)"
        self.amount = fields.get("amount")
        self.amount_text = fields.get("amount_text") or ""
        self.unit_basis = fields.get("unit_basis")
        self.source_page = fields.get("source_page")
        self.source_pages = fields.get("source_pages") or ""
        self.source_sheet = fields.get("source_sheet")
        self.source_cell_range = fields.get("source_cell_range")
        self.source_text = fields.get("source_text") or ""
        self.confidence_label = fields.get("confidence_label") or "Medium"
        self.notes = fields.get("notes") or ""
        self.needs_unit_basis = bool(fields.get("needs_unit_basis"))
        self.tiers = fields.get("tiers") or []
        self.tier_label = fields.get("tier_label")
        self.from_table = bool(fields.get("from_table"))

    def key(self) -> tuple:
        amount = None if self.amount is None else str(self.amount)
        return (NameNorm.alias_key(self.name_as_written), amount, self.source_page, self.source_cell_range)


class FeeFinder:
    @staticmethod
    def find(conn, file_id: int) -> list[FoundFee]:
        pages = all_rows(conn, "SELECT * FROM file_pages WHERE file_id=:id ORDER BY page_number", id=file_id)
        tables = all_rows(conn, "SELECT * FROM file_tables WHERE file_id=:id ORDER BY table_index", id=file_id)
        sheets = all_rows(conn, "SELECT * FROM file_sheets WHERE file_id=:id ORDER BY id", id=file_id)
        found: list[FoundFee] = []
        found.extend(FeeFinder._from_sheets(sheets))
        found.extend(FeeFinder._from_page_tables(pages, tables))
        found.extend(FeeFinder._from_text_tables(pages, found))
        found.extend(FeeFinder._from_tiers(pages, found))
        found.extend(FeeFinder._from_sentences(pages, found))
        FeeFinder._attach_group_notes(pages, found)
        return FeeFinder._dedupe(found)

    @staticmethod
    def _from_sheets(sheets) -> list[FoundFee]:
        found = []
        for sheet in sheets:
            if sheet.get("hidden") or not sheet.get("grid"):
                continue
            grid = sheet["grid"]
            found.extend(FeeFinder._table_rows(
                grid, page=None, sheet=sheet["sheet_name"], start_row=1))
        return found

    @staticmethod
    def _from_page_tables(pages, tables) -> list[FoundFee]:
        found = []
        used = set()
        for page in pages:
            cells = page.get("cells") or []
            if isinstance(cells, str):
                cells = json.loads(cells)
            for grid in cells or []:
                cleaned = [["" if cell is None else str(cell) for cell in row] for row in grid]
                found.extend(FeeFinder._table_rows(cleaned, page=page["page_number"]))
                used.add(FeeFinder._grid_key(cleaned))
        for table in tables:
            grid = table["grid"]
            if isinstance(grid, str):
                grid = json.loads(grid)
            cleaned = [["" if cell is None else str(cell) for cell in row] for row in grid]
            if FeeFinder._grid_key(cleaned) in used:
                continue
            page = table.get("page_number") or FeeFinder._page_for_grid(pages, cleaned)
            found.extend(FeeFinder._table_rows(cleaned, page=page))
        return found

    @staticmethod
    def _table_rows(grid, page=None, sheet=None, start_row=1) -> list[FoundFee]:
        if not grid:
            return []
        header_index, columns = FeeFinder._header(grid)
        group = ""
        found = []
        begin = 0 if header_index is None else header_index + 1
        for offset, row in enumerate(grid[begin:], start=begin):
            values = [("" if cell is None else str(cell)).strip() for cell in row]
            if not any(values):
                continue
            nonempty = [value for value in values if value]
            if len(nonempty) == 1 and not AmountRules.parse(nonempty[0])["amount"] and not TIER_LINE.search(nonempty[0]):
                group = nonempty[0]
                continue
            if FeeFinder._tierish(values):
                continue
            name, amount_text, unit_text = FeeFinder._row_parts(values, columns)
            if not name:
                continue
            combined = AmountRules.combine(amount_text, unit_text)
            parsed = AmountRules.parse(combined or amount_text or " ".join(values))
            if parsed["amount_kind"] == "Other (text)" and parsed["amount"] is None and not parsed["unit_basis"]:
                if not any(token in " ".join(values).casefold() for token in
                           ("$", "%", "included", "no charge", "n/c", "at cost", "actual cost")):
                    continue
            notes = []
            if group:
                notes.append(group)
            if parsed["notes"]:
                notes.append(parsed["notes"])
            if parsed["needs_unit_basis"]:
                notes.append("Needs unit basis")
            confidence = "High" if parsed["amount"] is not None and parsed["unit_basis"] else (
                "Medium" if parsed["amount"] is not None or parsed["amount_kind"] in
                ("At cost", "Included / no charge") else "Medium")
            if parsed["needs_unit_basis"]:
                confidence = "Medium"
            cell_range = None
            if sheet:
                from openpyxl.utils import get_column_letter
                end_col = max(1, len(values))
                row_number = start_row + offset
                cell_range = f"{sheet}!A{row_number}:{get_column_letter(end_col)}{row_number}"
            found.append(FoundFee(
                name_as_written=name,
                amount_kind=parsed["amount_kind"],
                amount=parsed["amount"],
                amount_text=parsed["amount_text"],
                unit_basis=parsed["unit_basis"],
                source_page=page,
                source_sheet=sheet,
                source_cell_range=cell_range,
                source_text=" | ".join(values),
                confidence_label=confidence,
                notes="; ".join(notes),
                needs_unit_basis=parsed["needs_unit_basis"],
                from_table=True,
            ))
        return found

    @staticmethod
    def _header(grid) -> tuple[int | None, dict]:
        for index, row in enumerate(grid[:3]):
            values = [("" if cell is None else str(cell)).strip() for cell in row]
            joined = " ".join(values)
            if HEADER_FEE.search(joined) and (HEADER_AMOUNT.search(joined) or HEADER_UNIT.search(joined)):
                columns = {}
                for col, value in enumerate(values):
                    folded = value.casefold()
                    if HEADER_FEE.search(folded) and "amount" not in folded and "unit" not in folded:
                        columns.setdefault("name", col)
                    elif HEADER_UNIT.search(folded) and "amount" not in folded:
                        columns["unit"] = col
                    elif HEADER_AMOUNT.search(folded) and "unit" not in folded:
                        columns.setdefault("amount", col)
                if "name" not in columns:
                    columns["name"] = 0
                if "amount" not in columns and len(values) > 1:
                    columns["amount"] = len(values) - 1
                return index, columns
        return None, {"name": 0, "amount": -1}

    @staticmethod
    def _row_parts(values, columns) -> tuple[str, str, str]:
        name_col = columns.get("name", 0)
        amount_col = columns.get("amount", -1)
        unit_col = columns.get("unit")
        name = values[name_col] if 0 <= name_col < len(values) else (values[0] if values else "")
        amount_text = ""
        if amount_col == -1:
            amount_text = values[-1] if values else ""
        elif 0 <= amount_col < len(values):
            amount_text = values[amount_col]
        unit_text = values[unit_col] if unit_col is not None and 0 <= unit_col < len(values) else ""
        if not unit_text:
            unit_text = " ".join(values)
        if name == amount_text and len(values) > 1:
            name = values[0]
        return name, amount_text, unit_text

    @staticmethod
    def _from_text_tables(pages, existing: list[FoundFee]) -> list[FoundFee]:
        """Read fee rows from page text when a drawn table is stored as lines."""
        found = []
        taken = {NameNorm.alias_key(item.name_as_written) for item in existing}
        row_re = re.compile(
            r"^(.+?)\s+(\$\s*[\d,]+(?:\.\d+)?|\d+(?:\.\d+)?%|included|no charge|n/c|at cost)\s+(.+)$",
            re.IGNORECASE,
        )
        for page in pages:
            lines = [line.strip() for line in (page.get("body") or "").splitlines() if line.strip()]
            in_table = False
            group = ""
            for line in lines:
                if re.search(r"\bfee\b.+\bamount\b|\bfee\b.+\bunit\b", line, re.IGNORECASE):
                    in_table = True
                    continue
                if not in_table:
                    if len(line) < 40 and not AmountRules.DOLLAR.search(line):
                        group = line
                    continue
                match = row_re.match(line)
                if not match:
                    continue
                name = match.group(1).strip()
                if NameNorm.alias_key(name) in taken:
                    continue
                parsed = AmountRules.parse(f"{match.group(2)} {match.group(3)}")
                notes = group if group and group.casefold() not in ("fee amount unit",) else ""
                found.append(FoundFee(
                    name_as_written=name,
                    amount_kind=parsed["amount_kind"],
                    amount=parsed["amount"],
                    amount_text=parsed["amount_text"],
                    unit_basis=parsed["unit_basis"],
                    source_page=page["page_number"],
                    source_text=line,
                    confidence_label="High" if parsed["amount"] is not None and parsed["unit_basis"] else "Medium",
                    notes=notes,
                    needs_unit_basis=parsed["needs_unit_basis"],
                    from_table=True,
                ))
                taken.add(NameNorm.alias_key(name))
        return found

    @staticmethod
    def _attach_group_notes(pages, found: list[FoundFee]) -> None:
        headings = []
        for page in pages:
            for line in (page.get("body") or "").splitlines():
                text = line.strip()
                if text and len(text) < 40 and not AmountRules.DOLLAR.search(text) and "fee amount" not in text.casefold():
                    headings.append(text)
        for item in found:
            if item.notes:
                continue
            for heading in headings:
                if heading.casefold() in ("office services", "core fees", "additional services"):
                    item.notes = heading
                    break

    @staticmethod
    def _from_tiers(pages, existing: list[FoundFee]) -> list[FoundFee]:
        found = []
        pending = []
        pending_pages = []
        heading = "Tiered fee"
        condition = ""
        for page in pages:
            lines = [line.strip() for line in (page.get("body") or "").splitlines() if line.strip()]
            # Also split table-like sentences that landed in one paragraph.
            expanded = []
            for line in lines:
                expanded.extend(part.strip() for part in re.split(r"\s*;\s*", line) if part.strip())
            for line in expanded:
                match = TIER_LINE.search(line)
                if match:
                    if not pending:
                        heading = FeeFinder._tier_heading(line, heading)
                    pending.append(FeeFinder._tier_from_match(match, len(pending) + 1))
                    if page["page_number"] not in pending_pages:
                        pending_pages.append(page["page_number"])
                    continue
                if pending and CONDITION.search(line):
                    condition = line
                    continue
                if pending:
                    found.append(FeeFinder._tier_fee(heading, pending, pending_pages, condition))
                    pending, pending_pages, condition = [], [], ""
                    heading = line if len(line) < 80 else "Tiered fee"
                elif len(line) < 80 and not AmountRules.DOLLAR.search(line):
                    heading = line
        if pending:
            found.append(FeeFinder._tier_fee(heading, pending, pending_pages, condition))
        return found

    @staticmethod
    def _tier_heading(line: str, fallback: str) -> str:
        before = TIER_LINE.split(line)[0].strip(" :-")
        return before or fallback

    @staticmethod
    def _tier_from_match(match, order: int) -> dict:
        if match.group(1):
            return {
                "lower_bound": AmountRules._decimal(match.group(1)),
                "upper_bound": AmountRules._decimal(match.group(2)),
                "rate": AmountRules._decimal(match.group(3)),
                "sort_order": order,
            }
        return {
            "lower_bound": AmountRules._decimal(match.group(4)),
            "upper_bound": None,
            "rate": AmountRules._decimal(match.group(5)),
            "sort_order": order,
        }

    @staticmethod
    def _tier_fee(heading, tiers, pages, condition) -> FoundFee:
        label = FeeFinder._tier_label(tiers)
        pages_text = ", ".join(str(number) for number in pages)
        notes = condition or ""
        if label:
            notes = "; ".join(part for part in (notes, label) if part)
        return FoundFee(
            name_as_written=heading or "Tiered fee",
            amount_kind="Percentage",
            amount=None,
            amount_text="",
            unit_basis="Percent of project cost",
            source_page=pages[0] if pages else None,
            source_pages=pages_text,
            source_text=heading,
            confidence_label="High",
            notes=notes,
            tiers=tiers,
            tier_label=label,
            from_table=True,
        )

    @staticmethod
    def _tier_label(tiers: list[dict]) -> str | None:
        ordered = sorted(tiers, key=lambda item: (item["lower_bound"] is None, item["lower_bound"] or 0))
        overlap = False
        gap = False
        for left, right in zip(ordered, ordered[1:]):
            if left["upper_bound"] is None or right["lower_bound"] is None:
                continue
            if left["upper_bound"] > right["lower_bound"]:
                overlap = True
            elif left["upper_bound"] < right["lower_bound"]:
                gap = True
        if overlap:
            return "Tiers overlap"
        if gap:
            return "Gap between tiers"
        return None

    @staticmethod
    def _from_sentences(pages, existing: list[FoundFee]) -> list[FoundFee]:
        found = []
        taken = {(NameNorm.alias_key(item.name_as_written), None if item.amount is None else str(item.amount),
                  item.source_page) for item in existing}
        taken_names = {NameNorm.alias_key(item.name_as_written) for item in existing if item.from_table}
        for page in pages:
            body = page.get("body") or ""
            chunks = []
            for line in body.splitlines():
                chunks.extend(SENTENCE_SPLIT.split(line))
            for chunk in chunks:
                text = " ".join(chunk.split())
                if not text or TIER_LINE.search(text):
                    continue
                if not FEE_WORDS.search(text):
                    continue
                parsed = AmountRules.parse(text)
                if parsed["amount"] is None and parsed["amount_kind"] not in ("At cost", "Included / no charge"):
                    continue
                name = FeeFinder._sentence_name(text)
                item = FoundFee(
                    name_as_written=name,
                    amount_kind=parsed["amount_kind"],
                    amount=parsed["amount"],
                    amount_text=parsed["amount_text"],
                    unit_basis=parsed["unit_basis"],
                    source_page=page["page_number"],
                    source_text=text,
                    confidence_label="Medium" if parsed["unit_basis"] and parsed["amount"] is not None else "Low",
                    notes=parsed["notes"] or ("Needs unit basis" if parsed["needs_unit_basis"] else ""),
                    needs_unit_basis=parsed["needs_unit_basis"],
                    from_table=False,
                )
                sentence_key = NameNorm.alias_key(item.name_as_written)
                if item.key()[:3] in taken or sentence_key in taken_names:
                    continue
                if any(sentence_key.startswith(name) or name.startswith(sentence_key)
                       for name in taken_names if name):
                    continue
                taken.add(item.key()[:3])
                found.append(item)
        return found

    @staticmethod
    def _sentence_name(text: str) -> str:
        cut = re.split(r"\b(?:is|are|will be|shall be|billed at|charged at)\b", text, maxsplit=1, flags=re.IGNORECASE)
        name = cut[0].strip(" :-")
        name = re.sub(r"^(the)\s+", "", name, flags=re.IGNORECASE).strip()
        name = re.split(r"\s+\$|\s+\d", name, maxsplit=1)[0].strip()
        return name or text[:80]

    @staticmethod
    def _dedupe(found: list[FoundFee]) -> list[FoundFee]:
        ranked = sorted(found, key=lambda item: (item.amount is None, not item.from_table))
        kept = []
        seen = set()
        for item in ranked:
            name_key = NameNorm.alias_key(item.name_as_written)
            page_key = (name_key, item.source_page, item.source_cell_range)
            if page_key in seen:
                continue
            seen.add(page_key)
            kept.append(item)
        return kept

    @staticmethod
    def _tierish(values) -> bool:
        return bool(TIER_LINE.search(" ".join(values)))

    @staticmethod
    def _grid_key(grid) -> str:
        return json.dumps(grid, default=str)

    @staticmethod
    def _page_for_grid(pages, grid) -> int | None:
        needle = " ".join(str(cell) for row in grid[:2] for cell in row if cell).casefold()
        if not needle:
            return pages[0]["page_number"] if pages else 1
        for page in pages:
            if needle[:40] in (page.get("body") or "").casefold():
                return page["page_number"]
        return pages[0]["page_number"] if pages else 1


class FeeExtractor:
    @staticmethod
    def current_fees(conn, file_id: int):
        return all_rows(conn, """SELECT f.*, t.name AS fee_type_name, u.name AS unit_basis_name
                                   FROM fees f
                                   LEFT JOIN fee_types t ON t.id = f.fee_type_id
                                   LEFT JOIN unit_bases u ON u.id = f.unit_basis_id
                                  WHERE f.source_file_id=:id AND f.replaced_at IS NULL
                                  ORDER BY f.id""", id=file_id)

    @staticmethod
    def replace_proposed(conn, file_id: int) -> None:
        rows = all_rows(conn, """SELECT id FROM fees
                                  WHERE source_file_id=:id AND replaced_at IS NULL
                                    AND origin='extracted' AND staff_edited=false
                                    AND state='Proposed'
                                  FOR UPDATE""", id=file_id)
        moment = now()
        for row in rows:
            run(conn, "UPDATE fees SET replaced_at=:t WHERE id=:id", t=moment, id=row["id"])

    @staticmethod
    def save_found(conn, file_id: int, found: list[FoundFee]) -> int:
        saved = 0
        for item in found:
            if not item.name_as_written:
                continue
            unit_id = None
            if item.unit_basis:
                unit = one(conn, "SELECT id FROM unit_bases WHERE name=:n AND retired_at IS NULL", n=item.unit_basis)
                unit_id = None if unit is None else unit["id"]
            snapshot = {
                "name_as_written": item.name_as_written,
                "fee_type_id": None,
                "amount_kind": item.amount_kind,
                "amount": None if item.amount is None else str(item.amount),
                "amount_text": item.amount_text,
                "unit_basis_id": unit_id,
                "source_file_id": file_id,
                "source_page": item.source_page,
                "source_sheet": item.source_sheet,
                "source_cell_range": item.source_cell_range,
                "source_text": item.source_text,
                "confidence_label": item.confidence_label,
                "client_state": None,
                "tiers": [
                    {"lower_bound": None if t["lower_bound"] is None else str(t["lower_bound"]),
                     "upper_bound": None if t["upper_bound"] is None else str(t["upper_bound"]),
                     "rate": None if t["rate"] is None else str(t["rate"])}
                    for t in item.tiers
                ],
                "state": "Proposed",
            }
            row = one(conn, """INSERT INTO fees
                                 (name_as_written, fee_type_id, amount_kind, amount, amount_text, unit_basis_id,
                                  source_file_id, source_page, source_sheet, source_cell_range, source_text,
                                  confidence_label, client_state, as_read_snapshot, state, created_at,
                                  updated_at, notes, needs_unit_basis, tier_label, origin, staff_edited,
                                  source_pages)
                               VALUES (:name, NULL, :kind, :amount, :atext, :unit, :file, :page, :sheet, :cells,
                                       :source, :conf, NULL, CAST(:snap AS jsonb), 'Proposed', :t, :t, :notes,
                                       :need, :tier, 'extracted', false, :pages)
                               RETURNING id""",
                      name=item.name_as_written[:500], kind=item.amount_kind, amount=item.amount,
                      atext=item.amount_text, unit=unit_id, file=file_id, page=item.source_page,
                      sheet=item.source_sheet, cells=item.source_cell_range, source=item.source_text,
                      conf=item.confidence_label, snap=json.dumps(snapshot, default=str), t=now(),
                      notes=item.notes, need=item.needs_unit_basis, tier=item.tier_label,
                      pages=item.source_pages)
            FeeBook._save_tiers(conn, row["id"], item.tiers)
            FeeMatcher.apply(conn, row["id"])
            saved += 1
        return saved

    @staticmethod
    def count_current(conn, file_id: int) -> int:
        return scalar(conn, """SELECT count(*) FROM fees
                                WHERE source_file_id=:id AND replaced_at IS NULL""", id=file_id) or 0
