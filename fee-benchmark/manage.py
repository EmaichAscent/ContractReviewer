#!/usr/bin/env python3
"""Engineer-run setup commands. Reads everything from environment variables and never prints secrets.

  python manage.py migrate                 # needs MIGRATION_DATABASE_URL, APP_ENV
  python manage.py set-app-role-password   # needs MIGRATION_DATABASE_URL, APP_DB_PASSWORD
  python manage.py seed-admin              # needs MIGRATION_DATABASE_URL, INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_NAME, INITIAL_ADMIN_PASSWORD
  python manage.py backup OUT_DIR          # needs MIGRATION_DATABASE_URL, STORAGE_DIR
  python manage.py restore-test BACKUP_DIR # needs RESTORE_DATABASE_URL, RESTORE_STORAGE_DIR (empty, separate)
  python manage.py recalculate-age-flags   # monthly older-than-5-years refresh. Schedule: 00:05 ET on the 1st.
                                           # Not installed on Railway. Run it only when that schedule is approved.
  python manage.py seed-lists              # idempotent unit-basis and fee-type seed from seed/*.csv
"""
import json
import os
import sys

from feebench import ops


def need(name):
    v = os.environ.get(name)
    if not v:
        sys.exit(f"Missing environment variable {name}")
    return v


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    cmd = argv[1]
    if cmd == "migrate":
        applied = ops.migrate(need("MIGRATION_DATABASE_URL"), need("APP_ENV"))
        print("Applied: " + (", ".join(applied) if applied else "nothing (up to date)"))
    elif cmd == "set-app-role-password":
        ops.set_app_role_password(need("MIGRATION_DATABASE_URL"), need("APP_DB_PASSWORD"))
        print("App database role password set.")
    elif cmd == "seed-admin":
        created = ops.seed_admin(need("MIGRATION_DATABASE_URL"), need("INITIAL_ADMIN_EMAIL"),
                                 need("INITIAL_ADMIN_NAME"), need("INITIAL_ADMIN_PASSWORD"))
        print("First admin created." if created else "Users already exist; nothing changed.")
    elif cmd == "backup":
        m = ops.backup(need("MIGRATION_DATABASE_URL"), need("STORAGE_DIR"), argv[2])
        print(json.dumps(m["counts"]))
    elif cmd == "restore-test":
        ops.restore(need("RESTORE_DATABASE_URL"), need("RESTORE_STORAGE_DIR"), argv[2], "restore-test")
        print(json.dumps(ops.verify_restore(need("RESTORE_DATABASE_URL"), need("RESTORE_STORAGE_DIR"), argv[2]), indent=2))
    elif cmd == "recalculate-age-flags":
        # Schedule definition only. This does not register a cron job or change Railway.
        from feebench.records import AgeFlagJob
        count = ops.recalculate_age_flags(need("MIGRATION_DATABASE_URL"))
        print(f"Schedule: {AgeFlagJob.SCHEDULE}. Not installed on Railway.")
        print(f"Newly flagged: {count}")
    elif cmd == "seed-lists":
        from sqlalchemy import create_engine
        from feebench.config import normalize_db_url
        from feebench.seedload import SeedLoader
        eng = create_engine(normalize_db_url(need("MIGRATION_DATABASE_URL")), future=True)
        with eng.begin() as conn:
            counts = SeedLoader.seed_all(conn)
        eng.dispose()
        print(f"Unit bases: {counts['unit_bases']}; fee types: {counts['fee_types']}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
