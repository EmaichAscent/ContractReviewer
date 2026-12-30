"""CLI-US-036: Match fee names to fee types automatically."""
from sqlalchemy import text

from extracthelp import extract_agreement, fees_for
from madeup_fees import MadeUpFees


def _fee_named(owner_engine, file_id, name):
    rows = [row for row in fees_for(owner_engine, file_id) if name.casefold() in row["name_as_written"].casefold()]
    assert rows, name
    return rows[0]


def test_tc_036_1_exact_name_matches_with_method_name(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "match-name.pdf", MadeUpFees.pdf_table(
        [("certified mailings", "$12.50", "Per letter")]))
    fee = _fee_named(owner_engine, file_id, "certified mailings")
    with owner_engine.connect() as conn:
        type_name = conn.execute(text("SELECT name FROM fee_types WHERE id=:id"), {"id": fee["fee_type_id"]}).scalar()
    assert type_name == "Certified mailings"
    assert fee["match_method"] == "Name"


def test_tc_036_2_alternate_name_matches(admin_client, app, owner_engine):
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Certified mailings'")).scalar()
    admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"})
    file_id = extract_agreement(admin_client, app, "match-alias.pdf", MadeUpFees.pdf_table(
        [("Certified mail", "$12.50", "Per letter")]))
    fee = _fee_named(owner_engine, file_id, "Certified mail")
    assert fee["fee_type_id"] == type_id
    assert fee["match_method"] == "Alternate name"


def test_tc_036_3_unknown_name_stays_unmapped(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "unmapped.pdf", MadeUpFees.pdf_table(
        [("Made-up unknown levy", "$9.00", "Per item")]))
    fee = _fee_named(owner_engine, file_id, "Made-up unknown levy")
    assert fee["fee_type_id"] is None
    assert fee["state"] == "Proposed"


def test_tc_036_4_matched_fee_stays_proposed(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "still-proposed.pdf", MadeUpFees.pdf_table(
        [("Certified mailings", "$12.50", "Per letter")]))
    fee = _fee_named(owner_engine, file_id, "Certified mailings")
    assert fee["fee_type_id"] is not None
    assert fee["state"] == "Proposed"


def test_tc_036_5_admin_rematch_links_unmapped_proposed_only(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "rematch.pdf", MadeUpFees.pdf_table(
        [("Certified mail", "$12.50", "Per letter")]))
    fee = _fee_named(owner_engine, file_id, "Certified mail")
    assert fee["fee_type_id"] is None
    with owner_engine.begin() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Certified mailings'")).scalar()
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per letter'")).scalar()
        approved = conn.execute(text("""INSERT INTO fees
            (name_as_written, fee_type_id, amount_kind, amount, unit_basis_id, source_file_id, source_text,
             as_read_snapshot, state, origin)
            VALUES ('Certified mail', :t, 'Dollar amount', 12.50, :u, :f, 'approved',
                    '{"state":"Proposed"}'::jsonb, 'Approved', 'staff') RETURNING id"""),
            {"t": type_id, "u": unit_id, "f": file_id}).scalar()
        conn.execute(text("""INSERT INTO fee_type_aliases (fee_type_id, name, name_norm)
                             VALUES (:t, 'Certified mail', 'certified mail')"""), {"t": type_id})
    response = admin_client.post("/admin/fees/rematch", follow_redirects=True)
    assert response.status_code == 200
    assert b"linked" in response.data
    with owner_engine.connect() as conn:
        proposed = dict(conn.execute(text("SELECT fee_type_id, state FROM fees WHERE id=:id"),
                                     {"id": fee["id"]}).mappings().one())
        kept = dict(conn.execute(text("SELECT fee_type_id, state FROM fees WHERE id=:id"),
                                 {"id": approved}).mappings().one())
    assert proposed["fee_type_id"] == type_id
    assert kept["state"] == "Approved"
    assert kept["fee_type_id"] == type_id


def test_tc_036_6_reviewer_rematch_is_403(reviewer_client):
    assert reviewer_client.post("/admin/fees/rematch").status_code == 403
    assert reviewer_client.get("/admin/fees/rematch").status_code in (403, 405)


def test_tc_036_7_normalized_alternate_name_matches(admin_client, app, owner_engine):
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Certified mailings'")).scalar()
    admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"})
    file_id = extract_agreement(admin_client, app, "norm-alias.pdf", MadeUpFees.pdf_table(
        [("CERTIFIED  mail.", "$12.50", "Per letter")]))
    fee = _fee_named(owner_engine, file_id, "CERTIFIED")
    assert fee["fee_type_id"] == type_id
    assert fee["match_method"] == "Alternate name"


def test_tc_036_8_removing_alias_keeps_old_mapping_and_new_fee_is_unmapped(admin_client, app, owner_engine):
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Certified mailings'")).scalar()
    admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"})
    first = extract_agreement(admin_client, app, "alias-old.pdf", MadeUpFees.pdf_table(
        [("Certified mail", "$12.50", "Per letter")]))
    old = _fee_named(owner_engine, first, "Certified mail")
    assert old["fee_type_id"] == type_id
    with owner_engine.connect() as conn:
        alias_id = conn.execute(text("SELECT id FROM fee_type_aliases WHERE name='Certified mail'")).scalar()
    admin_client.post(f"/admin/fee-types/{type_id}/aliases/{alias_id}/remove")
    second = extract_agreement(admin_client, app, "alias-new.pdf", MadeUpFees.pdf_table(
        [("Certified mail", "$12.50", "Per letter")]))
    new = _fee_named(owner_engine, second, "Certified mail")
    with owner_engine.connect() as conn:
        kept = conn.execute(text("SELECT fee_type_id FROM fees WHERE id=:id"), {"id": old["id"]}).scalar()
    assert kept == type_id
    assert new["fee_type_id"] is None


def test_tc_036_9_active_type_in_retired_group_still_matches(admin_client, app, owner_engine):
    with owner_engine.connect() as conn:
        group_id = conn.execute(text("SELECT id FROM fee_groups WHERE name='Core fees'")).scalar()
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Tech fee'")).scalar()
    admin_client.post(f"/admin/fee-groups/{group_id}/retire")
    file_id = extract_agreement(admin_client, app, "retired-group.pdf", MadeUpFees.pdf_table(
        [("Tech fee", "$25.00", "Per month")]))
    fee = _fee_named(owner_engine, file_id, "Tech fee")
    assert fee["fee_type_id"] == type_id


def test_tc_036_10_retired_type_does_not_match(admin_client, app, owner_engine):
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Scans'")).scalar()
    admin_client.post(f"/admin/fee-types/{type_id}/retire")
    file_id = extract_agreement(admin_client, app, "retired-type.pdf", MadeUpFees.pdf_table(
        [("Scans", "$0.25", "Per page")]))
    fee = _fee_named(owner_engine, file_id, "Scans")
    assert fee["fee_type_id"] is None
    assert fee["state"] == "Proposed"
