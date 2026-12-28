"""Idempotent seed of unit bases and fee types from the CSV files in seed/.

Parsed with the csv module. A bad fee-type file loads nothing (all-or-nothing).
Each seeded row keeps an immutable seed_key, so an admin rename or retire is
not treated as a missing seed row on the next startup or migrate.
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
    def unit_key(order: int) -> str:
        return f"unit:{order}"

    @staticmethod
    def group_key(name: str) -> str:
        return "group:" + NameNorm.casefold_trim(name)

    @staticmethod
    def type_key(order: int) -> str:
        return f"type:{order}"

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
            key = SeedLoader.unit_key(order)
            if SeedLoader._claimed(conn, "unit_bases", key, NameNorm.casefold_trim(name)):
                continue
            conn.execute(text("""INSERT INTO unit_bases (name, name_norm, seed_key, sort_order)
                                 VALUES (:name, :norm, :key, :ord)"""),
                         {"name": name, "norm": NameNorm.casefold_trim(name), "key": key, "ord": order})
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
        for order, group, name, note, _index in parsed:
            gkey = SeedLoader.group_key(group)
            if gkey not in group_ids:
                group_ids[gkey] = SeedLoader._group_id(conn, group, gkey, order)
            tkey = SeedLoader.type_key(order)
            if SeedLoader._claimed(conn, "fee_types", tkey, NameNorm.casefold_trim(name)):
                continue
            tiered = name == SeedLoader.TIERED_TYPE
            conn.execute(text("""INSERT INTO fee_types
                                   (group_id, name, name_norm, seed_key, sort_order, tiered, notes, unit_basis_note)
                                 VALUES (:g, :name, :norm, :key, :ord, :tiered, '', :note)"""),
                         {"g": group_ids[gkey], "name": name, "norm": NameNorm.casefold_trim(name),
                          "key": tkey, "ord": order, "tiered": tiered, "note": note})
        return conn.execute(text("SELECT count(*) FROM fee_types")).scalar()

    @staticmethod
    def _group_id(conn, name: str, key: str, order: int) -> int:
        found = conn.execute(text("SELECT id FROM fee_groups WHERE seed_key=:k"), {"k": key}).first()
        if found:
            return found[0]
        by_name = conn.execute(text("SELECT id, seed_key FROM fee_groups WHERE name_norm=:n"),
                               {"n": NameNorm.casefold_trim(name)}).first()
        if by_name:
            if by_name[1] is None:
                conn.execute(text("UPDATE fee_groups SET seed_key=:k WHERE id=:id"), {"k": key, "id": by_name[0]})
            return by_name[0]
        return conn.execute(text("""INSERT INTO fee_groups (name, name_norm, seed_key, sort_order)
                                    VALUES (:name, :norm, :key, :ord) RETURNING id"""),
                            {"name": name, "norm": NameNorm.casefold_trim(name), "key": key, "ord": order}).scalar()

    @staticmethod
    def _claimed(conn, table: str, key: str, name_norm: str) -> bool:
        """True when this seed row is already present, including after a rename."""
        found = conn.execute(text(f"SELECT id FROM {table} WHERE seed_key=:k"), {"k": key}).first()
        if found:
            return True
        by_name = conn.execute(text(f"SELECT id, seed_key FROM {table} WHERE name_norm=:n"),
                               {"n": name_norm}).first()
        if by_name is None:
            return False
        if by_name[1] is None:
            conn.execute(text(f"UPDATE {table} SET seed_key=:k WHERE id=:id"), {"k": key, "id": by_name[0]})
        return True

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
