"""CLI-US-023: Seed fee-type list from Exhibit A and show it."""
import csv
from pathlib import Path

from sqlalchemy import text

from feebench.seedload import FEE_TYPES_CSV, SeedError, SeedLoader


GROUPS = [
    ("Core fees", 3),
    ("Delinquency processing (charged to owner)", 8),
    ("Office/Systems/Administrative", 19),
    ("Additional services", 26),
    ("Capital project coordination (tiered)", 1),
    ("Employee hourly rates", 6),
    ("Ownership transfers", 4),
    ("Transition", 4),
]


def test_tc_023_1_seed_loads_71_fee_types_in_8_groups(owner_engine):
    with owner_engine.connect() as conn:
        types = conn.execute(text("SELECT count(*) FROM fee_types")).scalar()
        groups = [r[0] for r in conn.execute(text("SELECT name FROM fee_groups ORDER BY sort_order, id"))]
        counts = [r[0] for r in conn.execute(text(
            """SELECT count(*) FROM fee_types t JOIN fee_groups g ON g.id=t.group_id
               GROUP BY g.id, g.sort_order ORDER BY g.sort_order"""))]
    assert types == 71
    assert groups == [name for name, _ in GROUPS]
    assert counts == [count for _, count in GROUPS]
    with open(FEE_TYPES_CSV, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 71
    with owner_engine.connect() as conn:
        stored = [dict(r._mapping) for r in conn.execute(text(
            "SELECT name, sort_order, unit_basis_note FROM fee_types ORDER BY sort_order"))]
    for csv_row, db_row in zip(rows, stored):
        assert db_row["name"] == csv_row["fee_type"]
        assert db_row["sort_order"] == int(csv_row["sort_order"])
        assert db_row["unit_basis_note"] == (csv_row["unit_basis_note_from_exhibit_a"] or "")


def test_tc_023_2_running_seed_a_second_time_keeps_71(owner_engine):
    with owner_engine.begin() as conn:
        SeedLoader.seed_fee_types(conn, FEE_TYPES_CSV)
        assert conn.execute(text("SELECT count(*) FROM fee_types")).scalar() == 71


def test_tc_023_3_management_fee_and_transition_management_fee_are_separate(owner_engine):
    with owner_engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(text(
            """SELECT t.name, g.name AS group_name FROM fee_types t
               JOIN fee_groups g ON g.id=t.group_id
               WHERE t.name IN ('Management fee', 'Management fee (transition)')
               ORDER BY t.sort_order"""))]
    assert rows == [
        {"name": "Management fee", "group_name": "Core fees"},
        {"name": "Management fee (transition)", "group_name": "Transition"},
    ]


def test_tc_023_4_capital_project_fee_is_tiered_and_holds_no_tier_rows(owner_engine, admin_client):
    with owner_engine.connect() as conn:
        row = dict(conn.execute(text(
            "SELECT * FROM fee_types WHERE name='Capital project coordination fee'")).mappings().one())
        tiers = conn.execute(text("SELECT count(*) FROM fee_tiers")).scalar()
    assert row["tiered"] is True
    assert tiers == 0
    page = admin_client.get("/fee-types")
    assert b"Tiered = True" in page.data
    assert b"$5-25k 10%" in page.data


def test_tc_023_5_no_seeded_fee_type_holds_a_dollar_amount_or_percentage(owner_engine):
    with owner_engine.connect() as conn:
        columns = [r[0] for r in conn.execute(text(
            """SELECT column_name FROM information_schema.columns
               WHERE table_name='fee_types'"""))]
        fees = conn.execute(text("SELECT count(*) FROM fees")).scalar()
    assert "amount" not in columns
    assert fees == 0


def test_tc_023_6_fee_types_page_shows_groups_in_template_order(admin_client):
    page = admin_client.get("/fee-types").data.decode()
    positions = [page.index(f'data-group="{name}"') for name, _ in GROUPS]
    assert positions == sorted(positions)
    assert "Charged to owner" in page
    assert "Per letter" in page


def test_tc_023_7_reviewer_can_view_fee_types_and_cannot_edit(reviewer_client):
    assert reviewer_client.get("/fee-types").status_code == 200
    assert reviewer_client.get("/admin/fee-types").status_code == 403
    assert reviewer_client.post("/admin/fee-types", data={"name": "Nope", "group_id": "1"}).status_code == 403


def test_tc_023_8_empty_group_name_stops_the_whole_seed(owner_engine, tmp_path):
    bad = tmp_path / "bad-fee-types.csv"
    bad.write_text(
        "sort_order,group,fee_type,unit_basis_note_from_exhibit_a\n"
        "1,Core fees,Management fee,\n"
        "2,,Broken type,\n",
        encoding="utf-8")
    with owner_engine.begin() as conn:
        conn.execute(text("TRUNCATE fee_type_aliases, fee_types, fee_groups RESTART IDENTITY CASCADE"))
        try:
            SeedLoader.seed_fee_types(conn, Path(bad))
            raised = None
        except SeedError as exc:
            raised = str(exc)
        count = conn.execute(text("SELECT count(*) FROM fee_types")).scalar()
    assert raised and "row 3" in raised
    assert count == 0
    # Put the real seed back for later tests in this process.
    with owner_engine.begin() as conn:
        SeedLoader.seed_all(conn)
