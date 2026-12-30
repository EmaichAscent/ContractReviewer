"""CLI-US-035: Find and store tiered fees."""
from sqlalchemy import text

from extracthelp import extract_agreement, fees_for
from madeup_fees import MadeUpFees


def _tier_fee(owner_engine, file_id):
    found = fees_for(owner_engine, file_id)
    with owner_engine.connect() as conn:
        for row in found:
            tiers = [dict(r._mapping) for r in conn.execute(
                text("SELECT * FROM fee_tiers WHERE fee_id=:id ORDER BY sort_order, id"), {"id": row["id"]})]
            if tiers:
                row = dict(row)
                row["tiers"] = tiers
                return row
    return None


def test_tc_035_1_three_tiers_last_has_no_upper_limit(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "tiers.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $2,000: 10%",
        "$2,000 to $5,000: 8%",
        "$5,000 and over: 5%",
    ]))
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert len(fee["tiers"]) == 3
    assert fee["tiers"][-1]["upper_bound"] is None


def test_tc_035_2_tiers_across_pages_stay_on_one_fee(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "tiers-pages.pdf", MadeUpFees.pdf_tiers_two_pages())
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert len(fee["tiers"]) == 3
    pages = fee["source_pages"] or ""
    assert "8" in pages and "9" in pages
    assert "coordination" in fee["name_as_written"].casefold()
    assert fee["unit_basis_id"] is not None


def test_continued_tier_table_split_two_and_two(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "tiers-2-2.pdf", MadeUpFees.pdf_tier_table_split(2))
    tiered = [row for row in fees_for(owner_engine, file_id) if row["amount_kind"] == "Percentage" or row.get("tier_label")]
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert len(fee["tiers"]) == 4
    assert "coordination" in fee["name_as_written"].casefold()
    assert len([row for row in fees_for(owner_engine, file_id) if _tier_fee(owner_engine, file_id)]) >= 1
    assert len(fees_for(owner_engine, file_id)) == 1


def test_continued_tier_table_split_two_and_one(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "tiers-2-1.pdf", MadeUpFees.pdf_tier_table_split(3))
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert len(fee["tiers"]) == 4
    assert len(fees_for(owner_engine, file_id)) == 1


def _word_tier_tables(count: int) -> bytes:
    import io
    from docx import Document

    doc = Document()
    tables = [
        ("Capital project coordination", [("$1,000 to $2,000", "10%"), ("$2,000 and over", "8%")]),
        ("Late collection coordination", [("$500 to $900", "7%"), ("$900 and over", "4%")]),
        ("Reserve transfer coordination", [("$100 to $400", "3%"), ("$400 and over", "2%")]),
    ]
    for head, rows in tables[:count]:
        doc.add_paragraph(head)
        grid = [("Range", "Rate")] + rows
        table = doc.add_table(rows=len(grid), cols=2)
        for row_index, row in enumerate(grid):
            for col, value in enumerate(row):
                table.cell(row_index, col).text = value
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_tier_table_split_one_row_per_page_stays_one_fee(admin_client, app, owner_engine):
    import io
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import letter

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=letter)
    rows = [
        [("$1,000 to $2,000", "10%")],
        [("$2,000 to $5,000", "8%")],
        [("$5,000 and over", "5%")],
    ]
    for row in rows:
        pdf.drawString(72, 740, "Capital project coordination")
        MadeUpFees._draw_table(pdf, 72, 700, [("Range", "Rate")] + row)
        pdf.showPage()
    pdf.save()
    file_id = extract_agreement(admin_client, app, "tiers-1-1-1.pdf", buf.getvalue())
    assert len(fees_for(owner_engine, file_id)) == 1
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert len(fee["tiers"]) == 3


def test_two_separate_word_tier_tables_stay_separate(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "two-word-tiers.docx", _word_tier_tables(2))
    found = fees_for(owner_engine, file_id)
    assert len(found) == 2
    names = " ".join(row["name_as_written"] for row in found).casefold()
    assert "capital project" in names and "late collection" in names


def test_three_separate_word_tier_tables_stay_separate(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "three-word-tiers.docx", _word_tier_tables(3))
    found = fees_for(owner_engine, file_id)
    assert len(found) == 3
    names = " ".join(row["name_as_written"] for row in found).casefold()
    assert "reserve transfer" in names


def _continued_tier_pdf(heading, last_range, condition):
    import io
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=letter)
    pdf.drawString(72, 740, heading)
    MadeUpFees._draw_table(pdf, 72, 700, [
        ("Range", "Rate"), ("$200 to $600", "6%"), ("$600 to $900", "4%"),
    ])
    pdf.showPage()
    pdf.drawString(72, 740, heading)
    MadeUpFees._draw_table(pdf, 72, 700, [
        ("Range", "Rate"), (last_range, "2%"), (condition, ""),
    ])
    pdf.save()
    return buf.getvalue()


def _continued_tier_docx(heading, last_range, condition):
    import io
    from docx import Document

    doc = Document()
    doc.add_paragraph(heading)
    first = [("Range", "Rate"), ("$200 to $600", "6%"), ("$600 to $900", "4%")]
    table = doc.add_table(rows=len(first), cols=2)
    for row_index, row in enumerate(first):
        for col, value in enumerate(row):
            table.cell(row_index, col).text = value
    doc.add_page_break()
    doc.add_paragraph(heading)
    second = [("Range", "Rate"), (last_range, "2%"), (condition, "")]
    table = doc.add_table(rows=len(second), cols=2)
    for row_index, row in enumerate(second):
        for col, value in enumerate(row):
            table.cell(row_index, col).text = value
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _assert_continued_tier(owner_engine, file_id, heading, condition):
    found = fees_for(owner_engine, file_id)
    assert len(found) == 1
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert len(fee["tiers"]) == 3
    assert fee["name_as_written"] == heading
    assert condition in (fee["notes"] or "")


def test_continued_tier_keeps_last_row_and_condition_pdf(admin_client, app, owner_engine):
    cases = [
        ("Pool key replacement", "$900 and over", "Waived unless the owner approves"),
        ("Pool key replacement", "$950 and over", "Waived unless the owner approves"),
        ("Gate remote replacement", "$900 and over", "Reduced if the architect agrees"),
    ]
    for index, (heading, last_range, condition) in enumerate(cases):
        file_id = extract_agreement(
            admin_client, app, f"continued-tier-{index}.pdf",
            _continued_tier_pdf(heading, last_range, condition))
        _assert_continued_tier(owner_engine, file_id, heading, condition)


def test_continued_tier_keeps_last_row_and_condition_word(admin_client, app, owner_engine):
    cases = [
        ("Pool key replacement", "$900 and over", "Waived unless the owner approves"),
        ("Lobby fob replacement", "$950 and over", "Waived when the board agrees"),
    ]
    for index, (heading, last_range, condition) in enumerate(cases):
        file_id = extract_agreement(
            admin_client, app, f"continued-tier-{index}.docx",
            _continued_tier_docx(heading, last_range, condition))
        _assert_continued_tier(owner_engine, file_id, heading, condition)


def test_single_tier_table_is_not_named_by_its_condition(admin_client, app, owner_engine):
    import io
    from docx import Document

    doc = Document()
    doc.add_paragraph("Pool key replacement")
    grid = [
        ("Range", "Rate"), ("$200 to $600", "6%"), ("$600 to $900", "4%"),
        ("$900 and over", "2%"), ("Waived unless the owner approves", ""),
    ]
    table = doc.add_table(rows=len(grid), cols=2)
    for row_index, row in enumerate(grid):
        for col, value in enumerate(row):
            table.cell(row_index, col).text = value
    buf = io.BytesIO()
    doc.save(buf)
    file_id = extract_agreement(admin_client, app, "condition-name.docx", buf.getvalue())
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert fee["name_as_written"] == "Pool key replacement"
    assert "Waived unless the owner approves" in (fee["notes"] or "")


def test_late_collection_tier_does_not_assume_project_percent(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "late-tiers.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $2,000: 10%",
        "$2,000 and over: 8%",
    ], heading="Late collection charge"))
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert "late collection" in fee["name_as_written"].casefold()
    assert fee["unit_basis_id"] is None


def test_tc_035_3_overlapping_tiers_are_labeled_and_approval_is_refused(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "overlap.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $3,000: 10%",
        "$2,000 to $5,000: 8%",
        "$5,000 and over: 5%",
    ]))
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert fee["tier_label"] == "Tiers overlap"
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Capital project coordination fee'")).scalar()
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Percent of project cost'")).scalar()
    admin_client.post(f"/fees/{fee['id']}", data={
        "name_as_written": fee["name_as_written"], "amount_kind": "Percentage",
        "fee_type_id": str(type_id), "unit_basis_id": str(unit_id),
        "tier_lower": ["1000", "2000", "5000"], "tier_upper": ["3000", "5000", ""],
        "tier_rate": ["10", "8", "5"]})
    # Keep the overlapping extracted tiers for the approve check.
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE fees SET tier_label='Tiers overlap', fee_type_id=:t, unit_basis_id=:u WHERE id=:id"),
                     {"t": type_id, "u": unit_id, "id": fee["id"]})
        conn.execute(text("DELETE FROM fee_tiers WHERE fee_id=:id"), {"id": fee["id"]})
        conn.execute(text("""INSERT INTO fee_tiers (fee_id, sort_order, lower_bound, upper_bound, rate)
                             VALUES (:id, 1, 1000, 3000, 10), (:id, 2, 2000, 5000, 8), (:id, 3, 5000, NULL, 5)"""),
                     {"id": fee["id"]})
    response = admin_client.post(f"/fees/{fee['id']}/state", data={"state": "Approved"})
    assert response.status_code == 400
    assert b"Tiers overlap" in response.data


def test_tc_035_4_gap_between_tiers_is_labeled(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "gap.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $2,000: 10%",
        "$3,000 to $5,000: 8%",
        "$5,000 and over: 5%",
    ]))
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert fee["tier_label"] == "Gap between tiers"


def test_tc_035_5_condition_line_is_saved_as_a_note(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "condition.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $2,000: 10%",
        "$2,000 to $5,000: 8%",
        "$5,000 and over: 5%",
        "reduced by 60% if an architect bids the project",
    ]))
    fee = _tier_fee(owner_engine, file_id)
    assert fee is not None
    assert "reduced by 60%" in (fee["notes"] or "")
    assert len(fee["tiers"]) == 3


def test_tc_035_6_mapping_to_non_tiered_type_warns_and_saves(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "map-tier.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $2,000: 10%",
        "$2,000 to $5,000: 8%",
        "$5,000 and over: 5%",
    ]))
    fee = _tier_fee(owner_engine, file_id)
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Management fee'")).scalar()
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Percent of project cost'")).scalar()
    response = admin_client.post(f"/fees/{fee['id']}", data={
        "name_as_written": fee["name_as_written"], "amount_kind": "Percentage",
        "fee_type_id": str(type_id), "unit_basis_id": str(unit_id),
        "tier_lower": [str(t["lower_bound"]) for t in fee["tiers"]],
        "tier_upper": ["" if t["upper_bound"] is None else str(t["upper_bound"]) for t in fee["tiers"]],
        "tier_rate": [str(t["rate"]) for t in fee["tiers"]],
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"This type is not marked Tiered" in response.data
    with owner_engine.connect() as conn:
        mapped = conn.execute(text("SELECT fee_type_id FROM fees WHERE id=:id"), {"id": fee["id"]}).scalar()
    assert mapped == type_id


def test_tc_035_7_reviewer_and_admin_see_all_tiers(admin_client, reviewer_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "see-tiers.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $2,000: 10%",
        "$2,000 to $5,000: 8%",
        "$5,000 and over: 5%",
    ]))
    fee = _tier_fee(owner_engine, file_id)
    for client in (admin_client, reviewer_client):
        page = client.get(f"/files/{file_id}/fees")
        assert page.status_code == 200
        for bound in (b"1000", b"2000", b"5000"):
            assert bound in page.data or bound.replace(b"000", b",000") in page.data
        assert b"10" in page.data and b"8" in page.data and b"5" in page.data
        detail = client.get(f"/fees/{fee['id']}")
        assert detail.status_code == 200
        for bound in (b"1000", b"2000", b"5000"):
            assert bound in detail.data or bound.replace(b"000", b",000") in detail.data


def test_tier_table_in_word_and_pdf_creates_one_tiered_fee(admin_client, app, owner_engine):
    for name, data in (("tiers.docx", MadeUpFees.docx_tier_table()), ("tiers-table.pdf", MadeUpFees.pdf_tier_table())):
        file_id = extract_agreement(admin_client, app, name, data)
        fee = _tier_fee(owner_engine, file_id)
        assert fee is not None, name
        assert len(fee["tiers"]) == 3
        assert fee["tiers"][-1]["upper_bound"] is None
