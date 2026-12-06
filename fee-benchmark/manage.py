#!/usr/bin/env python3
"""Engineer-run setup commands. Reads everything from environment variables and never prints secrets.

  python manage.py migrate                 # needs MIGRATION_DATABASE_URL, APP_ENV
  python manage.py set-app-role-password   # needs MIGRATION_DATABASE_URL, APP_DB_PASSWORD
  python manage.py seed-admin              # needs MIGRATION_DATABASE_URL, INITIAL_ADMIN_EMAIL, INITIAL_ADMIN_NAME, INITIAL_ADMIN_PASSWORD
  python manage.py backup OUT_DIR          # needs MIGRATION_DATABASE_URL, STORAGE_DIR
  python manage.py restore-test BACKUP_DIR # needs RESTORE_DATABASE_URL, RESTORE_STORAGE_DIR (empty, separate)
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
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
