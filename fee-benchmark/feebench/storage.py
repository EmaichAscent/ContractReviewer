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
    (root / "incoming").mkdir(exist_ok=True)  # uploads land here until they pass every check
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


class WriteResult:
    def __init__(self, key: str | None = None, size: int = 0, sha256: str = "", error: str | None = None):
        self.key, self.size, self.sha256, self.error = key, size, sha256, error


class ObjectStore:
    """Bytes for one upload. A file stays in incoming/ until every check passes,
    then moves to objects/. A refused or interrupted upload leaves nothing behind."""

    @staticmethod
    def _ok_key(key: str | None) -> bool:
        return bool(key) and len(key) == 32 and key.isalnum() and not key.startswith(".")

    @staticmethod
    def write(root: Path, stream, max_bytes: int) -> WriteResult:
        key = uuid.uuid4().hex
        incoming = root / "incoming"
        incoming.mkdir(exist_ok=True)
        path = incoming / key
        digest = hashlib.sha256()
        size = 0
        try:
            with open(path, "wb") as out:
                try:
                    os.chmod(path, 0o600)
                except PermissionError:
                    pass
                while True:
                    try:
                        chunk = stream.read(1024 * 1024)
                    except Exception:
                        path.unlink(missing_ok=True)
                        return WriteResult(error="interrupted")
                    if not chunk:
                        break
                    if size + len(chunk) > max_bytes:
                        path.unlink(missing_ok=True)
                        return WriteResult(error="too_large", size=size + len(chunk))
                    digest.update(chunk)
                    size += len(chunk)
                    out.write(chunk)
        except Exception:
            if path.exists():
                path.unlink()
            return WriteResult(error="interrupted")
        if size == 0:
            path.unlink(missing_ok=True)
            return WriteResult(error="empty")
        return WriteResult(key=key, size=size, sha256=digest.hexdigest())

    @staticmethod
    def publish(root: Path, key: str) -> None:
        if not ObjectStore._ok_key(key):
            raise ValueError("bad storage key")
        dest = root / "objects" / key
        os.replace(root / "incoming" / key, dest)
        try:
            os.chmod(dest, 0o600)
        except PermissionError:
            pass

    @staticmethod
    def discard(root: Path, key: str | None) -> None:
        if not ObjectStore._ok_key(key):
            return
        for folder in ("incoming", "objects"):
            path = root / folder / key
            if path.exists():
                path.unlink()

    @staticmethod
    def incoming_path(root: Path, key: str) -> Path:
        if not ObjectStore._ok_key(key):
            raise ValueError("bad storage key")
        return root / "incoming" / key

    @staticmethod
    def save_bytes(root: Path, data: bytes) -> str:
        """Store a derived file (for example a PDF copy of a Word document)."""
        key = uuid.uuid4().hex
        path = root / "objects" / key
        with open(path, "wb") as out:
            try:
                os.chmod(path, 0o600)
            except PermissionError:
                pass
            out.write(data)
        return key
