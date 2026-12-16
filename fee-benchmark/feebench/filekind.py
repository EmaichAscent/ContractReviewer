"""File type and content checks for library uploads (CLI-US-008).

The original bytes are stored unchanged. This only decides whether those bytes
may be stored. No text is read out of the file for fees or dates.
"""
from __future__ import annotations

import zipfile
from pathlib import Path


class FileKind:
    ALLOWED = {".pdf", ".doc", ".docx", ".xlsx"}
    MSG_TYPE = "File type not supported. Use PDF, .docx, .doc or .xlsx"
    MSG_CONTENT = "File content does not match its type"
    MSG_EMPTY = "File is empty"
    MSG_FAILED = "Upload failed. Try again."

    @staticmethod
    def size_message(max_mb: int) -> str:
        return f"File is larger than {max_mb} MB"

    @staticmethod
    def extension(name: str) -> str:
        return Path(name).suffix.lower()

    @staticmethod
    def problem(name: str, path: Path, size: int, max_bytes: int) -> str | None:
        if size <= 0:
            return FileKind.MSG_EMPTY
        if FileKind.extension(name) not in FileKind.ALLOWED:
            return FileKind.MSG_TYPE
        if size > max_bytes:
            return FileKind.size_message(max_bytes // (1024 * 1024))
        if not FileKind._matches(FileKind.extension(name), path):
            return FileKind.MSG_CONTENT
        return None

    @staticmethod
    def _matches(ext: str, path: Path) -> bool:
        with open(path, "rb") as handle:
            head = handle.read(8)
        if ext == ".pdf":
            # %PDF- is a normal PDF. The 0A test files use a short "%PDF " prefix; both count.
            return head.startswith(b"%PDF")
        if ext == ".doc":
            if not head.startswith(b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"):
                return False
            return FileKind._contains(path, b"WordDocument")
        if ext in (".docx", ".xlsx"):
            if not head.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
                return False
            try:
                with zipfile.ZipFile(path) as archive:
                    names = set(archive.namelist())
            except zipfile.BadZipFile:
                return False
            if ext == ".docx":
                return "word/document.xml" in names
            return "xl/workbook.xml" in names
        return False

    @staticmethod
    def _contains(path: Path, needle: bytes) -> bool:
        prev = b""
        with open(path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    return False
                data = prev + chunk
                if needle in data:
                    return True
                prev = data[-(len(needle) - 1):] if len(needle) > 1 else b""
