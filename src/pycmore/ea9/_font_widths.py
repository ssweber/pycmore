"""The width of a text in the fonts of C-more 9.03, to the pixel.

C-more 9.03 draws its texts with Qt, FreeType and the font files that it ships. A text is as wide as its
characters together. These rules hold:

- A point is 4/3 pixels. C-more rounds the size down to whole pixels. It then makes some fonts a little smaller,
  and spreads or narrows the characters of some fonts. `_DRAWN` has these fonts.
- Some pairs of characters, such as "To", are closer than the widths say. The table `kern` of the font file has
  the pairs. A static text does not use them. A letter also never moves closer to one of another script, such as
  the "\u0394" in "Set \u0394T".
- C-more rounds each character down to 1/64 of a pixel, each pair to the nearest 1/64, and then the sum to a whole
  pixel. It breaks a line if this number is larger than the room.

`font_widths.txt` has the numbers. `devtools/font_widths.py` writes the file. Its lines have these forms, with
tabs between the parts. A range of characters has its ends with `RANGE` between them. `UNITS` units are one font
size.

- `#`, the name of a font, and the styles that C-more draws from the same font file. 1 is bold, 2 is italic and 3
  is both. The lines below it are for this font file.
- A width in units, and the characters with this width.
- How far a pair moves in units, the first characters and the second ones. A negative number is closer.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from pathlib import Path

TABLE = Path(__file__).with_name("font_widths.txt")
UNITS = 2048
RANGE = "\u2500"  # No text font of C-more has this character, a line for drawing.
_RANGE = re.compile(f"(.){RANGE}(.)")


# How C-more 9.03 draws a font whose size in percent or whose spacing in percent is not 100, by the name and the
# style. These numbers come from pictures of every font and style at 5 to 22 sizes, from 8 to 48 points. No
# picture had a text more than one pixel wider or narrower.
_DRAWN = {
    ("Arial", 0): (99, 100),
    ("Arial", 1): (99, 100),
    ("Arial", 2): (99, 101),
    ("Arial", 3): (100, 98),
    ("Courier New", 0): (94, 107),
    ("Tahoma", 1): (100, 99),
    ("Times New Roman", 0): (100, 98),
    ("Times New Roman", 1): (99, 102),
    ("Times New Roman", 2): (100, 99),
    ("Times New Roman", 3): (100, 99),
    **{("Verdana", style): (99, 100) for style in range(4)},
}


def drawn(name: str, style: int, points: int) -> tuple[int, int]:
    """Return the pixels of a font of *points* in C-more 9.03, and the percentage of the width of each character.

    *name* and *style* are those of `font_widths`.
    """
    size, spacing = _DRAWN.get((name, style), (100, 100))
    pixels = max(1, points * 4 // 3 * size // 100)
    # Pictures at 60, 72, 80, 96 and 100 points showed one pixel more from 80 points on. Nobody has tried
    # the sizes between 72 and 80. The larger size makes a warning come too early there, not too late.
    larger = name == "Times New Roman" and style in (0, 2) and points > 72
    return pixels + larger, spacing


@dataclass(frozen=True)
class FontWidths:
    """The numbers of one font file, in units. `pairs` has two characters as the key."""

    widths: Mapping[str, int]
    pairs: Mapping[str, int]

    def moves(self, text: str, size: int) -> list[int]:
        """Return how much wider the pairs make each character of *text*, in 1/64 of a pixel.

        Mostly, the numbers are negative. Qt gives each character of a pair a half.
        """
        # Qt first rounds how many units a pixel has to 1/64. Then it rounds each pair, and a half away from zero.
        scale = (2 * UNITS * 64 + size) // (2 * size)
        found, script = [0] * len(text), ""
        for n, (left, right) in enumerate(pairwise(text)):
            script, after = _script(left) or script, _script(right)
            if script and after and after != script:
                continue
            if units := self.pairs.get(left + right):
                move = (abs(units) * 64 * 64 + scale // 2) // scale
                move = move if units > 0 else -move
                found[n] += move // 2
                found[n + 1] += move - move // 2
        return found


def _script(char: str) -> str:
    """Return the script of the letter *char*, or "" for a character that each script has."""
    if not char.isalpha() or char == "\u00b5":  # The sign for micro.
        return ""
    if "\u0370" <= char <= "\u03ff":
        return "Greek"
    return "Cyrillic" if "\u0400" <= char <= "\u052f" else "Latin"


def _characters(listed: str) -> str:
    return _RANGE.sub(lambda ends: "".join(map(chr, range(ord(ends[1]), ord(ends[2]) + 1))), listed)


@cache
def _sections() -> dict[tuple[str, int], list[str]]:
    """Return the lines of each font and style."""
    found: dict[tuple[str, int], list[str]] = {}
    for part in TABLE.read_text(encoding="utf-8").rstrip("\n").split("\n#\t"):
        first, *lines = part.removeprefix("#\t").split("\n")
        name, styles = first.split("\t")
        found |= {(name, int(style)): lines for style in styles.split()}
    return found


@cache
def font_widths(name: str, style: int) -> FontWidths | None:
    """Return the numbers of the font *name*, or None if C-more 9.03 does not ship it.

    *style* is 0, 1 for bold, 2 for italic or 3 for both.
    """
    if (lines := _sections().get((name, style))) is None:
        return None
    widths: dict[str, int] = {}
    pairs: dict[str, int] = {}
    for line in lines:
        units, first, *rest = line.split("\t")
        chars = _characters(first)
        if rest:
            after = _characters(rest[0])
            pairs |= {left + right: int(units) for left in chars for right in after}
        else:
            widths |= dict.fromkeys(chars, int(units))
    return FontWidths(widths, pairs)
