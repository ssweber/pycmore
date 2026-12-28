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
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
from difflib import get_close_matches
from enum import StrEnum
from functools import cache
from typing import Any

from ._records import _Cursor, _encode_text
from ._values import character_problem, cut, shown

_COUNT = 70  # The offset of the number of fonts.
_SECTION = b"EA-PRJ  "
_BOLD, _ITALIC = 1, 2
# Some regular fonts in a file have this flag. pycmore reads it, but writes 0, because an import into
# C-more Micro replaced an Arial that had it with KOYO6x8LO.
_REGULAR = 0x10
LAST_SIZE = 500
"""The largest size in points. The EA9 editor refuses a larger one."""
SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 32, 36, 40, 48, 60, 72)
"""The sizes in points that ``font="grow"`` chooses from.

pycmore knows the height of a line on a C-more Micro for each of them. A project can have only some fonts, and each
size counts as one, so ``"grow"`` does not use every size between them.
"""
GROW = "grow"
"""The value of ``font=`` for the largest font that fits."""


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


_KOYO_FONTS = (
    (7, "KOYO6x8LO"),
    (14, "KOYO8x16LO"),
    (30, "KOYO16x32LO"),
    (LAST_SIZE, "KOYO16x64LO"),
)
"""The KOYO fonts that pycmore chooses, each with the largest size in points for which it is the choice.

The last one is for every larger size.
"""


def koyo_font(font: Font) -> Font:
    """Return the KOYO font whose capitals are about as high as those of *font*, or *font* if it is one."""
    if cell(font.name) is not None:
        return font
    return _named_koyo(next(name for most, name in _KOYO_FONTS if font.size <= most))


def _named_koyo(name: str) -> Font:
    """Return the KOYO font *name* in its only size."""
    pixels = cell(name)
    assert pixels is not None
    return Font(name, _cell_size(pixels[1]))


def larger_fonts(font: Font) -> list[Font]:
    """Return *font* in each larger size of `SIZES`, the largest first.

    A KOYO font has only one size. For it, return the `_KOYO_FONTS` whose characters are higher and not narrower.
    """
    if (own := cell(font.name)) is None:
        return [replace(font, size=size) for size in reversed(SIZES) if size > font.size]
    names = [name for _, name in reversed(_KOYO_FONTS)]
    sizes = {name: cell(name) or own for name in names}
    larger = [name for name in names if sizes[name][0] >= own[0] and sizes[name][1] > own[1]]
    return [replace(_named_koyo(name), bold=font.bold, italic=font.italic) for name in larger]


def font_problem(font: Any, *, micro: bool) -> str | None:
    """Return why a caller cannot pass *font* as ``font=`` on the panel, or None."""
    if isinstance(font, Font):
        missing = panel_fonts(micro).missing(font)
        return missing and f"font is not valid. {missing}"
    if font is None or font == GROW:
        return None
    return f'font is {cut(shown(font))}. Pass a Font, such as Font("Arial", 16), or "grow".'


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


def font_code(font: Font) -> str:
    """Return the Python code for *font*, for a message."""
    styles = "".join(f", {name}=True" for name in ("bold", "italic") if getattr(font, name))
    return f'Font("{font.name}", {font.size}{styles})'


# The characters that the fonts of C-more 9.03 have, from the font files that it ships. Each number is that of a
# character in hexadecimal. `devtools/font_characters.py` compares these tables with the files, and prints what
# differs. Most fonts have `_COMMON`, which is Western and Central European, Greek and Cyrillic. The other groups
# are what some fonts have besides.
_COMMON = (
    "20-7e a0-ac ae-17f 192 1fa-1ff 2c6-2c7 2c9 2d8-2dd 37e 384-38a 38c 38e-3a1 3a3-3ce 401-40c 40e-44f "
    "451-45c 45e-45f 490-491 1e80-1e85 1ef2-1ef3 2013-2015 2017-201e 2020-2022 2026 2030 2032-2033 "
    "2039-203a 203c 203e 2044 207f 20a3-20a4 20a7 20ac 2105 2113 2116 2122 2126 212e 215b-215e 2202 2206 "
    "220f 2211-2212 2215 2219-221a 221e 222b 2248 2260 2264-2265 25a1 25aa-25ab 25ca 25cf 25e6 fb01-fb02 "
)
_VIETNAMESE = "1a0-1a1 1af-1b0 1ea0-1ef1 1ef4-1ef9 20ab "
_SYMBOLS = (  # Arrows, triangles, circles and the like.
    "2190-2195 21a8 221f 2229 2261 2302 2310 2320-2321 25a0 25ac 25b2 25ba 25bc 25c4 25cb 25d8-25d9 "
    "263a-263c 2640 2642 2660 2663 2665-2666 266a-266b "
)
_HEBREW = (  # And some Latin and Cyrillic letters.
    "18f 259 492-493 496-497 49a-49d 4a2-4a3 4ae-4b3 4b8-4bb 4d8-4d9 4e8-4e9 5b0-5b9 5bb-5c3 5d0-5ea "
    "5f0-5f4 20aa "
)
_ARABIC = "60c 61b 61f 621-63a 640-652 660-66b 66d 671 67e 686 698 6a4 6a9 6af 6cc 6d5 6f0-6f9 "
_MONEY = "20a0-20a2 20a5-20a6 20a8-20a9 20ab 20ad-20af "
_TAHOMA_BOLD = (  # Also Thai.
    _COMMON + _VIETNAMESE + _HEBREW + _ARABIC + _MONEY + "218-21b 400 40d 450 45d 5ba 653-655 66c "
    "670-6ed 6fa-6fe e01-e3a e3f-e5b 266f"
)
_MOST = _COMMON + _VIETNAMESE + _SYMBOLS + _HEBREW + "1cd-1dc 2153-2154 "
#: The characters of each font: for the regular one, the bold one, the italic one, and the bold italic one. If
#: C-more ships no file for a style, it draws that style from the regular or the bold file. A single text is for
#: all four styles.
_CHARACTERS: dict[str, tuple[str, str, str, str] | str] = {
    "Arial": (_COMMON, _MOST + _ARABIC, _MOST, _MOST),
    "Arial Black": _COMMON + _SYMBOLS,
    "Comic Sans MS": _COMMON,
    "Courier New": (_COMMON, _MOST + _ARABIC + "670 674 6e4", _MOST, _MOST),
    "Georgia": _COMMON,
    "Impact": _COMMON + _SYMBOLS,
    "Kino MT": (
        "20-7e a0-ac ae-b6 b8-ff 131 152-153 160-161 178 192 2c6-2c7 2c9 2d8-2dd 3c0 2013-2014 2018-201a "
        "201c-201e 2020-2022 2026 2030 2039-203a 2122 2126 2202 2206 220f 2211 2215 2219-221a 221e 222b "
        "2248 2260 2264-2265 25ca"
    ),
    "Tahoma": (_COMMON + _MONEY, _TAHOMA_BOLD, _COMMON + _MONEY, _TAHOMA_BOLD),
    "Times New Roman": (_COMMON, _MOST + _ARABIC, _MOST, _MOST),
    "Trebuchet MS": (
        "20-7e a0-ac ae-ff 102-107 10c-111 118-11b 11e-11f 130-131 139-13a 13d-144 147-148 150-155 "
        "158-15b 15e-165 16e-171 178-17e 192 2c6-2c7 2c9 2d8-2dd 394 3a9 3bc 3c0 2010 2013-2014 2018-201a "
        "201c-201e 2020-2022 2026 2030 2039-203a 2044 20a3 20ac 2122 2126 2202 2206 220f 2211-2212 2215 "
        "2219-221a 221e 222b 2248 2260 2264-2265 25ca fb01-fb02"
    ),
    "Verdana": _COMMON + _VIETNAMESE,
}
# The tables leave these out, so `missing_characters` says nothing about them: control characters, accents that
# are characters of their own, characters without a picture, lines and blocks for drawing, the characters that a
# font maker can choose, and the forms of Arabic letters.
_NOT_IN_TABLES = re.compile(
    "[\x00-\x1f\x7f-\x9f\xad\u0300-\u036f\u200b-\u200f\u2028-\u202e\u2060-\u206f\u2500-\u259f"
    "\ue000-\uf8ff\ufb1d-\ufdff\ufe00-\ufe0f\ufe70-\ufeff\ufffc]"
)


@cache
def _characters(name: str, style: int) -> frozenset[str] | None:
    """Return the characters of the font *name*, or None if they are not known.

    *style* is `_BOLD`, `_ITALIC`, their sum or 0.
    """
    ranges = _CHARACTERS.get(name)
    if ranges is None:
        return None
    parts = (ranges if isinstance(ranges, str) else ranges[style]).split()
    ends = [[int(end, 16) for end in part.split("-")] for part in parts]
    return frozenset(chr(n) for each in ends for n in range(each[0], each[-1] + 1))


def missing_characters(font: Font, text: str) -> list[str]:
    """Return each character of *text* that C-more 9.03 draws as an empty box in *font*.

    The list is empty for a font that C-more 9.03 does not ship, because its characters are not known.
    """
    known = _characters(font.name, _BOLD * font.bold + _ITALIC * font.italic)
    if known is None or known.issuperset(text):
        return []
    # C-more draws a letter with an accent of its own as one letter.
    found = dict.fromkeys(unicodedata.normalize("NFC", text))
    # A wide or a narrow space stays blank in every font. C-more was observed to draw U+2011, the hyphen at which
    # no line breaks, with U+2010 if the font has only that one.
    return [
        char
        for char in found
        if char not in known
        and not char.isspace()
        and not _NOT_IN_TABLES.match(char)
        and not (char == "\u2011" and "\u2010" in known)
    ]


def fonts_for(font: Font, text: str) -> list[str]:
    """Return the fonts that have every character of *text*, in words such as "Verdana".

    If a font has them in the style of *font*, the list has only such fonts.
    """
    for bold in dict.fromkeys((font.bold, True, False)):
        style = {"bold": bold, "italic": font.italic}
        names = [n for n in _CHARACTERS if not missing_characters(Font(n, 12, **style), text)]
        if names:
            return [f"{name} with bold={bold}" for name in names] if bold != font.bold else names
    return []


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


_DEFAULT_CHARSET = 1


def _entry_font(entry: _Entry) -> Font | None:
    """Return the font of *entry*, or None if a `Font` cannot hold it.

    The name can be one that C-more does not ship.

    The result is None for a font with a character set, except for set 1 of a font that C-more ships. This set
    stands for the default of Windows. When the EA9 editor imports screens, it gives the set to some of its fonts,
    such as Verdana.

    The result is also None for a font of size 0, a font with a flag other than bold, italic and 0x10, and a
    font whose name has a character that `character_problem` refuses.
    """
    unknown = entry.flags & ~(_BOLD | _ITALIC | _REGULAR)
    if unknown or not entry.size or not entry.name:
        return None
    known = any(entry.name in panel.text for panel in _PANELS)
    if entry.charset and not (known and entry.charset == _DEFAULT_CHARSET):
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
