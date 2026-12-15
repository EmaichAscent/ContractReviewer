"""CLI-US-014: state and city come from the client's address."""
import re

from conftest import pdf_bytes, post_files


def _agree(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    file_id = client.get("/api/files").get_json()["files"][0]["id"]
    client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    return file_id


def _row(html, file_id):
    return re.search(rb'<tr data-file-id="%d".*?</tr>' % file_id, html, re.S).group(0)


def test_tc_014_1_a_package_shows_the_clients_state_and_city(admin_client):
    file_id = _agree(admin_client, "austin.pdf", b"austin")
    admin_client.post(f"/files/{file_id}/client", data={"new_name": "Austin Test Co", "new_city": "Austin",
                                                       "new_state": "TX"})
    page = admin_client.get(f"/files/{file_id}").data
    assert b'class="state-value">TX<' in page
    assert b'class="city-value">Austin<' in page
    row = _row(admin_client.get("/library").data, file_id)
    assert b'class="state-value">TX<' in row
    assert b'class="city-value">Austin<' in row


def test_tc_014_2_a_package_with_no_client_has_a_blank_location(admin_client):
    file_id = _agree(admin_client, "no-client.pdf", b"no-client")
    page = admin_client.get(f"/files/{file_id}").data
    assert b'class="state-value"></span>' in page or b'class="state-value">\n' in page or b'class="state-value">' in page
    state = re.search(rb'class="state-value">([^<]*)<', page).group(1).strip()
    city = re.search(rb'class="city-value">([^<]*)<', page).group(1).strip()
    assert state == b"" and city == b""
    assert b"Set a client to add location" in page


def test_tc_014_3_an_address_change_shows_on_every_package_for_that_client(admin_client):
    first = _agree(admin_client, "addr-one.pdf", b"addr-one")
    second = _agree(admin_client, "addr-two.pdf", b"addr-two")
    admin_client.post(f"/files/{first}/client", data={"new_name": "Address Test Co", "new_city": "Austin", "new_state": "TX"})
    client_id = re.search(rb"/admin/clients/(\d+)", admin_client.get(f"/files/{first}").data).group(1).decode()
    admin_client.post(f"/files/{second}/client", data={"client_id": client_id})
    admin_client.post(f"/admin/clients/{client_id}", data={"name": "Address Test Co", "city": "Dallas", "state": "TX"})
    library = admin_client.get("/library").data
    for file_id in (first, second):
        row = _row(library, file_id)
        assert b'class="city-value">Dallas<' in row
        assert b'class="state-value">TX<' in row


def test_tc_014_4_moving_a_package_to_another_client_shows_the_new_location(admin_client):
    origin = _agree(admin_client, "origin.pdf", b"origin")
    admin_client.post(f"/files/{origin}/client", data={"new_name": "Origin Test Co", "new_city": "Austin", "new_state": "TX"})
    other = _agree(admin_client, "other-home.pdf", b"other-home")
    admin_client.post(f"/files/{other}/client", data={"new_name": "Destination Test Co", "new_city": "Dallas", "new_state": "TX"})
    destination = re.search(rb'value="(\d+)"[^>]*>Destination Test Co', admin_client.get(f"/files/{origin}").data).group(1)
    admin_client.post(f"/files/{origin}/client", data={"client_id": destination.decode()})
    page = admin_client.get(f"/files/{origin}").data
    assert b'class="city-value">Dallas<' in page
    assert b'class="state-value">TX<' in page


def test_tc_014_5_an_attached_file_shows_the_main_files_location(admin_client):
    main = _agree(admin_client, "loc-main.pdf", b"loc-main")
    child = _agree(admin_client, "loc-child.pdf", b"loc-child")
    admin_client.post(f"/files/{main}/client", data={"new_name": "Location Test Co", "new_city": "Austin", "new_state": "TX"})
    admin_client.post(f"/files/{child}/attach", data={"main_id": main, "role": "exhibit"})
    page = admin_client.get(f"/files/{child}").data
    assert b'class="state-value">TX<' in page
    assert b'class="city-value">Austin<' in page


def test_tc_014_6_the_library_filters_by_the_clients_state(admin_client):
    texas = _agree(admin_client, "texas.pdf", b"texas")
    idaho = _agree(admin_client, "idaho.pdf", b"idaho")
    admin_client.post(f"/files/{texas}/client", data={"new_name": "Texas Test Co", "new_city": "Austin", "new_state": "TX"})
    admin_client.post(f"/files/{idaho}/client", data={"new_name": "Idaho Test Co", "new_city": "Boise", "new_state": "ID"})
    page = admin_client.get("/library?state=TX")
    names = re.findall(rb'class="file-link"[^>]*>([^<]+)', page.data)
    assert names == [b"texas.pdf"]
    assert b'id="match-count">1<' in page.data


def test_tc_014_7_a_package_has_no_location_field_and_the_location_address_is_404(reviewer_client):
    file_id = _agree(reviewer_client, "no-location-field.pdf", b"no-location-field")
    page = reviewer_client.get(f"/files/{file_id}").data
    names = re.findall(rb'name="([^"]+)"', page)
    assert b"state" not in names and b"city" not in names and b"location" not in names
    assert reviewer_client.post(f"/files/{file_id}/location", data={"state": "TX", "city": "Austin"}).status_code == 404
    assert reviewer_client.post(f"/api/files/{file_id}/location", data={"state": "TX", "city": "Austin"}).status_code == 404


def test_tc_014_8_a_reviewer_and_an_admin_can_filter_the_library_by_state(admin_client, reviewer_client):
    assert admin_client.get("/library?state=TX").status_code == 200
    assert reviewer_client.get("/library?state=TX").status_code == 200
