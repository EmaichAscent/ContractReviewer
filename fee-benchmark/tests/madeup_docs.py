"""Programmatically generated made-up documents for Release 1A tests.

Nothing here is a real agreement. Names, fees, and sentences are invented.
"""
from __future__ import annotations

import io
import struct
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


WORDS = [
    "Maple", "Harbor", "Community", "Association", "sample", "fee", "schedule",
    "for", "made", "up", "testing", "only", "and", "not", "a", "real", "contract",
]


class MadeUpDocs:
    @staticmethod
    def text_pdf(pages: int = 1, prefix: str = "Made-up page") -> bytes:
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        for number in range(1, pages + 1):
            pdf.setFont("Times-Roman", 14)
            pdf.drawString(72, 720, f"{prefix} {number} of {pages}.")
            pdf.drawString(72, 700, "Maple Harbor Community Association sample fee schedule.")
            pdf.drawString(72, 680, "This sentence exists only so the page has enough letters.")
            pdf.showPage()
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def password_pdf(password: str = "made-up-secret") -> bytes:
        raw = MadeUpDocs.text_pdf(1, "Locked page")
        reader = PdfReader(io.BytesIO(raw))
        writer = PdfWriter()
        writer.append(reader)
        writer.encrypt(password)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    @staticmethod
    def corrupt_pdf() -> bytes:
        return b"%PDF-1.4\nthis is not a readable made-up pdf\n"

    @staticmethod
    def image_pdf(pages: int = 1, text: str = "Maple Harbor scanned fee page",
                  rotate: int = 0, handwriting: bool = False, faint: bool = False) -> bytes:
        images = []
        for number in range(1, pages + 1):
            images.append(MadeUpDocs._scan_image(f"{text} {number}", rotate, handwriting, faint))
        raw = MadeUpDocs._images_to_pdf(images)
        if not rotate:
            return raw
        reader = PdfReader(io.BytesIO(raw))
        writer = PdfWriter()
        for page in reader.pages:
            page.rotate(rotate)
            writer.add_page(page)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    @staticmethod
    def mixed_pdf() -> bytes:
        text = MadeUpDocs.text_pdf(3, "Text page")
        scan = MadeUpDocs.image_pdf(2, "Image only page")
        writer = PdfWriter()
        writer.append(PdfReader(io.BytesIO(text)))
        writer.append(PdfReader(io.BytesIO(scan)))
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    @staticmethod
    def blank_scan_pdf() -> bytes:
        image = Image.new("RGB", (800, 1000), "white")
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def _scan_image(text: str, rotate: int, handwriting: bool, faint: bool) -> Image.Image:
        image = Image.new("RGB", (1200, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 48)
        except OSError:
            font = ImageFont.load_default()
        fill = (180, 180, 180) if faint else (0, 0, 0)
        if handwriting:
            # Printed context so the file still has readable letters, plus strokes
            # that are not the made-up handwritten words.
            draw.text((80, 120), "Printed made-up heading for the association scan page.", fill=fill, font=font)
            draw.text((80, 180), "These printed letters keep the page above the empty-scan limit.", fill=fill, font=font)
            for i in range(28):
                x = 80 + (i * 37) % 900
                y = 280 + (i * 53) % 900
                draw.arc((x, y, x + 90, y + 40), 20, 200, fill=(40, 40, 40), width=3)
                draw.line((x, y + 20, x + 70, y + 55), fill=(30, 30, 30), width=2)
        else:
            draw.text((80, 200), text, fill=fill, font=font)
            draw.text((80, 280), "Sample association scan for local OCR testing.", fill=fill, font=font)
            draw.text((80, 360), "No real client information appears in this made-up page.", fill=fill, font=font)
            draw.text((80, 440), "The letters are printed clearly so local OCR can read them.", fill=fill, font=font)
        return image

    @staticmethod
    def _images_to_pdf(images: list[Image.Image]) -> bytes:
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        for image in images:
            tmp = io.BytesIO()
            image.save(tmp, format="PNG")
            tmp.seek(0)
            pdf.drawImage(ImageReader(tmp), 36, 36, width=540, height=720, preserveAspectRatio=True, mask="auto")
            pdf.showPage()
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def docx_table() -> bytes:
        from docx import Document

        doc = Document()
        doc.add_paragraph("Maple Harbor made-up fee table for testing.")
        table = doc.add_table(rows=4, cols=3)
        values = [
            ["Fee", "Amount", "Unit"],
            ["Management fee", "100", "Per month"],
            ["Tech fee", "25", "Per month"],
            ["Scan fee", "2", "Per page"],
        ]
        for r, row in enumerate(values):
            for c, value in enumerate(row):
                table.cell(r, c).text = value
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def html_table() -> str:
        return """<html><body>
<p>Maple Harbor made-up fee table for testing.</p>
<table border="1">
<tr><td>Fee</td><td>Amount</td><td>Unit</td></tr>
<tr><td>Management fee</td><td>100</td><td>Per month</td></tr>
<tr><td>Tech fee</td><td>25</td><td>Per month</td></tr>
<tr><td>Scan fee</td><td>2</td><td>Per page</td></tr>
</table>
</body></html>"""

    @staticmethod
    def office_from_html(target: str) -> bytes:
        import tempfile
        from feebench.reading import OfficeConvert

        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "table.html"
            src.write_text(MadeUpDocs.html_table(), encoding="utf-8")
            filt = "doc:MS Word 97" if target == "doc" else "docx:Office Open XML Text"
            converted = OfficeConvert._convert(src, Path(folder) / "out", filt)
            if converted is None:
                raise RuntimeError("LibreOffice could not build the made-up Word file")
            return converted.read_bytes()

    @staticmethod
    def docx_three_pages() -> bytes:
        from docx import Document

        doc = Document()
        doc.add_paragraph("Maple Harbor page one heading for the made-up agreement.")
        table = doc.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Fee"
        table.cell(0, 1).text = "Amount"
        table.cell(1, 0).text = "Scan fee"
        table.cell(1, 1).text = "2"
        doc.add_page_break()
        doc.add_paragraph("Second page unique marker ALPHA-TWO for the made-up file.")
        doc.add_page_break()
        doc.add_paragraph("Third page unique marker ALPHA-THREE for the made-up file.")
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def docx_tracked_two_pages() -> bytes:
        document = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>First page visible made-up sentence for the association.</w:t></w:r></w:p>
    <w:p><w:r><w:br w:type="page"/></w:r></w:p>
    <w:p><w:r><w:t>Second page accepted made-up fee line.</w:t></w:r></w:p>
    <w:p>
      <w:del w:id="2" w:author="Tester" w:date="2026-01-01T00:00:00Z">
        <w:r><w:delText>Deleted page two made-up fee line.</w:delText></w:r>
      </w:del>
    </w:p>
  </w:body>
</w:document>
"""
        return MadeUpDocs._docx_from_document_xml(document)

    @staticmethod
    def handwriting_pdf() -> bytes:
        import random

        image = Image.new("RGB", (1200, 1600), "white")
        printed = ImageDraw.Draw(image)
        try:
            print_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)
        except OSError:
            print_font = ImageFont.load_default()
        printed.text((80, 60), "Printed heading on a made-up association scan page.", fill=(0, 0, 0), font=print_font)
        printed.text((80, 110), "These printed letters keep the scan above the empty limit.", fill=(0, 0, 0), font=print_font)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", 54)
        except OSError:
            font = ImageFont.load_default()
        words = ["handwritten", "maple", "harbor", "fee", "note", "owner", "balance", "ledger"]
        rnd = random.Random(3)
        y = 180
        for word in words:
            x = 90
            for char in word:
                glyph = Image.new("RGBA", (70, 90), (0, 0, 0, 0))
                draw = ImageDraw.Draw(glyph)
                draw.text((8, 8), char, fill=(20, 20, 20, 255), font=font)
                glyph = glyph.rotate(rnd.randint(-18, 18), expand=True, resample=Image.BICUBIC)
                image.paste(glyph, (x, y + rnd.randint(-8, 10)), glyph)
                x += 28 + rnd.randint(-4, 6)
            y += 90
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def docx_xml(document_xml: str) -> bytes:
        return MadeUpDocs._docx_from_document_xml(document_xml)

    @staticmethod
    def docx_flow(paragraphs: list[str], breaks_before: set[int] | None = None) -> bytes:
        from docx import Document

        doc = Document()
        breaks_before = breaks_before or set()
        for index, text in enumerate(paragraphs):
            if index in breaks_before:
                doc.add_page_break()
            doc.add_paragraph(text)
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def docx_with_image_page() -> bytes:
        from docx import Document
        from docx.shared import Inches

        doc = Document()
        doc.add_paragraph("Maple Harbor cover text for the made-up Word file with enough letters.")
        doc.add_page_break()
        image = MadeUpDocs._scan_image("Scanned exhibit page inside Word", 0, False, False)
        tmp = io.BytesIO()
        image.save(tmp, format="PNG")
        tmp.seek(0)
        doc.add_picture(tmp, width=Inches(5.5))
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def fee_table_scan_pdf() -> bytes:
        image = Image.new("RGB", (1400, 1800), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40)
        except OSError:
            font = ImageFont.load_default()
        lines = [
            "Maple Harbor printed fee schedule",
            "Management fee $1,250.00 per month",
            "Tech fee $75.50 per month",
            "Scan fee $0.25 per page",
            "Late fee 5% of the balance",
            "Statement date 03/15/2024",
            "Reserve contribution $300.00",
        ]
        y = 120
        for line in lines:
            draw.text((80, y), line, fill=(0, 0, 0), font=font)
            y += 80
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def handwriting_font_pdf(style: str = "italic", mixed: bool = False, margin: bool = False) -> bytes:
        import random

        fonts = {
            "italic": "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
            "sans-italic": "/usr/share/fonts/truetype/croscore/Arimo-Italic.ttf",
            "serif-italic": "/usr/share/fonts/truetype/croscore/Tinos-Italic.ttf",
            "mono-italic": "/usr/share/fonts/truetype/croscore/Cousine-Italic.ttf",
        }
        image = Image.new("RGB", (1200, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            print_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)
            hand_font = ImageFont.truetype(fonts.get(style, fonts["italic"]), 52)
        except OSError:
            print_font = ImageFont.load_default()
            hand_font = print_font
        draw.text((70, 50), "Printed heading on a made-up association scan page.", fill=(0, 0, 0), font=print_font)
        draw.text((70, 100), "These printed letters keep the scan above the empty limit.", fill=(0, 0, 0), font=print_font)
        words = ["handwritten", "maple", "harbor", "signature", "owner", "balance", "ledger", "note"]
        if mixed:
            words = ["signature", "owner"] if not margin else ["margin", "note", "owner"]
            draw.text((70, 180), "Printed board note for the made-up association file.", fill=(0, 0, 0), font=print_font)
        rnd = random.Random(sum(ord(ch) for ch in style) + (1 if mixed else 0))
        y = 260 if mixed else 180
        for word in words:
            x = 90
            for char in word:
                glyph = Image.new("RGBA", (70, 90), (0, 0, 0, 0))
                glyph_draw = ImageDraw.Draw(glyph)
                glyph_draw.text((8, 8), char, fill=(25, 25, 25, 255), font=hand_font)
                glyph = glyph.rotate(rnd.randint(-22, 22), expand=True, resample=Image.BICUBIC)
                image.paste(glyph, (x, y + rnd.randint(-10, 12)), glyph)
                x += 26 + rnd.randint(-5, 7)
            y += 88
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def degraded_print_pdf() -> bytes:
        import random
        from PIL import ImageEnhance, ImageFilter

        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
        y = 70
        for number in range(1, 13):
            draw.text((70, y), f"Printed association sentence {number} keeps every made-up word on this scan page.",
                      fill=(80, 80, 80), font=font)
            y += 58
        image = image.filter(ImageFilter.GaussianBlur(2.8))
        image = ImageEnhance.Contrast(image).enhance(0.35)
        rnd = random.Random(4)
        pixels = image.load()
        for _ in range(4000):
            x = rnd.randrange(image.size[0])
            yy = rnd.randrange(image.size[1])
            pixels[x, yy] = (rnd.randrange(80, 180),) * 3
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def smudged_print_pdf() -> bytes:
        image = Image.new("RGB", (1400, 1800), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
        y = 80
        for number in range(1, 17):
            draw.text((60, y), f"Printed line {number} keeps every made-up association word on the scan.",
                      fill=(20, 20, 20), font=font)
            if number % 2 == 1:
                draw.line((50, y + 18, 1100, y + 22), fill=(90, 90, 90), width=7)
            y += 58
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def blurred_print_pdf(radius: float) -> bytes:
        from PIL import ImageFilter

        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
        y = 80
        for number in range(1, 11):
            draw.text((70, y), f"Printed blur line {number} keeps every made-up association word.",
                      fill=(0, 0, 0), font=font)
            y += 60
        if radius:
            image = image.filter(ImageFilter.GaussianBlur(radius))
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def heading_bold_pdf() -> bytes:
        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            heading = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 64)
            body = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 32)
        except OSError:
            heading = ImageFont.load_default()
            body = heading
        draw.text((70, 60), "Fee Schedule", fill=(0, 0, 0), font=heading)
        draw.text((70, 150), "Exhibit A", fill=(0, 0, 0), font=heading)
        y = 260
        for number in range(1, 8):
            draw.text((70, y), f"Bold printed body line {number} keeps every made-up association word.",
                      fill=(0, 0, 0), font=body)
            y += 55
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def even_degraded_pdf(blur: float = 1.4, contrast: float = 0.55, fill=(70, 70, 70)) -> bytes:
        from PIL import ImageEnhance, ImageFilter

        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
        y = 80
        for number in range(1, 11):
            draw.text((70, y), f"Even degraded line {number} keeps every made-up association word.",
                      fill=fill, font=font)
            y += 60
        image = image.filter(ImageFilter.GaussianBlur(blur))
        image = ImageEnhance.Contrast(image).enhance(contrast)
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def margin_note_pdf(side: str = "left", style: str = "italic") -> bytes:
        import random

        fonts = {
            "italic": "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
            "sans-italic": "/usr/share/fonts/truetype/croscore/Arimo-Italic.ttf",
            "serif-italic": "/usr/share/fonts/truetype/croscore/Tinos-Italic.ttf",
        }
        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            print_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
            hand_font = ImageFont.truetype(fonts.get(style, fonts["italic"]), 48)
        except OSError:
            print_font = ImageFont.load_default()
            hand_font = print_font
        printed = [
            "Printed heading on a made-up page.",
            "These printed letters stay readable.",
            "Printed board note for the file.",
            "The manager keeps every printed word.",
        ]
        y = 220
        for line in printed:
            draw.text((340, y), line, fill=(0, 0, 0), font=print_font)
            y += 70
        words = ["margin", "note", "owner"]
        rnd = random.Random(sum(ord(ch) for ch in side + style))
        x = 36 if side == "left" else 1080
        y = 520
        for word in words:
            cursor = x
            for char in word:
                glyph = Image.new("RGBA", (64, 84), (0, 0, 0, 0))
                glyph_draw = ImageDraw.Draw(glyph)
                glyph_draw.text((6, 6), char, fill=(25, 25, 25, 255), font=hand_font)
                glyph = glyph.rotate(rnd.randint(-18, 18), expand=True, resample=Image.BICUBIC)
                image.paste(glyph, (cursor, y + rnd.randint(-8, 10)), glyph)
                cursor += 24 + rnd.randint(-4, 6)
            y += 80
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def margin_note_beside_full_lines_pdf() -> bytes:
        import random

        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            print_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 32)
            hand_font = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", 44)
        except OSError:
            print_font = ImageFont.load_default()
            hand_font = print_font
        y = 180
        for number in range(1, 8):
            draw.text((80, y), f"Full width printed line {number} keeps every made-up association word.",
                      fill=(0, 0, 0), font=print_font)
            y += 70
        rnd = random.Random(11)
        y = 220
        for word in ("margin", "note", "owner"):
            cursor = 1180
            for char in word:
                glyph = Image.new("RGBA", (58, 76), (0, 0, 0, 0))
                glyph_draw = ImageDraw.Draw(glyph)
                glyph_draw.text((4, 4), char, fill=(25, 25, 25, 255), font=hand_font)
                glyph = glyph.rotate(rnd.randint(-16, 16), expand=True, resample=Image.BICUBIC)
                image.paste(glyph, (cursor, y + rnd.randint(-6, 8)), glyph)
                cursor += 22 + rnd.randint(-3, 5)
            y += 78
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def margin_note_header_footer_pdf(place: str = "top") -> bytes:
        import random

        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            print_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
            hand_font = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", 44)
        except OSError:
            print_font = ImageFont.load_default()
            hand_font = print_font
        y = 280
        for line in (
            "Printed heading on a made-up association scan page.",
            "These printed letters keep the scan above the empty limit.",
            "Printed board note for the made-up association file.",
            "The manager keeps every printed association word here.",
        ):
            draw.text((180, y), line, fill=(0, 0, 0), font=print_font)
            y += 70
        rnd = random.Random(5 if place == "top" else 9)
        cursor = 180
        note_y = 40 if place == "top" else 1480
        for char in "margin note":
            glyph = Image.new("RGBA", (58, 76), (0, 0, 0, 0))
            glyph_draw = ImageDraw.Draw(glyph)
            glyph_draw.text((4, 4), char, fill=(25, 25, 25, 255), font=hand_font)
            glyph = glyph.rotate(rnd.randint(-16, 16), expand=True, resample=Image.BICUBIC)
            image.paste(glyph, (cursor, note_y + rnd.randint(-4, 6)), glyph)
            cursor += 22 + rnd.randint(-3, 5)
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def clean_page_footer_pdf() -> bytes:
        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
            small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
        except OSError:
            font = ImageFont.load_default()
            small = font
        draw.text((220, 180), "Maple Harbor printed association scan page.", fill=(0, 0, 0), font=font)
        draw.text((220, 250), "These printed letters stay clear for local OCR.", fill=(0, 0, 0), font=font)
        draw.text((220, 320), "No handwritten note appears on this made-up page.", fill=(0, 0, 0), font=font)
        draw.text((220, 390), "The manager keeps every printed word on the page.", fill=(0, 0, 0), font=font)
        draw.text((640, 1500), "Page 7", fill=(0, 0, 0), font=small)
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def clean_margin_print_pdf(kind: str) -> bytes:
        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
            small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
        except OSError:
            font = ImageFont.load_default()
            small = font
        draw.text((220, 180), "Maple Harbor printed association scan page.", fill=(0, 0, 0), font=font)
        draw.text((220, 250), "These printed letters stay clear for local OCR.", fill=(0, 0, 0), font=font)
        draw.text((220, 320), "No handwritten note appears on this made-up page.", fill=(0, 0, 0), font=font)
        draw.text((220, 390), "The manager keeps every printed word on the page.", fill=(0, 0, 0), font=font)
        if kind == "footer-number":
            draw.text((680, 1500), "12", fill=(0, 0, 0), font=small)
        elif kind == "margin-number":
            draw.text((1280, 280), "12", fill=(0, 0, 0), font=small)
        elif kind == "header-footer":
            draw.text((220, 40), "Maple Harbor running header", fill=(0, 0, 0), font=small)
            draw.text((220, 1520), "Made-up footer for the association file", fill=(0, 0, 0), font=small)
        elif kind == "side-heading":
            draw.text((40, 250), "§ 3.2", fill=(0, 0, 0), font=small)
        elif kind == "stamp":
            draw.rectangle((1080, 30, 1320, 110), outline=(0, 0, 0), width=3)
            draw.text((1100, 52), "FILED", fill=(0, 0, 0), font=small)
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def docx_trailing_stars() -> bytes:
        from docx import Document

        doc = Document()
        doc.add_paragraph("First page ends with a made-up closing mark and enough letters.")
        doc.add_paragraph("***")
        doc.add_page_break()
        doc.add_paragraph("Second page starts with enough made-up letters to read.")
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def docx_leading_section() -> bytes:
        from docx import Document

        doc = Document()
        doc.add_paragraph("§ First page keeps the leading section mark and enough letters.")
        doc.add_page_break()
        doc.add_paragraph("§ Second page also starts with a section mark and enough letters.")
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def docx_punctuation() -> bytes:
        from docx import Document

        doc = Document()
        doc.add_paragraph("Owner's fee is $1,250.00 (see schedule A & B) — café rate.")
        doc.add_paragraph("Second paragraph keeps its own break on this made-up page.")
        doc.add_page_break()
        doc.add_paragraph("Next page marker PAGE-TWO stays separate.")
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def contract_markup_scan_pdf() -> bytes:
        image = Image.new("RGB", (1400, 1800), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40)
        except OSError:
            font = ImageFont.load_default()
        lines = [
            "1. The association shall keep the made-up records.",
            "(a) A member may inspect the records.",
            "8(b) The manager sends the annual notice.",
            "§ 3.2 The reserve balance is $1,250.00.",
            "The rate is $2.50/unit and $0.25/page.",
            "A late fee of 5% applies after the due date.",
        ]
        y = 120
        for line in lines:
            draw.text((70, y), line, fill=(0, 0, 0), font=font)
            y += 90
        return MadeUpDocs._images_to_pdf([image])

    @staticmethod
    def handwriting_margin_pdf(style: str = "italic") -> bytes:
        return MadeUpDocs.handwriting_font_pdf(style, mixed=True, margin=True)

    @staticmethod
    def docx_plain(text: str = "Maple Harbor made-up agreement text for page matching.") -> bytes:
        from docx import Document

        doc = Document()
        doc.add_paragraph(text)
        doc.add_paragraph("Second paragraph so the Word file has enough letters to read.")
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def docx_tracked() -> bytes:
        document = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>Visible made-up sentence for the association.</w:t></w:r></w:p>
    <w:p>
      <w:ins w:id="1" w:author="Tester" w:date="2026-01-01T00:00:00Z">
        <w:r><w:t>Inserted made-up fee line.</w:t></w:r>
      </w:ins>
    </w:p>
    <w:p>
      <w:del w:id="2" w:author="Tester" w:date="2026-01-01T00:00:00Z">
        <w:r><w:delText>Deleted made-up fee line.</w:delText></w:r>
      </w:del>
    </w:p>
  </w:body>
</w:document>
"""
        return MadeUpDocs._docx_from_document_xml(document)

    @staticmethod
    def _docx_from_document_xml(document_xml: str) -> bytes:
        content_types = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""
        rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("[Content_Types].xml", content_types)
            archive.writestr("_rels/.rels", rels)
            archive.writestr("word/document.xml", document_xml)
        return buf.getvalue()

    @staticmethod
    def xlsx_three_sheets() -> bytes:
        from openpyxl import Workbook

        book = Workbook()
        first = book.active
        first.title = "Fees"
        first["A1"] = "Fee"
        first["B1"] = "Amount"
        first["A4"] = "Management fee"
        first["B4"] = 100
        first["C4"] = "Per month"
        first["D4"] = "Maple"
        second = book.create_sheet("Notes")
        second["A1"] = "Made-up note"
        hidden = book.create_sheet("Secret")
        hidden["A1"] = "Hidden made-up value"
        hidden.sheet_state = "hidden"
        buf = io.BytesIO()
        book.save(buf)
        return buf.getvalue()

    @staticmethod
    def xlsx_formula() -> bytes:
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "Calc"
        sheet["A1"] = 10
        sheet["A2"] = 15
        sheet["A3"] = "=A1+A2"
        buf = io.BytesIO()
        book.save(buf)
        raw = buf.getvalue()
        return MadeUpDocs._recalc_xlsx(raw)

    @staticmethod
    def xlsx_merged() -> bytes:
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "Merged"
        sheet["A1"] = "Merged made-up heading"
        sheet.merge_cells("A1:C1")
        sheet["A2"] = "Row two"
        buf = io.BytesIO()
        book.save(buf)
        return buf.getvalue()

    @staticmethod
    def xlsx_empty() -> bytes:
        from openpyxl import Workbook

        book = Workbook()
        book.active.title = "Empty"
        buf = io.BytesIO()
        book.save(buf)
        return buf.getvalue()

    @staticmethod
    def encrypted_office() -> bytes:
        return CfbOneStream.build("EncryptedPackage", b"made-up-encrypted-package")

    @staticmethod
    def corrupt_doc() -> bytes:
        from ole_sample import OleSample

        # A compound file named as Word, but not a readable Word document.
        return OleSample.doc(b"made-up-corrupt-not-a-word-document")

    @staticmethod
    def _recalc_xlsx(raw: bytes) -> bytes:
        import tempfile
        from feebench.reading import OfficeConvert

        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "formula.xlsx"
            src.write_bytes(raw)
            out = Path(folder) / "out"
            converted = OfficeConvert._convert(src, out, "xlsx")
            if converted and converted.exists():
                return converted.read_bytes()
        return raw


class CfbOneStream:
    """A tiny OLE compound file with one named stream, used as a made-up password-protected Office file."""

    @staticmethod
    def build(name: str, payload: bytes) -> bytes:
        sector = 512
        payload = payload + b"\x00" * ((sector - (len(payload) % sector)) % sector)
        if not payload:
            payload = b"\x00" * sector
        # sectors: 0 FAT, 1 directory, 2+ data
        data_sectors = len(payload) // sector
        fat = [0xFFFFFFFD, 0xFFFFFFFE]  # FATSECT, ENDOFCHAIN for directory
        for i in range(data_sectors):
            fat.append(0xFFFFFFFE if i == data_sectors - 1 else 3 + i)
        while len(fat) < sector // 4:
            fat.append(0xFFFFFFFF)
        header = bytearray(sector)
        header[0:8] = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
        struct.pack_into("<HHHHHH", header, 24, 0x003E, 3, 0xFFFE, 9, 6, 0)
        struct.pack_into("<IIIIIIII", header, 40, 0, 1, 1, 0, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE)
        struct.pack_into("<I", header, 76, 0)  # first FAT sector
        for i in range(1, 109):
            struct.pack_into("<I", header, 76 + 4 * i, 0xFFFFFFFF)
        directory = bytearray(sector)
        CfbOneStream._dir_entry(directory, 0, "Root Entry", 5, child=1)
        CfbOneStream._dir_entry(directory, 1, name, 2, start=2, size=len(payload))
        fat_bytes = b"".join(struct.pack("<I", value) for value in fat)
        return bytes(header) + fat_bytes + bytes(directory) + payload

    @staticmethod
    def _dir_entry(directory: bytearray, index: int, name: str, kind: int,
                   child: int = 0xFFFFFFFF, start: int = 0xFFFFFFFE, size: int = 0) -> None:
        offset = index * 128
        encoded = name.encode("utf-16le") + b"\x00\x00"
        directory[offset:offset + len(encoded)] = encoded
        struct.pack_into("<H", directory, offset + 64, len(encoded))
        directory[offset + 66] = kind
        directory[offset + 67] = 1
        struct.pack_into("<III", directory, offset + 68, 0xFFFFFFFF, 0xFFFFFFFF, child)
        struct.pack_into("<I", directory, offset + 116, start)
        struct.pack_into("<I", directory, offset + 120, size)
