# Environments, storage and Railway plan (CLI-US-001)

**Status: nothing exists on Railway yet.** Every item below needs Andrea's written approval first.

## Separation built into the app
- Each environment (development, staging, production) has its **own Postgres database** and its
  **own private storage folder** (a Railway volume per environment).
- The database is stamped with its environment at `manage.py migrate`; the folder is stamped on
  first start. The app **refuses to start** if `APP_ENV` does not match either stamp, so a staging
  service can never be pointed at the production database or volume by mistake.
- The web app connects as `cli_fb_app`, which has only the rights it needs (audit log: insert and
  read only). Migrations run with the separate owner login, never from the running web app.
- Files are never web-served; only `/files/<id>/download` (signed in, role-checked, audit-logged) reads them.
- HTTPS only: http requests get a 301 to https with an empty body; HSTS is sent.
  Exception: `/healthz` answers over plain http so Railway's internal health probe works; it returns
  only `{"status":"ok"}`.

## Proposed Railway setup (for approval)
One Railway project, e.g. `cli-fee-benchmark`, with two environments: `staging` and `production`.
In each environment:

| Item | Name | Notes |
|---|---|---|
| Service | `cli-fee-benchmark` | Source: EmaichAscent/ContractReviewer, **root directory `fee-benchmark`**, Dockerfile build (`fee-benchmark/railway.toml`). Production deploys only from `master` after Andrea's GO; staging from the feature branch. |
| Database | Railway PostgreSQL (one per environment) | Not shared with the existing ContractReviewer service or Cam Ascent. |
| Volume | attached to `cli-fee-benchmark`, mounted at `/data/storage` | Private file storage. Answer to the story's open question "which storage service holds the original files?": a Railway volume per environment (Engineer's proposal; a Railway bucket is the alternative if we outgrow one volume). |
| Backups | Railway scheduled backups: daily, for the Postgres volume and the storage volume (production) | A setting change; needs approval. |

### Environment variables (names only)
Web service (`cli-fee-benchmark`):
- `APP_ENV` (`staging` or `production`)
- `DATABASE_URL` (connection for the `cli_fb_app` login, built from the Postgres service's host/port/db plus `APP_DB_PASSWORD`)
- `SECRET_KEY`
- `STORAGE_DIR` (`/data/storage`)
- `PUBLIC_BASE_URL`
- optional: `FORCE_HTTPS`, `SESSION_IDLE_MINUTES`, `TRUSTED_PROXY_COUNT`, `MAX_UPLOAD_MB`

Setup-only, used by Engineer when running `manage.py` (one-off; not left on the web service):
- `MIGRATION_DATABASE_URL` (Postgres owner connection, i.e. the Postgres service's `DATABASE_URL`)
- `APP_DB_PASSWORD`
- `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_NAME`, `INITIAL_ADMIN_PASSWORD` (Andrea sets the password herself;
  remove after her first sign-in)
- backup restore test: `RESTORE_DATABASE_URL`, `RESTORE_STORAGE_DIR`

### One-time setup order (after approval)
1. Create project, environments, Postgres, volume, service (no deploy yet).
2. `manage.py migrate` → `set-app-role-password` → `seed-admin` against each environment's database.
3. Set the web service variables; deploy staging; run the staging checks; production only after Andrea's GO.

## CLI-US-001 AC2: services that hold production database / storage credentials
Written list to confirm after production is created (expected):
1. `cli-fee-benchmark` (web service): `DATABASE_URL` (`cli_fb_app` login) and the storage volume.
2. The production Postgres service itself (holds its own owner credentials).
No other service (the existing ContractReviewer service, Cam Ascent, anything else) may reference these
variables or mount the volume. Engineer re-checks the Railway variable references and volume mounts
and records the result here.

## CLI-US-001 AC5: backup restore test
`manage.py backup OUT_DIR` (pg_dump + file archive + manifest of counts and checksums) and
`manage.py restore-test BACKUP_DIR` (restores into an **empty, separate** database and folder, stamps it
`restore-test`, compares row counts and checks 5 random files by SHA-256). Tested locally; the real
production run waits for production.
