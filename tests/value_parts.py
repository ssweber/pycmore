"""The objects of `value_matrix` that show or compare a number without writing it as a text.

Each class here has the functions of `value_matrix.Cell`: `add` calls the function of `pycmore.screens`, and `fault`
says what is wrong on a picture of the simulator while the tags hold the numbers of a load.
"""

from __future__ import annotations

import math
import operator
import re
import warnings
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from functools import cache
from itertools import count
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, ClassVar, NamedTuple

from cmore_simulator import Picture

from pycmore import screens as sc
from pycmore.ea9._devices import ProjectDevices
from pycmore.ea9._draw import Canvas
from pycmore.ea9._number_formats import is_bcd_code
from pycmore.ea9._object import ProjectContents, StyledObject, with_fields
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._rect import Rect
from pycmore.ea9.objects import Screen as Built
from pycmore.tags import Tag, TagDataType

from . import value_matrix as vm
from .test_ea9_images import png

T = TagDataType

# ---------------------------------------------------------------- conditions

COMPARISONS: dict[str, Callable[[Any, Any], bool]] = {
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
}
COMPARED: dict[TagDataType, tuple[int, ...]] = {
    # Both ends of the type, a number of one digit, and one that another type would read as another number.
    T.SIGNED_INT_16: (-32768, 32767, -1, 255),
    T.SIGNED_INT_32: (-(2**31), 2**31 - 1, -1, 16_777_217),
    T.UNSIGNED_INT_16: (65_535, 32_768, 1, 255),
    T.UNSIGNED_INT_32: (2**32 - 1, 2**31, 1, 16_777_217),
    T.BCD_INT_16: (9999, 1, 10, 60),
    T.BCD_INT_32: (99_999_999, 12_345_678, 10, 60),
}
"""The numbers in a condition with a tag of each type."""


@dataclass(frozen=True)
class Condition:
    """A box that shows while the number of its tag is as *comparison* and *number* say."""

    data_type: TagDataType
    comparison: str
    number: int
    size: tuple[int, int] = (18, 18)
    function: ClassVar[str] = "box"

    @property
    def name(self) -> str:
        return f"{vm.short(self.data_type)} {self.comparison} {self.number}"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        visible = sc.when(vm.short(self.data_type), self.comparison, self.number)
        sc.box(name=self.name, role="danger", visible=visible, at=(*at, *self.size))

    def fault(self, look: vm.Look, load: int) -> str | None:
        rect, picture = look.obj.rect, look.picture
        seen = picture.at(rect.x + 9, rect.y + 9) != picture.at(1, 1)
        value = vm.VALUES[self.data_type][load]
        if seen == COMPARISONS[self.comparison](value, self.number):
            return None
        return f"{value} -> {'shown' if seen else 'hidden'}"


def conditions() -> Iterator[Condition]:
    for data_type, numbers in COMPARED.items():
        for number in numbers:
            for comparison, holds in COMPARISONS.items():
                # pycmore refuses a comparison that is true, or false, for every number of the type.
                if len({holds(end, number) for end in (*vm.WHOLE_NUMBERS[data_type], number)}) > 1:
                    yield Condition(data_type, comparison, number)


# ---------------------------------------------------------------- states


_CODE = re.compile(
    r"C-more compares the BCD code\. .* it shows (?:the state (\d+)|nothing) for (\d+)\."
)


@dataclass(frozen=True)
class States:
    """A `text_display` that shows a text for some numbers. Each text is the number that it stands for."""

    data_type: TagDataType
    loads: tuple[int, ...]
    size: tuple[int, int] = (150, 34)
    function: ClassVar[str] = "text_display"

    @property
    def name(self) -> str:
        return f"states {vm.short(self.data_type)} {self.loads[0]}"

    @property
    def numbers(self) -> list[int]:
        return [int(vm.VALUES[self.data_type][load]) for load in self.loads]

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        sc.text_display(
            "",
            tag=vm.short(self.data_type),
            states={number: str(number) for number in self.numbers},
            name=self.name,
            at=(*at, *self.size),
            style=sc.Style(frame="simple", font=vm.FONTS[program]),
        )

    def fault(self, look: vm.Look, load: int) -> str | None:
        value = int(vm.VALUES[self.data_type][load])
        wanted = self.shown(value, vm.said(self, look.program), look.program)
        seen = look.reader.read(look.picture, vm.inside(look.obj, look.program))
        return None if seen == wanted else f"{value} -> {seen!r}, not {wanted!r}"

    def shown(self, value: int, warnings: Sequence[str], program: str) -> str:
        """Return the text for *value*. If one of the *warnings* says so, C-more compares its BCD code.

        C-more 9.03 does it the other way round. It reads the bits of each state as BCD digits, and a digit can be more
        than 9 there. So the state 10 shows for 10, as `bcd_state` says too.
        """
        for text in warnings:
            assert (found := _CODE.search(text)), text
            state, number = found.groups()
            # What the warning says about one number must follow from the same rule.
            assert self._state(int(number, 16)) == (state or ""), text
            if program == vm.CM5 and value in self.numbers and value < 16:
                return str(value)
            value = int(str(value), 16)
        return self._state(value)

    def _state(self, number: int) -> str:
        return str(number) if number in self.numbers else ""


@dataclass(frozen=True)
class Pictures(States):
    """A `picture` with a file of one color for some numbers."""

    size: tuple[int, int] = (40, 40)
    function: ClassVar[str] = "picture"

    @property
    def name(self) -> str:
        return f"pictures {vm.short(self.data_type)} {self.loads[0]}"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        files = dict(zip(self.numbers, paints(), strict=False))
        sc.picture(tag=vm.short(self.data_type), states=files, name=self.name, at=(*at, *self.size))

    def fault(self, look: vm.Look, load: int) -> str | None:
        value, rect = int(vm.VALUES[self.data_type][load]), look.obj.rect
        seen = look.picture.at(rect.x + 20, rect.y + 20)
        near = [
            n for n, paint in zip(self.numbers, PAINTS, strict=False) if math.dist(paint, seen) < 20
        ]
        shown = str(near[0]) if near else ""
        wanted = self.shown(value, vm.said(self, look.program), look.program)
        return None if shown == wanted else f"{value} -> {shown!r}, not {wanted!r}"


PAINTS = tuple((40 * n, 240 - 40 * n, 120) for n in range(6))
"""The colors of the pictures. No screen has them."""


@cache
def _folder() -> TemporaryDirectory[str]:
    """Return the folder for `paints`. Python deletes it at the end."""
    return TemporaryDirectory(prefix="pycmore-paints-")


@cache
def paints() -> tuple[Path, ...]:
    """Return a picture file for each of `PAINTS`."""
    found = []
    for n, paint in enumerate(PAINTS):
        found.append(Path(_folder().name) / f"{n}.png")
        found[-1].write_bytes(png(40, 40, 8, 2, (b"\0" + bytes(paint) * 40) * 40))
    return tuple(found)


def states() -> Iterator[States]:
    for data_type in COMPARED:
        # Each number is a state of one object and no state of the other.
        yield States(data_type, (0, 1, 3, 5, 7, 9))
        yield States(data_type, (2, 4, 6, 8, 10, 11))


def pictures(program: str) -> Iterator[Pictures]:
    for each in states():
        # pycmore refuses a picture for any other number.
        numbers = {n: number for n, number in zip(each.loads, each.numbers, strict=True)}
        loads = [n for n, number in numbers.items() if 0 <= number < 2**31]
        if program == vm.MICRO and each.data_type in (T.BCD_INT_16, T.BCD_INT_32):
            # With another number, EA1-PGM does not start the simulator. pycmore warns about it.
            loads = [n for n in loads if is_bcd_code(numbers[n])]
        yield Pictures(each.data_type, tuple(loads))


# ---------------------------------------------------------------- bits


@dataclass(frozen=True)
class Shape:
    """A `box`, a `circle` or a `line` whose color follows a bit."""

    function: str
    data_type: TagDataType = T.DISCRETE
    size: tuple[int, int] = (40, 40)

    @property
    def name(self) -> str:
        return f"{self.function} of a bit"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        # A line needs its own height. With that of the others, it goes from corner to corner.
        size = (40, 1) if self.function == "line" else self.size
        getattr(sc, self.function)(tag=vm.BIT, role="danger", name=self.name, at=(*at, *size))

    def fault(self, look: vm.Look, load: int) -> str | None:
        rect, obj = look.obj.rect, look.obj
        seen = look.picture.at(rect.x + rect.width // 2, rect.y + rect.height // 2)
        on, off = (look.color(getattr(obj, name)) for name in ("on_color", "off_color"))
        assert on != off
        return None if seen == (on if load % 2 else off) else f"{load % 2} -> {seen}"


def shapes() -> Iterator[Shape]:
    yield from map(Shape, ("box", "circle", "line"))


# ---------------------------------------------------------------- dials

FILLED, TRACK, BACK, NEEDLE = 21, 80, 14, 20
"""Colors that no other object of a screen has."""


def ends_of(data_type: TagDataType) -> tuple[float, float]:
    """Return the ends of the range of a scale whose tag is of *data_type*."""
    # `limits=` of a Floating_PT_32 tag can have at most 7 digits, together with those after the point.
    return vm.WHOLE_NUMBERS.get(data_type, (-999_999, 999_999))


@dataclass(frozen=True)
class Dial:
    """A `bar`, a `gauge` or a `slider` whose range is that of the type of its tag."""

    function: str
    data_type: TagDataType
    size: tuple[int, int]
    settings: Mapping[str, Any] = field(default_factory=dict)
    #: The direction of a bar, or None for that of a call without `look=`, which is to the right.
    look: str | None = None
    #: The two ends of the scale, or None for those of the type.
    limits: tuple[float, float] | None = None

    @property
    def name(self) -> str:
        return " ".join(filter(None, (self.function, vm.short(self.data_type), self.look)))

    def ends(self) -> tuple[float, float]:
        return self.limits or ends_of(self.data_type)

    def part(self, load: int) -> float:
        """Return which part of the range is below the number of *load*. A larger number stays at the end."""
        return self.part_of(vm.VALUES[self.data_type][load])

    def part_of(self, number: float) -> float:
        """Return which part of the range is below *number*."""
        low, high = map(Fraction, self.ends())
        value = vm.stored(number, self.data_type)
        return float((min(max(value, low), high) - low) / (high - low))

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        function: Callable[..., None] = getattr(sc, self.function)
        # A bar and a gauge on a C-more Micro have no digits.
        shown = {} if program == vm.MICRO else {"display.font": vm.FONTS[program]}
        function(
            "",
            tag=vm.short(self.data_type),
            limits=self.ends(),
            name=self.name,
            at=(*at, *self.size),
            **({"look": self.look} if self.look else {}),
            settings={
                "divisions.tick_numbers": False,
                "back_color": BACK,
                **shown,
                **self.settings,
            },
        )

    def seen(self, look: vm.Look) -> float:
        """Return which part of the range the picture shows."""
        ways = {"bar": self._filled, "gauge": self._needle, "slider": self._handle}
        return ways[self.function](look)

    def fault(self, look: vm.Look, load: int) -> str | None:
        seen, wanted, value = self.seen(look), self.part(load), vm.VALUES[self.data_type][load]
        if abs(seen - wanted) > 0.03:
            return f"{value} -> {seen:.0%}, not {wanted:.0%}"
        if look.program == vm.MICRO:
            return None
        assert not (said := vm.said(self, look.program)), said
        digits = look.reader.read(look.picture, framed(look.picture, look.obj.rect))
        meant = vm.Meant(
            vm.stored(value, self.data_type),
            self.data_type,
            look.program,
            # In C-more 9.03, a slider shows 0 for 0.125, and a bar shows 1e-01.
            rounds=self.function == "slider" and look.program == vm.CM5,
        )
        return None if meant.right(digits) else f"{value} -> {digits!r}"

    def _filled(self, look: vm.Look) -> float:
        rect, picture = look.obj.rect, look.picture
        lines: Iterable[Sequence[tuple[int, ...]]] = [
            [picture.at(x, y) for x in range(rect.x, rect.right)]
            for y in range(rect.y, rect.bottom)
        ]
        if self.look in ("up", "down"):
            lines = [*zip(*lines, strict=True)]
        colors = look.color(FILLED), look.color(TRACK)
        # The line in the middle of the bar has the most points in the two colors.
        best = max(lines, key=lambda line: sum(point in colors for point in line))
        lit = [point == colors[0] for point in best if point in colors]
        if self.look in ("up", "left"):
            lit.reverse()
        # The test accepts an error of 3 %, so a point must be less than that.
        assert len(lit) > 40, self.name
        assert sorted(lit, reverse=True) == lit, f"{self.name} is not filled from its start"
        return sum(lit) / len(lit)

    def _handle(self, look: vm.Look) -> float:
        left, right, handle, _ = self.track(look)
        part = (handle - left) / (right - left - 1)
        return 1 - part if self.look == "up" else part

    def track(self, look: vm.Look) -> tuple[int, int, float, int]:
        """Return the two ends of the track of a slider, the middle of its handle, and the middle of its other side.

        If the slider is upright, the first three are rows.
        """
        rect, picture = look.obj.rect, look.picture
        if self.look == "up":
            rect, picture = Rect(rect.y, rect.x, rect.height, rect.width), Turned(picture)
        lines = dark_lines(picture, rect)
        # The line of the scale is as long as the track, and the middle of the handle goes from end to end.
        left, right, _ = max(lines, key=lambda line: line[1] - line[0])
        track = look.color(TRACK)

        def row(y: int) -> list[tuple[int, ...]]:
            return [picture.at(x, y) for x in range(rect.x, rect.right)]

        y = max(range(rect.y, rect.bottom), key=lambda y: row(y).count(track))
        # The handle is dark gray. A line around the track, which the EA9 editor draws, is black.
        gray = [rect.x + n for n, point in enumerate(row(y)) if 100 <= sum(point) < 330]
        # It has a light line in its middle. The edge of the digits below an upright slider can be gray too.
        groups: list[list[int]] = [[]]
        for x in gray:
            if groups[-1] and x - groups[-1][-1] > 4:
                groups.append([])
            groups[-1].append(x)
        handle = max(groups, key=len)
        assert len(handle) > 4, self.name
        return left, right, (handle[0] + handle[-1]) / 2, y

    def dial(self, look: vm.Look) -> Any:
        """Return the arc of a gauge, as the preview of pycmore draws it."""
        tag = Tag(vm.short(self.data_type), self.data_type)
        micro = look.program == vm.MICRO
        obj: Any = look.obj
        obj = obj.fitted(ProjectContents({tag.tag_name: tag}, None, micro))
        return obj._arc(obj._inside(Canvas(micro=micro), obj.rect))

    def _needle(self, look: vm.Look) -> float:
        rect, picture, dial = look.obj.rect, look.picture, self.dial(look)

        def red(x: int, y: int) -> bool:
            r, g, b = picture.at(x, y)
            return r - max(g, b) > 60

        # The digits can cover the middle of the needle. Its tip is thin, so its points can be only partly red.
        points = [
            (x, y)
            for y in range(rect.y, rect.bottom)
            for x in range(rect.x, rect.right)
            if red(x, y) and math.dist((x, y), (dial.x, dial.y)) > dial.radius * 0.4
        ]
        assert points, self.name
        mx, my = (sum(values) / len(points) for values in zip(*points, strict=True))
        across = sum((x - mx) ** 2 - (y - my) ** 2 for x, y in points)
        turn = math.atan2(2 * sum((x - mx) * (y - my) for x, y in points), across) / 2
        if math.cos(turn) * (mx - dial.x) + math.sin(turn) * (my - dial.y) < 0:
            turn += math.pi

        def away(part: float) -> float:
            x, y = dial.point(part, dial.radius)
            return abs(math.remainder(math.atan2(y - dial.y, x - dial.x) - turn, math.tau))

        return min((n / 100 for n in range(101)), key=away)


class Turned(Picture):
    """A picture whose columns are the rows of another one."""

    def __init__(self, picture: Picture) -> None:
        self._picture = picture

    def at(self, x: int, y: int) -> Any:
        return self._picture.at(y, x)


def dark_lines(picture: Picture, rect: Rect) -> list[tuple[int, int, int]]:
    """Return the start, the end and the height of each dark line in *rect* from the left to the right."""
    lines: list[tuple[int, int, int]] = []
    for y in range(rect.y + 2, rect.bottom):
        run = 0
        for x in range(rect.x + 2, rect.right - 1):
            if sum(picture.at(x, y)) < 100:
                run += 1
                continue
            if run > 9:
                lines.append((x - run, x, y))
            run = 0
    return lines


def framed(picture: Picture, rect: Rect) -> Rect:
    """Return the inside of the box with the digits in *rect*. It has a dark line at its top and on both sides.

    C-more 9.03 makes the box wider for a number with an exponent. In a narrow bar, its sides are then outside the
    object, and its top and its bottom go from one edge of the object to the other.
    """

    def sides(left: int, right: int, top: int) -> int:
        """Return how far down there is a dark line both at *left* and at *right*."""
        y = top
        while y < rect.bottom and all(sum(picture.at(x, y)) < 100 for x in (left, right - 1)):
            y += 1
        return y - top

    # No line below the box counts. In the EA9 editor, it can be a pixel below the object, and an old one can stay.
    boxes = [
        Rect(left + 1, top + 1, right - left - 2, high - 2)
        for left, right, top in dark_lines(picture, rect)
        # The center of the needle of a gauge is a dark disc, so its inside is dark too.
        if sum(picture.at(left + 2, top + 2)) >= 100
        if 10 < (high := sides(left, right, top)) < 32
    ]
    if not boxes:
        inside = range(rect.x + 2, rect.right - 2)
        across = [
            y
            for y in range(rect.y + 2, rect.bottom)
            if all(sum(picture.at(x, y)) < 100 for x in inside)
        ]
        if len(across) == 2 and 10 < across[1] - across[0] < 32:
            boxes = [Rect(rect.x, across[0] + 1, rect.width, across[1] - across[0] - 1)]
    assert boxes, f"no box in {rect}"
    # The track of a slider and the filled part of an upright bar have such lines too, and are above the digits.
    return max(boxes, key=lambda box: box.y)


def bars(program: str) -> Iterator[Dial]:
    colors = {"bar_color": FILLED, "track_color": TRACK}
    yield from (Dial("bar", t, (236, 78), settings=colors) for t in vm.TYPES)
    # The longest number and one with an exponent, in each direction. An EA9 panel shows no digits in a bar that is too
    # narrow, so these have the least width without a warning.
    for look in ("right", "left", "up", "down"):
        for data_type in (T.SIGNED_INT_32, T.FLOATING_PT_32):
            size = (60, 150 if look in ("up", "down") else 78)
            yield narrowest(Dial("bar", data_type, size, settings=colors, look=look), program)


@dataclass(frozen=True)
class Ring:
    """A `bar` that is a ring with digits, and whose range is smaller than that of the type of its tag."""

    data_type: TagDataType
    look: str
    size: tuple[int, int] = (150, 150)
    limits: tuple[int, int] = (-20, 100)
    decimals: int = 1
    #: How far the digits are at least from each side.
    beside: int = 40
    function: ClassVar[str] = "bar"

    @property
    def name(self) -> str:
        return f"ring {vm.short(self.data_type)} {self.look} {self.decimals}"

    @property
    def places(self) -> int:
        return 0 if self.data_type in vm.WHOLE_NUMBERS else self.decimals

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        look: Any = self.look
        sc.bar(
            "",
            tag=vm.short(self.data_type),
            limits=self.limits,
            decimals=self.places or None,
            look=look,
            name=self.name,
            at=(*at, *self.size),
            settings={"divisions.tick_numbers": False, "display.font": vm.FONTS[program]},
        )

    def fault(self, look: vm.Look, load: int) -> str | None:
        assert not (said := vm.said(self, look.program)), said
        rect, value = look.obj.rect, vm.VALUES[self.data_type][load]
        free = rect.width - 2 * self.beside
        middle = Rect(rect.x + self.beside, rect.y + rect.height // 2 - 14, free, 28)
        number = vm.stored(value, self.data_type)
        if look.program == vm.EA9:
            # A ring of the EA9 editor shows the nearest limit for a number outside its range.
            number = min(max(number, Fraction(self.limits[0])), Fraction(self.limits[1]))
        digits = look.reader.read(look.picture, middle)
        meant = vm.Meant(number, self.data_type, look.program, self.places)
        return None if meant.right(digits) else f"{value} -> {digits!r}"


def rings() -> Iterator[Ring]:
    for n in range(1, 5):
        yield from (Ring(t, f"circle_{n}") for t in (T.SIGNED_INT_16, T.FLOATING_PT_32))
    # The longest exponent.
    yield Ring(T.FLOATING_PT_32, "circle_1", (176, 176), (0, 1), decimals=5, beside=40)


_SIZE = re.compile(r"at least (?:(\d+) x \d+|(\d+) pixels wide)")


def narrowest(dial: Dial, program: str) -> Dial:
    """Return *dial* with the least width that pycmore accepts without a warning. It is not below that of its size."""
    while True:
        try:
            texts = vm.said(dial, program)
        except sc.LayoutError as error:
            texts = (str(error),)
        if not texts:
            return dial
        width = max(int(n) for text in texts for found in _SIZE.findall(text) for n in found if n)
        assert width > dial.size[0], texts
        dial = replace(dial, size=(width, dial.size[1]))


def gauges(program: str) -> Iterator[Dial]:
    # The digits must not cover the tip of the needle, and the arc is smaller on an EA9 panel.
    size = (198, 180) if program == vm.EA9 else (158, 118)
    look = {"needle_color": NEEDLE}
    yield from (Dial("gauge", t, size, settings=look) for t in vm.TYPES)


def sliders(program: str) -> Iterator[Dial]:
    look = {"track_color": TRACK}
    yield from (Dial("slider", t, (236, 100), settings=look) for t in vm.TYPES)
    # An EA9 panel shows no digits in an upright slider that is too narrow, so these have the least width without a
    # warning. The limits of a Floating_PT_32 tag say that it holds no longer number, so it is not here.
    for data_type in (T.BCD_INT_16, T.UNSIGNED_INT_16, T.SIGNED_INT_32):
        yield narrowest(Dial("slider", data_type, (40, 190), settings=look, look="up"), program)


OLD = ProjectDevices("an old project", False, {})


@dataclass(frozen=True)
class OldScale(Dial):
    """A scale of an old project, whose digits and whose scale have different decimals."""

    data_type: TagDataType = T.FLOATING_PT_32
    size: tuple[int, int] = (236, 100)
    #: The digits after the point of the digits and of the numbers next to the divisions.
    places: tuple[int, int] = (0, 0)
    #: Whether the numbers next to the divisions show.
    numbered: bool = True
    limits: tuple[float, float] | None = (0, 1000)

    @property
    def name(self) -> str:
        return f"old {self.function} {self.places} {self.numbered}"

    def old(self, obj: StyledObject) -> StyledObject:
        """Return *obj* as `read_ea9` gives it, with the decimals of this scale."""
        obj = replace(obj, from_call=None, given=None, added_by="", project=OLD)
        digits, divisions = self.places
        fields = {
            "display.fractional_digits": digits,
            "display.total_digits": 7,
            "divisions.decimals": divisions,
            "divisions.tick_numbers": self.numbered,
        }
        return with_fields(obj, fields)

    def fault(self, look: vm.Look, load: int) -> str | None:
        digits, divisions = self.places
        value = vm.VALUES[self.data_type][load]
        meant = vm.Meant(
            vm.stored(value, self.data_type),
            self.data_type,
            look.program,
            divisions if self.numbered and look.program == vm.CM5 else digits,
            rounds=self.function == "slider" and look.program == vm.CM5,
        )
        seen = look.reader.read(look.picture, framed(look.picture, look.obj.rect))
        return None if meant.right(seen) else f"{value} -> {seen!r}"


def old_scales(program: str) -> Iterator[OldScale]:
    dial = (236, 180) if program == vm.EA9 else (236, 118)
    for function, size in (("bar", (236, 90)), ("slider", (236, 110)), ("gauge", dial)):
        settings = {"divisions.major": 1, "divisions.font": vm.FONTS[program]}
        for places, numbered in (((0, 2), True), ((2, 0), True), ((0, 2), False)):
            yield OldScale(function, size=size, places=places, numbered=numbered, settings=settings)


@dataclass(frozen=True)
class Zones(Dial):
    """A `gauge` with two bands whose edges are the number of one other tag."""

    bands: tuple[str, str] = ("low", "high")

    @property
    def name(self) -> str:
        return f"zones {vm.short(self.data_type)} {self.bands[0]}"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        settings: dict[str, Any] = {"display.shown": False, "divisions.shown": False}
        settings |= {"back_color": BACK, "needle_color": NEEDLE}
        for band, color in zip(self.bands, (FILLED, TRACK), strict=True):
            settings |= {f"{band}.enabled": True, f"{band}.color": color}
            settings |= {f"{band}.source": "tag", f"{band}.tag": f"E {vm.short(self.data_type)}"}
        sc.gauge(
            "",
            tag=vm.short(self.data_type),
            limits=self.ends(),
            name=self.name,
            at=(*at, *self.size),
            settings=settings,
        )

    def fault(self, look: vm.Look, load: int) -> str | None:
        number = vm.next_to(self.data_type, load)
        edge = self.part_of(number)
        needle, dial = self.part(load), self.dial(look)
        colors = {name: look.color(n) for name, n in (("low", FILLED), ("high", TRACK))}
        below = number < self.ends()[0]
        if below and look.program == vm.EA9 and "low" in self.bands:
            # The simulator of the EA9 editor then draws `low` and `high` with the edge in the middle of this range. It
            # does not do so with one of them, with the outer bands, or with a range from 0.
            edge = 0.5
        for n in range(1, 20):
            part = n / 20
            if min(abs(part - edge), abs(part - needle)) < 0.06:
                continue
            points = [dial.point(part, dial.radius * share / 100) for share in range(66, 112, 2)]
            around = [look.picture.at(round(x), round(y)) for x, y in points]
            seen = [name for name, color in colors.items() if color in around]
            if below and look.program == vm.CM5:
                # C-more 9.03 then draws neither band.
                wanted = []
            else:
                wanted = ["low" if part < edge else "high"]
            if seen != wanted:
                return f"{part:.0%} of the scale is {seen}, and the edge is at {edge:.0%}"
        return None


def zones(program: str) -> Iterator[Zones]:
    size = (158, 118)
    for bands in (("low", "high"), ("low_low", "high_high")):
        yield from (Zones("gauge", t, size, bands=bands) for t in vm.TYPES)


@dataclass(frozen=True)
class Wheels:
    """A `thumbwheel` with a wheel for each digit of its type, as narrow as pycmore allows."""

    data_type: TagDataType
    count: int
    size: tuple[int, int] = (0, 110)
    function: ClassVar[str] = "thumbwheel"

    @property
    def name(self) -> str:
        return f"wheels {vm.short(self.data_type)}"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        sc.thumbwheel(
            "",
            tag=vm.short(self.data_type),
            digits=self.count,
            name=self.name,
            at=(*at, *self.size),
            settings={"number.font": vm.FONTS[program]},
        )

    def fault(self, look: vm.Look, load: int) -> str | None:
        rect, value = look.obj.rect, int(vm.VALUES[self.data_type][load])
        band = Rect(rect.x + 1, rect.y + rect.height // 2 - 12, rect.width - 2, 24)
        seen = look.reader.read(look.picture, band)
        return None if seen == str(value).zfill(self.count) else f"{value} -> {seen!r}"


def wheels(program: str) -> Iterator[Wheels]:
    for data_type, digits in ((T.UNSIGNED_INT_16, 5), (T.BCD_INT_16, 4)):
        cell = Wheels(data_type, digits)
        for width in range(20, 200):
            cell = replace(cell, size=(width, cell.size[1]))
            try:
                if not vm.said(cell, program):
                    break
            except sc.LayoutError:
                continue
        yield cell


@dataclass(frozen=True)
class Trend(Dial):
    """A `trend` with one line, whose range is that of the type of its tag."""

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        sc.trend(
            tag=vm.short(self.data_type),
            limits=self.ends(),
            minutes=1 / 6,
            name=self.name,
            at=(*at, *self.size),
            settings={"line_colors": (FILLED,), "legend": False},
        )

    def height(self, look: vm.Look) -> float:
        """Return how high the newest point of the line is, in pixels above the lower edge."""
        rect, picture, color = look.obj.rect, look.picture, look.color(FILLED)
        for x in range(rect.right - 2, rect.x, -1):
            found = [y for y in range(rect.y, rect.bottom) if picture.at(x, y) == color]
            if found:
                return rect.bottom - min(found)
        raise AssertionError(f"{self.name} has no line.")


def trends() -> Iterator[Trend]:
    yield from (Trend("trend", t, (236, 118)) for t in vm.TYPES)


@dataclass(frozen=True)
class Ticks:
    """A `bar` or a `slider` with the numbers of its two ends on its scale, and without digits."""

    data_type: TagDataType
    size: tuple[int, int] = (300, 76)
    function: str = "bar"
    #: The two ends, or None for those of the type.
    limits: tuple[float, float] | None = None
    places: int = 0

    @property
    def name(self) -> str:
        return f"ticks {self.function} {vm.short(self.data_type)} {self.places}"

    def ends(self) -> tuple[float, float]:
        return self.limits or ends_of(self.data_type)

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        settings = {
            "divisions.major": 1,
            "divisions.font": vm.FONTS[program],
            "display.shown": False,
        }
        getattr(sc, self.function)(
            "",
            tag=vm.short(self.data_type),
            limits=self.ends(),
            decimals=self.places or None,
            name=self.name,
            at=(*at, *self.size),
            settings=settings,
        )

    def fault(self, look: vm.Look, load: int) -> str | None:
        rect, picture = look.obj.rect, look.picture

        def dark(x: int, y: int) -> bool:
            return sum(picture.at(x, y)) < 100

        # The numbers are above the line of the scale and its marks. Those of a slider are longer than those of a bar.
        top = next(
            y
            for y in range(rect.y + 10, rect.bottom)
            if sum(dark(x, y) for x in range(rect.x, rect.right)) > rect.width // 2
        )
        end = next(x for x in range(rect.x, rect.right) if dark(x, top))
        while dark(end, top - 1):
            top -= 1
        band = Rect(rect.x + 2, rect.y + 3, rect.width - 4, top - rect.y - 4)
        seen = look.reader.read(picture, band)
        wanted = "".join(f"{end:.{self.places}f}" for end in self.ends())
        return None if seen == wanted else f"{seen!r}, not {wanted!r}"


def ticks(program: str) -> Iterator[Ticks]:
    yield from (Ticks(t) for t in vm.TYPES)
    if program == vm.EA9:
        # A Floating_PT_32 number has at most 7 digits in the digits of an object. The scale of a bar or a slider of the
        # EA9 editor shows more, without an exponent. pycmore refuses such a scale for 9.03.
        for function in ("bar", "slider"):
            yield Ticks(T.FLOATING_PT_32, (300, 90), function, (0, 9_999_999), 1)


# ---------------------------------------------------------------- more tags


def formats(program: str) -> Iterator[vm.Cell]:
    """Yield the numbers whose format, or whose number, comes from another tag."""
    size = (156, 28)
    for function in ("numeric_display", "numeric_entry"):
        for point_type, point_tag in vm.POINTS.items():
            for t in (T.SIGNED_INT_32, T.UNSIGNED_INT_16, T.BCD_INT_16):
                settings = {"use_decimal_point_tag": True, "decimal_point_tag": point_tag}
                name = f"{function[8]} {vm.short(t)} point {vm.short(point_type)}"
                yield vm.Cell(
                    name,
                    function,
                    t,
                    vm.short(t),
                    size,
                    pointed=True,
                    options={"settings": settings},
                )
    if program == vm.MICRO:
        return  # pycmore refuses a display tag there.
    for t in vm.TYPES:
        settings = {"use_display_tag": True, "display_tag": vm.short(t)}
        name = f"display tag {vm.short(t)}"
        yield vm.Cell(
            name, "numeric_entry", t, f"C {vm.short(t)}", size, options={"settings": settings}
        )


# ---------------------------------------------------------------- writing


def result(data_type: TagDataType, tag: str = "", width: int = 156, places: int = 3) -> vm.Cell:
    """Return the display that a test reads after an object wrote into a tag of *data_type*.

    *places* is for a Floating_PT_32 tag.
    """
    short = vm.short(data_type)
    places = 0 if data_type in vm.WHOLE_NUMBERS else places
    # Here, a C-more Micro has room for 7 digits. No test writes a larger number.
    limits = (-9999.999, 9999.999) if places == 3 else None
    size = (width, 44)
    return vm.Cell(
        f"got {short}", "numeric_display", data_type, tag or short, size, places, limits=limits
    )


@dataclass(frozen=True)
class Writer:
    """An object that writes the number that the operator chooses into the tag of a type."""

    function: str
    data_type: TagDataType
    size: tuple[int, int]
    options: Mapping[str, Any] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f"{self.function} {vm.short(self.data_type)}"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        function: Callable[..., None] = getattr(sc, self.function)
        tag = vm.short(self.data_type)
        function(tag, tag=tag, name=self.name, at=(*at, *self.size), **self.options)

    def fault(self, look: vm.Look, load: int) -> str | None:
        """Return None. A `result` shows what this object wrote."""


@dataclass(frozen=True)
class Words:
    """A `text_display` of the text that a button copied."""

    data_type: TagDataType = T.ASCII_STRING
    size: tuple[int, int] = (156, 28)
    function: ClassVar[str] = "text_display"
    name: ClassVar[str] = "got text"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        style = sc.Style(frame="simple", font=vm.FONTS[program])
        sc.text_display("", tag=vm.COPIED_WORDS, name=self.name, at=(*at, *self.size), style=style)

    def fault(self, look: vm.Look, load: int) -> str | None:
        seen = look.reader.read(look.picture, vm.inside(look.obj, look.program))
        return None if seen == vm.words_of(load) else f"{vm.words_of(load)!r} -> {seen!r}"


@dataclass(frozen=True)
class Copy:
    """A button that copies the number of each tag to another tag of its type, and a text."""

    data_type: TagDataType = T.SIGNED_INT_16
    size: tuple[int, int] = (156, 44)
    function: ClassVar[str] = "recipe_button"
    name: ClassVar[str] = "Copy"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        copied = {f"C {vm.short(t)}": vm.short(t) for t in vm.TYPES}
        copied[vm.COPIED_WORDS] = vm.WORDS
        sc.recipe_button(self.name, values_from=copied, name=self.name, at=(*at, *self.size))

    def fault(self, look: vm.Look, load: int) -> str | None:
        """Return None. A `result` shows what this button wrote."""


def typed() -> Iterator[vm.Part]:
    for t in vm.TYPES:
        places = {} if t in vm.WHOLE_NUMBERS else {"decimals": 3, "limits": (-9999.999, 9999.999)}
        yield Writer("numeric_entry", t, (176, 60), places)
        yield result(t)


def stepped() -> Iterator[vm.Part]:
    for t in vm.TYPES:
        # Two pairs fit beside each other on a 4 inch panel, so each pair is on one screen.
        yield Writer("up_down", t, (118, 76), {"step": 1})
        # The number of 32 bits with 3 decimals needs more room. It is the last type, and alone in its row.
        yield result(t, width=118 if t in vm.WHOLE_NUMBERS else 150)


def summed() -> Iterator[vm.Part]:
    for t in vm.TYPES:
        # C-more adds to the number of one tag and writes the sum into another one.
        source = {"step": 1, "settings": {"read_tag": f"E {vm.short(t)}"}}
        yield Writer("up_down", t, (118, 76), source)
        yield result(t, width=118 if t in vm.WHOLE_NUMBERS else 150)


def dragged() -> Iterator[vm.Part]:
    look = {"track_color": TRACK}
    for t in vm.TYPES:
        limits = None if t in vm.WHOLE_NUMBERS else (-1000, 1000)
        # C-more needs some pixels on each side for a finger that goes past the end of the track.
        yield Dial("slider", t, (236, 100), settings=look, limits=limits)
        yield result(t)


@dataclass(frozen=True)
class Focus:
    """An entry without a keypad that has the focus while the tag of *data_type* has the number of *load*."""

    function: str
    data_type: TagDataType
    load: int
    size: tuple[int, int] = (116, 58)

    @property
    def name(self) -> str:
        return f"focus {self.function} {vm.short(self.data_type)}"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        settings = {
            "object_style": "no_keypad",
            "focus.enabled": True,
            "focus.tag": vm.short(self.data_type),
            "focus.condition": "equal",
            "focus.value": int(vm.VALUES[self.data_type][self.load]),
        }
        # The line around the object can lie outside it.
        place = at[0] + 4, at[1] + 4, self.size[0] - 8, self.size[1] - 8
        more: dict[str, Any] = {"at": place, "settings": settings, "name": self.name}
        if self.function == "text_entry":
            # No load writes this tag.
            sc.text_entry("", tag=vm.COPIED_WORDS, longest_text=1, **more)
        else:
            sc.numeric_entry("", tag="C S16", limits=(0, 9), **more)

    def fault(self, look: vm.Look, load: int) -> str | None:
        values = vm.VALUES[self.data_type]
        seen, wanted = has_focus(look), values[load] == values[self.load]
        return None if seen == wanted else f"{values[load]} -> {seen}"


def has_focus(look: vm.Look) -> bool:
    """Return whether C-more draws its blue line around the object.

    In the EA9 editor, the line has dots and lies outside the object.
    """
    rect = look.obj.rect
    places = ((x, y) for x in range(rect.x, rect.right) for y in range(rect.y - 3, rect.y + 3))
    colors = (look.picture.at(x, y) for x, y in places)
    return sum(red < 60 > green and blue > 200 for red, green, blue in colors) > rect.width // 2


@dataclass(frozen=True)
class Signals:
    """The objects with a bit that the panel sets for the PLC, or that the PLC sets for the panel."""

    size: tuple[int, int] = (440, 150)
    data_type: ClassVar[TagDataType] = T.DISCRETE
    function: ClassVar[str] = "numeric_entry"
    name: ClassVar[str] = "Ask"

    def add(self, program: str, at: tuple[int, int] = (0, 0)) -> None:
        def there(x: int, y: int, width: int, height: int) -> dict[str, Any]:
            return {"at": (at[0] + x, at[1] + y, width, height)}

        note = {"notification.enabled": True, "notification.tag": vm.NOTE}
        # The time for the answer, in milliseconds.
        answer = {"notification.handshake_tag": vm.ANSWER, "notification.timeout": 20_000}
        sc.numeric_entry(
            "", tag="S16", name=self.name, settings=note | answer, **there(0, 0, 176, 60)
        )
        for n, bit in enumerate((vm.NOTE, vm.LOADED)):
            sc.box(tag=bit, role="danger", name=bit, **there(180, 32 * n, 30, 30))
        for n, (text, tag, action) in enumerate(
            (("Yes", vm.ANSWER, "set_on"), ("Quiet", vm.ANSWER, "set_off"), ("Go", vm.GO, "set_on"))
        ):
            push: Any = action
            sc.button(text, tag=tag, action=push, **there(214, 46 * n, 60, 44))
        load = {"use_load_tag": True, "load_tag": vm.GO}
        sc.recipe_button("Load", values={vm.LOADED: 1}, settings=load, **there(0, 70, 80, 60))
        sc.recipe_button(
            "Tell", values={"C S16": 7}, settings=note | answer, **there(84, 70, 80, 60)
        )
        focus = {"object_style": "no_keypad", "focus.enabled": True, "focus.condition": "equal"}
        focus["focus.value"] = 1
        settings = {bit: focus | {"focus.tag": bit} for bit in (vm.NOTE, vm.LOADED)}
        sc.numeric_entry(
            "", tag="C U16", name="Number", settings=settings[vm.NOTE], **there(300, 0, 130, 60)
        )
        words: dict[str, Any] = {"settings": settings[vm.LOADED], "longest_text": 1}
        sc.text_entry("", tag=vm.COPIED_WORDS, name="Text", **words, **there(300, 76, 130, 60))

    def fault(self, look: vm.Look, load: int) -> str | None:
        """Return None. A test of its own presses these objects."""


def focused() -> Iterator[Focus]:
    # Only one object of a screen can have the focus, so each has the number of another load.
    for function in ("numeric_entry", "text_entry"):
        for n, t in enumerate(t for t in vm.TYPES if t in vm.WHOLE_NUMBERS):
            yield Focus(function, t, 2 * n + (function == "text_entry"))


def copied(program: str) -> Iterator[vm.Part]:
    yield Copy()
    yield Words()
    # A C-more Micro shows 7 digits, so 999999.000 has no room there.
    places = 1 if program == vm.MICRO else 3
    yield from (result(t, f"C {vm.short(t)}", places=places) for t in vm.TYPES)


CHOICES = (T.SIGNED_INT_16, T.SIGNED_INT_32, T.UNSIGNED_INT_16, T.UNSIGNED_INT_32)


def buttons_of(data_type: TagDataType) -> int:
    """Return how many buttons a selector for a tag of *data_type* can have."""
    return 15 if data_type == T.SIGNED_INT_16 else 16


def chosen() -> Iterator[vm.Part]:
    for t in CHOICES:
        states = {2**n: str(n) for n in range(buttons_of(t))}
        yield Writer("selector", t, (470, 56), {"states": states})
        yield result(t)


# ---------------------------------------------------------------- the screens


class Page(NamedTuple):
    """A screen of the table. *cells* are the objects that a test reads."""

    part: str
    number: int
    title: str
    cells: tuple[vm.Part, ...]


LOAD_HEIGHT = 26


MORE: dict[str, Callable[[int], dict[str, Any]]] = {
    "formats": lambda load: dict.fromkeys(vm.POINTS.values(), load % 4),
    "shapes": lambda load: {vm.BIT: load % 2},
    "copied": lambda load: {vm.WORDS: vm.words_of(load)},
    **dict.fromkeys(
        ("zones", "summed"),
        lambda load: {f"E {vm.short(t)}": vm.next_to(t, load) for t in vm.TYPES},
    ),
}
"""What a load also writes on the screens of some parts."""


def load_buttons(program: str, part: str) -> None:
    """Add a button for each of the `LOADS`. It writes a number into the tag of each type, and what `MORE` says."""
    for n, name in enumerate(vm.LOADS):
        values: dict[str, Any] = {vm.short(t): vm.VALUES[t][n] for t in vm.TYPES}
        values |= MORE[part](n) if part in MORE else {}
        style = sc.Style(font=vm.FONTS[program])
        sc.recipe_button(name, values=values, at=(2 + 30 * n, 2, 28, LOAD_HEIGHT), style=style)


def flow(
    cells: Iterable[vm.Part], size: PanelSize, top: int
) -> Iterator[list[tuple[vm.Part, tuple[int, int]]]]:
    """Yield the cells of each screen with their places, from the left to the right and from the top down."""
    placed: list[tuple[vm.Part, tuple[int, int]]] = []
    x, y, high = 2, top, 0
    for cell in cells:
        width, height = cell.size
        if x + width > size.width - 2:
            x, y, high = 2, y + high + vm.GAP, 0
        if y + height > size.height - 2:
            yield placed
            placed, x, y, high = [], 2, top, 0
        placed.append((cell, (x, y)))
        x, high = x + width + vm.GAP, max(high, height)
    yield placed


# ---------------------------------------------------------------- the project

PARTS: dict[str, Callable[[str], Sequence[vm.Part]]] = {
    "display": lambda program: vm.numbers("numeric_display", program),
    "entry": lambda program: vm.numbers("numeric_entry", program),
    "visible": lambda program: tuple(conditions()),
    "states": lambda program: tuple(states()),
    "pictures": lambda program: tuple(pictures(program)),
    # `write_micro` refuses a shape with a tag.
    "shapes": lambda program: () if program == vm.MICRO else tuple(shapes()),
    "bar": lambda program: tuple(bars(program)),
    "ring": lambda program: () if program == vm.MICRO else tuple(rings()),
    "gauge": lambda program: tuple(gauges(program)),
    "slider": lambda program: () if program == vm.MICRO else tuple(sliders(program)),
    "old": lambda program: () if program == vm.MICRO else tuple(old_scales(program)),
    # `write_micro` refuses a band whose edge comes from a tag.
    "zones": lambda program: () if program == vm.MICRO else tuple(zones(program)),
    "wheels": lambda program: () if program == vm.MICRO else tuple(wheels(program)),
    # On a C-more Micro, these numbers have a font of their own, which the `Reader` does not know.
    "ticks": lambda program: () if program == vm.MICRO else tuple(ticks(program)),
    "formats": lambda program: tuple(formats(program)),
    "focused": lambda program: () if program == vm.MICRO else tuple(focused()),
    "copied": lambda program: tuple(copied(program)),
    "typed": lambda program: tuple(typed()),
    "stepped": lambda program: tuple(stepped()),
    "summed": lambda program: () if program == vm.MICRO else tuple(summed()),
    "chosen": lambda program: tuple(chosen()),
    "dragged": lambda program: () if program == vm.MICRO else tuple(dragged()),
    "trend": lambda program: tuple(trends()),
    # A C-more Micro has none of these settings.
    "signals": lambda program: () if program == vm.MICRO else (Signals(),),
}


class Project(NamedTuple):
    """The screens and the tags of a run."""

    program: str
    screens: tuple[Built, ...]
    tags: tuple[Tag, ...]
    pages: tuple[Page, ...]


@cache
def cells_of(program: str, part: str) -> tuple[vm.Part, ...]:
    """Return the objects of *part*. `narrowest` opens many panels for some of them, so call this outside a panel."""
    return tuple(PARTS[part](program))


def pages_of(program: str, part: str) -> list[list[tuple[vm.Part, tuple[int, int]]]]:
    """Return the objects of each screen of *part* with their places."""
    cells = cells_of(program, part)
    return [*flow(cells, vm.PANELS[program], LOAD_HEIGHT + 4)] if cells else []


def build(program: str, parts: Iterable[str] = tuple(PARTS)) -> Project:
    """Return the project with the screens of *parts* for the simulator of *program*."""
    size, number, pages = vm.PANELS[program], count(3), []
    plain: Any = {"title_bar": False, "padding": 0, "gap": 0}
    found = {part: pages_of(program, part) for part in parts}
    with warnings.catch_warnings(), sc.Panel(size, sc.PLANT_LIGHT, tags=vm.TAGS) as hmi:
        warnings.simplefilter("ignore")
        with sc.Screen(2, vm.CALIBRATION, **plain):
            vm.calibration(program)
        for part, full in found.items():
            for n, placed in enumerate(full, 1):
                page = Page(part, next(number), f"{part} {n}", tuple(cell for cell, _ in placed))
                pages.append(page)
                with sc.Screen(page.number, page.title, **plain):
                    load_buttons(program, part)
                    for cell, at in placed:
                        cell.add(program, at)
    old = {c.name: c for page in pages for c in page.cells if isinstance(c, OldScale)}
    screens = tuple(
        replace(
            screen,
            objects=tuple(
                old[obj.name].old(obj) if isinstance(obj, StyledObject) and obj.name in old else obj
                for obj in screen.objects
            ),
        )
        for screen in hmi.screens
    )
    return Project(program, screens, vm.TAGS, tuple(pages))


def most_screens(program: str) -> int | None:
    """Return how many screens `Simulator.open` can reach in the Screen List of *program*, or None for all."""
    simulator = vm.PROGRAMS[program]
    return None if simulator.list_box or simulator.wheel else 2 * simulator.rows


def sessions(program: str, parts: Collection[str]) -> list[Project]:
    """Return a project for each session of the simulator. Together, they have the screens of *parts*."""
    found: list[list[str]] = [[]]
    most = most_screens(program)
    for part in (part for part in PARTS if part in parts):
        # The others are the texts that the `Reader` learns from, and the empty screen that a project of 9.03 has.
        together = sum(len(pages_of(program, each)) for each in (*found[-1], part)) + 2
        if found[-1] and most is not None and together > most:
            found.append([])
        found[-1].append(part)
    return [build(program, each) for each in found]
