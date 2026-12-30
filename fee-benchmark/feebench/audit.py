"""Append-only audit log writer (CLI-US-005).

Every data change writes its entry in the SAME transaction as the change, so if
the entry cannot be written the change is rolled back (AC5). Entries never hold
passwords, password hashes, one-time links, session tokens or document text (AC6).
"""
from __future__ import annotations

import json

from sqlalchemy import text

# Actions implemented in Release 0A. Later stories add their own (classify,
# group, tag, date, fee approve/reject/edit/map/add, suggestion resolved,
# review complete/reopened, processing retry, fee-type/alternate-name change).
ACTIONS = {
    "auth.sign_in": "Signed in",
    "auth.sign_in_failed": "Failed sign-in",
    "auth.lockout": "Account locked (too many attempts)",
    "auth.sign_in_locked": "Sign-in refused while locked",
    "auth.sign_out": "Signed out",
    "auth.session_ended": "Session ended",
    "user.seed_admin": "First admin created by setup",
    "user.invite": "User invited",
    "user.role_change": "Role changed",
    "user.deactivate": "User deactivated",
    "user.reactivate": "User reactivated",
    "user.link_issued": "One-time link issued",
    "user.password_set": "Password set",
    "settings.change": "Setting changed",
    "file.upload": "File uploaded",
    "file.download": "File downloaded",
    "file.remove": "File removed",
    "file.restore": "File restored",
    "file.duplicate_refused": "duplicate refused",
    "file.classify": "Classification changed",
    "file.attach": "File attached",
    "file.detach": "File detached",
    "file.client": "Client tag changed",
    "file.contract_date": "Contract date changed",
    "file.age_flag_refresh": "Older-than-5-years flag refreshed",
    "client.create": "Client added",
    "client.update": "Client renamed or address changed",
    "unit_basis.add": "Unit basis added",
    "unit_basis.rename": "Unit basis renamed",
    "unit_basis.retire": "Unit basis retired",
    "fee_group.add": "Fee group added",
    "fee_group.rename": "Fee group renamed",
    "fee_group.retire": "Fee group retired",
    "fee_type.add": "Fee type added",
    "fee_type.rename": "Fee type renamed",
    "fee_type.move": "Fee type moved",
    "fee_type.retire": "Fee type retired",
    "fee_type.unretire": "Fee type un-retired",
    "fee_type.alias_add": "Alternate name added",
    "fee_type.alias_remove": "Alternate name removed",
    "fee.create": "Fee created",
    "fee.edit": "Fee edited",
    "fee.state": "Fee state changed",
    "file.retry": "File reading retried",
    "file.read_existing": "Existing files queued to be read",
    "file.extract": "Fees pulled out of a file",
    "file.extract_existing": "Fees pulled out of files already read",
    "file.duplicate_not": "Near-duplicate flag cleared",
    "file.duplicate_exclude": "File excluded as duplicate",
    "file.duplicate_undo": "Duplicate exclusion undone",
    "file.suggest_classify_accept": "Classification suggestion accepted",
    "file.suggest_date_accept": "Contract date suggestion accepted",
    "file.suggest_date_ignore": "Contract date suggestion ignored",
    "fee.rematch": "Unmapped fees re-matched",
}

FORBIDDEN_KEY_PARTS = ("password", "hash", "token", "secret", "link_url", "content", "text")


ALLOWED_KEYS = {"sha256", "content_type"}


class AuditWriteError(RuntimeError):
    pass


def _check(payload, where: str):
    if payload is None:
        return
    if isinstance(payload, dict):
        for k, v in payload.items():
            lk = str(k).lower()
            if any(part in lk for part in FORBIDDEN_KEY_PARTS) and lk not in ALLOWED_KEYS:
                raise AuditWriteError(f"refusing to log sensitive key {k!r} in {where}")
            _check(v, where)
    elif isinstance(payload, list):
        for v in payload:
            _check(v, where)


def record(conn, *, action: str, object_type: str, object_id=None, actor: dict | None = None,
           old: dict | None = None, new: dict | None = None, details: dict | None = None,
           actor_email: str | None = None) -> None:
    if action not in ACTIONS:
        raise AuditWriteError(f"unknown audit action {action!r}")
    for name, payload in (("old", old), ("new", new), ("details", details)):
        _check(payload, name)
    conn.execute(
        text(
            """INSERT INTO audit_log (user_id, user_email, action, object_type, object_id,
                                      old_values, new_values, details)
               VALUES (:user_id, :user_email, :action, :object_type, :object_id,
                       CAST(:old AS jsonb), CAST(:new AS jsonb), CAST(:details AS jsonb))"""
        ),
        {
            "user_id": actor["id"] if actor else None,
            "user_email": actor["email"] if actor else actor_email,
            "action": action,
            "object_type": object_type,
            "object_id": None if object_id is None else str(object_id),
            "old": None if old is None else json.dumps(old, default=str),
            "new": None if new is None else json.dumps(new, default=str),
            "details": None if details is None else json.dumps(details, default=str),
        },
    )
