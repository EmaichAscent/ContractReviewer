"""Classification and contract-date suggestions (CLI-US-019, CLI-US-020).

Suggestions use plain rules, are never applied automatically, and never suggest
a location from agreement text.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from . import audit
from .db import all_rows, one, run
from .records import Classification, ContractDate, LibraryFiles, Result
from .timeutil import now, today_et

NAME_WORDS = (
    ("scorecard", "scorecard"),
    ("template", "template"),
    ("sample", "sample"),
    ("draft", "draft"),
    ("proposal", "proposal"),
    ("redline", "draft"),
    ("form", "form"),
)

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

PLACEHOLDER = re.compile(r"_{2,}|this\s+_+\s+day\s+of", re.IGNORECASE)
WORD_DATE = re.compile(
    r"\b(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
NUM_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
EFFECTIVE = re.compile(r"effective(?:\s+as\s+of)?", re.IGNORECASE)
SIGNING = re.compile(r"\b(signed|signing|executed)\b", re.IGNORECASE)
SIGNATURE = re.compile(r"\b(signature|signed by|in witness whereof|/s/)\b|_{5,}", re.IGNORECASE)
DAY_MONTH = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+day\s+of\s+"
    r"(January|February|March|April|May|June|July|August|September|October|November|December)"
    r",?\s+(\d{4})\b",
    re.IGNORECASE,
)
ADDRESS = re.compile(r"\b[A-Z][a-z]+,\s*[A-Z]{2}\s+\d{5}\b")


class ClassificationSuggest:
    @staticmethod
    def suggest(filename: str | None, first_page: str | None) -> tuple[str | None, str]:
        name = re.sub(r"[_\-.]+", " ", (filename or "").casefold())
        for word, slug in NAME_WORDS:
            if re.search(rf"\b{re.escape(word)}\b", name):
                label = Classification.label(slug)
                return slug, f"Suggested: {label}. File name contains '{word}'"
        page = first_page or ""
        if re.search(r"management agreement", page, re.IGNORECASE) and SIGNATURE.search(page):
            return "agreement", "Suggested: Agreement. First page contains 'Management Agreement' and a signature block"
        folded_page = re.sub(r"[_\-.]+", " ", page.casefold())
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        heading = " ".join(lines[:3])
        # A type word counts when it is a title or heading, not a word buried in a sentence.
        for word, slug in NAME_WORDS:
            if re.search(rf"(?im)^\s*{re.escape(word)}\b", page) or re.search(rf"\b{re.escape(word)}\b", heading, re.IGNORECASE):
                if word == "form" and not re.search(r"(?im)^\s*form\b|\brequest form\b|\bintake form\b", page):
                    continue
                label = Classification.label(slug)
                return slug, f"Suggested: {label}. First page heading contains '{word}'"
        if re.search(r"\b(redline|tracked changes?|insertion|deletion)\b", folded_page) or re.search(r"~~.+~~|\[deleted\]|\[inserted\]", page, re.IGNORECASE):
            return "draft", "Suggested: Draft. First page has a redline or tracked-change marker"
        blanks = len(re.findall(r"_{3,}|\.{4,}|\[\s*\]", page))
        fields = len(re.findall(r"(?im)^\s*[A-Z][A-Za-z ]{2,30}:\s*(_{2,}|\.{3,}|$)", page))
        if blanks >= 2 or fields >= 2:
            return "template", "Suggested: Template. First page has blank fields or placeholders"
        if re.search(r"(?im)^\s*(criteria|criterion|rating|score)\b", page) and len(re.findall(r"\b\d+\s*/\s*\d+\b", page)) >= 2:
            return "scorecard", "Suggested: Scorecard. First page has a score table"
        if fields >= 1 and re.search(r"(?im)^\s*(name|date|unit|owner|signature)\s*:", page):
            return "form", "Suggested: Form. First page has labeled form fields"
        return None, "No suggestion"

    @staticmethod
    def store(conn, file_id: int, filename: str, first_page: str) -> None:
        slug, reason = ClassificationSuggest.suggest(filename, first_page)
        run(conn, """UPDATE stored_files
                        SET suggested_classification=:s, suggestion_reason=:r
                      WHERE id=:id""", s=slug, r=reason, id=file_id)

    @staticmethod
    def accept(conn, file_id: int, actor: dict, confirm: str | None = None) -> Result:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
        if row is None:
            return Result(False, "File not found", 404)
        slug = row.get("suggested_classification")
        if not slug:
            return Result(False, "No suggestion")
        result = LibraryFiles.classify(conn, [file_id], slug, confirm, actor)
        if result.ok:
            audit.record(conn, action="file.suggest_classify_accept", object_type="file",
                         object_id=file_id, actor=actor,
                         new={"classification": Classification.label(slug)})
        return result


class DateSuggest:
    @staticmethod
    def find(pages: list[dict]) -> list[dict]:
        found = []
        seen = set()
        for page in pages:
            body = page.get("body") or ""
            if PLACEHOLDER.search(body) and not (
                    WORD_DATE.search(body) or ISO_DATE.search(body) or NUM_DATE.search(body) or DAY_MONTH.search(body)):
                # A signature underline alone does not hide a real date elsewhere on the page.
                if not (WORD_DATE.search(body) or NUM_DATE.search(body) or DAY_MONTH.search(body)):
                    pass
            for match in DAY_MONTH.finditer(body):
                month = MONTHS.get(match.group(2).casefold())
                item = DateSuggest._item(int(match.group(3)), month, int(match.group(1)),
                                         page.get("page_number") or 1, match.group(0), body)
                if item and item["iso"] not in seen:
                    seen.add(item["iso"])
                    found.append(item)
            for match in WORD_DATE.finditer(body):
                item = DateSuggest._from_word(match, page.get("page_number") or 1, body)
                if item and item["iso"] not in seen:
                    seen.add(item["iso"])
                    found.append(item)
            for match in ISO_DATE.finditer(body):
                item = DateSuggest._from_iso(match, page.get("page_number") or 1)
                if item and item["iso"] not in seen:
                    seen.add(item["iso"])
                    found.append(item)
            for match in NUM_DATE.finditer(body):
                item = DateSuggest._from_num(match, page.get("page_number") or 1, body)
                if item and item["iso"] not in seen:
                    seen.add(item["iso"])
                    found.append(item)
        return found

    @staticmethod
    def store(conn, file_id: int, pages: list[dict]) -> None:
        row = one(conn, "SELECT date_suggestion_ignored FROM stored_files WHERE id=:id", id=file_id)
        if row and row["date_suggestion_ignored"]:
            return
        found = DateSuggest.find(pages)
        import json
        run(conn, "UPDATE stored_files SET suggested_dates=CAST(:d AS jsonb) WHERE id=:id",
            d=None if not found else json.dumps(found), id=file_id)

    @staticmethod
    def labels(found: list[dict] | None) -> list[str]:
        labels = []
        for item in found or []:
            labels.append(
                f"Suggested: {item['iso']}, {item['date_type_label']}, page {item['page']}")
        return labels

    @staticmethod
    def accept(conn, file_id: int, iso: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
        if row is None:
            return Result(False, "File not found", 404)
        found = row.get("suggested_dates") or []
        if isinstance(found, str):
            import json
            found = json.loads(found)
        chosen = None
        for item in found:
            if iso and item.get("iso") == iso:
                chosen = item
                break
        if chosen is None and len(found) == 1:
            chosen = found[0]
        if chosen is None:
            return Result(False, "Choose a suggested date")
        result = LibraryFiles.set_contract_date(
            conn, file_id, "full", chosen["iso"], None, chosen["date_type"], actor)
        if result.ok:
            run(conn, "UPDATE stored_files SET suggested_dates=NULL WHERE id=:id", id=file_id)
            audit.record(conn, action="file.suggest_date_accept", object_type="file",
                         object_id=file_id, actor=actor, new={"contract_date": chosen["iso"]})
        return result

    @staticmethod
    def ignore(conn, file_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
        if row is None:
            return Result(False, "File not found", 404)
        run(conn, """UPDATE stored_files
                        SET suggested_dates=NULL, date_suggestion_ignored=true
                      WHERE id=:id""", id=file_id)
        audit.record(conn, action="file.suggest_date_ignore", object_type="file",
                     object_id=file_id, actor=actor)
        return Result(True, "Saved")

    @staticmethod
    def _from_word(match, page: int, body: str) -> dict | None:
        month = MONTHS.get(match.group(1).casefold().rstrip("."))
        day = int(match.group(2))
        year = int(match.group(3))
        return DateSuggest._item(year, month, day, page, match.group(0), body)

    @staticmethod
    def _from_iso(match, page: int) -> dict | None:
        return DateSuggest._item(int(match.group(1)), int(match.group(2)), int(match.group(3)),
                                 page, match.group(0), match.group(0))

    @staticmethod
    def _from_num(match, page: int, body: str) -> dict | None:
        return DateSuggest._item(int(match.group(3)), int(match.group(1)), int(match.group(2)),
                                 page, match.group(0), body)

    @staticmethod
    def _item(year, month, day, page, matched, body) -> dict | None:
        try:
            value = date(year, month, day)
        except ValueError:
            return None
        kind = "effective" if EFFECTIVE.search(body or "") else (
            "signing" if SIGNING.search(body or "") else "other")
        return {
            "iso": value.isoformat(),
            "page": page,
            "matched": matched,
            "date_type": kind,
            "date_type_label": ContractDate.type_label(kind),
        }
