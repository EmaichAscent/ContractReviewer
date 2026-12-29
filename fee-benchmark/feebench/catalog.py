"""Unit bases, fee groups, fee types, and alternate names (CLI-US-022 to CLI-US-025)."""
from __future__ import annotations

from . import audit
from .db import all_rows, one, run, scalar
from .names import NameNorm
from .records import Result
from .timeutil import now

MSG_EXISTS = "Already exists"
MSG_EMPTY = "Enter a name"
MSG_OTHER_TYPE = "This is the name of another fee type"


class UnitBasisCatalog:
    @staticmethod
    def list_all(conn, *, include_retired: bool = True):
        sql = "SELECT * FROM unit_bases"
        if not include_retired:
            sql += " WHERE retired_at IS NULL"
        sql += " ORDER BY sort_order, id"
        return all_rows(conn, sql)

    @staticmethod
    def choices(conn):
        return UnitBasisCatalog.list_all(conn, include_retired=False)

    @staticmethod
    def add(conn, name: str | None, actor: dict) -> Result:
        shown = NameNorm.display(name)
        if not shown:
            return Result(False, MSG_EMPTY)
        if one(conn, "SELECT id FROM unit_bases WHERE name_norm=:n", n=NameNorm.casefold_trim(shown)):
            return Result(False, MSG_EXISTS)
        order = (scalar(conn, "SELECT coalesce(max(sort_order), 0) FROM unit_bases") or 0) + 1
        row = one(conn, """INSERT INTO unit_bases (name, name_norm, sort_order, created_at, updated_at)
                           VALUES (:name, :norm, :ord, :t, :t) RETURNING *""",
                  name=shown, norm=NameNorm.casefold_trim(shown), ord=order, t=now())
        audit.record(conn, action="unit_basis.add", object_type="unit_basis", object_id=row["id"], actor=actor,
                     old={"name": ""}, new={"name": shown})
        return Result(True, "Saved")

    @staticmethod
    def rename(conn, basis_id: int, name: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM unit_bases WHERE id=:id FOR UPDATE", id=basis_id)
        if row is None:
            return Result(False, "Unit basis not found", 404)
        shown = NameNorm.display(name)
        if not shown:
            return Result(False, MSG_EMPTY)
        taken = one(conn, "SELECT id FROM unit_bases WHERE name_norm=:n AND id<>:id",
                    n=NameNorm.casefold_trim(shown), id=basis_id)
        if taken:
            return Result(False, MSG_EXISTS)
        if row["name"] == shown:
            return Result(True, "Saved")
        run(conn, "UPDATE unit_bases SET name=:name, name_norm=:norm, updated_at=:t WHERE id=:id",
            name=shown, norm=NameNorm.casefold_trim(shown), t=now(), id=basis_id)
        audit.record(conn, action="unit_basis.rename", object_type="unit_basis", object_id=basis_id, actor=actor,
                     old={"name": row["name"]}, new={"name": shown})
        return Result(True, "Saved")

    @staticmethod
    def retire(conn, basis_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM unit_bases WHERE id=:id FOR UPDATE", id=basis_id)
        if row is None:
            return Result(False, "Unit basis not found", 404)
        if row["retired_at"] is not None:
            return Result(True, "Saved")
        run(conn, "UPDATE unit_bases SET retired_at=:t, updated_at=:t WHERE id=:id", t=now(), id=basis_id)
        audit.record(conn, action="unit_basis.retire", object_type="unit_basis", object_id=basis_id, actor=actor,
                     old={"name": row["name"], "retired": False}, new={"name": row["name"], "retired": True})
        return Result(True, "Saved")


class FeeTypeCatalog:
    @staticmethod
    def grouped(conn, *, include_retired_types: bool = True, include_retired_groups: bool = True):
        groups = all_rows(conn, "SELECT * FROM fee_groups ORDER BY sort_order, id")
        types = all_rows(conn, """SELECT t.*, g.name AS group_name, g.retired_at AS group_retired_at,
                                         u.name AS default_unit_basis_name
                                    FROM fee_types t
                                    JOIN fee_groups g ON g.id = t.group_id
                                    LEFT JOIN unit_bases u ON u.id = t.default_unit_basis_id
                                   ORDER BY g.sort_order, t.sort_order, t.id""")
        aliases = all_rows(conn, "SELECT * FROM fee_type_aliases ORDER BY id")
        by_type: dict[int, list] = {}
        for alias in aliases:
            by_type.setdefault(alias["fee_type_id"], []).append(alias)
        grouped = []
        for group in groups:
            if not include_retired_groups and group["retired_at"] is not None:
                continue
            members = []
            for item in types:
                if item["group_id"] != group["id"]:
                    continue
                if not include_retired_types and item["retired_at"] is not None:
                    continue
                item = dict(item)
                item["aliases"] = by_type.get(item["id"], [])
                item["retired"] = item["retired_at"] is not None
                members.append(item)
            grouped.append({**group, "retired": group["retired_at"] is not None, "types": members})
        return grouped

    @staticmethod
    def mapping_choices(conn):
        return all_rows(conn, """SELECT t.id, t.name, t.tiered, g.name AS group_name
                                   FROM fee_types t JOIN fee_groups g ON g.id = t.group_id
                                  WHERE t.retired_at IS NULL
                                  ORDER BY g.sort_order, t.sort_order, t.id""")

    @staticmethod
    def active_groups(conn):
        return all_rows(conn, "SELECT * FROM fee_groups WHERE retired_at IS NULL ORDER BY sort_order, id")

    @staticmethod
    def add_group(conn, name: str | None, actor: dict) -> Result:
        shown = NameNorm.display(name)
        if not shown:
            return Result(False, MSG_EMPTY)
        if one(conn, "SELECT id FROM fee_groups WHERE name_norm=:n", n=NameNorm.casefold_trim(shown)):
            return Result(False, MSG_EXISTS)
        order = (scalar(conn, "SELECT coalesce(max(sort_order), 0) FROM fee_groups") or 0) + 1
        row = one(conn, """INSERT INTO fee_groups (name, name_norm, sort_order, created_at, updated_at)
                           VALUES (:name, :norm, :ord, :t, :t) RETURNING *""",
                  name=shown, norm=NameNorm.casefold_trim(shown), ord=order, t=now())
        audit.record(conn, action="fee_group.add", object_type="fee_group", object_id=row["id"], actor=actor,
                     old={"name": ""}, new={"name": shown})
        return Result(True, "Saved")

    @staticmethod
    def rename_group(conn, group_id: int, name: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fee_groups WHERE id=:id FOR UPDATE", id=group_id)
        if row is None:
            return Result(False, "Group not found", 404)
        shown = NameNorm.display(name)
        if not shown:
            return Result(False, MSG_EMPTY)
        taken = one(conn, "SELECT id FROM fee_groups WHERE name_norm=:n AND id<>:id",
                    n=NameNorm.casefold_trim(shown), id=group_id)
        if taken:
            return Result(False, MSG_EXISTS)
        if row["name"] == shown:
            return Result(True, "Saved")
        run(conn, "UPDATE fee_groups SET name=:name, name_norm=:norm, updated_at=:t WHERE id=:id",
            name=shown, norm=NameNorm.casefold_trim(shown), t=now(), id=group_id)
        audit.record(conn, action="fee_group.rename", object_type="fee_group", object_id=group_id, actor=actor,
                     old={"name": row["name"]}, new={"name": shown})
        return Result(True, "Saved")

    @staticmethod
    def retire_group(conn, group_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fee_groups WHERE id=:id FOR UPDATE", id=group_id)
        if row is None:
            return Result(False, "Group not found", 404)
        if row["retired_at"] is not None:
            return Result(True, "Saved")
        run(conn, "UPDATE fee_groups SET retired_at=:t, updated_at=:t WHERE id=:id", t=now(), id=group_id)
        audit.record(conn, action="fee_group.retire", object_type="fee_group", object_id=group_id, actor=actor,
                     old={"name": row["name"], "retired": False}, new={"name": row["name"], "retired": True})
        return Result(True, "Saved")

    @staticmethod
    def add_type(conn, group_id: str | None, name: str | None, unit_basis_id: str | None,
                 tiered: str | None, notes: str | None, actor: dict) -> Result:
        shown = NameNorm.display(name)
        if not shown:
            return Result(False, MSG_EMPTY)
        try:
            gid = int(group_id)
        except (TypeError, ValueError):
            return Result(False, "Choose a group")
        group = one(conn, "SELECT * FROM fee_groups WHERE id=:id", id=gid)
        if group is None or group["retired_at"] is not None:
            return Result(False, "Choose a group")
        if one(conn, "SELECT id FROM fee_types WHERE name_norm=:n", n=NameNorm.casefold_trim(shown)):
            return Result(False, MSG_EXISTS)
        basis = None
        if (unit_basis_id or "").strip():
            try:
                basis = int(unit_basis_id)
            except ValueError:
                return Result(False, "Choose a unit basis")
            found = one(conn, "SELECT id FROM unit_bases WHERE id=:id AND retired_at IS NULL", id=basis)
            if found is None:
                return Result(False, "Choose a unit basis")
        order = (scalar(conn, "SELECT coalesce(max(sort_order), 0) FROM fee_types") or 0) + 1
        flag = (tiered or "").strip().lower() in ("1", "true", "yes", "on")
        row = one(conn, """INSERT INTO fee_types
                             (group_id, name, name_norm, sort_order, default_unit_basis_id, tiered, notes,
                              unit_basis_note, created_at, updated_at)
                           VALUES (:g, :name, :norm, :ord, :u, :tiered, :notes, '', :t, :t) RETURNING *""",
                  g=gid, name=shown, norm=NameNorm.casefold_trim(shown), ord=order, u=basis,
                  tiered=flag, notes=NameNorm.display(notes), t=now())
        audit.record(conn, action="fee_type.add", object_type="fee_type", object_id=row["id"], actor=actor,
                     old={"name": ""}, new={"name": shown, "group": group["name"], "tiered": flag})
        return Result(True, "Saved")

    @staticmethod
    def rename_type(conn, type_id: int, name: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fee_types WHERE id=:id FOR UPDATE", id=type_id)
        if row is None:
            return Result(False, "Fee type not found", 404)
        shown = NameNorm.display(name)
        if not shown:
            return Result(False, MSG_EMPTY)
        taken = one(conn, "SELECT id FROM fee_types WHERE name_norm=:n AND id<>:id",
                    n=NameNorm.casefold_trim(shown), id=type_id)
        if taken:
            return Result(False, MSG_EXISTS)
        if row["name"] == shown:
            return Result(True, "Saved")
        run(conn, "UPDATE fee_types SET name=:name, name_norm=:norm, updated_at=:t WHERE id=:id",
            name=shown, norm=NameNorm.casefold_trim(shown), t=now(), id=type_id)
        audit.record(conn, action="fee_type.rename", object_type="fee_type", object_id=type_id, actor=actor,
                     old={"name": row["name"]}, new={"name": shown})
        return Result(True, "Saved")

    @staticmethod
    def move_type(conn, type_id: int, group_id: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fee_types WHERE id=:id FOR UPDATE", id=type_id)
        if row is None:
            return Result(False, "Fee type not found", 404)
        try:
            gid = int(group_id)
        except (TypeError, ValueError):
            return Result(False, "Choose a group")
        group = one(conn, "SELECT * FROM fee_groups WHERE id=:id", id=gid)
        if group is None or group["retired_at"] is not None:
            return Result(False, "Choose a group")
        if row["group_id"] == gid:
            return Result(True, "Saved")
        old_group = one(conn, "SELECT name FROM fee_groups WHERE id=:id", id=row["group_id"])
        run(conn, "UPDATE fee_types SET group_id=:g, updated_at=:t WHERE id=:id", g=gid, t=now(), id=type_id)
        audit.record(conn, action="fee_type.move", object_type="fee_type", object_id=type_id, actor=actor,
                     old={"group": old_group["name"] if old_group else ""}, new={"group": group["name"]})
        return Result(True, "Saved")

    @staticmethod
    def retire_type(conn, type_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fee_types WHERE id=:id FOR UPDATE", id=type_id)
        if row is None:
            return Result(False, "Fee type not found", 404)
        if row["retired_at"] is not None:
            return Result(True, "Saved")
        run(conn, "UPDATE fee_types SET retired_at=:t, updated_at=:t WHERE id=:id", t=now(), id=type_id)
        audit.record(conn, action="fee_type.retire", object_type="fee_type", object_id=type_id, actor=actor,
                     old={"name": row["name"], "retired": False}, new={"name": row["name"], "retired": True})
        return Result(True, "Saved")

    @staticmethod
    def unretire_type(conn, type_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fee_types WHERE id=:id FOR UPDATE", id=type_id)
        if row is None:
            return Result(False, "Fee type not found", 404)
        if row["retired_at"] is None:
            return Result(True, "Saved")
        run(conn, "UPDATE fee_types SET retired_at=NULL, updated_at=:t WHERE id=:id", t=now(), id=type_id)
        audit.record(conn, action="fee_type.unretire", object_type="fee_type", object_id=type_id, actor=actor,
                     old={"name": row["name"], "retired": True}, new={"name": row["name"], "retired": False})
        return Result(True, "Saved")

    @staticmethod
    def add_alias(conn, type_id: int, name: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fee_types WHERE id=:id FOR UPDATE", id=type_id)
        if row is None:
            return Result(False, "Fee type not found", 404)
        shown = NameNorm.display(name)
        if not shown:
            return Result(False, MSG_EMPTY)
        key = NameNorm.alias_key(shown)
        if not key:
            return Result(False, MSG_EMPTY)
        other = one(conn, "SELECT id, name FROM fee_types WHERE name_norm=:n", n=NameNorm.casefold_trim(shown))
        if other and other["id"] != type_id:
            return Result(False, MSG_OTHER_TYPE)
        # Also treat an alias key that matches another type's name.
        for item in all_rows(conn, "SELECT id, name FROM fee_types"):
            if item["id"] != type_id and NameNorm.alias_key(item["name"]) == key:
                return Result(False, MSG_OTHER_TYPE)
        taken = one(conn, """SELECT a.id, t.name AS type_name FROM fee_type_aliases a
                               JOIN fee_types t ON t.id = a.fee_type_id WHERE a.name_norm=:n""", n=key)
        if taken:
            return Result(False, f"Already used by {taken['type_name']}")
        alias = one(conn, """INSERT INTO fee_type_aliases (fee_type_id, name, name_norm, created_at)
                             VALUES (:t, :name, :norm, :at) RETURNING *""",
                    t=type_id, name=shown, norm=key, at=now())
        audit.record(conn, action="fee_type.alias_add", object_type="fee_type", object_id=type_id, actor=actor,
                     old={"alternate_name": ""}, new={"alternate_name": shown})
        return Result(True, "Saved")

    @staticmethod
    def remove_alias(conn, type_id: int, alias_id: int, actor: dict) -> Result:
        alias = one(conn, "SELECT * FROM fee_type_aliases WHERE id=:id AND fee_type_id=:t FOR UPDATE",
                    id=alias_id, t=type_id)
        if alias is None:
            return Result(False, "Alternate name not found", 404)
        run(conn, "DELETE FROM fee_type_aliases WHERE id=:id", id=alias_id)
        audit.record(conn, action="fee_type.alias_remove", object_type="fee_type", object_id=type_id, actor=actor,
                     old={"alternate_name": alias["name"]}, new={"alternate_name": ""})
        return Result(True, "Saved")
