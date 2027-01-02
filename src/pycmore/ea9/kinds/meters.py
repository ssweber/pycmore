"""The meters, which show a number as a position: bars and gauges."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, fields, replace
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, Unpack

from ...tags import TagDataType
from .. import _blocks
from .._arguments import in_build
from .._calls import Call, Common, adds, current_theme
from .._draw import (
    WHITE,
    Box,
    Canvas,
    Lines,
    decimal,
    hex_color,
    rect_element,
    text_edges,
)
from .._object import OBJECT, ProjectContents, Shows, get_field, with_fields
from .._palette import contrast
from .._schema import (
    COLOR,
    EFFECT,
    END,
    FLAG,
    FRAME_TYPE,
    LABEL,
    NAME,
    NUMBER,
    NUMERIC,
    ON_OFF,
    VISIBILITY,
    Frame,
    Int,
    Prop,
    TagRef,
    choice,
    group,
    rows,
    tag_row,
)
from .._values import shown
from .._warned import Flaw
from ..themes import STATES, role_advice
from ._scales import (
    EMPTY_EXPONENT,
    FILL_COLOR,
    LIMITS,
    NO_FILL,
    NO_OVERLAP,
    Room,
    Scale,
    TickNumber,
    Track,
    Widest,
    display_rows,
    division_rows,
    least_size,
    on_its_panel,
    set_scale,
)
from .numbers import LIMITS_WANTED, SCALING, Exponent, are_limits, number_problem

if TYPE_CHECKING:
    from .._settings import BarSettings, GaugeSettings
    from ..themes import Theme

__all__ = [
    "AnalogMeter",
    "Band",
    "BandSource",
    "BarMeter",
    "BarStyle",
    "Bipolar",
    "GaugeEffect",
    "GaugeStyle",
    "Movement",
    "NeedleStyle",
    "TargetLine",
    "bar",
    "gauge",
]


class BarStyle(IntEnum):
    """The shape of a bar meter.

    A bar grows in the direction of its word. The others are rings. When the number goes up,
    `"circle_1"` and `"circle_3"` grow clockwise, and `"circle_2"` and `"circle_4"` counter-clockwise.
    `write_ea9` gives a ring its start: `"circle_1"` and `"circle_2"` start at the top, and
    `"circle_3"` and `"circle_4"` start at the bottom.
    """

    UP = 0
    DOWN = 1
    RIGHT = 2
    LEFT = 3
    CIRCLE_1 = 4
    CIRCLE_2 = 5
    CIRCLE_3 = 6
    CIRCLE_4 = 7


class Movement(IntEnum):
    """The direction in which the needle of a gauge moves when the number goes up."""

    CLOCKWISE = 0
    COUNTER_CLOCKWISE = 1


class NeedleStyle(IntEnum):
    """The needle of a gauge: a thin line, or a needle that is wider at its center."""

    THIN_LINE = 0
    NEEDLE = 1


class GaugeStyle(IntEnum):
    """The look of a gauge. The editor shows a picture of each style, and no name.

    The editor also changes `start_angle` and `sweep` with the style. pycmore does not.
    """

    STYLE_1 = 0
    STYLE_2 = 1
    STYLE_3 = 2
    STYLE_4 = 3
    STYLE_5 = 4
    STYLE_6 = 5
    STYLE_7 = 6
    STYLE_8 = 7


class GaugeEffect(IntEnum):
    """The scale of a gauge is flat, looks recessed (`"effect_1"`) or looks raised (`"effect_2"`)."""

    NONE = 0
    EFFECT_1 = 1
    EFFECT_2 = 2


class BandSource(IntEnum):
    """The edge of a band of a gauge, or the target of a bar, is the number in its `value` (`"static"`), or comes from
    its `tag`."""

    STATIC = 0
    TAG = 1


# pycmore chose this number. A bar or an arc of 20 pixels is still easy to read.
_LEAST = 20  # The least length and thickness of a bar, and the least radius of an arc.
_LEAST_RING = 5  # The least thickness of a ring in pixels, also chosen by pycmore.
_RING_GAP = 3  # The pixels between the line around a ring and the ring.
_RING_WIDTH = 60  # The part of the radius that the ring has in C-more without `bar_width`.
_BUILD_RING_WIDTH = 25  # The part of the radius that the ring has if `bar` adds it.
_NO_TARGET = "Only a bar on a C-more Micro has a target line. A gauge can have zones= instead."
_OUTLINE = 0x1784  # The line around a bar on a C-more Micro. The help of EA1-PGM calls it Outline.
_TARGET_AT = 0.75  # Where the preview draws the target line if `values=` does not say it.
# What `read_micro` gives these if the file does not have them.
_TARGET_DEFAULTS = {
    "target.source": BandSource.STATIC,
    "target.value": 0,
    "target.colors_above": False,
}
_BAR_ABOVE, _TRACK_ABOVE = 24, 15  # The colors above the target if the file does not have them.
# The bar and its target can have two of these types. The numbers of the others have another form in the PLC.
_PLAIN_INTEGERS = {
    TagDataType.SIGNED_INT_16,
    TagDataType.UNSIGNED_INT_16,
    TagDataType.SIGNED_INT_32,
    TagDataType.UNSIGNED_INT_32,
}


@dataclass(frozen=True)
class Bipolar:
    """Starts the bar at `value` and not at the lowest number."""

    enabled: bool | None = None
    value: float | None = None


@dataclass(frozen=True)
class Band:
    """A part at an end of the range of a gauge, with its own color.

    C-more shows a band whose `enabled` is None. Pass False for a gauge without the band.

    `value` is the edge of the band that is nearest to the middle of the range. If `source` is
    `"tag"`, the edge comes from `tag`.
    """

    enabled: bool | None = None
    color: int | None = None
    source: BandSource | None = None
    value: float | None = None
    tag: str | None = None


@dataclass(frozen=True)
class TargetLine:
    """A line across a bar at a target. Only a bar on a C-more Micro can have one.

    The target is `value`, or the number in `tag` if `source` is `"tag"`. A target outside the range of the bar has no
    line. With `colors_above`, the bar has `bar_color` and `track_color` while its number is more than the target.
    """

    enabled: bool | None = None
    source: BandSource | None = None
    value: float | None = None
    tag: str | None = None
    color: int | None = None
    colors_above: bool | None = None
    bar_color: int | None = None
    track_color: int | None = None


def _band(
    name: str, enabled: int, color: int, source: int, value: int, tag: int
) -> tuple[Prop, ...]:
    return group(
        name,
        ("enabled", enabled, ON_OFF),
        ("color", color, COLOR),
        ("source", source, choice(BandSource)),
        ("value", value, NUMBER),
        ("tag", tag, TagRef(NUMERIC, f"{name}.source", writes=False)),
    )


@dataclass(frozen=True)
class BarMeter(Scale):
    """A bar, or a ring, that shows a number.

    For a ring, `write_ea9` writes the angles of the editor if `start_angle` or `sweep` is None.

    `write_ea9` checks the range, the numbers and the digits as those of a `Slider`. It also refuses
    `bipolar` on a Floating_PT_32 tag, because the editor does not offer it there, and a
    `bipolar.value` outside the range.

    `bar_width` is the thickness of a ring in percent of its radius. The digits stand in the hole.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(NUMERIC, writes=False),
        *rows(
            ("object_style", 0x2674, choice(BarStyle)),
            ("bar_color", 0x30D1, COLOR),
            ("bar_effect", 0x36B0, EFFECT),
            ("bar_blink", 0x16AF, FLAG),
            ("track_color", 0x30D0, COLOR),
            ("track_blink", 0x16AD, FLAG),
            ("back_color", 0x30C9, FILL_COLOR),
            ("back_blink", 0x1687, FLAG),
            ("start_angle", 0x3360, Int(0, 360)),
            ("sweep", 0x3361, Int(1, 360)),
            ("bar_width", 0x37DE, Int(1, 100)),
        ),
        *group("bipolar", ("enabled", 0x1359, ON_OFF), ("value", 0x535A, NUMBER)),
        *group(
            "target",
            ("enabled", 0x1781, ON_OFF),
            ("source", 0x2791, choice(BandSource)),
            ("value", 0x5782, NUMBER),
            ("tag", 0x309B, TagRef(NUMERIC, "target.source", writes=False)),
            ("color", 0x30D6, COLOR),
            ("colors_above", 0x1783, ON_OFF),
            ("bar_color", 0x30EC, COLOR),
            ("track_color", 0x30ED, COLOR),
        ),
        *division_rows(0x16F6, 0x26F7, 0x26F8, 0x26F9, 0x26FE),
        *display_rows(0x16FA, 0x26FB, 0x311B, (("back_color", 0x311C, FILL_COLOR),)),
        *LABEL,
        *LIMITS,
        *SCALING,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    # In the simulator, a bar left no pixels below its label besides one line of the label.
    MICRO_REST: ClassVar[int | None] = 0
    CUT_EXPONENT: ClassVar[str] = EMPTY_EXPONENT
    DRAWN: ClassVar[frozenset[str]] = Scale.DRAWN | {
        *("object_style", "bar_color", "track_color", "start_angle", "sweep", "bar_width"),
        *(f"target.{name}" for name in ("enabled", "source", "value", "tag", "color")),
        *(f"target.{name}" for name in ("colors_above", "bar_color", "track_color")),
    }
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {
        0x1712: "METER",
        0x1715: "BACKGROUND",
        0x619A: "METERBMPNAME",
        0x619B: "BACKGROUNDBMPNAME",
        _OUTLINE: "OUTLINE",
    }
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = dict.fromkeys(
        (0x1712, 0x1715, 0x619A, 0x619B),
        "It uses a picture of the project, and pycmore writes none for a bar.",
    )
    MICRO_ONLY: ClassVar[Mapping[int, str]] = dict.fromkeys(
        (0x1781, 0x2791, 0x5782, 0x309B, 0x30D6, 0x1783, 0x30EC, 0x30ED),
        "It belongs to the target line of the bar or to its colors above the target. A bar has neither in "
        "C-more 9.03. A gauge can have zones= instead.",
    )
    IN_TAG: ClassVar[Mapping[str, str]] = {
        **Scale.IN_TAG,
        **{"bipolar.value": "tag", "target.value": "tag"},
    }

    _: KW_ONLY
    object_style: BarStyle | None = BarStyle.RIGHT
    bar_color: int | None = None
    bar_effect: int | None = None
    bar_blink: bool = False
    track_color: int | None = None
    track_blink: bool = False
    back_blink: bool = False
    start_angle: int | None = None
    sweep: int | None = None
    bar_width: int | None = None
    bipolar: Bipolar = field(default_factory=Bipolar)
    target: TargetLine = field(default_factory=TargetLine)

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        if not project.micro:
            return obj, notes
        unused = obj._ignored_target()
        notes = [
            *notes,
            *(
                (path, value, f"It has no effect, because {reason}")
                for path, reason in unused.items()
                if (value := get_field(obj, path)) not in (None, _TARGET_DEFAULTS.get(path))
            ),
        ]
        obj = with_fields(obj, dict.fromkeys(unused))
        if obj.divisions.shown is not False:
            reason = "It has no effect, because a bar with divisions always has a line around it."
            found = [item for item in obj.extra if item.id == _OUTLINE]
            notes += [("OUTLINE", item.value, reason) for item in found]
            obj = replace(obj, extra=tuple(item for item in obj.extra if item not in found))
        return obj, notes

    def ignored(self) -> dict[str, str]:
        return super().ignored() | self._ignored_target()

    def _ignored_target(self) -> dict[str, str]:
        """Return the settings of `target` that have no effect, and why, as `ignored` does."""
        target = self.target
        if not target.enabled:
            off = "target.enabled is not on."
            return {f"target.{f.name}": off for f in fields(target) if f.name != "enabled"}
        found = {}
        if target.source == BandSource.TAG:
            found["target.value"] = "target.source is 'tag'."
        else:
            found["target.tag"] = "target.source is not 'tag'."
        if not target.colors_above:
            off = "target.colors_above is not on."
            found |= {"target.bar_color": off, "target.track_color": off}
        return found

    def is_on(self, path: str) -> bool:
        if path == "target.source":
            return self.target.enabled is True and self.target.source == BandSource.TAG
        return super().is_on(path)

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        for path, point in super().tag_points():
            yield path, point
            if self.is_on("target.source"):
                yield "target.tag", point

    def look_tags(self) -> tuple[str, ...]:
        target = self.target.tag if self.is_on("target.source") else None
        return tuple(dict.fromkeys((*super().look_tags(), *([target] if target else []))))

    def shown_frame(self) -> int | None:
        return Frame.NONE if self.micro else super().shown_frame()

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            **self.common_look(theme),
            "bar_color": colors.text,
            "track_color": colors.back,
            "display.text_color": colors.text,
            "display.back_color": colors.back,
        }

    @on_its_panel
    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        yield from self._target_problems(project)
        if not self.bipolar.enabled:
            return
        tag, value, limits = self.known_tag(project, "tag"), self.bipolar.value, self.limits()
        if tag is not None and tag.data_type == TagDataType.FLOATING_PT_32:
            yield (
                f"bipolar.enabled is True. The tag {tag.tag_name!r} is of the type "
                f"{tag.data_type}, and the editor has no such bar for it. Pass False."
            )
        elif value is None:
            yield "bipolar.value is None. Pass the number at which the bar starts."
        elif limits is not None and not limits[0] <= value <= limits[1]:
            yield (
                f"bipolar.value is {self.said(value)}. It must be in the range, {self.said_range()}."
            )
        elif value != int(value) and tag is not None and not self.scaling.enabled:
            yield f"bipolar.value is {shown(value)}. Pass a whole number."

    @on_its_panel
    def _target_problems(self, project: ProjectContents) -> Iterator[str]:
        target, limits = self.target, self.limits()
        if target != TargetLine() and not project.micro:
            yield f"target is set. {_NO_TARGET}"
        elif not target.enabled:
            return
        elif target.source == BandSource.TAG:
            tag, other = self.known_tag(project, "tag"), self.known_tag(project, "target.tag")
            if tag is None or other is None or tag.data_type == other.data_type:
                return
            if not {tag.data_type, other.data_type} <= _PLAIN_INTEGERS:
                # The simulator of an EA3-T4CL drew the line at another number, or drew none.
                yield (
                    f"target.tag is {target.tag!r}, a tag of the type {other.data_type}. The bar would compare it "
                    f"wrongly with {tag.tag_name!r}. Pass a tag of the type {tag.data_type}."
                )
        elif target.value is None:
            yield "target.value is None. Pass the number of the target, or a tag in target.tag."
        elif limits is not None and not limits[0] <= target.value <= limits[1]:
            yield (
                f"target.value is {self.said(target.value)}. It must be in the range, {self.said_range()}."
            )
        else:
            tag = self.compared(self.known_tag(project, "tag"))
            if problem := number_problem("target.value", target.value, tag, "settings"):
                yield problem

    def _target_number(self) -> float | None:
        """Return the target in the preview, or None if the bar has none."""
        target, (low, high) = self.target, self.limits() or (0, 100)
        if not (self.micro and target.enabled):
            return None
        if target.source != BandSource.TAG:
            return target.value or 0
        # Without a value for the tag, the line is above the bar, which then ends in the middle.
        number = self.seen.get(target.tag)
        return low + (high - low) * _TARGET_AT if number is None else float(number)

    def completed(self, data_type: str | None) -> Self:
        obj = super().completed(data_type)
        style = self.object_style
        if style is None or style <= BarStyle.LEFT:
            return obj
        values: dict[str, Any] = {}
        if self.start_angle is None:
            # The angles that the editor sets for a ring.
            values["start_angle"] = 90 if style <= BarStyle.CIRCLE_2 else 270
        if self.sweep is None:
            values["sweep"] = 360
        return with_fields(obj, values)

    def _digits_text(self) -> str:
        text = super()._digits_text()
        return text.strip() if self._has_narrow_digits() else text

    def _has_narrow_digits(self) -> bool:
        # In the simulator of C-more 9.03, only the box of a bar that grows to the left was so narrow.
        return self.object_style == BarStyle.LEFT and not self.micro

    @on_its_panel
    def _exponents(self, project: ProjectContents) -> list[Exponent]:
        # C-more 9.03 showed each exponent whole in the smallest ring that `room` accepts, with 5 fonts.
        return [] if self._is_ring() else super()._exponents(project)

    def _exponent_edges(self) -> int:
        # Measured with one font, for a frame of each depth in `_draw.py`.
        edges = text_edges(self.shown_frame(), self.shown_label(), groove=True)[0]
        return edges + 6 * (not self.shown_frame()) + self._has_narrow_digits()

    def _is_ring(self) -> bool:
        return self.object_style is not None and self.object_style > BarStyle.LEFT

    def _zeros(self) -> dict[str, Any]:
        return {"minus_zero": True} if self.ea9 else {}

    def ea9_beside(self, number: str, digit: int, point: int) -> int | None:
        if self.object_style is not None and self.object_style > BarStyle.LEFT:
            return None
        # This fits the least widths that were measured in the simulator of 6.80 with 9 fonts and 6 frames, in each
        # direction. For a number with a sign and 10 digits in Arial, it is at most 2 pixels too large in a frame, and 13
        # without one.
        digits = sum(map(str.isdigit, number))
        # An upright bar without divisions needs up to 8 pixels more for 5 digits, and none for 10.
        upright = self.object_style not in (BarStyle.RIGHT, BarStyle.LEFT)
        more = 8 if upright and self.divisions.shown is False and digits < 10 else 0
        # A point needs 2 or 3 pixels more than a digit there, or 1 if the number has no sign.
        more += digit + (3 if "-" in number else 1) - point if "." in number else 0
        return (10 if "-" in number else 6) + more + math.ceil(max(0, digit - 9) * digits / 5)

    def ea9_higher(self) -> int:
        lying = self.object_style in (BarStyle.RIGHT, BarStyle.LEFT)
        if not lying or self.divisions.shown is not False:
            return 0
        # Measured in the simulator of 6.80 with 6 fonts and 6 frames. Most of them need less, but at least 4 pixels.
        more = 22 if self.shown_frame() == Frame.THREE_D_3 else 14
        return more + 2 * (self.shown_label() is not None)

    def value_number(self) -> Fraction | None:
        value, limits = super().value_number(), self.limits()
        ring = self.object_style is not None and self.object_style > BarStyle.LEFT
        if value is None or limits is None or not (ring and self.ea9):
            return value
        # In the simulator of 6.80, a ring showed the nearest limit for a number outside its range.
        return min(max(value, Fraction(limits[0])), Fraction(limits[1]))

    def straight(self, box: Box) -> Track | None:
        style = BarStyle.UP if self.object_style is None else self.object_style
        if style > BarStyle.LEFT:
            return None
        lying, forward = style in (BarStyle.RIGHT, BarStyle.LEFT), self._forward()
        return self.track(box, lying=lying, forward=forward)

    def _forward(self) -> bool:
        """Return True if a straight bar grows to the right or down."""
        return self.object_style in (BarStyle.RIGHT, BarStyle.DOWN)

    def _ring(self, box: Box) -> _Dial:
        # The start angle of a ring counts from the left, and that of a gauge from the top.
        start = (90 if self.start_angle is None else self.start_angle) - 90
        backward = self.object_style in (BarStyle.CIRCLE_2, BarStyle.CIRCLE_4)
        return _dial(self, box, start, self.sweep or 360, backward=backward)

    def _hole(self) -> float:
        """Return the radius of the hole of a ring, as a part of the radius of the ring."""
        return 1 - (_RING_WIDTH if self.bar_width is None else self.bar_width) / 100

    def room(self, box: Box, widest: Widest | None) -> Sequence[Room]:
        if (track := self.straight(box)) is not None:
            return track.rooms("bar", (_LEAST, _LEAST), widest)
        hole = self._hole()
        needs = [(_RING_GAP + _LEAST_RING / (1 - hole), "so that its ring is not too thin")]
        if widest is not None:
            # Only the digits are in the hole, without a box. A digit is 0.72 times the font size.
            inside = math.hypot(widest.width, widest.size * 0.72) / 2 + 2
            size = _RING_GAP + inside / hole if hole else math.inf
            needs.append((size, f"so that {widest} fit in its hole"))
        return (self._ring(box).room(needs),)

    def _ways_smaller(self, works: Callable[[Scale], bool]) -> list[str]:
        ways = super()._ways_smaller(works)
        if self.object_style is None or self.object_style <= BarStyle.LEFT:
            return ways
        width = _RING_WIDTH if self.bar_width is None else self.bar_width
        for other in sorted(range(1, 101), key=lambda other: abs(other - width)):
            if works(replace(self, bar_width=other)):
                return [f"set bar_width to {other}", *ways]
        return ways

    def _ways_larger(self) -> list[str]:
        if not self._is_ring() or self.bar_width == _BUILD_RING_WIDTH:
            return []
        return [f"set bar_width to {_BUILD_RING_WIDTH} and make it larger"]

    def draw_inside(self, canvas: Canvas, box: Box) -> None:
        track = 0 if self.track_color is None else self.track_color
        fill = WHITE if self.bar_color is None else self.bar_color
        if (parts := self.straight(box)) is not None:
            goal, (low, high) = self._target_number(), self.limits() or (0, 100)
            number = self.value_number()
            now = (low + high) / 2 if number is None else float(number)
            if goal is not None and self.target.colors_above and now > goal:
                above = self.target
                track = _TRACK_ABOVE if above.track_color is None else above.track_color
                fill = _BAR_ABOVE if above.bar_color is None else above.bar_color
            self.draw_track(canvas, parts, track)
            part = _part(parts.bar, parts.lying, self._forward(), self.value_at())
            canvas.out.append(rect_element(part, hex_color(fill)))
            if goal is not None and low <= goal <= high:
                at = (goal - low) / (high - low)
                line = _line_at(parts.bar, parts.lying, self._forward(), at)
                canvas.out.append(rect_element(line, hex_color(self.target.color or 0)))
            return
        dial = self._ring(box)
        color = hex_color(self.divisions.color or 0)
        canvas.out.append(
            f'<circle cx="{dial.x:.1f}" cy="{dial.y:.1f}" r="{dial.radius:.1f}" fill="none" '
            f'stroke="{color}"/>'
            if dial.sweep == 360
            else dial.arc(0, 1, dial.radius, 1, color)
        )
        outer = max(1.0, dial.radius - _RING_GAP)
        depth = outer * (1 - self._hole())
        canvas.out.append(dial.arc(0, 1, outer, depth, hex_color(track)))
        canvas.out.append(dial.arc(0, self.value_at(), outer, depth, hex_color(fill)))
        dial.draw_ticks(canvas, dial.radius, dial.radius + 4)
        if self._shows_digits():
            back = WHITE if self.display.back_color is None else self.display.back_color
            if back != NO_FILL:
                canvas.out.append(
                    f'<circle cx="{dial.x:.1f}" cy="{dial.y:.1f}" r="{outer - depth:.1f}" '
                    f'fill="{hex_color(back)}"/>'
                )
            digits = self.digits_box(box, 0)
            middle = round(dial.y) - digits.height // 2
            self.draw_number(canvas, replace(digits, y=middle), self._digits_text().strip())


def _part(box: Box, lying: bool, forward: bool, at: float) -> Box:
    """Return the part of *box* from the lowest number to *at*, from 0 to 1."""
    size = box.width if lying else box.height
    before, after = (0, size - int(size * at)) if forward else (int(size * (1 - at)), 0)
    return box.inset(before, 0, after, 0) if lying else box.inset(0, before, 0, after)


def _line_at(box: Box, lying: bool, forward: bool, at: float) -> Box:
    """Return the line across *box* at *at*, from 0 to 1. It is one pixel thick."""
    size = (box.width if lying else box.height) - 1
    before = round(size * (at if forward else 1 - at))
    after = size - before
    return box.inset(before, 0, after, 0) if lying else box.inset(0, before, 0, after)


@dataclass(frozen=True)
class _Dial:
    """The arc of *scale* around (`x`, `y`). An angle of 0 is at the top, and it goes up clockwise.

    The arc is drawn from *start*. With *backward*, it goes counter-clockwise. The preview draws the
    arc and what is next to it from here, and the check of the size measures them here.
    """

    scale: Scale
    x: float
    y: float
    free: tuple[float, float]
    """The largest radius that fits the width of the object, and the one that fits its height."""
    start: float
    sweep: float
    backward: bool = False
    unit: float | None = None
    """The radius of the disc at the center of a gauge of C-more 9.03. Its other parts depend on it too."""

    @property
    def mark(self) -> float:
        """How far the mark of a large division reaches out of the arc."""
        if self.unit is not None:
            return self.unit
        return _MICRO_DIAL_MARK if self.scale.micro else _DIAL_MARK

    @property
    def radius(self) -> float:
        return max(1.0, min(self.free))

    @property
    def depth(self) -> float:
        """The thickness of the arc of a gauge."""
        return self.radius * _BAND if self.unit is None else min(1.5 * self.unit, self.radius)

    def room(self, needs: Iterable[tuple[float | tuple[float, float], str]]) -> Room:
        """Return what is left for the radius.

        *needs* has each radius that a part of the object needs, and why it needs it. A pair is the radius for
        the width of the object and the one for its height.
        """
        width, height = (max(0, int(radius)) for radius in self.free)
        wanted = [(_LEAST, ""), (least_size(_LEAST, self.numbers), NO_OVERLAP), *needs]
        both = [(each if isinstance(each, tuple) else (each, each), why) for each, why in wanted]
        across, down = (
            _NO_RADIUS if least >= _NO_RADIUS else math.ceil(least)
            for least in (max(each[side] for each, _ in both) for side in (0, 1))
        )
        why = max(both, key=lambda need: max(need[0]))[1] if max(across, down) > _LEAST else ""
        part = "radius of its arc"
        return Room(part, (width, height), (across, down), together=True, why=why)

    def point(self, at: float, radius: float) -> tuple[float, float]:
        """Return the point at *at*, from 0 to 1 along the arc, on a circle with *radius*."""
        x, y = _on_circle(self.start + (-at if self.backward else at) * self.sweep)
        return self.x + x * radius, self.y + y * radius

    def polygon(self, points: list[tuple[float, float]], color: str) -> str:
        text = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        return f'<polygon points="{text}" fill="{color}"/>'

    def arc(self, first: float, last: float, radius: float, depth: float, color: str) -> str:
        """Return the ring from *first* to *last*, with its outer edge at *radius*."""
        steps = max(2, round(abs(last - first) * self.sweep / 5))
        along = [first + (last - first) * n / steps for n in range(steps + 1)]
        outer = [self.point(at, radius) for at in along]
        inner = [self.point(at, radius - depth) for at in reversed(along)]
        return self.polygon(outer + inner, color)

    def numbers(self, radius: float) -> list[TickNumber]:
        """Return the numbers next to the divisions of an arc with *radius*."""
        divisions = self.scale.divisions
        if divisions.shown is False or divisions.tick_numbers is False:
            return []
        found = []
        for at, text in self.scale.ticks():
            if text is None or (self.sweep == 360 and at == 1):
                continue
            # The number stands outside the arc, next to the end of its mark.
            x, y = self.point(at, radius + self.mark)
            right, down = self.point(at, 1)
            number = self.scale.tick_number(text, x, y)
            aside = right - self.x
            if self.scale.micro and abs(aside) > 1e-9:
                # In pictures of EA1-PGM, each number was fully beside the end of its mark, unless the mark was upright.
                aside = math.copysign(1, aside)
            x += aside * number.width / 2
            y += (down - self.y) * number.height / 2
            found.append(replace(number, x=x, y=y))
        return found

    def draw_ticks(self, canvas: Canvas, inner: float, outer: float) -> None:
        """Draw the divisions with their numbers.

        The mark of a small division goes from the radius *inner* to *outer*.
        """
        divisions = self.scale.divisions
        if divisions.shown is False:
            return
        for at, text in self.scale.ticks():
            x1, y1 = self.point(at, inner)
            x2, y2 = self.point(at, outer if text is None else self.radius + self.mark)
            canvas.out.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="{hex_color(divisions.color or 0)}"/>'
            )
        self.scale.draw_numbers(canvas, self.numbers(self.radius))


_DIAL_MARK = 8
_MICRO_DIAL_MARK = 4
_LEAST_UNIT = 2.5  # The `unit` of a gauge that has just room for an arc with the radius `_LEAST`.
_NO_RADIUS = 4000  # A radius that no panel has room for.


def _lowest(start: float, end: float) -> float:
    """Return how far an arc reaches below its center, as a part of its radius, or 0."""
    first, last = min(start, end), max(start, end)
    angles = [start, end, *(n * 90 for n in range(-9, 9) if first < n * 90 < last)]
    return max(0.0, *(_on_circle(angle)[1] for angle in angles))


def _gauge_dial(
    scale: Scale,
    box: Box,
    start: float,
    sweep: float,
    *,
    backward: bool,
    middle: bool,
    apart: bool = False,
) -> _Dial:
    """Return the arc of the gauge *scale* in *box*. With *middle*, its center is in the middle of the box.

    The sizes come from pictures of 92 gauges in C-more's simulator. The radius was at most 4 pixels from this
    one, and the center at most 6.

    With *apart*, for the check of the size, the room in the width does not depend on the height, and the room
    in the height does not depend on the width. Neither is then larger than without it.
    """
    box = box.inset(-5, -5, -5, -5)  # C-more uses the space around the box of a scale too.
    units = box.width / 24, box.height / 24
    if not apart:
        units = min(units), min(units)
    side, top, bottom = units[0], units[1] + 1, 11
    if scale.divisions.shown is not False and (widest := scale.widest_number()):
        high = Lines(("",), scale.tick_font()).line_height + 1
        side, top, bottom = side + widest - 1, units[1] + high, max(bottom, high)
    across, radius = box.width / 2 - side, box.height - bottom - top
    below = _lowest(start, start - sweep if backward else start + sweep)
    # The center is as far above the lower edge as the lowest part of the arc needs, but not above the middle.
    wanted = bottom + below * ((radius if apart else min(across, radius)) + units[1])
    if below and not apart:
        wanted += below * max(0, box.height - box.width) / 2
    half = box.height / 2
    up = half if middle else min(wanted, half)
    down = box.height - up - top
    if wanted > half and sweep < 360 and not middle:
        down = max(down - (wanted - half), min(down, half - units[1] - bottom))
    return _Dial(
        scale,
        box.x + box.width / 2,
        box.bottom - up,
        (across, down),
        start,
        sweep,
        backward,
        _LEAST_UNIT if apart else units[0],
    )


def _dial(scale: Scale, box: Box, start: float, sweep: float, *, backward: bool = False) -> _Dial:
    """Return the arc of the ring *scale* in *box*, with room for the numbers around it.

    The sizes are those of pictures of C-more. The center is in the middle of the box, or near its
    lower edge if no part of the arc is below the center.
    """
    below = _lowest(start, start - sweep if backward else start + sweep) > 1e-9
    # At the sides, C-more uses the free space around *box* too.
    side, top = -5.5, 4
    if scale.divisions.shown is not False:
        side += _DIAL_MARK
        top += _DIAL_MARK
        if widest := scale.widest_number():
            side += widest - 2  # C-more leaves no space beside the number.
            top += Lines(("",), scale.tick_font()).line_height
    x, y = box.x + box.width / 2, box.y + box.height / 2
    room = box.height / 2 - top
    if not below:
        y = box.bottom - 10
        room = box.height - 10 - top
    return _Dial(scale, x, y, (box.width / 2 - side, room), start, sweep, backward)


def _micro_dial(scale: Scale, box: Box, start: float, sweep: float, *, backward: bool) -> _Dial:
    """Return the arc of *scale* in *box* on a C-more Micro.

    The sizes come from pictures of the simulator of an EA3-T4CL, and from the center and the radius that
    EA1-PGM saves. The center and the radius are at most 3 pixels from the saved ones. For a gauge that is too
    small for its numbers, the radius can be smaller, such as 14 for a saved 24. An arc is a half or a quarter of
    a circle. Its center is near the side of the object that the arc does not reach.
    """
    middle = (start + (-sweep if backward else sweep) / 2) % 360
    # How much of the radius the arc needs on each side of its middle.
    half = math.sin(math.radians(min(sweep, 180) / 2))
    number = scale.widest_number()
    if middle in (0, 180):
        x, y = box.x + box.width / 2, box.bottom - 5 if middle == 0 else box.y + 5
        free = ((box.width / 2 - number - 5) / half, box.height - (23 if number else 13))
    elif sweep < 180:
        x, y = box.right - 5 if middle == 270 else box.x + 5, box.y + box.height / 2
        edge = 6 + number * 2 / 3 if number else 11
        free = (box.width / 2 - 2, (box.height / 2 - edge) / half)
    else:
        x, y = box.right - 12 if middle == 270 else box.x + 12, box.y + box.height / 2
        free = (box.width - 18 - number, box.height / 2 - (20 if number else 14))
    return _Dial(scale, x, y, free, start, sweep, backward)


def _on_circle(angle: float) -> tuple[float, float]:
    radians = math.radians(angle)
    return math.sin(radians), -math.cos(radians)


_BANDS = ("low_low", "low", "high", "high_high")


_NOT_IN_A_GAUGE = {"divisions.position", "display.back_color"}


_NORMAL_COLOR = 8  # A gray that stands out from the page in each theme.
# The colors that C-more uses if the file has none.
_HIGH_COLOR, _HIGH_HIGH_COLOR = 33, 16
_BAND = 1 / 8  # The thickness of the arc of a gauge, as a part of its radius.
_DIGITS_UP = 12  # The pixels between the center of a gauge and the box of its digits.
_NEEDLE = 0.95  # The length of the needle, as a part of the radius of the arc.
_LEAST_TIP = 8  # The least length of the needle that the digits leave free. pycmore chose it.


_TWO_EDGES = "The edge of high comes from a tag, and that of high_high does not. Pass a tag for both, or for none."


def _or(color: int | None, default: int) -> int:
    return default if color is None else color


def _from_tag(band: Band) -> bool:
    """Return whether the panel shows *band* and takes its edge from a tag."""
    return band.enabled is not False and band.source == BandSource.TAG


@dataclass(frozen=True)
class AnalogMeter(Scale):
    """A gauge with a needle.

    The scale has a normal part and up to four bands: `low_low` and `low` below the normal part, and
    `high` and `high_high` above it.

    `write_ea9` checks the range, the numbers and the digits as those of a `Slider`. It also refuses
    these bands:

    - A band has no value, or its value is outside the range or does not fit the tag. If `scaling`
      is on, the value does not have to fit the tag.
    - The values do not go up from `low_low` to `high_high`.
    - The tag of a band has another data type than the tag of the gauge.
    - A band with a tag has no `tag`.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(NUMERIC, writes=False),
        *rows(
            ("object_style", 0x2674, choice(GaugeStyle)),
            ("movement", 0x2698, choice(Movement)),
            ("needle_style", 0x2362, choice(NeedleStyle)),
            ("needle_color", 0x30CE, COLOR),
            ("back_color", 0x30C9, FILL_COLOR),
            ("back_effect", 0x3686, EFFECT),
            ("fill_effect", 0x26C8, choice(GaugeEffect)),
            ("start_angle", 0x3360, Int(0, 360)),
            ("sweep", 0x3361, Int(1, 360)),
        ),
        *division_rows(0x168F, 0x3691, 0x3692, 0x3694),
        *display_rows(0x1695, 0x2683, 0x30D9, ()),
        *LABEL,
        *LIMITS,
        *SCALING,
        *rows(("normal_color", 0x30E9, COLOR)),
        *_band("low_low", 0x1321, 0x30EA, 0x2322, 0x5323, 0x3077),
        *_band("low", 0x1324, 0x30EB, 0x2325, 0x5326, 0x3078),
        *_band("high", 0x1327, 0x30EC, 0x2328, 0x5329, 0x3079),
        *_band("high_high", 0x132A, 0x30ED, 0x232B, 0x532C, 0x307A),
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    MICRO_REST: ClassVar[int | None] = None
    DRAWN: ClassVar[frozenset[str]] = Scale.DRAWN - _NOT_IN_A_GAUGE | {
        *("object_style", "movement", "needle_style", "needle_color", "normal_color"),
        *("start_angle", "sweep"),
        *(f"{band}.{name}" for band in _BANDS for name in ("enabled", "color", "source", "value")),
    }
    PLAIN: ClassVar[Mapping[str, object]] = {"back_effect": 0}
    EA9_EXPONENTS: ClassVar[bool] = True
    IN_TAG: ClassVar[Mapping[str, str]] = {
        **Scale.IN_TAG,
        **{f"{band}.value": "tag" for band in _BANDS},
    }
    ARGUMENTS: ClassVar[Mapping[str, str]] = {
        **Scale.ARGUMENTS,
        **{f"{band}.value": "zones" for band in _BANDS},
    }

    _: KW_ONLY
    object_style: GaugeStyle | None = None
    movement: Movement | None = None
    needle_style: NeedleStyle | None = NeedleStyle.NEEDLE
    needle_color: int | None = None
    back_effect: int | None = None
    fill_effect: GaugeEffect | None = None
    start_angle: int | None = 270
    sweep: int | None = 180
    normal_color: int | None = None
    low_low: Band = field(default_factory=lambda: Band(enabled=False))
    low: Band = field(default_factory=lambda: Band(enabled=False))
    high: Band = field(default_factory=lambda: Band(enabled=False))
    high_high: Band = field(default_factory=lambda: Band(enabled=False))

    def bands(self) -> dict[str, Band]:
        """Return the bands that C-more shows, from the lowest to the highest, by their fields."""
        found = {name: getattr(self, name) for name in _BANDS}
        return {name: band for name, band in found.items() if band.enabled is not False}

    def is_on(self, path: str) -> bool:
        name, _, field = path.partition(".")
        if name in _BANDS and field == "source":
            band = getattr(self, name)
            return band.enabled is not False and band.source == BandSource.TAG
        return super().is_on(path)

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        for path, point in super().tag_points():
            yield path, point
            # C-more compares the number of the tag with that of the edge.
            yield from ((f"{name}.tag", point) for name in _BANDS if self.is_on(f"{name}.source"))

    @on_its_panel
    def fitted(self, project: ProjectContents) -> Self:
        obj = super().fitted(project)
        high, outer = obj.high, obj.high_high
        if obj.micro or not _from_tag(high) or outer.enabled is not False:
            return obj
        # An EA9 panel shows such a `high` in the color of `high_high`, which is off. `low` has its own color.
        return with_fields(obj, {"high_high.color": _or(high.color, _HIGH_COLOR)})

    @on_its_panel
    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        yield from super().number_warnings(project)
        high, outer = self.high, self.high_high
        fixed = outer.enabled is not False and outer.source != BandSource.TAG
        differ = _or(high.color, _HIGH_COLOR) != _or(outer.color, _HIGH_HIGH_COLOR)
        if self.ea9 and _from_tag(high) and fixed and differ:
            says = "shows high in the color of high_high on an EA9 panel"
            yield Flaw(
                f"{says}. {_TWO_EDGES}", kind="look", short=f"{OBJECT} {says}", advice=(_TWO_EDGES,)
            )

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        normal = _NORMAL_COLOR if self.normal_color is None else self.normal_color
        # C-more paints the digits on the color of the band that the number is in.
        behind = [normal, *(band.color for band in self.bands().values())]

        def worst(color: int) -> float:
            return min(contrast(color, back) for back in behind if back is not None)

        return {
            **self.common_look(theme),
            "needle_color": theme.label.text,
            "normal_color": _NORMAL_COLOR,
            "display.text_color": max((0, WHITE), key=worst),
        }

    @on_its_panel
    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        tag, limits = self.known_tag(project, "tag"), self.limits()
        before: tuple[str, float] | None = None
        for name, band in self.bands().items():
            if band.source == BandSource.TAG:
                edge = self.known_tag(project, f"{name}.tag")
                if tag is not None and edge is not None and edge.data_type != tag.data_type:
                    yield (
                        f"{name}.tag is {band.tag!r}, a tag of the type {edge.data_type}. Pass a "
                        f"tag of the type of {tag.tag_name!r}, {tag.data_type}."
                    )
                continue
            path, value = f"{name}.value", band.value
            if value is None:
                yield f"{path} is None. Pass the edge of the band.{in_build('zones')}"
                continue
            if limits is not None and not limits[0] <= value <= limits[1]:
                yield f"{path} is {self.said(value)}. It must be in the range, {self.said_range()}."
            elif problem := number_problem(path, value, self.compared(tag), "zones"):
                yield problem
            if before is not None and value <= before[1]:
                yield (
                    f"{path} is {self.said(value)}. It must be more than {before[0]}, which is "
                    f"{self.said(before[1])}."
                )
            before = (path, value)

    def _parts(self) -> Iterator[tuple[float, float, int]]:
        """Yield the start, the end and the color of each part of the scale, from 0 to 1."""
        low, high = self.limits() or (0, 100)
        normal = _NORMAL_COLOR if self.normal_color is None else self.normal_color
        yield 0, 1, normal
        bands = {n: b for n, b in self.bands().items() if b.value is not None}
        # The outer bands are drawn last, on top of the inner ones.
        for name in ("low", "low_low", "high", "high_high"):
            if (band := bands.get(name)) is not None and band.value is not None:
                at = (band.value - low) / (high - low)
                color = normal if band.color is None else band.color
                yield (0, at, color) if name.startswith("low") else (at, 1, color)

    def _arc(self, box: Box, *, apart: bool = False) -> _Dial:
        start = 270 if self.start_angle is None else self.start_angle
        sweep = 180 if self.sweep is None else self.sweep
        backward = self.movement == Movement.COUNTER_CLOCKWISE
        if self.micro:
            return _micro_dial(self, box, start, sweep, backward=backward)
        middle = self.object_style not in (None, GaugeStyle.STYLE_1, GaugeStyle.STYLE_5)
        options = {"backward": backward, "middle": middle, "apart": apart}
        return _gauge_dial(self, box, start, sweep, **options)

    def room(self, box: Box, widest: Widest | None) -> Sequence[Room]:
        needs = []
        if widest is not None:
            # The digits stand above the center and must not reach the arc. C-more draws them on top
            # of the needle. They hide most of it when it points at an upper corner of their box.
            width, height = widest.box[0], widest.box[1] + _DIGITS_UP
            corner = math.hypot(width / 2, height)
            tip, why = (corner + _LEAST_TIP) / _NEEDLE, f"so that {widest} fit inside it"
            if self.micro:
                needs.append((max(corner / (1 - _BAND), tip), why))
            else:
                # The arc is thicker in a larger gauge.
                sides = [max(corner + side / 16, tip) for side in (box.width + 10, box.height + 10)]
                needs.append(((sides[0], sides[1]), why))
        return (self._arc(box, apart=True).room(needs),)

    def draw_inside(self, canvas: Canvas, box: Box) -> None:
        dial = self._arc(box)
        middle, at = _NORMAL_COLOR, self.value_at()
        for first, last, color in self._parts():
            if last > first:
                canvas.out.append(dial.arc(first, last, dial.radius, dial.depth, hex_color(color)))
            if first <= at <= last:
                middle = color
        dial.draw_ticks(canvas, dial.radius - dial.depth, dial.radius)
        needle = hex_color(0 if self.needle_color is None else self.needle_color)
        tip = dial.point(at, dial.radius * _NEEDLE)
        hub = 8 if dial.unit is None else dial.unit
        half = hub * (0.5 if dial.unit is None else 0.4)
        half = half if self.needle_style == NeedleStyle.NEEDLE else 0.7
        x, y = _on_circle(dial.start + (-dial.sweep if dial.backward else dial.sweep) * at + 90)
        sides = [(dial.x + side * x * half, dial.y + side * y * half) for side in (-1, 1)]
        canvas.out.append(dial.polygon([tip, *sides], needle))
        canvas.out.append(
            f'<circle cx="{dial.x:.1f}" cy="{dial.y:.1f}" r="{decimal(hub)}" fill="{needle}"/>'
        )
        if self._shows_digits():
            # C-more draws the digits on top of the needle.
            self.draw_digits(canvas, self.digits_box(box, round(dial.y) - _DIGITS_UP), middle)


@adds(BarMeter, size=(320, 160), small=(228, 128), prefix="BM")
def bar(
    label: str,
    *,
    tag: object,
    limits: tuple[float | Decimal, float | Decimal],
    digits: int | None = None,
    decimals: int | None = None,
    look: Literal["up", "down", "right", "left", "circle_1", "circle_2", "circle_3", "circle_4"]
    | None = None,
    **common: Unpack[Common[BarSettings]],
) -> None:
    """Add a bar that shows a number, with *label* above it.

    *limits* is the number at each end, the lowest first. The bar grows to the right. For an
    upright bar, such as the level of a tank, pass ``look="up"``.

    `numeric_display` explains *digits* and *decimals*. They count for the scale too. *limits* are the
    numbers that the operator sees. So ``limits=(0, 100), decimals=1`` is a scale from 0.0 to 100.0. In a
    tag that holds whole numbers, that is 0 to 1000. ``bipolar.value`` in ``settings=`` is also a number
    that the operator sees.

    With a *look* such as ``"circle_1"``, the bar is a ring with the digits in its hole. The
    ring takes a quarter of the radius. ``settings={"bar_width": 40}`` makes it 40 % of the radius,
    and its hole smaller. On an EA9 panel, a ring shows the nearest limit when the number is outside *limits*, for
    example 100 for 120, so pass wider *limits* or put a `numeric_display` next to it.

    `write_ea9` refuses a bar that is too small for the longest number of its tag, such as
    -2147483648 for the type Signed_int_32. The error names the size and the settings that help.

    A bar has one color. To show which part of the range is a warning or a fault, use `gauge`.

    **A C-more Micro** shows no digits, no frame and no ring. The scale of a tag that holds whole numbers has no
    point there, so *decimals* needs ``settings={"divisions.tick_numbers": False}``.

    A bar on a C-more Micro can have a line at a target. ``settings={"target.value": 80}`` draws it at a fixed
    number, and ``settings={"target.tag": "Setpoint"}`` at the number in a tag. Add ``"target.colors_above": True``,
    and the bar has other colors while its number is more than the target. ``"target.color"``,
    ``"target.bar_color"`` and ``"target.track_color"`` change the colors. ``target.value`` is a number that the
    operator sees. A tag for the target must hold the number without a point, such as 805 for 80.5.
    """
    call = Call("bar", label, common, look=look)
    call.label(label)
    set_scale(call, tag, limits, digits, decimals)
    style = call.setting("look", BarStyle.RIGHT)
    size, small = None, None
    if style in (None, BarStyle.UP, BarStyle.DOWN):
        size, small = (168, 320), (110, 172)
    elif style not in (BarStyle.RIGHT, BarStyle.LEFT):
        if not _blocks.is_micro():  # `place` refuses the ring there.
            # The hole of a thicker ring has no room for the digits of a tag with 32 bits.
            call.default("bar_width", _BUILD_RING_WIDTH)
        size, small = (288, 288), (196, 196)
    if wanted := sorted(name for name in call.given if name.startswith("target.")):
        if _blocks.is_micro():
            _set_target(call)
        else:
            for name in wanted:
                call.refuse(name, _NO_TARGET)
    call.place("reading", size=size, small=small)


def _set_target(call: Call) -> None:
    """Turn on the target line of a bar whose `settings=` has a value for it, with colors of the theme."""
    theme = current_theme()
    call.default("target.enabled", True)
    if call.setting("target.enabled", True) is not True:
        return
    if call.setting("target.tag") is not None:
        call.default("target.source", BandSource.TAG)
    call.default("target.color", theme.danger.back)
    if call.setting("target.colors_above") is True:
        call.default("target.bar_color", theme.warning.back)
        call.default("target.track_color", theme.reading.back)


@adds(AnalogMeter, size=(280, 200), small=(228, 128), prefix="AM")
def gauge(
    label: str,
    *,
    tag: object,
    limits: tuple[float | Decimal, float | Decimal],
    digits: int | None = None,
    decimals: int | None = None,
    zones: Mapping[str, tuple[float, float] | tuple[tuple[float, float], ...]] | None = None,
    look: Literal[
        "style_1", "style_2", "style_3", "style_4", "style_5", "style_6", "style_7", "style_8"
    ]
    | None = None,
    **common: Unpack[Common[GaugeSettings]],
) -> None:
    """Add a gauge with a needle that shows a number, with *label* above it.

    *limits* is the number at each end, the lowest first. *zones* colors parts of the scale:

        gauge("Pressure", tag="Pressure", limits=(0, 200),
              zones={"warning": (150, 180), "danger": (180, 200)})

    The roles are those of `lamp`, and a zone has the color of a lamp with its role. A role can have
    several zones, such as ``"warning": ((20, 40), (160, 180))``. The rest of the scale is gray. The zones
    must be inside *limits*, and they cannot overlap. A scale has at most five parts, and each gray part
    counts.

    `numeric_display` explains *digits* and *decimals*. They count for the scale too. *limits* and
    *zones* are the numbers that the operator sees. So ``limits=(0, 100), decimals=1`` is a scale from 0.0
    to 100.0. In a tag that holds whole numbers, that is 0 to 1000.
    If the edge of a band comes from a tag, that tag must hold the number without a point, such as 805 for
    80.5.

    `write_ea9` refuses a gauge that is too small for the longest number of its tag, such as
    -2147483648 for the type Signed_int_32. The error names the size and the settings that help.

    **A C-more Micro** shows no digits, and its scale is a half or a quarter of a circle. The scale of a tag that
    holds whole numbers has no point there, so *decimals* needs
    ``settings={"divisions.tick_numbers": False}``.
    """
    call = Call("gauge", label, common, look=look)
    call.label(label)
    valid = set_scale(call, tag, limits, digits, decimals)
    if _blocks.is_micro():
        call.default("needle_style", NeedleStyle.THIN_LINE)
    if zones is not None:
        _set_zones(call, zones, limits if valid else None)
    start, sweep = call.setting("start_angle", 270), call.setting("sweep", 180)
    size, small = None, None
    if (start, sweep) != (270, 180):
        # An arc that goes below its center needs more height.
        size, small = (288, 288), (212, 196)
    call.place("reading", size=size, small=small)


def _set_zones(call: Call, zones: object, limits: Any) -> None:
    """Set the bands of a gauge to *zones*. Without valid *limits*, check only each zone."""
    if not isinstance(zones, Mapping) or not zones:
        example = '{"warning": (150, 180), "danger": (180, 200)}'
        call.wrong("zones", zones, f"Pass a mapping from a role to its limits, as {example}.")
        return
    count = len(call.problems)
    spans: list[tuple[float, float, str]] = []
    known = current_theme().known_roles(STATES)
    for role, value in zones.items():
        if role not in known:
            reason = f"{shown(role)} is not a role of a zone. {role_advice(role, known)}"
            call.wrong("zones", zones, reason)
            continue
        several = isinstance(value, Sequence) and value and not are_limits(value)
        several = several and all(isinstance(item, Sequence) for item in value)
        for span in value if several else (value,):
            if not are_limits(span):
                call.problems.append(
                    f"zones[{role!r}] is {shown(value)}. {LIMITS_WANTED} For several zones, pass a "
                    "tuple of such pairs."
                )
                break
            if limits is not None and not limits[0] <= span[0] < span[1] <= limits[1]:
                call.problems.append(
                    f"zones[{role!r}] is {shown(value)}. It must be inside limits, which is "
                    f"{shown(tuple(limits))}."
                )
                break
            spans.append((span[0], span[1], role))
    if limits is None or len(call.problems) > count:
        return
    parts: list[tuple[float, float, str | None]] = []
    at = limits[0]
    for low, high, role in sorted(spans):
        if low < at:
            call.problems.append(
                f"zones[{role!r}] starts at {shown(low)}, and the zone before it ends at "
                f"{shown(at)}. Two zones cannot overlap. Start this one at {shown(at)}."
            )
            return
        if low > at:
            parts.append((at, low, None))
        elif parts and parts[-1][2] == role:
            # Two zones of one role that touch are one part of the scale.
            low = parts.pop()[0]
        parts.append((low, high, role))
        at = high
    if at < limits[1]:
        parts.append((at, limits[1], None))
    if len(parts) > len(_BANDS) + 1:
        reason = (
            f"With the parts between them, the scale has {len(parts)} parts, and a gauge has at "
            "most 5. Let two zones touch each other, or leave one out."
        )
        call.wrong("zones", zones, reason)
        return
    theme = current_theme()

    def color(role: str | None) -> int:
        return _NORMAL_COLOR if role is None else theme.colors(role).back

    # C-more has up to two bands on each side of the normal part. Any part can be the normal one,
    # because a band only has a color. A part without a role is the best choice, then `success`.
    middle = [n for n in range(len(parts)) if n <= 2 and len(parts) - 1 - n <= 2]
    normal = min(middle, key=lambda n: {None: 0, "success": 1}.get(parts[n][2], 2))
    bands = {name: Band(enabled=False) for name in _BANDS}
    for name, n in zip(("low", "low_low"), range(normal - 1, -1, -1), strict=False):
        bands[name] = Band(True, color(parts[n][2]), BandSource.STATIC, parts[n][1])
    for name, n in zip(("high", "high_high"), range(normal + 1, len(parts)), strict=False):
        bands[name] = Band(True, color(parts[n][2]), BandSource.STATIC, parts[n][0])
    fields: dict[str, Any] = {"normal_color": color(parts[normal][2])}
    for name, band in bands.items():
        fields[f"{name}.enabled"] = band.enabled
        if band.enabled:
            fields |= {f"{name}.color": band.color, f"{name}.source": band.source}
            fields[f"{name}.value"] = band.value
    call.set("zones", zones, fields)
