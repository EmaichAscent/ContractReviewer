"""Renamed or retired seed rows must survive re-seed and app restart."""
from sqlalchemy import text

from conftest import build_app
from feebench.seedload import SeedLoader


def _counts(owner_engine):
    with owner_engine.connect() as conn:
        return {
            "units": conn.execute(text("SELECT count(*) FROM unit_bases")).scalar(),
            "types": conn.execute(text("SELECT count(*) FROM fee_types")).scalar(),
            "groups": conn.execute(text("SELECT count(*) FROM fee_groups")).scalar(),
        }


def _names(owner_engine):
    with owner_engine.connect() as conn:
        return {
            "unit": conn.execute(text("SELECT name FROM unit_bases WHERE seed_key='unit:4'")).scalar(),
            "type": conn.execute(text("SELECT name FROM fee_types WHERE seed_key='type:1'")).scalar(),
            "group": conn.execute(text("SELECT name FROM fee_groups WHERE seed_key='group:core fees'")).scalar(),
            "old_unit": conn.execute(text("SELECT count(*) FROM unit_bases WHERE name='Per hour'")).scalar(),
            "old_type": conn.execute(text("SELECT count(*) FROM fee_types WHERE name='Management fee'")).scalar(),
            "old_group": conn.execute(text("SELECT count(*) FROM fee_groups WHERE name='Core fees'")).scalar(),
            "retired": conn.execute(text(
                "SELECT retired_at IS NOT NULL FROM unit_bases WHERE seed_key='unit:5'")).scalar(),
        }


def test_renamed_and_retired_seed_rows_survive_reseed_and_app_restart(
        admin_client, owner_engine, test_db, tmp_path):
    with owner_engine.connect() as conn:
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per hour'")).scalar()
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Management fee'")).scalar()
        group_id = conn.execute(text("SELECT id FROM fee_groups WHERE name='Core fees'")).scalar()
        retired_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per letter'")).scalar()
    assert admin_client.post(f"/admin/unit-bases/{unit_id}/rename", data={"name": "Hourly made-up"}).status_code == 302
    assert admin_client.post(f"/admin/fee-types/{type_id}/rename", data={"name": "Association management fee"}).status_code == 302
    assert admin_client.post(f"/admin/fee-groups/{group_id}/rename", data={"name": "Core association fees"}).status_code == 302
    assert admin_client.post(f"/admin/unit-bases/{retired_id}/retire").status_code == 302

    with owner_engine.begin() as conn:
        SeedLoader.seed_all(conn)
    restarted = build_app(test_db[0], "test", tmp_path / "restart-storage")
    try:
        counts = _counts(owner_engine)
        names = _names(owner_engine)
    finally:
        restarted.extensions["feebench_engine"].dispose()

    assert counts == {"units": 28, "types": 71, "groups": 8}
    assert names["unit"] == "Hourly made-up"
    assert names["type"] == "Association management fee"
    assert names["group"] == "Core association fees"
    assert names["old_unit"] == 0
    assert names["old_type"] == 0
    assert names["old_group"] == 0
    assert names["retired"] is True
