"""The colors of the palette of the EA9 editor, and the contrast between two of them."""

from __future__ import annotations

import colorsys

# Red, green and blue of each color, in the order of the color numbers 0 to 127.
PALETTE: tuple[str, ...] = tuple(
    (
        "000000 101010 212021 313031 424142 525152 636163 737173 "
        "848284 949294 a5a2a5 b5b2b5 c6c3c6 d6d3d6 e7e3e7 ffffff "
        "f70000 c60000 940000 f76100 f70031 f70063 f792f7 943000 "
        "f7f300 c6c300 949200 f79231 f79263 f79200 c66100 f7f394 "
        "00f300 00c300 009200 316131 009231 00c363 63c300 63f300 "
        "00f363 94f363 00f394 94f394 c6f3c6 94f3f7 31f3f7 00c3c6 "
        "009294 0092f7 0000f7 0000c6 000094 003094 9461f7 6392f7 "
        "f700f7 c600c6 940094 940031 c60063 f70094 f76194 f7c3f7 "
        "630000 310000 946163 943031 f73031 f76163 c63031 c66163 "
        "c69294 f7c3c6 636100 313000 949231 949263 c6c331 c6c363 "
        "c6c394 f7f331 f7f363 f7f3c6 006100 003000 319231 639263 "
        "31c331 63c363 94c394 31f331 63f363 63f394 006163 003031 "
        "319294 639294 31c3c6 63c3c6 94c3c6 00f3f7 63f3f7 c6f3f7 "
        "000063 000031 313094 636194 3130c6 6300c6 6361c6 9492c6 "
        "3100f7 0030f7 3130f7 6300f7 6361f7 9492f7 630063 310031 "
        "943094 946194 c630c6 c661c6 c692c6 f730f7 f761f7 f79294 "
    ).split()
)


def _luminance(number: int) -> float:
    """Return the relative luminance of color *number*, as WCAG 2 defines it."""
    total = 0.0
    for start, weight in ((0, 0.2126), (2, 0.7152), (4, 0.0722)):
        part = int(PALETTE[number][start : start + 2], 16) / 255
        total += weight * (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4)
    return total


def contrast(first: int, second: int) -> float:
    """Return the contrast ratio of two color numbers, from 1 to 21."""
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + 0.05) / (low + 0.05)


def hue(color: int | None) -> str | None:
    """Return the name of a strong color of the palette, or None for a gray or a pale one, and for no color."""
    if color is None or color >= len(PALETTE):
        return None
    red, green, blue = (int(PALETTE[color][at : at + 2], 16) / 255 for at in (0, 2, 4))
    angle, saturation, _ = colorsys.rgb_to_hsv(red, green, blue)
    if saturation < 0.5:
        return None
    ends = ((0.04, "red"), (0.19, "yellow"), (0.45, "green"), (0.75, "blue"), (0.94, "purple"))
    return next((name for end, name in ends if angle < end), "red")
