"""Original 1A handwriting and clean-page layouts, rebuilt as made-up fixtures.

Geometry and wording match gen_1a_handwriting_pages.py. Fonts are the same
Homemade Apple, Rock Salt, and Caveat faces used for those pages.
"""
from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from madeup_docs import MadeUpDocs

FONT_DIR = Path(__file__).resolve().parent / "fonts"
LINES = [
    "The board of directors shall meet each quarter to review",
    "the annual budget and the reserve study for the community.",
    "Notices are delivered to every owner by regular mail or",
    "electronic delivery when the owner has given consent.",
    "The manager keeps records of all meetings and prepares",
    "monthly financial statements for review by the treasurer.",
    "Maintenance requests received after business hours are",
    "handled by the on call service according to this schedule.",
    "This paragraph is invented text written for the retest.",
]
LONG = [
    "The board of directors shall meet each quarter to review the annual budget",
    "and the reserve study for the community, and notices are delivered to every",
    "owner by regular mail or electronic delivery when the owner has given consent.",
    "The manager keeps records of all meetings and prepares monthly financial",
    "statements for review by the treasurer, and maintenance requests received",
    "after business hours are handled by the on call service under this schedule.",
]
PRINTED_WORDS = (
    "board", "directors", "quarter", "budget", "reserve", "community",
    "notices", "owner", "manager", "records", "meetings", "treasurer",
)
HW = "please waive parking permit renewal charges before summer begins again".split()


def _serif(size: int):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", size)


def _sans(size: int):
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", size)


def _hand_font(name: str, size: int):
    files = {
        "Homemade Apple": FONT_DIR / "HomemadeApple-Regular.ttf",
        "Rock Salt": FONT_DIR / "RockSalt-Regular.ttf",
        "Caveat": FONT_DIR / "Caveat.ttf",
    }
    return ImageFont.truetype(str(files[name]), size)


def _hand(im, x, y, text, font, size, ang):
    face = _hand_font(font, size)
    tile = Image.new("L", (int(face.getlength(text)) + 60, size * 3), 0)
    ImageDraw.Draw(tile).text((30, size // 2), text, fill=255, font=face)
    tile = tile.rotate(ang, expand=True)
    im.paste(40, (x, y), tile)


def _page(lines, size=30, x=120, y0=150, step=60):
    im = Image.new("L", (1275, 1650), 255)
    draw = ImageDraw.Draw(im)
    font = _serif(size)
    for i, line in enumerate(lines):
        draw.text((x, y0 + i * step), line, fill=0, font=font)
    return im, draw


def _long(x=70, n=18):
    im = Image.new("L", (1275, 1650), 255)
    draw = ImageDraw.Draw(im)
    font = _serif(22)
    lines = (LONG * 3)[:n]
    for i, line in enumerate(lines):
        draw.text((x, 330 + i * 50), line, fill=0, font=font)
    edge = x + max(font.getlength(line) for line in LONG)
    return im, draw, edge


def _pdf(im) -> bytes:
    return MadeUpDocs._images_to_pdf([im.convert("RGB")])


class HandwritingPages:
    """Original 1A page set used by CLI-US-FU-031-6."""

    @staticmethod
    def margin_original() -> bytes:
        im = Image.new("L", (1275, 1650), 255)
        draw = ImageDraw.Draw(im)
        font = _serif(22)
        for i, line in enumerate(LINES * 2):
            draw.text((80, 150 + i * 55), line, fill=0, font=font)
        _hand(im, 820, 300, "too expensive", "Rock Salt", 30, 5)
        _hand(im, 820, 600, "ask treasurer", "Homemade Apple", 30, -4)
        _hand(im, 820, 900, "remove clause", "Caveat", 44, 3)
        return _pdf(im)

    @staticmethod
    def margin_close() -> bytes:
        im, _draw, edge = _long()
        _hand(im, int(edge) - 15, 450, "too costly", "Rock Salt", 22, 4)
        _hand(im, int(edge) - 15, 850, "ask board", "Homemade Apple", 24, -3)
        return _pdf(im)

    @staticmethod
    def other_handwriting() -> dict[str, bytes]:
        pages = {}
        im, draw = _page(LINES[:4])
        random.seed(7)
        face = _hand_font("Homemade Apple", 44)
        for i in range(12):
            draw.text((120 + random.randint(0, 40), 480 + i * 85),
                      " ".join(HW[(i * 3 + k) % 10] for k in range(3)), fill=40, font=face)
        pages["hand2.pdf"] = _pdf(im)

        random.seed(3)
        images = []
        for font_name in ("Homemade Apple", "Rock Salt", "Caveat"):
            face = _hand_font(font_name, 40)
            im, _draw = _page(LINES[:5])
            for i in range(6):
                x = 130
                for k in range(3):
                    word = HW[(i * 3 + k) % 10]
                    tile = Image.new("L", (420, 110), 0)
                    ImageDraw.Draw(tile).text((10, 20), word, fill=255, font=face)
                    tile = tile.rotate(random.uniform(-8, 8), expand=False)
                    im.paste(50, (x, 560 + i * 140 + random.randint(-15, 15)), tile)
                    x += 330
            images.append(im.convert("RGB"))
        pages["hand3.pdf"] = MadeUpDocs._images_to_pdf(images)

        im, _draw = _page(LINES[:8] + ["", "Signed on behalf of the association:"])
        _hand(im, 160, 800, "Jordan Whitfield", "Homemade Apple", 56, 6)
        pages["sig.pdf"] = _pdf(im)

        im = Image.new("L", (1275, 1650), 255)
        draw = ImageDraw.Draw(im)
        font = _serif(22)
        for i, line in enumerate(LINES * 2):
            draw.text((80, 200 + i * 55), line, fill=0, font=font)
        _hand(im, 820, 300, "too expensive", "Homemade Apple", 30, 5)
        _hand(im, 820, 700, "ask treasurer", "Homemade Apple", 30, -4)
        pages["margin2.pdf"] = _pdf(im)

        im = Image.new("L", (1275, 1650), 255)
        draw = ImageDraw.Draw(im)
        font = _serif(22)
        for i, line in enumerate(LINES * 2):
            draw.text((80, 200 + i * 55), line, fill=0, font=font)
        _hand(im, 150, 20, "too expensive please waive", "Homemade Apple", 36, 2)
        _hand(im, 150, 1300, "remove this clause", "Rock Salt", 36, -2)
        pages["margin3.pdf"] = _pdf(im)
        pages["marginrepo.pdf"] = MadeUpDocs.handwriting_margin_pdf()
        return pages

    @staticmethod
    def faint_page7() -> bytes:
        """Original 1A ff_footer.pdf: black centered Page 7."""
        im, draw, _edge = _long(150)
        draw.text((600, 1560), "Page 7", fill=0, font=_sans(22))
        return _pdf(im)

    @staticmethod
    def amounts_column() -> bytes:
        im, draw, _edge = _long(100, 8)
        font = _serif(22)
        for index, name in enumerate(("Postage", "Copies", "Notices", "Scans")):
            draw.text((100, 800 + index * 60), name, fill=0, font=font)
            draw.text((1110, 800 + index * 60), "$%d.00" % (20 + index * 5), fill=0, font=font)
        return _pdf(im)

    @staticmethod
    def wide_amount_schedule() -> bytes:
        from PIL import Image, ImageDraw
        im = Image.new("L", (1275, 1650), 255)
        draw = ImageDraw.Draw(im)
        font = _serif(24)
        for index, name in enumerate(("Postage", "Copies", "Notices", "Scans", "Statements", "Envelopes")):
            draw.text((80, 400 + index * 50), name + " service charge for the association", fill=0, font=font)
            draw.text((1080, 400 + index * 50), "$%d.50" % (20 + index * 5), fill=0, font=font)
        return _pdf(im)

    @staticmethod
    def uneven(seed: int) -> bytes:
        from PIL import ImageFilter
        settings = {0: (0.5, 0.4), 1: (0.6, 0.42), 2: (0.45, 0.38)}
        blur, scale = settings[seed]
        random.seed(seed if seed < 2 else 2)
        im, _draw = _page(LINES * 2)
        for index in (3, 8, 12):
            box = (100, 140 + index * 60, 1200, 200 + index * 60)
            crop = im.crop(box)
            small = crop.resize((int(crop.size[0] * scale), int(crop.size[1] * scale)))
            small = small.filter(ImageFilter.GaussianBlur(blur))
            pixels = small.load()
            for _ in range(int(small.size[0] * small.size[1] * 0.04)):
                pixels[random.randrange(small.size[0]), random.randrange(small.size[1])] = random.choice((0, 90, 160, 255))
            im.paste(small.resize(crop.size), box)
        return _pdf(im)

    @staticmethod
    def contract_scan() -> bytes:
        lines = [
            "1. Term. This Agreement begins on January 1 and runs for",
            "one (1) year, unless ended under Section 8(b) or 9(a).",
            "2. Compensation. The Association shall pay the Manager",
            "a monthly fee of $1,250.00/month plus 5% of costs.",
            "3. Notices. Send notices to office@example.com or by mail",
            "to the address listed in Exhibit A, Suite 200-B.",
            "4. Either party may end this Agreement on written notice.",
        ]
        im, _draw = _page(lines * 2)
        return _pdf(im)

    @staticmethod
    def blurred_scan() -> bytes:
        from PIL import ImageFilter
        im, _draw = _page(LINES * 2)
        return _pdf(im.filter(ImageFilter.GaussianBlur(1.8)))

    @staticmethod
    def clean_side() -> bytes:
        return MadeUpDocs.clean_margin_print_pdf("footer-number")

    @staticmethod
    def logo() -> bytes:
        im, draw, _edge = _long(150)
        draw.ellipse((60, 50, 170, 160), outline=0, width=8)
        draw.polygon([(115, 70), (150, 135), (80, 135)], fill=0)
        draw.text((190, 90), "Invented Company", fill=0, font=_sans(22))
        return _pdf(im)

    @staticmethod
    def other_clean() -> dict[str, bytes]:
        pages = {}
        sans = _sans(22)
        builders = {
            "ff_footer2.pdf": lambda d: d.text((600, 1560), "7", fill=0, font=sans),
            "ff_footer3.pdf": lambda d: d.text((560, 1560), "Page 7 of 12", fill=0, font=sans),
            "ff_sidenum.pdf": lambda d: d.text((1190, 700), "12", fill=0, font=sans),
            "ff_header.pdf": lambda d: d.text((150, 60), "Invented Management Agreement - Running Header", fill=0, font=sans),
            "ff_section.pdf": lambda d: d.text((50, 500), "§ 3.2", fill=0, font=sans),
            "ff_stamp.pdf": lambda d: (d.rectangle((950, 50, 1200, 150), outline=0, width=4),
                                       d.text((990, 85), "RECEIVED", fill=0, font=sans)),
            "ff_x_border.pdf": lambda d: d.rectangle((40, 40, 1235, 1610), outline=0, width=3),
        }
        for name, painter in builders.items():
            im, draw, _edge = _long(150)
            painter(draw)
            pages[name] = _pdf(im)
        return pages
