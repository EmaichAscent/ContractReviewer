# CLI Contract Review: fee-benchmark app

A new, separate app inside the `EmaichAscent/ContractReviewer` repo. It shares no code,
database, storage or config with the existing ContractReviewer app at the repo root
(`app.py`, `Dockerfile`, `Procfile`) or with Cam Ascent. CLI IDs only (CLI-EP-## / CLI-US-###).

Release 0A: CLI-US-001 to CLI-US-006, accounts and access.
Release 0B: CLI-US-008 to CLI-US-017 and CLI-US-021, the document library.
Release 1A: CLI-US-022 to CLI-US-031, fee types, fee records, and local document reading.
Release 1B (this branch): CLI-US-018 to CLI-US-020, CLI-US-032 to CLI-US-036, and CLI-US-FU-031-6,
pulling out fees, near-duplicate flags, and classification and date suggestions.
The older-than-5-years flag refreshes monthly (`manage.py recalculate-age-flags`,
00:05 ET on the 1st) and whenever a contract date is saved. That command is not
scheduled on Railway.

## Stack and why
- **Python 3.12, Flask 3, server-rendered pages, SQLAlchemy Core + psycopg 3, PostgreSQL, pytest, gunicorn.**
- Why Python and not our usual TypeScript/Next.js: this repo is a Python/Flask app, and the next
  phases (reading PDFs, Word files and scans to pull Exhibit A fees) must run entirely in-house
  with no outside AI/OCR service. The strongest local document libraries (pdfplumber/pypdf,
  python-docx, Tesseract bindings) are Python. Server-rendered pages with no client JavaScript keep
  the attack surface small for confidential agreements.
- Plain SQL migrations (`migrations/*.sql`) so database rights (e.g. append-only audit log) are explicit.
- Passwords: Argon2id (salted). Sessions: server-side, random cookie token, only its SHA-256 stored.

## Run locally
Needs PostgreSQL 16+ and Python 3.12+.

```bash
cd fee-benchmark
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

# Tests: need a local Postgres superuser URL (creates/drops cli_fb_test* databases).
export TEST_PG_ADMIN_URL=postgresql+psycopg://postgres@localhost:5432/postgres   # default uses port 5433
.venv/bin/python -m pytest -v

# Run the app (development, made-up data only)
createdb cli_fb_dev
export APP_ENV=development MIGRATION_DATABASE_URL=postgresql://postgres@localhost:5432/cli_fb_dev
.venv/bin/python manage.py migrate   # also seeds unit bases and fee types
APP_DB_PASSWORD='<random 24+ chars>' .venv/bin/python manage.py set-app-role-password
INITIAL_ADMIN_EMAIL=andrea@example.test INITIAL_ADMIN_NAME=Andrea \
  INITIAL_ADMIN_PASSWORD='<12+ chars>' .venv/bin/python manage.py seed-admin
export DATABASE_URL='postgresql://cli_fb_app:<APP_DB_PASSWORD>@localhost:5432/cli_fb_dev' \
       SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_hex(32))')" STORAGE_DIR=./local-storage
.venv/bin/gunicorn -b 127.0.0.1:8080 wsgi:app     # open http://127.0.0.1:8080/sign-in
```

`manage.py` commands read only environment variables and never print secrets.

## Layout
- `feebench/` app: `access.py` (role table), `auth.py` (sign-in, sessions, lockout, one-time links),
  `audit.py` (append-only log writer), `storage.py` (private files), `envguard.py` (environment separation),
  `views/` routes, `templates/`.
- `migrations/` SQL, `manage.py` setup tasks, `tests/` one or more tests per acceptance criterion.
- `docs/ROLE_TABLE.md`, `docs/ENVIRONMENTS.md` (Railway plan, AC2 list), `docs/AC_RESULTS.md`.
