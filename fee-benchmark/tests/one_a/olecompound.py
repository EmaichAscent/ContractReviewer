"""OLE2 compound document (MS-CFB) stream-name lookup.

Directory entries are 128-byte records. The 64-byte name is UTF-16LE with a
null terminator, not ASCII. Those entries live in a FAT chain of sectors that
starts at the header's first-directory field, so the WordDocument name can sit
far past the first few kilobytes. Files larger than the 109 FAT sectors stored
in the header continue that table through DIFAT sectors.
"""
from __future__ import annotations

import struct
from pathlib import Path
from typing import NamedTuple


class _DirEntry(NamedTuple):
    name: str
    kind: int
    left: int
    right: int
    child: int


class OleCompound:
    """Which named streams an OLE2 compound file actually contains.

    A legacy Word ``.doc`` has a stream named WordDocument. Excel uses
    Workbook or Book, and PowerPoint uses PowerPoint Document. Matching the
    directory entry avoids treating those other compound types, or a stray
    copy of the name inside stream bytes, as a Word file.
    """

    SIGNATURE = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
    ENDOFCHAIN = 0xFFFFFFFE
    MAXREGSECT = 0xFFFFFFFA
    HEADER_DIFAT = 109
    HEADER_BYTES = 512
    ENTRY_SIZE = 128
    NAME_LIMIT = 64
    STREAM = 2
    STORAGE = 1
    ROOT = 5
    NOSTREAM = 0xFFFFFFFF

    def __init__(self, path: Path):
        self._path = Path(path)
        self._size = self._path.stat().st_size
        self._sector_size = 512
        self._fat: tuple[int, ...] = ()
        self._first_dir = self.ENDOFCHAIN

    @classmethod
    def contains_stream(cls, path: Path, name: str) -> bool:
        """True when ``path`` has a stream whose directory name is ``name``.

        Malformed compound files are not a match. Callers keep the original
        bytes only after this returns True.
        """
        try:
            return cls(path)._contains(name)
        except Exception:
            # A corrupt compound file is refused as the wrong type, not a server error.
            return False

    def _contains(self, name: str) -> bool:
        wanted = name.casefold()
        with self._path.open("rb") as handle:
            if not self._load(handle):
                return False
            entries = self._directory(handle)
        if entries is None:
            return False
        return any(kind == self.STREAM and entry.casefold() == wanted for entry, kind in entries)

    def _load(self, handle) -> bool:
        header = self._read(handle, 0, self.HEADER_BYTES)
        if header is None or not header.startswith(self.SIGNATURE):
            return False
        byte_order, = struct.unpack_from("<H", header, 28)
        if byte_order != 0xFFFE:
            return False
        major, = struct.unpack_from("<H", header, 26)
        shift, = struct.unpack_from("<H", header, 30)
        if major == 3 and shift == 9:
            self._sector_size = 512
        elif major == 4 and shift == 12:
            self._sector_size = 4096
        else:
            return False
        if self._size < self._sector_size:
            return False
        num_fat, = struct.unpack_from("<I", header, 44)
        self._first_dir, = struct.unpack_from("<I", header, 48)
        first_difat, = struct.unpack_from("<I", header, 68)
        num_difat, = struct.unpack_from("<I", header, 72)
        header_difat = struct.unpack_from("<109I", header, 76)
        locations = self._fat_locations(handle, num_fat, header_difat, first_difat, num_difat)
        if locations is None:
            return False
        return self._read_fat(handle, locations)

    def _fat_locations(self, handle, num_fat: int, header_difat, first_difat: int, num_difat: int):
        budget = self._sector_budget()
        if num_fat < 1 or num_fat > budget or num_difat > budget:
            return None
        found: list[int] = []
        for index in range(min(num_fat, self.HEADER_DIFAT)):
            sector = header_difat[index]
            if not self._valid_index(sector):
                return None
            found.append(sector)
        if len(found) == num_fat:
            return found
        extra = self._extra_fat_locations(handle, first_difat, num_difat, num_fat - len(found))
        if extra is None:
            return None
        found.extend(extra)
        return found

    def _extra_fat_locations(self, handle, sector: int, num_difat: int, need: int):
        found: list[int] = []
        seen: set[int] = set()
        hops = 0
        slots = self._sector_size // 4 - 1
        while need > 0:
            if hops >= num_difat or sector in seen or not self._valid_index(sector):
                return None
            seen.add(sector)
            hops += 1
            data = self._sector(handle, sector)
            if data is None:
                return None
            count = slots + 1
            values = struct.unpack_from(f"<{count}I", data)
            for item in values[:-1]:
                if need == 0:
                    break
                if not self._valid_index(item):
                    return None
                found.append(item)
                need -= 1
            sector = values[-1]
        return found

    def _read_fat(self, handle, locations: list[int]) -> bool:
        if len(set(locations)) != len(locations):
            return False
        per = self._sector_size // 4
        values: list[int] = []
        for sector in locations:
            data = self._sector(handle, sector)
            if data is None:
                return False
            values.extend(struct.unpack_from(f"<{per}I", data))
        self._fat = tuple(values)
        return True

    def _directory(self, handle):
        slots = self._slots(handle)
        if slots is None:
            return None
        return self._reachable(slots)

    def _slots(self, handle):
        slots = []
        sector = self._first_dir
        seen: set[int] = set()
        budget = self._sector_budget()
        while sector != self.ENDOFCHAIN:
            if sector in seen or len(seen) >= budget:
                return None
            if not self._valid_index(sector) or sector >= len(self._fat):
                return None
            seen.add(sector)
            data = self._sector(handle, sector)
            if data is None:
                return None
            for offset in range(0, len(data), self.ENTRY_SIZE):
                slots.append(self._entry(data[offset:offset + self.ENTRY_SIZE]))
            sector = self._fat[sector]
            if sector > self.MAXREGSECT and sector != self.ENDOFCHAIN:
                return None
        return slots

    def _reachable(self, slots):
        """Stream and storage names linked from the root red-black tree.

        A directory slot that is not reachable from the root is unused space.
        Bytes that merely look like a WordDocument entry do not count.
        """
        if not slots or slots[0] is None or slots[0].kind != self.ROOT:
            return None
        found: list[tuple[str, int]] = []
        seen = {0}
        pending = [slots[0].child]
        while pending:
            index = pending.pop()
            if index == self.NOSTREAM:
                continue
            if index in seen or index >= len(slots) or slots[index] is None:
                return None
            seen.add(index)
            name, kind, left, right, child = slots[index]
            found.append((name, kind))
            pending.append(left)
            pending.append(right)
            if kind in (self.STORAGE, self.ROOT):
                pending.append(child)
        return found

    def _entry(self, entry: bytes):
        if len(entry) < self.ENTRY_SIZE:
            return None
        name_len, = struct.unpack_from("<H", entry, 64)
        kind = entry[66]
        if kind == 0:
            return None
        if name_len < 2 or name_len > self.NAME_LIMIT or name_len % 2:
            return None
        if entry[name_len - 2:name_len] != b"\x00\x00":
            return None
        try:
            name = entry[:name_len - 2].decode("utf-16le")
        except UnicodeDecodeError:
            return None
        if "\x00" in name:
            return None
        left, right, child = struct.unpack_from("<III", entry, 68)
        return _DirEntry(name, kind, left, right, child)

    def _sector_budget(self) -> int:
        if self._sector_size <= 0:
            return 0
        return self._size // self._sector_size

    def _valid_index(self, index: int) -> bool:
        if index < 0 or index > self.MAXREGSECT:
            return False
        offset = (index + 1) * self._sector_size
        return offset + self._sector_size <= self._size

    def _sector(self, handle, index: int) -> bytes | None:
        if not self._valid_index(index):
            return None
        return self._read(handle, (index + 1) * self._sector_size, self._sector_size)

    def _read(self, handle, offset: int, size: int) -> bytes | None:
        if offset < 0 or size < 0 or offset + size > self._size:
            return None
        handle.seek(offset)
        blob = handle.read(size)
        if len(blob) != size:
            return None
        return blob
