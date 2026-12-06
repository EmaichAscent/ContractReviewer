"""CLI-US-006: Admin views the audit log."""
import re
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from conftest import audit_rows

ROW = re.compile(rb'data-audit-id="(\d+)"')


def _seed(owner_engine, rows):
    with owner_engine.begin() as conn:
        for r in rows:
            conn.execute(text("""INSERT INTO audit_log (occurred_at, user_id, user_email, action, object_type, object_id,
                                                        old_values, new_values)
                                 VALUES (:t, :u, :ue, :a, :o, :oid, CAST(:old AS jsonb), CAST(:new AS jsonb))"""), r)


def test_us006_ac1_100k_entries_newest_50_first_in_under_3_seconds(admin_client, admin, owner_engine):
    with owner_engine.begin() as conn:
        conn.execute(text("""INSERT INTO audit_log (occurred_at, user_id, user_email, action, object_type, object_id)
                             SELECT now() - make_interval(secs => g), :u, :e,
                                    (ARRAY['file.upload','file.download','user.role_change','auth.sign_in'])[1 + g % 4],
                                    (ARRAY['file','file','user','user'])[1 + g % 4], (g % 500)::text
                               FROM generate_series(1, 100000) AS g"""), {"u": admin["id"], "e": admin["email"]})
        conn.execute(text("ANALYZE audit_log"))
        total = conn.execute(text("SELECT count(*) FROM audit_log")).scalar()
        newest = [r[0] for r in conn.execute(text(
            "SELECT id FROM audit_log ORDER BY occurred_at DESC, id DESC LIMIT 50"))]
    assert total >= 100000
    t0 = time.perf_counter()
    r = admin_client.get("/admin/audit")
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200
    ids = [int(i) for i in ROW.findall(r.data)]
    assert ids == newest and len(ids) == 50
    print(f"\naudit page with {total} entries loaded in {elapsed:.3f}s")
    assert elapsed < 3.0, elapsed
    assert f">{total}<".encode() in r.data
    r2 = admin_client.get("/admin/audit?page=2")
    assert len(ROW.findall(r2.data)) == 50 and set(ROW.findall(r2.data)).isdisjoint(ROW.findall(r.data))


def test_us006_ac2_four_filters_together_show_only_matches_with_count(admin_client, admin, reviewer, owner_engine):
    # 2026-11-10 15:00 UTC is 10:00 ET.
    base = datetime(2026, 11, 10, 15, 0, tzinfo=timezone.utc)
    rows = []
    for i in range(3):  # the 3 matches
        rows.append(dict(t=base + timedelta(hours=i), u=reviewer["id"], ue=reviewer["email"], a="file.upload",
                         o="file", oid=str(i), old=None, new=None))
    rows += [
        dict(t=base, u=admin["id"], ue=admin["email"], a="file.upload", o="file", oid="9", old=None, new=None),  # user
        dict(t=base, u=reviewer["id"], ue=reviewer["email"], a="file.download", o="file", oid="9", old=None, new=None),
        dict(t=base, u=reviewer["id"], ue=reviewer["email"], a="file.upload", o="user", oid="9", old=None, new=None),
        dict(t=base - timedelta(days=5), u=reviewer["id"], ue=reviewer["email"], a="file.upload", o="file", oid="9",
             old=None, new=None),  # date
        # 2026-11-12 04:30 UTC is still Nov 11 in ET: inside a Nov 10-11 ET range.
        dict(t=datetime(2026, 11, 12, 4, 30, tzinfo=timezone.utc), u=reviewer["id"], ue=reviewer["email"],
             a="file.upload", o="file", oid="late-et", old=None, new=None),
    ]
    _seed(owner_engine, rows)
    q = f"/admin/audit?from=2026-11-10&to=2026-11-11&user={reviewer['id']}&action=file.upload&object_type=file"
    r = admin_client.get(q)
    ids = ROW.findall(r.data)
    assert len(ids) == 4
    assert b'<span id="match-count">4</span>' in r.data and b"match these filters" in r.data
    with owner_engine.connect() as conn:
        got = conn.execute(text("SELECT user_id, action, object_type FROM audit_log WHERE id = ANY(:ids)"),
                           {"ids": [int(i) for i in ids]}).all()
    assert set(got) == {(reviewer["id"], "file.upload", "file")}


def test_us006_ac3_field_change_entry_shows_old_and_new_side_by_side(admin_client, reviewer):
    admin_client.post(f"/admin/users/{reviewer['id']}/role", data={"role": "admin"})
    r = admin_client.get("/admin/audit?action=user.role_change")
    entry = ROW.findall(r.data)[0].decode()
    page = admin_client.get(f"/admin/audit/{entry}").data
    assert b"<th>Old value</th><th>New value</th>" in page
    assert re.search(rb'<td>role</td><td class="old">reviewer</td><td class="new">admin</td>', page)


def test_us006_ac4_filter_with_no_matches_shows_empty_state(admin_client):
    r = admin_client.get("/admin/audit?action=file.remove&from=2001-01-01&to=2001-01-02")
    assert r.status_code == 200
    assert b"No entries match these filters" in r.data and not ROW.findall(r.data)


def test_us006_ac5_reviewer_gets_403_on_audit_log(reviewer_client):
    for path in ("/admin/audit", "/admin/audit?action=auth.sign_in", "/admin/audit/1"):
        r = reviewer_client.get(path)
        assert r.status_code == 403 and b"data-audit-id" not in r.data


def test_us006_ac6_no_edit_or_delete_controls_exist(app, admin_client, reviewer):
    admin_client.post(f"/admin/users/{reviewer['id']}/role", data={"role": "admin"})
    entry = ROW.findall(admin_client.get("/admin/audit").data)[0].decode()
    for path in ("/admin/audit", f"/admin/audit/{entry}"):
        main = admin_client.get(path).data.split(b"<main>", 1)[1]
        assert b'method="post"' not in main.lower()
        buttons = re.findall(rb"<button[^>]*>([^<]*)</button>", main)
        assert buttons in ([b"Filter"], []), buttons
        links = [t.strip().lower() for t in re.findall(rb"<a [^>]*>([^<]*)</a>", main)]
        assert not [t for t in links if any(w in t for w in (b"edit", b"delete", b"remove"))], links
    for rule in app.url_map.iter_rules():
        if rule.rule.startswith("/admin/audit") or rule.endpoint.startswith("audit_views."):
            assert rule.methods - {"HEAD", "OPTIONS"} == {"GET"}, rule.rule
    for method in ("post", "put", "patch", "delete"):
        assert getattr(admin_client, method)(f"/admin/audit/{entry}").status_code == 405
