"""Read-only audit log viewer (CLI-US-006). There are no edit or delete routes."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

from flask import Blueprint, abort, render_template, request, url_for

from ..access import ADMIN, access
from ..audit import ACTIONS
from ..db import all_rows, one, scalar, tx
from ..timeutil import ET

bp = Blueprint("audit_views", __name__)
PAGE_SIZE = 50
MSG_EMPTY = "No entries match these filters"


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def _filters():
    f = {
        "from": _parse_date(request.args.get("from")),
        "to": _parse_date(request.args.get("to")),
        "user": request.args.get("user", ""),
        "action": request.args.get("action", ""),
        "object_type": request.args.get("object_type", ""),
    }
    where, params = [], {}
    if f["from"]:
        where.append("a.occurred_at >= :from_ts")
        params["from_ts"] = datetime.combine(f["from"], time.min, tzinfo=ET)  # dates are ET calendar days
    if f["to"]:
        where.append("a.occurred_at < :to_ts")
        params["to_ts"] = datetime.combine(f["to"] + timedelta(days=1), time.min, tzinfo=ET)
    if f["user"]:
        if f["user"].isdigit():
            where.append("a.user_id = :user_id")
            params["user_id"] = int(f["user"])
        else:
            where.append("FALSE")
    if f["action"]:
        where.append("a.action = :action")
        params["action"] = f["action"]
    if f["object_type"]:
        where.append("a.object_type = :object_type")
        params["object_type"] = f["object_type"]
    return f, ("WHERE " + " AND ".join(where)) if where else "", params


@bp.get("/admin/audit")
@access(ADMIN)
def audit_list():
    f, where, params = _filters()
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    with tx() as conn:
        total = scalar(conn, f"SELECT count(*) FROM audit_log a {where}", **params)
        rows = all_rows(conn, f"""SELECT a.id, a.occurred_at, a.user_id, a.user_email, a.action, a.object_type,
                                         a.object_id
                                    FROM audit_log a {where}
                                   ORDER BY a.occurred_at DESC, a.id DESC
                                   LIMIT :lim OFFSET :off""", lim=PAGE_SIZE, off=(page - 1) * PAGE_SIZE, **params)
        users = all_rows(conn, "SELECT id, email FROM users ORDER BY email")
        object_types = [r["object_type"] for r in all_rows(
            conn, "SELECT DISTINCT object_type FROM audit_log ORDER BY object_type")]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    args = {k: v for k, v in request.args.items() if k != "page" and v}

    def page_url(n):
        return url_for("audit_views.audit_list", page=n, **args)

    return render_template("audit_list.html", rows=rows, total=total, page=page, pages=pages,
                           page_url=page_url, filters=f, users=users, actions=ACTIONS,
                           object_types=object_types, empty_message=MSG_EMPTY,
                           filtered=bool(where))


def _flatten(v):
    if v is None:
        return {}
    if isinstance(v, str):
        v = json.loads(v)
    return v if isinstance(v, dict) else {"value": v}


@bp.get("/admin/audit/<int:entry_id>")
@access(ADMIN)
def audit_detail(entry_id: int):
    with tx() as conn:
        e = one(conn, "SELECT * FROM audit_log WHERE id=:id", id=entry_id)
    if e is None:
        abort(404)
    old, new = _flatten(e["old_values"]), _flatten(e["new_values"])
    fields = sorted(set(old) | set(new))
    changes = [{"field": k, "old": old.get(k, ""), "new": new.get(k, "")} for k in fields]
    details = _flatten(e["details"])
    return render_template("audit_detail.html", e=e, changes=changes, details=details,
                           action_label=ACTIONS.get(e["action"], e["action"]))
