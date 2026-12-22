"""Small `.eap9` files that the tests build from their own bytes.

`build` lays out a file without `pycmore.ea9`, so a test compares the reader and the writer
with something that neither of them made.
"""

from __future__ import annotations

import struct

V6_52, V6_80 = 0x0634, 0x0650
HEADER_6_52 = 8 * 11 + 2  # The header of a 6.52 file with no screens.


def section0(version: int = V6_52, size: int = 40) -> bytes:
    """Return a first section with *version*, zeros for a checksum and a counting filler."""
    data = bytearray(range(size))
    data[:8] = b"EA-PRJ  "
    data[10:12] = struct.pack("<H", version)
    data[30:32] = b"\0\0"
    return bytes(data)


def part(tag: str, version: int = V6_52) -> bytes:
    return f"EA-{tag}  ".encode() + b"\0\0" + struct.pack("<H", version) + tag.encode()


def build(
    sections: list[bytes | None],
    screens: list[bytes],
    *,
    signature: bytes = b"",
    summed: bool = True,
) -> bytes:
    """Return a file with these parts, a checksum if *summed*, and *signature* at its end."""
    header = 8 * len(sections) + 2 + 8 * len(screens)
    pos = header
    pairs = []
    for item in [*sections, *screens]:
        if item is None:
            pairs.append(bytes(8))
        else:
            pairs.append(struct.pack("<II", pos, len(item)))
            pos += len(item)
    n = len(sections)
    data = bytearray(b"".join(pairs[:n]) + struct.pack("<H", len(screens)) + b"".join(pairs[n:]))
    data += b"".join(item for item in [*sections, *screens] if item is not None)
    if summed:
        rest = bytes(data[header + 34 :])
        rest += b"\0" * (len(rest) % 2)
        total = 0
        for i in range(0, len(rest), 2):
            total ^= rest[i] | rest[i + 1] << 8
        data[header + 30 : header + 32] = struct.pack("<H", total)
    return bytes(data) + signature


def sections_6_52(first: bytes | None = None) -> list[bytes | None]:
    """Return 11 sections: the first, an `EA-` part, raw bytes, an empty one and empty slots."""
    return [first or section0(), part("ATR"), b"\x01\x02\x03", b"", *[None] * 7]
