"""Find the panel's screen in a capture of C-more's canvas, and encode a capture as a PNG."""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

from ._win32 import Capture

#: The color that C-more paints around the screen, the same in red, green and blue.
CANVAS_GREY = 192
#: The screen sizes of the CM5 panels, from `HMIType.ini` in the C-more 9.03 install folder.
PANEL_SIZES = ((480, 272), (800, 480), (1024, 600), (1280, 800), (1366, 768), (1920, 1080))


def is_panel(width: int, height: int) -> bool:
    """Return whether a CM5 panel has *width* x *height* pixels, in landscape or in portrait."""
    return (max(width, height), min(width, height)) in PANEL_SIZES


@dataclass(frozen=True)
class Area:
    """The part of a canvas to save, from its top left corner. `note` tells the user what is
    uncertain about it, or is ""."""

    width: int
    height: int
    note: str = ""


def _content_size(capture: Capture) -> tuple[int, int]:
    """Return the width and height that leave out the grey columns at the right and the grey
    rows at the bottom of *capture*."""
    width, height = capture.width, capture.height
    planes = [capture.bgra[i::4] for i in range(3)]
    row = bytes([CANVAS_GREY]) * width
    while height and all(p[(height - 1) * width : height * width] == row for p in planes):
        height -= 1
    column = bytes([CANVAS_GREY]) * capture.height
    while width and all(p[width - 1 :: capture.width] == column for p in planes):
        width -= 1
    return width, height


def screen_area(capture: Capture) -> Area:
    """Return the part of *capture*, a capture of the canvas, that shows the panel's screen.

    C-more paints the screen at the top left corner of the canvas, with grey to the right of
    it and below it. The edge of the grey is the edge of the screen unless the screen ends in
    the same grey. So the area is trusted only if it has the size of a CM5 panel, upright or
    not, as far as the canvas shows it. Otherwise the area is the whole canvas.
    """
    width, height = _content_size(capture)
    if (width, height) == (capture.width, capture.height):
        return Area(
            width,
            height,
            "pycmore found no grey area around the screen, so it saved the whole canvas. The "
            "screen may go on past the edge of C-more's view.",
        )
    for long, short in PANEL_SIZES:
        for panel in ((long, short), (short, long)):
            if (width, height) != (min(panel[0], capture.width), min(panel[1], capture.height)):
                continue
            if (width, height) == panel:
                return Area(width, height)
            checked = "height" if width == capture.width else "width"
            return Area(
                width,
                height,
                "The screen reaches the edge of C-more's view, so the picture may hold only a "
                f"part of it, and pycmore could check only its {checked}. If the picture leaves "
                "out something that C-more shows, use --full.",
            )
    return Area(
        capture.width,
        capture.height,
        f"pycmore could not tell where the screen ends, so it saved the whole canvas. The part "
        f"that is not grey is {width}x{height}, which is not the size of a CM5 panel. Set "
        "C-more's zoom to 100% and scroll to the top left corner, then try again. A screen that "
        "has the same grey along its right or bottom edge cannot be cropped.",
    )


def crop(capture: Capture, width: int, height: int) -> Capture:
    """Return the top left *width* x *height* pixels of *capture*."""
    if (width, height) == (capture.width, capture.height):
        return capture
    stride = capture.width * 4
    rows = (capture.bgra[y * stride : y * stride + width * 4] for y in range(height))
    return Capture(width, height, b"".join(rows))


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
