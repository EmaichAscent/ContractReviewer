"""CLI-US-022: Unit basis list."""
from sqlalchemy import text

from conftest import audit_rows
from feebench.seedload import SeedLoader


def _names(owner_engine):
    with owner_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT name, sort_order FROM unit_bases ORDER BY sort_order, id"))]


def test_tc_022_1_seeding_once_creates_28_and_a_second_seed_keeps_28(owner_engine):
    with owner_engine.begin() as conn:
        SeedLoader.seed_unit_bases(conn, SeedLoader_path())
        first = conn.execute(text("SELECT count(*) FROM unit_bases")).scalar()
        SeedLoader.seed_unit_bases(conn, SeedLoader_path())
        second = conn.execute(text("SELECT count(*) FROM unit_bases")).scalar()
    rows = _names(owner_engine)
    assert first == 28 and second == 28
    assert [row["sort_order"] for row in rows] == list(range(1, 29))
    assert rows[0]["name"] == "One time"
    assert rows[-1]["name"] == "Other (described in text)"


def SeedLoader_path():
    from feebench.seedload import UNIT_BASES_CSV
    return UNIT_BASES_CSV


def test_tc_022_2_admin_adds_per_vehicle_and_it_is_offered_on_a_fee(admin_client):
    assert admin_client.post("/admin/unit-bases", data={"name": "Per vehicle"}).status_code == 302
    page = admin_client.get("/unit-bases")
    assert b"Per vehicle" in page.data
    fees = admin_client.get("/fees")
    assert b"Per vehicle" in fees.data


def test_tc_022_3_adding_per_hour_again_is_refused_already_exists(admin_client, owner_engine):
    before = len(_names(owner_engine))
    response = admin_client.post("/admin/unit-bases", data={"name": "per hour"})
    assert response.status_code == 400
    assert b"Already exists" in response.data
    assert len(_names(owner_engine)) == before


def test_tc_022_4_used_unit_basis_cannot_be_deleted_and_retire_hides_it_from_new_fees(admin_client, owner_engine):
    with owner_engine.connect() as conn:
        basis_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per hour'")).scalar()
    admin_client.post("/fees", data={"name_as_written": "Made-up hourly fee", "amount_kind": "Dollar amount",
                                     "amount": "50", "unit_basis_id": str(basis_id)})
    page = admin_client.get("/unit-bases")
    assert b"Delete" not in page.data
    assert admin_client.post(f"/admin/unit-bases/{basis_id}/delete").status_code in (404, 405)
    assert admin_client.delete(f"/admin/unit-bases/{basis_id}").status_code in (404, 405)
    assert admin_client.post(f"/admin/unit-bases/{basis_id}/retire").status_code == 302
    fee_page = admin_client.get("/fees/1")
    assert b"Per hour" in fee_page.data
    new_fee = admin_client.get("/fees")
    # Retired values stay off the new-fee choices.
    assert b">Per hour<" not in new_fee.data


def test_tc_022_5_reviewer_cannot_change_unit_bases_but_can_read(reviewer_client, owner_engine):
    with owner_engine.connect() as conn:
        basis_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per hour'")).scalar()
        before = conn.execute(text("SELECT count(*) FROM unit_bases")).scalar()
    assert reviewer_client.get("/unit-bases").status_code == 200
    assert reviewer_client.post("/admin/unit-bases", data={"name": "Per vehicle"}).status_code == 403
    assert reviewer_client.post(f"/admin/unit-bases/{basis_id}/rename", data={"name": "Hourly"}).status_code == 403
    assert reviewer_client.post(f"/admin/unit-bases/{basis_id}/retire").status_code == 403
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM unit_bases")).scalar() == before
        assert conn.execute(text("SELECT name FROM unit_bases WHERE id=:id"), {"id": basis_id}).scalar() == "Per hour"


def test_tc_022_6_add_rename_and_retire_are_audited_with_old_and_new(admin_client, owner_engine):
    admin_client.post("/admin/unit-bases", data={"name": "Per vehicle"})
    with owner_engine.connect() as conn:
        basis_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per vehicle'")).scalar()
    admin_client.post(f"/admin/unit-bases/{basis_id}/rename", data={"name": "Per vehicle visit"})
    admin_client.post(f"/admin/unit-bases/{basis_id}/retire")
    added = audit_rows(owner_engine, "unit_basis.add")[-1]
    renamed = audit_rows(owner_engine, "unit_basis.rename")[-1]
    retired = audit_rows(owner_engine, "unit_basis.retire")[-1]
    assert added["old_values"]["name"] == "" and added["new_values"]["name"] == "Per vehicle"
    assert renamed["old_values"]["name"] == "Per vehicle" and renamed["new_values"]["name"] == "Per vehicle visit"
    assert retired["old_values"]["retired"] is False and retired["new_values"]["retired"] is True
