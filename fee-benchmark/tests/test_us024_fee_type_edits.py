"""CLI-US-024: Admin adds, renames and retires fee types and groups."""
from sqlalchemy import text

from conftest import audit_rows


def _type(owner_engine, name):
    with owner_engine.connect() as conn:
        return dict(conn.execute(text("SELECT * FROM fee_types WHERE name=:n"), {"n": name}).mappings().one())


def _group(owner_engine, name):
    with owner_engine.connect() as conn:
        return dict(conn.execute(text("SELECT * FROM fee_groups WHERE name=:n"), {"n": name}).mappings().one())


def _approve_fee(client, owner_engine, type_name, unit_name="Per month"):
    fee_type = _type(owner_engine, type_name)
    with owner_engine.connect() as conn:
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name=:n"), {"n": unit_name}).scalar()
    client.post("/fees", data={"name_as_written": "Made-up mapped fee", "amount_kind": "Dollar amount",
                               "amount": "10", "fee_type_id": str(fee_type["id"]),
                               "unit_basis_id": str(unit_id)})
    client.post("/fees/1/state", data={"state": "Approved"})
    return fee_type


def test_tc_024_1_admin_adds_a_type_and_it_is_selectable_on_fees(admin_client, owner_engine):
    group = _group(owner_engine, "Core fees")
    with owner_engine.connect() as conn:
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per month'")).scalar()
    response = admin_client.post("/admin/fee-types", data={
        "group_id": str(group["id"]), "name": "Made-up portal fee",
        "unit_basis_id": str(unit_id), "tiered": "yes", "notes": "Made-up note"})
    assert response.status_code == 302
    page = admin_client.get("/admin/fee-types")
    assert b"Made-up portal fee" in page.data
    assert b"Made-up portal fee" in admin_client.get("/fees").data


def test_tc_024_2_adding_scans_with_spaces_is_refused(admin_client):
    response = admin_client.post("/admin/fee-types", data={"group_id": "1", "name": "scans "})
    assert response.status_code == 400
    assert b"Already exists" in response.data


def test_tc_024_3_renaming_a_linked_type_updates_fees_and_keeps_the_link(admin_client, owner_engine):
    fee_type = _approve_fee(admin_client, owner_engine, "Tech fee")
    admin_client.post(f"/admin/fee-types/{fee_type['id']}/rename", data={"name": "Technology fee"})
    page = admin_client.get("/fees/1")
    assert b"Technology fee" in page.data
    with owner_engine.connect() as conn:
        linked = conn.execute(text("SELECT fee_type_id FROM fees WHERE id=1")).scalar()
    assert linked == fee_type["id"]


def test_tc_024_4_retire_hides_a_type_from_choices_and_unretire_offers_it_again(admin_client, owner_engine):
    fee_type = _approve_fee(admin_client, owner_engine, "Tech fee")
    admin_client.post(f"/admin/fee-types/{fee_type['id']}/retire")
    choices = admin_client.get("/fees").data.decode()
    options = choices.split('name="fee_type_id"')[1].split("</select>")[0]
    assert "Tech fee" not in options
    detail = admin_client.get("/fees/1").data
    assert b"Tech fee" in detail and b"Retired" in admin_client.get("/admin/fee-types").data
    admin_client.post(f"/admin/fee-types/{fee_type['id']}/unretire")
    restored = admin_client.get("/fees").data.decode().split('name="fee_type_id"')[1].split("</select>")[0]
    assert "Tech fee" in restored


def test_tc_024_5_admin_adds_a_group_and_a_type_can_go_in_it(admin_client, owner_engine):
    assert admin_client.post("/admin/fee-groups", data={"name": "Made-up extras"}).status_code == 302
    group = _group(owner_engine, "Made-up extras")
    admin_client.post("/admin/fee-types", data={"group_id": str(group["id"]), "name": "Made-up extra fee"})
    page = admin_client.get("/admin/fee-types").data.decode()
    assert "Made-up extras" in page and "Made-up extra fee" in page


def test_tc_024_6_moving_a_linked_type_keeps_fee_links(admin_client, owner_engine):
    fee_type = _approve_fee(admin_client, owner_engine, "Tech fee")
    other = _group(owner_engine, "Additional services")
    admin_client.post(f"/admin/fee-types/{fee_type['id']}/move", data={"group_id": str(other["id"])})
    with owner_engine.connect() as conn:
        row = dict(conn.execute(text("SELECT fee_type_id FROM fees WHERE id=1")).mappings().one())
        moved = conn.execute(text("SELECT group_id FROM fee_types WHERE id=:id"), {"id": fee_type["id"]}).scalar()
    assert row["fee_type_id"] == fee_type["id"]
    assert moved == other["id"]


def test_tc_024_7_reviewer_add_type_returns_403(reviewer_client):
    assert reviewer_client.post("/admin/fee-types", data={"group_id": "1", "name": "Nope"}).status_code == 403


def test_tc_024_8_every_type_and_group_change_is_audited(admin_client, owner_engine):
    group = _group(owner_engine, "Core fees")
    admin_client.post("/admin/fee-groups", data={"name": "Made-up extras"})
    admin_client.post("/admin/fee-types", data={"group_id": str(group["id"]), "name": "Made-up audit fee"})
    fee_type = _type(owner_engine, "Made-up audit fee")
    admin_client.post(f"/admin/fee-types/{fee_type['id']}/rename", data={"name": "Made-up audit fee 2"})
    admin_client.post(f"/admin/fee-types/{fee_type['id']}/retire")
    admin_client.post(f"/admin/fee-types/{fee_type['id']}/unretire")
    for action in ("fee_group.add", "fee_type.add", "fee_type.rename", "fee_type.retire", "fee_type.unretire"):
        row = audit_rows(owner_engine, action)[-1]
        assert row["old_values"] is not None and row["new_values"] is not None


def test_tc_024_9_rename_group_keeps_links_and_refuses_duplicate_names(admin_client, owner_engine):
    fee_type = _approve_fee(admin_client, owner_engine, "Tech fee")
    group = _group(owner_engine, "Core fees")
    admin_client.post(f"/admin/fee-groups/{group['id']}/rename", data={"name": "Core association fees"})
    page = admin_client.get("/admin/fee-types").data
    assert b"Core association fees" in page
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT fee_type_id FROM fees WHERE id=1")).scalar() == fee_type["id"]
        assert conn.execute(text("SELECT group_id FROM fee_types WHERE id=:id"), {"id": fee_type["id"]}).scalar() == group["id"]
    refused = admin_client.post(f"/admin/fee-groups/{group['id']}/rename", data={"name": "  additional services "})
    assert refused.status_code == 400 and b"Already exists" in refused.data
    renamed = _group(owner_engine, "Core association fees")
    assert renamed["id"] == group["id"]
    entry = audit_rows(owner_engine, "fee_group.rename")[-1]
    assert entry["old_values"]["name"] == "Core fees"
    assert entry["new_values"]["name"] == "Core association fees"


def test_tc_024_10_retire_group_keeps_types_and_is_not_offered_for_new_types(admin_client, owner_engine):
    fee_type = _approve_fee(admin_client, owner_engine, "Tech fee")
    group = _group(owner_engine, "Core fees")
    admin_client.post(f"/admin/fee-groups/{group['id']}/retire")
    page = admin_client.get("/admin/fee-types").data
    assert b"Retired" in page and b"Tech fee" in page
    with owner_engine.connect() as conn:
        still = dict(conn.execute(text("SELECT retired_at, group_id FROM fee_types WHERE id=:id"),
                                  {"id": fee_type["id"]}).mappings().one())
        linked = conn.execute(text("SELECT fee_type_id FROM fees WHERE id=1")).scalar()
        gone = conn.execute(text("SELECT retired_at FROM fee_groups WHERE id=:id"), {"id": group["id"]}).scalar()
    assert still["retired_at"] is None and still["group_id"] == group["id"]
    assert linked == fee_type["id"] and gone is not None
    add_form = admin_client.get("/admin/fee-types").data.decode()
    add_select = add_form.split("Add a fee type")[1].split('name="group_id"')[1].split("</select>")[0]
    assert "Core fees" not in add_select
    move_selects = add_form.split('action="/admin/fee-types/')
    assert all("Core fees" not in block.split('name="group_id"')[1].split("</select>")[0]
               for block in move_selects[1:] if 'name="group_id"' in block)
    assert audit_rows(owner_engine, "fee_group.retire")


def test_tc_024_11_reviewer_cannot_rename_or_retire_a_group(reviewer_client, owner_engine):
    group = _group(owner_engine, "Core fees")
    assert reviewer_client.post(f"/admin/fee-groups/{group['id']}/rename", data={"name": "Nope"}).status_code == 403
    assert reviewer_client.post(f"/admin/fee-groups/{group['id']}/retire").status_code == 403
    assert _group(owner_engine, "Core fees")["retired_at"] is None
