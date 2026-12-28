"""Idempotent seed of unit bases and fee types from the CSV files in seed/.

Parsed with the csv module. A bad fee-type file loads nothing (all-or-nothing).
"""
from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy import text

from .names import NameNorm

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"
UNIT_BASES_CSV = SEED_DIR / "unit-bases-seed.csv"
FEE_TYPES_CSV = SEED_DIR / "fee-types-seed.csv"


class SeedError(RuntimeError):
    pass


class SeedLoader:
    TIERED_TYPE = "Capital project coordination fee"

    @staticmethod
    def seed_all(conn, unit_path: Path | None = None, fee_path: Path | None = None) -> dict:
        units = SeedLoader.seed_unit_bases(conn, unit_path or UNIT_BASES_CSV)
        types = SeedLoader.seed_fee_types(conn, fee_path or FEE_TYPES_CSV)
        return {"unit_bases": units, "fee_types": types}

    @staticmethod
    def seed_unit_bases(conn, path: Path) -> int:
        rows = SeedLoader._read(path, ("sort_order", "unit_basis"))
        for index, row in enumerate(rows, start=2):
            name = NameNorm.display(row.get("unit_basis"))
            if not name:
                raise SeedError(f"Seed stopped: row {index} has an empty unit basis")
            try:
                order = int((row.get("sort_order") or "").strip())
            except ValueError as exc:
                raise SeedError(f"Seed stopped: row {index} has an invalid sort_order") from exc
            existing = conn.execute(text("SELECT id FROM unit_bases WHERE name_norm=:n"),
                                    {"n": NameNorm.casefold_trim(name)}).first()
            if existing:
                conn.execute(text("UPDATE unit_bases SET sort_order=:o WHERE id=:id"),
                             {"o": order, "id": existing[0]})
                continue
            conn.execute(text("""INSERT INTO unit_bases (name, name_norm, sort_order)
                                 VALUES (:name, :norm, :ord)"""),
                         {"name": name, "norm": NameNorm.casefold_trim(name), "ord": order})
        return conn.execute(text("SELECT count(*) FROM unit_bases")).scalar()

    @staticmethod
    def seed_fee_types(conn, path: Path) -> int:
        rows = SeedLoader._read(path, ("sort_order", "group", "fee_type", "unit_basis_note_from_exhibit_a"))
        parsed = []
        for index, row in enumerate(rows, start=2):
            group = NameNorm.display(row.get("group"))
            name = NameNorm.display(row.get("fee_type"))
            note = row.get("unit_basis_note_from_exhibit_a")
            note = "" if note is None else str(note)
            if not group:
                raise SeedError(f"Seed stopped: row {index} has an empty group name")
            if not name:
                raise SeedError(f"Seed stopped: row {index} has an empty fee type")
            try:
                order = int((row.get("sort_order") or "").strip())
            except ValueError as exc:
                raise SeedError(f"Seed stopped: row {index} has an invalid sort_order") from exc
            parsed.append((order, group, name, note, index))

        group_ids: dict[str, int] = {}
        group_order = 0
        for order, group, name, note, _index in parsed:
            gnorm = NameNorm.casefold_trim(group)
            if gnorm not in group_ids:
                found = conn.execute(text("SELECT id FROM fee_groups WHERE name_norm=:n"), {"n": gnorm}).first()
                if found:
                    group_ids[gnorm] = found[0]
                else:
                    group_order += 1
                    gid = conn.execute(text("""INSERT INTO fee_groups (name, name_norm, sort_order)
                                               VALUES (:name, :norm, :ord) RETURNING id"""),
                                       {"name": group, "norm": gnorm, "ord": order}).scalar()
                    group_ids[gnorm] = gid
            existing = conn.execute(text("SELECT id FROM fee_types WHERE name_norm=:n"),
                                    {"n": NameNorm.casefold_trim(name)}).first()
            if existing:
                continue
            tiered = name == SeedLoader.TIERED_TYPE
            conn.execute(text("""INSERT INTO fee_types
                                   (group_id, name, name_norm, sort_order, tiered, notes, unit_basis_note)
                                 VALUES (:g, :name, :norm, :ord, :tiered, '', :note)"""),
                         {"g": group_ids[gnorm], "name": name, "norm": NameNorm.casefold_trim(name),
                          "ord": order, "tiered": tiered, "note": note})
        return conn.execute(text("SELECT count(*) FROM fee_types")).scalar()

    @staticmethod
    def _read(path: Path, required: tuple[str, ...]) -> list[dict]:
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise SeedError("Seed stopped: the file has no header row")
            missing = [name for name in required if name not in reader.fieldnames]
            if missing:
                raise SeedError("Seed stopped: missing columns " + ", ".join(missing))
            return list(reader)
