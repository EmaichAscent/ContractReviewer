"""CLI-US-019: Suggest a classification from the file name and first page."""
from conftest import audit_rows
from madeup_fees import MadeUpFees
from readhelp import drain, file_row, store


WORDS = (
    ("scorecard", "Scorecard"),
    ("template", "Template"),
    ("sample", "Sample"),
    ("draft", "Draft"),
    ("proposal", "Proposal"),
    ("redline", "Draft"),
    ("form", "Form"),
)


def test_tc_019_1_file_name_words_produce_suggestions(admin_client, app, owner_engine):
    for word, label in WORDS:
        file_id = store(admin_client, f"made-up-{word}-file.pdf", MadeUpFees.pdf_sentences(
            ["Maple Harbor Community Association made-up page with enough letters."]))
        drain(app)
        page = admin_client.get(f"/files/{file_id}")
        assert f"Suggested: {label}".encode() in page.data
        assert word.encode() in page.data
        assert b"File name contains" in page.data


def test_tc_019_2_management_agreement_and_signature_suggest_agreement(admin_client, app):
    file_id = store(admin_client, "plain-name.pdf", MadeUpFees.first_page_agreement())
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"Suggested: Agreement" in page.data


def test_tc_019_3_no_rule_shows_no_suggestion(admin_client, app):
    file_id = store(admin_client, "plain-notes.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"No suggestion" in page.data


def test_tc_019_4_accept_saves_classification_and_suggestion_alone_does_not(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-template-file.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    assert file_row(owner_engine, file_id)["classification"] == "unclassified"
    assert admin_client.post(f"/files/{file_id}/suggestion/classification").status_code == 302
    assert file_row(owner_engine, file_id)["classification"] == "template"
    assert audit_rows(owner_engine, "file.suggest_classify_accept")


def test_tc_019_5_twenty_made_up_files_match_at_least_80_percent(admin_client, app, owner_engine):
    samples = [
        ("plain-a.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Maple Court made-up terms for the first community.",
            "Signature: ______________________", "In witness whereof the parties sign."]), "agreement"),
        ("plain-b.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Oak Ridge made-up terms for the second community.",
            "Signed by the board president.", "Signature block follows this line."]), "agreement"),
        ("plain-c.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Pine Hollow made-up terms for the third community.",
            "In witness whereof the manager and the association sign."]), "agreement"),
        ("plain-d.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Cedar Lane made-up terms for the fourth community.",
            "/s/ Jordan Sample", "The parties sign below."]), "agreement"),
        ("packet-one.pdf", MadeUpFees.pdf_sentences([
            "This template page lists blank fee lines for a made-up association."]), "template"),
        ("packet-two.pdf", MadeUpFees.pdf_sentences([
            "This sample page shows a made-up notice with no signature block."]), "sample"),
        ("packet-three.pdf", MadeUpFees.pdf_sentences([
            "This scorecard page records made-up review marks only."]), "scorecard"),
        ("packet-four.pdf", MadeUpFees.pdf_sentences([
            "This draft page is an unfinished made-up agreement."]), "draft"),
        ("packet-five.pdf", MadeUpFees.pdf_sentences([
            "This proposal page offers made-up services to a community."]), "proposal"),
        ("packet-six.pdf", MadeUpFees.pdf_sentences([
            "This form page collects made-up owner details."]), "form"),
        ("packet-seven.pdf", MadeUpFees.pdf_sentences([
            "This redline page marks made-up edits in the margin."]), "draft"),
        ("plain-e.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Willow Bend made-up terms for the fifth community.",
            "Signature: ______________________"]), "agreement"),
        ("plain-f.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Birch Park made-up terms for the sixth community.",
            "In witness whereof both parties sign this page."]), "agreement"),
        ("packet-eight.pdf", MadeUpFees.pdf_sentences([
            "A second template packet for a different made-up association."]), "template"),
        ("packet-nine.pdf", MadeUpFees.pdf_sentences([
            "A second sample letter for a different made-up community."]), "sample"),
        ("plain-g.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Aspen Court made-up terms for the seventh community.",
            "Signed by the treasurer.", "Signature: ______________________"]), "agreement"),
        ("packet-ten.pdf", MadeUpFees.pdf_sentences([
            "Another draft of a made-up management packet."]), "draft"),
        ("plain-h.pdf", MadeUpFees.pdf_sentences([
            "Management Agreement", "Elm Street made-up terms for the eighth community.",
            "In witness whereof the parties sign."]), "agreement"),
        ("packet-eleven.pdf", MadeUpFees.pdf_sentences([
            "A second proposal for made-up after-hours coverage."]), "proposal"),
        ("packet-twelve.pdf", MadeUpFees.pdf_sentences([
            "A second form for made-up architectural requests."]), "form"),
    ]
    hits = 0
    for name, data, expected in samples:
        file_id = store(admin_client, name, data)
        drain(app)
        admin_client.post(f"/files/{file_id}/classification", data={"classification": expected})
        suggested = file_row(owner_engine, file_id)["suggested_classification"]
        if suggested == expected:
            hits += 1
    assert len(samples) == 20
    assert hits >= 16


def test_tc_019_6_reviewer_and_admin_can_accept_suggestions(admin_client, reviewer_client, app, owner_engine):
    first = store(admin_client, "made-up-template-one.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    second = store(admin_client, "made-up-template-two.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    assert reviewer_client.post(f"/files/{first}/suggestion/classification").status_code == 302
    assert admin_client.post(f"/files/{second}/suggestion/classification").status_code == 302
    assert file_row(owner_engine, first)["classification"] == "template"
    assert file_row(owner_engine, second)["classification"] == "template"


def test_tc_019_7_staff_classification_is_not_replaced_by_suggestion(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-template-keep.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "sample"})
    with owner_engine.begin() as conn:
        conn.execute(__import__("sqlalchemy").text(
            "UPDATE stored_files SET processing_status='Uploaded', read_queued=true WHERE id=:id"), {"id": file_id})
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert file_row(owner_engine, file_id)["classification"] == "sample"
    assert b"Sample" in page.data
