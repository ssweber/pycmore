"""What a slider, a bar and a gauge have in common: a range, divisions and a number in digits."""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction
from functools import wraps
from inspect import signature
from itertools import combinations
from typing import TYPE_CHECKING, Any, ClassVar, Self, TypeVar, cast

from ...tags import Tag, TagDataType
from .. import _blocks
from .._arguments import in_build
from .._draw import (
    DEFAULT_FONT,
    LIGHT_GRAY,
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    add_text,
    draw_control,
    hex_color,
    rect_element,
    stroke_element,
    text_edges,
)
from .._fonts import Font
from .._micro import SCALE_FONT
from .._object import (
    OBJECT,
    Label,
    ProjectContents,
    Shows,
    ValueStyle,
    get_field,
    is_from_ea9,
    is_old,
    with_fields,
)
from .._panels import PANEL_7IN, PanelSize
from .._rect import Rect
from .._schema import (
    COLOR,
    FONT,
    ON_OFF,
    WHOLE_NUMBERS,
    Frame,
    Int,
    Justify,
    Prop,
    Rule,
    choice,
    group,
)
from .._values import shown, word_list
from .._warned import NAME, Flaw
from .numbers import (
    CUT_EXPONENT,
    LIMITS_ARGUMENT,
    LIMITS_IN_TAG,
    MAX_DIGITS,
    RANGE,
    SCALING,
    SIGNED,
    TYPE_DIGITS,
    Exponent,
    Pointed,
    Range,
    Scaling,
    digit_count,
    exponent_flaw,
    fewer_places_help,
    number_text,
    old_digits_flaw,
    old_range_flaw,
    range_problems,
    set_limits,
)

if TYPE_CHECKING:
    from .._calls import Call
    from ..themes import Theme

_Method = TypeVar("_Method", bound=Callable[..., Any])

__all__ = ["NO_FILL", "DigitalDisplay", "DivisionPosition", "Divisions"]


class DivisionPosition(IntEnum):
    """The side with the divisions: left or right of an upright object, else top or bottom."""

    LEFT_TOP = 0
    RIGHT_BOTTOM = 1


NO_FILL = 255
"""The color number of an area that the editor does not fill."""


@dataclass(frozen=True)
class FillColor(Rule):
    """A color, or `NO_FILL`."""

    @property
    def accepts(self) -> str:
        return f"It takes 0 to 127, or {NO_FILL} for no fill."

    def check(self, value: object) -> str | None:
        if isinstance(value, int) and not isinstance(value, bool):
            if 0 <= value <= 127 or value == NO_FILL:
                return None
        return f"It must be 0 to 127, or {NO_FILL} for no fill."


FILL_COLOR = FillColor()


@dataclass(frozen=True)
class Divisions:
    """The marks along the range of a slider, a bar or a gauge.

    `major` is the number of large parts of the range, and `minor` the number of small parts of each
    large one. If `major` is None, `write_ea9` calculates it from the range.

    `decimals` is only for a Floating_PT_32 tag. While `tick_numbers` show, C-more 9.03 shows the digits of a
    slider, a bar or a gauge with as many decimals as these numbers. If `tick_numbers` is off, and always on an EA9
    panel, `DigitalDisplay.fractional_digits` decides. So `write_ea9` writes one number for both. If both are None,
    it calculates that number. An object from an old project can have two numbers, and `write_ea9` keeps them. It
    gives a warning if a CM5 panel shows the digits with other decimals than an EA9 panel.
    """

    shown: bool | None = None
    position: DivisionPosition | None = None
    major: int | None = None
    minor: int | None = None
    color: int | None = None
    tick_numbers: bool | None = None
    decimals: int | None = None
    font: Font | None = None


@dataclass(frozen=True)
class DigitalDisplay:
    """The number that a slider, a bar or a gauge shows in digits.

    In C-more's simulator, a bar with `total_digits` 4 showed #### for 12345 in a tag that holds whole
    numbers, and that of the EA9 editor showed 2345. So if `total_digits` is None, `write_ea9` writes
    the most that the data type of the tag has. If the file has no such number, C-more uses 5. It uses the same
    limit for the numbers next to the divisions, so it shows ##### for 100000. `Divisions` describes `fractional_digits` for a
    Floating_PT_32 tag.

    In a number from a tag that holds whole numbers, `fractional_digits` only puts a point. So 1000
    becomes 100.0, which is right for a tag that counts in tenths. C-more puts the point into the
    numbers next to the divisions too.
    """

    shown: bool | None = None
    justify: Justify | None = None
    total_digits: int | None = None
    fractional_digits: int | None = None
    text_color: int | None = None
    back_color: int | None = None
    font: Font | None = None


def division_rows(
    shown: int, major: int, minor: int, decimals: int, position: int | None = None
) -> tuple[Prop, ...]:
    """Return the rows of `Divisions` with these property IDs. A gauge has no *position*."""
    places = () if position is None else (("position", position, choice(DivisionPosition)),)
    return group(
        "divisions",
        ("shown", shown, ON_OFF),
        *places,
        ("major", major, Int(1, 20)),
        ("minor", minor, Int(0, 20)),
        ("color", 0x30CD, COLOR),
        ("tick_numbers", 0x1693, ON_OFF),
        ("decimals", decimals, Int(0, 7)),
        ("font", 0x3134, FONT),
    )


def display_rows(
    shown: int, justify: int, text_color: int, back: tuple[tuple[str, int, Rule], ...]
) -> tuple[Prop, ...]:
    """Return the rows of `DigitalDisplay` with these property IDs. *back* has 0 or 1 rows."""
    return group(
        "display",
        ("shown", shown, ON_OFF),
        ("justify", justify, choice(Justify)),
        ("total_digits", 0x2684, Int(1, MAX_DIGITS)),
        ("fractional_digits", 0x2685, Int(0, MAX_DIGITS)),
        ("text_color", text_color, COLOR),
        *back,
        ("font", 0x3135, FONT),
    )


# A slider, a bar and a gauge always have a range, so they have no setting that turns it on.
LIMITS = tuple(prop for prop in RANGE if prop.path != "range.enabled")

BUTTON = (60, 30)
"""The largest size of the buttons Enter and Cancel of a slider or a thumbwheel in C-more."""
SLIDER_TRACK = 20
"""The thickness of the track of a slider in pixels. C-more draws it so at every size."""

_MOST_DECIMALS = 7  # The most digits after the point of a number next to a division.


def _exact(value: float) -> Fraction:
    """Return the number that Python writes for *value*, so that 0.1 is one tenth."""
    return Fraction(str(value))


def _places(value: Fraction) -> int | None:
    """Return how many digits after the point *value* needs, or None if they are too many."""
    return next(
        (n for n in range(_MOST_DECIMALS + 1) if (value * 10**n).denominator == 1),
        None,
    )


def _tick_places(low: float, high: float, major: int) -> int | None:
    """Return the digits after the point that the numbers next to *major* divisions need.

    Return None if they need more than C-more can show.
    """
    first = _places(_exact(low))
    step = _places((_exact(high) - _exact(low)) / major)
    return None if first is None or step is None else max(first, step)


def _major(low: float, high: float, *, whole: bool, room: int) -> int:
    """Return a number of large divisions, so that the numbers next to them are short.

    With *whole*, each of these numbers is a whole number. Otherwise they have at most *room* digits
    after the point where that is possible. If 0 is between the limits, one of the numbers is 0
    where that is possible.
    """
    start, span = _exact(low), _exact(high) - _exact(low)

    def score(count: int) -> tuple[bool, bool, float]:
        needed = _tick_places(low, high, count)
        # One division has only the two limits, so it is the last choice.
        return needed is None or needed > room, count == 1, length(count)

    def length(count: int) -> float:
        step = span / count
        if (places := _places(step)) is None:
            return 1000
        digits = str(int(step * 10**places)).strip("0")
        nice = digits in ("1", "2", "5")
        zero = low < 0 < high and (start / step).denominator != 1
        # Few parts say little, and the numbers of many parts need much space.
        cost = {5: 0, 4: 0, 6: 0, 3: 0.5, 2: 3}.get(count, 3.5)
        return len(digits) * 2 - nice + cost + 100 * zero

    # `min` returns the first of equal ones, so 5 parts come before 4 and 6.
    counts = (5, 4, 6, 3, 2, 10, 8, 7, 9, 1)
    fitting = [n for n in counts if not whole or (span / n).denominator == 1]
    return min(fitting, key=score, default=1)


def _whole_digits(low: float, high: float) -> int:
    """Return the most digits before the point of the numbers from *low* to *high*."""
    return max(len(str(int(abs(limit)))) for limit in (low, high))


def _choices(*choices: str) -> str:
    """Return a sentence that lets the reader choose one of *choices*."""
    text = word_list(choices, ", or ")
    return f"{text[0].upper()}{text[1:]}."


@dataclass(frozen=True)
class Room:
    """The space that an object of a certain size leaves for one of its parts."""

    part: str
    left: tuple[int, int]
    """The pixels that are left in the width and in the height of the object."""
    least: tuple[int, int]
    """The pixels that the part needs in the width and in the height of the object."""
    together: bool = False
    """True if the part has one size, such as a radius, that both sides of the object limit."""
    why: str = ""
    """Why the part needs so much, as the end of a sentence, or nothing."""

    def fits(self, side: int) -> bool:
        """Return True if the part fits the width of the object (0) or its height (1)."""
        return self.left[side] >= self.least[side]

    def problem(self) -> str:
        if self.together:
            left, least = str(min(self.left)), str(max(self.least))
        else:
            left, least = (f"{width} x {height}" for width, height in (self.left, self.least))
        why = f" {self.why}" if self.why else ""
        start = f"Its label, its frame and its numbers leave {left} pixels for the {self.part}"
        if max(self.least) >= _HIGHEST:
            return f"{start}, and no size leaves enough{why}."
        return f"{start}, and at least {least} are needed{why}."


@dataclass(frozen=True)
class TickNumber:
    """A number next to a large division, with its center and its size in the preview."""

    text: str
    x: float
    y: float
    width: float
    height: int

    @property
    def box(self) -> Box:
        """The box that the preview centers the number in."""
        width = math.ceil(self.width) + 2
        left, top = round(self.x - width / 2), round(self.y - self.height / 2)
        return Box(left, top, width, self.height)

    def touches(self, other: TickNumber) -> bool:
        """Return True if an operator could read the two numbers as one."""
        # A line of text has free space above and below its digits, and none beside them.
        return (
            abs(self.x - other.x) < (self.width + other.width) / 2 + 3
            and abs(self.y - other.y) < (self.height + other.height) / 2 * 0.8
        )


def least_size(least: int, numbers: Callable[[int], Sequence[TickNumber]]) -> int:
    """Return the size, from *least*, at which no two of the numbers that it has touch.

    *numbers* returns the numbers next to the divisions of a scale with that size.
    """

    def clear(size: int) -> bool:
        return not any(one.touches(two) for one, two in combinations(numbers(size), 2))

    return least + bisect_left(range(least, _HIGHEST), True, key=clear)


NO_OVERLAP = "so that the numbers next to the divisions do not overlap"


@dataclass(frozen=True)
class Widest:
    """The widest number that the digits of an object have to show."""

    text: str
    width: float
    """The width of the text in the preview."""
    box: tuple[int, int]
    """The size of the box around it."""
    size: int
    """The font size in pixels."""

    def __str__(self) -> str:
        parts = [f"{sum(char.isdigit() for char in self.text)} digits"]
        parts += [
            name for char, name in ((".", "a point"), ("-", "a minus sign")) if char in self.text
        ]
        return word_list(parts)


@dataclass(frozen=True)
class Track:
    """Where the parts of a slider or of a straight bar are in the preview.

    The preview draws the parts from here, and the check of the size measures them here.
    """

    bar: Box
    lying: bool
    digits: Box | None
    marks: tuple[Box, ...]
    """The marks of the divisions."""
    numbers: tuple[TickNumber, ...]
    free: tuple[int, int]
    """The size of the space that the track, its divisions and the digits share."""
    along: Callable[[int], tuple[TickNumber, ...]]
    """Returns the numbers next to the divisions of a track with another length."""

    def rooms(self, part: str, least: tuple[int, int], widest: Widest | None) -> list[Room]:
        """Return what is left for the bar, which is called *part*, and for the digits.

        *least* is the least length of the bar and its least thickness.
        """
        length = least_size(least[0], self.along)
        now = self.bar.width if self.lying else self.bar.height
        why = NO_OVERLAP if length > max(least[0], now) else ""
        needed = (length, least[1]) if self.lying else (least[1], length)
        rooms = [Room(part, (self.bar.width, self.bar.height), needed, why=why)]
        if widest is not None:
            rooms.append(Room("digits", self.free, widest.box, why=f"for {widest}"))
        return rooms


def set_scale(
    call: Call,
    tag: object,
    limits: tuple[float | Decimal, float | Decimal],
    digits: object,
    decimals: object,
) -> bool:
    """Set what `slider`, `bar` and `gauge` have in common. Return False if *limits* are not valid."""
    if _blocks.is_micro():
        call.default("display.shown", False)
        if digits is not None:
            reason = f"A {call.function} shows no digits on a C-more Micro. Leave it out."
            call.wrong("digits", digits, f"{reason} A numeric_display can show the number.")
            digits = None
    valid, count = set_limits(call, limits), len(call.problems)
    total = digit_count(call, "digits", digits, 1)
    places = digit_count(call, "decimals", decimals, 0, _MOST_DECIMALS)
    if total is not None and places is not None and places > total:
        call.wrong("decimals", decimals, f"It must be at most digits, which is {total}.")
    if len(call.problems) == count:
        if total is not None:
            call.set("digits", digits, {"display.total_digits": total})
        if places is not None:
            call.set("decimals", decimals, {"display.fractional_digits": places})
    call.tag(tag)
    return valid


_MARK = 8  # The length of the mark of a large division.
# The same on a C-more Micro. It is also the free space at the ends of a scale without numbers.
_MICRO_MARK = 5
_PLACES = "divisions.decimals"
_MICRO_DECIMALS = 2  # What a C-more Micro shows if the file does not say it.
_HIGHEST = 4000  # More pixels than a side of any panel has.
_LONGER_DIGITS = "In C-more's simulator, the digits of a bar showed 1e+04 for 12345."
_LONGER = f"C-more writes a longer number next to a division with an exponent, such as 1.00e+02. {_LONGER_DIGITS}"


_AS_BEFORE = "An object of an old project can have this. Check that the operator can read it."
_LONG_SCALE = (
    "An EA9 panel shows these numbers in full. Fine if the screen stays on one. Otherwise pass a higher "
    "display.total_digits for the object, with dataclasses.replace."
)


_ONE_NUMBER = (
    "On a CM5 panel, the number has as many decimals as the scale. Fine if the operator can read it that way. "
    "Otherwise pass the same number for divisions.decimals and display.fractional_digits of the object, with "
    "dataclasses.replace."
)


def on_its_panel(method: _Method) -> _Method:
    """Call *method* of a scale with the object as on the panel of its argument `project`.

    An old scale can show other digits on a CM5 than on an EA9 panel, and a reader does not say in the object which
    panel it is for. So each method with a `project` has this, except those that return the object for the user.
    `test_each_method_of_a_scale_knows_the_panel` checks it.
    """
    at = [*signature(method).parameters].index("project") - 1

    @wraps(method)
    def call(self: Scale, *args: Any, **kwargs: Any) -> Any:
        project = kwargs["project"] if "project" in kwargs else args[at]
        return method(self.on_panel(project), *args, **kwargs)

    return cast(_Method, call)


EMPTY_EXPONENT = "the operator sees only a part of it. If the screen opens with such a number, the digits stay empty"


def _wrong(text: str, shows: str, advice: str = _AS_BEFORE) -> Flaw:
    """Return the flaw with the *text* for a call.

    For an old object, *shows* is what the operator sees, after the name of the object, and *advice* what to do.
    """
    return Flaw(text, kind="numbers", short=f"{NAME} {shows}", advice=(advice,))


@dataclass(frozen=True)
class Scale(Pointed):
    """The fields that a slider, a bar and a gauge have in common."""

    POINT: ClassVar[str] = "display.fractional_digits"
    IN_TAG: ClassVar[Mapping[str, str]] = LIMITS_IN_TAG
    ARGUMENTS: ClassVar[Mapping[str, str]] = {
        **LIMITS_ARGUMENT,
        "display.total_digits": "digits",
        "display.fractional_digits": "decimals",
        "divisions.decimals": "decimals",
    }
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {
            "back_color",
            *(f"divisions.{name}" for name in ("shown", "position", "major", "minor", "color")),
            *(f"divisions.{name}" for name in ("tick_numbers", "decimals", "font")),
            *(f"display.{name}" for name in ("shown", "justify", "total_digits")),
            *(f"display.{name}" for name in ("fractional_digits", "text_color", "back_color")),
            "display.font",
            "range.minimum",
            "range.maximum",
        }
    )
    SUNKEN: ClassVar[bool] = True
    """True if the 3D frame has a groove, as on an object that only shows a number."""
    EA9_EXPONENTS: ClassVar[bool] = False
    """True if an EA9 panel shows a number next to a division with an exponent, as the simulator of 6.80 did."""
    CUT_EXPONENT: ClassVar[str] = CUT_EXPONENT
    """What the operator sees of a number with an exponent if the object is too narrow for it on a CM5."""
    # Scaling changes the number, not how it is drawn.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(prop.path for prop in SCALING)

    _: KW_ONLY
    tag: str | None = None
    back_color: int | None = None
    divisions: Divisions = field(
        default_factory=lambda: Divisions(shown=True, minor=2, tick_numbers=True)
    )
    display: DigitalDisplay = field(
        default_factory=lambda: DigitalDisplay(shown=True, justify=Justify.LEADING_SPACES)
    )
    range: Range = field(default_factory=Range)
    label: Label = field(default_factory=Label)
    scaling: Scaling = field(default_factory=Scaling)

    def on_panel(self, project: ProjectContents) -> Self:
        """Return the object with its numbers and its size as on the panel of *project*."""
        micro, panel = project.micro, project.panel
        if (self.micro, self.ea9, self.exponents) == (micro, panel.ea9, panel.exponents):
            return self
        return replace(self, micro=micro, ea9=panel.ea9, exponents=panel.exponents)

    def tick_font(self) -> Font:
        """Return the font of the numbers next to the divisions."""
        return SCALE_FONT if self.micro else self.divisions.font or DEFAULT_FONT

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        if not project.micro:
            return obj, notes
        # A file can leave out the font and the decimals of the scale.
        fields: dict[str, Any] = {"divisions.font": SCALE_FONT}
        tag, places = self.known_tag(project, "tag"), self.divisions.decimals
        ids = {prop.id for prop in self.SETTINGS if prop.path == _PLACES}
        whole = tag is not None and tag.data_type in WHOLE_NUMBERS
        if whole and places is not None:
            fields[_PLACES] = None
            reason = "It has no effect, because the tag holds whole numbers."
            notes = [*notes, (_PLACES, places, reason)]
        elif tag is not None and not whole and places is None:
            if all(item.id not in ids for item in self.extra):
                fields[_PLACES] = _MICRO_DECIMALS
        return with_fields(obj, fields), notes

    def common_look(self, theme: Theme) -> dict[str, Any]:
        """Return the look of the fields of this class that is the same for each role."""
        return {
            "frame": theme.frame,
            "back_color": theme.label.back,
            "divisions.color": theme.label.text,
            "divisions.font": theme.note_font,
            "display.font": theme.button_font,
        }

    def limits(self) -> tuple[float, float] | None:
        """Return the range, or None if it is not complete."""
        low, high = self.range.minimum, self.range.maximum
        return None if low is None or high is None or low >= high else (low, high)

    def said_range(self) -> str:
        """Return the range for a message, such as ``0 to 100``."""
        return " to ".join(map(self.said, self.limits() or (0, 100)))

    def completed(self, data_type: str | None) -> Self:
        """Return the object with the fields that depend on its range and on *data_type*.

        If *data_type* is None, `_looks_whole` decides.
        """
        if data_type is not None:
            name = self.tag or ""
            # The address stays, because `panel_problems` compares the tags of all objects.
            known = self.known_tags.get(name)
            tag = replace(known, data_type=data_type) if known else Tag(name, data_type)
            self = replace(self.in_tag(tag)[0], known_tags={**self.known_tags, name: tag})
        if (limits := self.limits()) is None:
            return self
        low, high = limits
        whole = self._looks_whole() if data_type is None else data_type in WHOLE_NUMBERS
        values: dict[str, Any] = {}
        ticks, digits = self._shows_tick_numbers(), self._shows_digits()
        # C-more takes the digits after the point from one of these two settings. Which one depends
        # on what the object shows, so give both the same number.
        paths = ("divisions.decimals", "display.fractional_digits")
        given = [places for path in paths if (places := get_field(self, path)) is not None]
        total = self.display.total_digits
        if self.divisions.shown is not False and self.divisions.major is None:
            room = _MOST_DECIMALS
            if ticks and not whole:
                # One digit before the point stays free in the digits, as in `_fraction`.
                most = TYPE_DIGITS[TagDataType.FLOATING_PT_32] if total is None else total
                room = given[0] if given else most - _whole_digits(low, high) - digits
            values["divisions.major"] = _major(low, high, whole=whole, room=room)
        if not ticks and not digits:
            return with_fields(self, values)
        if total is None and data_type in TYPE_DIGITS and not self.micro:
            total = values["display.total_digits"] = TYPE_DIGITS[TagDataType(data_type)]
        if whole:
            if digits and self.display.fractional_digits is None:
                values["display.fractional_digits"] = 0
            return with_fields(self, values)
        if not given:
            needed = [self._fraction(total)] if digits else []
            if ticks:
                major = values.get("divisions.major", self.divisions.major)
                places = _tick_places(low, high, major)
                needed.append(_MOST_DECIMALS if places is None else places)
            given = [max(needed)]
        if self.divisions.decimals is None:
            # `_shown_problems` refuses more digits after the point than a division can have.
            values["divisions.decimals"] = min(given[0], _MOST_DECIMALS)
        if self.display.fractional_digits is None:
            values["display.fractional_digits"] = given[0]
        return with_fields(self, values)

    def _fraction(self, total: int | None) -> int:
        """Return how many digits after the point show about a hundredth of the range.

        One digit before the point stays free, for a number above the range.
        """
        low, high = self.limits() or (0, 100)
        written = [_places(_exact(limit)) for limit in (low, high)]
        needed = max(_MOST_DECIMALS if places is None else places for places in written)
        needed = max(needed, math.ceil(2 - math.log10(high - low) - 1e-9))
        room = TYPE_DIGITS[TagDataType.FLOATING_PT_32] if total is None else total
        return max(0, min(needed, room - _whole_digits(low, high) - 1))

    @on_its_panel
    def fitted(self, project: ProjectContents) -> Self:
        tag = project.tags.get(self.tag or "")
        return self if tag is None else self.completed(tag.data_type)

    @on_its_panel
    def choices(self, project: ProjectContents) -> Mapping[str, Any]:
        tag, total = self.known_tag(project, "tag"), "display.total_digits"
        if tag is None or tag.data_type not in TYPE_DIGITS:
            return {total: None}
        obj = replace(self, extra=()).completed(tag.data_type)
        paths = ("divisions.major", "divisions.decimals", "display.fractional_digits", total)
        # The object needs none of the others, such as decimals for a tag that holds whole numbers.
        return {path: value for path in paths if (value := get_field(obj, path)) is not None}

    def compared(self, tag: Tag | None) -> Tag | None:
        """Return the tag whose data type the range must fit, or None if any range fits.

        With `scaling`, the range can be that of the scaled number.
        """
        return None if self.scaling.enabled else tag

    @on_its_panel
    def problems(self, project: ProjectContents) -> Iterator[str]:
        tag = self.known_tag(project, "tag")
        found = [
            *range_problems(self.range, self.compared(tag), self.said),
            *self._scaling_problems(),
        ]
        yield from found
        if found or tag is None:
            return
        if self._keeps_look():
            yield from (flaw for flaw in self._shown_problems(tag, ()) if not flaw.short)
        elif [*self._shown_problems(tag, (), rounded=not self.micro)]:
            yield from self._shown_problems(tag, self._ways_out(tag))
        elif self.placed and self.given is not None and tag.data_type in TYPE_DIGITS:
            # The layout has checked the size without the data type of the tag.
            if problem := self.room_problem(self.rect, tag.data_type, project.panel):
                yield (
                    f"it is {self.rect.width} x {self.rect.height} pixels, and its tag "
                    f"{tag.tag_name!r} is of the type {tag.data_type}. {problem}"
                )

    @on_its_panel
    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        yield from super().number_warnings(project)
        yield from self._rounding(project)
        # A call adds its object with a height of 1, and the layout sets the real size later.
        if self.placed and self.rect.height > 1:
            if flaw := self.empty_flaw(project):
                yield flaw
            width, most, found = self.rect.width, project.panel.width, self._exponents(project)
            needed, fewer = max((each.needs for each in found), default=0), ""
            # If the panel is too narrow, fewer digits help only together with a larger width.
            room = width if needed <= most else most
            if needed > width and self._fewer_places_help(room, project):
                fewer = "fewer decimals" if is_old(self) else "fewer decimals="
            sees = self.CUT_EXPONENT
            if flaw := exponent_flaw(width, found, sees, most=most, fewer=fewer):
                yield flaw

    @on_its_panel
    def _fewer_places_help(self, width: int, project: ProjectContents) -> bool:
        """Return whether an exponent fits in *width* with fewer digits after the point."""
        obj = replace(self, extra=())

        def works(places: int) -> bool:
            return obj._with_places(places)._works_at(width, project)

        return fewer_places_help(self._places(project), self.limits() or (), works)

    def _with_places(self, places: int) -> Self:
        """Return the object with *places* digits after the point, in the digits and next to the divisions."""
        return with_fields(
            self, {"divisions.decimals": places, "display.fractional_digits": places}
        )

    @on_its_panel
    def _works_at(self, width: int, project: ProjectContents) -> bool:
        """Return whether the object fits in *width* and shows the right numbers."""
        tag = self.known_tag(project, "tag")
        data_type = TagDataType.SIGNED_INT_32 if tag is None else tag.data_type
        needed = max(self._ea9_width(project), self._exponent_width(project))
        fits = self._fits(0, width, data_type) and needed <= width
        return fits and not [*self._shown_problems(Tag("", data_type), ())]

    @on_its_panel
    def _exponents(self, project: ProjectContents) -> list[Exponent]:
        """Return the numbers of `_exponent_numbers` that a CM5 shows with an exponent.

        C-more 9.03 puts a space for each digit beside the exponent. The EA9 editor 6.80 showed the exponent of a bar
        whole.
        """
        tag = self.known_tag(project, "tag")
        if tag is None or tag.data_type != TagDataType.FLOATING_PT_32 or not project.exponents:
            return []
        if project.panel.ea9 or not self._shows_digits():
            return []
        obj = replace(self, extra=()).completed(tag.data_type)
        display, places = obj.display, obj._digit_places()
        total = display.total_digits or 0
        edges = self._exponent_edges()
        found = []
        for number in self._exponent_numbers(total, places):
            text = number_text(
                number, tag.data_type, total, places, None, micro=False, **self._zeros()
            )
            if "e" in text:
                wide = text.strip() if self._has_narrow_digits() else text
                # C-more 9.03 rounded 88.6 and 96.9 pixels of Arial up, and 105.3 down.
                width = int(Lines((wide,), display.font or DEFAULT_FONT).width(wide)[0] + 0.5)
                found.append(Exponent(edges + width, number, text.strip()))
        return found

    @on_its_panel
    def _places(self, project: ProjectContents) -> int:
        """Return how many digits after the point the number has, also if pycmore chose them."""
        tag = self.known_tag(project, "tag")
        obj = self if tag is None else replace(self, extra=()).completed(tag.data_type)
        return obj._digit_places()

    def _digit_places(self) -> int:
        """Return how many digits after the point the number has.

        C-more 9.03 uses those of the numbers next to the divisions while these show. An EA9 panel does not. Both can
        differ only in an object of an old project.
        """
        places = self.divisions.decimals
        on_cm5 = not self.micro and not self.ea9
        if on_cm5 and places is not None and self._shows_tick_numbers() and not self._looks_whole():
            return places
        return self.display.fractional_digits or 0

    @on_its_panel
    def _exponent_width(self, project: ProjectContents) -> int:
        """Return the width at which a CM5 shows the longest number with an exponent whole, or 0 if there is none."""
        return max((each.needs for each in self._exponents(project)), default=0)

    def _exponent_edges(self) -> int:
        """Return the width that a CM5 needs beside a number with an exponent and its spaces.

        `spike/exponent/frames.py` measured it in the simulator of C-more 9.03. A gauge cuts a wider text. A bar and
        a slider cut it too if the number changes while the screen is open. If the screen opens with it, they show no
        digits until it opens again.
        """
        return text_edges(self.shown_frame(), self.shown_label(), groove=False)[0]

    def _exponent_numbers(self, total: int, places: int) -> tuple[Fraction, ...]:
        """Return the numbers that must fit if they have an exponent: a small one and a large one."""
        return -Fraction(1, 25 * 10**places), -(Fraction(10) ** (total - places))

    def _has_narrow_digits(self) -> bool:
        """Return whether the box of the digits is as narrow as the number."""
        return False

    @on_its_panel
    def empty_flaw(self, project: ProjectContents) -> Flaw | None:
        size, least, side, change = self.rect.width, self._ea9_width(project), "wide", "wider"
        if size >= least:
            size, least, side, change = (
                self.rect.height,
                self._ea9_height(project),
                "high",
                "higher",
            )
        if size >= least:
            return None
        text = (
            f"is {size} pixels {side}. In the simulator of the EA9 editor, such an object may show no digits. "
            f"Make it at least {least} pixels {side}, or use a smaller display.font."
        )
        narrow = "narrow" if side == "wide" else "low"
        short = f"{OBJECT} is too {narrow} for its digits, and an EA9 panel may show none"
        return Flaw(
            text, kind="text", short=short, advice=(f"Make it {change}, or use a smaller font.",)
        )

    @on_its_panel
    def _ea9_width(self, project: ProjectContents) -> int:
        """Return the width at which the simulator of the EA9 editor shows the digits, or 0 if any will do."""
        if not project.panel.ea9 or not self._shows_digits():
            return 0
        tag = self.known_tag(project, "tag")
        data_type = tag.data_type if tag is not None and tag.data_type in TYPE_DIGITS else None
        obj = self if data_type is None else self.completed(data_type)
        widest = obj.widest(data_type)
        assert widest is not None
        line = Lines((widest.text,), self.display.font or DEFAULT_FONT)
        digit, point = (line.number_width(each, micro=False, ea9=True) for each in "8.")
        beside = self.ea9_beside(widest.text, digit, point)
        if beside is None:
            return 0
        box = line.number_width(widest.text, micro=False, ea9=True) + 6
        edges = text_edges(self.shown_frame(), self.shown_label(), groove=True)[0]
        return max(edges + box + beside, self.ea9_least_width())

    def ea9_least_width(self) -> int:
        """Return the width below which an EA9 panel shows no digits, also if the number has room."""
        return 0

    @on_its_panel
    def _ea9_height(self, project: ProjectContents) -> int:
        """Return the height at which the simulator of the EA9 editor shows the digits, or 0 if this one is enough."""
        more, tag = self._ea9_more_height(project), self.known_tag(project, "tag")
        data_type = tag.data_type if tag is not None and tag.data_type in TYPE_DIGITS else None
        if not more or self._fits(1, self.rect.height - more, data_type):
            return 0
        return self._least(1, data_type) + more

    @on_its_panel
    def _ea9_more_height(self, project: ProjectContents) -> int:
        return self.ea9_higher() if project.panel.ea9 and self._shows_digits() else 0

    def ea9_higher(self) -> int:
        """Return how many pixels more than on a CM5 an EA9 panel needs in the height to show the digits."""
        return 0

    def ea9_beside(self, number: str, digit: int, point: int) -> int | None:
        """Return the width that an EA9 panel needs beside the box of *number*, inside the frame, to show it.

        *digit* and *point* are the widths of a digit and of a point. None means that it shows the number at every
        width that a CM5 needs. A gauge and a ring did in the simulator of 6.80.
        """
        return None

    def in_file(self, project: ProjectContents) -> tuple[Self, list[str], list[str]]:
        obj, problems, warnings = super().in_file(project)
        if self.from_call is None:
            # `read_micro` returns an old object as it is, and no call has given this warning.
            warnings = [*warnings, *self._rounding(project)]
        return obj, problems, warnings

    def _keeps_look(self) -> bool:
        """Return whether an EA9 panel showed the object before with the same settings. Call it after `on_panel`."""
        return is_from_ea9(self) and not self.micro

    @on_its_panel
    def old_warnings(self, project: ProjectContents) -> Iterator[Flaw]:
        yield from super().old_warnings(project)
        tag = self.known_tag(project, "tag")
        if tag is None or self.limits() is None or self.scaling.enabled:
            return
        self = replace(self, known_tags={**self.known_tags, tag.tag_name: tag})
        for flaw in self._shown_problems(tag, ()) if self._keeps_look() else ():
            # `problems` refuses a flaw without a short line, because nobody knows what the object shows then.
            if flaw.short:
                said = flaw.short.replace(NAME, "").strip()
                yield flaw.but(f"{said}. {' '.join(flaw.advice)}")
        places, others = self._digit_places(), self.display.fractional_digits or 0
        if self._shows_digits() and places != others:
            says = f"shows its number with {places} decimals, and an EA9 panel with {others}"
            yield Flaw(
                f"{says}. {_ONE_NUMBER}",
                kind="digits",
                short=f"{OBJECT} {says}",
                advice=(_ONE_NUMBER,),
            )
        yield from self._few_digits(tag, project)

    @on_its_panel
    def _few_digits(self, tag: Tag, project: ProjectContents) -> Iterator[Flaw]:
        """Yield that the digits show fewer digits than *tag* can have, if they do."""
        total, places = self.display.total_digits, self._digit_places()
        if total is None or not self._shows_digits():
            return
        if total < TYPE_DIGITS[TagDataType(tag.data_type)]:
            yield old_digits_flaw(tag, "display.total_digits", total, places, project)
        elif (needed := self._range_digits(tag)) > total:
            yield old_range_flaw(total, needed, project)

    @on_its_panel
    def range_digits(self, project: ProjectContents) -> int | None:
        """Return how many digits the numbers of the range need, or None if nobody knows the tag."""
        tag = self.known_tag(project, "tag")
        return None if tag is None else self._range_digits(tag)

    def _range_digits(self, tag: Tag) -> int:
        """Return how many digits the numbers of the range need."""
        low, high = self.limits() or (0, 100)
        # In a whole number, the point only divides the digits.
        part = 0 if tag.data_type in WHOLE_NUMBERS else self._digit_places()
        return _whole_digits(low, high) + part

    @on_its_panel
    def _rounding(self, project: ProjectContents) -> Iterator[str]:
        """Yield that C-more rounds the numbers next to the divisions, if it does.

        On a C-more Micro, that is a warning. On another panel, `problems` refuses it for a call, and `old_warnings`
        has the warning for an object of an old project.
        """
        tag = self.known_tag(project, "tag")
        if not self.micro or tag is None or self.limits() is None or self.scaling.enabled:
            return
        if [*self._shown_problems(tag, (), rounded=False)]:
            return
        for problem in self._shown_problems(tag, self._ways_out(tag)):
            says = "shows rounded numbers next to its divisions"
            advice = "Choose limits or divisions whose numbers need no rounding."
            yield Flaw(f"{says}. {problem}", kind="numbers", short=f"{NAME} {says}", advice=advice)

    @on_its_panel
    def moved_to_cm5(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        tag, major = self.known_tag(project, "tag"), "divisions.major"
        if tag is None or self.limits() is None or not [*self._shown_problems(tag, ())]:
            return self, []
        for paths in ((major,), (major, _PLACES)):
            obj = with_fields(self, dict.fromkeys(paths))
            if not [*obj._shown_problems(tag, ())]:
                reason = "The numbers next to its divisions were rounded. pycmore chooses other divisions."
                return obj, [
                    (p, value, reason) for p in paths if (value := get_field(self, p)) is not None
                ]
        return self, []

    def _ways_out(self, tag: Tag) -> list[str]:
        """Return the changes of settings that make the object show the right numbers.

        Each of them is enough, so that the reader does not get the next problem after it.
        """
        changes: list[tuple[str, dict[str, Any]]] = []
        pairs = [("divisions.decimals", "display.fractional_digits")]
        for paths in (*pairs, ("display.total_digits",), ("divisions.major",)):
            if given := [path for path in paths if get_field(self, path) is not None]:
                said = " and ".join(dict.fromkeys(map(self._said, given)))
                changes.append((f"leave out {said}", dict.fromkeys(given)))
        for path in ("divisions.tick_numbers", "display.shown"):
            if get_field(self, path) is not False and not (self.micro and path == "display.shown"):
                changes.append(self._hidden(path))

        def works(fields: dict[str, Any]) -> bool:
            obj = with_fields(self, fields)
            if self.moved and self.POINT in fields:
                # Without decimals, the numbers in the tag are those that the operator sees.
                seen = {p: (get_field(self, p) or 0) / 10**self.moved for p in self.IN_TAG}
                if any(number % 1 for number in seen.values()):
                    return False
                obj = with_fields(obj, seen)
            return not [*obj._shown_problems(tag, ())]

        if found := [text for text, fields in changes if works(fields)]:
            return found
        return [
            f"{first} and {second}"
            for (first, one), (second, two) in combinations(changes, 2)
            if works(one | two)
        ]

    def _hidden(self, *paths: str) -> tuple[str, dict[str, Any]]:
        """Return the words for the change that sets *paths* to False, and its fields."""
        # Without the digits, `settings=` refuses their other settings.
        others = sorted(
            path
            for path in self.given or ()
            if path.startswith("display.") and path != "display.shown" and "display.shown" in paths
        )
        text = f"set {word_list(paths)} to False"
        if others:
            text = f"leave out {word_list(others)} and {text}"
        # The look of the theme stays, because it has no effect without the digits.
        numbers = [path for path in others if path.endswith("_digits")]
        return text, dict.fromkeys(numbers) | dict.fromkeys(paths, False)

    def _said(self, path: str) -> str:
        """Return the argument that sets the field at *path*, or *path* if `settings=` sets it."""
        by_call = self.given is not None and path not in self.given
        return self.ARGUMENTS.get(path, path) if by_call else path

    def _shown_problems(
        self, tag: Tag, ways: Sequence[str], *, rounded: bool = True
    ) -> Iterator[Flaw]:
        """Yield why C-more would show wrong numbers. *ways* are the changes that prevent it.

        The short line of a flaw says what the object shows. A flaw has none if nobody knows that.

        Without *rounded*, leave out that C-more would round the numbers next to the divisions.
        """
        found: list[Flaw] = []
        # `extra` can have a setting that `completed` calculates.
        obj = replace(self, extra=()).completed(tag.data_type)
        ticks, digits = obj._shows_tick_numbers(), obj._shows_digits()
        places = {obj.divisions.decimals, obj.display.fractional_digits}
        whole = tag.data_type in WHOLE_NUMBERS
        given = self.display.fractional_digits or 0
        if (ticks or digits) and not whole and given > _MOST_DECIMALS:
            path = self._said("display.fractional_digits")
            yield Flaw(f"{path} is {given}. Pass at most {_MOST_DECIMALS}.")
            return
        # An object of an old project keeps both, so that it looks the same. The simulator of the EA9 editor 6.80
        # showed the digits with one of them and the scale with the other.
        if (ticks or digits) and not whole and len(places) > 1 and not self._keeps_look():
            yield Flaw(
                f"divisions.decimals is {obj.divisions.decimals}, and display.fractional_digits is "
                f"{obj.display.fractional_digits}. A CM5 panel can use the first one for both. Pass only one."
            )
            return
        if whole and ticks and not digits and self.display.fractional_digits:
            path = "display.fractional_digits"
            if self.micro:
                yield Flaw(
                    f"{self._said(path)} is {self.display.fractional_digits}. The tag "
                    f"{tag.tag_name!r} is of the type {tag.data_type}, and C-more Micro shows the scale "
                    "of such a tag without a point. Set divisions.tick_numbers to False. A "
                    "numeric_display can show the number with its decimals."
                )
                return
            text = (
                f"{self._said(path)} is {self.display.fractional_digits}, and display.shown is not "
                f"on. The tag {tag.tag_name!r} is of the type {tag.data_type}. Without the digits, "
                f"C-more shows its scale without a point. {_choices(*ways, 'show the digits')}"
            )
            found.append(_wrong(text, "shows its scale without a point"))
        if ticks:
            found.extend(obj._tick_problems(tag, ways, rounded=rounded))
        # For a Floating_PT_32 tag, both can complain about the same number of decimals.
        if digits and (whole or not found):
            chosen = self.display.total_digits is not None
            found.extend(obj._digit_problems(tag, ways, chosen=chosen))
        # A C-more Micro shows each number of a scale in full.
        yield from found or (obj._length_problems(tag, ways) if ticks and not self.micro else ())

    # Without a flag in the file, C-more shows the divisions with their numbers, and no digits.

    def _shows_tick_numbers(self) -> bool:
        return self.divisions.shown is not False and self.divisions.tick_numbers is not False

    def _shows_digits(self) -> bool:
        return bool(self.display.shown)

    def shows_number(self) -> bool:
        return self._shows_digits()

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        if self._shows_digits() or self.scaling.enabled:
            yield from super().tag_points()
        else:
            # Without the digits, the numbers next to the divisions have no point.
            yield "tag", 0 if self._shows_tick_numbers() else self.display.fractional_digits

    def _scaling_problems(self) -> Iterator[str]:
        scaling = self.scaling
        if not scaling.enabled:
            return
        for name in ("plc1", "plc2", "display1", "display2"):
            if getattr(scaling, name) is None:
                yield f"scaling.{name} is None. Pass a number, or turn off scaling.enabled."
        if scaling.plc1 is not None and scaling.plc1 == scaling.plc2:
            yield f"scaling.plc2 is {shown(scaling.plc2)}. It must differ from scaling.plc1."
        if scaling.display1 is not None and scaling.display1 == scaling.display2:
            yield (
                f"scaling.display2 is {shown(scaling.display2)}. It must differ from "
                "scaling.display1."
            )
        if self._shows_digits() or self._shows_tick_numbers():
            hide, _ = self._hidden("display.shown", "divisions.tick_numbers")
            yield (
                "scaling.enabled is True. pycmore does not check whether the scaled number fits into "
                "the digits and into the numbers next to the divisions. "
                f"{_choices(hide, 'scale the number in the PLC')}"
            )

    def _tick_problems(self, tag: Tag, ways: Sequence[str], *, rounded: bool) -> Iterator[Flaw]:
        """Yield why C-more would show a wrong number next to a division.

        Without *rounded*, leave out the rounded ones.
        """
        divisions = self.divisions
        low, high = self.limits() or (0, 100)
        major, decimals = divisions.major or 1, divisions.decimals or 0
        needed = _tick_places(low, high, major)
        parts = f"With {major} large divisions from {self.said_range()},"
        says = "shows rounded numbers next to its divisions"
        if tag.data_type in WHOLE_NUMBERS:
            if decimals:
                yield Flaw(
                    f"divisions.decimals is {decimals}. The tag {tag.tag_name!r} is of the type "
                    f"{tag.data_type}, which holds whole numbers. Leave out divisions.decimals."
                )
            elif needed != 0 and rounded:
                why = "need more decimals" if self.moved else "are not whole numbers"
                yield _wrong(
                    f"divisions.major is {major}. {parts} the numbers next to them {why}, and "
                    f"C-more rounds them for a tag of the type {tag.data_type}. Leave "
                    "out divisions.major, or set divisions.tick_numbers to False.",
                    says,
                )
        elif not rounded:
            return
        elif needed is None:
            yield _wrong(
                f"divisions.decimals can be at most {_MOST_DECIMALS}. {parts} the numbers next to "
                f"them need more. {_choices(*ways, 'pass a range with fewer digits')}"
                f"{in_build('limits')}",
                says,
            )
        elif decimals < needed:
            yield _wrong(
                f"{self._said('divisions.decimals')} is {decimals}. {parts} the numbers next to "
                f"them need {needed}. {_choices(*ways, 'pass a range with fewer digits')}{in_build('limits')}",
                says,
            )

    def _length_problems(self, tag: Tag, ways: Sequence[str]) -> Iterator[Flaw]:
        """Yield why C-more would not write a number next to a division in full."""
        low, high = self.limits() or (0, 100)
        total, decimals = self.display.total_digits or 0, self.divisions.decimals or 0
        if (length := _whole_digits(low, high) + decimals) > total:
            whole = tag.data_type in WHOLE_NUMBERS
            instead, there = "#" * total, f"as {'#' * total}"
            full = self.ea9 and (whole or not (self.exponents and self.EA9_EXPONENTS))
            if full and not self._keeps_look():
                return  # The simulator of the EA9 editor shows each number of the scale in full.
            if not whole and self.exponents:
                instead = "a number with an exponent, such as 1.00e+02,"
                there = "with an exponent"
            yield _wrong(
                f"display.total_digits is {total}. The numbers next to the divisions, from "
                f"{self.said_range()}, need {length} digits, and C-more shows {instead} "
                f"for a longer number. {_choices(*ways, 'pass a range with fewer digits')}"
                f"{in_build('limits')}",
                f"has numbers of {length} digits on its scale, and a CM5 panel shows them {there}",
                _LONG_SCALE,
            )

    def _digit_problems(self, tag: Tag, ways: Sequence[str], *, chosen: bool) -> Iterator[Flaw]:
        """Yield why the digits could show another number than the tag has.

        *chosen* is True if the object has a number of digits. They can be fewer than the tag can need, because
        the range says which numbers it has. So they must be enough for the range.
        """
        low, high = self.limits() or (0, 100)
        total, part = self.display.total_digits or 0, self._digit_places()
        most = TYPE_DIGITS[TagDataType(tag.data_type)]
        what = f"The tag {tag.tag_name!r} is of the type {tag.data_type}"
        digits = self._said("display.total_digits")
        decimals = self._said("display.fractional_digits")
        whole, needed = tag.data_type in WHOLE_NUMBERS, self._range_digits(tag)
        # On an old object, digits that the tag never needs change nothing.
        if total > most and not self._keeps_look():
            yield Flaw(
                f"{digits} is {total}. {what}, and its number has at most {most} digits. Leave out "
                f"{digits}."
            )
        elif whole and part > total:
            yield Flaw(f"{decimals} is {part}. It must be at most {digits}, which is {total}.")
        elif chosen and total < needed:
            if self._keeps_look():
                return  # `_few_digits` says what the operator sees.
            yield Flaw(
                f"{digits} is {total}. The numbers from {self.said_range()} need {needed} "
                f"digits. {_choices(*ways, 'pass a range with fewer digits')}{in_build('limits')}"
            )
        elif whole:
            return
        elif not chosen and not part and total <= _whole_digits(low, high):
            yield Flaw(
                f"{digits} is {total}. A number above the range, {shown(low)} to "
                f"{shown(high)}, can need more digits. {self._longer()} "
                f"{_choices(*ways, 'pass a smaller range')}{in_build('limits')}"
            )
        elif not chosen and total - part <= _whole_digits(low, high):
            yield Flaw(
                f"{digits} is {total}, with {part} after the point. A number above the "
                f"range, {shown(low)} to {shown(high)}, can need more digits before the point. "
                f"{self._longer()} {_choices(*ways, 'pass a range with fewer digits')}{in_build('limits')}"
            )
        elif Fraction(1, 10**part) > (_exact(high) - _exact(low)) / 10:
            yield _wrong(
                f"{decimals} is {part}. The digits then show less than 10 steps of "
                f"the range, {shown(low)} to {shown(high)}. "
                f"{_choices(*ways, 'pass a larger range')}{in_build('limits')}",
                f"shows its number with {part} decimals, and its range is {shown(low)} to {shown(high)}",
            )

    def _longer(self) -> str:
        """Return what the panel shows for a Floating_PT_32 number with too many digits."""
        if self.exponents:
            return _LONGER_DIGITS if self.ea9 and not self.EA9_EXPONENTS else _LONGER
        if self.ea9:
            return "An EA9 panel then leaves out the first digits, so 12345 can show as 2345."
        return f"C-more then shows {'#' * (self.display.total_digits or 4)}."

    # Without a value, the preview shows the number in the middle of the range.

    def value_at(self) -> float:
        """Return where the number is on the scale, from 0 to 1. A number outside the range is at its end."""
        value, (low, high) = self.value_number(), self.limits() or (0, 100)
        return 0.5 if value is None else min(1.0, max(0.0, (float(value) - low) / (high - low)))

    def draw_digits(self, canvas: Canvas, box: Box, back: int | None = None) -> None:
        """Draw the number in *box*, which gets a black border and the color *back* or that of the display.

        `_with_type` in `svg.py` ignores the size of the box.
        """
        display = self.display
        if back is None:
            back = WHITE if display.back_color is None else display.back_color
        canvas.out.append('<g class="digits">')
        if back != NO_FILL:
            canvas.out.append(rect_element(box, hex_color(back)))
        self.draw_number(canvas, box, self._digits_text())
        canvas.out.extend((stroke_element(box, "#000000"), "</g>"))

    def draw_number(self, canvas: Canvas, box: Box, text: str) -> None:
        """Draw the number *text* in the middle of *box*, without its border."""
        display = self.display
        add_text(canvas, Lines((text,), display.font or DEFAULT_FONT), box, display.text_color or 0)

    def _digits_text(self) -> str:
        """Return the number of the digits, with the zeros or spaces of those that it does not use."""
        display = self.display
        low, high = self.limits() or (0, 100)
        places = self._digit_places()
        tag = self.known_tags.get(self.tag or "")
        text = self.value_text(tag, display.total_digits, places, display.justify, **self._zeros())
        if text is not None:
            return text
        middle = low + (high - low) / 2
        if self._looks_whole():
            middle = int(middle) / 10**places
        text = f"{middle:.{places}f}"
        length = (display.total_digits or 0) + (1 if places else 0)
        if display.justify == Justify.LEADING_ZEROS:
            return text.zfill(length)
        if display.justify == Justify.TRAILING_SPACES:
            return text.ljust(length)
        return text.rjust(length)

    def _zeros(self) -> dict[str, Any]:
        """Return the arguments `rounds` and `minus_zero` of `number_text`, as measured in the simulators."""
        return {}

    def _looks_whole(self) -> bool:
        """Return True if the preview takes the tag for one that holds whole numbers.

        If the call did not know the data type of the tag, a number with a point is one of a
        Floating_PT_32 tag.
        """
        display = self.display
        if (data_type := self._known_type()) is not None:
            return data_type in WHOLE_NUMBERS
        return (
            all(limit == int(limit) for limit in self.limits() or ())
            and display.total_digits != TYPE_DIGITS[TagDataType.FLOATING_PT_32]
            and self.divisions.decimals is None
            and not display.fractional_digits
        )

    def _known_type(self) -> str | None:
        """Return the data type of the tag, or None if the call did not know it."""
        tag = self.known_tags.get(self.tag or "")
        return tag.data_type if tag is not None and tag.data_type in TYPE_DIGITS else None

    def guess(self) -> str | None:
        notes = [note] if (note := super().guess()) else []
        point = self.display.fractional_digits and self.from_call is None
        if self._shows_digits() and point and not self._known_type():
            notes.append(
                "The numbers are those of a Floating_PT_32 tag. For a tag that holds whole numbers, "
                "C-more puts the point into the number of the PLC."
            )
        if self._numbers_reach_outside():
            notes.append(
                "The numbers next to the divisions reach outside the object. In the one case that "
                "was tried, C-more moved the last number inside."
            )
        return " ".join(notes) or None

    def _numbers_reach_outside(self) -> bool:
        """Return True if the first or the last number does not fit the width of the object."""
        obj = self.completed(self._known_type())
        track = obj.straight(obj._inside(Canvas(micro=self.micro), self.rect, self.MICRO_REST))
        if track is None or not track.lying:
            return False
        return any(
            number.x - number.width / 2 < self.rect.x
            or number.x + number.width / 2 > self.rect.right
            for number in track.numbers
        )

    def straight(self, box: Box) -> Track | None:
        """Return the track of a completed object in *box*, or None if its scale is an arc."""
        return None

    def room(self, box: Box, widest: Widest | None) -> Sequence[Room]:
        """Return what a completed object leaves in *box* for each part with a least size.

        *widest* is the widest number of its digits, or None if it shows none.
        """
        raise NotImplementedError

    def widest(self, data_type: str | None) -> Widest | None:
        """Return the widest number that the digits have to show, or None if they are hidden.

        If *data_type* is None, that is the widest number of the type with the fewest digits that
        the range fits.
        """
        if not self._shows_digits():
            return None
        display, (low, _) = self.display, self.limits() or (0, 100)
        total = display.total_digits
        if data_type is not None:
            signed, total = data_type in SIGNED, total or TYPE_DIGITS[TagDataType(data_type)]
        else:
            signed = low < 0
            fitting = []
            for each, most in TYPE_DIGITS.items():
                obj, wrong = self.in_tag(Tag("", each))
                if not wrong and not [*range_problems(obj.range, Tag("", each))]:
                    fitting.append(most)
            total = total or min(fitting or TYPE_DIGITS.values())
        places = min(total, self._digit_places())
        text = "-" * signed + "8" * (total - places) + ("." + "8" * places if places else "")
        lines = Lines((text,), display.font or DEFAULT_FONT)
        return Widest(text, lines.width(text)[0], self._digits_size(text), lines.size)

    def _rooms(
        self, width: int, height: int, data_type: str | None, rest: int | None = None
    ) -> list[Room]:
        """Return what is left for each part. *rest* is `Face.label_rest`."""
        inside = self._inside(Canvas(micro=self.micro), Rect(0, 0, width, height), rest)
        self = replace(self, extra=())
        if data_type is not None:
            obj = self.completed(data_type)
            return [*obj.room(inside, obj.widest(data_type))]
        # The data type of the tag is not known here. It decides how wide the numbers next to the
        # divisions are, so measure the object with each kind of number. The digits of a type can
        # need much more space than those of another one, so `problems` checks them again.
        kinds = (TagDataType.SIGNED_INT_16, TagDataType.FLOATING_PT_32)
        widest = self.widest(None)
        return [room for kind in kinds for room in self.completed(kind).room(inside, widest)]

    def grow_margin(self) -> int:
        return 0  # `_digits_size` is the box that C-more draws around the digits. It has 3 pixels on each side.

    @on_its_panel
    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        # If the layout does not know the data type of the tag, `problems` checks the size again.
        tag, problem = self.known_tag(project, "tag"), self.room_problem(rect, None, project.panel)
        if tag is None or tag.data_type not in TYPE_DIGITS:
            return problem
        why = "" if problem else f"Its tag {tag.tag_name!r} is of the type {tag.data_type}. "
        problem = self.in_tag(tag)[0].room_problem(rect, tag.data_type, project.panel)
        return why + problem if problem else None

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        """Return that a label that grows leaves too little height, or None.

        `size_problem` counts only the lines that the label has. EA1-PGM draws a thin scale, so this is no error.
        """
        if not self.label_grows():
            return None
        for room in self._rooms(rect.width, rect.height, None, self.MICRO_REST):
            if not room.fits(1):
                text = f"C-more gives its label more height than its lines need. {room.problem()}"
                short = f"the label of {NAME} takes more height than its lines need, and too little is left"
                return Flaw(text, kind="text", short=short, advice=("Give the label fewer lines.",))
        return None

    def room_problem(
        self, rect: Rect, data_type: str | None, panel: PanelSize = PANEL_7IN
    ) -> str | None:
        """Return why the scale and the digits do not fit in the size of *rect*, or None.

        *data_type* is that of its tag. If it is None, the numbers next to the divisions must fit
        for each type, and the digits only for the type with the fewest.
        """

        def missing(obj: Scale) -> list[Room]:
            rooms = obj._rooms(rect.width, rect.height, data_type)
            return [room for room in rooms if not (room.fits(0) and room.fits(1))]

        def enough(obj: Scale) -> bool:
            """Return True if *obj* fits, and `write_ea9` finds nothing else wrong with it."""
            if missing(obj) or (obj.moved and not obj.display.fractional_digits):
                return False
            return data_type is None or not [*obj._shown_problems(Tag("", data_type), ())]

        if not (found := missing(self)):
            return None
        # The width does not depend on the height, so find the least of each alone.
        width, height = self._least(0, data_type), self._least(1, data_type)
        width, height = max(rect.width, width), max(rect.height, height)
        ways = self._ways_smaller(enough)
        # A size that is larger than the panel helps only if nothing else does.
        on_panel = width <= panel.width and height <= panel.height
        if not ways and not on_panel:
            ways = self._ways_larger()
        if on_panel or (not ways and max(width, height) < _HIGHEST):
            ways.insert(0, f"make it at least {width} x {height} pixels")
        same = [room for room in found if room.part == found[0].part]
        problem = max(same, key=lambda room: max(room.least)).problem()
        return f"{problem} {_choices(*ways)[:-1]}{self.or_thinner_frame()}." if ways else problem

    def _least(self, side: int, data_type: str | None) -> int:
        """Return the least width (*side* 0) or height (*side* 1), or `_HIGHEST` if none is enough."""
        sizes = range(1, _HIGHEST)
        return bisect_left(sizes, True, key=lambda size: self._fits(side, size, data_type)) + 1

    def _fits(self, side: int, size: int, data_type: str | None) -> bool:
        """Return True if the width (*side* 0) or the height (*side* 1) *size* is enough."""
        both = (_HIGHEST, size) if side else (size, _HIGHEST)
        return all(room.fits(side) for room in self._rooms(*both, data_type))

    @on_its_panel
    def standard_width(self, width: int, project: ProjectContents) -> int:
        # With a width of 1, the layout asks for the least one. That takes long to find for a scale, and
        # `room_problem` names it if the object gets too little.
        if width == 1:
            return width
        needed = max(self._standard(0, width, project), self._ea9_width(project))
        # For an object wider than the panel, the advice of `room_problem` helps more.
        if needed > project.panel.width:
            return width
        # If only an exponent needs more than the panel has, `number_warnings` names it.
        wider = max(needed, self._exponent_width(project))
        return wider if wider <= project.panel.width else needed

    @on_its_panel
    def ways_narrower(self, width: int, project: ProjectContents, fits: int) -> list[str]:
        tag = self.known_tag(project, "tag")
        if tag is None and self._fits(0, fits, TagDataType.SIGNED_INT_16):
            return ["pass Panel(tags=...) or the Tag, if its type has short numbers"]
        ways = self._ways_smaller(lambda obj: obj._works_at(fits, project))
        if self._exponents(project):
            for fewer in range(self._places(project) - 1, -1, -1):
                if self._with_places(fewer)._works_at(fits, project):
                    return [f"pass decimals={fewer}", *ways]
        return ways

    @on_its_panel
    def standard_height(self, height: int, project: ProjectContents) -> int:
        more = self._ea9_more_height(project)
        return self._standard(1, super().standard_height(height, project) - more, project) + more

    @on_its_panel
    def _standard(self, side: int, size: int, project: ProjectContents) -> int:
        """Return the width (*side* 0) or the height (*side* 1) *size*, or a larger one if that is too small."""
        # A number of 32 bits needs more room than a shorter one. With only the name of the tag, the number can
        # be the longest one.
        tag = self.known_tag(project, "tag")
        data_type = TagDataType.SIGNED_INT_32 if tag is None else tag.data_type
        if self._fits(side, size, data_type):
            return size
        needed = self._least(side, data_type)
        return needed if needed < _HIGHEST else size

    def _ways_larger(self) -> list[str]:
        """Return a change of settings that helps only together with a larger size."""
        return []

    def _ways_smaller(self, works: Callable[[Scale], bool]) -> list[str]:
        """Return the changes of settings that make the object fit its size.

        *works* returns True if the changed object fits and shows the right numbers.
        """
        hidden = ("display.shown", "divisions.tick_numbers")
        changes = [self._hidden(*paths) for paths in ((hidden[0],), (hidden[1],), hidden)]
        ways = [text for text, fields in changes if works(with_fields(self, fields))]
        # The last way is both changes together. It is of use only if neither is enough.
        ways = ways[:-1] or ways
        major, (low, high) = self.completed(None).divisions.major or 1, self.limits() or (0, 100)
        whole = low == int(low) and high == int(high)
        for fewer in range(major - 1, 0, -1):
            places = _tick_places(low, high, fewer)
            if places is None or (whole and places):
                continue
            if works(with_fields(self, {"divisions.major": fewer})):
                return [f"set divisions.major to {fewer}", *ways]
        return ways

    def ticks(self) -> Iterator[tuple[float, str | None]]:
        """Yield where each division is, from 0 to 1, and the number of a large one or None."""
        low, high = self.limits() or (0, 100)
        major, minor = self.divisions.major or 1, max(1, self.divisions.minor or 1)
        places = self.divisions.decimals or 0
        if self._shows_digits() and self._looks_whole():
            # C-more puts the point of the digits into these numbers too.
            places = self.display.fractional_digits or 0
            low, high = low / 10**places, high / 10**places
        # Without exponents, a CM5 shows `#` for a number of a Floating_PT_32 tag that is too long. An EA9 panel shows
        # it in full.
        total = self.display.total_digits
        hides = not (self.exponents or self.micro or self.ea9 or self._looks_whole())
        for n in range(major * minor + 1):
            at = n / (major * minor)
            number = f"{low + at * (high - low):.{places}f}" if n % minor == 0 else None
            if number and hides and total and sum(map(str.isdigit, number)) > total:
                number = "#" * total
            yield at, number

    def _inside(self, canvas: Canvas, rect: Rect, rest: int | None = None) -> Box:
        """Draw the label, the frame and the background. Return the box for the scale.

        *rest* is `Face.label_rest`.
        """
        back = LIGHT_GRAY if self.back_color is None else self.back_color
        style = ValueStyle(back_color=None if back == NO_FILL else back)
        nothing = Lines((), DEFAULT_FONT)
        face = Face(nothing, style, empty=None, sunken=self.SUNKEN, label_rest=rest)
        box = draw_control(canvas, rect, self.shown_frame(), self.shown_label(), face)
        if self.micro:
            # Around a bar with a label, C-more Micro draws a line. A gauge has its frame.
            bare = self.shown_frame() == Frame.NONE and self.shown_label() is not None
            return box.inset(1, 2, 1, 1) if bare else box
        return box.inset(4, 4, 4, 4)

    def draw(self, canvas: Canvas, state: str) -> None:
        self = self if self.micro == canvas.micro else replace(self, micro=canvas.micro)
        obj = replace(self, extra=()).completed(self._known_type())
        obj.draw_inside(canvas, self._inside(canvas, self.rect, self.MICRO_REST))

    def draw_inside(self, canvas: Canvas, box: Box) -> None:
        """Draw the scale of a completed object in *box*."""
        raise NotImplementedError

    def _digits_size(self, text: str) -> tuple[int, int]:
        """Return the size of the box that C-more draws around the digits *text*."""
        lines = Lines((text,), self.display.font or DEFAULT_FONT)
        return int(lines.width(text)[0]) + 6, lines.line_height + 7

    def digits_box(self, box: Box, bottom: int) -> Box:
        """Return the box of the digits in the middle of *box*, with its lower edge at *bottom*."""
        width, height = self._digits_size(self._digits_text())
        return Box(box.x + (box.width - width) // 2, bottom - height, width, height)

    def tick_number(self, text: str, x: float, y: float) -> TickNumber:
        """Return the number *text* next to a division, with its center at (*x*, *y*)."""
        lines = Lines((text,), self.tick_font())
        return TickNumber(text, x, y, lines.width(text)[0], lines.line_height)

    def widest_number(self, *, sign: bool = True) -> int:
        """Return the width of the widest number next to a division, or 0 if they are hidden.

        Without *sign*, a minus sign does not count.
        """
        if not self._shows_tick_numbers():
            return 0
        lines = Lines(("",), self.tick_font())
        # A C-more Micro leaves no space beside the number.
        free = 0 if self.micro else 2
        texts = [text if sign else text.lstrip("-") for _, text in self.ticks() if text]
        return max(int(lines.width(text)[0]) + free for text in texts)

    def track(self, box: Box, *, lying: bool, forward: bool, slider: bool = False) -> Track:
        """Return where the parts of a slider or of a straight bar are in *box*.

        With *forward*, the number goes up to the right or down, and otherwise to the left or up.
        The sizes are those of pictures of C-more. The track of a slider is always 20 pixels thick.
        It is in the middle of the free space, together with the divisions.
        """
        divisions, digits, whole = self.divisions, None, (box.width, box.height)
        if self._shows_digits():
            digits = self.digits_box(box, box.bottom)
            box = box.inset(0, 0, 0, digits.height)
        line_height = Lines(("",), self.tick_font()).line_height
        widest, gap = self.widest_number(), 7 if slider else 3
        mark = _MARK
        if self.micro:
            mark, gap = _MICRO_MARK, 0
        space = 0 if divisions.shown is False else mark + gap
        if widest:
            space += line_height if lying else widest
        across = box.height if lying else box.width
        # The handle of a slider is 3 pixels wider than the track on each side.
        over = 3 if slider else 0
        free = max(0, across - space - over)
        thick = min(SLIDER_TRACK, free) if slider else free
        first = divisions.position != DivisionPosition.RIGHT_BOTTOM
        start = (free - thick) // 2 + (space if first else over)
        after = max(0, across - start - thick)
        ends = 24 if lying and not slider else 8
        if widest and not lying:
            # Half of the first and of the last number stands beyond the end of the track.
            ends = max(ends, math.ceil(line_height / 2))
        if self.micro:
            ends = 0 if divisions.shown is False else mark
            if widest:
                # In the pictures, a minus sign did not make the ends longer.
                ends = math.ceil((self.widest_number(sign=False) if lying else line_height) / 2)
        bar = box.inset(ends, start, ends, after) if lying else box.inset(start, ends, after, ends)

        def beside(at: float, reach: float, size: int) -> tuple[float, float]:
            """Return the point *reach* pixels beside the track, at *at* of its length *size*."""
            along = (at if forward else 1 - at) * max(0, size - 1)
            if lying:
                return bar.x + along, bar.y - reach if first else bar.bottom + reach
            return bar.x - reach if first else bar.right + reach, bar.y + along

        ticks = [] if divisions.shown is False else [*self.ticks()]

        def numbers(size: int) -> tuple[TickNumber, ...]:
            reach = gap + mark + (line_height if lying else widest) / 2
            return tuple(
                self.tick_number(text, *beside(at, reach, size))
                for at, text in ticks
                if text is not None and self._shows_tick_numbers()
            )

        marks = []
        for at, text in ticks:
            length = mark // 2 if text is None else mark
            # The mark starts at the point that is nearest to the left or the top.
            x, y = beside(at, gap + length if first else gap, bar.width if lying else bar.height)
            marks.append(Box(round(x), round(y), *((1, length) if lying else (length, 1))))
        size = bar.width if lying else bar.height
        return Track(bar, lying, digits, tuple(marks), numbers(size), whole, numbers)

    def draw_track(self, canvas: Canvas, track: Track, color: int) -> None:
        """Draw the digits, the divisions and the bar of *track*, which gets *color*."""
        if track.digits is not None:
            self.draw_digits(canvas, track.digits)
        canvas.out.append(rect_element(track.bar, hex_color(color)))
        canvas.out.append(stroke_element(track.bar, "#808080"))
        self.draw_numbers(canvas, track.numbers)
        for mark in track.marks:
            canvas.out.append(rect_element(mark, hex_color(self.divisions.color or 0)))

    def draw_numbers(self, canvas: Canvas, numbers: Sequence[TickNumber]) -> None:
        """Draw the numbers next to the divisions."""
        font = self.tick_font()
        for number in numbers:
            add_text(canvas, Lines((number.text,), font), number.box, self.divisions.color or 0)
