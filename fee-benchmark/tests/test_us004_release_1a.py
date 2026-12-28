"""CLI-US-004 regression checks for Release 1A edit routes."""
from sqlalchemy import text

EDIT_POSTS = [
    "/admin/unit-bases",
    "/admin/fee-types",
    "/admin/fee-groups",
]


def _ids(owner_engine):
    with owner_engine.connect() as conn:
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per hour'")).scalar()
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Scans'")).scalar()
        group_id = conn.execute(text("SELECT id FROM fee_groups WHERE name='Core fees'")).scalar()
    return unit_id, type_id, group_id


def _routes(owner_engine):
    unit_id, type_id, group_id = _ids(owner_engine)
    return [
        ("/admin/unit-bases", {"name": "Per vehicle"}),
        (f"/admin/unit-bases/{unit_id}/rename", {"name": "Per hour"}),
        (f"/admin/unit-bases/{unit_id}/retire", {}),
        ("/admin/fee-types", {"group_id": str(group_id), "name": "Made-up extra"}),
        (f"/admin/fee-types/{type_id}/rename", {"name": "Scans"}),
        (f"/admin/fee-types/{type_id}/move", {"group_id": str(group_id)}),
        (f"/admin/fee-types/{type_id}/retire", {}),
        (f"/admin/fee-types/{type_id}/unretire", {}),
        ("/admin/fee-groups", {"name": "Made-up group"}),
        (f"/admin/fee-groups/{group_id}/rename", {"name": "Core fees"}),
        (f"/admin/fee-groups/{group_id}/retire", {}),
        (f"/admin/fee-types/{type_id}/aliases", {"name": "Scan copy"}),
    ]


def test_tc_004_2_reviewer_gets_403_on_every_1a_edit_route(reviewer_client, owner_engine):
    for path, data in _routes(owner_engine):
        assert reviewer_client.post(path, data=data).status_code == 403, path


def test_tc_004_3_admin_gets_success_on_the_same_1a_edit_routes(admin_client, owner_engine):
    unit_id, type_id, group_id = _ids(owner_engine)
    assert admin_client.post("/admin/unit-bases", data={"name": "Per vehicle"}).status_code == 302
    assert admin_client.post(f"/admin/unit-bases/{unit_id}/rename", data={"name": "Per hour"}).status_code == 302
    assert admin_client.post("/admin/fee-types", data={"group_id": str(group_id), "name": "Made-up extra"}).status_code == 302
    assert admin_client.post(f"/admin/fee-types/{type_id}/rename", data={"name": "Scans"}).status_code == 302
    assert admin_client.post(f"/admin/fee-types/{type_id}/move", data={"group_id": str(group_id)}).status_code == 302
    assert admin_client.post("/admin/fee-groups", data={"name": "Made-up group"}).status_code == 302
    assert admin_client.post(f"/admin/fee-groups/{group_id}/rename", data={"name": "Core fees"}).status_code == 302
    assert admin_client.post(f"/admin/fee-types/{type_id}/aliases", data={"name": "Scan copy"}).status_code == 302
    assert admin_client.get("/admin/fee-types").status_code == 200
    assert admin_client.get("/unit-bases").status_code == 200


def test_tc_004_6_every_new_1a_route_declares_a_role(app):
    from feebench import access

    assert access.undeclared_routes(app) == []
    rules = {rule.rule for rule in app.url_map.iter_rules()}
    for path in ("/fee-types", "/unit-bases", "/fees", "/files/<int:file_id>/text",
                 "/files/<int:file_id>/retry", "/library/read-existing"):
        assert path in rules
