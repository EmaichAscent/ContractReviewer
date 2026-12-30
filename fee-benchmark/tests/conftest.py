"""Test harness: a real local PostgreSQL (see README), migrated with the real
migration files, and the app connecting as the least-privilege cli_fb_app role."""
from __future__ import annotations

import os
import secrets
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text

from feebench import create_app, ops
from feebench.config import Settings
from feebench.security import hash_password

ADMIN_URL = os.environ.get("TEST_PG_ADMIN_URL", "postgresql+psycopg://postgres@localhost:5433/postgres")
PASSWORD = "correct-horse-battery"  # made-up test password (>= 12 chars)
SECRET = secrets.token_hex(32)


class LocalReaders:
    """GitHub's Ubuntu runner has no Tesseract, Poppler, or LibreOffice.
    Install them once for the test session when they are missing. Reading
    and OCR still run locally after that; nothing is downloaded at read time.
    """

    PACKAGES = (
        "tesseract-ocr",
        "tesseract-ocr-eng",
        "poppler-utils",
        "libreoffice-writer",
        "libreoffice-calc",
        "fonts-liberation",
        "fonts-dejavu-core",
    )

    @staticmethod
    def missing() -> bool:
        return not (shutil.which("tesseract") and shutil.which("pdftoppm")
                    and (shutil.which("soffice") or shutil.which("libreoffice")))

    @staticmethod
    def ensure() -> None:
        if not LocalReaders.missing():
            return
        installer = ["apt-get"]
        if os.geteuid() != 0:
            installer = ["sudo", "-n", "apt-get"]
        env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
        subprocess.run([*installer, "update", "-qq"], check=True, env=env)
        subprocess.run([*installer, "install", "-y", "-qq", *LocalReaders.PACKAGES], check=True, env=env)
        if LocalReaders.missing():
            raise RuntimeError("Local readers are still missing after install: tesseract, pdftoppm, soffice")


@pytest.fixture(scope="session", autouse=True)
def local_readers():
    LocalReaders.ensure()


def _url_for_db(dbname: str, user: str = "postgres") -> str:
    base = ADMIN_URL.rsplit("/", 1)[0]
    scheme, rest = base.split("://", 1)
    host = rest.split("@", 1)[1] if "@" in rest else rest
    return f"{scheme}://{user}@{host}/{dbname}"


def create_database(dbname: str, app_env: str) -> str:
    eng = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    eng.dispose()
    owner = _url_for_db(dbname)
    ops.migrate(owner, app_env)
    ops.set_app_role_password(owner, secrets.token_urlsafe(24))
    return owner


def drop_database(dbname: str):
    eng = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
    eng.dispose()


class Clock:
    def __init__(self):
        self.offset = timedelta(0)

    def __call__(self):
        return datetime.now(timezone.utc) + self.offset

    def advance(self, **kw):
        self.offset += timedelta(**kw)

    def freeze(self, moment):
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        self.offset = moment - datetime.now(timezone.utc)


def build_app(dbname: str, app_env: str, storage_dir, clock=None, force_https=False, extra_blueprints=(),
              **overrides):
    settings = Settings(app_env=app_env, database_url=_url_for_db(dbname, "cli_fb_app"), secret_key=SECRET,
                        storage_dir=str(storage_dir), force_https=force_https, trusted_proxy_count=1)
    cfg = dict(TESTING=True, WTF_CSRF_ENABLED=False)
    if clock:
        cfg["CLOCK"] = clock
    cfg.update(overrides)
    return create_app(settings, extra_blueprints=extra_blueprints, **cfg)


@pytest.fixture(scope="session")
def test_db():
    name = "cli_fb_test"
    owner = create_database(name, "test")
    yield name, owner
    drop_database(name)


@pytest.fixture(scope="session")
def owner_engine(test_db):
    eng = create_engine(test_db[1], future=True)
    yield eng
    eng.dispose()


def truncate_all(owner_engine):
    with owner_engine.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role = replica"))  # skip the audit no-truncate trigger
        conn.execute(text("""TRUNCATE audit_log, user_sessions, set_password_links, login_throttle, app_settings,
                                      age_flag_runs, extract_existing_runs, near_duplicate_flags,
                                      file_processing_events, file_pages, file_tables, file_sheets,
                                      fee_tiers, fees, fee_type_aliases, fee_types, fee_groups, unit_bases,
                                      stored_files, clients, users RESTART IDENTITY CASCADE"""))


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def app(test_db, owner_engine, tmp_path, clock):
    truncate_all(owner_engine)
    a = build_app(test_db[0], "test", tmp_path / "storage", clock=clock)
    yield a
    worker = a.extensions.get("feebench_worker")
    if worker:
        worker.stop()
    a.extensions["feebench_engine"].dispose()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def make_user(owner_engine):
    def _make(email, role="reviewer", status="active", password=PASSWORD, name="Test User"):
        with owner_engine.begin() as conn:
            return conn.execute(text("""INSERT INTO users (email, email_norm, display_name, role, status, password_hash,
                                                           password_set_at)
                                        VALUES (:e, :en, :n, :r, :s, CAST(:p AS text), CASE WHEN CAST(:p AS text) IS NULL THEN NULL ELSE now() END)
                                        RETURNING id"""),
                                {"e": email, "en": email.lower(), "n": name, "r": role, "s": status,
                                 "p": hash_password(password) if password else None}).scalar()
    return _make


@pytest.fixture
def admin(make_user):
    return {"id": make_user("andrea@example.test", role="admin", name="Andrea"), "email": "andrea@example.test"}


@pytest.fixture
def reviewer(make_user):
    return {"id": make_user("rita.reviewer@example.test", role="reviewer"), "email": "rita.reviewer@example.test"}


def login(client, email, password=PASSWORD, follow=False):
    return client.post("/sign-in", data={"email": email, "password": password}, follow_redirects=follow)


@pytest.fixture
def admin_client(app, admin):
    c = app.test_client()
    assert login(c, admin["email"]).status_code == 302
    return c


@pytest.fixture
def reviewer_client(app, reviewer):
    c = app.test_client()
    assert login(c, reviewer["email"]).status_code == 302
    return c


def audit_rows(owner_engine, action=None):
    with owner_engine.connect() as conn:
        if action:
            return [dict(r._mapping) for r in conn.execute(
                text("SELECT * FROM audit_log WHERE action=:a ORDER BY id"), {"a": action})]
        return [dict(r._mapping) for r in conn.execute(text("SELECT * FROM audit_log ORDER BY id"))]


def user_row(owner_engine, user_id):
    with owner_engine.connect() as conn:
        return dict(conn.execute(text("SELECT * FROM users WHERE id=:id"), {"id": user_id}).mappings().first())


def upload(client, name="made-up-agreement.pdf", data=b"%PDF-1.4 made-up test file\n"):
    import io

    return client.post("/files/upload", data={"file": (io.BytesIO(data), name)},
                       content_type="multipart/form-data")


def pdf_bytes(token=b"made-up"):
    return b"%PDF-1.4\n" + token + b"\n%%EOF\n"


def docx_bytes(token=b"made-up"):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("word/document.xml",
                         b"<?xml version='1.0'?><document>" + token + b"</document>")
    return buf.getvalue()


def xlsx_bytes(token=b"made-up"):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("xl/workbook.xml", b"<?xml version='1.0'?><workbook>" + token + b"</workbook>")
    return buf.getvalue()


def doc_bytes(token=b"made-up"):
    # A real OLE2 .doc: the WordDocument name is a UTF-16LE directory entry,
    # not the ASCII bytes that sit next to the signature.
    from ole_sample import OleSample

    return OleSample.doc(token)


def post_files(client, pairs, api=False):
    """pairs is a list of (filename, bytes). api=True posts one file to the JSON upload."""
    import io

    payload = [(io.BytesIO(data), name) for name, data in pairs]
    if api:
        name, data = pairs[0]
        return client.post("/api/files", data={"file": (io.BytesIO(data), name)},
                           content_type="multipart/form-data", headers={"Accept": "application/json"})
    if len(payload) == 1:
        files = payload[0]
    else:
        files = payload
    return client.post("/files/upload", data={"file": files}, content_type="multipart/form-data")


def make_user_in(owner_url, email, role="reviewer", status="active", password=PASSWORD):
    eng = create_engine(owner_url, future=True)
    with eng.begin() as conn:
        uid = conn.execute(text("""INSERT INTO users (email, email_norm, display_name, role, status, password_hash,
                                                      password_set_at)
                                   VALUES (:e, :e, 'Test', :r, :s, :p, now()) RETURNING id"""),
                           {"e": email.lower(), "r": role, "s": status, "p": hash_password(password)}).scalar()
    eng.dispose()
    return uid
