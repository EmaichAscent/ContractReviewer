"""Exact fee-name matching against fee types and alternate names (CLI-US-036).

Matching never approves a fee. Retired types are not used. An active type in a
retired group stays usable.
"""
from __future__ import annotations

from . import audit
from .db import all_rows, one, run
from .names import NameNorm
from .records import Result
from .timeutil import now

MSG_COUNT = "{n} fee{s} linked"


class FeeMatcher:
    @staticmethod
    def match_name(conn, name: str | None) -> tuple[int | None, str | None]:
        key = NameNorm.alias_key(name)
        if not key:
            return None, None
        for row in all_rows(conn, """SELECT id, name FROM fee_types
                                      WHERE retired_at IS NULL"""):
            if NameNorm.alias_key(row["name"]) == key:
                return row["id"], "Name"
        alias = one(conn, """SELECT a.fee_type_id, t.retired_at
                               FROM fee_type_aliases a
                               JOIN fee_types t ON t.id = a.fee_type_id
                              WHERE a.name_norm=:n""", n=key)
        if alias is None or alias["retired_at"] is not None:
            return None, None
        return alias["fee_type_id"], "Alternate name"

    @staticmethod
    def apply(conn, fee_id: int) -> None:
        row = one(conn, "SELECT * FROM fees WHERE id=:id FOR UPDATE", id=fee_id)
        if row is None or row["replaced_at"] is not None:
            return
        if row["fee_type_id"] is not None:
            return
        type_id, method = FeeMatcher.match_name(conn, row["name_as_written"])
        if type_id is None:
            run(conn, "UPDATE fees SET match_method=NULL WHERE id=:id", id=fee_id)
            return
        run(conn, """UPDATE fees SET fee_type_id=:t, match_method=:m, updated_at=:at
                      WHERE id=:id""", t=type_id, m=method, at=now(), id=fee_id)

    @staticmethod
    def rematch_unmapped(conn, actor: dict) -> Result:
        rows = all_rows(conn, """SELECT id FROM fees
                                  WHERE replaced_at IS NULL
                                    AND fee_type_id IS NULL
                                    AND state='Proposed'
                                  ORDER BY id FOR UPDATE""")
        linked = 0
        for row in rows:
            before = one(conn, "SELECT fee_type_id FROM fees WHERE id=:id", id=row["id"])
            FeeMatcher.apply(conn, row["id"])
            after = one(conn, "SELECT fee_type_id FROM fees WHERE id=:id", id=row["id"])
            if before["fee_type_id"] is None and after["fee_type_id"] is not None:
                linked += 1
        audit.record(conn, action="fee.rematch", object_type="fee", object_id="unmapped",
                     actor=actor, details={"linked": linked})
        suffix = "" if linked == 1 else "s"
        result = Result(True, f"{linked} fee{suffix} linked")
        result.linked = linked
        return result
