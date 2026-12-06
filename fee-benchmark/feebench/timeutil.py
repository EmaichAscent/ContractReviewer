from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def now() -> datetime:
    """App clock. Tests may replace app.config['CLOCK'] to move time forward."""
    from flask import current_app, has_app_context

    if has_app_context() and current_app.config.get("CLOCK"):
        return current_app.config["CLOCK"]()
    return utcnow()


def fmt_et(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ET).strftime("%b %d, %Y %I:%M:%S %p ET")
