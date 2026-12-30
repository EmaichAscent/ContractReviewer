"""CLI-US-034: Find fees written in sentences and lists."""
from extracthelp import extract_agreement, fees_for
from madeup_fees import SENTENCE_ANSWER_KEY, SENTENCE_LINES, MadeUpFees
from readhelp import drain, file_row, store


def test_tc_034_1_sentence_with_fee_word_and_amount_becomes_proposed(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "sentence.pdf", MadeUpFees.pdf_sentences(
        ["Reminder letters are billed at $25 per letter.",
         "Maple Harbor Community Association made-up agreement."]))
    found = fees_for(owner_engine, file_id)
    match = [row for row in found if row["amount"] is not None and float(row["amount"]) == 25]
    assert match
    assert match[0]["state"] == "Proposed"
    assert match[0]["source_page"] == 1
    assert "Reminder letters" in match[0]["source_text"]
    assert match[0]["unit_basis_id"] is not None


def test_tc_034_2_management_fee_sentence_maps_to_management_fee(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "mgmt.pdf", MadeUpFees.pdf_sentences(
        ["The management fee is $1,200 per month."]))
    found = fees_for(owner_engine, file_id)
    match = [row for row in found if "management fee" in row["name_as_written"].casefold()]
    assert match
    with owner_engine.connect() as conn:
        from sqlalchemy import text
        name = conn.execute(text("SELECT name FROM fee_types WHERE id=:id"),
                            {"id": match[0]["fee_type_id"]}).scalar()
    assert name == "Management fee"


def test_tc_034_3_table_and_sentence_same_fee_are_not_duplicated(admin_client, app, owner_engine):
    import io
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=letter)
    pdf.setFont("Times-Roman", 12)
    pdf.drawString(72, 740, "Maple Harbor Community Association made-up agreement.")
    MadeUpFees._draw_table(pdf, 72, 700, [
        ("Fee", "Amount", "Unit"),
        ("Certified mailings", "$12.50", "Per letter"),
    ])
    pdf.drawString(72, 620, "Certified mailings are charged at $12.50 per letter.")
    pdf.drawString(72, 600, "Certified mailings are charged at $18.00 per letter.")
    pdf.save()
    file_id = extract_agreement(admin_client, app, "dedupe.pdf", buf.getvalue())
    found = [row for row in fees_for(owner_engine, file_id)
             if "certified mailing" in (row["name_as_written"] or "").casefold()
             or "certified mailing" in (row["source_text"] or "").casefold()]
    amounts = [float(row["amount"]) for row in found if row["amount"] is not None]
    assert amounts.count(12.50) == 1
    assert 18.00 in amounts


def test_tc_034_4_amount_without_fee_word_creates_no_fee(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "budget.pdf", MadeUpFees.pdf_sentences(
        ["The budget was $50,000 last year.",
         "Maple Harbor Community Association made-up agreement."]))
    found = fees_for(owner_engine, file_id)
    assert all("50,000" not in (row["source_text"] or "") and "50000" not in str(row["amount"] or "")
               for row in found)


def test_tc_034_5_five_sentence_fixtures_find_at_least_70_percent(admin_client, app, owner_engine):
    marked = 0
    hits = 0
    for name, lines in SENTENCE_ANSWER_KEY.items():
        marked += len(lines)
        file_id = extract_agreement(admin_client, app, name, MadeUpFees.pdf_sentences(lines))
        found = fees_for(owner_engine, file_id)
        for line in lines:
            amount_token = next((word for word in line.replace(",", "").split() if word.startswith("$")), "")
            amount = float(amount_token.lstrip("$")) if amount_token else None
            name = line.split(" are ")[0].split(" is ")[0].split(" at ")[0]
            name = name.replace("The ", "").replace("A ", "").strip()
            if any(
                name.casefold().split()[0] in ((row["name_as_written"] or "") + " " + (row["source_text"] or "")).casefold()
                and (
                    (amount is not None and row["amount"] is not None and float(row["amount"]) == amount)
                    or (amount is None and row["amount_kind"] == "At cost")
                )
                for row in found
            ):
                hits += 1
    assert marked == 30
    assert hits >= 21


def test_tc_034_6_sample_file_is_not_extracted(admin_client, app, owner_engine):
    file_id = store(admin_client, "sample-fees.pdf", MadeUpFees.pdf_sentences(SENTENCE_LINES))
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "sample"})
    assert file_row(owner_engine, file_id)["processing_status"] == "Not applicable"
    assert fees_for(owner_engine, file_id) == []


def test_tc_034_7_sentence_fee_confidence_is_low_or_medium(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "conf.pdf", MadeUpFees.pdf_sentences(
        ["Reminder letters are billed at $25 per letter."]))
    found = fees_for(owner_engine, file_id)
    sentence = [row for row in found if "Reminder" in (row["source_text"] or "")]
    assert sentence
    assert sentence[0]["confidence_label"] in ("Low", "Medium")
