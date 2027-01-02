"""The table of `tests/test_simulator_values_live.py`: which objects show, compare or write the number of which tag.

`ROWS` comes from the code. It has a row for each setting of each object type that names a tag, with each type of tag
that the setting accepts. `tests/test_value_matrix.py` checks that the screens of `value_parts` use each row. For a row
that none uses, it names another test or says that there is none. So a type of object that somebody adds fails there
until a screen here has it.

**The values.** A press on one button writes a number into the tag of each type at once. `VALUES` has these numbers:
0, both ends of the type, the numbers beside them, small ones, and numbers whose bits mean something else in another
type. So every object of a screen gets every number of its type, and no combination is left out there.

**What is right.** `Meant.right` accepts only the decimals and the commas that the call asked for. So it finds a digit
that is missing at either end. If pycmore warns about an object, `Meant.warned` calculates from the text of the
warning which numbers it is about and what the panel shows for them. Every other number of that object must be right.

**The formats.** `formats` does not have each combination of decimals, scaling, prefix, justify and digits. It has 0 to
3 decimals for every type of tag, and each of the other settings once with every type. It combines two settings only
where one changes what the other does: decimals with too few digits, and decimals with scaling.
"""

from __future__ import annotations

import re
import struct
import warnings
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from fractions import Fraction
from itertools import pairwise
from typing import Any, NamedTuple, Protocol

import simulator_programs as programs
from cmore_simulator import Picture, color

from pycmore import screens as sc
from pycmore.ea9._object import StyledObject
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import NUMERIC, WHOLE_NUMBERS, Each, TagRef
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.numbers import TYPE_DIGITS
from pycmore.tags import Tag, TagDataType

T = TagDataType
CM5, EA9, MICRO = "9.03", "6.80", "4.51"
PANELS: dict[str, PanelSize] = {
    CM5: sc.PANEL_4IN,
    EA9: sc.PANEL_EA9_7IN,
    MICRO: sc.PANEL_EA3_4IN,
}
PROGRAMS = {CM5: programs.CM5, EA9: programs.EA9, MICRO: programs.T4CL}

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
    T.FLOATING_PT_32: (
        *(0, 999_999, 1_000_567.75, 12_345_678, -0.000001, -12.7, 0.125, 99.96, -0.256),
        # With 0, 2 and 3 decimals, each of these has 7 digits and a minus sign. So it fills the narrowest object.
        *(-8_888_888, -88_888.8, -8888.88),
    ),
}
LOADS = tuple("ABCDEFGHIJKL")
"""The text of the button for each of the `VALUES`."""


def stored(value: float, data_type: str) -> Fraction:
    """Return the number that a tag of *data_type* holds after somebody wrote *value*."""
    if data_type in WHOLE_NUMBERS:
        return Fraction(int(value))
    return Fraction(struct.unpack("<f", struct.pack("<f", value))[0])


POINTS = {T.UNSIGNED_INT_16: "P U16", T.BCD_INT_16: "P B16"}
"""The tags that say where the point of a number is. The load *n* writes ``n % 4`` into them."""
BIT, WORDS, COPIED_WORDS = "Bit", "Words", "C Words"
NOTE, ANSWER, GO, LOADED = SIGNALS = "Note", "Answer", "Go", "Loaded"
"""The bits with which a panel and a PLC tell each other something."""
TAGS = (
    *(Tag(short(t), t) for t in TYPES),
    # The objects that copy a number write it into these.
    *(Tag(f"C {short(t)}", t) for t in TYPES),
    *(Tag(name, t) for t, name in POINTS.items()),
    # The load *n* writes the number of the next load into these.
    *(Tag(f"E {short(t)}", t) for t in TYPES),
    *(Tag(name, T.DISCRETE) for name in (BIT, *SIGNALS)),
    *(Tag(name, T.ASCII_STRING, data_count=10) for name in (WORDS, COPIED_WORDS)),
)


def next_to(data_type: TagDataType, load: int) -> float:
    """Return the number that *load* writes into the tag ``E`` of *data_type*."""
    numbers = VALUES[data_type]
    return numbers[(load + 1) % len(numbers)]


def words_of(load: int) -> str:
    """Return the text that *load* writes into `WORDS`."""
    return f"{load}x{9 * load}.5k"


# ---------------------------------------------------------------- the objects


class Part(Protocol):
    """An object of the table, such as a `Cell`."""

    @property
    def name(self) -> str: ...
    @property
    def size(self) -> tuple[int, int]: ...
    @property
    def function(self) -> str: ...
    @property
    def data_type(self) -> TagDataType: ...
    def add(self, program: str, at: tuple[int, int] = ...) -> None: ...
    def fault(self, look: Look, load: int) -> str | None: ...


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
    #: Whether a tag of `POINTS` says how many decimals there are.
    pointed: bool = False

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

    def meant(self, value: float, program: str, places: int | None = None) -> Meant:
        """Return what the object must show while the tag holds *value*. *places* is for a `pointed` one."""
        number = stored(value, self.data_type)
        if self.scale:
            number = self.scale.of(number)
        elif self.data_type in WHOLE_NUMBERS:
            number /= 10 ** (self.places if places is None else places)
        settings = self.options.get("settings", {})
        return Meant(
            number,
            self.data_type,
            program,
            self.places if places is None else places,
            self.options.get("digits") or TYPE_DIGITS[self.data_type],
            self.ends,
            commas=settings.get("comma_separator", False),
            zeros=settings.get("justify") == "leading_zeros",
        )

    def fault(self, look: Look, load: int) -> str | None:
        """Say what is wrong on the picture of *look* while the tag holds the number of *load*, or return None."""
        value = VALUES[self.data_type][load]
        return self.differs(look, value, load % 4 if self.pointed else None)

    def differs(self, look: Look, value: float, places: int | None = None) -> str | None:
        """Say what the picture of *look* shows if it is wrong while the tag holds *value*, or return None."""
        seen = look.reader.read(look.picture, inside(look.obj, look.program))
        meant = self.meant(value, look.program, places)
        wanted = meant.warned(said(self, look.program))
        if seen == wanted if wanted is not None else meant.right(seen):
            return None
        return f"{value!r} -> {seen!r}" + (f", not {wanted!r}" if wanted is not None else "")


LOOKS = re.compile("is recommended for a finger|below the smallest_text of")
"""The warnings about the size of an object. They say nothing about a number."""


_SAID: dict[tuple[str, str], tuple[str, ...]] = {}


def said(cell: Part, program: str) -> tuple[str, ...]:
    """Return the warnings that pycmore gives about *cell* on a screen of its own, without those of `LOOKS`."""
    key = program, repr(cell)
    if key not in _SAID:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with sc.Panel(PANELS[program], sc.PLANT_LIGHT, tags=TAGS) as hmi:
                with sc.Screen(1, "Alone", title_bar=False):
                    cell.add(program)
        _SAID[key] = tuple(each for each in hmi.warnings if not LOOKS.search(each))
    return _SAID[key]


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


_NARROW = re.compile(r"at least (\d+) pixels wide")


def narrowest(cell: Cell, program: str) -> Cell:
    """Return *cell* with the smallest width that pycmore accepts without a warning.

    pycmore says that the longest number has room there. So a digit that has none is a fault.
    """
    width = 8
    while True:
        cell = replace(cell, size=(width, cell.size[1]))
        try:
            texts = said(cell, program)
        except sc.LayoutError as error:
            texts = (str(error),)
        needed = [int(found[1]) for text in texts if (found := _NARROW.search(text))]
        if not needed:
            return cell
        assert max(needed) > width, texts
        width = max(needed)


def numbers(function: str, program: str) -> list[Cell]:
    """Return a `numeric_display` or a `numeric_entry` for each type of tag and each format."""
    return [
        narrowest(
            Cell(f"{function[8]} {short(t)} {name}", function, t, short(t), (0, 28), **more),
            program,
        )
        for t in TYPES
        for name, more in formats(t)
        # `write_micro` refuses a number with scaling.
        if program != MICRO or "scale" not in more
    ]


# ---------------------------------------------------------------- right and wrong numbers

_BEYOND = re.compile(
    r"Above ([\d.,]*\d)(?: or below (-[\d.,]*\d))?, the operator (sees|does not see) (.+?)\.(?: |$)"
)
_POINT = "makes the scaled number a whole number and only puts a point into it"
SEVEN = 7
"""How many digits of a Floating_PT_32 number each program shows."""


@dataclass(frozen=True)
class Meant:
    """The *number* that an object must show, and the format that its call asked for."""

    number: Fraction
    data_type: TagDataType
    program: str
    places: int = 0
    total: int = SEVEN
    ends: tuple[str, str] = ("", "")
    _: KW_ONLY
    commas: bool = False
    zeros: bool = False
    #: Whether the object rounds a number that has only zeros in its decimals to 0. The others show it with an exponent.
    rounds: bool = False

    def right(self, text: str) -> bool:
        """Return whether *text* is the number, with exactly the decimals and the commas of the call.

        C-more 9.03 and the EA9 editor show a Floating_PT_32 number with an exponent if it has too many digits, or if it
        is not 0 and is smaller than the last decimal. The decimals are then those of the call too.
        """
        first, last = self.ends
        if len(text) < len(first + last) or not (text.startswith(first) and text.endswith(last)):
            return False
        text = text[len(first) : len(text) - len(last)]
        part = rf"\.\d{{{self.places}}}" if self.places else ""
        if self.has_exponent():
            if not re.fullmatch(rf"-?[1-9]{part}e[+-]\d\d", text):
                return False
            mantissa, _, power = text.partition("e")
        else:
            whole = r"\d{1,3}(,\d{3})*" if self.commas else r"\d+" if self.zeros else r"0|[1-9]\d*"
            if not re.fullmatch(rf"-?({whole}){part}", text):
                return False
            mantissa, power = text.replace(",", ""), "0"
            if self.zeros and sum(map(str.isdigit, mantissa)) != self.total:
                return False
        if text.startswith("-") and self.number >= 0:
            return False
        size = Fraction(10) ** int(power)
        # A number of 32 bits in the middle of two shown ones can go to either side.
        off = size / 10**self.places * Fraction(501, 1000)
        return abs(Fraction(mantissa) * size - self.number) <= off

    def digits(self) -> str:
        """Return the digits that the number needs, without its point."""
        return str(int(abs(self.number) * 10**self.places + Fraction(1, 2)))

    def has_exponent(self) -> bool:
        if self.data_type in WHOLE_NUMBERS or self.program == MICRO:
            return False
        tiny = 0 < abs(self.number) < Fraction(1, 10**self.places)
        return (tiny and not self.rounds) or len(self.digits()) > self.total

    def warned(self, warnings: Sequence[str]) -> str | None:
        """Return the wrong text that the panel shows for the number, as one of the *warnings* says, or None.

        None means that the number must be right. A warning that nothing here knows is an error.
        """
        for text in warnings:
            if _POINT in text:
                shown = str(int(abs(self.number) + Fraction(1, 2))).zfill(self.places + 1)
                if self.number == 0:
                    return None
                return self._text(shown, self.number < 0)
            assert (found := _BEYOND.search(text)), text
            top, bottom, _, what = found.groups()
            high, low = (Fraction((each or "0").replace(",", "")) for each in (top, bottom))
            beyond = self.number > high or (bottom is not None and self.number < low)
            if not beyond:
                continue
            if set(what) == {"#"}:
                return what
            if what.startswith("a number with an exponent"):
                assert self.has_exponent(), (self, text)
                continue
            if last := re.fullmatch(r"only the last (\d+) digits", what):
                assert int(last[1]) == self.total, (self, text)
            else:
                assert what in ("the whole number", "the first digits"), text
                assert self.program == MICRO, text
            return self._cut()
        if (
            self.data_type == T.FLOATING_PT_32
            and self.program == MICRO
            and self.without_a_warning()
        ):
            return self._cut()
        return None

    def without_a_warning(self) -> bool:
        """Return whether a C-more Micro shows the number wrong as `docs/limits.md` says, and pycmore gives no warning.

        `test_the_numbers_without_a_warning_are_in_the_docs` checks the sentences there.
        """
        return self.places < 3 and len(self.digits()) > SEVEN

    def _cut(self) -> str:
        """Return the text with only the last digits. A C-more Micro shows 0 for a float of 10,000,000 or more."""
        # Otherwise a warning names a number that the panel shows right.
        assert len(self.digits()) > self.total, self
        if self.data_type not in WHOLE_NUMBERS and abs(self.number) >= 10**7:
            return self._text("0" * (self.places + 1), minus=False)
        return self._text(self.digits()[-self.total :], self.number < 0)

    def _text(self, digits: str, minus: bool) -> str:
        digits = digits.zfill(self.total) if self.zeros else digits
        split = len(digits) - self.places
        whole = digits[:split]
        if self.commas:
            # In the simulator of C-more Micro, a cut number kept its zeros and their commas: 000,567.8.
            whole = re.sub(r"(?<=\d)(?=(\d{3})+$)", ",", whole)
        text = whole + ("." + digits[split:] if self.places else "")
        return f"{self.ends[0]}{'-' * minus}{text}{self.ends[1]}"


# ---------------------------------------------------------------- reading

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


def inside(obj: StyledObject, program: str) -> Rect:
    """Return the rectangle of the number of *obj*, inside its frame."""
    # The frame of an object that nobody can press is wider on a C-more Micro. In a narrow object of C-more 9.03, the
    # first digit starts right after the frame.
    rect, edge = obj.rect, 3 if program == MICRO and not obj.PRESSABLE else 1
    return Rect(rect.x + edge, rect.y + edge, rect.width - 2 * edge, rect.height - 2 * edge)


class Look(NamedTuple):
    """An object of a screen, and a picture of that screen in the simulator of *program*."""

    program: str
    picture: Picture
    obj: StyledObject
    reader: Reader

    def color(self, number: int) -> tuple[int, ...]:
        """Return the red, green and blue that the panel shows for color *number* of the palette."""
        bits = PROGRAMS[self.program].color_bits
        return tuple(part & bits for part in color(number))
