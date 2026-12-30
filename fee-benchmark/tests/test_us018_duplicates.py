"""CLI-US-018: Near-duplicate flag. Same client only (Decision Q2)."""
from sqlalchemy import text

from conftest import audit_rows
from extracthelp import extract_agreement, fees_for
from madeup_fees import MadeUpFees
from readhelp import drain, file_row, store


def _client(client, file_id, name):
    return client.post(f"/files/{file_id}/client", data={
        "new_name": name, "new_city": "Sampleville", "new_state": "TX"})


def test_tc_018_1_similar_text_flags_both_files(admin_client, app, owner_engine):
    first = store(admin_client, "alpha-agree.pdf", MadeUpFees.similar_text_pdf("Alpha copy"))
    drain(app)
    _client(admin_client, first, "Maple Test Co")
    second = store(admin_client, "beta-agree.pdf", MadeUpFees.similar_text_pdf("Beta copy", "ninetyfive"))
    drain(app)
    _client(admin_client, second, "Maple Test Co")
    from feebench.duplicates import NearDuplicates
    from readhelp import pages
    left = " ".join(row["body"] for row in pages(owner_engine, first))
    right = " ".join(row["body"] for row in pages(owner_engine, second))
    score = NearDuplicates.similarity(left, right)
    assert 0.90 <= score < 1.0
    with app.extensions["feebench_engine"].begin() as conn:
        NearDuplicates.refresh_file(conn, second)
    page_a = admin_client.get(f"/files/{first}")
    page_b = admin_client.get(f"/files/{second}")
    assert b"Possible duplicate of" in page_a.data
    assert b"Possible duplicate of" in page_b.data
    assert b"beta-agree.pdf" in page_a.data
    assert b"alpha-agree.pdf" in page_b.data


def test_tc_018_2_similar_names_flag_before_text_is_read(admin_client, app, owner_engine):
    first = store(admin_client, "Test Agreement.docx", MadeUpFees.docx_table(title="First made-up agreement."))
    _client(admin_client, first, "Maple Test Co")
    second = store(admin_client, "Test Agreement (1).docx", MadeUpFees.docx_table(title="Second made-up agreement."))
    _client(admin_client, second, "Maple Test Co")
    page = admin_client.get("/library")
    assert b"Possible duplicate of" in page.data
    assert b"Test Agreement" in admin_client.get(f"/files/{first}").data
    assert b"Possible duplicate of" in admin_client.get(f"/files/{second}").data


def test_no_client_near_copies_are_not_flagged(admin_client, app, owner_engine):
    first = store(admin_client, "No Client Agreement.docx", MadeUpFees.docx_table(title="No client first."))
    second = store(admin_client, "No Client Agreement (1).docx", MadeUpFees.docx_table(title="No client second."))
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{first}").data
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{second}").data


def test_tc_018_3_not_a_duplicate_clears_both_flags(admin_client, app, owner_engine):
    first = store(admin_client, "Test Agreement.docx", MadeUpFees.docx_table(title="First made-up agreement."))
    second = store(admin_client, "Test Agreement (1).docx", MadeUpFees.docx_table(title="Second made-up agreement."))
    _client(admin_client, first, "Maple Test Co")
    _client(admin_client, second, "Maple Test Co")
    assert admin_client.post(f"/files/{second}/duplicate/not").status_code == 302
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{first}").data
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{second}").data
    assert audit_rows(owner_engine, "file.duplicate_not")


def test_tc_018_4_exclude_then_undo_counts_and_extracts(admin_client, app, owner_engine):
    first = store(admin_client, "Keep Agreement.pdf", MadeUpFees.pdf_table(title="Keep first"))
    second = store(admin_client, "Keep Agreement (1).pdf", MadeUpFees.pdf_table(title="Keep second"))
    drain(app)
    _client(admin_client, first, "Maple Test Co")
    _client(admin_client, second, "Maple Test Co")
    admin_client.post(f"/files/{second}/duplicate/exclude")
    admin_client.post(f"/files/{second}/classification", data={"classification": "agreement"})
    page = admin_client.get(f"/files/{second}")
    assert b"Excluded as duplicate" in page.data
    assert b"Not counted" in page.data
    assert fees_for(owner_engine, second) == []
    admin_client.post(f"/files/{second}/duplicate/undo")
    drain(app)
    page = admin_client.get(f"/files/{second}")
    assert b"Excluded as duplicate" not in page.data
    assert file_row(owner_engine, second)["duplicate_excluded"] is False
    assert fees_for(owner_engine, second)


def test_tc_018_5_below_threshold_and_different_names_are_not_flagged(admin_client, app, owner_engine):
    first = store(admin_client, "north-file.pdf", MadeUpFees.similar_text_pdf("North"))
    second = store(admin_client, "south-file.pdf", MadeUpFees.similar_text_pdf("South", "sixty"))
    drain(app)
    _client(admin_client, first, "Maple Test Co")
    _client(admin_client, second, "Maple Test Co")
    from feebench.duplicates import NearDuplicates
    from readhelp import pages
    left = " ".join(row["body"] for row in pages(owner_engine, first))
    right = " ".join(row["body"] for row in pages(owner_engine, second))
    score = NearDuplicates.similarity(left, right)
    assert 0.45 <= score <= 0.75
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{first}").data
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{second}").data


def test_tc_018_6_reviewer_and_admin_can_resolve_flags(admin_client, reviewer_client, app):
    first = store(admin_client, "Role Agreement.docx", MadeUpFees.docx_table(title="Role first."))
    second = store(admin_client, "Role Agreement (1).docx", MadeUpFees.docx_table(title="Role second."))
    _client(admin_client, first, "Maple Test Co")
    _client(admin_client, second, "Maple Test Co")
    assert reviewer_client.post(f"/files/{second}/duplicate/not").status_code == 302
    third = store(admin_client, "Role Agreement - Copy.docx", MadeUpFees.docx_table(title="Role third."))
    fourth = store(admin_client, "Role Copy Base.docx", MadeUpFees.docx_table(title="Role fourth."))
    _client(admin_client, third, "Maple Test Co")
    _client(admin_client, fourth, "Maple Test Co")
    assert admin_client.post(f"/files/{third}/duplicate/exclude").status_code == 302


def test_tc_018_7_different_clients_are_never_flagged(admin_client, app, owner_engine):
    first = store(admin_client, "maple-agree.pdf", MadeUpFees.similar_text_pdf("Same words"))
    second = store(admin_client, "oak-agree.pdf", MadeUpFees.similar_text_pdf("Same words"))
    drain(app)
    _client(admin_client, first, "Maple Test Co")
    _client(admin_client, second, "Oak Test LLC")
    from feebench.duplicates import NearDuplicates
    with app.extensions["feebench_engine"].begin() as conn:
        NearDuplicates.refresh_file(conn, first)
        NearDuplicates.refresh_file(conn, second)
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{first}").data
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{second}").data


def test_tc_018_8_exclusion_stays_after_classification_change(admin_client, app, owner_engine):
    first = store(admin_client, "Stay Agreement.pdf", MadeUpFees.pdf_table(title="Stay first"))
    second = store(admin_client, "Stay Agreement (1).pdf", MadeUpFees.pdf_table(title="Stay second"))
    drain(app)
    _client(admin_client, first, "Maple Test Co")
    _client(admin_client, second, "Maple Test Co")
    admin_client.post(f"/files/{second}/duplicate/exclude")
    admin_client.post(f"/files/{second}/classification", data={"classification": "template"})
    page = admin_client.get(f"/files/{second}")
    assert b"Excluded as duplicate" in page.data
    assert file_row(owner_engine, second)["duplicate_excluded"] is True


def test_tc_018_9_excluded_file_keeps_existing_proposed_fees(admin_client, app, owner_engine):
    keeper = store(admin_client, "fees-then-exclude.pdf", MadeUpFees.pdf_table())
    file_id = extract_agreement(admin_client, app, "fees-then-exclude (1).pdf", MadeUpFees.pdf_table())
    drain(app)
    _client(admin_client, keeper, "Maple Test Co")
    _client(admin_client, file_id, "Maple Test Co")
    before = fees_for(owner_engine, file_id)
    assert before
    admin_client.post(f"/files/{file_id}/duplicate/exclude")
    from feebench.processing import Processing
    with app.extensions["feebench_engine"].begin() as conn:
        Processing.extract_file(conn, file_id)
    after = fees_for(owner_engine, file_id)
    assert [row["id"] for row in after] == [row["id"] for row in before]
    assert all(row["state"] == "Proposed" for row in after)
