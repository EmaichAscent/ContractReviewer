#!/bin/sh
# Container start: Railway mounts the storage volume owned by root. Fix ownership of
# STORAGE_DIR only, then drop to the unprivileged app user and exec gunicorn.
set -eu
APP_UID=10001
STORAGE_DIR="${STORAGE_DIR:-/data/storage}"
if [ "$(id -u)" = "0" ]; then
  mkdir -p "$STORAGE_DIR"
  chown -R "$APP_UID:$APP_UID" "$STORAGE_DIR"
  exec setpriv --reuid="$APP_UID" --regid="$APP_UID" --clear-groups -- \
    gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers 2 --threads 4 --timeout 120 --forwarded-allow-ips='*' wsgi:app
fi
exec gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers 2 --threads 4 --timeout 120 --forwarded-allow-ips='*' wsgi:app
