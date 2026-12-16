"""CLI-US-013: confidential client tags and address."""
import re

from conftest import audit_rows, pdf_bytes, post_files
from feebench.usstates import UsState


def _agree(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    file_id = client.get("/api/files").get_json()["files"][0]["id"]
    assert client.post(f"/files/{file_id}/classification", data={"classification": "agreement"}).status_code == 302
    return file_id


def _client_count(owner_engine):
    from sqlalchemy import text
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM clients")).scalar()


def test_tc_013_1_pick_an_existing_client_or_add_one_with_city_and_state(admin_client, owner_engine):
    assert len(UsState.CODES) == 51 and "DC" in UsState.CODES
    first = _agree(admin_client, "client-one.pdf", b"client-one")
    created = admin_client.post(f"/files/{first}/client", data={"new_name": "Maple Test Co", "new_city": "Austin",
                                                               "new_state": "TX"}, follow_redirects=True)
    assert b"Maple Test Co" in created.data
    assert b'class="state-value">TX<' in created.data
    assert b'class="city-value">Austin<' in created.data
    assert b"Confidential" in created.data
    assert _client_count(owner_engine) == 1
    second = _agree(admin_client, "client-two.pdf", b"client-two")
    client_id = re.search(rb'value="(\d+)"[^>]*>Maple Test Co', admin_client.get(f"/files/{second}").data).group(1)
    picked = admin_client.post(f"/files/{second}/client", data={"client_id": client_id.decode()}, follow_redirects=True)
    assert b"Maple Test Co" in picked.data
    assert _client_count(owner_engine) == 1


def test_tc_013_2_a_different_case_and_a_trailing_space_match_the_existing_client(admin_client, owner_engine):
    file_id = _agree(admin_client, "maple.pdf", b"maple")
    admin_client.post(f"/files/{file_id}/client", data={"new_name": "Maple Test Co", "new_city": "Austin",
                                                       "new_state": "TX"})
    other = _agree(admin_client, "maple-again.pdf", b"maple-again")
    admin_client.post(f"/files/{other}/client", data={"new_name": "maple test co ", "new_city": "Dallas",
                                                     "new_state": "TX"})
    assert _client_count(owner_engine) == 1
    page = admin_client.get(f"/files/{other}").data
    assert b"Maple Test Co" in page
    assert b'class="city-value">Austin<' in page


def test_tc_013_3_empty_long_or_incomplete_clients_are_refused(admin_client, owner_engine):
    file_id = _agree(admin_client, "invalid-client.pdf", b"invalid-client")
    empty = admin_client.post(f"/files/{file_id}/client", data={"new_name": "   "})
    assert b"Enter a client name" in empty.data
    long_name = admin_client.post(f"/files/{file_id}/client", data={"new_name": "M" * 101, "new_city": "Austin",
                                                                   "new_state": "TX"})
    assert b"Client name must be 100 characters or less" in long_name.data
    no_city = admin_client.post(f"/files/{file_id}/client", data={"new_name": "No City Test Co", "new_state": "TX"})
    assert b"Enter a city" in no_city.data
    no_state = admin_client.post(f"/files/{file_id}/client", data={"new_name": "No State Test Co", "new_city": "Austin"})
    assert b"Enter a state" in no_state.data
    assert _client_count(owner_engine) == 0


def test_tc_013_4_an_attached_file_shows_the_same_client_city_and_state(admin_client):
    main = _agree(admin_client, "tagged-main.pdf", b"tagged-main")
    child = _agree(admin_client, "tagged-child.pdf", b"tagged-child")
    admin_client.post(f"/files/{main}/client", data={"new_name": "Cedar Test LLC", "new_city": "Dallas", "new_state": "TX"})
    admin_client.post(f"/files/{child}/attach", data={"main_id": main, "role": "exhibit"})
    page = admin_client.get(f"/files/{child}").data
    assert b"Cedar Test LLC" in page
    assert b'class="state-value">TX<' in page
    assert b'class="city-value">Dallas<' in page


def test_tc_013_5_client_names_stay_out_of_addresses_titles_and_browser_storage(admin_client, app):
    file_id = _agree(admin_client, "address-safe.pdf", b"address-safe")
    admin_client.post(f"/files/{file_id}/client", data={"new_name": "Maple Test Co", "new_city": "Austin",
                                                       "new_state": "TX"})
    page = admin_client.get(f"/files/{file_id}")
    title = re.search(rb"<title>(.*?)</title>", page.data, re.S).group(1)
    assert b"Maple Test Co" not in title
    for href in re.findall(rb'href="([^"]*)"', page.data):
        assert b"Maple" not in href
    assert b"Maple" not in page.request.path.encode()
    for header in page.headers.getlist("Set-Cookie"):
        assert "Maple" not in header
    script = open(app.root_path + "/static/upload.js", encoding="utf-8").read()
    assert "localStorage" not in script and "sessionStorage" not in script
    library = admin_client.get("/library?client=1")
    library_title = re.search(rb"<title>(.*?)</title>", library.data, re.S).group(1)
    assert b"Maple Test Co" not in library_title
    assert b"client=1" in library.request.full_path.encode()


def test_tc_013_6_only_an_admin_can_rename_or_change_a_client_address(admin_client, reviewer_client, admin,
                                                                     owner_engine):
    reviewer_file = _agree(reviewer_client, "reviewer-new-client.pdf", b"reviewer-new-client")
    created = reviewer_client.post(
        f"/files/{reviewer_file}/client",
        data={"new_name": "Reviewer Test Co", "new_city": "Boise", "new_state": "ID"}, follow_redirects=True)
    assert b"Reviewer Test Co" in created.data
    client_id = re.search(rb"/admin/clients/(\d+)", admin_client.get(f"/files/{reviewer_file}").data).group(1).decode()
    refused = reviewer_client.post(f"/admin/clients/{client_id}", data={"name": "Renamed Test Co", "city": "Boise",
                                                                       "state": "ID"})
    assert refused.status_code == 403
    assert b"Reviewer Test Co" not in refused.data
    saved = admin_client.post(f"/admin/clients/{client_id}", data={"name": "Renamed Test Co", "city": "Meridian",
                                                                  "state": "ID"}, follow_redirects=True)
    assert saved.status_code == 200
    assert b"Meridian" in saved.data
    title = re.search(rb"<title>(.*?)</title>", saved.data, re.S).group(1)
    assert b"Renamed Test Co" not in title
    row = audit_rows(owner_engine, "client.update")[-1]
    assert row["user_id"] == admin["id"]
    assert row["old_values"]["city"] == "Boise" and row["new_values"]["city"] == "Meridian"


def test_tc_013_7_the_library_can_be_filtered_by_client(admin_client):
    maple = _agree(admin_client, "maple-file.pdf", b"maple-file")
    cedar = _agree(admin_client, "cedar-file.pdf", b"cedar-file")
    admin_client.post(f"/files/{maple}/client", data={"new_name": "Maple Test Co", "new_city": "Austin", "new_state": "TX"})
    admin_client.post(f"/files/{cedar}/client", data={"new_name": "Cedar Test LLC", "new_city": "Dallas", "new_state": "TX"})
    page = admin_client.get("/library?client=1")
    names = re.findall(rb'class="file-link"[^>]*>([^<]+)', page.data)
    assert names == [b"maple-file.pdf"]
    assert b'id="match-count">1<' in page.data


def test_tc_013_8_changing_a_clients_city_or_state_updates_every_tagged_package(admin_client):
    first = _agree(admin_client, "move-one.pdf", b"move-one")
    second = _agree(admin_client, "move-two.pdf", b"move-two")
    admin_client.post(f"/files/{first}/client", data={"new_name": "Moving Test Co", "new_city": "Austin", "new_state": "TX"})
    client_id = re.search(rb"/admin/clients/(\d+)", admin_client.get(f"/files/{first}").data).group(1).decode()
    admin_client.post(f"/files/{second}/client", data={"client_id": client_id})
    admin_client.post(f"/admin/clients/{client_id}", data={"name": "Moving Test Co", "city": "Dallas", "state": "TX"})
    library = admin_client.get("/library").data
    for file_id in (first, second):
        row = re.search(rb'<tr data-file-id="%d".*?</tr>' % file_id, library, re.S).group(0)
        assert b'class="city-value">Dallas<' in row
        assert b'class="state-value">TX<' in row
