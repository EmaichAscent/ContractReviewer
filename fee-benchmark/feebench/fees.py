"""Fee records: fields, validation, states, and the immutable as-read snapshot (CLI-US-026)."""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

from . import audit
from .db import all_rows, one, run
from .records import Result
from .timeutil import now

AMOUNT_KINDS = ("Dollar amount", "Percentage", "At cost", "Included / no charge", "Other (text)")
STATES = ("Proposed", "Approved", "Rejected", "Auto-accepted")
STAFF_STATES = ("Proposed", "Approved", "Rejected")
MSG_AUTO = "Auto-accepted is not available"
MSG_RETIRED_TYPE = "That fee type is retired"
MSG_RETIRED_UNIT = "That unit basis is retired"
MSG_AMOUNT = "Enter a valid amount"
NEEDS_UNIT = ("Dollar amount", "Percentage")
MSG_TYPE = "Pick a fee type first"
MSG_UNIT = "Pick a unit basis"
MSG_OVERLAP = "Tiers overlap"
MSG_NEGATIVE = "Amount cannot be negative"
MSG_KIND = "Choose an amount kind"


class FeeBook:
    @staticmethod
    def list_all(conn):
        return all_rows(conn, """SELECT f.*, t.name AS fee_type_name, t.retired_at AS fee_type_retired_at,
                                        u.name AS unit_basis_name, u.retired_at AS unit_basis_retired_at
                                   FROM fees f
                                   LEFT JOIN fee_types t ON t.id = f.fee_type_id
                                   LEFT JOIN unit_bases u ON u.id = f.unit_basis_id
                                  WHERE f.replaced_at IS NULL
                                  ORDER BY f.id""")

    @staticmethod
    def get(conn, fee_id: int):
        row = one(conn, """SELECT f.*, t.name AS fee_type_name, t.retired_at AS fee_type_retired_at,
                                  u.name AS unit_basis_name
                             FROM fees f
                             LEFT JOIN fee_types t ON t.id = f.fee_type_id
                             LEFT JOIN unit_bases u ON u.id = f.unit_basis_id
                            WHERE f.id=:id""", id=fee_id)
        if row is None:
            return None
        row["tiers"] = all_rows(conn, "SELECT * FROM fee_tiers WHERE fee_id=:id ORDER BY sort_order, id", id=fee_id)
        return row

    @staticmethod
    def create(conn, form: dict, actor: dict) -> tuple[dict | None, Result]:
        parsed, problem = FeeBook._parse(conn, form, approving=False)
        if problem:
            return None, Result(False, problem)
        snapshot = FeeBook._snapshot(parsed)
        row = one(conn, """INSERT INTO fees
                             (name_as_written, fee_type_id, amount_kind, amount, amount_text, unit_basis_id,
                              source_file_id, source_page, source_sheet, source_cell_range, source_text,
                              confidence_label, client_state, as_read_snapshot, state, created_at, created_by,
                              updated_at, updated_by)
                           VALUES (:name, :type, :kind, :amount, :atext, :unit, :file, :page, :sheet, :cells,
                                   :source, :conf, :cstate, CAST(:snap AS jsonb), 'Proposed', :t, :u, :t, :u)
                           RETURNING *""",
                  name=parsed["name_as_written"], type=parsed["fee_type_id"], kind=parsed["amount_kind"],
                  amount=parsed["amount"], atext=parsed["amount_text"], unit=parsed["unit_basis_id"],
                  file=parsed["source_file_id"], page=parsed["source_page"], sheet=parsed["source_sheet"],
                  cells=parsed["source_cell_range"], source=parsed["source_text"], conf=parsed["confidence_label"],
                  cstate=parsed["client_state"], snap=json.dumps(snapshot, default=str), t=now(), u=actor["id"])
        FeeBook._save_tiers(conn, row["id"], parsed["tiers"])
        audit.record(conn, action="fee.create", object_type="fee", object_id=row["id"], actor=actor,
                     new={"state": "Proposed", "amount_kind": parsed["amount_kind"]})
        return FeeBook.get(conn, row["id"]), Result(True, "Saved")

    @staticmethod
    def update(conn, fee_id: int, form: dict, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fees WHERE id=:id FOR UPDATE", id=fee_id)
        if row is None:
            return Result(False, "Fee not found", 404)
        parsed, problem = FeeBook._parse(conn, form, approving=row["state"] == "Approved", current=row)
        if problem:
            return Result(False, problem)
        run(conn, """UPDATE fees SET name_as_written=:name, fee_type_id=:type, amount_kind=:kind, amount=:amount,
                            amount_text=:atext, unit_basis_id=:unit, source_file_id=:file, source_page=:page,
                            source_sheet=:sheet, source_cell_range=:cells, source_text=:source,
                            confidence_label=:conf, client_state=:cstate, updated_at=:t, updated_by=:u,
                            staff_edited=true
                      WHERE id=:id""",
            name=parsed["name_as_written"], type=parsed["fee_type_id"], kind=parsed["amount_kind"],
            amount=parsed["amount"], atext=parsed["amount_text"], unit=parsed["unit_basis_id"],
            file=parsed["source_file_id"], page=parsed["source_page"], sheet=parsed["source_sheet"],
            cells=parsed["source_cell_range"], source=parsed["source_text"], conf=parsed["confidence_label"],
            cstate=parsed["client_state"], t=now(), u=actor["id"], id=fee_id)
        FeeBook._save_tiers(conn, fee_id, parsed["tiers"])
        label = None
        if parsed["tiers"]:
            label = "Tiers overlap" if FeeBook._stored_tiers_overlap(conn, fee_id) else None
        run(conn, "UPDATE fees SET tier_label=:l WHERE id=:id", l=label, id=fee_id)
        audit.record(conn, action="fee.edit", object_type="fee", object_id=fee_id, actor=actor,
                     old={"amount_kind": row["amount_kind"], "state": row["state"]},
                     new={"amount_kind": parsed["amount_kind"], "state": row["state"]})
        result = Result(True, "Saved")
        if parsed["tiers"] and parsed["fee_type_id"]:
            kind = one(conn, "SELECT tiered FROM fee_types WHERE id=:id", id=parsed["fee_type_id"])
            if kind is not None and not kind["tiered"]:
                result.warning = "This type is not marked Tiered"
        return result

    @staticmethod
    def set_state(conn, fee_id: int, new_state: str | None, actor: dict) -> Result:
        row = one(conn, "SELECT * FROM fees WHERE id=:id FOR UPDATE", id=fee_id)
        if row is None:
            return Result(False, "Fee not found", 404)
        state = (new_state or "").strip()
        if state == "Auto-accepted":
            return Result(False, MSG_AUTO)
        if state not in STAFF_STATES:
            return Result(False, "Choose a state")
        if state == "Approved":
            if not row["fee_type_id"]:
                return Result(False, MSG_TYPE)
            if row["amount_kind"] in NEEDS_UNIT and not row["unit_basis_id"]:
                return Result(False, MSG_UNIT)
            if FeeBook._stored_tiers_overlap(conn, fee_id):
                return Result(False, MSG_OVERLAP)
        if row["state"] == state:
            return Result(True, "Saved")
        run(conn, "UPDATE fees SET state=:s, updated_at=:t, updated_by=:u WHERE id=:id",
            s=state, t=now(), u=actor["id"], id=fee_id)
        audit.record(conn, action="fee.state", object_type="fee", object_id=fee_id, actor=actor,
                     old={"state": row["state"]}, new={"state": state})
        return Result(True, "Saved")

    @staticmethod
    def _parse(conn, form: dict, approving: bool, current: dict | None = None) -> tuple[dict | None, str | None]:
        name = " ".join((form.get("name_as_written") or "").split())
        if not name:
            return None, "Enter the fee name as written"
        kind = (form.get("amount_kind") or "").strip()
        if kind not in AMOUNT_KINDS:
            return None, MSG_KIND
        amount, problem = FeeBook._amount(form.get("amount"))
        if problem:
            return None, problem
        fee_type_id = FeeBook._optional_id(form.get("fee_type_id"))
        if form.get("fee_type_id") and fee_type_id is None:
            return None, "Choose a fee type"
        if fee_type_id is not None:
            found = one(conn, """SELECT t.id, t.retired_at, g.retired_at AS group_retired
                                   FROM fee_types t JOIN fee_groups g ON g.id = t.group_id
                                  WHERE t.id=:id""", id=fee_type_id)
            if found is None:
                return None, "Choose a fee type"
            unchanged = current is not None and current.get("fee_type_id") == fee_type_id
            # An active type stays usable when its group is retired. Only the
            # type's own retired status blocks a new mapping.
            if found["retired_at"] is not None and not unchanged:
                return None, MSG_RETIRED_TYPE
        unit_id = FeeBook._optional_id(form.get("unit_basis_id"))
        if form.get("unit_basis_id") and unit_id is None:
            return None, "Choose a unit basis"
        if unit_id is not None:
            found = one(conn, "SELECT id, retired_at FROM unit_bases WHERE id=:id", id=unit_id)
            if found is None:
                return None, "Choose a unit basis"
            unchanged = current is not None and current.get("unit_basis_id") == unit_id
            if found["retired_at"] is not None and not unchanged:
                return None, MSG_RETIRED_UNIT
        file_id = FeeBook._optional_id(form.get("source_file_id"))
        page = FeeBook._optional_id(form.get("source_page"))
        conf = (form.get("confidence_label") or "").strip() or None
        if conf and conf not in ("High", "Medium", "Low"):
            return None, "Choose a confidence label"
        tiers, problem = FeeBook._tiers(form)
        if problem:
            return None, problem
        if approving:
            if not fee_type_id:
                return None, MSG_TYPE
            if kind in NEEDS_UNIT and not unit_id:
                return None, MSG_UNIT
        return {
            "name_as_written": name,
            "fee_type_id": fee_type_id,
            "amount_kind": kind,
            "amount": amount,
            "amount_text": " ".join((form.get("amount_text") or "").split()),
            "unit_basis_id": unit_id,
            "source_file_id": file_id,
            "source_page": page,
            "source_sheet": (form.get("source_sheet") or "").strip() or None,
            "source_cell_range": (form.get("source_cell_range") or "").strip() or None,
            "source_text": form.get("source_text") or "",
            "confidence_label": conf,
            "client_state": (form.get("client_state") or "").strip() or None,
            "tiers": tiers,
        }, None

    @staticmethod
    def _amount(raw) -> tuple[Decimal | None, str | None]:
        text = "" if raw is None else str(raw).strip()
        if not text:
            return None, None
        try:
            value = Decimal(text)
        except InvalidOperation:
            return None, MSG_AMOUNT
        if not value.is_finite():
            return None, MSG_AMOUNT
        if value < 0:
            return None, MSG_NEGATIVE
        return value, None

    @staticmethod
    def _optional_id(raw):
        text = "" if raw is None else str(raw).strip()
        if not text:
            return None
        if not text.isdigit():
            return None
        return int(text)

    @staticmethod
    def _tiers(form: dict) -> tuple[list[dict], str | None]:
        lowers = form.get("tier_lower") or []
        uppers = form.get("tier_upper") or []
        rates = form.get("tier_rate") or []
        if isinstance(lowers, str):
            lowers, uppers, rates = [lowers], [uppers], [rates]
        tiers = []
        for index, lower in enumerate(lowers):
            upper = uppers[index] if index < len(uppers) else ""
            rate = rates[index] if index < len(rates) else ""
            if not str(lower).strip() and not str(upper).strip() and not str(rate).strip():
                continue
            lo, problem = FeeBook._amount(lower)
            if problem:
                return [], problem
            hi, problem = FeeBook._amount(upper)
            if problem:
                return [], problem
            rt, problem = FeeBook._amount(rate)
            if problem:
                return [], problem
            tiers.append({"lower_bound": lo, "upper_bound": hi, "rate": rt, "sort_order": len(tiers) + 1})
        ordered = sorted(tiers, key=lambda item: (item["lower_bound"] is None, item["lower_bound"] or 0))
        for left, right in zip(ordered, ordered[1:]):
            if left["upper_bound"] is None or right["lower_bound"] is None:
                continue
            if left["upper_bound"] > right["lower_bound"]:
                return [], MSG_OVERLAP
        return tiers, None

    @staticmethod
    def _stored_tiers_overlap(conn, fee_id: int) -> bool:
        tiers = all_rows(conn, "SELECT * FROM fee_tiers WHERE fee_id=:id ORDER BY sort_order, id", id=fee_id)
        ordered = sorted(tiers, key=lambda item: (item["lower_bound"] is None, item["lower_bound"] or 0))
        for left, right in zip(ordered, ordered[1:]):
            if left["upper_bound"] is None or right["lower_bound"] is None:
                continue
            if left["upper_bound"] > right["lower_bound"]:
                return True
        return False

    @staticmethod
    def _save_tiers(conn, fee_id: int, tiers: list[dict]) -> None:
        run(conn, "DELETE FROM fee_tiers WHERE fee_id=:id", id=fee_id)
        for tier in tiers:
            run(conn, """INSERT INTO fee_tiers (fee_id, sort_order, lower_bound, upper_bound, rate)
                         VALUES (:f, :o, :lo, :hi, :r)""",
                f=fee_id, o=tier["sort_order"], lo=tier["lower_bound"], hi=tier["upper_bound"], r=tier["rate"])

    @staticmethod
    def _snapshot(parsed: dict) -> dict:
        return {
            "name_as_written": parsed["name_as_written"],
            "fee_type_id": parsed["fee_type_id"],
            "amount_kind": parsed["amount_kind"],
            "amount": None if parsed["amount"] is None else str(parsed["amount"]),
            "amount_text": parsed["amount_text"],
            "unit_basis_id": parsed["unit_basis_id"],
            "source_file_id": parsed["source_file_id"],
            "source_page": parsed["source_page"],
            "source_sheet": parsed["source_sheet"],
            "source_cell_range": parsed["source_cell_range"],
            "source_text": parsed["source_text"],
            "confidence_label": parsed["confidence_label"],
            "client_state": parsed["client_state"],
            "tiers": [
                {"lower_bound": None if t["lower_bound"] is None else str(t["lower_bound"]),
                 "upper_bound": None if t["upper_bound"] is None else str(t["upper_bound"]),
                 "rate": None if t["rate"] is None else str(t["rate"])}
                for t in parsed["tiers"]
            ],
            "state": "Proposed",
        }
