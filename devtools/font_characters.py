"""Compare the characters in `pycmore.ea9._fonts` with the font files of C-more.

    uv run python devtools/font_characters.py

The script reads the files in the folder `Font` of C-more 9.03, and changes nothing. For each style of a font
that differs from the table, it prints the ranges that the table lacks and those that only the table has. Then
it exits with 1. Correct the table by hand. `tests/test_ea9_fonts.py` does the same comparison on a computer
with C-more 9.03.
"""

from __future__ import annotations

import struct
import sys
from collections.abc import Iterable
from pathlib import Path

from pycmore.ea9._fonts import _CHARACTERS, _NOT_IN_TABLES, _characters

FOLDER = Path("C:/Program Files (x86)/AutomationDirect/C-more HMI Ver9.03/Font")
#: The file of each style: regular, bold, italic and bold italic. `FontStyle.ini` of C-more has the styles that
#: have a file. A style without one is here with the file that C-more draws it from.
FILES = {
    "Arial": ("arial_1_30", "arialbd", "ariali", "arialbi"),
    "Arial Black": ("arialk",) * 4,
    "Comic Sans MS": ("comic", "comicbd") * 2,
    "Courier New": ("cour_1_30", "courbd", "couri", "courbi"),
    "Georgia": ("georgia", "georgiab", "georgiai", "georgiaz"),
    "Impact": ("impact",) * 4,
    "Kino MT": ("kino",) * 4,
    "Tahoma": ("tahoma_1_07", "tahomabd") * 2,
    "Times New Roman": ("times_1_30", "timesbd", "timesi", "timesbi"),
    "Trebuchet MS": ("trebuc", "trebucbd", "trebucit", "trebucbi"),
    "Verdana": ("verdana", "verdanab", "verdanai", "verdanaz"),
}
STYLES = ("regular", "bold", "italic", "bold italic")


def tables(data: bytes) -> dict[bytes, int]:
    """Return where each table of the TrueType font *data* starts, by its name."""
    (count,) = struct.unpack_from(">H", data, 4)
    # The list of the tables has the name, a checksum, the place and the length of each.
    entries = [struct.unpack_from(">4sIII", data, 12 + 16 * n) for n in range(count)]
    return {name: place for name, _, place, _ in entries}


def characters(path: Path) -> dict[str, int]:
    """Return the characters of the TrueType font *path*, each with the number of its glyph.

    They come from the table for Unicode in Windows.
    """
    data = path.read_bytes()

    def numbers(kind: str, at: int, count: int = 1) -> tuple[int, ...]:
        return struct.unpack_from(f">{count}{kind}", data, at)

    start = tables(data)[b"cmap"]
    (count,) = numbers("H", start + 2)
    maps = [struct.unpack_from(">HHI", data, start + 4 + 8 * n) for n in range(count)]
    at = start + next(place for system, kind, place in maps if (system, kind) == (3, 1))
    (form, *_, double) = numbers("H", at, 4)
    if form != 4:
        raise ValueError(
            f"{path.name} has a map of format {form}. This script reads only format 4."
        )
    count = double // 2
    lasts = numbers("H", at + 14, count)
    firsts = numbers("H", at + 16 + 2 * count, count)
    moves = numbers("H", at + 16 + 4 * count, count)
    places = at + 16 + 6 * count
    offsets = numbers("H", places, count)
    found = {}
    for n, (first, last, move, offset) in enumerate(
        zip(firsts, lasts, moves, offsets, strict=True)
    ):
        for code in range(first, min(last, 0xFFFE) + 1):
            glyph = code + move & 0xFFFF
            if offset:
                (glyph,) = numbers("H", places + 2 * n + offset + 2 * (code - first))
                glyph = glyph and glyph + move & 0xFFFF
            if glyph:  # The glyph 0 is the empty box.
                found[chr(code)] = glyph
    return found


def ranges(found: Iterable[str]) -> str:
    """Return *found* as the tables in `_fonts` have it, such as ``20-7e a0``."""
    parts: list[list[int]] = []
    for code in sorted(map(ord, found)):
        if parts and code == parts[-1][1] + 1:
            parts[-1][1] = code
        else:
            parts.append([code, code])
    return " ".join(f"{a:x}" if a == b else f"{a:x}-{b:x}" for a, b in parts)


def differences(folder: Path = FOLDER) -> list[str]:
    """Return a line for each style of a font whose table differs from its file in *folder*."""
    found = [f"{name} has no file here." for name in _CHARACTERS if name not in FILES]
    for name, files in FILES.items():
        for style, file in enumerate(files):
            real = {c for c in characters(folder / f"{file}.ttf") if not _NOT_IN_TABLES.match(c)}
            table = _characters(name, style) or frozenset()
            if real != table:
                found.append(
                    f"{name}, {STYLES[style]}: the table lacks {ranges(real - table) or 'nothing'}. "
                    f"Only the table has {ranges(table - real) or 'nothing'}."
                )
    return found


if __name__ == "__main__":
    lines = differences()
    print("\n".join(lines) or "The table has the characters of every font file.")
    sys.exit(bool(lines))
