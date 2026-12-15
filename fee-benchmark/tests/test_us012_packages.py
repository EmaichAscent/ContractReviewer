"""CLI-US-012: group exhibits and addenda with their agreement."""
import re

from conftest import audit_rows, pdf_bytes, post_files

ROLES = [b"Exhibit", b"Addendum", b"Fee schedule / companion list", b"Amendment"]


def _store(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    return client.get("/api/files").get_json()["files"][0]["id"]


def _agree(client, name, token):
    file_id = _store(client, name, token)
    assert client.post(f"/files/{file_id}/classification", data={"classification": "agreement"}).status_code == 302
    return file_id


def _row(html, file_id):
    return re.search(rb'<tr data-file-id="%d".*?</tr>' % file_id, html, re.S).group(0)


def test_tc_012_1_an_exhibit_shows_under_its_agreement_and_the_package_counts_as_one(admin_client):
    main = _agree(admin_client, "agreement-a.pdf", b"agreement-a")
    exhibit = _agree(admin_client, "agreement-b.pdf", b"agreement-b")
    saved = admin_client.post(f"/files/{exhibit}/attach", data={"main_id": main, "role": "exhibit"},
                              follow_redirects=True)
    assert b"Exhibit" in saved.data
    library = admin_client.get("/library").data
    assert library.find(b"agreement-a.pdf") < library.find(b"agreement-b.pdf")
    child = _row(library, exhibit)
    assert b'data-indent="1"' in child or b'class="attached"' in child
    assert b"Exhibit" in child
    parent = _row(library, main)
    assert b"Counts as 1 agreement" in parent
    assert b"Counts as 1 agreement" not in child


def test_tc_012_2_the_role_list_has_exactly_four_choices(admin_client):
    file_id = _store(admin_client, "roles.pdf", b"roles")
    block = re.search(rb'id="package-roles".*?</select>', admin_client.get(f"/files/{file_id}").data, re.S).group(0)
    assert re.findall(rb"<option[^>]*>([^<]*)</option>", block) == ROLES


def test_tc_012_3_a_file_that_is_not_an_agreement_cannot_be_attached(admin_client):
    main = _agree(admin_client, "real-agreement.pdf", b"real-agreement")
    other = _store(admin_client, "a-template.pdf", b"a-template")
    admin_client.post(f"/files/{other}/classification", data={"classification": "template"})
    response = admin_client.post(f"/files/{other}/attach", data={"main_id": main, "role": "exhibit"})
    assert response.status_code == 400
    assert b"Only files classified as Agreement can be attached" in response.data


def test_tc_012_4_a_file_cannot_be_attached_to_two_agreements(admin_client):
    first = _agree(admin_client, "package-a.pdf", b"package-a")
    second = _agree(admin_client, "package-c.pdf", b"package-c")
    child = _agree(admin_client, "package-b.pdf", b"package-b")
    assert admin_client.post(f"/files/{child}/attach", data={"main_id": first, "role": "exhibit"}).status_code == 302
    response = admin_client.post(f"/files/{child}/attach", data={"main_id": second, "role": "addendum"})
    assert response.status_code == 400
    assert b"File is already attached to another agreement" in response.data


def test_tc_012_5_an_attached_file_cannot_have_its_own_attachments(admin_client):
    parent = _agree(admin_client, "level-b.pdf", b"level-b")
    middle = _agree(admin_client, "level-a.pdf", b"level-a")
    child = _agree(admin_client, "level-c.pdf", b"level-c")
    assert admin_client.post(f"/files/{middle}/attach", data={"main_id": parent, "role": "exhibit"}).status_code == 302
    response = admin_client.post(f"/files/{child}/attach", data={"main_id": middle, "role": "amendment"})
    assert response.status_code == 400
    assert b"An attached file cannot have its own attachments" in response.data


def test_tc_012_6_a_file_cannot_be_attached_to_itself(admin_client):
    file_id = _agree(admin_client, "itself.pdf", b"itself")
    response = admin_client.post(f"/files/{file_id}/attach", data={"main_id": file_id, "role": "exhibit"})
    assert response.status_code == 400
    assert b"A file cannot be attached to itself" in response.data


def test_tc_012_7_detach_makes_the_file_its_own_package_and_is_audited(admin_client, admin, owner_engine):
    main = _agree(admin_client, "detach-main.pdf", b"detach-main")
    child = _agree(admin_client, "detach-child.pdf", b"detach-child")
    admin_client.post(f"/files/{child}/attach", data={"main_id": main, "role": "fee_schedule"})
    response = admin_client.post(f"/files/{child}/detach", follow_redirects=True)
    assert b"its own package" in response.data
    library = admin_client.get("/library").data
    assert b'data-indent="1"' not in _row(library, child)
    row = audit_rows(owner_engine, "file.detach")[-1]
    assert row["user_id"] == admin["id"]
    assert row["object_id"] == str(child)


def test_tc_012_8_an_attached_file_shows_the_main_files_client_and_date_and_cannot_differ(admin_client):
    main = _agree(admin_client, "inherit-main.pdf", b"inherit-main")
    child = _agree(admin_client, "inherit-child.pdf", b"inherit-child")
    admin_client.post(f"/files/{main}/client", data={"new_name": "Inherit Test Co", "new_city": "Austin", "new_state": "TX"})
    admin_client.post(f"/files/{main}/contract-date", data={"precision": "full", "contract_date": "2021-03-15",
                                                           "date_type": "effective"})
    admin_client.post(f"/files/{child}/attach", data={"main_id": main, "role": "exhibit"})
    page = admin_client.get(f"/files/{child}").data
    assert b"Inherit Test Co" in page
    assert b'class="state-value">TX<' in page
    assert b'class="city-value">Austin<' in page
    assert b"Mar 15, 2021" in page
    client = admin_client.post(f"/files/{child}/client", data={"new_name": "Other Test Co", "new_city": "Dallas",
                                                              "new_state": "TX"})
    dated = admin_client.post(f"/files/{child}/contract-date", data={"precision": "full", "contract_date": "2022-01-01",
                                                                    "date_type": "signing"})
    assert b"An attached file uses the agreement client" in client.data
    assert b"An attached file uses the agreement contract date" in dated.data
    again = admin_client.get(f"/files/{child}").data
    assert b"Inherit Test Co" in again and b"Other Test Co" not in again
    assert b"Mar 15, 2021" in again


def test_tc_012_9_a_reviewer_and_an_admin_can_attach_and_detach(admin_client, reviewer_client):
    admin_main = _agree(admin_client, "admin-main.pdf", b"admin-main")
    admin_child = _agree(admin_client, "admin-child.pdf", b"admin-child")
    reviewer_main = _agree(reviewer_client, "reviewer-main.pdf", b"reviewer-main")
    reviewer_child = _agree(reviewer_client, "reviewer-child.pdf", b"reviewer-child")
    assert admin_client.post(f"/files/{admin_child}/attach",
                             data={"main_id": admin_main, "role": "amendment"}).status_code == 302
    assert admin_client.post(f"/files/{admin_child}/detach").status_code == 302
    assert reviewer_client.post(f"/files/{reviewer_child}/attach",
                                data={"main_id": reviewer_main, "role": "exhibit"}).status_code == 302
    assert reviewer_client.post(f"/files/{reviewer_child}/detach").status_code == 302
