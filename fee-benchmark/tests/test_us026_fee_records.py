"""CLI-US-026: Fee record fields and states."""
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from conftest import _url_for_db, audit_rows


def _create(client, **extra):
    data = {"name_as_written": "Made-up management fee", "amount_kind": "Dollar amount", "amount": "100"}
    data.update(extra)
    return client.post("/fees", data=data)


def test_tc_026_1_new_fee_defaults_to_proposed_and_snapshot_matches(admin_client, owner_engine):
    assert _create(admin_client).status_code == 302
    with owner_engine.connect() as conn:
        row = dict(conn.execute(text("SELECT * FROM fees WHERE id=1")).mappings().one())
    assert row["state"] == "Proposed"
    assert row["as_read_snapshot"]["name_as_written"] == "Made-up management fee"
    assert row["as_read_snapshot"]["amount"] == "100"
    assert row["as_read_snapshot"]["state"] == "Proposed"


def test_tc_026_2_editing_a_fee_never_changes_the_as_read_snapshot(admin_client, reviewer_client, owner_engine, test_db):
    _create(admin_client)
    with owner_engine.connect() as conn:
        before = conn.execute(text("SELECT as_read_snapshot FROM fees WHERE id=1")).scalar()
    admin_client.post("/fees/1", data={"name_as_written": "Edited made-up fee", "amount_kind": "Dollar amount",
                                       "amount": "125"})
    reviewer_client.post("/fees/1", data={"name_as_written": "Reviewer edited fee", "amount_kind": "Dollar amount",
                                          "amount": "130"})
    with owner_engine.connect() as conn:
        after = conn.execute(text("SELECT as_read_snapshot, name_as_written FROM fees WHERE id=1")).mappings().one()
    assert after["as_read_snapshot"] == before
    assert after["name_as_written"] == "Reviewer edited fee"
    app_eng = create_engine(_url_for_db(test_db[0], "cli_fb_app"))
    try:
        with app_eng.begin() as conn:
            try:
                conn.execute(text("UPDATE fees SET as_read_snapshot='{}'::jsonb WHERE id=1"))
                blocked = False
            except DBAPIError:
                blocked = True
        assert blocked
    finally:
        app_eng.dispose()


def test_tc_026_3_approved_without_fee_type_is_refused(admin_client):
    _create(admin_client)
    response = admin_client.post("/fees/1/state", data={"state": "Approved"})
    assert response.status_code == 400
    assert b"Pick a fee type first" in response.data


def test_tc_026_4_approved_dollar_or_percentage_without_unit_basis_is_refused(admin_client, owner_engine):
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Management fee'")).scalar()
    _create(admin_client, fee_type_id=str(type_id))
    response = admin_client.post("/fees/1/state", data={"state": "Approved"})
    assert response.status_code == 400
    assert b"Pick a unit basis" in response.data


def test_tc_026_5_overlapping_tiers_are_refused(admin_client):
    response = admin_client.post("/fees", data={
        "name_as_written": "Made-up tiered fee", "amount_kind": "Percentage",
        "tier_lower": ["0", "50"], "tier_upper": ["100", "200"], "tier_rate": ["10", "8"]})
    assert response.status_code == 400
    assert b"Tiers overlap" in response.data


def test_tc_026_6_negative_amount_is_refused(admin_client):
    response = _create(admin_client, amount="-1")
    assert response.status_code == 400
    assert b"negative" in response.data.lower()


def test_tc_026_7_state_change_is_audited_with_actor_and_old_and_new(admin_client, admin, owner_engine):
    _create(admin_client)
    admin_client.post("/fees/1/state", data={"state": "Rejected"})
    entry = audit_rows(owner_engine, "fee.state")[-1]
    assert entry["user_id"] == admin["id"]
    assert entry["old_values"]["state"] == "Proposed"
    assert entry["new_values"]["state"] == "Rejected"


def test_approved_fee_cannot_clear_type_or_unit_basis(admin_client, owner_engine):
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Management fee'")).scalar()
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per month'")).scalar()
    _create(admin_client, fee_type_id=str(type_id), unit_basis_id=str(unit_id))
    assert admin_client.post("/fees/1/state", data={"state": "Approved"}).status_code == 302
    cleared_type = admin_client.post("/fees/1", data={
        "name_as_written": "Made-up management fee", "amount_kind": "Dollar amount", "amount": "100",
        "unit_basis_id": str(unit_id)})
    assert cleared_type.status_code == 400 and b"Pick a fee type first" in cleared_type.data
    cleared_unit = admin_client.post("/fees/1", data={
        "name_as_written": "Made-up management fee", "amount_kind": "Dollar amount", "amount": "100",
        "fee_type_id": str(type_id)})
    assert cleared_unit.status_code == 400 and b"Pick a unit basis" in cleared_unit.data
    with owner_engine.connect() as conn:
        row = dict(conn.execute(text("SELECT fee_type_id, unit_basis_id, state FROM fees WHERE id=1")).mappings().one())
    assert row == {"fee_type_id": type_id, "unit_basis_id": unit_id, "state": "Approved"}


def test_auto_accepted_is_refused_on_1a_routes(admin_client, owner_engine):
    _create(admin_client)
    response = admin_client.post("/fees/1/state", data={"state": "Auto-accepted"})
    assert response.status_code == 400
    assert b"Auto-accepted is not available" in response.data
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT state FROM fees WHERE id=1")).scalar() == "Proposed"


def test_retired_catalog_rows_are_refused_on_new_and_edited_fees(admin_client, owner_engine):
    with owner_engine.connect() as conn:
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per hour'")).scalar()
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Scans'")).scalar()
        group_id = conn.execute(text("SELECT id FROM fee_groups WHERE name='Core fees'")).scalar()
        core_type = conn.execute(text("SELECT id FROM fee_types WHERE name='Tech fee'")).scalar()
    admin_client.post(f"/admin/unit-bases/{unit_id}/retire")
    admin_client.post(f"/admin/fee-types/{type_id}/retire")
    refused_unit = _create(admin_client, unit_basis_id=str(unit_id))
    assert refused_unit.status_code == 400 and b"retired" in refused_unit.data.lower()
    refused_type = _create(admin_client, fee_type_id=str(type_id), name_as_written="Made-up scan fee")
    assert refused_type.status_code == 400 and b"retired" in refused_type.data.lower()
    _create(admin_client, name_as_written="Made-up open fee")
    edited = admin_client.post("/fees/1", data={
        "name_as_written": "Made-up open fee", "amount_kind": "Dollar amount", "amount": "100",
        "fee_type_id": str(type_id), "unit_basis_id": str(unit_id)})
    assert edited.status_code == 400
    admin_client.post(f"/admin/fee-groups/{group_id}/retire")
    kept = _create(admin_client, fee_type_id=str(core_type), name_as_written="Made-up core fee")
    assert kept.status_code == 302
    with owner_engine.connect() as conn:
        mapped = conn.execute(text(
            "SELECT fee_type_id FROM fees WHERE name_as_written='Made-up core fee'")).scalar()
    assert mapped == core_type


def test_non_finite_amount_is_refused_without_a_server_error(admin_client):
    for raw in ("NaN", "inf", "-inf", "Infinity"):
        response = _create(admin_client, amount=raw)
        assert response.status_code == 400, raw
        assert b"Enter a valid amount" in response.data


def test_tc_026_8_reviewer_delete_does_not_remove_the_fee(reviewer_client, admin_client, owner_engine):
    _create(admin_client)
    response = reviewer_client.delete("/fees/1")
    assert response.status_code in (403, 405)
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM fees")).scalar() == 1
