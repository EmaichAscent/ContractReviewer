"""CLI-US-032: Read amounts and billing methods from text."""
from decimal import Decimal

from feebench.amounts import AmountRules

UNIT_TABLE = [
    ("$50.00 one time", "Dollar amount", Decimal("50.00"), "One time"),
    ("$1,200.00 per month", "Dollar amount", Decimal("1200.00"), "Per month"),
    ("$900 per year", "Dollar amount", Decimal("900"), "Per year"),
    ("$75 per hour", "Dollar amount", Decimal("75"), "Per hour"),
    ("$12.50 per letter", "Dollar amount", Decimal("12.50"), "Per letter"),
    ("$20 per notice", "Dollar amount", Decimal("20"), "Per notice"),
    ("$0.25 per page", "Dollar amount", Decimal("0.25"), "Per page"),
    ("$0.40 per envelope", "Dollar amount", Decimal("0.40"), "Per envelope"),
    ("$8.00 per book", "Dollar amount", Decimal("8.00"), "Per book"),
    ("$1.10 per statement", "Dollar amount", Decimal("1.10"), "Per statement"),
    ("$3.00 per invoice", "Dollar amount", Decimal("3.00"), "Per invoice"),
    ("$15.00 per 1099", "Dollar amount", Decimal("15.00"), "Per 1099"),
    ("$6.00 per item", "Dollar amount", Decimal("6.00"), "Per item"),
    ("$75.00 per meeting", "Dollar amount", Decimal("75.00"), "Per meeting"),
    ("$4.00 per check", "Dollar amount", Decimal("4.00"), "Per check"),
    ("$40.00 per call", "Dollar amount", Decimal("40.00"), "Per call"),
    ("$90.00 per claim", "Dollar amount", Decimal("90.00"), "Per claim"),
    ("$5.00 per payment", "Dollar amount", Decimal("5.00"), "Per payment"),
    ("$7.00 per transaction", "Dollar amount", Decimal("7.00"), "Per transaction"),
    ("$2.00 per owner billing", "Dollar amount", Decimal("2.00"), "Per owner billing"),
    ("$18.00 per unit (home or lot)", "Dollar amount", Decimal("18.00"), "Per unit (home or lot)"),
    ("$18.00 per unit per month", "Dollar amount", Decimal("18.00"), "Per unit per month"),
    ("$9.00 per account per month", "Dollar amount", Decimal("9.00"), "Per account per month"),
    ("$11.00 per system per month", "Dollar amount", Decimal("11.00"), "Per system per month"),
    ("$13.00 per archive box per month", "Dollar amount", Decimal("13.00"), "Per archive box per month"),
    ("10% of project cost", "Percentage", Decimal("10"), "Percent of project cost"),
    ("2% of loan amount", "Percentage", Decimal("2"), "Percent of loan amount"),
    ("See schedule for other described in text fee", "Other (text)", None, None),
    ("$75/hr", "Dollar amount", Decimal("75"), "Per hour"),
    ("hourly at $75", "Dollar amount", Decimal("75"), "Per hour"),
    ("$30 monthly", "Dollar amount", Decimal("30"), "Per month"),
    ("$100 annually", "Dollar amount", Decimal("100"), "Per year"),
    ("$22 one-time", "Dollar amount", Decimal("22"), "One time"),
    ("$0.50/page", "Dollar amount", Decimal("0.50"), "Per page"),
    ("$1.25/letter", "Dollar amount", Decimal("1.25"), "Per letter"),
    ("$14 per home", "Dollar amount", Decimal("14"), "Per unit (home or lot)"),
    ("$14 per lot", "Dollar amount", Decimal("14"), "Per unit (home or lot)"),
    ("8 percent of project cost", "Percentage", Decimal("8"), "Percent of project cost"),
    ("$16 per unit/month", "Dollar amount", Decimal("16"), "Per unit per month"),
    ("$3.50 per notice", "Dollar amount", Decimal("3.50"), "Per notice"),
    ("included", "Included / no charge", None, None),
    ("at cost", "At cost", None, None),
]


def test_tc_032_1_twelve_fifty_per_letter():
    parsed = AmountRules.parse("$12.50 per letter")
    assert parsed["amount_kind"] == "Dollar amount"
    assert parsed["amount"] == Decimal("12.50")
    assert parsed["unit_basis"] == "Per letter"


def test_tc_032_2_hourly_forms_are_per_hour():
    for text in ("$75/hr", "hourly at $75"):
        parsed = AmountRules.parse(text)
        assert parsed["amount_kind"] == "Dollar amount"
        assert parsed["amount"] == Decimal("75")
        assert parsed["unit_basis"] == "Per hour"


def test_tc_032_3_percent_of_project_cost():
    parsed = AmountRules.parse("10% of project cost")
    assert parsed["amount_kind"] == "Percentage"
    assert parsed["amount"] == Decimal("10")
    assert parsed["unit_basis"] == "Percent of project cost"


def test_tc_032_4_at_cost_and_cost_plus():
    for text in ("at cost", "actual cost"):
        parsed = AmountRules.parse(text)
        assert parsed["amount_kind"] == "At cost"
    plus = AmountRules.parse("cost plus 10%")
    assert plus["amount_kind"] == "Other (text)"
    assert "cost plus 10%" in plus["amount_text"]


def test_tc_032_5_included_and_no_charge():
    for text in ("included", "no charge", "N/C"):
        assert AmountRules.parse(text)["amount_kind"] == "Included / no charge"


def test_tc_032_6_plus_postage_note():
    parsed = AmountRules.parse("$5.00 plus postage")
    assert parsed["amount_kind"] == "Dollar amount"
    assert parsed["amount"] == Decimal("5.00")
    assert parsed["notes"] == "plus postage"


def test_tc_032_7_range_is_other_with_no_number():
    parsed = AmountRules.parse("$75 to $100")
    assert parsed["amount_kind"] == "Other (text)"
    assert parsed["amount"] is None
    assert parsed["amount_text"] == "$75 to $100"


def test_tc_032_8_amount_without_billing_method_needs_unit_basis():
    parsed = AmountRules.parse("$42.00")
    assert parsed["amount"] == Decimal("42.00")
    assert parsed["unit_basis"] is None
    assert parsed["needs_unit_basis"] is True


def test_tc_032_9_forty_strings_cover_every_unit_basis():
    assert len(UNIT_TABLE) >= 40
    seen = set()
    for text, kind, amount, unit in UNIT_TABLE:
        parsed = AmountRules.parse(text)
        assert parsed["amount_kind"] == kind, text
        assert parsed["amount"] == amount, text
        assert parsed["unit_basis"] == unit, text
        if unit:
            seen.add(unit)
    expected = {
        "One time", "Per month", "Per year", "Per hour", "Per letter", "Per notice", "Per page",
        "Per envelope", "Per book", "Per statement", "Per invoice", "Per 1099", "Per item",
        "Per meeting", "Per check", "Per call", "Per claim", "Per payment", "Per transaction",
        "Per owner billing", "Per unit (home or lot)", "Per unit per month", "Per account per month",
        "Per system per month", "Per archive box per month", "Percent of project cost",
        "Percent of loan amount",
    }
    assert expected <= seen
