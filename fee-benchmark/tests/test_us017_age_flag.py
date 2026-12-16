"""CLI-US-017: older-than-5-years flag.

Andrea, Dec 15, 2026: the flag refreshes monthly, not nightly. The monthly job
runs at 00:05 ET on the 1st. A contract date edit still updates the flag at once.
The job is a command only. It is not scheduled on Railway.

TC-017-6 (flagged fees still count on the counted-fees page) is deferred to
Release 1C. That page is CLI-US-046. The rule is already stored: the flag never
removes a package from counting.
"""
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from conftest import login, pdf_bytes, post_files
from feebench import ops
from feebench.records import AgeFlag, AgeFlagJob, CountingRules

ET = ZoneInfo("America/New_York")


def _agree(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    file_id = client.get("/api/files").get_json()["files"][0]["id"]
    client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    return file_id


def _age(client, file_id):
    page = client.get(f"/files/{file_id}").data
    return page.split(b'class="age">', 1)[1].split(b"</dd>", 1)[0].strip()


def _set_date(client, file_id, value, precision="full"):
    data = {"date_type": "effective", "precision": precision}
    if precision == "year":
        data["contract_year"] = value
    else:
        data["contract_date"] = value
    assert client.post(f"/files/{file_id}/contract-date", data=data).status_code == 302


def test_tc_017_1_exactly_five_years_is_not_older(admin_client, clock):
    clock.freeze(datetime(2026, 12, 1, 12, 0, tzinfo=ET))
    file_id = _agree(admin_client, "exactly-five.pdf", b"exactly-five")
    _set_date(admin_client, file_id, "2021-12-01")
    assert _age(admin_client, file_id) == b"No"
    assert AgeFlag.value("full", 2021, __import__("datetime").date(2021, 12, 1),
                         __import__("datetime").date(2026, 12, 1)) == "no"


def test_tc_017_2_one_day_past_five_years_is_flagged(admin_client, clock):
    clock.freeze(datetime(2026, 12, 1, 12, 0, tzinfo=ET))
    file_id = _agree(admin_client, "just-over.pdf", b"just-over")
    _set_date(admin_client, file_id, "2021-11-30")
    assert _age(admin_client, file_id) == b"Older than 5 years"


def test_tc_017_3_a_year_only_date_uses_december_31_and_the_monthly_job(admin_client, clock, test_db):
    clock.freeze(datetime(2026, 12, 31, 12, 0, tzinfo=ET))
    login(admin_client, "andrea@example.test")  # the jump past the idle window would end the old session
    file_id = _agree(admin_client, "year-2021.pdf", b"year-2021")
    _set_date(admin_client, file_id, "2021", precision="year")
    assert _age(admin_client, file_id) == b"No"
    assert b"Year only" in admin_client.get(f"/files/{file_id}").data
    # The clock crossing into 2027 is picked up by the monthly job, not by a nightly one.
    clock.freeze(datetime(2027, 1, 1, 0, 5, tzinfo=ET))
    login(admin_client, "andrea@example.test")
    assert _age(admin_client, file_id) == b"No"
    ops.recalculate_age_flags(test_db[1], as_of=datetime(2027, 1, 1, 0, 5, tzinfo=ET))
    assert _age(admin_client, file_id) == b"Older than 5 years"


def test_tc_017_4_editing_the_date_clears_the_flag_at_once(admin_client, clock):
    clock.freeze(datetime(2026, 12, 1, 12, 0, tzinfo=ET))
    file_id = _agree(admin_client, "edit-clears.pdf", b"edit-clears")
    _set_date(admin_client, file_id, "2020-01-01")
    assert _age(admin_client, file_id) == b"Older than 5 years"
    _set_date(admin_client, file_id, "2024-05-01")
    assert _age(admin_client, file_id) == b"No"


def test_tc_017_5_the_monthly_job_at_0005_et_on_the_1st_flags_what_crossed_since_the_last_run(
        admin_client, clock, test_db):
    assert AgeFlagJob.SCHEDULE == "00:05 ET on the 1st"
    assert AgeFlagJob.is_scheduled_moment(datetime(2026, 12, 1, 0, 5, tzinfo=ET))
    assert AgeFlagJob.is_scheduled_moment(datetime(2027, 1, 1, 0, 5, tzinfo=ET))
    assert not AgeFlagJob.is_scheduled_moment(datetime(2027, 1, 2, 0, 5, tzinfo=ET))
    assert not AgeFlagJob.is_scheduled_moment(datetime(2027, 1, 1, 0, 6, tzinfo=ET))
    assert not AgeFlagJob.is_scheduled_moment(datetime(2027, 1, 1, 0, 5, tzinfo=ZoneInfo("UTC")))
    railway = Path(__file__).resolve().parents[1] / "railway.toml"
    assert "recalculate-age-flags" not in railway.read_text()
    assert "cron" not in railway.read_text().lower()

    clock.freeze(datetime(2026, 11, 1, 0, 5, tzinfo=ET))
    crossed = _agree(admin_client, "crosses-later.pdf", b"crosses-later")
    already = _agree(admin_client, "already-old.pdf", b"already-old")
    stays = _agree(admin_client, "stays-new.pdf", b"stays-new")
    _set_date(admin_client, crossed, "2021-12-01")
    _set_date(admin_client, already, "2020-01-01")
    _set_date(admin_client, stays, "2023-06-01")
    assert _age(admin_client, crossed) == b"No"
    assert _age(admin_client, already) == b"Older than 5 years"
    assert _age(admin_client, stays) == b"No"
    ops.recalculate_age_flags(test_db[1], as_of=datetime(2026, 11, 1, 0, 5, tzinfo=ET))

    clock.freeze(datetime(2027, 1, 1, 0, 5, tzinfo=ET))
    login(admin_client, "andrea@example.test")
    assert _age(admin_client, crossed) == b"No"  # stored flag waits for the monthly job
    from sqlalchemy import create_engine
    engine = create_engine(test_db[1], future=True)
    with engine.begin() as conn:
        result = AgeFlagJob.run(conn, datetime(2027, 1, 1, 0, 5, tzinfo=ET))
    engine.dispose()
    assert result["newly_flagged"] == [crossed]
    assert _age(admin_client, crossed) == b"Older than 5 years"
    assert _age(admin_client, already) == b"Older than 5 years"
    assert _age(admin_client, stays) == b"No"
    # The flag does not stop an agreement from counting.
    assert CountingRules.counts_as_agreement({"removed_at": None, "attached_to": None, "classification": "agreement"})


def test_tc_017_7_an_undated_package_shows_date_unknown_and_no_flag(admin_client):
    file_id = _agree(admin_client, "no-flag.pdf", b"no-flag")
    age = _age(admin_client, file_id)
    assert age == b"Date unknown"
    assert b"Older than 5 years" not in age


def test_tc_017_8_an_attached_file_shows_the_main_files_flag_and_the_flag_is_read_only(
        admin_client, reviewer_client, clock):
    clock.freeze(datetime(2026, 12, 1, 12, 0, tzinfo=ET))
    main = _agree(admin_client, "flag-main.pdf", b"flag-main")
    child = _agree(admin_client, "flag-child.pdf", b"flag-child")
    _set_date(admin_client, main, "2020-01-01")
    admin_client.post(f"/files/{child}/attach", data={"main_id": main, "role": "exhibit"})
    assert _age(admin_client, child) == b"Older than 5 years"
    page = admin_client.get(f"/files/{child}").data
    assert b'name="age' not in page and b'name="older' not in page
    _set_date(admin_client, main, "2024-05-01")
    assert _age(reviewer_client, child) == b"No"
    for client in (admin_client, reviewer_client):
        assert client.post(f"/files/{child}/age-flag", data={"age_flag": "older"}).status_code == 404
