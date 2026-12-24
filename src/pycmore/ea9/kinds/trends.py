"""The trends, which draw the last minutes of one or more tags as lines."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from datetime import datetime, timedelta
from enum import IntEnum
from fractions import Fraction
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from ...tags import TagDataType
from .._calls import Call, Common, adds
from .._draw import (
    DEFAULT_FONT,
    PAD,
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    add_text,
    decimal,
    draw_control,
    font_flaw,
    hex_color,
    rect_element,
    stroke_element,
    text_edges,
    text_lines,
)
from .._fonts import Font
from .._object import Label, ProjectContents, StyledObject, ValueStyle, with_fields
from .._palette import contrast
from .._panels import PANEL_7IN
from .._records import Property
from .._schema import (
    COLOR,
    DISCRETE,
    EFFECT,
    END,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    NUMERIC,
    ON_OFF,
    VISIBILITY,
    WHOLE_NUMBERS,
    Alignment,
    Each,
    Int,
    LanguageText,
    Prop,
    TagRef,
    choice,
    group,
    rows,
)
from .._sizes import GAP, SMALL_GAP, TITLE_HEIGHT
from .._values import shown
from ._scales import LIMITS, _choices, _joined, _major, _tick_places
from .numbers import (
    LIMITS_IN_TAG,
    Range,
    digit_count,
    in_build,
    is_number,
    range_problems,
    set_limits,
)

if TYPE_CHECKING:
    from .._settings import TrendSettings
    from ..themes import Theme

__all__ = [
    "IntervalUnit",
    "TrendLine",
    "LineTrendGraph",
    "TrendPoint",
    "SampleBy",
    "TrendAxis",
    "TrendButtons",
    "TrendDate",
    "TrendTime",
    "trend",
]


class TrendLine(IntEnum):
    """The width and the dashes of a line."""

    THIN_SOLID = 1
    THIN_DASHED = 2
    THIN_DOTTED = 3
    THICK_SOLID = 4
    THICK_DASHED = 5
    THICK_DOTTED = 6


class TrendPoint(IntEnum):
    """The mark at each point of a line."""

    NONE = 1
    CIRCLE = 2
    TRIANGLE = 3
    SQUARE = 4


class SampleBy(IntEnum):
    """What adds a point to the lines: the time, or a change of `trigger_tag`."""

    TIME = 0
    TAG = 1


class IntervalUnit(IntEnum):
    """The unit of `interval`."""

    SECONDS = 0
    MINUTES = 1
    HOURS = 2


class TrendTime(IntEnum):
    """How a trend writes a time: 02:05 PM, 02:05:36 PM, 14:05 or 14:05:36, in this order."""

    HOURS_12 = 0
    HOURS_12_SECONDS = 1
    HOURS_24 = 2
    HOURS_24_SECONDS = 3


class TrendDate(IntEnum):
    """How a trend writes a date: 22-DEC-26, 22/12/26, 12/22/26 or 26/12/22, in this order."""

    DD_MMM_YY = 0
    DD_MM_YY = 1
    MM_DD_YY = 2
    YY_MM_DD = 3


@dataclass(frozen=True)
class TrendAxis:
    """The parts and the texts of an axis.

    `major` is the number of large parts, and `minor` the number of small parts of each large one. If
    `major` of the vertical axis is None, `write_ea9` calculates it from the range. The numbers of the
    horizontal axis count the points, so they are off.
    """

    shown: bool | None = True
    major: int | None = None
    minor: int | None = 1
    grid: bool | None = True
    tick_numbers: bool | None = None
    title_shown: bool | None = False
    title: str | tuple[str, ...] | None = None
    title_color: int | None = None


@dataclass(frozen=True)
class TrendButtons:
    """The buttons below the lines. C-more draws each 30 x 30 pixels, at every size of the trend.

    An operator can always drag the lines to the past. Only the buttons of `scroll` bring back the
    present. `pause` stops only the picture. `stop` also stops the recording, and the lines then have a
    gap. `clear` removes every point.
    """

    scroll: bool | None = True
    pause: bool | None = False
    stop: bool | None = False
    clear: bool | None = False


_MOST_LINES = 16
_MOST_POINTS, _LEAST_POINTS = 99, 50
_MOST_STORED = 65535
# The seconds of each unit, and the longest interval that C-more keeps in it.
_UNITS = {
    IntervalUnit.SECONDS: (1, 3600),
    IntervalUnit.MINUTES: (60, 1440),
    IntervalUnit.HOURS: (3600, 168),
}
# The line colors on a light and on a dark chart. A person who is color-blind can tell any two of a row
# apart. No line is red, because red means a fault.
_ON_LIGHT = (51, 30, 48, 118, 2, 94)
_ON_DARK = (46, 29, 56, 48, 24, 30)
_STYLES = (TrendLine.THICK_SOLID, TrendLine.THICK_DASHED, TrendLine.THICK_DOTTED)

_DATA_TYPE = 0x267D
_HEIGHT, _SMALL_HEIGHT = 240, 196
_HALF_SCREEN = 390  # The width of a trend in one of two columns on a 7 inch panel.
_LARGEST = 1200
_LEAST_PADDING = 4
_FEW_MINUTES = 5  # Up to this time, the times at the two ends have seconds.
_MOST_DECIMALS = 5
_MOST_ROWS = 4  # The rows of the legend. C-more cuts the names if they need more.
_BUTTON = 30
_BACK, _FORWARD = ("first", "far_back", "back"), ("forward", "far_forward", "last")
# The lines on the buttons, around their center.
_ICONS = {
    "first": "M-8 -7V7M1 -7L-6 0L1 7M8 -7L1 0L8 7",
    "far_back": "M0 -7L-7 0L0 7M7 -7L0 0L7 7",
    "back": "M3 -7L-4 0L3 7",
    "forward": "M-3 -7L4 0L-3 7",
    "far_forward": "M0 -7L7 0L0 7M-7 -7L0 0L-7 7",
    "last": "M8 -7V7M-1 -7L6 0L-1 7M-8 -7L-1 0L-8 7",
    "pause": "M-7 -6V6L1 0ZM4 -6V6M8 -6V6",
    "stop": "M-4 -4H4V4H-4ZM-4 -2H4M-4 0H4M-4 2H4",
    "clear": "M0 -8V-3M0 3V8M-8 0H-3M3 0H8M-6 -6L-2 -2M6 -6L2 -2M-6 6L-2 2M6 6L2 2",
}
# The time and the formats of the preview.
_EXAMPLE = datetime(2026, 12, 22, 14, 5, 36)
_TIMES = {
    TrendTime.HOURS_12: "%I:%M %p",
    TrendTime.HOURS_12_SECONDS: "%I:%M:%S %p",
    TrendTime.HOURS_24: "%H:%M",
    TrendTime.HOURS_24_SECONDS: "%H:%M:%S",
}
_DATES = {
    TrendDate.DD_MMM_YY: "%d-%b-%y",
    TrendDate.DD_MM_YY: "%d/%m/%y",
    TrendDate.MM_DD_YY: "%m/%d/%y",
    TrendDate.YY_MM_DD: "%y/%m/%d",
}


@dataclass(frozen=True)
class _Room:
    """What C-more shows of a trend at one size, and what it leaves out."""

    missing: tuple[str, ...]
    cut: bool
    """True if C-more cuts names in the legend."""
    shows: bool
    """True if the scale and the times fit. C-more shows both or none."""
    rows: int
    columns: int
    row: int
    """The height of a row of the legend."""
    above: int
    below: int
    """What the numbers and the times take above and below the chart."""
    buttons: tuple[tuple[str, ...], tuple[str, ...]]
    """The buttons in the middle and those at the right."""

    @property
    def fits(self) -> bool:
        """Whether C-more shows everything."""
        return not self.missing and not self.cut


def _axis(
    name: str, first: int, major: int, minor: int, title: int, color: int
) -> tuple[Prop, ...]:
    """Return the rows of a `TrendAxis`. *first* is the ID of the flag for its parts."""
    return group(
        name,
        ("shown", first, ON_OFF),
        ("major", major, Int(1, 20)),
        ("minor", minor, Int(1, 20)),
        ("grid", first + 3, ON_OFF),
        ("tick_numbers", first + 4, ON_OFF),
        ("title_shown", first + 5, ON_OFF),
        ("title", title, LanguageText(40)),
        ("title_color", color, COLOR),
    )


@dataclass(frozen=True)
class LineTrendGraph(StyledObject):
    """A graph with a line for each of its tags. C-more 9.03 calls it Line Chart.

    The panel reads the tags at a fixed interval, also while it shows another screen. `points` is the
    number of points in view, and `stored_points` the number that the panel keeps. The graph shows the last
    `points` times `interval`. The help of C-more says that the points are gone after a restart of the panel.

    `tags`, `line_names`, `line_colors`, `line_styles` and `point_styles` have a value for each line.
    `Theme.style` gives the lines colors.

    `write_ea9` refuses these, so that the graph shows the right numbers at the right times:

    - The range is not complete, or a number next to a division would be rounded.
    - `decimals` is set, and every tag holds whole numbers.
    - `interval` is above 3600 seconds, because C-more then rounds it.
    - A setting in `extra` that C-more loses or changes: a tag for a limit, an average, a log, or another
      data type than floating point.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("tags", 0xB08D, Each(TagRef(NUMERIC, needed=True, writes=False), _MOST_LINES)),
            ("line_names", 0xE69B, Each(LanguageText(40), _MOST_LINES)),
            ("line_colors", 0xB0CF, Each(COLOR, _MOST_LINES)),
            ("line_styles", 0xA699, Each(choice(TrendLine), _MOST_LINES)),
            ("point_styles", 0xA69A, Each(choice(TrendPoint), _MOST_LINES)),
            ("legend", 0x169C, ON_OFF),
            ("hide_lines", 0x11FA, ON_OFF),
        ),
        *LIMITS,
        *rows(
            ("decimals", 0x3694, Int(0, _MOST_DECIMALS)),
            ("points", 0x235C, Int(4, _MOST_POINTS)),
            ("stored_points", 0x335B, Int(10, _MOST_STORED)),
            ("sample_by", 0x269D, choice(SampleBy)),
            ("interval", 0x369E, Int(1, 65535)),
            ("interval_unit", 0x269F, choice(IntervalUnit)),
            ("trigger_tag", 0x3073, TagRef(DISCRETE, "sample_by", writes=False)),
            ("trigger_state", 0x26A0, Int(0, 1)),
            ("times", 0x1765, ON_OFF),
            ("time_format", 0x2766, choice(TrendTime)),
            ("date_format", 0x268E, choice(TrendDate)),
        ),
        *_axis("x_axis", 0x12F5, 0x32F6, 0x32F7, 0x62FB, 0x30E7),
        *_axis("y_axis", 0x12FC, 0x32FD, 0x32FE, 0x6302, 0x30E8),
        *group(
            "buttons",
            ("scroll", 0x14BE, ON_OFF),
            ("pause", 0x14BD, ON_OFF),
            ("stop", 0x1303, ON_OFF),
            ("clear", 0x1304, ON_OFF),
        ),
        *rows(
            ("record_by_tag", 0x14B1, ON_OFF),
            ("record_tag", 0x307F, TagRef(DISCRETE, "record_by_tag", writes=False)),
            ("clear_by_tag", 0x14B2, ON_OFF),
            ("clear_tag", 0x3080, TagRef(DISCRETE, "clear_by_tag", writes=False)),
            ("back_color", 0x30FC, COLOR),
            ("chart_color", 0x30C9, COLOR),
            ("chart_effect", 0x3686, EFFECT),
            ("axis_color", 0x30E6, COLOR),
            ("grid_color", 0x3126, COLOR),
            ("number_color", 0x3127, COLOR),
            ("number_font", 0x3133, FONT),
        ),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    PRESSABLE: ClassVar[bool] = True
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        (
            *("line_names", "line_colors", "line_styles", "legend"),
            *("tags", "range.minimum", "range.maximum", "decimals"),
            *("points", "interval", "interval_unit", "times", "time_format", "date_format"),
            *("back_color", "chart_color", "axis_color", "grid_color"),
            *("number_color", "number_font"),
            *("x_axis.shown", "x_axis.major", "x_axis.grid"),
            *("y_axis.shown", "y_axis.major", "y_axis.grid", "y_axis.tick_numbers"),
            *(f"buttons.{name}" for name in ("scroll", "pause", "stop", "clear")),
        )
    )
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        (
            *("stored_points", "sample_by", "trigger_tag", "trigger_state"),
            *("record_by_tag", "record_tag", "clear_by_tag", "clear_tag"),
        )
    )
    PLAIN: ClassVar[Mapping[str, object]] = {
        "point_styles": TrendPoint.NONE,
        "hide_lines": False,
        "x_axis.tick_numbers": False,
        **{f"{axis}.minor": 1 for axis in ("x_axis", "y_axis")},
        **{f"{axis}.title_shown": False for axis in ("x_axis", "y_axis")},
    }
    ARGUMENTS: ClassVar[Mapping[str, str]] = {"line_names": "tags"}
    IN_TAG: ClassVar[Mapping[str, str]] = dict.fromkeys(LIMITS_IN_TAG, "tags")
    # The data type of the numbers is always floating point. With another type, C-more 9.03 changes
    # limits that the type cannot hold, such as 4000000000 to 2147483647. It then draws the lines for the
    # changed limits. C-more does nothing else with the type, also for tags that hold whole numbers.
    FIXED: ClassVar[tuple[Property, ...]] = (Property(_DATA_TYPE, 2),)
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {
        _DATA_TYPE: "DATATYPE",
        0x235D: "AVERAGEPERSAMPLE",
        0x14E3: "LOG",
        0x24E6: "STRAGE",
        0x267E: "OPERATE",
        0x26A2: "NUMBERTYPE",
        0x280C: "BUTTONICONTYPE",
        0x3069: "SOURCENOTAGID",
        0x309B: "Y_AXISMINTAGID",
        0x309C: "Y_AXISMAXTAGID",
        0x64E4: "LOGFILENAME",
    }
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = {
        _DATA_TYPE: "C-more changes limits that this type cannot hold.",
        0x235D: "C-more 9.03 loses it, so the lines would not show an average.",
        0x14E3: "C-more turns it into an entry of the Log Manager, which pycmore cannot check.",
        0x309B: "C-more 9.03 loses the tag, so the scale would not change.",
        0x309C: "C-more 9.03 loses the tag, so the scale would not change.",
    }

    _: KW_ONLY
    tags: tuple[str | None, ...] | None = None
    line_names: tuple[str | tuple[str, ...] | None, ...] | None = None
    line_colors: tuple[int | None, ...] | None = None
    line_styles: tuple[TrendLine | None, ...] | None = None
    point_styles: tuple[TrendPoint | None, ...] | None = None
    legend: bool | None = False
    hide_lines: bool | None = False
    range: Range = field(default_factory=Range)
    decimals: int | None = None
    points: int | None = 75
    stored_points: int | None = 750
    sample_by: SampleBy | None = SampleBy.TIME
    interval: int | None = 8
    interval_unit: IntervalUnit | None = IntervalUnit.SECONDS
    trigger_tag: str | None = None
    trigger_state: int | None = None
    times: bool | None = True
    time_format: TrendTime | None = TrendTime.HOURS_24
    date_format: TrendDate | None = TrendDate.DD_MMM_YY
    x_axis: TrendAxis = field(default_factory=lambda: TrendAxis(major=5, tick_numbers=False))
    y_axis: TrendAxis = field(default_factory=lambda: TrendAxis(tick_numbers=True))
    buttons: TrendButtons = field(default_factory=TrendButtons)
    record_by_tag: bool | None = False
    record_tag: str | None = None
    clear_by_tag: bool | None = False
    clear_tag: str | None = None
    back_color: int | None = None
    chart_color: int | None = None
    chart_effect: int | None = None
    axis_color: int | None = None
    grid_color: int | None = None
    number_color: int | None = None
    number_font: Font | None = None
    label: Label = field(default_factory=Label)

    def writes(self, path: str) -> bool:
        # The button Stop turns the bit off and on.
        return bool(path == "record_tag" and self.buttons.stop) or super().writes(path)

    def is_on(self, path: str) -> bool:
        if path == "sample_by":
            return self.sample_by == SampleBy.TAG
        return super().is_on(path)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        chart = theme.setpoint.back if self.chart_color is None else self.chart_color
        colors = _ON_DARK if contrast(15, chart) > contrast(0, chart) else _ON_LIGHT
        count = range(len(self.tags or ()) or 1)
        text = theme.label.text
        found = {
            "frame": theme.frame,
            "line_colors": tuple(colors[n % len(colors)] for n in count),
            "line_styles": tuple(_STYLES[n // len(colors)] for n in count),
            "point_styles": (TrendPoint.NONE,) * len(count),
            "back_color": theme.label.back,
            "chart_color": chart,
            "axis_color": text,
            "grid_color": theme.border,
            "number_color": text,
            "number_font": theme.note_font,
        }
        for name in ("x_axis", "y_axis"):
            if getattr(self, name).title_shown is not False:
                found[f"{name}.title_color"] = text
        return found

    def ignored(self) -> dict[str, str]:
        found = {}
        if self.sample_by == SampleBy.TAG:
            why = "trigger_tag says when the trend adds a point. Leave one of them out."
            found |= dict.fromkeys(("interval", "interval_unit"), why)
        elif self.trigger_tag:
            why = "sample_by is 'time'. Leave sample_by out."
            found |= dict.fromkeys(("trigger_tag", "trigger_state"), why)
        else:
            found["trigger_state"] = "the trend has no trigger_tag. Add one, or leave it out."
        if self.times is False:
            why = "times is False. Leave one of them out."
            found |= dict.fromkeys(("time_format", "date_format"), why)
        if self.legend is False:
            found["hide_lines"] = "the check boxes are in the legend. Add 'legend': True."
        for name in ("x_axis", "y_axis"):
            if getattr(self, name).shown is False:
                why = f"{name}.shown is False. Leave one of them out."
                paths = ("major", "minor", "grid", "tick_numbers")
                found |= {f"{name}.{path}": why for path in paths}
        return found

    def language_path(self, key3: str, index: int | None = None) -> str | None:
        if key3 == "LegendsArray":
            return f"line_names[{index}]"
        if key3 == "YAxis_Label_TextArray" and index == 0:  # The second axis has the index 1.
            return "y_axis.title"
        return "x_axis.title" if key3 == "X-AxisLabelText" else super().language_path(key3, index)

    def seen_texts(self) -> dict[str, str]:
        shown = {
            "line_names": self.legend is not False,
            "x_axis.title": self.x_axis.title_shown is not False,
            "y_axis.title": self.y_axis.title_shown is not False,
        }
        texts = super().seen_texts().items()
        return {path: text for path, text in texts if shown.get(path.partition("[")[0], True)}

    def _shows_scale(self) -> bool:
        return self.y_axis.shown is not False and self.y_axis.tick_numbers is not False

    def completed(self, types: Sequence[str]) -> Self:
        """Return the object with the fields that depend on its range and on the data *types*.

        Without *types*, a tag counts as whole if the limits are whole numbers.
        """
        low, high = self.range.minimum, self.range.maximum
        if low is None or high is None or low >= high:
            return self
        whole = all(kind in WHOLE_NUMBERS for kind in types)
        whole = whole and low == int(low) and high == int(high) and not self.decimals
        values: dict[str, Any] = {}
        major = self.y_axis.major
        if major is None and self.y_axis.shown is not False:
            most = 5 if self.decimals is None else self.decimals
            major = values["y_axis.major"] = _major(low, high, whole=whole, room=most)
        if self.decimals is None and whole:
            values["decimals"] = 0
        elif self.decimals is None:
            places = _tick_places(low, high, major or 1) if self._shows_scale() else None
            fine = math.ceil(2 - math.log10(high - low) - 1e-9)  # A hundredth of the range.
            values["decimals"] = max(0, min(5, max(places or 0, fine)))
        return with_fields(self, values)

    def _types(self, project: ProjectContents) -> list[str]:
        tags = (project.tags.get(name or "") for name in self.tags or ())
        return [tag.data_type for tag in tags if tag is not None]

    def fitted(self, project: ProjectContents) -> Self:
        return super().fitted(project).completed(self._types(project))

    def problems(self, project: ProjectContents) -> Iterator[str]:
        found = [*range_problems(self.range, None)]
        yield from found
        count = len(self.tags or ())
        for path in ("line_names", "line_colors", "line_styles", "point_styles"):
            values = getattr(self, path)
            if values is not None and len(values) < count:
                yield f"{path} has {len(values)} values for {count} tags. Pass one for each tag."
        unit = self.interval_unit or IntervalUnit.SECONDS
        most = _UNITS[unit][1]
        if self.sample_by != SampleBy.TAG and (self.interval or 1) > most:
            advice = "" if unit == IntervalUnit.HOURS else " For a longer one, set interval_unit."
            yield f"interval is {self.interval}. C-more keeps at most {most} {_word(unit)}.{advice}"
        types = self._types(project)
        if found or not types:
            return
        whole = all(kind in WHOLE_NUMBERS for kind in types)
        limits = self.range.minimum or 0, self.range.maximum or 0
        if whole and self.decimals:
            low, high = (shown(_in_tag(limit, self.decimals)) for limit in limits)
            example = f"{limits[1]:.{self.decimals}f}"
            yield (
                f"decimals is {self.decimals}, and every tag holds whole numbers. C-more would show "
                f"100 as {100:.{self.decimals}f}, and not move the point. Leave decimals out. If the tag has {high} "
                f"for {example}, also pass limits=({low}, {high}). The operator then reads {high}."
            )
        elif whole and any(limit != int(limit) for limit in limits):
            yield (
                f"range is {shown(limits[0])} to {shown(limits[1])}, and every tag holds whole numbers. "
                f"Pass whole numbers.{in_build('limits')}"
            )
        elif self._shows_scale():
            obj = self.completed(types)
            major = obj.y_axis.major or 1
            needed = _tick_places(*limits, major)
            if needed is None or needed > (obj.decimals or 0):
                step = (limits[1] - limits[0]) / major
                yield (
                    f"the scale has {major} parts of {step:.7g}, and C-more would round the numbers next to "
                    "them. Choose other limits, or set y_axis.major or decimals in settings."
                )

    def _room(self, width: int, height: int) -> _Room:
        """Return what C-more 9.03 shows of the graph at this size.

        The numbers were measured with about 1400 graphs, and they can be 4 pixels too high.
        """
        used = text_edges(self.shown_frame(), self.shown_label(), groove=False)
        width, height = width - used[0], height - used[1]
        font = Lines(("",), self.number_font or DEFAULT_FONT)
        times = self.times is not False
        full = width >= 156 and height >= 111
        high = full and height >= 191
        names = self._names() if self.legend is not False else []
        rows = columns = 0
        cut = False
        if names and high and width >= 191:
            needed = max(font.width(name)[0] for name in names) * 1.03 + 52
            rows = min(_MOST_ROWS, math.ceil(len(names) / max(1, width // needed)))
            columns = math.ceil(len(names) / rows)
            rows = math.ceil(len(names) / columns)
            cut = needed > width / columns
        row = max(25, font.label_height + 5)
        # Next to the lines are half a number of the scale, and the times or the text of the cursor.
        above = below = font.size * 2 // 3 + 1
        if times:
            above = 2 * font.label_height + 2 if high else above
            below = 3 * font.size + 3
        edge = 8 if used[0] >= 32 else 4
        left = height - edge - rows * row - (_BUTTON + 1 if full and self._has_buttons() else 0)
        shows = full and left > 2 * (above + below)
        missing = []
        if not shows:
            missing += ["scale"] * self._shows_scale() + ["times"] * times
        if names and not rows:
            missing.append("legend")
        slots = width // (_BUTTON + 2) if full else 0
        middle = ["pause"] if self.buttons.pause else []
        if self.buttons.scroll is not False:
            count = 3 if slots >= 7 else 2 if slots >= 5 else 1
            middle = [*_BACK[-count:], *middle, *_FORWARD[:count]] if full else []
            missing += ["button >>|, which brings back the present"] * (count < 3 or not full)
        elif not full:
            missing += ["button Pause"] * len(middle)
            middle = []
        sides = [name for name in ("stop", "clear") if getattr(self.buttons, name)]
        fitting = max(0, slots - 7) // 2
        missing += [f"button {name.title()}" for name in sides[fitting:]]
        buttons = (*middle,), (*sides[:fitting],)
        return _Room(tuple(missing), cut, shows, rows, columns, row, above, below, buttons)

    def _flaw(self) -> str | None:
        """Return what C-more leaves out because the graph is too small, and what helps."""
        room = self._room(self.rect.width, self.rect.height)
        if room.fits:
            return None
        found = [f"C-more has no room for its {_joined(room.missing)}."] if room.missing else []
        found += ["C-more cuts names in the legend."] if room.cut else []
        return " ".join((*found, self._advice(room)))

    def _advice(self, room: _Room) -> str:
        """Return the first height or width that shows everything, or what the caller can leave out."""
        width, height = self.rect.width, self.rect.height
        panel = PANEL_7IN if self.from_call is None else self.from_call[1].panel
        top = TITLE_HEIGHT if self.rect.y >= TITLE_HEIGHT else 0
        widest, highest = panel.width - 2 * _LEAST_PADDING, panel.height - top - 2 * _LEAST_PADDING
        spare = 2 * ((SMALL_GAP if panel.small else GAP) - _LEAST_PADDING)
        high = next((h for h in range(height, highest + 1) if self._room(width, h).fits), None)
        wide = next((w for w in range(width, widest + 1) if self._room(w, height).fits), None)
        for size, most, side in ((high, highest, "high"), (wide, widest, "wide")):
            if size is not None:
                tight = " Pass a smaller padding= to screen()." if size > most - spare else ""
                return f"Make it {size} pixels {side}.{tight}"
        if width < widest and height < highest and self._room(widest, highest).fits:
            return "Make it wider and higher."
        buttons = [part for part in room.missing if part.startswith("button")]
        others = len(room.missing) > len(buttons)
        parts = ["its label"] * bool(others and self.shown_label())
        parts += ["some lines"] * bool((others or room.cut) and len(self.tags or ()) > 1)
        parts += ["some buttons"] * bool(buttons)
        ways = [f"leave out {' or '.join(parts)}"] if parts else []
        return _choices(*ways, *["use shorter names"] * room.cut, "use a larger panel")

    def standard_height(self, height: int, project: ProjectContents) -> int:
        """Return the least height that shows every part, or the body of a 4 inch panel."""
        if height < _HEIGHT:
            # A legend can need more than the body of the panel. Only a label that is higher than one line
            # in Arial 12 adds height.
            higher = range(_SMALL_HEIGHT, _LARGEST if super().standard_height(0, project) else 0)
            shown = (h for h in higher if self._room(_HALF_SCREEN, h).shows)
            return next(shown, _SMALL_HEIGHT)
        # Some parts need more width, and no height shows them.
        missing = self._room(_HALF_SCREEN, _LARGEST).missing
        sizes = range(height, _LARGEST)
        return next((h for h in sizes if self._room(_HALF_SCREEN, h).missing == missing), height)

    def guess(self) -> str | None:
        if self.sample_by == SampleBy.TAG and self.times is not False:
            return "The times depend on trigger_tag."
        types = self._types(ProjectContents(self.known_tags, None))
        unknown = len(types) < len(self.tags or ())
        if unknown and self.completed(types) != self.completed((TagDataType.FLOATING_PT_32,)):
            return "With a Floating_PT_32 tag, the scale has other numbers."
        return None

    def face(self, state: str) -> Face:
        # The frame and the background. `draw` adds the graph.
        font = self.number_font or DEFAULT_FONT
        return Face(Lines(("",), font), ValueStyle(back_color=self.back_color))

    def draw(self, canvas: Canvas, state: str) -> None:
        obj = self.completed(self._types(ProjectContents(self.known_tags, None)))
        rect, room = obj.rect, obj._room(obj.rect.width, obj.rect.height)
        box = draw_control(canvas, rect, obj.shown_frame(), obj.shown_label(), obj.face(state))
        lines = Lines(("",), obj.number_font or DEFAULT_FONT)
        low, high = obj.range.minimum or 0, obj.range.maximum or 100
        major = max(1, obj.y_axis.major or 1) if obj.y_axis.shown is not False else 1
        scale = [
            f"{high - n * (high - low) / major:,.{obj.decimals or 0}f}" for n in range(major + 1)
        ]
        inside = box.inset(3, 3, 3, 3)
        if room.rows:
            legend = Box(box.x, box.bottom - room.rows * room.row, box.width, room.rows * room.row)
            obj._draw_legend(canvas, legend, room, lines)
            inside = inside.inset(0, 0, 0, legend.height)
        if any(room.buttons):
            inside = inside.inset(0, 0, 0, _BUTTON + 1)
            _draw_buttons(canvas, Box(box.x, inside.bottom, box.width, _BUTTON), room)
        plot = inside
        if room.shows:
            wide = (
                math.ceil(max(lines.width(text)[0] for text in scale)) if obj._shows_scale() else 0
            )
            plot = inside.inset(wide + 9 if wide else 0, room.above, 0, room.below)
        if plot.width > 0 and plot.height > 0:
            obj._draw_lines(canvas, plot, major)
        color = obj.number_color or 0
        if room.shows and obj._shows_scale():
            for n, text in enumerate(scale):
                y = plot.y + n * plot.height // major - lines.line_height // 2
                numbers = Box(inside.x, y, plot.x - inside.x - 6, lines.line_height)
                add_text(canvas, replace(lines, lines=(text,)), numbers, color, 5, checked=True)
        if room.shows and obj.times is not False:
            # Without these settings, C-more takes 10 points, one each minute.
            seconds = (obj.points or 10) * (obj.interval or 60)
            seconds *= _UNITS[obj.interval_unit or IntervalUnit.SECONDS][0]
            begin = _EXAMPLE - timedelta(seconds=seconds)
            strip = Box(plot.x - PAD, plot.bottom + 12, plot.width + 2 * PAD, 2 * lines.line_height)
            for when, side in ((begin, Alignment.LEFT), (_EXAMPLE, Alignment.RIGHT)):
                texts = (
                    when.strftime(_TIMES[obj.time_format or TrendTime.HOURS_12]),
                    when.strftime(_DATES[obj.date_format or TrendDate.DD_MMM_YY]).upper(),
                )
                add_text(canvas, replace(lines, lines=texts), strip, color, side, checked=True)
        for flaw in filter(None, (obj._flaw(), *obj._title_flaws(plot, inside.height))):
            canvas.flag(flaw, box.x, box.y, box.width, box.height)

    def _title_flaws(self, plot: Box, height: int) -> Iterator[str | None]:
        """Yield what is wrong with the title of each axis, if the chart is in *plot*.

        *height* is that of the graph without its legend and its buttons.
        """
        # In C-more, the chart was up to 10 pixels narrower than *plot*, and up to 39 pixels higher. So each axis
        # has the most pixels that it can have, and the least.
        for name, side, (most, sure), size in (
            ("x_axis", "wide", (plot.width, plot.width - 10), self.rect.width),
            ("y_axis", "high", (height, plot.height), self.rect.height),
        ):
            axis: TrendAxis = getattr(self, name)
            if axis.title_shown is False or not axis.title:
                continue
            title = text_lines(axis.title, self.number_font)
            yield font_flaw(title, micro=False)
            if self._flaw():
                continue  # Without room for its scale, *plot* is not the place of the chart.
            # C-more breaks a title that is longer than its axis into two lines, and cuts both.
            wide, least = max(title.text_width(line, micro=False) for line in title.lines)
            if least > most:
                yield (
                    f"C-more cuts off the title {title.lines[0]!r} of an axis, which needs {math.ceil(wide)} "
                    f"pixels and has at most {max(most, 0)}. Make it at least {size + math.ceil(wide) - sure} "
                    f"pixels {side}, or use a shorter title."
                )

    def _has_buttons(self) -> bool:
        buttons = self.buttons
        return buttons.scroll is not False or bool(buttons.pause or buttons.stop or buttons.clear)

    def _names(self) -> list[str]:
        """Return the names in the legend, in the first language."""
        names = self.line_names or ()
        return [(name[0] if isinstance(name, tuple) else name) or "" for name in names]

    def _pens(self) -> Iterator[tuple[str, str]]:
        """Yield the color of each line and the attributes that give it its width and its dashes."""
        for n in range(len(self.tags or ()) or 1):
            color = (self.line_colors or ())[n : n + 1] or (0,)
            style = ((self.line_styles or ())[n : n + 1] or (1,))[0] or 1
            dash = ("", ' stroke-dasharray="6 4"', ' stroke-dasharray="2 3"')[(style - 1) % 3]
            yield hex_color(color[0] or 0), f'stroke-width="{1 if style < 4 else 2}"{dash}'

    def _draw_lines(self, canvas: Canvas, plot: Box, major: int) -> None:
        """Draw the chart with its grid, and an example of each line."""
        back = WHITE if self.chart_color is None else self.chart_color
        canvas.out.append(rect_element(plot, hex_color(back)))
        grid = f'stroke="{hex_color(self.grid_color or 0)}" stroke-dasharray="3 2"'
        if self.y_axis.shown is not False and self.y_axis.grid is not False:
            for n in range(major):
                y = plot.y + n * plot.height // major
                canvas.out.append(f'<path d="M{plot.x} {y}h{plot.width}" {grid}/>')
        if self.x_axis.shown is not False and self.x_axis.grid is not False:
            count = self.x_axis.major or 1
            for n in range(1, count + 1):
                x = plot.x + n * plot.width // count
                canvas.out.append(f'<path d="M{x} {plot.y}v{plot.height}" {grid}/>')
        axis = hex_color(self.axis_color or 0)
        canvas.out.append(
            f'<path d="M{plot.x} {plot.y}v{plot.height}h{plot.width}" fill="none" stroke="{axis}"/>'
        )
        pens = list(self._pens())
        for n, (color, pen) in enumerate(pens):
            middle = (n + 1) / (len(pens) + 1)
            places = [
                (
                    plot.x + at * plot.width / 40,
                    plot.y + plot.height * (middle + 0.08 * math.sin(at / 5 + n)),
                )
                for at in range(41)
            ]
            path = " ".join(f"{decimal(x)},{decimal(y)}" for x, y in places)
            canvas.out.append(f'<polyline points="{path}" fill="none" stroke="{color}" {pen}/>')

    def _draw_legend(self, canvas: Canvas, legend: Box, room: _Room, lines: Lines) -> None:
        back = WHITE if self.chart_color is None else self.chart_color
        canvas.out.append(rect_element(legend, hex_color(back)))
        width = legend.width // room.columns
        for n, (name, (color, pen)) in enumerate(zip(self._names(), self._pens(), strict=False)):
            x = legend.x + n % room.columns * width
            y = legend.y + n // room.columns * room.row
            canvas.out.append(f'<path d="M{x + 3} {y + room.row // 2}h22" stroke="{color}" {pen}/>')
            number = (self.line_colors or ())[n : n + 1] or (0,)
            text = Box(x + 26, y, width - 26, room.row)
            named = replace(lines, lines=(name,))
            add_text(canvas, named, text, number[0] or 0, Alignment.LEFT, checked=True)


def _draw_buttons(canvas: Canvas, strip: Box, room: _Room) -> None:
    pitch = _BUTTON + 2
    middle, sides = room.buttons
    left = strip.x + (strip.width - len(middle) * pitch) // 2
    places = [(left + n * pitch, name) for n, name in enumerate(middle)]
    places += [(strip.right - n * pitch, name) for n, name in enumerate(sides, 1)]
    for x, name in places:
        button = Box(x, strip.y, _BUTTON, _BUTTON)
        canvas.out.append(rect_element(button, hex_color(12)))
        canvas.out.append(stroke_element(button, "#808080"))
        canvas.out.append(
            f'<path d="{_ICONS[name]}" transform="translate({x + 15} {strip.y + 15})" fill="none" '
            'stroke="#000000" stroke-width="2"/>'
        )


def _in_tag(value: float, places: int) -> float:
    """Return the number in a tag that counts in tenths, or in smaller parts, for *value*."""
    number = Fraction(str(value)) * 10**places
    return int(number) if number.denominator == 1 else float(number)


def _word(unit: IntervalUnit) -> str:
    return unit.name.lower()


def _plan(seconds: float) -> tuple[int, int, IntervalUnit]:
    """Return the points, the interval and its unit that show the last *seconds*.

    A time that no number of points divides gets a longer interval, so that the graph covers it all.
    """
    whole = math.ceil(seconds - 1e-6)
    found = [
        (count * step * size, -count, step, unit)
        for count in range(min(_LEAST_POINTS, whole), min(_MOST_POINTS, whole) + 1)
        for unit, (size, longest) in _UNITS.items()
        if (step := math.ceil(whole / (count * size))) <= longest
    ]
    _, count, step, unit = min(found)
    return -count, step, unit


def _set_time(call: Call, minutes: object) -> None:
    """Set the points and the interval of *call* so that it shows the last *minutes*."""
    given = call.given
    longest = _MOST_POINTS * 168 * 60
    points = 60
    wanted = 10 if minutes is None else minutes
    few = False
    instead = [name for name in ("interval", "trigger_tag") if name in given]
    if instead:
        if minutes is not None:
            reason = f"Leave it out, or leave {instead[0]!r} out of settings."
            call.wrong("minutes", minutes, reason)
        call.default("points", points)
    elif not is_number(wanted) or not isinstance(wanted, int | float) or wanted <= 0:
        call.wrong("minutes", minutes, "Pass a number of minutes.")
    elif not 10 <= wanted * 60 <= longest * 60:
        reason = f"C-more can show 10 seconds to {longest} minutes, which is 99 weeks."
        call.wrong("minutes", minutes, reason)
    else:
        points, step, unit = _plan(wanted * 60)
        fields = {"points": points, "interval": step, "interval_unit": unit}
        call.set("minutes", wanted, fields)
        few = wanted <= _FEW_MINUTES
    if "trigger_tag" in given:
        call.default("sample_by", SampleBy.TAG)
        call.default("trigger_state", 1)
    chosen = call.setting("points")
    # `place` reports a wrong number.
    seen = chosen if type(chosen) is int and 4 <= chosen <= _MOST_POINTS else points
    step, unit = call.setting("interval"), call.setting("interval_unit", IntervalUnit.SECONDS)
    if type(step) is int and unit is IntervalUnit.SECONDS:
        few = few or seen * step <= 60 * _FEW_MINUTES
    if few and call.setting("times", True) is not False:
        call.default("time_format", TrendTime.HOURS_24_SECONDS)
    # Without the buttons, nobody can get back from the stored points to the present.
    scroll = call.setting("buttons.scroll", True) is not False
    call.default("stored_points", max(10, seen * 10 if scroll else seen))
    stored = call.setting("stored_points")
    if type(stored) is int and 10 <= stored < seen:
        call.warnings.append(
            f"keeps {stored} points and has room for {seen}, so its lines never fill it. Set stored_points "
            f"to {seen} or more."
        )
    if not scroll:
        call.warnings.append(
            "has no scroll buttons. An operator can still drag the lines to the past, and then nothing "
            "brings back the present. Leave buttons.scroll out of settings."
        )


@adds(
    LineTrendGraph,
    size=(None, _HEIGHT),
    small=(None, _SMALL_HEIGHT),
    prefix="TR",
    forms=(("tag",), ("tags",)),
)
def trend(
    label: str | None = None,
    *,
    tag: object = None,
    tags: Sequence[object] | Mapping[Any, str] | None = None,
    limits: tuple[float, float],
    minutes: float | None = None,
    decimals: int | None = None,
    **common: Unpack[Common[TrendSettings]],
) -> None:
    """Add a graph of the last *minutes* of a number, with *label* above it:

        trend("Level", tag="Level", limits=(0, 100))
        trend("Temperatures", limits=(0, 120), minutes=60, tags={
            "Boiler_PV": "Boiler", "Supply_PV": "Supply", "Return_PV": "Return",
        })

    Pass *tag* for one line, or *tags* for up to 16. A dict has the name of each line for the legend. With a
    list, the names are those of the tags. Each tag must hold a number.

    All lines share the scale, which goes from the first to the last number of *limits*. A line leaves the
    graph while its number is outside. For a line at a limit, add a tag that holds the limit.

    The scale shows the number in the tag. So for a tag that holds 505 for 50.5, pass ``limits=(0, 1000)`` for
    0 to 100. The operator then reads 1000 for 100.0. *decimals* is the number of digits after the point, for a
    Floating_PT_32 tag. It is an error if every tag holds whole numbers.

    *minutes* is 10 if you leave it out. It can be 10 seconds, as in ``minutes=1 / 6``, up to 99 weeks. The panel
    reads the tags 50 to 99 times in that time, but at most once a second. A change that is shorter than
    that can be missing. In place of *minutes*, *settings* can have one of these. The graph then shows 60
    points, or as many as ``"points"`` says.

    - ``"interval"`` is the time between two points, in seconds.
    - ``"trigger_tag"`` is a Discrete tag that adds a point each time that it turns on. With
      ``"trigger_state": 0``, it adds one each time that it turns off.

    These *settings* were tried in C-more's simulator, and not on a panel:

    - ``"record_tag"`` is a Discrete tag. **The panel records only while it is on.** The button Stop turns it off
      and on too.
    - ``"clear_tag"`` is a Discrete tag that removes all the numbers when it turns on. While ``"record_tag"`` is
      off, the old lines can stay in view until the panel records again.
    - ``"hide_lines": True`` adds a check box for each line to the legend. With it, the operator hides the line.

    The guide describes the buttons, and what the panel records. Only the button ``>>|`` brings back the present
    after an operator dragged the lines, so keep the scroll buttons.

    The graph is 240 pixels high, or more if its legend needs that. On a 4 inch panel it is 196 pixels high.
    If it is too small, C-more leaves out the legend, or the scale and the times, or some buttons. pycmore then
    warns and says what helps, and the preview leaves out the same parts.
    """
    # An error names the trend by its label, which can also come from `settings`.
    settings = common.get("settings")
    in_settings = settings.get("label") if isinstance(settings, Mapping) else None
    call = Call("trend", in_settings if label is None else label, common, label=label)
    form = call.form(tag=tag, tags=tags)
    if form == ("tag",):
        name = call.tag(tag, path="tags", array=True)
        call.default("line_names", (name,) if name else None)
    elif form == ("tags",):
        names = call.tags(tags, "tags", *(("line_names",) if isinstance(tags, Mapping) else ()))
        if len(set(names or ())) < len(names or ()):
            call.wrong("tags", tags, "It has a tag two times. Pass each tag one time.")
        if len(names or ()) > _MOST_LINES:
            reason = f"A trend has at most {_MOST_LINES} lines. Add another trend for the others."
            call.wrong("tags", tags, reason)
            names = None
        if names and not isinstance(tags, Mapping):
            call.default("line_names", names)
        call.default("legend", len(names or ()) > 1)
    set_limits(call, limits)
    if digit_count(call, "decimals", decimals, 0, _MOST_DECIMALS) is not None:
        call.set("decimals", decimals, {"decimals": decimals})
    _set_time(call, minutes)
    call.place("reading", parts=None)
