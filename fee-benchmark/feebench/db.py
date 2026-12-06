"""Database access: one SQLAlchemy engine per app, explicit transactions."""
from __future__ import annotations

from contextlib import contextmanager

from flask import current_app
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine


def make_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5, future=True)


def engine() -> Engine:
    return current_app.extensions["feebench_engine"]


@contextmanager
def tx():
    """A transaction: commits on success, rolls back everything (data change and
    audit entry together) if anything raises."""
    with engine().begin() as conn:
        yield conn


def one(conn: Connection, sql: str, **params):
    row = conn.execute(text(sql), params).mappings().first()
    return dict(row) if row else None


def all_rows(conn: Connection, sql: str, **params):
    return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]


def scalar(conn: Connection, sql: str, **params):
    return conn.execute(text(sql), params).scalar()


def run(conn: Connection, sql: str, **params):
    return conn.execute(text(sql), params)
