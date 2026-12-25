"""Write `src/pycmore/ea9/font_widths.txt`, the widths of the characters in the fonts of C-more.

    uv run python devtools/font_widths.py [--check]

The script reads the files in the folder `Font` of C-more 9.03. With `--check`, it writes nothing, and exits with
1 if the table differs from the files. `tests/test_ea9_text_width.py` does the same comparison on a computer with
C-more 9.03. The docstring of `pycmore.ea9._font_widths` describes the table and how C-more uses these numbers.
Never edit the table by hand.
"""

from __future__ import annotations

import struct
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

from font_characters import FILES, FOLDER, characters, tables

from pycmore.ea9._font_widths import RANGE, TABLE, UNITS

# Accents that are characters of their own, Hebrew, Arabic and Thai, the lines and blocks for drawing, the characters
# that a font maker can choose, and the forms of Arabic letters. The table leaves them out, because the width of a
# word of these scripts is not the sum of its letters, or because labels do not have them.
LEFT_OUT = (
    range(0x0300, 0x0370),
    range(0x0590, 0x1000),
    range(0x2500, 0x25A0),
    range(0xE000, 0xFB00),
    range(0xFB03, 0x10000),
)


def listed(found: Iterable[str]) -> str:
    """Return the characters *found* in their order. A range has its ends with `RANGE` between them."""
    parts: list[list[int]] = []
    for code in sorted(map(ord, found)):
        if parts and code == parts[-1][1] + 1:
            parts[-1][1] = code
        else:
            parts.append([code, code])
    return "".join(
        "".join(map(chr, range(a, b + 1))) if b - a < 3 else f"{chr(a)}{RANGE}{chr(b)}"
        for a, b in parts
    )


def pairs(data: bytes) -> dict[tuple[int, int], int]:
    """Return how much the font *data* moves the second glyph of a pair. A negative number is closer."""
    if (start := tables(data).get(b"kern")) is None:
        return {}
    version, count, _, _, coverage, size = struct.unpack_from(">6H", data, start)
    # Bit 0 is for a horizontal text. The high byte is the format of the part.
    if (version, count, coverage) != (0, 1, 1):
        raise ValueError(f"The table of pairs has another form: {(version, count, coverage)}.")
    rows = (struct.unpack_from(">HHh", data, start + 18 + 6 * n) for n in range(size))
    return {(left, right): move for left, right, move in rows}


def lines_of(path: Path) -> Iterator[str]:
    """Return the lines of the table for the font file *path*."""
    data = path.read_bytes()
    places = tables(data)
    (units,) = struct.unpack_from(">H", data, places[b"head"] + 18)
    if units != UNITS:
        raise ValueError(f"{path.name} has {units} units, not {UNITS}.")
    # The glyphs after the last one with a width of its own are as wide as that one.
    (own,) = struct.unpack_from(">H", data, places[b"hhea"] + 34)
    widths, by_glyph = defaultdict(list), defaultdict(list)
    for char, glyph in characters(path).items():
        if ord(char) < 0x20 or any(ord(char) in left for left in LEFT_OUT):
            continue
        (width,) = struct.unpack_from(">H", data, places[b"hmtx"] + 4 * min(glyph, own - 1))
        widths[width].append(char)
        by_glyph[glyph].append(char)
    for width, chars in sorted(widths.items()):
        yield f"{width}\t{listed(chars)}"
    rights: dict[tuple[str, int], list[str]] = defaultdict(list)
    for (left, right), move in pairs(data).items():
        for char in by_glyph[left] if move else ():
            rights[char, move] += by_glyph[right]
    lefts = defaultdict(list)
    for (char, move), after in rights.items():
        if after:
            lefts[move, listed(after)].append(char)
    for (move, after), chars in sorted(lefts.items()):
        yield f"{move}\t{listed(chars)}\t{after}"


def table(folder: Path = FOLDER) -> str:
    """Return the text of the whole table, from the font files in *folder*."""
    lines = []
    for name, files in FILES.items():
        for file in dict.fromkeys(files):
            styles = " ".join(str(n) for n, each in enumerate(files) if each == file)
            lines += [f"#\t{name}\t{styles}", *lines_of(folder / f"{file}.ttf")]
    return "\n".join(lines) + "\n"


def main(args: list[str]) -> int:
    text = table()
    if args == ["--check"]:
        same = TABLE.read_text(encoding="utf-8") == text
        print("The table agrees with the font files." if same else "The table is out of date.")
        return 0 if same else 1
    TABLE.write_text(text, encoding="utf-8", newline="\n")
    print(f"Wrote {len(text.encode())} bytes to {TABLE}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
