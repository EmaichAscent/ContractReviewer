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
    bodies = [
        ("plain-a.pdf", ["Management Agreement", "Maple Court made-up terms for the first community.",
            "Signature: ______________________", "In witness whereof the parties sign."], "agreement"),
        ("plain-b.pdf", ["Management Agreement", "Oak Ridge made-up terms for the second community.",
            "Signed by the board president.", "Signature block follows this line."], "agreement"),
        ("plain-c.pdf", ["Management Agreement", "Pine Hollow made-up terms for the third community.",
            "In witness whereof the manager and the association sign."], "agreement"),
        ("plain-d.pdf", ["Management Agreement", "Cedar Lane made-up terms for the fourth community.",
            "/s/ Jordan Sample", "The parties sign below."], "agreement"),
        ("board-template.pdf", ["Blank fee lines for Maple Court, with spaces left for the board to complete."], "template"),
        ("owner-sample.pdf", ["A notice showing how Maple Court tells owners about a meeting."], "sample"),
        ("review-scorecard.pdf", ["Quarterly marks for the Maple Court manager, with no signature block."], "scorecard"),
        ("unsigned-draft.pdf", ["An unfinished management packet for Maple Court, not yet signed."], "draft"),
        ("services-proposal.pdf", ["An offer of after-hours coverage for the Maple Court board."], "proposal"),
        ("owner-form.pdf", ["Owner details for an architectural request at Maple Court."], "form"),
        ("markup-redline.pdf", ["Marked edits in the margin of the Maple Court packet."], "draft"),
        ("plain-e.pdf", ["Management Agreement", "Willow Bend made-up terms for the fifth community.",
            "Signature: ______________________"], "agreement"),
        ("plain-f.pdf", ["Management Agreement", "Birch Park made-up terms for the sixth community.",
            "In witness whereof both parties sign this page."], "agreement"),
        ("oak-template.pdf", ["A blank schedule for Oak Ridge, with the amounts left empty."], "template"),
        ("oak-sample.pdf", ["A letter showing Oak Ridge owners the meeting notice layout."], "sample"),
        ("plain-g.pdf", ["Management Agreement", "Aspen Court made-up terms for the seventh community.",
            "Signed by the treasurer.", "Signature: ______________________"], "agreement"),
        ("oak-draft.pdf", ["An unfinished Oak Ridge packet waiting for the board signature."], "draft"),
        ("plain-h.pdf", ["Management Agreement", "Elm Street made-up terms for the eighth community.",
            "In witness whereof the parties sign."], "agreement"),
        ("oak-proposal.pdf", ["An offer of weekend coverage for the Oak Ridge board."], "proposal"),
        ("oak-form.pdf", ["Architectural request details for an Oak Ridge owner."], "form"),
    ]
    samples = [(name, MadeUpFees.pdf_sentences(lines), expected) for name, lines, expected in bodies]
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

    content_hits = 0
    for index, (_name, lines, expected) in enumerate(bodies):
        # Same body, neutral file name, and one extra line so the bytes are not a duplicate upload.
        data = MadeUpFees.pdf_sentences(lines + [f"Neutral copy {index}."])
        file_id = store(admin_client, f"neutral-{index}.pdf", data)
        drain(app)
        suggested = file_row(owner_engine, file_id)["suggested_classification"]
        if suggested == expected:
            content_hits += 1
    print(f"content-only classification {content_hits}/20")
    ordinary = store(admin_client, "neutral-ordinary.pdf", MadeUpFees.pdf_sentences([
        "The board is waiting for the annual insurance certificate.",
        "Maple Harbor made-up page with enough letters to read.",
    ]))
    drain(app)
    assert file_row(owner_engine, ordinary)["suggested_classification"] != "draft"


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
