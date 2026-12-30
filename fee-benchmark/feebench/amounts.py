"""Amount kind, amount, and unit basis rules (CLI-US-032).

Rules run on this server. Test amounts in fixtures are made up.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation


class AmountRules:
    """Turn a fee line into amount kind, amount, unit basis, and notes."""

    KINDS = ("Dollar amount", "Percentage", "At cost", "Included / no charge", "Other (text)")

    # Longest phrases first so "per unit per month" wins over "per unit".
    UNIT_PHRASES = (
        ("percent of project cost", "Percent of project cost"),
        ("% of project cost", "Percent of project cost"),
        ("percent of loan amount", "Percent of loan amount"),
        ("% of loan amount", "Percent of loan amount"),
        ("per unit per month", "Per unit per month"),
        ("per unit/month", "Per unit per month"),
        ("/unit/month", "Per unit per month"),
        ("per account per month", "Per account per month"),
        ("per account/month", "Per account per month"),
        ("per system per month", "Per system per month"),
        ("per system/month", "Per system per month"),
        ("per archive box per month", "Per archive box per month"),
        ("per archive box/month", "Per archive box per month"),
        ("per unit (home or lot)", "Per unit (home or lot)"),
        ("per home or lot", "Per unit (home or lot)"),
        ("per owner billing", "Per owner billing"),
        ("per letter", "Per letter"),
        ("/letter", "Per letter"),
        ("per notice", "Per notice"),
        ("/notice", "Per notice"),
        ("per page", "Per page"),
        ("/page", "Per page"),
        ("per envelope", "Per envelope"),
        ("/envelope", "Per envelope"),
        ("per book", "Per book"),
        ("/book", "Per book"),
        ("per statement", "Per statement"),
        ("/statement", "Per statement"),
        ("per invoice", "Per invoice"),
        ("/invoice", "Per invoice"),
        ("per 1099", "Per 1099"),
        ("/1099", "Per 1099"),
        ("per item", "Per item"),
        ("/item", "Per item"),
        ("per meeting", "Per meeting"),
        ("/meeting", "Per meeting"),
        ("per check", "Per check"),
        ("/check", "Per check"),
        ("per call", "Per call"),
        ("/call", "Per call"),
        ("per claim", "Per claim"),
        ("/claim", "Per claim"),
        ("per payment", "Per payment"),
        ("/payment", "Per payment"),
        ("per transaction", "Per transaction"),
        ("/transaction", "Per transaction"),
        ("per hour", "Per hour"),
        ("/hr", "Per hour"),
        ("/hour", "Per hour"),
        ("hourly", "Per hour"),
        ("per month", "Per month"),
        ("/month", "Per month"),
        ("each month", "Per month"),
        ("monthly", "Per month"),
        ("per year", "Per year"),
        ("/year", "Per year"),
        ("annually", "Per year"),
        ("annual", "Per year"),
        ("one time", "One time"),
        ("one-time", "One time"),
        ("per unit", "Per unit (home or lot)"),
        ("per home", "Per unit (home or lot)"),
        ("per lot", "Per unit (home or lot)"),
        ("/unit", "Per unit (home or lot)"),
    )

    RANGE = re.compile(
        r"\$\s*\d[\d,]*(?:\.\d+)?\s*(?:to|-|–|—)\s*\$?\s*\d[\d,]*(?:\.\d+)?"
        r"|\$?\s*\d[\d,]*(?:\.\d+)?\s+to\s+\$?\s*\d[\d,]*(?:\.\d+)?",
        re.IGNORECASE,
    )
    DOLLAR = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)")
    BARE_AMOUNT = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+)(?![\d])")
    PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent\b)", re.IGNORECASE)
    PLUS_NOTE = re.compile(r"\bplus\s+([a-z][a-z\s/-]{1,40})", re.IGNORECASE)

    @staticmethod
    def parse(text: str | None) -> dict:
        raw = " ".join((text or "").split())
        folded = raw.casefold()
        result = {
            "amount_kind": "Other (text)",
            "amount": None,
            "amount_text": raw,
            "unit_basis": AmountRules.unit_basis(raw),
            "notes": "",
            "needs_unit_basis": False,
        }
        if not raw:
            return result
        if AmountRules._included(folded):
            result.update(amount_kind="Included / no charge", amount=None, amount_text="")
            return AmountRules._finish(result)
        if AmountRules._at_cost(folded):
            result.update(amount_kind="At cost", amount=None, amount_text="")
            return AmountRules._finish(result)
        if "cost plus" in folded:
            result.update(amount_kind="Other (text)", amount=None, amount_text=raw)
            return AmountRules._finish(result)
        if AmountRules.RANGE.search(raw) and not AmountRules._looks_like_tier_line(folded):
            result.update(amount_kind="Other (text)", amount=None, amount_text=raw)
            return AmountRules._finish(result)
        percent = AmountRules.PERCENT.search(raw)
        dollar = AmountRules.DOLLAR.search(raw)
        if percent and (dollar is None or percent.start() <= dollar.start()):
            result.update(
                amount_kind="Percentage",
                amount=AmountRules._decimal(percent.group(1)),
                amount_text="",
            )
            if result["unit_basis"] is None and "project cost" in folded:
                result["unit_basis"] = "Percent of project cost"
            if result["unit_basis"] is None and "loan" in folded:
                result["unit_basis"] = "Percent of loan amount"
            return AmountRules._finish(result, raw)
        if dollar:
            result.update(
                amount_kind="Dollar amount",
                amount=AmountRules._decimal(dollar.group(1)),
                amount_text="",
            )
            return AmountRules._finish(result, raw)
        # A bare number is an amount only when the text is itself a fee amount,
        # such as a spreadsheet cell "1,200" or "12.50". A unit phrase alone,
        # as in "within 15 days" or "12 per year", is not a dollar fee.
        bare = AmountRules.BARE_AMOUNT.fullmatch(raw.replace(" ", ""))
        if bare:
            result.update(
                amount_kind="Dollar amount",
                amount=AmountRules._decimal(bare.group(1)),
                amount_text="",
            )
            return AmountRules._finish(result, raw)
        result.update(amount_kind="Other (text)", amount=None, amount_text=raw)
        return AmountRules._finish(result)

    @staticmethod
    def unit_basis(text: str | None) -> str | None:
        folded = " ".join((text or "").casefold().split())
        if not folded:
            return None
        for phrase, name in AmountRules.UNIT_PHRASES:
            if phrase in folded:
                return name
        return None

    @staticmethod
    def combine(amount_text: str | None, unit_text: str | None) -> str:
        amount = " ".join((amount_text or "").split())
        unit = " ".join((unit_text or "").split())
        if amount and unit:
            if unit.casefold() in amount.casefold():
                return amount
            return f"{amount} {unit}"
        return amount or unit

    @staticmethod
    def _finish(result: dict, raw: str | None = None) -> dict:
        if raw:
            note = AmountRules.PLUS_NOTE.search(raw)
            if note and result["amount_kind"] == "Dollar amount":
                result["notes"] = "plus " + " ".join(note.group(1).split())
        if result["amount_kind"] in ("Dollar amount", "Percentage") and not result["unit_basis"]:
            result["needs_unit_basis"] = True
        if result["amount_kind"] in ("At cost", "Included / no charge"):
            result["needs_unit_basis"] = False
        return result

    @staticmethod
    def _included(folded: str) -> bool:
        return bool(re.search(r"\b(included|no charge|no-charge|n/c|nc)\b", folded)) and not re.search(
            r"\$\s*\d", folded)

    @staticmethod
    def _at_cost(folded: str) -> bool:
        if "cost plus" in folded:
            return False
        return bool(re.search(r"\b(at cost|actual cost)\b", folded))

    @staticmethod
    def _looks_like_tier_line(folded: str) -> bool:
        return ":" in folded and ("%" in folded or "percent" in folded)

    @staticmethod
    def _decimal(raw: str) -> Decimal | None:
        try:
            value = Decimal(str(raw).replace(",", "").replace("$", "").strip())
        except (InvalidOperation, AttributeError):
            return None
        if not value.is_finite() or value < 0:
            return None
        return value
