"""Near-duplicate flags (CLI-US-018).

Compare only files from the same client (Decision Q2). Files from different
clients are never flagged as duplicates of each other. Name checks can run
before text is read. Exclusion never deletes fees (Decision Q3 / CLI-US-026).
"""
from __future__ import annotations

import re
from pathlib import Path

from . import audit
from .db import all_rows, one, run, scalar
from .records import Result
from .timeutil import now

SIMILARITY = 0.90
SUFFIX = re.compile(
    r"(?:\s*[\(\[]\s*\d+\s*[\)\]]|\s*-\s*copy(?:\s*\d+)?|\s+copy(?:\s*\d+)?)$",
    re.IGNORECASE,
)


class NearDuplicates:
    @staticmethod
    def name_key(filename: str | None) -> str:
        stem = Path(filename or "").stem
        previous = None
        current = stem.strip()
        while current != previous:
            previous = current
            current = SUFFIX.sub("", current).strip()
        return " ".join(current.casefold().split())

    @staticmethod
    def shingles(text: str | None, size: int = 5) -> set[tuple[str, ...]]:
        words = re.findall(r"[a-z0-9]+", (text or "").casefold())
        if len(words) < size:
            return set()
        return {tuple(words[index:index + size]) for index in range(len(words) - size + 1)}

    @staticmethod
    def similarity(left: str | None, right: str | None) -> float:
        a = NearDuplicates.shingles(left)
        b = NearDuplicates.shingles(right)
        if not a or not b:
            return 0.0
        union = len(a | b)
        if union == 0:
            return 0.0
        return len(a & b) / union

    @staticmethod
    def same_client(left: dict, right: dict) -> bool:
        left_id = NearDuplicates._client_id(left)
        right_id = NearDuplicates._client_id(right)
        # Strict Q2: compare only when both files have the same assigned client.
        # A file with no client is never compared with anything.
        if left_id is None or right_id is None:
            return False
        return left_id == right_id

    @staticmethod
    def _client_id(row: dict):
        if row.get("attached_to") and row.get("parent_client_id") is not None:
            return row.get("parent_client_id")
        return row.get("client_id") if row.get("client_id") is not None else row.get("eff_client_id")

    @staticmethod
    def refresh_with_attachments(conn, file_id: int) -> None:
        NearDuplicates.refresh_file(conn, file_id)
        kids = all_rows(conn, "SELECT id FROM stored_files WHERE attached_to=:id AND removed_at IS NULL", id=file_id)
        for kid in kids:
            NearDuplicates.refresh_file(conn, kid["id"])

    @staticmethod
    def refresh_file(conn, file_id: int) -> None:
        row = NearDuplicates._file(conn, file_id)
        if row is None or row["removed_at"] is not None:
            return
        others = all_rows(conn, """SELECT f.*, p.client_id AS parent_client_id
                                     FROM stored_files f
                                     LEFT JOIN stored_files p ON p.id = f.attached_to
                                    WHERE f.removed_at IS NULL AND f.id <> :id""", id=file_id)
        mine = NearDuplicates._text(conn, file_id)
        my_key = NearDuplicates.name_key(row["original_name"])
        NearDuplicates._drop_cross_client(conn, row, others)
        for other in others:
            if not NearDuplicates.same_client(row, other):
                continue
            reason = None
            if my_key and my_key == NearDuplicates.name_key(other["original_name"]):
                reason = "name"
            elif mine and NearDuplicates.similarity(mine, NearDuplicates._text(conn, other["id"])) >= SIMILARITY:
                reason = "text"
            if reason:
                NearDuplicates._flag_pair(conn, file_id, other["id"], reason)

    @staticmethod
    def flags_for(conn, file_id: int) -> list[dict]:
        return all_rows(conn, """SELECT f.*, o.original_name AS other_name
                                   FROM near_duplicate_flags f
                                   JOIN stored_files o ON o.id = f.other_file_id
                                  WHERE f.file_id=:id AND f.resolved IS NULL
                                  ORDER BY f.id""", id=file_id)

    @staticmethod
    def not_duplicate(conn, file_id: int, actor: dict) -> Result:
        flags = NearDuplicates.flags_for(conn, file_id)
        if not flags:
            return Result(False, "No duplicate flag")
        others = {flag["other_file_id"] for flag in flags}
        for other_id in others | {file_id}:
            run(conn, """UPDATE near_duplicate_flags SET resolved='not_duplicate'
                          WHERE resolved IS NULL
                            AND ((file_id=:a AND other_file_id=:b) OR (file_id=:b AND other_file_id=:a))""",
                a=file_id, b=other_id if other_id != file_id else flags[0]["other_file_id"])
        # Clear every open pair that involved this file.
        run(conn, """UPDATE near_duplicate_flags SET resolved='not_duplicate'
                      WHERE resolved IS NULL AND (file_id=:id OR other_file_id=:id)""", id=file_id)
        audit.record(conn, action="file.duplicate_not", object_type="file", object_id=file_id, actor=actor,
                     details={"cleared": len(flags)})
        return Result(True, "Saved")

    @staticmethod
    def exclude(conn, file_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
        if row is None:
            return Result(False, "File not found", 404)
        if not NearDuplicates.flags_for(conn, file_id):
            return Result(False, "No duplicate flag")
        run(conn, "UPDATE stored_files SET duplicate_excluded=true, extract_queued=false WHERE id=:id", id=file_id)
        run(conn, """UPDATE near_duplicate_flags SET resolved='excluded'
                      WHERE resolved IS NULL AND (file_id=:id OR other_file_id=:id)""", id=file_id)
        audit.record(conn, action="file.duplicate_exclude", object_type="file", object_id=file_id, actor=actor,
                     new={"duplicate_excluded": True})
        return Result(True, "Saved")

    @staticmethod
    def undo(conn, file_id: int, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id FOR UPDATE", id=file_id)
        if row is None:
            return Result(False, "File not found", 404)
        if not row["duplicate_excluded"]:
            return Result(False, "File is not excluded as duplicate")
        run(conn, "UPDATE stored_files SET duplicate_excluded=false WHERE id=:id", id=file_id)
        run(conn, """UPDATE near_duplicate_flags SET resolved=NULL
                      WHERE resolved='excluded' AND (file_id=:id OR other_file_id=:id)""", id=file_id)
        audit.record(conn, action="file.duplicate_undo", object_type="file", object_id=file_id, actor=actor,
                     new={"duplicate_excluded": False})
        NearDuplicates.refresh_file(conn, file_id)
        from .processing import Processing
        Processing.after_classify(conn, file_id)
        return Result(True, "Saved")

    @staticmethod
    def _drop_cross_client(conn, row, others) -> None:
        for other in others:
            if NearDuplicates.same_client(row, other):
                continue
            run(conn, """DELETE FROM near_duplicate_flags
                          WHERE resolved IS NULL
                            AND ((file_id=:a AND other_file_id=:b) OR (file_id=:b AND other_file_id=:a))""",
                a=row["id"], b=other["id"])

    @staticmethod
    def _flag_pair(conn, left_id: int, right_id: int, reason: str) -> None:
        for file_id, other_id in ((left_id, right_id), (right_id, left_id)):
            existing = one(conn, """SELECT * FROM near_duplicate_flags
                                     WHERE file_id=:f AND other_file_id=:o""", f=file_id, o=other_id)
            if existing is None:
                run(conn, """INSERT INTO near_duplicate_flags (file_id, other_file_id, reason, created_at)
                             VALUES (:f, :o, :r, :t)""", f=file_id, o=other_id, r=reason, t=now())
            elif existing["resolved"] == "not_duplicate":
                continue
            elif existing["resolved"] is None and existing["reason"] != reason and reason == "text":
                run(conn, "UPDATE near_duplicate_flags SET reason=:r WHERE id=:id", r=reason, id=existing["id"])

    @staticmethod
    def _file(conn, file_id: int):
        return one(conn, """SELECT f.*, p.client_id AS parent_client_id
                              FROM stored_files f
                              LEFT JOIN stored_files p ON p.id = f.attached_to
                             WHERE f.id=:id""", id=file_id)

    @staticmethod
    def _text(conn, file_id: int) -> str:
        rows = all_rows(conn, "SELECT body FROM file_pages WHERE file_id=:id ORDER BY page_number", id=file_id)
        return "\n".join(row["body"] or "" for row in rows)

    @staticmethod
    def open_count(conn, file_id: int) -> int:
        return scalar(conn, """SELECT count(*) FROM near_duplicate_flags
                                WHERE file_id=:id AND resolved IS NULL""", id=file_id) or 0
