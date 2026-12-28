"""File type and content checks for library uploads (CLI-US-008).

The original bytes are stored unchanged. This only decides whether those bytes
may be stored. No text is read out of the file for fees or dates.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

from .olecompound import OleCompound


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
            # The 8-byte OLE signature is shared with .xls and .ppt. A Word file
            # is one whose directory names a WordDocument stream. That name is
            # UTF-16LE and the directory sector can sit far past this prefix.
            if not head.startswith(OleCompound.SIGNATURE):
                return False
            return OleCompound.contains_stream(path, "WordDocument")
        if ext in (".docx", ".xlsx"):
            if head.startswith(OleCompound.SIGNATURE):
                # Password-protected Office files are OLE packages, not zip archives.
                return OleCompound.contains_stream(path, "EncryptedPackage")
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
