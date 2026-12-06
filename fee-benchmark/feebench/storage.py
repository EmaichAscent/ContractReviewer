"""Private file storage (CLI-US-001).

Bytes are kept in STORAGE_DIR (a private volume per environment). The folder is
never served by the web server; files are only reachable through the signed-in
download route, which checks the role and writes an audit entry.
"""
from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

MARKER = ".cli-fee-benchmark-env"


class StorageEnvMismatch(RuntimeError):
    pass


def prepare(storage_dir: str, app_env: str) -> Path:
    """Create the storage folder (owner-only permissions) and stamp it with its
    environment. Refuse to use a folder stamped for a different environment."""
    root = Path(storage_dir)
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except PermissionError:
        pass
    marker = root / MARKER
    if marker.exists():
        stamped = marker.read_text().strip()
        if stamped != app_env:
            raise StorageEnvMismatch(
                f"STORAGE_DIR belongs to environment '{stamped}', but APP_ENV is '{app_env}'")
    else:
        marker.write_text(app_env + "\n")
    (root / "objects").mkdir(exist_ok=True)
    return root


def _path(root: Path, key: str) -> Path:
    if not key or "/" in key or "\\" in key or key.startswith("."):
        raise ValueError("bad storage key")
    return root / "objects" / key


def save(root: Path, stream) -> tuple[str, int, str]:
    key = uuid.uuid4().hex
    digest = hashlib.sha256()
    size = 0
    path = _path(root, key)
    with open(path, "wb") as out:
        os.chmod(path, 0o600)
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
            out.write(chunk)
    return key, size, digest.hexdigest()


def open_path(root: Path, key: str) -> Path:
    return _path(root, key)


def delete_object(root: Path, key: str) -> None:
    p = _path(root, key)
    if p.exists():
        p.unlink()
