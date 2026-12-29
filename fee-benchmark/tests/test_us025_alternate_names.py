"""CLI-US-025: Alternate names for a fee type."""
from sqlalchemy import text

from conftest import audit_rows


def _type_id(owner_engine, name):
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT id FROM fee_types WHERE name=:n"), {"n": name}).scalar()


def test_tc_025_1_admin_adds_certified_mail_to_certified_mailings(admin_client, owner_engine):
    type_id = _type_id(owner_engine, "Certified mailings")
    assert admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"}).status_code == 302
    assert b"Certified mail" in admin_client.get("/admin/fee-types").data


def test_tc_025_2_same_alternate_name_on_a_second_type_is_refused(admin_client, owner_engine):
    first = _type_id(owner_engine, "Certified mailings")
    second = _type_id(owner_engine, "Scans")
    admin_client.post(f"/admin/fee-types/{first}/aliases", data={"name": "Certified mail"})
    response = admin_client.post(f"/admin/fee-types/{second}/aliases", data={"name": "Certified mail"})
    assert response.status_code == 400
    assert b"Already used by Certified mailings" in response.data


def test_tc_025_3_alternate_name_cannot_be_another_fee_type_name(admin_client, owner_engine):
    type_id = _type_id(owner_engine, "Copies")
    response = admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Scans"})
    assert response.status_code == 400
    assert b"This is the name of another fee type" in response.data


def test_tc_025_4_normalized_duplicate_alternate_name_is_refused(admin_client, owner_engine):
    type_id = _type_id(owner_engine, "Certified mailings")
    admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"})
    response = admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "CERTIFIED  mail."})
    assert response.status_code == 400
    assert b"Already used by Certified mailings" in response.data


def test_tc_025_5_removing_an_alternate_name_keeps_existing_fee_mapping(admin_client, owner_engine):
    type_id = _type_id(owner_engine, "Certified mailings")
    admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"})
    with owner_engine.connect() as conn:
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per letter'")).scalar()
        alias_id = conn.execute(text("SELECT id FROM fee_type_aliases WHERE name='Certified mail'")).scalar()
    admin_client.post("/fees", data={"name_as_written": "Certified mail", "amount_kind": "Dollar amount",
                                     "amount": "5", "fee_type_id": str(type_id), "unit_basis_id": str(unit_id)})
    admin_client.post(f"/admin/fee-types/{type_id}/aliases/{alias_id}/remove")
    with owner_engine.connect() as conn:
        linked = conn.execute(text("SELECT fee_type_id FROM fees WHERE id=1")).scalar()
        left = conn.execute(text("SELECT count(*) FROM fee_type_aliases WHERE name='Certified mail'")).scalar()
    assert linked == type_id and left == 0


def test_tc_025_6_reviewer_cannot_add_an_alternate_name_but_can_view(reviewer_client, owner_engine):
    type_id = _type_id(owner_engine, "Certified mailings")
    assert reviewer_client.get("/fee-types").status_code == 200
    assert reviewer_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"}).status_code == 403


def test_tc_025_7_add_and_remove_alternate_names_are_audited(admin_client, owner_engine):
    type_id = _type_id(owner_engine, "Certified mailings")
    admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Certified mail"})
    with owner_engine.connect() as conn:
        alias_id = conn.execute(text("SELECT id FROM fee_type_aliases WHERE name='Certified mail'")).scalar()
    admin_client.post(f"/admin/fee-types/{type_id}/aliases/{alias_id}/remove")
    assert audit_rows(owner_engine, "fee_type.alias_add")[-1]["new_values"]["alternate_name"] == "Certified mail"
    assert audit_rows(owner_engine, "fee_type.alias_remove")[-1]["old_values"]["alternate_name"] == "Certified mail"
