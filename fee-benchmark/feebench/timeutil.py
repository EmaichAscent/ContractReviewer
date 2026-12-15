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


_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def today_et() -> datetime.date:
    """Calendar day in Eastern Time, using the app clock (tests can move it)."""
    return as_utc(now()).astimezone(ET).date()


def fmt_date(d) -> str:
    """Mar 15, 2021. Fixed English month names so the label does not follow the server locale."""
    return f"{_MONTHS[d.month - 1]} {d.day}, {d.year}"


def fmt_et_date(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return fmt_date(as_utc(dt).astimezone(ET).date())


def fmt_et(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return as_utc(dt).astimezone(ET).strftime("%b %d, %Y %I:%M:%S %p ET")
