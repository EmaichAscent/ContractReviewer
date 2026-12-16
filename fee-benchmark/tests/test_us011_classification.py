"""CLI-US-011: classify a file as an agreement or something else."""
import re

from conftest import audit_rows, pdf_bytes, post_files

EIGHT = [b"Agreement", b"Template", b"Sample", b"Draft", b"Proposal", b"Scorecard", b"Form", b"Other"]


def _store(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    return client.get("/api/files").get_json()["files"][0]["id"]


def _options(html, element_id):
    block = re.search(rb'id="%s".*?</select>' % element_id.encode(), html, re.S).group(0)
    return re.findall(rb"<option[^>]*>([^<]*)</option>", block)


def test_tc_011_1_a_new_file_is_unclassified_and_not_counted(admin_client):
    file_id = _store(admin_client, "fresh.pdf", b"fresh")
    row = re.search(rb'<tr data-file-id="%d".*?</tr>' % file_id, admin_client.get("/library").data, re.S).group(0)
    assert b"Unclassified" in row
    assert b"Not counted" in row


def test_tc_011_2_choosing_agreement_saves_and_is_audited(admin_client, admin, owner_engine):
    file_id = _store(admin_client, "to-agree.pdf", b"to-agree")
    response = admin_client.post(f"/files/{file_id}/classification", data={"classification": "agreement"},
                                 follow_redirects=True)
    assert b"Agreement" in response.data
    row = audit_rows(owner_engine, "file.classify")[-1]
    assert row["user_id"] == admin["id"]
    assert row["old_values"]["classification"] == "Unclassified"
    assert row["new_values"]["classification"] == "Agreement"


def test_tc_011_3_the_classification_list_has_exactly_eight_choices(admin_client):
    page = admin_client.get("/library")
    assert _options(page.data, "classification-choices") == EIGHT
    file_id = _store(admin_client, "choices.pdf", b"choices")
    detail = admin_client.get(f"/files/{file_id}")
    assert _options(detail.data, "file-classification") == EIGHT


def test_tc_011_4_a_value_outside_the_list_is_refused(admin_client):
    file_id = _store(admin_client, "bad-class.pdf", b"bad-class")
    response = admin_client.post(f"/files/{file_id}/classification", data={"classification": "Secret"},
                                 headers={"Accept": "application/json"})
    assert response.status_code == 400
    assert admin_client.get(f"/files/{file_id}").data.count(b"Unclassified") >= 1
    row = re.search(rb'class="classification">(.*?)</dd>', admin_client.get(f"/files/{file_id}").data, re.S).group(1)
    assert b"Unclassified" in row
    assert b"Secret" not in row


def test_tc_011_5_changing_the_main_file_warns_that_attachments_stop_counting(admin_client):
    main = _store(admin_client, "main-agree.pdf", b"main-agree")
    first = _store(admin_client, "exhibit-one.pdf", b"exhibit-one")
    second = _store(admin_client, "exhibit-two.pdf", b"exhibit-two")
    for file_id in (main, first, second):
        admin_client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{first}/attach", data={"main_id": main, "role": "exhibit"})
    admin_client.post(f"/files/{second}/attach", data={"main_id": main, "role": "addendum"})
    warning = admin_client.post(f"/files/{main}/classification", data={"classification": "template"})
    assert warning.status_code == 200
    assert b"2 attached files will stop counting" in warning.data
    assert b"exhibit-one.pdf" in warning.data and b"exhibit-two.pdf" in warning.data
    still = admin_client.get(f"/files/{main}").data
    assert b"Agreement" in still and b"exhibit-one.pdf" in still
    saved = admin_client.post(f"/files/{main}/classification", data={"classification": "template", "confirm": "yes"},
                              follow_redirects=True)
    assert b"Not counted" in saved.data
    assert b"exhibit-one.pdf" in saved.data and b"exhibit-two.pdf" in saved.data
    assert b"Counts as 1 agreement" not in saved.data


def test_tc_011_6_one_classification_applies_to_the_selection_with_one_audit_each(admin_client, owner_engine):
    ids = [_store(admin_client, f"multi-{index}.pdf", f"multi-{index}".encode()) for index in range(3)]
    response = admin_client.post("/files/classify", data={"file_id": [str(item) for item in ids],
                                                         "classification": "form"}, follow_redirects=True)
    assert response.status_code == 200
    for file_id in ids:
        row = re.search(rb'<tr data-file-id="%d".*?</tr>' % file_id, response.data, re.S).group(0)
        assert b"Form" in row
    assert len(audit_rows(owner_engine, "file.classify")) == 3
    too_many = admin_client.post("/files/classify", data={"file_id": [str(number) for number in range(1, 52)],
                                                         "classification": "other"})
    assert too_many.status_code == 400
    assert b"at most 50" in too_many.data
    row = re.search(rb'<tr data-file-id="%d".*?</tr>' % ids[0], admin_client.get("/library").data, re.S).group(0)
    assert b"Form" in row
    assert b"Other" not in row


def test_tc_011_7_anything_other_than_agreement_shows_not_counted(admin_client):
    file_id = _store(admin_client, "sample.pdf", b"sample")
    page = admin_client.post(f"/files/{file_id}/classification", data={"classification": "sample"},
                             follow_redirects=True)
    assert b"Sample" in page.data
    assert b"Not counted" in page.data


def test_tc_011_8_a_reviewer_and_an_admin_can_each_classify(admin_client, reviewer_client):
    admin_file = _store(admin_client, "admin-class.pdf", b"admin-class")
    reviewer_file = _store(reviewer_client, "reviewer-class.pdf", b"reviewer-class")
    assert admin_client.post(f"/files/{admin_file}/classification", data={"classification": "draft"}).status_code == 302
    assert reviewer_client.post(f"/files/{reviewer_file}/classification",
                                data={"classification": "proposal"}).status_code == 302
    library = admin_client.get("/library").data
    assert b"Draft" in library and b"Proposal" in library
