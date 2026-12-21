"""Read and rebuild the screens of an EA9 project (.eap9).

The file starts with an offset and size pair for each section slot. Version 6.52 has 11 slots
and 6.80 has 16. An unused slot holds zeros. Then come a 16-bit screen count and one pair per
screen. The parts follow with no gaps. A file of 6.80 ends with a 64-byte signature.

Byte 30 of the first section (EA-PRJ) holds a 16-bit checksum. It is the XOR of the 16-bit
words from 4 bytes later to the end of the file. All nine samples of the EA9 V6 editor match.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field, replace

SLOTS = (11, 16)  # The section slots of 6.52 and of 6.80.
SIGNED = 16  # The layout of 6.80, which pycmore only reads.
DATABASE = 6  # The Jet database follows 48 other bytes in this section.
CHECKSUM = 30  # Offset in the first section.
NAME = 0x61F6  # Type 6 (string) and key 0x1F6, as in the CM5 records.


@dataclass(frozen=True)
class Object:
    kind: str
    rect: tuple[int, int, int, int]  # left, top, right, bottom
    props: bytes
    tail: bytes
    children: tuple[Object, ...] | None = None

    @property
    def name(self) -> str:
        if struct.unpack_from("<H", self.props)[0] != NAME:
            raise ValueError(f"The {self.kind} does not start with its name.")
        return get_string(self.props, 2)[0]

    def renamed(self, name: str) -> Object:
        _, end = get_string(self.props, 2)
        return replace(self, props=self.props[:2] + put_string(name) + self.props[end:])

    def moved(self, dx: int, dy: int) -> Object:
        a, b, c, d = self.rect
        return replace(self, rect=(a + dx, b + dy, c + dx, d + dy))


@dataclass(frozen=True)
class Screen:
    head: bytes = field(repr=False)
    objects: tuple[Object, ...]


def get_string(data: bytes, pos: int) -> tuple[str, int]:
    size = data[pos]
    pos += 1
    if size == 0:
        return "", pos
    if size == 255:
        size = struct.unpack_from("<H", data, pos)[0]
        pos += 2
    raw = data[pos : pos + size]
    if len(raw) != size or size % 2 != 1 or raw[-1]:
        raise ValueError(f"Expected UTF-16 text and a zero byte at {pos}.")
    return raw[:-1].decode("utf-16le"), pos + size


def put_string(text: str) -> bytes:
    raw = text.encode("utf-16le") + b"\0"
    return (bytes([len(raw)]) if len(raw) < 255 else b"\xff" + struct.pack("<H", len(raw))) + raw


def _slots(data: bytes) -> tuple[int, int]:
    """Return the number of section slots and of screens. The slots depend on the version."""
    size = struct.unpack_from("<I", data)[0]
    for slots in SLOTS:
        if size >= 8 * slots + 2:
            count = struct.unpack_from("<H", data, 8 * slots)[0]
            if size == 8 * slots + 2 + 8 * count:
                return slots, count
    raise ValueError("The header has a different layout.")


def split(data: bytes) -> tuple[list[bytes | None], list[bytes]]:
    """Return the sections and the screens. A section is None if its slot is not used."""
    slots, count = _slots(data)
    starts = [8 * i for i in range(slots)] + [8 * slots + 2 + 8 * i for i in range(count)]
    parts: list[bytes | None] = []
    pos = 8 * slots + 2 + 8 * count
    for start in starts:
        offset, length = struct.unpack_from("<II", data, start)
        if (offset, length) == (0, 0):
            parts.append(None)
            continue
        if offset != pos:
            raise ValueError(f"Gap before the part at {offset}.")
        parts.append(data[offset : offset + length])
        pos += length
    # A file of 6.80 ends with a 64-byte signature. pycmore does not check it or write it.
    if data[pos:] and not (
        slots == SIGNED and len(data) - pos == 64 and data[pos:].startswith(b"EANP")
    ):
        raise ValueError("Unknown bytes follow the last screen.")
    screens = [part for part in parts[slots:] if part is not None]
    if len(screens) != count:
        raise ValueError("A screen is missing.")
    return parts[:slots], screens


def join(sections: list[bytes | None], screens: list[bytes]) -> bytes:
    """Return a 6.52 file. Raise ValueError for the sections of a 6.80 file."""
    if len(sections) == SIGNED:
        raise ValueError("pycmore writes only 6.52 projects, because 6.80 signs its files.")
    head = 8 * len(sections) + 2 + 8 * len(screens)
    pos = head
    pairs = []
    for part in [*sections, *screens]:
        pairs.append(
            struct.pack("<II", 0, 0) if part is None else struct.pack("<II", pos, len(part))
        )
        pos += len(part or b"")
    count = struct.pack("<H", len(screens))
    n = len(sections)
    used = [part for part in sections if part is not None]
    data = bytearray(b"".join([*pairs[:n], count, *pairs[n:], *used, *screens]))
    at = head + CHECKSUM
    struct.pack_into("<H", data, at, checksum(data[at + 4 :]))
    return bytes(data)


def checksum(data: bytes) -> int:
    result = 0
    for (word,) in struct.iter_unpack("<H", data + b"\0" * (len(data) % 2)):
        result ^= word
    return result


def _read(data: bytes, pos: int) -> tuple[tuple[Object, ...], int]:
    count = struct.unpack_from("<H", data, pos)[0]
    pos += 2
    result = []
    for _ in range(count):
        kind, pos = get_string(data, pos)
        *rect, end = struct.unpack_from("<4hI", data, pos)
        pos += 12
        if not pos <= end <= len(data) - 2:
            raise ValueError(f"Bad end offset {end} of a {kind} at {pos}.")
        size = struct.unpack_from("<H", data, end)[0]
        obj = Object(kind, tuple(rect), data[pos:end], data[end + 2 : end + 2 + size])
        pos = end + 2 + size
        if kind in ("Group", "Grid"):
            children, pos = _read(data, pos)
            obj = replace(obj, children=children)
        result.append(obj)
    return tuple(result), pos


def read_screen(data: bytes) -> Screen:
    """Skip the screen's title, its note and 11 bytes. Then read the objects to the end."""
    if not data.startswith(b"EA-SCR  "):
        raise ValueError("Expected a screen record.")
    _, pos = get_string(data, 302)
    _, pos = get_string(data, pos)
    start = pos + 11
    objects, end = _read(data, start)
    if end != len(data):
        raise ValueError(f"The objects end at {end} of {len(data)} bytes.")
    return Screen(data[:start], objects)


SIZES = {1: 0, 2: 1, 3: 2, 4: 4, 5: 8}  # Bytes of a value of each type. Type 6 is a string.
WIDE = 0x731  # The one key whose array has a 16-bit index.


def read_properties(data: bytes) -> list[tuple[int, list[tuple[int | None, bytes | str]]]]:
    """Return each property's 16-bit ID with its values. A value has an index in an array only.

    Bit 15 of the ID marks an array, bits 12 to 14 are the type, and the rest is the key.
    """
    pos = 0
    result = []
    while word := struct.unpack_from("<H", data, pos)[0]:
        pos += 2
        kind, array, values = word >> 12 & 7, word >> 15, []
        form, last = ("<H", 0xFFFF) if word & 0xFFF == WIDE else ("<B", 0xFF)
        while True:
            index = None
            if array:
                index = struct.unpack_from(form, data, pos)[0]
                pos += struct.calcsize(form)
                if index == last:
                    break
            if kind == 6:
                value, pos = get_string(data, pos)
            else:
                value = data[pos : pos + SIZES[kind]]
                if len(value) != SIZES[kind]:
                    raise ValueError(f"The value of {word:#x} is cut off.")
                pos += SIZES[kind]
            values.append((index, value))
            if not array:
                break
        result.append((word, values))
    if pos + 2 != len(data):
        raise ValueError(f"{len(data) - pos - 2} bytes follow the last property.")
    return result


def _write(objects: tuple[Object, ...], pos: int) -> bytes:
    out = bytearray(struct.pack("<H", len(objects)))
    for obj in objects:
        out += put_string(obj.kind) + struct.pack("<4h", *obj.rect)
        out += struct.pack("<I", pos + len(out) + 4 + len(obj.props))
        out += obj.props + struct.pack("<H", len(obj.tail)) + obj.tail
        if obj.children is not None:
            out += _write(obj.children, pos + len(out))
    return bytes(out)


def write_screen(screen: Screen) -> bytes:
    return screen.head + _write(screen.objects, len(screen.head))
