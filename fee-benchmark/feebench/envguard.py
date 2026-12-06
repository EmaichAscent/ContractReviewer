"""Startup checks that keep environments apart (CLI-US-001)."""
from __future__ import annotations

from sqlalchemy import text


class EnvironmentMismatch(RuntimeError):
    pass


def check_database(engine, app_env: str) -> None:
    with engine.connect() as conn:
        try:
            row = conn.execute(text("SELECT app_name, environment FROM instance_meta WHERE id = 1")).first()
        except Exception as exc:  # table missing: migrations not run on this database
            raise EnvironmentMismatch(
                "Database is not set up for the CLI fee-benchmark app (run manage.py migrate)") from exc
    if row is None:
        raise EnvironmentMismatch("Database has no environment stamp (run manage.py migrate)")
    if row.app_name != "cli-fee-benchmark":
        raise EnvironmentMismatch("Database belongs to a different app")
    if row.environment != app_env:
        raise EnvironmentMismatch(
            f"Database belongs to environment '{row.environment}', but APP_ENV is '{app_env}'")
