"""The fonts of a project, and the font list in the first section of an `.eap9` file.

At byte 70 of the first section is the number of fonts. Each font is a 16-bit number, a name,
a byte for the character set, a 16-bit size and a byte of flags. Flag 1 is bold and flag 2 is
italic. The regular fonts of the sample projects have the flags 0x10 or 0.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable
from dataclasses import dataclass

from ._container import EA9, Format
from ._records import _Cursor, _encode_text
from ._values import character_problem, shown

_COUNT = 70  # The offset of the number of fonts.
_SECTION = b"EA-PRJ  "
_BOLD, _ITALIC = 1, 2
_REGULAR = 0x10


@dataclass(frozen=True)
class Font:
    """A font of a panel: a name, a size in points and two styles."""

    name: str
    size: int
    bold: bool = False
    italic: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError(
                f"The name of a font is {shown(self.name)}. Pass a name such as 'Arial'."
            )
        _encode_text(self.name)
        if problem := character_problem(self.name):
            raise ValueError(f"The name of a font is {self.name!r}. {problem}")
        if type(self.size) is not int or not 1 <= self.size <= 0xFFFF:
            raise ValueError(f"The size of a font is {shown(self.size)}. It must be 1 to 65535.")
        if type(self.bold) is not bool or type(self.italic) is not bool:
            raise TypeError("Pass bold and italic of a font as True or False.")


@dataclass(frozen=True)
class _Entry:
    number: int
    name: str
    charset: int
    size: int
    flags: int


def _read_list(section: bytes) -> tuple[list[_Entry], int]:
    """Return the entries of the font list and the offset just past the list."""
    if not isinstance(section, bytes):
        raise TypeError(f"Pass the first section as bytes, not as {type(section).__name__}.")
    if not section.startswith(_SECTION):
        raise ValueError("byte 0: the first section of a project starts with 'EA-PRJ  '.")
    if len(section) < _COUNT:
        raise ValueError(f"The first section has {len(section)} bytes. The font list is at 70.")
    cursor = _Cursor(section, _COUNT)
    entries = []
    for _ in range(cursor.number("<H")):
        number = cursor.number("<H")
        name = cursor.text()
        charset, size, flags = struct.unpack("<BHB", cursor.take(4))
        entries.append(_Entry(number, name, charset, size, flags))
    return entries, cursor.pos


def _font_map(entries: Iterable[_Entry]) -> dict[Font, int]:
    """Return the number of each font that a `Font` can name. For two equal fonts, return the first.

    A `Font` has no character set, so a font with one is left out. So is a font of size 0, a
    font with a flag other than bold, italic and 0x10, and a font whose name has a character
    that `character_problem` refuses.
    """
    result: dict[Font, int] = {}
    for entry in entries:
        unknown = entry.flags & ~(_BOLD | _ITALIC | _REGULAR)
        if entry.charset or unknown or not entry.size or not entry.name:
            continue
        if character_problem(entry.name):
            continue
        font = Font(entry.name, entry.size, bool(entry.flags & _BOLD), bool(entry.flags & _ITALIC))
        result.setdefault(font, entry.number)
    return result


def add_fonts(
    section: bytes, fonts: Iterable[Font], form: Format = EA9
) -> tuple[bytes, dict[Font, int]]:
    """Return the first section with each font of *fonts* in its list, and the font numbers.

    A font that the list already has is not added again. The map has each font of the new list
    that a `Font` can name, so it has each font of *fonts*. *form* is the format of the file.

    Raises:
        TypeError: *section* is not bytes, or an item of *fonts* is not a `Font`.
        ValueError: *section* is not a first section, or its font list is cut off.
    """
    entries, end = _read_list(section)
    known = _font_map(entries)
    number = max((entry.number for entry in entries), default=-1)
    added = bytearray()
    count = len(entries)
    for font in fonts:
        if not isinstance(font, Font):
            raise TypeError(f"Expected a Font, got {shown(font)}.")
        if font in known:
            continue
        number += 1
        count += 1
        if number > 0xFFFF or count > 0xFFFF:
            raise ValueError("The font list is full.")
        flags = (_BOLD if font.bold else 0) | (_ITALIC if font.italic else 0) or form.regular
        added += struct.pack("<H", number) + _encode_text(font.name)
        added += struct.pack("<BHB", 0, font.size, flags)
        known[font] = number
    result = bytearray(section[:end]) + added + section[end:]
    struct.pack_into("<H", result, _COUNT, count)
    return bytes(result), known
