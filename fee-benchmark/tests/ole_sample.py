"""Minimal OLE2 compound files for upload tests.

The layout follows MS-CFB: a 512- or 4096-byte header sector, a FAT (and a
DIFAT sector once the FAT no longer fits in the header), and 128-byte
directory entries whose names are UTF-16LE. ``directory_at`` is a sector
index, so a large value places WordDocument past the start of the file.
"""
from __future__ import annotations

import struct

SIGNATURE = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
ENDOFCHAIN = 0xFFFFFFFE
FREESECT = 0xFFFFFFFF
FATSECT = 0xFFFFFFFD
DIFSECT = 0xFFFFFFFC
NOSTREAM = 0xFFFFFFFF
HEADER_DIFAT = 109
ROOT = 5
STREAM = 2
STORAGE = 1


class OleSample:
    @staticmethod
    def doc(payload: bytes = b"made-up", **kwargs) -> bytes:
        return OleSample.build([("WordDocument", payload)], **kwargs)

    @staticmethod
    def xls(payload: bytes = b"made-up", stream: str = "Workbook") -> bytes:
        return OleSample.build([(stream, payload)])

    @staticmethod
    def ppt(payload: bytes = b"made-up") -> bytes:
        return OleSample.build([("PowerPoint Document", payload)])

    @staticmethod
    def with_unlinked_stream(blob: bytes, name: str, *, directory_at: int = 1, sector_size: int = 512,
                             slot: int = 2) -> bytes:
        """Write ``name`` into an empty directory slot that the root does not link."""
        data = bytearray(blob)
        offset = (directory_at + 1) * sector_size + slot * 128
        if data[offset:offset + 128] != b"\x00" * 128:
            raise ValueError("directory slot is already in use")
        data[offset:offset + 128] = _entry(_Node(name, STREAM))
        return bytes(data)

    @staticmethod
    def build(streams: list[tuple[str, bytes]], *, directory_at: int = 1, sector_size: int = 512,
              kinds: dict[str, int] | None = None) -> bytes:
        if sector_size not in (512, 4096):
            raise ValueError(sector_size)
        if directory_at < 0:
            raise ValueError(directory_at)
        kinds = kinds or {}
        entries_per = sector_size // 128
        dir_count = max(1, (1 + len(streams) + entries_per - 1) // entries_per)
        dir_sectors = list(range(directory_at, directory_at + dir_count))
        occupied = set(dir_sectors)
        payload_sectors: list[list[int]] = []
        cursor = 0

        def take() -> int:
            nonlocal cursor
            while cursor in occupied:
                cursor += 1
            occupied.add(cursor)
            cursor += 1
            return cursor - 1

        for _name, payload in streams:
            count = 0 if not payload else (len(payload) + sector_size - 1) // sector_size
            payload_sectors.append([take() for _ in range(count)])

        data_high = max(occupied)
        per_fat = sector_size // 4
        per_difat = per_fat - 1
        base = data_high + 1
        num_fat, num_difat = _fat_shape(base, per_fat, per_difat)
        fat_sectors = list(range(base, base + num_fat))
        difat_sectors = list(range(base + num_fat, base + num_fat + num_difat))
        total = base + num_fat + num_difat
        fat = [FREESECT] * (num_fat * per_fat)

        def chain(sectors: list[int]) -> None:
            for index, sector in enumerate(sectors):
                fat[sector] = sectors[index + 1] if index + 1 < len(sectors) else ENDOFCHAIN

        chain(dir_sectors)
        for sectors in payload_sectors:
            chain(sectors)
        for sector in fat_sectors:
            fat[sector] = FATSECT
        for sector in difat_sectors:
            fat[sector] = DIFSECT

        major = 3 if sector_size == 512 else 4
        shift = 9 if sector_size == 512 else 12
        header = _header(
            sector_size=sector_size, major=major, shift=shift, num_fat=num_fat,
            first_dir=dir_sectors[0],
            first_difat=difat_sectors[0] if difat_sectors else ENDOFCHAIN,
            num_difat=num_difat, fat_sectors=fat_sectors,
        )
        blob = bytearray((total + 1) * sector_size)
        blob[:sector_size] = header
        _write_entries(blob, sector_size, dir_sectors, entries_per, streams, payload_sectors, kinds)
        for sectors, (_name, payload) in zip(payload_sectors, streams):
            for index, sector in enumerate(sectors):
                chunk = payload[index * sector_size:(index + 1) * sector_size]
                _write_sector(blob, sector_size, sector, chunk)
        for index, sector in enumerate(fat_sectors):
            piece = fat[index * per_fat:(index + 1) * per_fat]
            _write_sector(blob, sector_size, sector, struct.pack(f"<{per_fat}I", *piece))
        rest = fat_sectors[HEADER_DIFAT:]
        cursor_rest = 0
        for index, sector in enumerate(difat_sectors):
            slots = []
            for _ in range(per_difat):
                if cursor_rest < len(rest):
                    slots.append(rest[cursor_rest])
                    cursor_rest += 1
                else:
                    slots.append(FREESECT)
            nxt = difat_sectors[index + 1] if index + 1 < len(difat_sectors) else ENDOFCHAIN
            _write_sector(blob, sector_size, sector, struct.pack(f"<{per_fat}I", *slots, nxt))
        return bytes(blob)


def _fat_shape(base: int, per_fat: int, per_difat: int) -> tuple[int, int]:
    num_fat = 1
    num_difat = 0
    for _ in range(8):
        total = base + num_fat + num_difat
        need_fat = max(1, (total + per_fat - 1) // per_fat)
        need_difat = 0 if need_fat <= HEADER_DIFAT else (need_fat - HEADER_DIFAT + per_difat - 1) // per_difat
        if (need_fat, need_difat) == (num_fat, num_difat):
            return num_fat, num_difat
        num_fat, num_difat = need_fat, need_difat
    raise RuntimeError("OLE sample FAT size did not settle")


def _header(*, sector_size, major, shift, num_fat, first_dir, first_difat, num_difat, fat_sectors) -> bytes:
    buf = bytearray(sector_size)
    buf[0:8] = SIGNATURE
    struct.pack_into("<H", buf, 24, 0x003E)
    struct.pack_into("<H", buf, 26, major)
    struct.pack_into("<H", buf, 28, 0xFFFE)
    struct.pack_into("<H", buf, 30, shift)
    struct.pack_into("<H", buf, 32, 6)
    struct.pack_into("<I", buf, 44, num_fat)
    struct.pack_into("<I", buf, 48, first_dir)
    struct.pack_into("<I", buf, 56, 4096)
    struct.pack_into("<I", buf, 60, ENDOFCHAIN)
    struct.pack_into("<I", buf, 68, first_difat)
    struct.pack_into("<I", buf, 72, num_difat)
    for index in range(HEADER_DIFAT):
        value = fat_sectors[index] if index < len(fat_sectors) else FREESECT
        struct.pack_into("<I", buf, 76 + 4 * index, value)
    return bytes(buf)


class _Node:
    def __init__(self, name: str, kind: int, start: int = ENDOFCHAIN, size: int = 0):
        self.name = name
        self.kind = kind
        self.left = NOSTREAM
        self.right = NOSTREAM
        self.child = NOSTREAM
        self.start = start
        self.size = size


def _entry(node: _Node) -> bytes:
    raw = node.name.encode("utf-16le")
    if len(raw) + 2 > 64:
        raise ValueError(node.name)
    buf = bytearray(128)
    buf[:len(raw)] = raw
    struct.pack_into("<H", buf, 64, len(raw) + 2)
    buf[66] = node.kind
    buf[67] = 1
    struct.pack_into("<III", buf, 68, node.left, node.right, node.child)
    struct.pack_into("<I", buf, 116, node.start)
    struct.pack_into("<Q", buf, 120, node.size)
    return bytes(buf)


def _link_children(nodes: list[_Node]) -> None:
    """Hang a balanced red-black tree of the non-root entries off the root."""
    sids = list(range(1, len(nodes)))

    def build(group: list[int]) -> int:
        if not group:
            return NOSTREAM
        ordered = sorted(group, key=lambda sid: nodes[sid].name.upper())
        mid = len(ordered) // 2
        sid = ordered[mid]
        nodes[sid].left = build(ordered[:mid])
        nodes[sid].right = build(ordered[mid + 1:])
        return sid

    nodes[0].child = build(sids)


def _write_entries(blob, sector_size, dir_sectors, entries_per, streams, payload_sectors, kinds) -> None:
    nodes = [_Node("Root Entry", ROOT)]
    for (name, payload), sectors in zip(streams, payload_sectors):
        nodes.append(_Node(
            name, kinds.get(name, STREAM),
            start=sectors[0] if sectors else ENDOFCHAIN, size=len(payload),
        ))
    _link_children(nodes)
    raw_entries = [_entry(node) for node in nodes]
    while len(raw_entries) < len(dir_sectors) * entries_per:
        raw_entries.append(bytes(128))
    for index, sector in enumerate(dir_sectors):
        piece = b"".join(raw_entries[index * entries_per:(index + 1) * entries_per])
        _write_sector(blob, sector_size, sector, piece)


def _write_sector(blob: bytearray, sector_size: int, index: int, data: bytes) -> None:
    offset = (index + 1) * sector_size
    padded = data.ljust(sector_size, b"\x00")
    if len(padded) != sector_size:
        raise ValueError(len(padded))
    blob[offset:offset + sector_size] = padded
