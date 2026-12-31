"""The table of `tests/test_simulator_values_live.py`: which objects show, compare or write the number of which tag.

`ROWS` comes from the code. It has a row for each setting of each object type that names a tag, with each type of tag
that the setting accepts. `tests/test_value_matrix.py` checks that the screens here use each row, or that `ELSEWHERE`
says which test does. So a type of object that somebody adds fails there until a screen here has it.

**The values.** A press on one button writes a number into the tag of each type at once. `VALUES` has these numbers:
0, both ends of the type, the numbers beside them, small ones, and numbers whose bits mean something else in another
type. So every object of a screen gets every number of its type, and no combination is left out there.

**The formats.** `FORMATS` does not have each combination of decimals, scaling, prefix and digits. Each two of these
occur together at least once, and each number of decimals occurs with every type of tag.
"""

from __future__ import annotations

import re
import struct
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import count, pairwise
from typing import Any, NamedTuple

from cmore_simulator import Picture

from pycmore import screens as sc
from pycmore.ea9._object import StyledObject
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import NUMERIC, WHOLE_NUMBERS, Each, TagRef
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.objects import Screen as Built
from pycmore.tags import Tag, TagDataType

T = TagDataType
CM5, EA9, MICRO = "9.03", "6.80", "4.51"
PANELS: dict[str, PanelSize] = {
    CM5: sc.PANEL_4IN,
    EA9: sc.PANEL_EA9_7IN,
    MICRO: sc.PANEL_EA3_4IN,
}

# ---------------------------------------------------------------- the table


class Row(NamedTuple):
    """A setting that names a tag, and one type of tag that it accepts."""

    kind: str
    path: str
    data_type: TagDataType


def rows() -> Iterator[Row]:
    """Yield each row of the table, from the settings of the object types."""
    for name, cls in CLASSES.items():
        for prop in cls.SETTINGS:
            rule = prop.rule.rule if isinstance(prop.rule, Each) else prop.rule
            if isinstance(rule, TagRef):
                yield from (Row(name, prop.path, t) for t in T if t in rule.types.types)


ROWS = frozenset(rows())
TYPES = tuple(t for t in T if t in NUMERIC.types)
"""The types of tags that hold a number."""


def short(data_type: str) -> str:
    """Return the name of the tag of *data_type*, such as S16."""
    return data_type[0] + "".join(filter(str.isdigit, data_type))


# ---------------------------------------------------------------- the values

VALUES: dict[TagDataType, tuple[float, ...]] = {
    T.SIGNED_INT_16: (0, -32768, 32767, -32767, 32766, -1, 1, 12345, -12345, 255, -256, 10),
    T.SIGNED_INT_32: (
        *(0, -(2**31), 2**31 - 1, 1 - 2**31, 2**31 - 2, -1, 1),
        # A float of 32 bits cannot hold these two.
        *(16_777_217, -1_234_567_891, 65_535, -65_536, 32_768),
    ),
    T.UNSIGNED_INT_16: (0, 65_535, 65_534, 32_768, 32_767, 1, 50_505, 9, 10, 255, 256, 1000),
    T.UNSIGNED_INT_32: (
        *(0, 2**32 - 1, 2**32 - 2, 2**31, 2**31 - 1, 1, 16_777_217),
        *(4_000_000_001, 65_535, 65_536, 99, 100),
    ),
    T.BCD_INT_16: (0, 9999, 9998, 1, 10, 60, 99, 1000, 8000, 505, 1234, 16),
    T.BCD_INT_32: (
        *(0, 99_999_999, 99_999_998, 1, 10, 60, 80_000_000),
        *(12_345_678, 16_777_217, 9999, 10_000, 65_536),
    ),
    # A recipe can write at most 6 digits, and 6 of them after the point.
    T.FLOATING_PT_32: (
        *(0, 999_999, -999_999, 0.000001, -0.000001, 12.7, -12.7),
        *(0.125, 99.96, -0.256, 2.5, 1234.56),
    ),
}
LOADS = tuple("ABCDEFGHIJKL")
"""The text of the button for each of the `VALUES`."""


def stored(value: float, data_type: str) -> Fraction:
    """Return the number that a tag of *data_type* holds after somebody wrote *value*."""
    if data_type in WHOLE_NUMBERS:
        return Fraction(int(value))
    return Fraction(struct.unpack("<f", struct.pack("<f", value))[0])


# ---------------------------------------------------------------- the objects

FONTS = {
    CM5: sc.Font("Courier New", 10, bold=True),
    EA9: sc.Font("Courier New", 10, bold=True),
    MICRO: sc.Font("KOYO8x16LO", 12),
}
"""The font of each number that a test reads. Its digits do not touch."""
CHARACTER = 8
"""The width of a character of `FONTS` in pixels."""


class Scale(NamedTuple):
    """Two numbers in the tag, and what the object shows for them."""

    plc: tuple[float, float]
    display: tuple[float, float]

    def settings(self) -> dict[str, Any]:
        ends = dict(
            zip(("plc1", "plc2", "display1", "display2"), (*self.plc, *self.display), strict=True)
        )
        return {"scaling.enabled": True, **{f"scaling.{name}": end for name, end in ends.items()}}

    def of(self, value: Fraction) -> Fraction:
        (low, high), (first, last) = ([Fraction(n) for n in pair] for pair in self)
        return first + (value - low) * (last - first) / (high - low)


@dataclass(frozen=True)
class Cell:
    """An object of the table. *options* are the arguments of its function, besides its tag, name and place."""

    name: str
    function: str
    data_type: TagDataType
    tag: str
    size: tuple[int, int]
    places: int = 0
    scale: Scale | None = None
    ends: tuple[str, str] = ("", "")
    label: str = ""
    limits: tuple[float, float] | None = None
    options: Mapping[str, Any] = field(default_factory=dict)

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        """Call the function on the open screen."""
        settings = dict(self.options.get("settings", {}))
        if self.scale:
            settings |= self.scale.settings()
        options: dict[str, Any] = {**self.options, "settings": settings}
        if self.places:
            options["decimals"] = self.places
        if self.limits:
            options["limits"] = self.limits
        options.setdefault("style", sc.Style(frame="simple", font=FONTS[program]))
        function: Callable[..., None] = getattr(sc, self.function)
        function(self.label, tag=self.tag, name=self.name, at=(*at, *self.size), **options)

    def meant(self, value: float) -> Fraction:
        """Return the number that the operator must read while the tag holds *value*."""
        number = stored(value, self.data_type)
        if self.scale:
            # With scaling, C-more puts the point into the scaled number. The ends here allow for that.
            number = self.scale.of(number)
        return number / 10**self.places if self.data_type in WHOLE_NUMBERS else number


LOOKS = re.compile("is recommended for a finger|below the smallest_text of")
"""The warnings about the size of an object. They say nothing about a number."""


def said(cell: Cell, program: str) -> tuple[str, ...]:
    """Return the warnings that pycmore gives about *cell* on a screen of its own, without those of `LOOKS`."""
    tags = [Tag(short(t), t) for t in TYPES] + [Tag(cell.tag, cell.data_type)]
    named = {tag.tag_name: tag for tag in tags}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with sc.Panel(PANELS[program], sc.PLANT_LIGHT, tags=named.values()) as hmi:
            with sc.Screen(1, "Alone", title_bar=False):
                cell.add(program)
    return tuple(each for each in hmi.warnings if not LOOKS.search(each))


FEW, GAP = 3, 1


def formats(data_type: TagDataType) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield the name and the arguments of `Cell` of each format of a number of *data_type*."""
    low, high = WHOLE_NUMBERS.get(data_type, (-1000, 1000))
    twice = Scale((low, high), (2 * low + 50, 2 * high + 50))
    # C-more makes the scaled number whole for a tag that holds whole numbers.
    tenth = Scale((0, 10), (0, 1))
    ends = {"prefix": "x", "suffix": "k"}
    yield "d0", {}
    yield "d1 commas", {"places": 1, "options": {"settings": {"comma_separator": True}}}
    yield "d2 ends", {"places": 2, "ends": ("x", "k"), "options": {"settings": ends}}
    yield "d3 zeros", {"places": 3, "options": {"settings": {"justify": "leading_zeros"}}}
    yield "d1 left", {"places": 1, "options": {"settings": {"justify": "trailing_spaces"}}}
    yield "few", {"options": {"digits": FEW}}
    yield "few d2", {"places": 2, "options": {"digits": FEW + 1}}
    yield "twice", {"scale": twice}
    yield "tenth", {"scale": tenth, "ends": ("", "k"), "options": {"settings": {"suffix": "k"}}}
    yield "twice d1", {"scale": twice, "places": 1}


def numbers(function: str) -> list[Cell]:
    """Return a `numeric_display` or a `numeric_entry` for each type of tag and each format."""
    wide = 118  # Four of them fit beside each other on a 4 inch panel.
    return [
        Cell(f"{function[8]} {short(t)} {name}", function, t, short(t), (wide, 28), **more)
        for t in TYPES
        for name, more in formats(t)
    ]


# ---------------------------------------------------------------- the screens


class Page(NamedTuple):
    """A screen of the table. *cells* are the objects that a test reads."""

    part: str
    number: int
    title: str
    cells: tuple[Cell, ...]


LOAD_HEIGHT = 26


def load_buttons(program: str) -> None:
    """Add a button for each of the `LOADS`. It writes a number into the tag of each type."""
    for n, name in enumerate(LOADS):
        values = {short(t): VALUES[t][n] for t in TYPES}
        style = sc.Style(font=FONTS[program])
        sc.recipe_button(name, values=values, at=(2 + 30 * n, 2, 28, LOAD_HEIGHT), style=style)


def flow(
    cells: Iterable[Cell], size: PanelSize, top: int
) -> Iterator[list[tuple[Cell, tuple[int, int]]]]:
    """Yield the cells of each screen with their places, from the left to the right and from the top down."""
    placed: list[tuple[Cell, tuple[int, int]]] = []
    x, y, high = 2, top, 0
    for cell in cells:
        width, height = cell.size
        if x + width > size.width - 2:
            x, y, high = 2, y + high + GAP, 0
        if y + height > size.height - 2:
            yield placed
            placed, x, y, high = [], 2, top, 0
        placed.append((cell, (x, y)))
        x, high = x + width + GAP, max(high, height)
    yield placed


KNOWN = (
    *(
        "0123456789",
        "9876543210",
        "2468013579",
        "7531908642",
        "-0817263549",
        "-3690258147",
        "85.20741963",
    ),
    *("-.,+e#xk", "k.-x,#+e", "e+9-6k.#", "x-1.5e+06k", "6,284.9e+0", "#x.6+-8.e", "-6e8.0-k.x"),
)
"""Texts that the `Reader` learns from."""
CHECKED = ("-2147483648", "x1,234,567.89k", "9.99e+05", "####", "0.000", "-0.256", "40+6e8 ")
"""Texts that the `Reader` must read right after that, before a test believes it."""
CALIBRATION = "Texts"


def text_at(number: int) -> tuple[int, int, int, int]:
    """Return where the text *number* of the calibration is. The places differ in their fractions of a pixel."""
    return 2 + 158 * (number % 3), 40 + 34 * (number // 3), 151 + number % 4, 28


def calibration(program: str) -> None:
    for n, words in enumerate(KNOWN + CHECKED):
        sc.text(words, at=text_at(n), name=f"Text {n}", style=sc.Style(font=FONTS[program]))


# ---------------------------------------------------------------- reading


class Reader:
    """Read a number from the pixels of a picture.

    It knows only the letters of static texts, which C-more draws without a tag. So a fault of an object that shows a
    number cannot fool it.
    """

    def __init__(self, picture: Picture) -> None:
        known: dict[tuple[str, Glyph], None] = {}
        for n, words in enumerate(KNOWN):
            glyphs = letters(picture, Rect(*text_at(n)))
            letter = words.replace(" ", "")
            assert len(glyphs) == len(letter), (words, len(glyphs))
            known |= dict.fromkeys(
                zip(letter, (glyph._replace(top=0) for glyph in glyphs), strict=True)
            )
        halves = (0, 0.5)
        self._known = [
            (letter, shifted(glyph.ink(), right, down))
            for letter, glyph in known
            for right in halves
            for down in halves
        ]
        self._read: dict[Glyph, str] = {}
        for n, words in enumerate(CHECKED, len(KNOWN)):
            seen = self.read(picture, Rect(*text_at(n)))
            assert seen == words.replace(" ", ""), (words, seen)

    def read(self, picture: Picture, rect: Rect) -> str:
        """Return the text in *rect* without its spaces. A letter that is like no other one is a ``?``."""
        return "".join(map(self._letter, letters(picture, rect)))

    def _letter(self, glyph: Glyph) -> str:
        glyph = glyph._replace(top=0)
        if glyph not in self._read:
            best = self.near(glyph)
            first, second = sorted(best, key=best.__getitem__)[:2]
            self._read[glyph] = (
                first if best[first] < 0.35 and best[first] < 0.8 * best[second] else "?"
            )
        return self._read[glyph]

    def near(self, glyph: Glyph) -> dict[str, float]:
        """Return how much *glyph* differs from each letter that this reader knows."""
        best: dict[str, float] = {}
        for letter, known in self._known:
            best[letter] = min(best.get(letter, 9), differ(known, glyph.ink()))
        return best


class Glyph(NamedTuple):
    """The ink of a letter: how dark each of its points is, from 0 to 1, and its first row below the top."""

    top: int
    rows: tuple[tuple[float, ...], ...]

    def ink(self) -> Ink:
        """Return the points of the letter as if its darkest one were black. Texts and numbers have other colors."""
        darkest = max(map(max, self.rows))
        return {
            (x, y): v / darkest for y, row in enumerate(self.rows) for x, v in enumerate(row) if v
        }


Ink = dict[tuple[int, int], float]


def shifted(ink: Ink, right: float, down: float) -> Ink:
    """Return *ink* as C-more draws it a part of a pixel further to the right and further down."""
    moved: Ink = {}
    for (x, y), dark in ink.items():
        for dx, wide in ((0, 1 - right), (1, right)):
            for dy, high in ((0, 1 - down), (1, down)):
                if wide * high:
                    moved[x + dx, y + dy] = moved.get((x + dx, y + dy), 0) + dark * wide * high
    return moved


def differ(one: Ink, two: Ink) -> float:
    """Return how much of the ink of two letters is not at the same place, from 0 to 1.

    *two* can be a pixel beside or below *one*, because each letter starts at its first dark point.
    """

    def off(dx: int, dy: int) -> float:
        points = one.keys() | {(x + dx, y + dy) for x, y in two}
        return sum(abs(one.get((x, y), 0) - two.get((x - dx, y - dy), 0)) for x, y in points)

    least = min(off(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
    return least / (sum(one.values()) + sum(two.values()))


def letters(picture: Picture, rect: Rect) -> list[Glyph]:
    """Return the letters in *rect*, from the left to the right. They must be dark on one light color for each row."""
    lines = []
    for y in range(rect.y, rect.bottom):
        row = picture.row(rect.x, y, rect.width)
        light = [sum(row[n : n + 3]) for n in range(0, len(row), 3)]
        back = sorted(light)[len(light) * 9 // 10]
        lines.append([max(0.0, 1 - each / back) if back else 0.0 for each in light])
    # A column that is dark from the top to the bottom is the frame of the object.
    ink = [max(column) > 0.25 > min(column) for column in zip(*lines, strict=True)]
    found, start = [], None
    for x, dark in enumerate((*ink, False)):
        if dark and start is None:
            start = x
        elif not dark and start is not None:
            # Letters that touch part near each multiple of their width, where a column has the least ink.
            wide = x - start
            parts = round(wide / CHARACTER) if wide > 1.5 * CHARACTER else 1
            ends = [start, x]
            for n in range(1, parts):
                near = start + wide * n // parts
                middle = range(near - 3, near + 4)
                ends.insert(n, min(middle, key=lambda at: sum(line[at] for line in lines)))
            found += [_glyph([line[a:b] for line in lines]) for a, b in pairwise(ends)]
            start = None
    return found


def _glyph(lines: Sequence[Sequence[float]]) -> Glyph:
    inked = [n for n, line in enumerate(lines) if max(line) > 0.25]
    return Glyph(inked[0], tuple(tuple(line) for line in lines[inked[0] : inked[-1] + 1]))


def shows(text: str, meant: Fraction, ends: tuple[str, str] = ("", "")) -> bool:
    """Return whether *text* is the number *meant* between the *ends*, as exact as its last digit says."""
    first, last = ends
    if not (text.startswith(first) and text.endswith(last)):
        return False
    number = text[len(first) : len(text) - len(last)].replace(",", "")
    mantissa, _, power = number.partition("e")
    try:
        shown = Fraction(mantissa) * Fraction(10) ** int(power or 0)
    except ValueError:
        return False
    unit = Fraction(10) ** (int(power or 0) - len(mantissa.partition(".")[2]))
    # A number of 32 bits in the middle of two shown ones can go to either side.
    return abs(shown - meant) <= unit * Fraction(501, 1000)


def inside(obj: StyledObject) -> Rect:
    """Return the rectangle of the number of *obj*, inside its frame."""
    # The frame of an object that nobody can press is wider on a C-more Micro.
    rect, edge = obj.rect, 1 if obj.PRESSABLE else 3
    return Rect(rect.x + edge, rect.y + edge, rect.width - 2 * edge, rect.height - 2 * edge)


# ---------------------------------------------------------------- the project

PARTS: dict[str, Callable[[str], Sequence[Cell]]] = {
    "display": lambda program: numbers("numeric_display"),
    "entry": lambda program: numbers("numeric_entry"),
}


class Project(NamedTuple):
    """The screens and the tags of a run."""

    program: str
    screens: tuple[Built, ...]
    tags: tuple[Tag, ...]
    pages: tuple[Page, ...]


def build(program: str, parts: Iterable[str] = tuple(PARTS)) -> Project:
    """Return the project with the screens of *parts* for the simulator of *program*."""
    tags = tuple(Tag(short(t), t) for t in TYPES)
    size, number, pages = PANELS[program], count(3), []
    plain: Any = {"title_bar": False, "padding": 0, "gap": 0}
    with warnings.catch_warnings(), sc.Panel(size, sc.PLANT_LIGHT, tags=tags) as hmi:
        warnings.simplefilter("ignore")
        with sc.Screen(2, CALIBRATION, **plain):
            calibration(program)
        for part in parts:
            for n, placed in enumerate(flow(PARTS[part](program), size, LOAD_HEIGHT + 4), 1):
                page = Page(part, next(number), f"{part} {n}", tuple(cell for cell, _ in placed))
                pages.append(page)
                with sc.Screen(page.number, page.title, **plain):
                    load_buttons(program)
                    for cell, at in placed:
                        cell.add(program, at)
    return Project(program, hmi.screens, tags, tuple(pages))
