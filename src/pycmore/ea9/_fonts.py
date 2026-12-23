"""The fonts of a project, and the font list in the first section of an `.eap9` or `.mgp` file.

At byte 70 of the first section is the number of fonts. Each font is a 16-bit number, a name,
a byte for the character set, a 16-bit size and a byte of flags. Flag 1 is bold and flag 2 is
italic. The regular fonts of the sample projects have the flags 0x10 or 0.

A caller can name only the fonts of a C-more panel. A file can have any font. pycmore reads it, and
`add_fonts` keeps it.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import get_close_matches
from enum import StrEnum

from ._records import _Cursor, _encode_text
from ._values import character_problem, shown

_COUNT = 70  # The offset of the number of fonts.
_SECTION = b"EA-PRJ  "
_BOLD, _ITALIC = 1, 2
# Some regular fonts in a file have this flag. pycmore reads it, but writes 0, because an import into
# C-more Micro replaced an Arial that had it with KOYO6x8LO.
_REGULAR = 0x10
LAST_SIZE = 500
"""The largest size in points. The EA9 editor refuses a larger one."""


class FontName(StrEnum):
    """The names of the fonts of C-more panels.

    EA9 and CM5 panels have the fonts from `ARIAL` to `VERDANA`. A C-more Micro has `ARIAL` and the
    fonts from `KOYO4X6LO` to the end.
    """

    ARIAL = "Arial"
    ARIAL_BLACK = "Arial Black"
    COMIC_SANS_MS = "Comic Sans MS"
    COURIER_NEW = "Courier New"
    GEORGIA = "Georgia"
    IMPACT = "Impact"
    KINO_MT = "Kino MT"
    TAHOMA = "Tahoma"
    TIMES_NEW_ROMAN = "Times New Roman"
    TREBUCHET_MS = "Trebuchet MS"
    VERDANA = "Verdana"

    # The name says how many pixels wide and high each character is.
    KOYO4X6LO = "KOYO4x6LO"
    KOYO6X6LO = "KOYO6x6LO"
    KOYO6X6LOB = "KOYO6x6LOB"
    KOYO6X8LO = "KOYO6x8LO"
    KOYO8X16LO = "KOYO8x16LO"
    KOYO8X32LO = "KOYO8x32LO"
    KOYO8X64LO = "KOYO8x64LO"
    KOYO16X16LO = "KOYO16x16LO"
    KOYO16X32LO = "KOYO16x32LO"
    KOYO16X64LO = "KOYO16x64LO"
    KOYO32X16LO = "KOYO32x16LO"
    KOYO32X32LO = "KOYO32x32LO"
    KOYO32X64LO = "KOYO32x64LO"

    # The digits look like those of a display with 7 or 14 segments.
    DSEG7_CLASSIC = "DSEG7 Classic"
    DSEG7_CLASSIC_MINI = "DSEG7 Classic Mini"
    DSEG7_MODERN = "DSEG7 Modern"
    DSEG7_MODERN_MINI = "DSEG7 Modern Mini"
    DSEG14_CLASSIC = "DSEG14 Classic"
    DSEG14_CLASSIC_MINI = "DSEG14 Classic Mini"
    DSEG14_MODERN = "DSEG14 Modern"
    DSEG14_MODERN_MINI = "DSEG14 Modern Mini"


@dataclass(frozen=True)
class PanelFonts:
    """The names of the fonts that a kind of panel has.

    `panel` is the name of the panel in an error. `text` has the names that a caller can give a
    `Font`. `other` has the fonts that a `Font` cannot describe. The fonts for symbols and Asian
    languages need a character set. Classic has ten fixed sizes that the file stores as 0 to 9.
    """

    panel: str
    text: tuple[str, ...]
    other: tuple[str, ...] = ()

    def missing(self, font: Font) -> str | None:
        """Return that the panel does not have *font* and what to use instead, or None."""
        if font.name in self.text or font.name in self.other:
            return None
        return _advice(font, (self,))


_MICRO_ONLY = tuple(name.value for name in FontName if name.startswith(("KOYO", "DSEG")))
#: The fonts in `EA_.ini` of the EA9 editor 6.80 and of C-more 9.03, which list the same ones.
EA9_FONTS = PanelFonts(
    "C-more EA9 or CM5",
    tuple(name.value for name in FontName if name.value not in _MICRO_ONLY),
    (
        "Classic",
        # The fonts for symbols.
        "Symbol",
        "Webdings",
        "Wingdings",
        # The fonts for Asian languages.
        "Angsana New",
        "Gulim",
        "GulimChe",
        "MingLiU",
        "MS Gothic",
        "MS Mincho",
        "MS Ming",
        "MS PGothic",
        "MS PMincho",
        "MS UI Gothic",
        "NSimSun",
        "PMingLiU",
        "SC_Song",
        "SimSun",
    ),
)
#: The fonts that C-more Micro 4.51 ships, and Arial. C-more Micro does not ship Arial, but most
#: computers have it.
MICRO_FONTS = PanelFonts("C-more Micro", (FontName.ARIAL.value, *_MICRO_ONLY))
_PANELS = (EA9_FONTS, MICRO_FONTS)


def panel_fonts(micro: bool) -> PanelFonts:
    """Return the fonts of a C-more Micro, or those of an EA9 or CM5 panel if *micro* is False."""
    return MICRO_FONTS if micro else EA9_FONTS


def _advice(font: Font, panels: tuple[PanelFonts, ...]) -> str:
    """Return that none of *panels* has *font*, and what to use instead."""
    names = {name.casefold(): name for panel in panels for name in panel.text}
    style = re.fullmatch(r"(.+?)((?: (?:regular|bold|italic))+)", font.name.casefold())
    if style is not None and (family := names.get(style[1])) is not None:
        bold = ", bold=True" if font.bold or "bold" in style[2] else ""
        italic = ", italic=True" if font.italic or "italic" in style[2] else ""
        use = f'Font("{family}", {font.size}{bold}{italic})'
        return f"{font.name!r} is a style of {family}. Write {use}."
    where = panels[0].panel if len(panels) == 1 else "C-more"
    close = get_close_matches(font.name.casefold().strip(), names, n=1, cutoff=0.7)
    guess = f"Did you mean {names[close[0]]!r}? " if close else ""
    return f"{font.name!r} is not a font of {where}. {guess}{_choice(panels)}"


def _choice(panels: tuple[PanelFonts, ...]) -> str:
    if len(panels) == 1:
        return f"Use one of these: {', '.join(panels[0].text)}."
    return " ".join(f"For {p.panel}, use one of these: {', '.join(p.text)}." for p in panels)


def cell(name: str) -> tuple[int, int] | None:
    """Return the width and height in pixels of a character of the KOYO font *name*.

    Return None for another font.
    """
    found = re.fullmatch(r"KOYO(\d+)x(\d+)LOB?", name)
    return None if found is None else (int(found[1]), int(found[2]))


def _cell_size(height: int) -> int:
    """Return the size in points of a KOYO font whose characters are *height* pixels high.

    A point is 4/3 pixels. EA1-PGM 4.51 drew each of the 13 fonts with the pixels in its name.
    """
    return (height * 3 + 2) // 4


@dataclass(frozen=True)
class Font:
    """A font of a panel: a name, a size in points and two styles.

    `name` is the name of a font of C-more, such as "Verdana". Another name raises `ValueError`. Not
    every panel has every font. "Screen settings API" in the docs lists the fonts of each kind of panel.
    A function that adds an object, such as `button`, reports a font that the open panel does not have.

    `size` is 1 to 500. A KOYO font has only one size, and the error for another size names it.

    Every font can be bold and italic. For some styles C-more ships no font file: the italic of
    Tahoma and Comic Sans MS, and both styles of Arial Black, Impact, Kino MT, the KOYO fonts and the
    DSEG fonts. C-more 9.03 drew the fonts of EA9 and CM5 in every style. Nobody has checked on a
    panel how it draws a style that has no file.
    """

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
        if type(self.size) is not int or not 1 <= self.size <= LAST_SIZE:
            raise ValueError(
                f"The size of a font is {shown(self.size)}. It must be 1 to {LAST_SIZE}."
            )
        if type(self.bold) is not bool or type(self.italic) is not bool:
            raise TypeError("Pass bold and italic of a font as True or False.")
        # A `FontName` becomes its text, so that a message shows equal fonts in the same way.
        object.__setattr__(self, "name", str(self.name))
        if any(self.name in panel.other for panel in _PANELS):
            raise ValueError(f"pycmore cannot write the font {self.name!r}. {_choice(_PANELS)}")
        if all(panel.missing(self) for panel in _PANELS):
            raise ValueError(_advice(self, _PANELS))
        pixels = cell(self.name)
        if pixels is not None and self.size != (size := _cell_size(pixels[1])):
            raise ValueError(
                f"The size of {self.name} is {self.size}. Pass {size}. This font has no other size, "
                f"because each character has {pixels[0]} x {pixels[1]} pixels."
            )


def stored_font(name: str, size: int, bold: bool = False, italic: bool = False) -> Font:
    """Return a font that a file has. This function does not check the values."""
    font = object.__new__(Font)
    font.__dict__.update(name=name, size=size, bold=bold, italic=italic)
    return font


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


def _entry_font(entry: _Entry) -> Font | None:
    """Return the font of *entry*, or None if a `Font` cannot hold it.

    The name can be one that C-more does not ship.

    A `Font` has no character set, so the result is None for a font with one. It is also None for a
    font of size 0, a font with a flag other than bold, italic and 0x10, and a font whose name has a
    character that `character_problem` refuses.
    """
    unknown = entry.flags & ~(_BOLD | _ITALIC | _REGULAR)
    if entry.charset or unknown or not entry.size or not entry.name:
        return None
    if character_problem(entry.name):
        return None
    bold, italic = bool(entry.flags & _BOLD), bool(entry.flags & _ITALIC)
    return stored_font(entry.name, entry.size, bold, italic)


def _font_map(entries: Iterable[_Entry]) -> dict[Font, int]:
    """Return the number of each font that a `Font` can hold. For two equal fonts, return the first."""
    result: dict[Font, int] = {}
    for entry in entries:
        if (font := _entry_font(entry)) is not None:
            result.setdefault(font, entry.number)
    return result


def add_fonts(section: bytes, fonts: Iterable[Font]) -> tuple[bytes, dict[Font, int]]:
    """Return the first section with each font of *fonts* in its list, and the font numbers.

    A font that the list already has is not added again. The map has each font of the new list
    that a `Font` can hold, so it has each font of *fonts*.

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
        flags = (_BOLD if font.bold else 0) | (_ITALIC if font.italic else 0)
        added += struct.pack("<H", number) + _encode_text(font.name)
        added += struct.pack("<BHB", 0, font.size, flags)
        known[font] = number
    result = bytearray(section[:end]) + added + section[end:]
    struct.pack_into("<H", result, _COUNT, count)
    return bytes(result), known
