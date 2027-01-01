"""The numbers that an operator reads or enters."""

from __future__ import annotations

import math
import re
import struct
from collections.abc import Callable, Iterator, Mapping, Sequence, Set
from dataclasses import KW_ONLY, dataclass, field, replace
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, Self, TypeGuard, Unpack

from ...tags import Tag, TagDataType
from .. import _blocks
from .._arguments import in_build
from .._calls import NO_RECT, Call, Common, adds, wrong
from .._checks import LARGEST_FLOAT
from .._draw import (
    DEFAULT_FONT,
    WHITE,
    Face,
    Lines,
    between_sides,
    box_inside,
    drawn_frame,
    micro_text_edges,
    text_edges,
    text_lines,
)
from .._fonts import Font, font_code
from .._number_formats import DATATYPE, FORMATS, HEX, OCTAL, number_format
from .._object import (
    Label,
    ProjectContents,
    Shows,
    StyledObject,
    ValueStyle,
    colored,
    get_field,
    is_from_ea9,
    is_old,
    with_fields,
)
from .._records import ObjectRecord, Property
from .._rect import Rect
from .._schema import (
    COLOR,
    COMPARED,
    DECIMAL_POINT,
    DISCRETE,
    EFFECT,
    END,
    FLAG,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    NUMBER,
    NUMERIC,
    PASSWORD,
    VISIBILITY,
    WHOLE_NUMBERS,
    Alignment,
    Condition,
    Int,
    Justify,
    Prop,
    TagRef,
    TagTypes,
    Text,
    choice,
    group,
    rows,
    tag_row,
)
from .._sizes import SMALLEST, TOUCH
from .._values import shown
from .._warned import NAME as OBJECT
from .._warned import Flaw, Row

if TYPE_CHECKING:
    from .._settings import NumericDisplaySettings, NumericEntrySettings
    from ..themes import Theme

__all__ = [
    "EntryStyle",
    "Focus",
    "Notification",
    "NumericDisplay",
    "NumericEntry",
    "Range",
    "Scaling",
    "numeric_display",
    "numeric_entry",
]

_UNSIGNED = (TagDataType.UNSIGNED_INT_16, TagDataType.UNSIGNED_INT_32)
_BCD = (TagDataType.BCD_INT_16, TagDataType.BCD_INT_32)

MAX_DIGITS = 11
"""The most digits that the editor allows for a number."""
_CUT_DECIMALS = 3
"""From how many decimals on pycmore warns that a panel cuts a large Floating_PT_32 number.

A C-more Micro does it, and so does an EA9 panel without exponents. Both show 7 digits with those after the point, so
with 3 decimals already 10,000 is too large. A call with 1 or 2 decimals is common, and few of its numbers are that
large.
"""


@dataclass(frozen=True)
class Range:
    """The lowest and the highest number that the operator can enter, as the file has them.

    For a tag that holds whole numbers, they are the numbers in the tag, such as 1000 for 100.0. But the
    object that a function added, such as `numeric_entry`, still has the numbers of the call, such as 100.
    """

    enabled: bool = False
    minimum: float | None = None
    maximum: float | None = None


@dataclass(frozen=True)
class Scaling:
    """Maps the number in the PLC to the number on the screen."""

    enabled: bool = False
    plc1: float | None = None
    plc2: float | None = None
    display1: float | None = None
    display2: float | None = None


@dataclass(frozen=True)
class Focus:
    """Gives the object the keypad focus while the comparison of a tag with `value` is true."""

    enabled: bool = False
    tag: str | None = None
    condition: Condition | None = None
    value: float | None = None


@dataclass(frozen=True)
class Notification:
    """Sets a tag when the operator enters a number, and waits for a handshake tag.

    While `enabled` is True, the object needs both tags. The help of the EA9 editor says that C-more
    waits for the handshake tag up to `timeout`, in milliseconds, and then shows an error. No test on a
    panel has shown what C-more does without the tag.
    """

    enabled: bool = False
    tag: str | None = None
    handshake_tag: str | None = None
    timeout: int | None = None


class EntryStyle(IntEnum):
    """What a press on an entry does. `"keypad"` opens a keypad. `"no_keypad"` opens none, because an
    input device such as a bar code reader enters the value. C-more calls them Style 1 and Style 2."""

    KEYPAD = 0
    NO_KEYPAD = 1


_FONT_SIZES = (72, 48, 36, 28, 26, 24, 22, 20, 18, 16, 14, 12)
"""The sizes that a list of fonts shows on Windows, from 12 points up."""
ENTRY_STYLE = rows(("object_style", 0x2674, choice(EntryStyle)))
FOCUS_NEEDS_NO_KEYPAD = (
    "C-more has an object focus only for an entry with the style for an external input device, such "
    "as a bar code reader. Leave focus out, or set object_style to 'no_keypad'. With 'no_keypad', a "
    "press opens no keypad."
)
"""Why the settings of `Focus` have no effect on an entry with a keypad."""
UNUSED_KEYPAD = "object_style is 'no_keypad'. A press then opens no keypad. Leave keypad out."
"""Why `keypad` has no effect on an entry for an input device."""

_HANDSHAKE = TagTypes(
    DISCRETE.types,
    "Pass a Discrete tag. C-more waits for this tag after the notification, and shows an error if it "
    "does not come on in time.",
)

VALUE = group(
    "value",
    ("font", 0x312D, FONT),
    ("text_color", 0x30D9, COLOR),
    ("back_color", 0x30DA, COLOR),
    ("back_effect", 0x328D, EFFECT),
    ("text_blink", 0x128C, FLAG),
    ("back_blink", 0x128E, FLAG),
)
DIGITS = rows(
    ("justify", 0x2683, choice(Justify)),
    ("total_digits", 0x2684, Int(1, MAX_DIGITS)),
    ("fractional_digits", 0x2685, Int(0, MAX_DIGITS)),
    ("comma_separator", 0x16E9, FLAG),
    ("prefix", 0x66EA, Text(8)),
    ("suffix", 0x66EB, Text(8)),
)
DECIMAL_POINT_TAG = rows(
    ("use_decimal_point_tag", 0x1682, FLAG),
    ("decimal_point_tag", 0x306D, TagRef(DECIMAL_POINT, "use_decimal_point_tag", writes=False)),
)
RANGE = group(
    "range",
    ("enabled", 0x1353, FLAG),
    ("minimum", 0x5354, NUMBER),
    ("maximum", 0x5355, NUMBER),
)
SCALING = group(
    "scaling",
    ("enabled", 0x1385, FLAG),
    ("plc1", 0x5386, NUMBER),
    ("plc2", 0x5387, NUMBER),
    ("display1", 0x5388, NUMBER),
    ("display2", 0x5389, NUMBER),
)
FOCUS = group(
    "focus",
    ("enabled", 0x13F1, FLAG),
    ("tag", 0x3092, TagRef(COMPARED, "focus.enabled", writes=False)),
    ("condition", 0x23F2, choice(Condition)),
    ("value", 0x53F3, NUMBER),
)
NOTIFICATION = group(
    "notification",
    ("enabled", 0x1515, FLAG),
    ("tag", 0x3083, TagRef(DISCRETE, "notification.enabled", writes=True)),
    ("handshake_tag", 0x3084, TagRef(_HANDSHAKE, "notification.enabled", writes=False)),
    ("timeout", 0x4516, Int(0, 0xFFFF)),
)
_TOTAL, _FRACTION = 0x2684, 0x2685  # The IDs of `total_digits` and `fractional_digits`.

# What does not change the look. CM278 is a topic of the help of C-more EA9 V6. It says that scaling
# changes the number, not how it is drawn. The preview shows digits.
_NO_LOOK = {"decimal_point_tag", *(prop.path for prop in SCALING)}

# The most digits of a number of each data type, as the editor's Total Digits allows. The
# limits are those of SetTotalFractMinMax and Define_TotalFract in the editor's
# Manage_PropertyList.dll.
TYPE_DIGITS = {
    TagDataType.SIGNED_INT_16: 5,
    TagDataType.SIGNED_INT_32: 10,
    TagDataType.UNSIGNED_INT_16: 5,
    TagDataType.UNSIGNED_INT_32: 10,
    TagDataType.BCD_INT_16: 4,
    TagDataType.BCD_INT_32: 8,
    TagDataType.FLOATING_PT_32: 7,
}
SIGNED = {TagDataType.SIGNED_INT_16, TagDataType.SIGNED_INT_32, TagDataType.FLOATING_PT_32}
"""The types whose numbers can have a minus sign. C-more does not count it as a digit."""
_FORMAT_DIGITS = {
    (TagDataType.UNSIGNED_INT_16, OCTAL): 6,
    (TagDataType.UNSIGNED_INT_16, HEX): 4,
    (TagDataType.UNSIGNED_INT_32, OCTAL): 11,
    (TagDataType.UNSIGNED_INT_32, HEX): 8,
}
# The editor's own keypads for numbers. The files Keypad_*.scr of the EA9 editor 6.80 have the
# numbers 11000 to 11005 (EA9 style) and 11400 to 11405 (Classic). Its help says that the last
# digit 0 is for a password, 1 to 4 are for numbers and 5 is for a text. Any other number is a
# keypad that a user drew, and the base project has none of those.
_KEYPADS = (*range(11001, 11005), *range(11401, 11405))
# The help of the editor (CM098) says that the keypad for floating point tags ends in 4.
_FLOAT_KEYPAD = 11404
LIMITS_IN_TAG = {"range.minimum": "tag", "range.maximum": "tag"}
LIMITS_ARGUMENT = dict.fromkeys(LIMITS_IN_TAG, "limits")
_SAMPLE_LIMITS = (0, 100)
"""The ``limits=`` in the advice to pass some."""


def number_text(
    value: Fraction,
    data_type: str,
    total: int,
    places: int,
    justify: Justify | None,
    *,
    micro: bool,
    ea9: bool = False,
    exponents: bool = True,
    rounds: bool = False,
    minus_zero: bool | None = None,
    commas: bool = False,
    ends: tuple[str, str] = ("", ""),
) -> str:
    """Return *value* as the simulators of the three programs showed it, between the *ends*.

    If a number has more than *total* digits, a CM5 shows ``####``, and an EA9 panel only the last digits. For a
    Floating_PT_32 tag, both show an exponent, also if a number that is not 0 has only zeros in its *places*. Without
    *exponents*, they treat it as any other number, and round the small one. With *rounds*, only the small one is
    rounded. *minus_zero* says whether a negative number that is rounded to 0 keeps its minus sign, as in ``-0.0``. If
    it is None, the number keeps its sign only if it has decimals. A C-more Micro shows the last digits, and 0 for a
    Floating_PT_32 tag with 10,000,000 or more. It has no spaces for unused digits. If all of its digits are after the
    point, it shows no 0 before the point, such as .32767.
    """
    whole, sign, number = data_type in WHOLE_NUMBERS, "-" if value < 0 else "", abs(value)
    if not whole:
        number = min(number, Fraction(LARGEST_FLOAT))
        number = Fraction(struct.unpack("<f", struct.pack("<f", number))[0])
        if not (exponents or micro):
            # The simulator of the EA9 editor showed 8000000 for 1e20 with 7 digits, so it knows only 15 digits.
            number = Fraction(f"{float(number):.15g}")
    digits = str(math.floor(number * (1 if whole else 10**places) + Fraction(1, 2)))
    if micro:
        if not whole and number >= 10**7:
            sign, digits = "", "0"
        digits = digits[-total:]
    elif (whole or not exponents) and len(digits) > total:
        if not ea9:
            return "#" * total
        digits = digits[-total:]
    elif digits == "0" and whole:
        sign = ""
    elif digits == "0" and (rounds or not exponents):
        sign = sign if (places if minus_zero is None else minus_zero) else ""
    tiny = 0 < number < Fraction(1, 10**places) and not rounds
    if micro or whole or not exponents or (len(digits) <= total and not tiny):
        least = min(places + 1, total) if micro else places + 1
        digits = digits.zfill(total if justify == Justify.LEADING_ZEROS else least)
        free = 0 if micro else total - len(digits)
        text, part = digits[: len(digits) - places], digits[len(digits) - places :]
        text = re.sub(r"(?<=\d)(?=(\d{3})+$)", ",", text) if commas else text
        text = f"{text}.{part}" if part else text
    else:  # C-more counts none of these digits.
        text, free = f"{float(number):.{places}e}", total
    text = f"{ends[0]}{sign}{text}{ends[1]}"
    return text + " " * free if justify == Justify.TRAILING_SPACES else " " * free + text


@dataclass(frozen=True)
class Pointed(StyledObject):
    """An object that puts a point between the digits of a tag that holds whole numbers.

    A CM5 panel compares the limits of an entry with the number in the tag, which has no point. So for
    50.0, it compares 500. An object that a function added has the numbers that the operator sees.
    `in_file` returns the numbers for the file, the errors about converting them, and the warnings.
    `problems` then checks the converted object. The numbers are those of `IN_TAG`, and all are of `tag`.
    """

    POINT: ClassVar[str] = "fractional_digits"
    """The path of the number of digits after the point."""
    OTHER_POINT: ClassVar[tuple[str, ...]] = ("scaling.enabled",)
    """The paths of the flags that make C-more compute the number in another way."""

    _: KW_ONLY
    moved: int = field(default=0, compare=False, repr=False)
    """By how many digits `in_tag` moved the point of the numbers."""

    def in_file(self, project: ProjectContents) -> tuple[Self, list[str], list[str]]:
        if self.from_call is None:
            return self, [], self.warnings_left(project)
        obj, problems, (call, _) = self, [], self.from_call
        limited = any(get_field(o, path) is not None for o in (self, call) for path in self.IN_TAG)
        paths = (self.POINT, *self.IN_TAG, *self.OTHER_POINT) if limited else ()
        # No decimals are the same as 0 decimals.
        changed = [p for p in paths if (get_field(self, p) or 0) != (get_field(call, p) or 0)]
        if changed:
            problems.append(
                f"{', '.join(changed)} changed after the call that added the object, so pycmore cannot tell "
                "which numbers the operator sees. Change the call instead, such as limits=(0, 50), decimals=2."
            )
        if not problems and (tag := self.known_tag(project, "tag")) is not None:
            obj, problems = self.in_tag(tag)
        return obj, problems, [] if problems else self.warnings_left(project)

    def in_tag(self, tag: Tag) -> tuple[Self, list[str]]:
        """Return the object with the numbers for the type of *tag*, and why they do not fit it.

        This is the part of `in_file` that the preview needs. If a number does not fit, all of them stay.
        """
        places = get_field(self, self.POINT) or 0
        by_other = any(get_field(self, path) for path in self.OTHER_POINT)
        if self.from_call is None or not places or by_other or not _is_whole(tag):
            return replace(self, from_call=None), []
        low, high = WHOLE_NUMBERS[tag.data_type]
        values, problems = {}, []
        for path in self.IN_TAG:
            if (value := get_field(self, path)) is None:
                continue
            # `str` returns the number that the caller wrote, so 0.1 is one tenth.
            number = Fraction(str(value)) * 10**places
            values[path] = int(number)
            end = in_build(self.ARGUMENTS[path]) if path in self.ARGUMENTS else ""
            what = f"{path} is {shown(value)}, and decimals is {places}."
            if number.denominator != 1:
                problems.append(f"{what} Raise decimals, or round the number.{end}")
            elif not low <= number <= high:
                lower = "lower decimals, " if low <= value <= high else ""
                least, most = (f"{limit / 10**places:.{places}f}" for limit in (low, high))
                problems.append(
                    f"{what} That is {number} in the tag {tag.tag_name!r}. It is of the type "
                    f"{tag.data_type}, which holds {low} to {high}. Pass a number from {least} to {most}, "
                    f"{lower}or change the tag.{end}"
                )
        if problems:
            return self, problems
        return replace(with_fields(self, values), from_call=None, moved=places), []

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        """Yield what the caller must check, because a panel may show or compare other numbers."""
        yield from super().number_warnings(project)
        places = get_field(self, self.POINT) or 0
        limits = [limit for p in self.IN_TAG if (limit := get_field(self, p)) is not None]
        scaled = get_field(self, "scaling.enabled")
        by_tag = getattr(self, "use_decimal_point_tag", False)
        two = getattr(self, "use_display_tag", False)
        # Whether each tag holds whole numbers. A tag that nobody knows can be of both kinds.
        tags = [self.known_tag(project, path) for path in ("tag", "display_tag" if two else "tag")]
        own, other = ({_is_whole(tag)} if tag else {True, False} for tag in tags)
        if scaled and (places or by_tag) and True in own | other:
            names = (
                "scaling.display1, scaling.display2 and limits"
                if limits
                else "scaling.display1 and scaling.display2"
            )
            text = (
                "has scaling, and decimals or a tag that sets the point. If its tag holds whole numbers, "
                "C-more's simulator makes the scaled number a whole number and only puts a point into it. "
                f"A scaled 100 then shows as 10.0 with one decimal. So pass {names} without the point, such as "
                "1000 for 100.0. If you already do, ignore this warning. pycmore writes the numbers as you "
                "passed them."
            )
            short = f"{OBJECT} has scaling and a point, and C-more may put the point into the scaled number"
            advice = f"Pass {names} without the point, such as 1000 for 100.0. If you already do, ignore this."
            yield Flaw(text, kind="numbers", short=short, advice=advice)
        elif by_tag and limits and True in own:
            text = (
                "has limits, and another tag sets the point. C-more then ignores decimals. If its tag holds "
                "whole numbers, limits are the numbers in it, without a point."
            )
            short = f"{OBJECT} has limits, and another tag sets the point"
            advice = "If its tag holds whole numbers, pass limits= as the numbers in it, without a point."
            yield Flaw(text, kind="numbers", short=short, advice=advice)
        if len(own) == len(other) == 1 and own != other and (places or by_tag):
            return  # `wrong_numbers` has a warning for these two tags, and it says this too.
        if two and len(own | other) == 2 and limits and (places or by_tag):
            text = (
                "has limits, display_tag and a point. If only one of its two tags holds whole numbers, the keypad "
                "in C-more's simulator showed the limits wrong, such as 1000 or 100..0 for 100.0. pycmore writes "
                "the limits for tag, not for display_tag. Use two tags that hold whole numbers, or two of the "
                "type Floating_PT_32."
            )
            short = f"the keypad may show the limits of {OBJECT} wrong, because it has display_tag and a point"
            advice = "Use two tags that hold whole numbers, or two of the type Floating_PT_32."
            yield Flaw(text, kind="numbers", short=short, advice=advice)

    def _limited(self) -> bool:
        return any(get_field(self, path) is not None for path in self.IN_TAG)

    def wrong_numbers(self, project: ProjectContents) -> Iterator[Flaw]:
        yield from super().wrong_numbers(project)
        if not getattr(self, "use_display_tag", False) or not self.shows_number():
            return
        tag, other = (self.known_tag(project, path) for path in ("tag", "display_tag"))
        if tag is None or other is None:
            return
        point = get_field(self, self.POINT) or getattr(self, "use_decimal_point_tag", False)
        if _is_whole(tag) != _is_whole(other) and point:
            keys = "The keys 1, 2 and 5 write 125, and not 12.5."
            if _is_whole(tag):
                keys = "The keypad shows 12 for the keys 1 and 2, and with one decimal that is 1.2 in the tag."
            text = (
                "has decimals and display_tag, and only one of its two tags is of the type Floating_PT_32. In "
                f"C-more's simulator, the operator then enters a wrong number. {keys} Use two tags that hold whole "
                "numbers, or two of the type Floating_PT_32."
            )
            if self._limited():
                text += (
                    " The keypad also shows the limits wrong, such as 1000 or 100..0 for 100.0. pycmore writes the "
                    "limits for tag, not for display_tag."
                )
            short = f"{OBJECT} can write a wrong number, because only one of its two tags is Floating_PT_32"
            advice = "Use two tags that hold whole numbers, or two of the type Floating_PT_32."
            yield Flaw(text, kind="numbers", short=short, advice=advice)
        elif tag.data_type in _UNSIGNED and other.data_type in _BCD:
            text = (
                "has an unsigned tag and a BCD display_tag. In C-more's simulator, the keypad shows letters then, such "
                "as C for 12. It writes the right number. Use two unsigned tags, or two BCD tags."
            )
            short = f"the keypad of {OBJECT} shows C for 12, because its tag is unsigned and its display_tag BCD"
            advice = "Use two unsigned tags, or two BCD tags."
            yield Flaw(text, kind="numbers", short=short, advice=advice)

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        if get_field(self, "scaling.enabled") or not self.shows_number():
            scaled = get_field(self, "scaling.enabled")
            yield "tag", Shows.SCALED if scaled else Shows.OTHER_FORMAT
            return
        by_tag = getattr(self, "use_decimal_point_tag", False)
        point = getattr(self, "decimal_point_tag", None) if by_tag else None
        yield "tag", point or get_field(self, self.POINT) or 0

    def tag_numbers(self) -> Iterator[tuple[str, tuple[str, ...], tuple[float, ...]]]:
        # With scaling, C-more compares the scaled number.
        if not get_field(self, "scaling.enabled"):
            yield from super().tag_numbers()

    def value_given(self) -> float | None:
        """Return the value of `seen` for the tag that the object shows, or None."""
        return self.seen.get(self.shown_tag() or get_field(self, "tag"))

    def value_number(self) -> Fraction | None:
        """Return the number that the object shows for `value_given`, after its scaling, or None."""
        value, ends = self.value_given(), get_field(self, "scaling")
        # In the simulator of a C-more Micro, scaling changed nothing.
        if value is None or self.micro or not ends.enabled or ends.plc1 == ends.plc2:
            return None if value is None else Fraction(value)
        numbers = (ends.plc1, ends.plc2, ends.display1, ends.display2)
        plc1, plc2, first, last = (Fraction(each or 0) for each in numbers)
        return first + (Fraction(value) - plc1) * (last - first) / (plc2 - plc1)

    def value_text(
        self, tag: Tag | None, total: int | None, places: int, justify: Justify | None, **more: Any
    ) -> str | None:
        """Return the text of `number_text` for `value_given`, or None. *more* goes to `number_text`."""
        number = self.value_number()
        if number is None or tag is None:
            return None
        total = total or TYPE_DIGITS[TagDataType(tag.data_type)]
        more |= {"micro": self.micro, "ea9": self.ea9, "exponents": self.exponents}
        return number_text(number, tag.data_type, total, places, justify, **more)

    def guess(self) -> str | None:
        if abs(self.value_number() or 0) <= LARGEST_FLOAT:
            return None
        return "pycmore does not know how C-more shows this number, because scaling makes it too large."

    def said(self, value: float) -> str:
        """Return *value* for a message, as the operator sees it if `in_tag` moved its point."""
        return f"{value / 10**self.moved:.{self.moved}f}" if self.moved else shown(value)


def _is_whole(tag: Tag) -> bool:
    return tag.data_type in WHOLE_NUMBERS


class Exponent(NamedTuple):
    """A number that C-more shows with an exponent."""

    #: The width of an object that shows it whole.
    needs: int
    number: Fraction
    text: str


CUT_EXPONENT = "the operator does not see its last digits, so the number looks like another one"


def fewer_places_help(places: int, limits: Sequence[float], works: Callable[[int], bool]) -> bool:
    """Return whether *works* is True for fewer digits after the point than *places*, with which *limits* stay whole."""
    return any(
        works(fewer)
        for fewer in range(places)
        if all(round(each, fewer) == each for each in limits)
    )


def exponent_flaw(
    width: int, found: Sequence[Exponent], sees: str, *, most: int, fewer: str
) -> Flaw | None:
    """Return the `Flaw` that an object of *width* cuts one of the numbers *found*, or None.

    *sees* says what the operator sees of such a number. *most* is the width of the panel. *fewer* names the setting that
    takes digits after the point away, or is empty if that does not help.
    """
    needed = max((each.needs for each in found), default=0)
    if width >= needed:
        return None
    _, number, text = next(each for each in found if width < each.needs)
    # A slider on a CM5 rounds a small number.
    small = any(abs(each.number) < 1 for each in found)
    which = "a very small or a very large number" if small else "a very large number"
    smaller = f"use a smaller font{' or ' * bool(fewer)}{fewer}"
    ways, short_ways = f"U{smaller[1:]}", f"U{smaller[1:]}"
    if needed <= most:
        ways = f"Make it at least {needed} pixels wide, or {smaller}"
        short_ways = f"Make the object wider, or {smaller}"
    said = (
        f"is {width} pixels wide. C-more shows {which} with an exponent, such as "
        f"{shown(float(number))} as {text}. At this width, {sees}. {ways}."
    )
    advice = (
        f"C-more shows {which} with an exponent. If it does not fit, {sees}.",
        f"{short_ways}. Fine if the PLC never sends such a number.",
    )
    short = f"{OBJECT} is {width} pixels wide, and needs {needed} for a number such as {text}"
    return Flaw(said, kind="digits", short=short, advice=advice)


@dataclass(frozen=True)
class _Number(Pointed):
    """The fields that a numeric entry and a numeric display have in common."""

    OTHER_POINT: ClassVar[tuple[str, ...]] = ("scaling.enabled", "use_decimal_point_tag")
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"total_digits", "fractional_digits", "comma_separator", "prefix", "suffix"}
    )

    _: KW_ONLY
    tag: str | None = None
    value: ValueStyle = field(default_factory=ValueStyle)
    justify: Justify | None = None
    total_digits: int | None = 4
    fractional_digits: int | None = None
    comma_separator: bool = False
    prefix: str | None = None
    suffix: str | None = None
    use_decimal_point_tag: bool = False
    decimal_point_tag: str | None = None
    label: Label = field(default_factory=Label)
    scaling: Scaling = field(default_factory=lambda: Scaling(plc2=9999.0, display2=9999.0))

    def __post_init__(self) -> None:
        super().__post_init__()
        total, part = self.total_digits, self.fractional_digits
        if total is not None and part is not None and part > total:
            problem = f"It must be at most total_digits, which is {total}."
            raise self.refusal("fractional_digits", problem)

    @classmethod
    def can_hold(cls, record: ObjectRecord) -> bool:
        values = {item.id: item.value for item in record.properties}
        total, part = values.get(_TOTAL), values.get(_FRACTION)
        return not (isinstance(total, int) and isinstance(part, int) and part > total)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("value", theme.colors(role), theme.value_font),
        }

    def shown_tag(self) -> str | None:
        """Return the tag whose number the object shows."""
        return self.tag

    def _edges(self, *, micro: bool, height: int = 0) -> tuple[int, int]:
        """Return the width and the height that the frame and the label take."""
        frame, label, groove = self.shown_frame(), self.shown_label(), not self.PRESSABLE
        if micro:
            return micro_text_edges(frame, label, groove=groove, height=height)
        return text_edges(frame, label, groove=groove)

    def _line(self) -> Lines:
        return Lines(("0",), self.value.font or DEFAULT_FONT)

    def _heights(self, height: int, *, ea9: bool = False) -> tuple[int, int]:
        """Return what the label and the frames take from *height*, and what the number needs.

        With *ea9*, the number needs a whole line, because the simulator of the EA9 editor showed it only then.
        """
        line, micro = self._line(), _blocks.is_micro()
        # C-more 9.03 puts a line that is too high at the top of its room, so its digits can still be whole.
        needed = line.micro_height if micro else line.digit_height
        if ea9:
            needed = max(needed, line.ea9_height)
        return self._edges(micro=micro, height=height)[1], needed

    def standard_height(self, height: int, project: ProjectContents) -> int:
        # A large rectangle, because a box that has no room has the size 0.
        large = Rect(0, 0, 1000, 1000)
        frame = drawn_frame(self.shown_frame(), micro=project.micro)
        box = box_inside(large, frame, self.shown_label(), micro=project.micro, rest=None)
        drawn = large.height - between_sides(box, frame).height
        least = max(
            height, drawn + self._line().line_height, sum(self._heights(0, ea9=project.panel.ea9))
        )
        # In EA1-PGM, a label of several lines can leave too little room at one height and enough at the next.
        heights = range(least, least + 40)
        return next(
            (h for h in heights if not self._height_problem(Rect(0, 0, 1, h), project)), least
        )

    def _number_tag(self, project: ProjectContents) -> Tag | None:
        """Return the tag whose number the object shows, or None if *project* does not have it."""
        return self.known_tag(project, "tag" if self.shown_tag() == self.tag else "display_tag")

    def _is_plain_float(self, project: ProjectContents) -> bool:
        """Return whether the object shows a Floating_PT_32 tag without scaling and without a tag for the point."""
        tag = self._number_tag(project)
        is_float = tag is not None and tag.data_type == TagDataType.FLOATING_PT_32
        return is_float and not (self.use_decimal_point_tag or self.scaling.enabled)

    def _most_digits(self, tag: Tag | None) -> int | None:
        """Return the most digits that a number of *tag* has, or None for no tag or one without numbers."""
        return None if tag is None else self._digits_of_type(tag.data_type)

    def _shown_as(self) -> object:
        """Return the Data Type in `extra`, or None if it has none."""
        return next((item.value for item in self.extra if item.id == DATATYPE), None)

    def shows_number(self) -> bool:
        return self._shown_as() not in (OCTAL, HEX)

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        yield from super().number_warnings(project)
        for name in ("prefix", "suffix"):
            text = getattr(self, name) or ""
            if "\r" in text or "\n" in text:
                said = f"has a line break in its {name}. C-more then shows the number on two lines. Use a space."
                short = (
                    f"{OBJECT} shows its number on two lines, because its {name} has a line break"
                )
                yield Flaw(said, kind="text", short=short, advice=("Use a space.",))
            elif "\t" in text:
                said = f"has a tab in its {name}. C-more 9.03 shows it as a space. Use a space."
                short = f"{OBJECT} has a tab in its {name}, and C-more shows it as a space"
                yield Flaw(said, kind="text", short=short, advice=("Use a space.",))
        # `old_warnings` of an object of an old project would repeat it, and a panel showed that object before.
        if not is_old(self) and (flaw := self._exponent_flaw(project)):
            yield flaw
        tag, total = self._number_tag(project), self.total_digits
        if tag is None or not self.shows_number():
            return
        # `limits=` says what the tag holds, and `_limits_problem` compares it with the digits.
        if self._limits() is not None and not (
            total is not None and self._keeps_look(project) and self._limit_digits(tag) > total
        ):
            return
        whole = _is_whole(tag)
        places = self.fractional_digits or 0
        most = TYPE_DIGITS.get(tag.data_type, 0)
        plain = not (self.use_decimal_point_tag or self.scaling.enabled)
        # With exponents, a CM5 and an EA9 panel show one instead. `docs/limits.md` has the cases with fewer decimals.
        cut = places >= _CUT_DECIMALS and plain
        if project.cuts_numbers and tag.data_type == TagDataType.FLOATING_PT_32 and cut:
            if total is None or total >= most:
                old = is_old(self)
                # An object of an old project can have more digits than the type.
                digits = max(most, total or 0)
                promise = isinstance(self, NumericDisplay) and digits > places and not old
                yield _cut_float(digits, places, FewerDecimals(old), promise=promise)
                return
        if total is None:
            return
        what = "its tag" if tag.tag_name == getattr(self, "tag", None) else tag.tag_name
        if self.scaling.enabled:
            ends = (self.scaling.display1 or 0, self.scaling.display2 or 0)
            most, what = _digits_of(ends, 0 if whole else places), "the scaled number"
        # A tag sets the point, or a whole number of the scaling gets one. Then nobody knows the numbers here.
        by_tag = self.use_decimal_point_tag
        known = not (by_tag or (self.scaling.enabled and places))
        if total >= most:
            # Such an object got here with limits only if they need more digits than it has.
            if known and self._keeps_look(project) and (needed := self._limit_digits(tag)) > total:
                yield old_range_flaw(total, needed, project)
            return
        if by_tag:
            places = 0
        sees = _sees_of_longer(total, whole=whole, project=project, old=is_old(self))
        more = MoreDigits.of(self, "total_digits", most)
        highest = f"{'9' * (total - places) or 0}{'.' * bool(places)}{'9' * places}"
        signed = tag.data_type in SIGNED or self.scaling.enabled
        # `limits=` counts the 0 before the point, so it refuses the highest number without a digit there.
        # If a tag sets the point, nobody knows here which numbers fit.
        promise = (
            isinstance(self, NumericDisplay) and total > places and not by_tag and not more.field
        )
        said = few_digits(
            what,
            total,
            most,
            highest,
            f"the operator {sees}",
            more,
            signed=signed,
            promise=promise,
        )
        shows, holds = f"{total} digit{'s' * (total > 1)}", f"up to {most} digits"
        if known:
            lowest = f"-{highest}" if signed else f"{0:.{places}f}"
            shows = f"{lowest} to {highest}"
            if self.scaling.enabled:
                holds = " to ".join(shown(end) for end in sorted(ends))
            elif whole:
                ends = WHOLE_NUMBERS[tag.data_type]
                holds = " to ".join(f"{end / 10**places:.{places}f}" for end in ends)
            else:
                holds = "any number"
        long = _longer_numbers(project, old=is_old(self))
        longer = f"{what} can hold {holds}", holds if what == "its tag" else f"{holds} ({what})"
        if self.scaling.enabled:
            # A number of the PLC can be outside these ends, so they are not the numbers that the tag can hold.
            goes = f"goes from {holds}" if known else f"needs {holds}"
            longer = f"its scaling {goes}", f"{holds} (scaling)"
        yield too_long(said, shows, longer, more, long, promise=promise)

    def _keeps_look(self, project: ProjectContents) -> bool:
        """Return whether an EA9 panel showed the object before with the same settings."""
        return is_from_ea9(self) and not project.micro

    def _limit_digits(self, tag: Tag) -> int:
        """Return the digits that the limits need."""
        return 0

    def _limits(self) -> tuple[float, float] | None:
        """Return the lowest and the highest number that the tag can have, or None if the caller did not say it."""
        raise NotImplementedError

    def _digits_of_type(self, data_type: str) -> int | None:
        most = _FORMAT_DIGITS.get((data_type, self._shown_as()), TYPE_DIGITS.get(data_type))
        # Scaling can make the number longer than those of its type. C-more 9.03 accepts more digits then.
        return None if most is None else min(MAX_DIGITS, max(most, self._scaled_digits()))

    def _scaled_digits(self) -> int:
        """Return the digits of the longer display limit of `scaling`, or 0 if it is off.

        A number in the PLC that is outside the limits of `scaling` can have more digits on the screen.
        pycmore does not count them.
        """
        if not self.scaling.enabled:
            return 0
        ends = (self.scaling.display1 or 0, self.scaling.display2 or 0)
        return _digits_of(ends, self.fractional_digits or 0)

    def _widths(self, project: ProjectContents, *, any_type: bool = False) -> tuple[int, int, str]:
        """Return the width that the frame takes, the one that the longest number needs, and that number.

        The longest number is empty if neither `total_digits` nor *project* says how many digits it has. With
        *any_type*, it is then the longest one of all types, with a minus sign.
        """
        tag = self._number_tag(project)
        total = self.total_digits or self._most_digits(tag)
        if total is None and any_type:
            total = max(self._digits_of_type(each) or 0 for each in TYPE_DIGITS)
        if total is None:
            return 0, 0, ""
        signed = any_type if tag is None else tag.data_type in SIGNED or self.scaling.enabled
        # A tag can put the point at any place. With one digit after it, the number has the most commas.
        obj = replace(self, fractional_digits=1) if self.use_decimal_point_tag else self
        number = ("-" if signed else "") + obj._written("8" * total, before="0")
        # If the number needs more than the rest, C-more 9.03 and EA1-PGM 4.51 break it into two lines.
        # EA1-PGM leaves out the second line if the object is low.
        side = self._edges(micro=project.micro)[0]
        needed = self._line().number_width(number, micro=project.micro, ea9=project.panel.ea9)
        return side, needed, number

    def standard_width(self, width: int, project: ProjectContents) -> int:
        side, needed, _ = self._widths(project, any_type=True)
        return max(width, side + needed, self._exponent_width(project))

    def ways_narrower(self, width: int, project: ProjectContents, fits: int) -> list[str]:
        if not self._exponents(project):
            return []
        given = self.fractional_digits or 0

        def most(obj: _Number) -> int | None:
            """Return the most decimals with which *obj* fits."""
            each = ((n, replace(obj, fractional_digits=n)) for n in range(given, -1, -1))
            return next((n for n, o in each if o.standard_width(width, project) <= fits), None)

        ways, plain = [], most(self)
        if self._limits() is None and (within := most(self._within(_SAMPLE_LIMITS))) is not None:
            ways = [f"limits= with the range of its tag, such as limits={_SAMPLE_LIMITS}"]
            if within < given:
                ways = (
                    [f"{ways[0]}, and decimals={within}"] if plain is None or within > plain else []
                )
        if plain is not None:
            ways.append(f"decimals={plain}")
        return [f"pass {way}" for way in ways]

    def _within(self, limits: tuple[float, float]) -> Self:
        """Return the object as its function makes it with the argument *limits*."""
        raise NotImplementedError

    def spare_width(self, project: ProjectContents) -> int:
        side, needed, _ = self._widths(project)
        return max(0, self._exponent_width(project) - side - needed)

    def _exponent_width(self, project: ProjectContents) -> int:
        """Return the width that the standard size has for a number with an exponent, or 0."""
        found = self._exponents(project)
        return max((each.needs for each in found), default=0)

    def _exponents(self, project: ProjectContents) -> list[Exponent]:
        """Return the longest numbers that C-more shows with an exponent: one near 0, and a large one.

        The list is empty if there is none, or if *project* does not have the tag.
        """
        tag, places = self._number_tag(project), self.fractional_digits or 0
        if tag is None or tag.data_type != TagDataType.FLOATING_PT_32 or not project.exponents:
            return []
        # A tag that sets the point can show any number of digits after it.
        if self.use_decimal_point_tag or not self.shows_number():
            return []
        total = self.total_digits or self._most_digits(tag) or 0
        least, limits = Fraction(1, 10**places), self._limits()
        if limits is None:
            numbers = [-least / 25, -(Fraction(10) ** (total - places))]
        elif limits[0] < least and limits[1] > -least:
            # `_limits_problem` compares the limits with the digits, so no number is too large.
            numbers = [least / 25 * (-1 if limits[0] < 0 else 1)]
        else:
            return []
        line, side, ends = (
            self._line(),
            self._edges(micro=False)[0],
            (self.prefix or "", self.suffix or ""),
        )
        # C-more 9.03 puts a space for each digit beside the exponent, and breaks the line if they do not fit.
        spaces = 0 if project.panel.ea9 else math.ceil(line.width(" " * total)[0])
        if self.suffix:
            side += 2  # The last letter can be wider than a digit, and would touch the frame.
        found = []
        for number in numbers:
            text = number_text(number, tag.data_type, 0, places, None, micro=False, ends=ends)
            needed = line.number_width(text, micro=False, ea9=project.panel.ea9)
            found.append(Exponent(side + spaces + needed, number, text))
        return found

    def _exponent_flaw(self, project: ProjectContents) -> Flaw | None:
        """Return the `Flaw` that a number with an exponent does not fit in the width of the object, or None."""
        # An object that waits for its place has no width yet. `with_placed_warnings` asks again.
        if self.rect == NO_RECT:
            return None
        sees = "the operator sees almost nothing of it"
        if project.panel.ea9:
            sees = CUT_EXPONENT
        width, most, found = self.rect.width, project.panel.width, self._exponents(project)
        needed = self._exponent_width(project)
        # If the panel is too narrow, fewer digits help only together with a larger width.
        room = width if needed <= most else most

        def works(places: int) -> bool:
            return replace(self, fractional_digits=places)._exponent_width(project) <= room

        helps = needed > width and fewer_places_help(
            self.fractional_digits or 0, self._limits() or (), works
        )
        fewer = "fewer decimals=" if helps else ""
        return exponent_flaw(width, found, sees, most=most, fewer=fewer)

    def _width_problem(self, width: int, project: ProjectContents) -> str | None:
        """Return why the longest number does not fit in an object that is *width* pixels wide, or None."""
        side, needed, number = self._widths(project)
        if width >= side + needed:
            return None
        fewer = self.or_thinner_frame()
        if self.total_digits is None:
            fewer += ", or pass digits= if the number is always shorter"
        # A width between the two would only lead to the warning about an exponent.
        least = max(side + needed, self._exponent_width(project))
        return (
            f"Its frame leaves {max(0, width - side)} pixels of width for the number, which needs {needed} "
            f"for {number}. C-more would show only a part of it. Make it at least {least} pixels "
            f"wide{fewer}."
        )

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        found = (self._height_problem(rect, project), self._width_problem(rect.width, project))
        return " ".join(filter(None, found)) or None

    def _height_problem(self, rect: Rect, project: ProjectContents) -> str | None:
        """Return why the number does not fit in the height of *rect*, or None.

        If only an EA9 panel needs a higher object, that is no error but one of the `text_flaws`.
        """
        edges, needed = self._heights(rect.height)
        if rect.height >= edges + needed:
            return None
        _, needed = self._heights(rect.height, ea9=project.panel.ea9)
        label = self.shown_label()
        several = label is not None and len(text_lines(label.text, label.font).lines) > 1
        fix = f"Make it at least {edges + needed} pixels high{self.or_thinner_frame()}"
        if several:
            fix = (
                "Give its label one line"
                if _blocks.is_micro()
                else f"{fix}, or give its label fewer lines"
            )
        elif font := self.lower_font(rect.height, ea9=project.panel.ea9):
            fix += (
                f", or use a smaller font. {font_code(font)} fits. Pass it with font= for this object, or as the "
                "value_font of the theme"
            )
        return (
            f"Its {'label and its ' if label else ''}frame leave{'' if label else 's'} "
            f"{max(0, rect.height - edges)} pixels of height for the number, which needs {needed}. {fix}."
        )

    def lower_font(self, height: int, *, ea9: bool) -> Font | None:
        """Return the largest standard size of the font with which the number fits in *height*, or None.

        No size is below `SMALLEST`. *ea9* is that of `_heights`.
        """
        font = self.value.font or DEFAULT_FONT
        if font.name.startswith("KOYO"):  # Each of them has only one size.
            return None
        for size in _FONT_SIZES:
            if SMALLEST <= size < font.size:
                smaller = replace(font, size=size)
                heights = with_fields(self, {"value.font": smaller})._heights(height, ea9=ea9)
                if sum(heights) <= height:
                    return smaller
        return None

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if reason := _too_many_digits(self._scaled_digits(), self.fractional_digits or 0):
            yield (
                f"scaling.display1 is {self.scaling.display1} and scaling.display2 is "
                f"{self.scaling.display2}. {reason}"
            )
            return
        # A dataclass holds no more fractional than total digits. So the fraction needs its own
        # check only without a total.
        path = "total_digits" if self.total_digits is not None else "fractional_digits"
        digits = getattr(self, path) or 0
        tag = self._number_tag(project)
        most = self._most_digits(tag)
        if tag is None or most is None:
            return
        what = (
            f"The tag {tag.tag_name!r} is of the type {tag.data_type}, and its number has at most"
        )
        if self.total_digits is not None and digits > most and is_old(self):
            # In the three simulators, such an object showed the same number. With fewer digits, a number with more
            # decimals than `most` gets another point, and a C-more Micro leaves out the first digits of a float.
            return
        if digits > most:
            argument = "digits" if path == "total_digits" else "decimals"
            yield (
                f"{path} is {digits}. {what} {most} digits. Pass {path} of at most {most}."
                f"{in_build(argument)}"
            )
        elif self.total_digits is None and tag.data_type not in WHOLE_NUMBERS and digits == most:
            yield (
                f"{path} is {digits}. {what} {most} digits, so none is left before the point. Pass {path} "
                f"of at most {most - 1}.{in_build('decimals')}"
            )
        elif self.placed and self.added_by is not None:
            # The layout has checked the width only if it knew the tag.
            if problem := self._width_problem(self.rect.width, project):
                yield (
                    f"it is {self.rect.width} pixels wide, and its tag {tag.tag_name!r} is of the type "
                    f"{tag.data_type}. {problem}"
                )

    def fitted(self, project: ProjectContents) -> Self:
        obj = super().fitted(project)
        if obj.total_digits is None:
            obj = replace(obj, total_digits=obj._most_digits(obj._number_tag(project)))
        if (written := self._written_format(project)) and self._shown_as() is None:
            obj = replace(obj, extra=(*obj.extra, written))
        return obj

    def choices(self, project: ProjectContents) -> Mapping[str, Any]:
        return {"total_digits": self._most_digits(self._number_tag(project))}

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        written = self._written_format(project)
        # The simulator of the EA9 editor showed whole numbers right without it.
        floating = Property(DATATYPE, FORMATS[TagDataType.FLOATING_PT_32])
        if written == floating and self._shown_as() is None:
            reason = f"write_ea9 writes {written.value}, the number for the data type of the tag."
            notes.append(("DATATYPE", None, reason))
        return replace(obj, extra=tuple(item for item in obj.extra if item != written)), notes

    def _written_format(self, project: ProjectContents) -> Property | None:
        """Return the Data Type that `fitted` writes, or None for none. `micro_record` writes that of a C-more Micro.

        Without it, the simulator of the EA9 editor 6.80 shows 12.5 as 1.3 if the entry has one digit after the
        point, and its keypad has no point and no minus sign. C-more 9.03 adds the setting when it converts a project.
        """
        tag = None if project.micro else self._number_tag(project)
        return None if tag is None else number_format(tag)

    def drawn_now(self, micro: bool) -> Set[str]:
        return {"justify"} if micro or self.value_given() is not None else set()

    def face(self, state: str) -> Face:
        lines = Lines((self._digits(),), self.value.font or DEFAULT_FONT)
        advice = "pass a smaller digits= or a smaller font"
        # EA1-PGM puts the number at one side, and C-more 9.03 fills it with spaces.
        side = Alignment.LEFT if self.justify == Justify.TRAILING_SPACES else Alignment.RIGHT
        side = side if self.micro else None
        return Face(lines, self.value, side, empty=WHITE, sunken=not self.PRESSABLE, advice=advice)

    def _digits(self) -> str:
        """Return the value of `seen`, or digits for any number: 12.34 for 4 digits, 2 after the point."""
        tag, total, places = self._tag_now(), self._shown_digits(), self.fractional_digits or 0
        more = {"commas": self.comma_separator, "ends": (self.prefix or "", self.suffix or "")}
        if (text := self.value_text(tag, total, places, self.justify, **more)) is not None:
            return text
        total = total or max(4, places)
        return self._written("".join(str((index + 1) % 10) for index in range(total)))

    def _shown_digits(self) -> int | None:
        """Return the digits that C-more shows, or None if the preview does not know the type of the tag."""
        return self.total_digits or self._most_digits(self._tag_now())

    def _tag_now(self) -> Tag | None:
        """Return the tag whose number the object shows, or None if the panel does not know it."""
        return self._number_tag(ProjectContents(self.known_tags, None))

    def remark(self) -> str | None:
        if self._shown_digits() is not None or self.value_given() is not None:
            return None
        return (
            f"The picture has {max(4, self.fractional_digits or 0)} digits. C-more shows as many as a "
            "number of the type of the tag can have."
        )

    def _written(self, digits: str, before: str = "") -> str:
        """Return *digits* as the object shows them. *before* stands before a point without a digit."""
        part = self.fractional_digits or 0
        whole, fraction = digits[: len(digits) - part] or before, digits[len(digits) - part :]
        if self.comma_separator:
            head = len(whole) % 3
            groups = [whole[:head]] + [whole[i : i + 3] for i in range(head, len(whole), 3)]
            whole = ",".join(filter(None, groups))
        number = f"{whole}.{fraction}" if fraction else whole
        return f"{self.prefix or ''}{number}{self.suffix or ''}"


@dataclass(frozen=True)
class NumericEntry(_Number):
    """A number that the operator can change.

    The defaults of `keypad`, `total_digits` and `scaling` are those of a project that
    C-more 9.03 converted. The role `reading` changes only how the object looks.

    Both editors accept a file with a `keypad` that is not one of their keypads for numbers, or with a
    `range` that the data type of the tag cannot hold. `write_ea9` refuses both. Nobody has tested whether the
    editors accept more digits than their property list allows.

    A number in the PLC that is outside the limits of `scaling` can have more digits than `total_digits`, and
    pycmore does not count them.

    The help of the editor names the keypads 11004 and 11404 for a Floating_PT_32 tag. If the keypad of
    such an entry is the default (11401) or None, `write_ea9` writes 11404. It writes every other keypad as it
    is, because the editor gives an entry on such a tag the keypad 11001. In one run in the simulators of C-more
    9.03 and of the EA9 editor, an entry with `decimals=1` on an internal tag had the keys for the sign and for
    the point with each of 11001 to 11004 and 11402 to 11404.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(NUMERIC, writes=True),
        *ENTRY_STYLE,
        *rows(("keypad", 0x36C9, Int(0, 0xFFFF))),
        *VALUE,
        *DIGITS,
        *rows(
            ("use_display_tag", 0x1681, FLAG),
            ("display_tag", 0x306C, TagRef(NUMERIC, "use_display_tag", writes=False)),
        ),
        *DECIMAL_POINT_TAG,
        *LABEL,
        *RANGE,
        *SCALING,
        *FOCUS,
        *NOTIFICATION,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("setpoint", "reading")
    SETS_VALUE: ClassVar[bool] = True
    PRESSABLE: ClassVar[bool] = True
    # In the 3D frame, the standard size has less than 60 pixels below a label with two lines.
    PRESSED_INSIDE: ClassVar[bool] = False
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {
            *_NO_LOOK,
            "display_tag",
            "use_display_tag",
            # The limits of what the operator can enter.
            *(prop.path for prop in RANGE),
            # CM278: the keypad opens when the operator presses the entry. Focus lets an input
            # device enter data. Notification tells the PLC about an entry.
            "keypad",
            *(prop.path for prop in (*FOCUS, *NOTIFICATION)),
            # CM278: the style chooses a popup keypad or an external input device.
            "object_style",
            # The settings of delays, sounds and passwords, which have no field.
            *(0x13B9, 0x23BA, 0x13BB, 0x23BC, 0x23BD, 0x307C, 0x141C, 0x241D),
        }
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"NUMERIC ENTRY"})
    IN_TAG: ClassVar[Mapping[str, str]] = LIMITS_IN_TAG
    ARGUMENTS: ClassVar[Mapping[str, str]] = LIMITS_ARGUMENT

    _: KW_ONLY
    object_style: EntryStyle | None = None
    keypad: int | None = 11401
    use_display_tag: bool = False
    display_tag: str | None = None
    range: Range = field(default_factory=Range)
    focus: Focus = field(default_factory=Focus)
    notification: Notification = field(default_factory=Notification)
    password: bool = False

    def _limits(self) -> tuple[float, float] | None:
        low, high = self.range.minimum, self.range.maximum
        ends = -math.inf if low is None else low, math.inf if high is None else high
        return ends if self.range.enabled else None

    def _within(self, limits: tuple[float, float]) -> Self:
        return replace(self, range=Range(True, *limits))

    def ignored(self) -> dict[str, str]:
        if self.object_style != EntryStyle.NO_KEYPAD:
            return {"focus": FOCUS_NEEDS_NO_KEYPAD}
        # `fitted` sets this keypad itself.
        return {} if self.keypad == _FLOAT_KEYPAD else {"keypad": UNUSED_KEYPAD}

    def shown_tag(self) -> str | None:
        return self.display_tag if self.use_display_tag and self.display_tag else self.tag

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        for path, point in super().tag_points():
            yield path, point
            if self.shown_tag() != self.tag:
                yield "display_tag", point

    def _is_on_float(self, project: ProjectContents) -> bool:
        tag = self.known_tag(project, "tag")
        return tag is not None and tag.data_type == TagDataType.FLOATING_PT_32

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        if self.range.enabled:
            # The limits are those of the scaled number, which can be outside the type of the tag.
            tag = None if self.scaling.enabled else self.known_tag(project, "tag")
            if not (is_old(self) and self._takes_hardly_any(tag)):
                found = [*range_problems(self.range, tag, self.said)]
                yield from found or self._limit_problems(project)
        # With NO_KEYPAD, `ignored` refuses the keypad.
        if self.keypad is None or self.object_style == EntryStyle.NO_KEYPAD:
            return
        if self.keypad not in _KEYPADS:
            choices = ", ".join(map(str, _KEYPADS))
            yield (
                f"keypad is {self.keypad}. The project has only the editor's keypads. "
                f"Pass one of {choices}."
            )

    def _takes_hardly_any(self, tag: Tag | None) -> bool:
        """Return whether the limits are on and have at most one number of *tag* between them.

        If the minimum is above the maximum, the limits are wrong, and the result is False.
        """
        low, high = self.range.minimum, self.range.maximum
        if not self.range.enabled or low is None or high is None or tag is None or low > high:
            return False
        low, high = limits_in_tag(low, high, tag)
        return low >= high

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        yield from super().number_warnings(project)
        tag = None if self.scaling.enabled else self.known_tag(project, "tag")
        # `problems` refuses these limits on a new entry.
        if is_old(self) and self._takes_hardly_any(tag):
            low, high = (f"{end or 0:.12g}" for end in (self.range.minimum, self.range.maximum))
            says = f"has the limits {low} and {high}, so an operator can enter at most one number"
            check = "Check its limits."
            yield Flaw(f"{says}. {check}", kind="digits", short=f"{OBJECT} {says}", advice=(check,))

    def _limit_problems(self, project: ProjectContents) -> Iterator[str]:
        """Yield that the digits that `fitted` sets are too few for the limits, if they are."""
        most = self._most_digits(tag := self._number_tag(project))
        if tag is None or most is None or self.total_digits is not None:
            return
        # The limits are in `tag`, also if the entry shows `display_tag`.
        if (needed := self._limit_digits(self.known_tag(project, "tag") or tag)) > most:
            yield _limits_too_long(needed, tag, most)

    def _limit_digits(self, tag: Tag) -> int:
        limits = (self.range.minimum or 0, self.range.maximum or 0)
        # The limits of a tag that holds whole numbers include the digits after the point.
        whole = _is_whole(tag) and not self.scaling.enabled
        return _digits_of(limits, 0 if whole else self.fractional_digits or 0)

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        if not project.micro and obj.keypad is None and obj._is_on_float(project):
            why = f"The file does not name it. write_ea9 writes {_FLOAT_KEYPAD}, the keypad for a Floating_PT_32 tag."
            notes = [*notes, ("keypad", None, why)]
        tag, limits = obj.known_tag(project, "tag"), obj.range
        low, high = limits.minimum, limits.maximum
        # An older pycmore accepted each limit if the scaling was on, which a C-more Micro does not use.
        if project.micro and limits.enabled and tag and low is not None and high is not None:
            fits = limits_in_tag(low, high, tag)
            if fits[0] < fits[1]:
                notes = [*notes, *_changed_limits((low, high), fits, tag)]
                obj = replace(obj, range=replace(limits, minimum=fits[0], maximum=fits[1]))
        return obj, notes

    def fitted(self, project: ProjectContents) -> Self:
        obj = super().fitted(project)
        if self._is_on_float(project) and self.keypad in (None, NumericEntry.keypad):
            return replace(obj, keypad=_FLOAT_KEYPAD)
        return obj


@dataclass(frozen=True)
class NumericDisplay(_Number):
    """A number that the operator can only read.

    The defaults of `total_digits` and `scaling` are those of `NumericEntry`.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(NUMERIC, writes=False),
        *VALUE,
        *DIGITS,
        *DECIMAL_POINT_TAG,
        *LABEL,
        *SCALING,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(_NO_LOOK)
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"NUMERIC DISPLAY"})

    _: KW_ONLY
    promised_limits: tuple[float, float] | None = field(default=None, compare=False, repr=False)
    """The lowest and the highest number that the PLC sends, as the caller promised. No file has them."""

    def _limits(self) -> tuple[float, float] | None:
        return self.promised_limits

    def _within(self, limits: tuple[float, float]) -> Self:
        return replace(self, promised_limits=limits)

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        most = self._most_digits(tag := self._number_tag(project))
        limits = self.promised_limits
        if limits is None or self.total_digits is not None or tag is None or most is None:
            return
        if (needed := _digits_of(limits, self.fractional_digits or 0)) > most:
            yield _limits_too_long(needed, tag, most)


def is_number(value: object) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, int) and not isinstance(value, bool)


def are_limits(value: object) -> TypeGuard[Sequence[float]]:
    """Return True if *value* is a pair of numbers with the lowest first."""
    return (
        isinstance(value, Sequence)
        and len(value) == 2
        and all(is_number(limit) for limit in value)
        and value[0] < value[1]
    )


LIMITS_WANTED = "Pass (lowest, highest), two numbers with the lowest first."


def set_limits(call: Call, limits: object, more: Mapping[str, Any] | None = None) -> bool:
    """Set `range` to *limits*, and the fields of *more*. Return False if they are not valid."""
    if not are_limits(limits):
        call.wrong("limits", limits, LIMITS_WANTED)
        return False
    low, high = limits
    call.set("limits", limits, {"range.minimum": low, "range.maximum": high, **(more or {})})
    return True


# The highest number, without its sign, that the editor allows for a Floating_PT_32 tag.
_FLOAT_LIMIT = 1e10


def lost_digits(
    old: StyledObject, made: StyledObject, project: ProjectContents, *, unknown: bool = False
) -> str:
    """Return what the operator sees if *made* shows fewer digits of a Floating_PT_32 tag than *old*, or "".

    *unknown* says that the panel can be a CM5 or an EA9 panel.
    """
    if not (
        isinstance(old, _Number) and isinstance(made, _Number) and made._is_plain_float(project)
    ):
        return ""
    before, after = old.total_digits or 0, made.fitted(project).total_digits or 0
    places = made.fractional_digits or 0
    # A longer whole number does not fit a Floating_PT_32 tag exactly.
    value = "1234567"[: max(before - places, 0)]
    if before <= after or places != (old.fractional_digits or 0) or len(value) <= after - places:
        return ""

    def text(total: int, *, ea9: bool = project.panel.ea9) -> str:
        return number_text(
            Fraction(value),
            TagDataType.FLOATING_PT_32,
            total,
            places,
            None,
            micro=project.micro,
            ea9=ea9,
            exponents=project.exponents,
        ).strip()

    saw, sees = text(before), text(after)
    longer = "C-more shows a longer number with an exponent."
    if project.micro:
        longer = "A C-more Micro leaves out the first digits of a longer number."
    elif not project.exponents:
        longer = _longer_numbers(project, old=unknown)
        if unknown:
            sees = f"{text(after, ea9=True)} on an EA9 panel, and as {text(after, ea9=False)} on a CM5 panel"
    return (
        f"The old object showed {before} digits, and this one shows {after}. {longer} For example, {saw} shows as "
        f"{sees}."
    )


def number_problem(path: str, value: float | None, tag: Tag | None, argument: str) -> str | None:
    """Return why the number at *path* does not fit the data type of *tag*, or None.

    *argument* sets the number in `pycmore.screens`.
    """
    if value is None or tag is None or (ends := _ends(tag)) is None:
        return None
    if _is_whole(tag) and value != int(value):
        return (
            f"{path} is {shown(value)}. The tag {tag.tag_name!r} is of the type {tag.data_type}, "
            f"which holds whole numbers. Pass a whole number.{in_build(argument)}"
        )
    low, high = ends
    if low <= value <= high:
        return None
    return (
        f"{path} is {shown(value)}. The tag {tag.tag_name!r} is of the type {tag.data_type}, "
        f"which holds {low:.0f} to {high:.0f}. Pass a number in that range, or change the tag."
        f"{in_build(argument)}"
    )


def limits_in_tag(low: float, high: float, tag: Tag) -> tuple[float, float]:
    """Return the lowest and the highest number of *tag* from *low* to *high*.

    If there is none, the first number is higher than the second. An entry of a C-more Micro with the limits 0.5 and
    950.5 on a `Signed_int_16` tag took 1 to 950 in the simulator.
    """
    if (ends := _ends(tag)) is None:
        return low, high
    if _is_whole(tag):
        low, high = math.ceil(low), math.floor(high)
    return max(low, ends[0]), min(high, ends[1])


def _ends(tag: Tag) -> tuple[float, float] | None:
    """Return the lowest and the highest limit that an entry of *tag* can have, or None for a tag without numbers."""
    if tag.data_type == TagDataType.FLOATING_PT_32:
        return -_FLOAT_LIMIT, _FLOAT_LIMIT
    return WHOLE_NUMBERS.get(tag.data_type)


def _changed_limits(
    old: tuple[float, float], new: tuple[float, float], tag: Tag
) -> Iterator[tuple[str, object, str]]:
    """Yield the path, the old value and the reason of each limit that differs."""
    for path, was, now in zip(LIMITS_IN_TAG, old, new, strict=True):
        if was != now:
            why = f"A tag of the type {tag.data_type} cannot hold it, so read_micro changed it to {shown(now)}."
            same = " The operator can enter the same numbers as before."
            yield path, was, why + same * _is_whole(tag)


def range_problems(
    limits: Range, tag: Tag | None, said: Callable[[float], str] = shown
) -> Iterator[str]:
    """Yield why *limits* are not complete, do not fit together, or do not fit *tag*.

    If *tag* is None, any numbers fit it. *said* returns a limit as the message shows it.
    """
    low, high = limits.minimum, limits.maximum
    for path, value in (("range.minimum", low), ("range.maximum", high)):
        if value is None:
            yield f"{path} is None. Pass the lowest and the highest number.{in_build('limits')}"
        elif problem := number_problem(path, value, tag, "limits"):
            yield problem
    if low is not None and high is not None and low >= high:
        yield (
            f"range.minimum is {said(low)}. It must be less than range.maximum, {said(high)}."
            f"{in_build('limits')}"
        )


_MOST_DIGITS = f"The most is {MAX_DIGITS}."


class MoreDigits(NamedTuple):
    """How many digits an object needs to show each number, and where the caller sets them."""

    most: int
    #: The setting in ``settings=``, or "" for the argument ``digits=``.
    setting: str = ""
    #: The field of an object that a reader made, or "" for the object of a call.
    field: str = ""

    @classmethod
    def of(cls, obj: StyledObject, name: str, most: int) -> Self:
        """Return that *obj* needs *most* digits in its field *name*."""
        if is_old(obj):
            return cls(most, field=name)
        return cls(most, name if name in (obj.given or ()) else "")

    def __str__(self) -> str:
        if self.field:
            return f"{self.field}={self.most} for the object"
        if self.setting:
            return f'"{self.setting}": {self.most} in settings'
        return f"digits={self.most}"

    @property
    def advice(self) -> str:
        if self.field:
            return f"Otherwise pass a higher {self.field} for the object, with dataclasses.replace."
        if self.setting:
            return f'If "{self.setting}" is in settings=, pass a higher number there.'
        return "Otherwise pass more digits=."


class FewerDecimals(NamedTuple):
    """What to do if the object already shows the most digits that its type can have."""

    #: Whether a reader made the object. Then there is no call with a ``decimals=``.
    old: bool = False

    def __str__(self) -> str:
        return "a lower fractional_digits for the object" if self.old else "fewer decimals="

    @property
    def advice(self) -> str:
        return f"Otherwise pass {self}{', with dataclasses.replace' * self.old}."


def _cut_float(total: int, places: int, fewer: FewerDecimals, *, promise: bool) -> Flaw:
    """Return the `Flaw` that a panel leaves out the first digits of a large Floating_PT_32 number.

    The object shows *total* digits there, and the *places* after the point count too.
    """
    highest = f"{'9' * (total - places) or 0}.{'9' * places}"
    text = (
        f"shows {total} digits, and {places} of them {'is' if places == 1 else 'are'} after the point. "
        f"A{_beyond(highest, signed=True)}, the operator does not see the first digits. "
        f"Pass {fewer}, {_unless(highest, signed=True, promise=promise)}"
    )
    long = "The operator does not see the first digits of a longer number."
    longer = "its tag can hold any number", "any number"
    return too_long(text, f"-{highest} to {highest}", longer, fewer, long, promise=promise)


def too_long(
    text: str,
    shows: str,
    longer: tuple[str, str],
    more: MoreDigits | FewerDecimals,
    then: str,
    *,
    promise: bool = False,
) -> Flaw:
    """Return the `Flaw` with the *text* of `few_digits`.

    *shows* is the numbers that the object shows. *longer* says which numbers can come, for the short line and for the
    table. *then* says what the operator sees of a longer number.
    """
    end = ["To end this on a numeric_display, pass limits= with the real range."] * promise
    line, cell = longer
    return Flaw(
        text,
        kind="digits",
        short=f"{OBJECT} shows {shows}, {line}",
        advice=(then, "Fine if the PLC never sends a longer number.", more.advice, *end),
        row=Row(
            "{} numbers can be longer than their display shows.",
            ("shows", "tag can hold", "to show more"),
            (shows, cell, str(more)),
            (
                then,
                'Fine if the PLC never goes past "shows". Otherwise pass what "to show more" has.',
                *end,
            ),
        ),
    )


def _sees_of_longer(total: int, *, whole: bool, project: ProjectContents, old: bool) -> str:
    """Return what the operator sees of a number with more than *total* digits, after the word "the operator"."""
    if project.micro:
        return "does not see the whole number"
    if not whole and project.exponents:
        return "sees a number with an exponent, such as 1e+04"
    last, signs = f"only the last {total} digits", "#" * total
    if old:
        # The project can be on its way to the other panel.
        return f"sees {last} on an EA9 panel, and {signs} on a CM5 panel"
    if project.panel.ea9:
        return f"sees {last}" if whole else f"sees {last}. The first ones are missing"
    return f"sees {signs}"


def _longer_numbers(project: ProjectContents, *, old: bool) -> str:
    """Return the sentence about longer numbers that stands below a table."""
    if project.micro:
        return "The operator does not see the whole of a longer number."
    first, signs = "A longer number shows without its first digits", "as ####"
    if old:
        if not project.exponents:
            return f"{first} on an EA9 panel, and {signs} on a CM5 panel."
        return f"{first} on an EA9 panel, {signs} on a CM5 panel, or with an exponent on both."
    shows = first if project.panel.ea9 else f"A longer number shows {signs}"
    return f"{shows} or with an exponent." if project.exponents else f"{shows}."


def old_digits_flaw(tag: Tag, path: str, total: int, places: int, project: ProjectContents) -> Flaw:
    """Return the warning that an old object shows only *total* digits of *tag*. *path* is the field with that number."""
    whole, most = _is_whole(tag), TYPE_DIGITS[TagDataType(tag.data_type)]
    highest = f"{'9' * (total - places) or 0}{'.' * bool(places)}{'9' * places}"
    more, signed = MoreDigits(most, field=path), tag.data_type in SIGNED
    sees = f"the operator {_sees_of_longer(total, whole=whole, project=project, old=True)}"
    text = few_digits("its tag", total, most, highest, sees, more, signed=signed)
    holds = "any number"
    if whole:
        holds = " to ".join(
            f"{end / 10**places:.{places}f}" for end in WHOLE_NUMBERS[tag.data_type]
        )
    shows = f"{f'-{highest}' if signed else f'{0:.{places}f}'} to {highest}"
    long = _longer_numbers(project, old=True)
    return too_long(text, shows, (f"its tag can hold {holds}", holds), more, long)


def old_range_flaw(total: int, needed: int, project: ProjectContents) -> Flaw:
    """Return the warning that an old object shows *total* digits, and that its limits need *needed*."""
    says = f"shows {total} digits, and its limits need {needed}"
    advice = (
        _longer_numbers(project, old=True),
        "Fine if the PLC never sends a longer number. Otherwise pass more digits or fewer decimals for the "
        "object, with dataclasses.replace.",
    )
    return Flaw(
        f"{says}. {' '.join(advice)}", kind="digits", short=f"{OBJECT} {says}", advice=advice
    )


def few_digits(
    what: str,
    count: int,
    most: int,
    highest: str,
    then: str,
    more: MoreDigits,
    *,
    signed: bool = False,
    promise: bool = False,
) -> str:
    """Return the warning that an object shows *count* digits of a tag whose number can have *most*.

    *what* names the value whose digits count, such as "its tag". Leave out the name of a tag that the warning
    names at its start. Then the objects of one line of code share the warning. *highest* is the highest number
    that it shows. *then* says what happens above it, and *more* what to pass.
    With *signed*, the lowest number is the same one with a minus sign, which C-more does not count. With *promise*,
    the function has a ``limits=`` for the numbers that the PLC sends.
    """
    sure = _unless(highest, signed=signed, promise=promise)
    limit = _beyond(highest, signed=signed)
    return f"shows {count} of the {most} digits that {what} can have. A{limit}, {then}. Pass {more}, {sure}"


def _beyond(highest: str, *, signed: bool) -> str:
    """Return the text for the numbers that do not show, without its first letter."""
    return f"bove {highest}{f' or below -{highest}' if signed else ''}"


def _unless(highest: str, *, signed: bool, promise: bool) -> str:
    """Return when the caller can leave the digits as they are. The arguments are those of `few_digits`."""
    limit = _beyond(highest, signed=signed)
    if promise:
        lowest = f"-{highest}" if signed else "0"
        return f"or, if the PLC never has a number a{limit}, pass limits=({lowest}, {highest}) too."
    return f"or make sure that the PLC never has a number a{limit}."


def range_of_settings(call: Call) -> Sequence[float] | None:
    """Return the range that ``settings=`` turns on, or None if it is not complete or not valid."""
    limits = call.setting("range.minimum"), call.setting("range.maximum")
    return limits if call.setting("range.enabled") is True and are_limits(limits) else None


def _limits_problem(limits: Sequence[float], digits: int | None, places: int) -> str | None:
    """Return why a number with *digits* and *places* after the point does not show *limits*, or None."""
    if any(abs(limit) >= 10**MAX_DIGITS for limit in limits):
        return wrong(
            "limits",
            limits,
            f"These limits need more digits than an entry can have. {_MOST_DIGITS}",
        )
    for limit in limits:
        if round(limit, places) != limit:
            return f"limits has {limit!r}, and decimals is {places}. Raise decimals, or round the limit."
    needed = _digits_of(limits, places)
    if reason := _too_many_digits(needed, places):
        return wrong("limits", limits, reason)
    if digits is not None and digits < needed:
        return f"digits is {digits}. The limits need {needed} digits."
    return None


def digit_count(
    call: Call, argument: str, value: object, least: int, most: int = MAX_DIGITS
) -> int | None:
    """Return *value* if it is None or a number of digits. Report every other value."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= least:
        if value <= most:
            return value
        call.wrong(argument, value, f"The most is {most}.")
    elif value is not None:
        call.wrong(argument, value, f"Use a whole number of {least} or more.")
    return None


def _digits_of(limits: Sequence[float], places: int) -> int:
    """Return how many digits the longer one of *limits* has, rounded to *places* digits after the point."""
    return max(len(f"{abs(limit):.{places}f}".replace(".", "")) for limit in limits)


def _too_many_digits(needed: int, places: int) -> str | None:
    """Return why a number cannot have the *needed* digits, *places* of them after the point, or None."""
    if needed <= MAX_DIGITS:
        return None
    return f"With decimals={places}, the number needs {needed} digits. {_MOST_DIGITS}"


def _limits_too_long(needed: int, tag: Tag, most: int) -> str:
    return (
        f"The limits need {needed} digits. The tag {tag.tag_name!r} is of the type {tag.data_type}, and its number "
        f"has at most {most} digits. In pycmore.screens, lower decimals or limits."
    )


def _set_digits(call: Call, limits: object, digits: object, decimals: object) -> None:
    """Set the digits of a number, and its limits.

    Without *digits*, the data type of the tag decides, and only `StyledObject.fitted` knows it for
    certain. *limits* do not count, because the PLC can write a number outside them. A range in ``settings=``
    gets the same checks as *limits*.
    """
    most, count = _MOST_DIGITS, len(call.problems)
    places = digit_count(call, "decimals", decimals, 0) or 0
    digits = digit_count(call, "digits", digits, 1)
    if not are_limits(limits):
        if limits is not None:
            call.wrong("limits", limits, LIMITS_WANTED)
        limits = None
    if len(call.problems) > count:
        return
    if digits is not None and places > digits:
        call.wrong("decimals", decimals, f"It must be at most digits, which is {digits}.")
        return
    bounds = None
    if limits is not None and call.cls is NumericDisplay:
        bounds = {"promised_limits": (limits[0], limits[1])}
    elif limits is not None:
        bounds = {
            "range.enabled": True,
            "range.minimum": limits[0],
            "range.maximum": limits[1],
        }
    if (seen := limits or range_of_settings(call)) is not None:
        total = digits or call.setting("total_digits")
        part = places or call.setting("fractional_digits")
        # `place` reports a wrong number in `settings=`.
        total, part = (each if type(each) is int else None for each in (total, part))
        if problem := _limits_problem(seen, total, part or 0):
            call.problems.append(problem)
            return
    # The total comes first, because a dataclass holds no more decimals than digits.
    if digits is not None:
        call.set("digits", digits, {"total_digits": digits})
    else:
        if places == MAX_DIGITS:
            call.wrong("decimals", decimals, f"The number then needs {places + 1} digits. {most}")
            return
        call.default("total_digits", None)
    if places:
        call.set("decimals", decimals, {"fractional_digits": places})
    elif decimals is not None:
        call.decide("decimals", "fractional_digits")
    elif limits is not None:
        # The number of digits is right only without decimals.
        call.decide("limits", "fractional_digits", instead="decimals")
    if bounds is not None:
        call.set("limits", limits, bounds)


def _set_suffix(call: Call, value: object) -> None:
    """Set the text after a number to *value*."""
    if value == "":
        call.problems.append('suffix is "", which shows nothing. Leave suffix out.')
    elif value is not None:
        call.text("suffix", value, "suffix")


@adds(NumericEntry, size=(200, 96), small=(110, TOUCH), prefix="NE")
def numeric_entry(
    label: str,
    *,
    tag: object,
    limits: tuple[float | Decimal, float | Decimal] | None = None,
    digits: int | None = None,
    decimals: int | None = None,
    suffix: str | None = None,
    **common: Unpack[Common[NumericEntrySettings]],
) -> None:
    """Add a number that the operator can change, with *label* above it.

    *limits* is the lowest and the highest number that the operator can enter. The PLC can write a
    number outside them, so they do not change how many digits the entry shows. If you pass *digits* too, they
    must be enough for *limits*, and pycmore gives no warning about a longer number. `numeric_display`
    explains *digits*, *decimals*, *suffix* and the width.

    A press opens a keypad. ``settings={"object_style": "no_keypad"}`` takes the keypad away, for an input
    device such as a bar code reader.

    *limits* are the numbers that the operator sees. With ``limits=(0, 100), decimals=1``, the operator can
    enter 0.0 to 100.0. For a tag that holds whole numbers, pycmore writes them as 0 to 1000, because C-more
    then compares the number in the tag. Numbers of the range in ``settings=`` change in the same way.

    With ``"scaling.enabled"`` in *settings*, C-more's simulator compared *limits* with the scaled number. For a
    tag that holds whole numbers, it made the scaled number a whole number, and *decimals* only put a point
    into it. pycmore then writes *limits* and the numbers of the scaling as you pass them. So for 0.0 to 100.0,
    pass ``limits=(0, 1000)`` and ``"scaling.display2": 1000``.
    """
    call = Call("numeric_entry", label, common)
    _set_digits(call, limits, digits, decimals)
    call.label(label)
    _set_suffix(call, suffix)
    call.tag(tag)
    call.place("setpoint")


@adds(NumericDisplay, size=(200, 96), small=(110, TOUCH), prefix="ND")
def numeric_display(
    label: str,
    *,
    tag: object,
    limits: tuple[float | Decimal, float | Decimal] | None = None,
    digits: int | None = None,
    decimals: int | None = None,
    suffix: str | None = None,
    **common: Unpack[Common[NumericDisplaySettings]],
) -> None:
    """Add a number that the operator can only read, with *label* above it.

    *decimals* is the number of digits after the point, 0 by default. For a tag that holds whole
    numbers, C-more only puts a point between the digits, so 45 shows as 4.5 with ``decimals=1``. Pass the same
    *decimals* to each object of such a tag. pycmore gives a warning if two of them have different *decimals*.
    *suffix* follows the number, such as a unit.

    *digits* is the number of all digits. Leave it out, and the number has as many as the data type of
    the tag can need: 5 for 16 bits, 10 for 32 bits, 4 and 8 for BCD, and 7 for Floating_PT_32. Pass
    fewer only if the PLC keeps the number that short. pycmore gives a warning about fewer digits. In C-more's
    simulators, 12345 with 4 digits showed as ``####`` on a CM5, and **as 2345 on an EA9 panel**. For a
    Floating_PT_32 tag, it showed as ``1e+04`` on both. With ``Panel(exponents=False)``, a number of such a tag
    shows as ``####`` or without its first digits too.

    *limits* is your promise that the PLC sends no number outside these two, as in ``digits=3, limits=(0, 999)``.
    They are the numbers that the operator sees. pycmore then gives no warning about fewer digits, and *digits* must
    be enough for both numbers. Nothing checks the promise, and C-more does not get it.

    A Floating_PT_32 tag can hold a number with more than 7 digits before the point. The editor allows at
    most 7 digits for this type, and a 32-bit float is exact to about 7 digits.

    Leave out *width*, and the object is wide enough for its longest number. If you pass the name of the
    tag, pycmore knows its data type only from ``Panel(tags=...)``. Without the data type and without
    *digits*, the object has room for the longest number of every type. So pass ``tags=`` to `Panel`, or
    the `Tag` or *digits* here, to get a smaller object.

    If the object is too narrow, C-more shows only a part of the number. So pycmore refuses a *width*, or a
    width in *at*, that is too small. If pycmore does not know the data type here, `write_ea9` reports
    that. With *grow*, the object never gets narrower than its longest number.
    """
    call = Call("numeric_display", label, common)
    _set_digits(call, limits, digits, decimals)
    call.label(label)
    _set_suffix(call, suffix)
    call.tag(tag)
    call.place("reading")
