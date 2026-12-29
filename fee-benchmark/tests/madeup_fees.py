"""Programmatically generated made-up fee fixtures for Release 1B.

Nothing here is a real agreement, client, or fee.
"""
from __future__ import annotations

import io

from openpyxl import Workbook
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from madeup_docs import MadeUpDocs as MadeUpDocsHelper


TABLE_ROWS = [
    ("Management fee", "$1,200.00", "Per month"),
    ("Certified mailings", "$12.50", "Per letter"),
    ("Scans", "$0.25", "Per page"),
    ("Copies", "$0.15", "Per page"),
    ("Envelopes", "$0.40", "Per envelope"),
    ("Statements", "$1.10", "Per statement"),
    ("Coupon books", "$8.00", "Per book"),
    ("1099 processing", "$15.00", "Per 1099"),
    ("Meeting minutes draft and publish", "$75.00", "Per meeting"),
    ("After-hours non-emergency calls", "$40.00", "Per call"),
    ("Insurance claim management", "$90.00", "Per claim"),
    ("Payment at office / manual deposits", "$5.00", "Per payment"),
]


class MadeUpFees:
    @staticmethod
    def pdf_table(rows=None, title="Made-up fee schedule") -> bytes:
        rows = rows or TABLE_ROWS[:10]
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        pdf.setFont("Times-Roman", 14)
        pdf.drawString(72, 740, title)
        pdf.drawString(72, 720, "Maple Harbor Community Association sample for testing only.")
        MadeUpFees._draw_table(pdf, 72, 680, [("Fee", "Amount", "Unit")] + list(rows))
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def pdf_table_two_pages() -> bytes:
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        for number in range(1, 6):
            pdf.setFont("Times-Roman", 12)
            pdf.drawString(72, 720, f"Made-up filler page {number} with enough letters to read.")
            pdf.drawString(72, 700, "Maple Harbor Community Association sample agreement text.")
            pdf.showPage()
        pdf.setFont("Times-Roman", 14)
        pdf.drawString(72, 740, "Made-up fee table continued on the next page.")
        MadeUpFees._draw_table(pdf, 72, 700, [("Fee", "Amount", "Unit")] + list(TABLE_ROWS[:5]))
        pdf.showPage()
        pdf.setFont("Times-Roman", 14)
        pdf.drawString(72, 740, "Made-up fee table continued from the previous page.")
        MadeUpFees._draw_table(pdf, 72, 700, list(TABLE_ROWS[5:10]))
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def pdf_group_headings() -> bytes:
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        pdf.setFont("Times-Roman", 14)
        pdf.drawString(72, 740, "Made-up grouped fee schedule")
        y = 700
        pdf.drawString(72, y, "Office services")
        y -= 24
        MadeUpFees._draw_table(pdf, 72, y, [("Fee", "Amount", "Unit"), TABLE_ROWS[1], TABLE_ROWS[2]])
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def pdf_unit_amount_columns() -> bytes:
        return MadeUpFees.pdf_table(TABLE_ROWS[:3], "Made-up Fee Unit Amount columns")

    @staticmethod
    def pdf_non_fee_table() -> bytes:
        rows = [("Board member", "Role", "Term"), ("Alex Sample", "Chair", "2024"),
                ("Riley Sample", "Treasurer", "2025")]
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        pdf.setFont("Times-Roman", 14)
        pdf.drawString(72, 740, "Made-up board roster, not a fee table.")
        pdf.drawString(72, 720, "Maple Harbor Community Association sample for testing only.")
        MadeUpFees._draw_table(pdf, 72, 680, rows)
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def pdf_sentences(lines: list[str]) -> bytes:
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        pdf.setFont("Times-Roman", 12)
        y = 740
        pdf.drawString(72, y, "Maple Harbor Community Association made-up agreement.")
        y -= 24
        for line in lines:
            pdf.drawString(72, y, line)
            y -= 20
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def pdf_tiers(lines: list[str], pages_before: int = 0) -> bytes:
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        for number in range(pages_before):
            pdf.setFont("Times-Roman", 12)
            pdf.drawString(72, 720, f"Made-up filler page {number + 1} with enough letters to read.")
            pdf.drawString(72, 700, "Maple Harbor Community Association sample agreement text.")
            pdf.showPage()
        pdf.setFont("Times-Roman", 12)
        y = 740
        pdf.drawString(72, y, "Capital project coordination fee")
        y -= 24
        for line in lines:
            pdf.drawString(72, y, line)
            y -= 20
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def pdf_tiers_two_pages() -> bytes:
        buf = io.BytesIO()
        pdf = canvas.Canvas(buf, pagesize=letter)
        for number in range(7):
            pdf.setFont("Times-Roman", 12)
            pdf.drawString(72, 720, f"Made-up filler page {number + 1} with enough letters to read.")
            pdf.drawString(72, 700, "Maple Harbor Community Association sample agreement text.")
            pdf.showPage()
        pdf.setFont("Times-Roman", 12)
        pdf.drawString(72, 740, "Capital project coordination fee")
        pdf.drawString(72, 710, "$1,000 to $2,000: 10%")
        pdf.drawString(72, 690, "$2,000 to $5,000: 8%")
        pdf.showPage()
        pdf.drawString(72, 740, "$5,000 and over: 5%")
        pdf.drawString(72, 710, "This made-up page keeps enough letters to read the scan.")
        pdf.save()
        return buf.getvalue()

    @staticmethod
    def xlsx_fees(sheet="Fees") -> bytes:
        book = Workbook()
        page = book.active
        page.title = sheet
        page["A3"] = "Fee"
        page["B3"] = "Amount"
        page["C3"] = "Unit"
        page["D3"] = "Note"
        values = TABLE_ROWS[0]
        page["A4"] = values[0]
        page["B4"] = values[1]
        page["C4"] = values[2]
        page["D4"] = "made-up"
        buf = io.BytesIO()
        book.save(buf)
        return buf.getvalue()

    @staticmethod
    def docx_table(rows=None, title="Maple Harbor made-up fee table for testing.") -> bytes:
        from docx import Document

        rows = rows or TABLE_ROWS[:10]
        doc = Document()
        doc.add_paragraph(title)
        table = doc.add_table(rows=1 + len(rows), cols=3)
        table.cell(0, 0).text = "Fee"
        table.cell(0, 1).text = "Amount"
        table.cell(0, 2).text = "Unit"
        for index, row in enumerate(rows, start=1):
            table.cell(index, 0).text = row[0]
            table.cell(index, 1).text = row[1]
            table.cell(index, 2).text = row[2]
        buf = io.BytesIO()
        doc.save(buf)
        return buf.getvalue()

    @staticmethod
    def similar_text_pdf(seed: str, extra: str = "") -> bytes:
        words = (
            "Maple Harbor Community Association made-up management agreement for local testing only. "
            "The association keeps sample records and sample notices for the made-up community. "
            "This wording exists so two files can share almost the same five word groups. "
            "The manager files sample notices and sample records for the made-up community. "
            "The association keeps sample records and sample notices for the made-up community. "
        )
        return MadeUpFees.pdf_sentences([words, words, extra or "Closing made-up line for the file."])

    @staticmethod
    def different_text_pdf() -> bytes:
        return MadeUpFees.pdf_sentences([
            "Oak Test LLC sample proposal for a different made-up community.",
            "The vendor lists unrelated office supplies and a sample calendar.",
            "No shared fee schedule appears in this made-up file.",
        ])

    @staticmethod
    def first_page_agreement() -> bytes:
        return MadeUpFees.pdf_sentences([
            "Management Agreement",
            "This made-up agreement is signed below.",
            "Signature: ______________________",
            "In witness whereof the parties sign this sample page.",
        ])

    @staticmethod
    def dated_pdf(line: str) -> bytes:
        return MadeUpFees.pdf_sentences([line, "Maple Harbor Community Association made-up agreement."])

    @staticmethod
    def margin_notes_original() -> bytes:
        import random
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            print_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
            hand_font = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", 46)
        except OSError:
            print_font = ImageFont.load_default()
            hand_font = print_font
        y = 220
        for line in (
            "Printed heading on a made-up page.",
            "These printed letters stay readable.",
            "Printed board note for the file.",
            "The manager keeps every printed word.",
        ):
            draw.text((300, y), line, fill=(0, 0, 0), font=print_font)
            y += 70
        rnd = random.Random(3)
        y = 500
        for word in ("margin", "note", "owner"):
            cursor = 1120
            for char in word:
                glyph = Image.new("RGBA", (60, 80), (0, 0, 0, 0))
                glyph_draw = ImageDraw.Draw(glyph)
                glyph_draw.text((4, 4), char, fill=(25, 25, 25, 255), font=hand_font)
                glyph = glyph.rotate(rnd.randint(-16, 16), expand=True, resample=Image.BICUBIC)
                image.paste(glyph, (cursor, y + rnd.randint(-6, 8)), glyph)
                cursor += 22
            y += 78
        return MadeUpDocsHelper._images_to_pdf([image])

    @staticmethod
    def faint_page_footer() -> bytes:
        from PIL import Image, ImageDraw, ImageFont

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
        draw.text((640, 1500), "Page 7", fill=(190, 190, 190), font=small)
        return MadeUpDocsHelper._images_to_pdf([image])

    @staticmethod
    def header_logo_page() -> bytes:
        from PIL import Image, ImageDraw, ImageFont

        image = Image.new("RGB", (1400, 1600), "white")
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
        draw.ellipse((80, 30, 180, 120), outline=(0, 0, 0), width=4)
        draw.rectangle((95, 50, 165, 100), outline=(0, 0, 0), width=3)
        draw.text((220, 180), "Maple Harbor printed association scan page.", fill=(0, 0, 0), font=font)
        draw.text((220, 250), "These printed letters stay clear for local OCR.", fill=(0, 0, 0), font=font)
        draw.text((220, 320), "No handwritten note appears on this made-up page.", fill=(0, 0, 0), font=font)
        draw.text((220, 390), "The manager keeps every printed word on the page.", fill=(0, 0, 0), font=font)
        return MadeUpDocsHelper._images_to_pdf([image])

    @staticmethod
    def _draw_table(pdf, x, y, rows) -> None:
        col_w = (220, 120, 140)
        row_h = 18
        for r, row in enumerate(rows):
            top = y - r * row_h
            left = x
            for c, value in enumerate(row):
                pdf.rect(left, top - row_h, col_w[c], row_h, stroke=1, fill=0)
                pdf.setFont("Times-Roman", 9)
                pdf.drawString(left + 4, top - 13, str(value)[:34])
                left += col_w[c]


TABLE_ANSWER_KEY = {
    "table-a.pdf": [row[0] for row in TABLE_ROWS[:12]],
    "table-b.pdf": [row[0] for row in TABLE_ROWS[:12]],
    "table-c.docx": [row[0] for row in TABLE_ROWS[:12]],
    "table-d.docx": [row[0] for row in TABLE_ROWS[:12]],
    "table-e.xlsx": [row[0] for row in TABLE_ROWS[:12]],
}

SENTENCE_LINES = [
    "Reminder letters are billed at $25 per letter.",
    "The management fee is $1,200 per month.",
    "Certified mailings are charged at $12.50 per letter.",
    "Scans are billed at $0.25 per page.",
    "A meeting is billed at $75 per meeting.",
    "After hours calls are charged at $40 per call.",
]

SENTENCE_ANSWER_KEY = {
    "sent-a.pdf": SENTENCE_LINES,
    "sent-b.pdf": SENTENCE_LINES,
    "sent-c.pdf": SENTENCE_LINES,
    "sent-d.pdf": SENTENCE_LINES,
    "sent-e.pdf": SENTENCE_LINES,
}
