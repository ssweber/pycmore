"""Encode a window capture as a PNG and tell whether it came back blank."""

from __future__ import annotations

import struct
import zlib

from ._win32 import Capture


def png(capture: Capture) -> bytes:
    """Return the bytes of an RGB PNG of *capture*."""
    width, height, bgra = capture.width, capture.height, capture.bgra
    if len(bgra) != width * height * 4:
        raise ValueError(f"The capture holds {len(bgra)} bytes, not {width} x {height} x 4.")
    rgb = bytearray(width * height * 3)
    rgb[0::3] = bgra[2::4]
    rgb[1::3] = bgra[1::4]
    rgb[2::3] = bgra[0::4]
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride : (y + 1) * stride] for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )


def is_blank(capture: Capture) -> bool:
    """Return True if every pixel of *capture* has the same color, alpha aside."""
    bgra = capture.bgra
    if len(bgra) < 4:
        return True
    first = bgra[0:3]
    return all(bgra[i : i + 3] == first for i in range(4, len(bgra), 4))
