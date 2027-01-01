"""The trends, which draw the last minutes of one or more tags as lines."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction
from functools import lru_cache
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from ...tags import TagDataType
from .. import _blocks
from .._arguments import in_build
from .._calls import NAME_LENGTH, Call, Common, adds
from .._draw import (
    DEFAULT_FONT,
    PAD,
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    TextFlaw,
    add_text,
    decimal,
    draw_control,
    font_flaw,
    hex_color,
    rect_element,
    size_flaws,
    stroke_element,
    text_edges,
    text_lines,
    text_room,
)
from .._fonts import Font, FontName
from .._micro import SCALE_FONT, TYPES
from .._object import (
    Label,
    ProjectContents,
    Shows,
    StyledObject,
    ValueStyle,
    Whole,
    get_field,
    is_from_ea9,
    reason_for,
    with_fields,
)
from .._palette import contrast
from .._panels import PANEL_7IN, PANEL_EA3_4IN, PanelSize
from .._records import Property
from .._rect import Rect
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
    Frame,
    Int,
    LabelAlignment,
    LabelPosition,
    LanguageText,
    Prop,
    TagRef,
    choice,
    group,
    rows,
)
from .._sizes import GAP, SMALL_GAP, TITLE_HEIGHT
from .._values import first_text, shown, word_list
from .._warned import NAME as OBJECT
from .._warned import Flaw
from ._scales import LIMITS, _choices, _major, _tick_places
from .numbers import (
    LIMITS_IN_TAG,
    Range,
    digit_count,
    is_number,
    range_problems,
    set_limits,
)
from .texts import label_height, label_text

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

    On a CM5, an operator can always drag the lines to the past, and only the buttons of `scroll` bring back the
    present. In the simulator of the EA9 editor, the buttons are above the lines, and only they go to the past.
    After `pause`, the lines stay in the past there until somebody presses a button of `scroll`.

    `pause` stops only the picture. `stop` also stops the recording, and the lines then have a gap. `clear` removes
    every point.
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
# A C-more Micro has no dashes, so each of its 8 lines needs a color of its own.
_MORE_ON_LIGHT, _MORE_ON_DARK = (49, 77), (31, 77)

_DATA_TYPE = 0x267D
_FLOATING = 2  # Of the other types, 0 is for signed numbers and 1 for unsigned ones.
_KEPT_LIMITS: Mapping[Any, tuple[int, int]] = {
    0: WHOLE_NUMBERS[TagDataType.SIGNED_INT_32],
    1: WHOLE_NUMBERS[TagDataType.UNSIGNED_INT_32],
}
"""The limits that C-more does not change, by the Data Type of the graph. All of them are whole numbers."""
# In EA1-PGM, the switch of a scale that takes its ends from two tags, and those tags.
_DYNAMIC, _RANGE_TAGS = 0x1353, (0x3078, 0x3079)
_MICRO_LINES = 8
_MICRO_POINTS, _MICRO_LEAST_POINTS = 24, 13
_MICRO_LEAST = 4  # The fewest points of a graph. A CM5 has the same limit.
_MICRO_INTERVAL = 32767  # The longest interval in the dialog of EA1-PGM, in every unit.
_MICRO_ROOM = 128, 64
"""The least size without the label. If the graph is smaller, a C-more Micro leaves out the scale and its marks."""
_NO_SCALE = "show no scale"  # Only a larger graph helps.
_LETTER, _LETTER_HEIGHT = 6, 8  # The pixels of a character of a title there.
_NOT_THERE = "\u00b0\u00b5\u03a9"
"""The characters that the simulator of an EA3-T4CL did not show in a title: degree, micro and ohm."""
_MOVED_FONT = 10  # The points of the numbers on a CM5, for a graph from a C-more Micro.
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
    strip: int = 0
    """The height of all names below the graph on a C-more Micro. It is less than their rows need if they do not fit."""

    @property
    def fits(self) -> bool:
        """Whether C-more shows everything."""
        return not self.missing and not self.cut


def _half_number(font: Lines) -> int:
    """Return how far a number of the scale can stand above the chart."""
    return font.size * 2 // 3 + 1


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

    EA1-PGM calls the type Real Time Graph. A C-more Micro reads the tags only while it shows the screen, so
    the graph is empty each time that the screen opens. The first point is at the left edge. A full graph shows
    the last ``points - 1`` times `interval`. It has 4 to 24 points and at most 8 lines. A line stays at the edge
    of the graph while its number is outside the range. The type has no names for the lines there, so `parts`
    adds a `StaticText` for each.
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
    MICRO_REST: ClassVar[int | None] = None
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
        # The defaults of EA1-PGM: a black title and one color behind the chart.
        **{f"{axis}.title_color": 0 for axis in ("x_axis", "y_axis")},
        "chart_effect": 0,
    }
    ARGUMENTS: ClassVar[Mapping[str, str]] = {"line_names": "tags"}
    IN_TAG: ClassVar[Mapping[str, str]] = dict.fromkeys(LIMITS_IN_TAG, "tags")
    # The data type of the numbers is always floating point. With another type, C-more 9.03 changes
    # limits that the type cannot hold, such as 4000000000 to 2147483647. It then draws the lines for the
    # changed limits. C-more does nothing else with the type, also for tags that hold whole numbers.
    FIXED: ClassVar[tuple[Property, ...]] = (Property(_DATA_TYPE, _FLOATING),)
    # In the simulator of an EA3-T4CL, the scale was right with this type for every tag. With the type for
    # unsigned numbers, it showed 7196 for -100.
    MICRO_FIXED: ClassVar[tuple[Property, ...]] = FIXED
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {
        _DATA_TYPE: "DATATYPE",
        # The names of EA1-PGM. Its dialog calls the first one Dynamic Range.
        **{_DYNAMIC: "Range", 0x3078: "LowTag", 0x3079: "HighTag"},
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
        _DYNAMIC: "The scale then takes its ends from two tags, and pycmore writes only numbers for them.",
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
        dark = contrast(15, chart) > contrast(0, chart)
        colors = _ON_DARK if dark else _ON_LIGHT
        count = range(len(self.tags or ()) or 1)
        text = theme.label.text
        if self.micro:
            # The numbers and the titles are on the chart there.
            colors += _MORE_ON_DARK if dark else _MORE_ON_LIGHT
            text = theme.setpoint.text if self.chart_color is None else 15 if dark else 0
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

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        if self._shows_scale():
            yield "tags", Shows.IN_TAG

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
        # An object from a file can have the setting in `extra`, such as one that the file has twice.
        paths, held = {prop.path: prop.id for prop in self.SETTINGS}, {i.id for i in self.extra}
        return with_fields(self, {p: value for p, value in values.items() if paths[p] not in held})

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        if not project.micro:
            return self._from_ea9(project)
        ids = [item.id for item in self.extra]
        fields: dict[str, Any] = {}
        notes: list[tuple[str, object, str]] = []
        dropped: set[int] = set()
        kind = next((item.value for item in self.extra if item.id == _DATA_TYPE), 0)
        if ids.count(_DATA_TYPE) < 2 and kind in (0, 1, _FLOATING):
            dropped.add(_DATA_TYPE)
            if kind == 1:
                why = "pycmore writes 2, for floating point. Only numbers below 0 look different on the scale."
                notes.append((self.EXTRA_NAMES[_DATA_TYPE], kind, why))
            if self.decimals and kind != _FLOATING:
                why = "It has no effect, because the numbers of the scale are whole."
                notes.append(("decimals", self.decimals, why))
            if kind != _FLOATING:
                fields["decimals"] = 0
            elif self.decimals is None:
                fields["decimals"] = 2
        if Property(_DYNAMIC, True) not in self.extra:
            dropped |= {_DYNAMIC, *_RANGE_TAGS}
            why = "It has no effect, because Dynamic Range is off."
            tags = [item for item in self.extra if item.id in _RANGE_TAGS]
            notes += [(self.EXTRA_NAMES[item.id], item.value, why) for item in tags]
        # EA1-PGM leaves out the color of a line if it is 16 times the position of the line.
        colors = (*(self.line_colors or ()), *(None,) * len(self.tags or ()))
        count = max(len(self.tags or ()), len(self.line_colors or ()))
        fields["line_colors"] = (
            tuple(n * 16 % 128 if c is None else c for n, c in enumerate(colors[:count])) or None
        )
        for path, title in (("x_axis", "X Axis"), ("y_axis", "Y Axis")):
            axis: TrendAxis = getattr(self, path)
            if axis.title is None and axis.title_shown is not False:
                fields[f"{path}.title"] = title
        if self.sample_by == SampleBy.TAG and self.trigger_state is None:
            fields["trigger_state"] = 0
        # A setting stays in `extra` if no field can hold its value.
        paths = {prop.path: prop.id for prop in self.SETTINGS}
        fields = {path: value for path, value in fields.items() if paths[path] not in ids}
        extra = tuple(item for item in self.extra if item.id not in dropped)
        obj = with_fields(replace(self, extra=extra), fields)
        # `write_micro` refuses a value without an effect. EA1-PGM saves some, such as the interval of a graph with a
        # trigger tag.
        reasons, blank = obj.ignored(), type(self)(self.name, self.rect)
        usual = TYPES[type(self).__name__].defaults
        for prop in self.SETTINGS:
            why, value = reason_for(prop.path, reasons), get_field(obj, prop.path)
            if why is not None and obj.asks_for(prop, value):
                obj = with_fields(obj, {prop.path: None})
                # Nobody asked for a default of EA1-PGM or of this class.
                if value not in (usual.get(prop.id), get_field(blank, prop.path)):
                    notes.append((prop.path, value, f"It has no effect, because {why}"))
        return obj, notes

    def _from_ea9(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        """Return what `as_read` does for an EA9 panel."""
        obj, notes = super().as_read(project)
        # The editor stores 16 names and styles, also for one line.
        count = len(obj.tags or ())
        lines = {
            path: values[:count]
            for path in ("line_names", "line_styles", "point_styles")
            if count and (values := getattr(obj, path)) is not None
        }
        if any(map(first_text, (obj.line_names or ())[count:])):
            notes = [*notes, ("line_names", obj.line_names, f"The trend has only {count} lines.")]
        obj = replace(obj, **lines)
        found = [item for item in obj.extra if item.id == _DATA_TYPE]
        kind = found[0].value if len(found) == 1 else None
        ends = [end for end in (obj.range.minimum, obj.range.maximum) if end is not None]
        lowest, highest = _KEPT_LIMITS.get(kind, (1, 0))
        if len(ends) < 2 or any(end % 1 or not lowest <= end <= highest for end in ends):
            return obj, notes
        # C-more keeps these limits, and shows no decimals.
        why = "pycmore writes 2, for floating point. The graph looks the same."
        if kind == 1:
            why = "pycmore writes 2, for floating point. Only numbers below 0 can look different."
        notes = [*notes, (self.EXTRA_NAMES[_DATA_TYPE], kind, why)]
        if obj.decimals:
            why = "It has no effect, because the numbers of the scale are whole."
            notes.append(("decimals", obj.decimals, why))
        extra = tuple(item for item in obj.extra if item.id != _DATA_TYPE)
        return replace(obj, extra=extra, decimals=0), notes

    def moved_to_cm5(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        types, count = self._types(project), len(self.tags or ())
        points, interval, unit, why_points = self._moved_time()
        fields: dict[str, Any] = {
            "frame": Frame.NONE,
            "points": points,
            "interval": interval,
            "interval_unit": unit,
            "stored_points": points * 10,
            "buttons.scroll": True,
            "line_styles": (TrendLine.THIN_SOLID,) * count or None,
            "point_styles": (TrendPoint.NONE,) * count or None,
            "back_color": self.chart_color,
            **dict.fromkeys(("grid_color", "number_color"), self.axis_color),
        }
        reasons = dict.fromkeys(("points", "interval", "interval_unit"), why_points)
        if self.decimals and types and all(kind in WHOLE_NUMBERS for kind in types):
            fields["decimals"] = None
            reasons["decimals"] = "The tags hold whole numbers, so the scale has none either."
        obj = with_fields(self, fields)
        if types and not [*range_problems(self.range, None)] and obj._rounded(types):
            why = "The numbers of the scale were rounded. pycmore chooses other divisions."
            for path in ("y_axis.major", "decimals"):
                if obj._rounded(types):
                    reasons[path] = why
                    obj = with_fields(obj, {path: None})
        changes = ((path, get_field(self, path), why) for path, why in reasons.items())
        notes = [each for each in changes if get_field(obj, each[0]) != each[1] is not None]
        if (points, interval) == (self.points, self.interval):
            # The CM5 shows one interval more.
            notes.append(("points", points, why_points))
        return obj, notes

    def _moved_time(self) -> tuple[int, int | None, IntervalUnit | None, str]:
        """Return the points, the interval and its unit with which a CM5 shows the same time, and the reason."""
        points, unit = self.points or 10, self.interval_unit or IntervalUnit.SECONDS
        if self.sample_by == SampleBy.TAG:
            why = (
                "On a CM5, the same number of points shows one reading more. pycmore removes one point, so the "
                "graph shows as many readings."
            )
            if points <= _MICRO_LEAST:
                why = f"The graph shows one reading more, because a CM5 has at least {_MICRO_LEAST} points."
            return max(_MICRO_LEAST, points - 1), self.interval, self.interval_unit, why
        interval, (size, longest) = self.interval or 1, _UNITS[unit]
        if points > _MICRO_LEAST and interval <= longest:
            why = (
                "On a CM5, the same number of points shows one interval more. pycmore removes one point, so the "
                "graph shows the same time."
            )
            return points - 1, self.interval, self.interval_unit, why
        # The time, and then the fewest points for which a CM5 can have the interval.
        total = (points - 1) * interval * size
        choices = (
            (count, total // count // each, kind)
            for count in range(max(_MICRO_LEAST, points - 1), _MOST_POINTS + 1)
            for kind, (each, most) in _UNITS.items()
            if total % (count * each) == 0 and total // count // each <= most
        )
        same = "The graph shows the same time."
        if found := next(choices, None):
            count, number, kind = found
            why = f"A CM5 has at least {_MICRO_LEAST} points, and one interval for each. {same}"
            if interval > longest:
                why = f"The longest interval of a CM5 is {longest} {_word(unit)}. {same}"
            return count, number, kind, why
        # No interval gives exactly the same time. A graph of more weeks than a CM5 can show gets the most.
        each, most = _UNITS[IntervalUnit.HOURS]
        count = max(_MICRO_LEAST, points - 1, min(_MOST_POINTS, math.ceil(total / each / most)))
        fits = (k for k, (each, most) in _UNITS.items() if total <= count * each * most)
        kind = next(fits, IntervalUnit.HOURS)
        number = min(_UNITS[kind][1], math.ceil(total / count / _UNITS[kind][0]))
        shows = f"{shown(count * number)} {_word(kind)}"
        why = f"A CM5 has no interval for exactly the same time. The graph shows {shows}."
        return count, number, kind, why

    def grown(self, across: Fraction, down: Fraction) -> Self:
        # EA1-PGM has a font of its own for the numbers.
        size = max(_MOVED_FONT, int(_MOVED_FONT * min(across, down)))
        return replace(self, number_font=self.number_font or Font(FontName.ARIAL, size))

    def moved_flaw(self) -> str | None:
        found = self._left_out(self._room(self.rect.width, self.rect.height))
        return " ".join(f"{each}." for each in found) or None

    def parts(self) -> tuple[StyledObject, ...]:
        if not self.micro:
            return (self,)
        graph, *texts = self._graph_and_names()
        cut = [text for text in texts if _is_cut(text)]
        flaws: tuple[TextFlaw, ...] = ()
        if len(cut) == 1:
            name = text_lines(cut[0].content.text, None).lines
            flaws = (TextFlaw.of(f"C-more has no room for the name {' '.join(name)!r} of a line"),)
        elif cut:
            many = f"C-more has no room for {len(cut)} of the names of its lines"
            flaws = (TextFlaw.of(many),)
        whole = Whole(self.rect, self.way_to_fit(micro=True), flaws)
        return tuple(replace(part, whole=whole) for part in (graph, *texts))

    def _graph_and_names(self) -> Iterator[Any]:
        """Yield the graph without the names of its lines, and then a text for each name, all in the rectangle."""
        room, rect = self._room(self.rect.width, self.rect.height), self.rect
        inside = Rect(rect.x, rect.y, rect.width, max(1, rect.height - room.strip))
        yield replace(self, rect=inside, line_names=None, legend=False, number_font=None)
        names, wide = self._shown_names(), rect.width // room.columns
        for n, name in enumerate(names):
            row, column = divmod(n, room.columns)
            last = column == room.columns - 1 or n == len(names) - 1
            x = rect.x + column * wide
            top, end = (room.strip * edge // room.rows for edge in (row, row + 1))
            y = rect.bottom - room.strip + top
            place = Rect(x, y, rect.right - x if last else wide, max(1, end - top))
            color = ((self.line_colors or ())[n : n + 1] or (0,))[0]
            text = label_text(self, self._name_label(name, color), place)
            yield replace(text, name=f"{self.name[: NAME_LENGTH - 6]}_Line{n + 1}")

    def _misfits(self, width: int, height: int, *, careful: bool = False) -> Iterator[str]:
        """Yield what helps, besides another size, for each thing that does not fit at this size.

        This is for a C-more Micro. The size is that of the graph and the names together. pycmore only estimates
        the width of a text there. So if *careful*, a text also counts if C-more could show the whole of it.
        """
        rect = Rect(self.rect.x, self.rect.y, width, height)
        parts = replace(self, rect=rect)._graph_and_names()
        graph = next(parts)
        for _, each in graph.languages():
            yield from (way for _, way in each._chart_flaws() if way)
            canvas = Canvas(micro=True, way="-")
            draw_control(canvas, each.rect, Frame.NONE, each.shown_label(), each.face("off"))
            label = each.shown_label()
            lines = text_lines(label.text if label else "", label and label.font, kerned=False)
            needed = max(lines.text_width(line, micro=True)[0] for line in lines.lines)
            if canvas.flaws or (careful and needed > width):
                yield "use a shorter label"
        room = self._room(width, height)
        shorter = room.strip == room.rows * room.row
        for text in parts:
            if _is_cut(text, careful=careful):
                yield "use shorter names" if shorter else "leave out some lines"

    def way_to_fit(self, *, micro: bool) -> str | None:
        """Return the change after which a C-more Micro shows all of the graph and its names, or None if it does."""
        if not micro:
            return None
        if not self.micro:
            return replace(self, micro=True).way_to_fit(micro=True)
        panel = PANEL_EA3_4IN if self.from_call is None else self.from_call[1].panel
        types = self._types(ProjectContents(self.known_tags, None))
        return _way_to_fit(self, panel, tuple(types))

    def _shown_names(self) -> tuple[str | tuple[str, ...], ...]:
        """Return the name of each line in every language, or nothing if they do not show."""
        return tuple(name or "" for name in self.line_names or ()) if self.legend else ()

    def _name_label(self, name: str | tuple[str, ...], color: int | None = None) -> Label:
        return Label(
            text=name,
            text_color=color,
            back_color=self.chart_color,
            font=self.number_font,
            alignment=LabelAlignment.CENTER,
        )

    def _types(self, project: ProjectContents) -> list[str]:
        tags = (project.tags.get(name or "") for name in self.tags or ())
        return [tag.data_type for tag in tags if tag is not None]

    def fitted(self, project: ProjectContents) -> Self:
        return super().fitted(project).completed(self._types(project))

    def choices(self, project: ProjectContents) -> Mapping[str, Any]:
        obj = replace(self, extra=()).completed(self._types(project))
        return {"y_axis.major": obj.y_axis.major, "decimals": obj.decimals}

    def problems(self, project: ProjectContents) -> Iterator[str]:
        found = [*range_problems(self.range, None)]
        yield from found
        count = len(self.tags or ())
        if project.micro and count > _MICRO_LINES:
            yield f"tags has {count} tags. A trend has at most {_MICRO_LINES} lines on a C-more Micro."
        for path in ("line_names", "line_colors", "line_styles", "point_styles"):
            values = getattr(self, path)
            if values is not None and len(values) < count:
                yield f"{path} has {len(values)} values for {count} tags. Pass one for each tag."
        unit = self.interval_unit or IntervalUnit.SECONDS
        most = _MICRO_INTERVAL if project.micro else _UNITS[unit][1]
        if self.sample_by != SampleBy.TAG and (self.interval or 1) > most:
            advice = "" if unit == IntervalUnit.HOURS else " For a longer one, set interval_unit."
            yield f"interval is {self.interval}. C-more keeps at most {most} {_word(unit)}.{advice}"
        types = self._types(project)
        if found or not types:
            return
        whole = all(kind in WHOLE_NUMBERS for kind in types)
        limits = self.range.minimum or 0, self.range.maximum or 0
        if self._may_round(project):
            # An old project can have 100.00 or a rounded number on its scale. `in_file` tells the user.
            return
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
        elif rounded := self._rounded(types):
            yield rounded

    def _may_round(self, project: ProjectContents) -> bool:
        """Return whether C-more may round the numbers of the scale, because an old project can have that."""
        return self.from_call is None if project.micro else is_from_ea9(self)

    def _rounded(self, types: Sequence[str]) -> TextFlaw | None:
        """Return that C-more would round the numbers of the scale, or None. The range must be complete."""
        obj = self.completed(types)
        low, high, major = self.range.minimum or 0, self.range.maximum or 0, obj.y_axis.major or 1
        needed = _tick_places(low, high, major)
        if not self._shows_scale() or (needed is not None and needed <= (obj.decimals or 0)):
            return None
        return TextFlaw.of(
            f"the scale has {major} parts of {(high - low) / major:.7g}, and C-more would round the numbers "
            "next to them",
            "Choose other limits, or set y_axis.major or decimals in settings.",
        )

    def in_file(self, project: ProjectContents) -> tuple[Self, list[str], list[str]]:
        obj, problems, warnings = super().in_file(project)
        types = self._types(project)
        if self._may_round(project) and types:
            # `problems` refuses this for a call.
            if not [*range_problems(self.range, None)] and (rounded := self._rounded(types)):
                text = f"shows rounded numbers, because {rounded}"
                short = f"{OBJECT} shows rounded numbers, because {rounded.short}"
                advice = "Choose limits whose scale has no rounded numbers."
                warnings = [Flaw(text, kind="numbers", short=short, advice=advice)]
        return obj, problems, warnings

    def _micro_room(self, width: int, height: int) -> _Room:
        """Return what a C-more Micro shows of the graph at this size.

        EA1-PGM 4.51 saves where the chart is. The numbers come from about 150 graphs that it saved.
        """
        label = self.shown_label()
        edge, height = (
            (0, height) if label is None else (1, height - label_height(label, micro=True))
        )
        row = rows = 0
        columns = 1
        if names := self._shown_names():
            texts = [text_lines(name, self.number_font, kerned=False) for name in names]
            needed = max(text.free_width(micro=True) for text in texts)
            columns = min(len(names), max(1, width // needed))
            rows = math.ceil(len(names) / columns)
            columns = math.ceil(len(names) / rows)
            # `label_height` counts the lines of a name. C-more breaks a name that is wider than its text.
            size = width // columns, height
            kinds = {"groove": True, "circle": False, "micro": True}
            room = text_room(size, Frame.NONE, None, **kinds)[0]
            broken = [text.wrapped(room, micro=True, strict=True)[0].lines for text in texts]
            labels = [self._name_label("\n".join(lines)) for lines in broken]
            row = max(label_height(label, micro=True) for label in labels)
        strip = rows * row
        if height - strip < _MICRO_ROOM[1] + edge:
            # The names cover the graph if they get all that they need.
            strip = min(strip, max(1, height // 2))
        shows = width >= _MICRO_ROOM[0] + 2 * edge and height - strip >= _MICRO_ROOM[1] + edge
        missing = ("scale",) if self._shows_scale() and not shows else ()
        return _Room(missing, False, shows, rows, columns, row, 0, 0, ((), ()), strip)

    def _room(self, width: int, height: int) -> _Room:
        """Return what C-more 9.03 shows of the graph at this size.

        The numbers were measured with about 1400 graphs, and they can be 4 pixels too high.
        """
        if self.micro:
            return self._micro_room(width, height)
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
        above = below = _half_number(font)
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

    def _flaw(self) -> TextFlaw | None:
        """Return what C-more leaves out because the graph is too small, and what helps."""
        room = self._room(self.rect.width, self.rect.height)
        return (
            None if room.fits else TextFlaw.of(". ".join(self._left_out(room)), self._advice(room))
        )

    def _left_out(self, room: _Room) -> list[str]:
        """Return what C-more leaves out in *room*, as sentences without their periods."""
        found = [f"C-more has no room for its {word_list(room.missing)}"] if room.missing else []
        return found + (["C-more cuts names in the legend"] if room.cut else [])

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
                tight = " Pass a smaller padding= to Screen()." if size > most - spare else ""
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
        if self.micro:
            return min(height, project.panel.height - TITLE_HEIGHT - 2 * SMALL_GAP)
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

    def look_tags(self) -> tuple[str, ...]:
        return tuple(tag for tag in self.tags or () if tag is not None)

    def guess(self) -> str | None:
        if any(tag in self.seen for tag in self.look_tags()):
            return "The lines are examples. They do not show the values of the tags."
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
        back = self.chart_color if self.micro else self.back_color
        return Face(Lines(("",), font), ValueStyle(back_color=back))

    def _micro_chart(self) -> tuple[Self, Box, Box, list[str], bool]:
        """Return the complete object, the boxes of the graph and of its chart, and the numbers of its scale.

        The last item says whether a C-more Micro shows the scale and the titles. Without them, there are no
        numbers.
        """
        obj = self.completed(self._types(ProjectContents(self.known_tags, None)))
        obj = replace(obj, grid_color=obj.axis_color)
        rect, label = obj.rect, obj.shown_label()
        room, major = obj._room(rect.width, rect.height), max(1, obj.y_axis.major or 1)
        strip, edge = label_height(label, micro=True), int(label is not None)
        below = label is not None and label.position == LabelPosition.BOTTOM
        top = 0 if below else strip
        inside = Box(rect.x, rect.y + top, rect.width, max(0, rect.height - strip))
        inside = inside.inset(edge, 0, edge, edge + room.strip)
        plot, scale = inside.inset(3, 3, 3, 3), []
        if room.shows:
            if obj._shows_scale():
                low, high = obj.range.minimum or 0, obj.range.maximum or 100
                places = obj.decimals or 0
                scale = [f"{high - n * (high - low) / major:.{places}f}" for n in range(major + 1)]
            x_axis, y_axis = obj.x_axis, obj.y_axis
            left = 3 if y_axis.shown is False else 11 + _LETTER * max(map(len, scale), default=0)
            left += _LETTER * (y_axis.title_shown is not False)
            under = 3 if x_axis.shown is False else 9 + 8 * (x_axis.tick_numbers is not False)
            under += 9 * (x_axis.title_shown is not False)
            plot = inside.inset(left, 5, 4, under)
        return obj, inside, plot, scale, room.shows

    def _draw_micro(self, canvas: Canvas, state: str) -> None:
        """Draw what the simulator of an EA3-T4CL shows, with an example of each line."""
        obj, inside, plot, scale, _ = self._micro_chart()
        rect, major = obj.rect, max(1, obj.y_axis.major or 1)
        face = replace(obj.face(state), label_rest=None)
        draw_control(canvas, rect, Frame.NONE, obj.shown_label(), face)
        if plot.width > 0 and plot.height > 0:
            obj._draw_lines(canvas, plot, major)
        numbers = Lines(("",), SCALE_FONT)
        for n, text in enumerate(scale):
            place = Box(inside.x, plot.y + n * plot.height // major - 4, plot.x - inside.x - 6, 8)
            line = replace(numbers, lines=(text,))
            add_text(canvas, line, place, obj.axis_color or 0, Alignment.RIGHT, checked=True)
        for flaw, helps in self._chart_flaws():
            advice = f" {canvas.way}." if helps and canvas.way else ""
            canvas.flag(flaw.but(flaw + advice), rect.x, rect.y, rect.width, rect.height)

    def _chart_flaws(self) -> Iterator[tuple[TextFlaw, str]]:
        """Yield what a C-more Micro does not show of the graph without its label, and what helps.

        That is a change besides another size. It is empty if no size helps.
        """
        obj, inside, plot, scale, shows = self._micro_chart()
        titles = []
        for axis, letter, room in (
            (obj.x_axis, _LETTER, plot.width),
            # The title of the vertical axis has its letters below each other.
            (obj.y_axis, _LETTER_HEIGHT, inside.height - 5),
        ):
            if axis.title_shown is not False and axis.title:
                title = axis.title if isinstance(axis.title, str) else axis.title[0]
                titles.append((title, letter * len(title), room))
        for title, _, _ in titles:
            if lost := [char for char in _NOT_THERE if char in title]:
                short = f"C-more leaves {' and '.join(map(repr, lost))} out of the title {title!r} of an axis"
                yield TextFlaw.of(short, "Use other characters."), ""
        if not shows:
            missing = ["scale"] * obj._shows_scale() + ["titles"] * bool(titles)
            if missing:
                yield TextFlaw.of(f"C-more has no room for its {word_list(missing)}"), _NO_SCALE
            return
        for title, needed, room in titles:
            if needed > room:
                short = (
                    f"C-more cuts off the title {title!r} of an axis, which needs {needed} pixels and has "
                    f"{max(room, 0)}"
                )
                yield TextFlaw.of(short), "use a shorter title"
        if scale and 8 * max(1, obj.y_axis.major or 1) > plot.height:
            flaw = TextFlaw.of("The numbers of its scale overlap")
            yield flaw, "set y_axis.major to a smaller number"

    def draw(self, canvas: Canvas, state: str) -> None:
        if canvas.micro:
            replace(self, micro=True)._draw_micro(canvas, state)
            return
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
        for flaw in filter(None, (obj._flaw(), *obj._title_flaws(plot, room))):
            canvas.flag(flaw, box.x, box.y, box.width, box.height)

    def _title_flaws(self, plot: Box, room: _Room) -> Iterator[TextFlaw | None]:
        """Yield what is wrong with the title of each axis, if the chart is in *plot*."""
        # In C-more, the chart was up to 10 pixels narrower than *plot*. In C-more's simulator, it was up to 4 pixels
        # higher, and higher by the space for the text of the cursor while no cursor shows. So each axis has the
        # most pixels that it can have, and the least.
        number = _half_number(Lines(("",), self.number_font or DEFAULT_FONT))
        height = plot.height + room.above - number + 4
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
                yield TextFlaw.of(
                    f"C-more cuts off the title {title.lines[0]!r} of an axis, which needs {math.ceil(wide)} "
                    f"pixels and has at most {max(most, 0)}",
                    f"Make it at least {size + math.ceil(wide) - sure} pixels {side}, or use a shorter title.",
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


@lru_cache(maxsize=256)
def _way_to_fit(graph: LineTrendGraph, panel: PanelSize, types: tuple[str, ...]) -> str | None:
    """Return what `LineTrendGraph.way_to_fit` returns on *panel*.

    That tries many sizes, and a layout can ask again for the same graph. *types* are the data types of its tags. The
    result depends on them, and they are no part of `graph`.
    """
    rect = graph.rect
    ways = [*dict.fromkeys(graph._misfits(rect.width, rect.height))]
    if not ways:
        return None

    def fits(width: int, height: int) -> bool:
        return next(graph._misfits(width, height, careful=True), None) is None

    top = TITLE_HEIGHT if rect.y >= TITLE_HEIGHT else 0
    widest, highest = panel.width - 2 * _LEAST_PADDING, panel.height - top - 2 * _LEAST_PADDING
    high = next((h for h in range(rect.height + 1, highest + 1) if fits(rect.width, h)), None)
    wide = next((w for w in range(rect.width + 1, widest + 1) if fits(w, rect.height)), None)
    # One change is enough for one thing that does not fit.
    others = ways if len(ways) == 1 and ways != [_NO_SCALE] else []
    sizes = [
        (rect.y + (high or 0) <= panel.height - _LEAST_PADDING, high, "high"),
        (rect.x + (wide or 0) <= panel.width - _LEAST_PADDING, wide, "wide"),
    ]
    found = [(here, size, side) for here, size, side in sizes if size is not None]
    for here, size, side in sorted(found, key=lambda each: not each[0]):
        move = "" if here else ", and make room for that on the screen"
        return _choices(f"make it {size} pixels {side}{move}", *others)[:-1]
    if (high := next((h for h in range(rect.height, highest + 1) if fits(widest, h)), None)) and (
        wide := next((w for w in range(rect.width, widest + 1) if fits(w, high)), None)
    ):
        return _choices(f"make it {wide} x {high} pixels", *others)[:-1]
    widest, highest = max(widest, rect.width), max(highest, rect.height)
    ways = [*dict.fromkeys(graph._misfits(widest, highest))]
    if _NO_SCALE in ways:
        ways = [each for each in ways if each != _NO_SCALE] or ["leave out some lines"]
    choice = _choices(*ways, "use a larger panel")[:-1]
    if (widest, highest) == (rect.width, rect.height):
        return choice
    return f"Make it {widest} x {highest} pixels, and {choice[0].lower()}{choice[1:]}"


def _is_cut(name: Any, *, careful: bool = False) -> bool:
    """Return True if a C-more Micro does not show the whole *name*, the text for the name of a line.

    If *careful*, return True also if it could break a word.
    """
    if careful:
        lines = text_lines(name.content.text, name.content.font, kerned=False)
        size, kinds = (name.rect.width, name.rect.height), {"groove": True, "circle": False}
        if lines.word_width(micro=True) > text_room(size, Frame.NONE, None, micro=True, **kinds)[0]:
            return True
    return bool(size_flaws(flaw for _, flaw in name.text_flaws(micro=True, way="-")))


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


def _plan(
    seconds: float, least: int = _LEAST_POINTS, most: int = _MOST_POINTS
) -> tuple[int, int, IntervalUnit]:
    """Return how many intervals show the last *seconds*, from *least* to *most*, and an interval with its unit.

    A time that no such number divides gets a longer interval, so that the graph covers it all.
    """
    whole = math.ceil(seconds - 1e-6)
    found = [
        (count * step * size, -count, step, unit)
        for count in range(min(least, whole), min(most, whole) + 1)
        for unit, (size, longest) in _UNITS.items()
        if (step := math.ceil(whole / (count * size))) <= longest
    ]
    _, count, step, unit = min(found)
    return -count, step, unit


def _set_time(call: Call, minutes: object) -> None:
    """Set the points and the interval of *call* so that it shows the last *minutes*."""
    given, micro = call.given, _blocks.is_micro()
    # On a C-more Micro, the first point is at the left edge, so there is one more point than intervals.
    first = 1 if micro else 0
    most = _MICRO_POINTS - first if micro else _MOST_POINTS
    longest = most * 168 * 60
    points = _MICRO_POINTS if micro else 60
    wanted = 10 if minutes is None else minutes
    few = False
    instead = [name for name in ("interval", "trigger_tag") if name in given]
    if micro or instead:
        # A C-more Micro refuses the default of the class. After a wrong `minutes`, that would be a second error.
        call.default("points", points)
    if instead:
        if minutes is not None:
            reason = f"Leave it out, or leave {instead[0]!r} out of settings."
            call.wrong("minutes", minutes, reason)
    elif not is_number(wanted) or not isinstance(wanted, int | float) or wanted <= 0:
        call.wrong("minutes", minutes, "Pass a number of minutes.")
    elif not 10 <= wanted * 60 <= longest * 60:
        reason = f"C-more can show 10 seconds to {longest} minutes, which is {most} weeks."
        call.wrong("minutes", minutes, reason)
    else:
        least = _MICRO_LEAST_POINTS - first if micro else _LEAST_POINTS
        count, step, unit = _plan(wanted * 60, least, most)
        points = count + first
        fields = {"points": points, "interval": step, "interval_unit": unit}
        call.set("minutes", wanted, fields)
        few = wanted <= _FEW_MINUTES
    if "trigger_tag" in given:
        call.default("sample_by", SampleBy.TAG)
        call.default("trigger_state", 1)
    if micro:
        call.default("times", False)
        call.default("buttons.scroll", False)
        call.default("stored_points", None)
        return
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
        says = f"keeps {stored} points and has room for {seen}, so its lines never fill it"
        text = f"{says}. Set stored_points to {seen} or more."
        advice = ("Set stored_points to the number of points that the trend has room for.",)
        call.warnings.append(Flaw(text, kind="drawing", short=f"{OBJECT} {says}", advice=advice))
    ea9 = _blocks.open_size().ea9
    if not scroll and (not ea9 or call.setting("buttons.pause")):
        way, after = "An operator can still drag the lines to the past", "a drag"
        if ea9:
            way, after = "The lines stay in the past after Pause", "Pause"
        text = (
            f"has no scroll buttons. {way}, and then nothing brings back the present. Leave buttons.scroll out of "
            "settings."
        )
        short = f"{OBJECT} has no scroll buttons, so nothing brings back the present after {after}"
        advice = "Leave buttons.scroll out of settings."
        call.warnings.append(Flaw(text, kind="press", short=short, advice=advice))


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
    limits: tuple[float | Decimal, float | Decimal],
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
    0 to 100. The operator then reads 1000 for 100.0. If another object shows the tag with one decimal, you can pass
    ``limits=(0, Decimal("100.0"))``, which is the same. *decimals* is the number of digits after the point, for a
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

    The guide says what the panel records. Only the button ``>>|`` brings back the present
    after an operator dragged the lines, so keep the scroll buttons.

    The graph is 240 pixels high, or more if its legend needs that. On a 4 inch panel it is 196 pixels high.
    If it is too small, C-more leaves out the legend, or the scale and the times, or some buttons. pycmore then
    warns and says what helps, and the preview leaves out the same parts.

    On a C-more Micro, the graph differs. These facts are from C-more's simulator:

    - The panel reads the tags only while it shows the screen. **The graph is empty each time that the screen
      opens.** An operator cannot look at the past.
    - It has at most 8 lines and 24 points. *minutes* can be up to 23 weeks.
    - A line stays at the edge while its number is outside *limits*.
    - It has no buttons and shows no times. ``"x_axis.title"`` can say how long the graph is. Measure that on
      your panel first. In the simulator, the graph showed 1.2 times as long as *minutes*.
    - The name of each line is a text below the graph. The size that you pass counts for both together.
    - It is 196 pixels high on an EA3-T4CL and 164 on an EA3-T6CL.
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
        most = _MICRO_LINES if _blocks.is_micro() else _MOST_LINES
        if len(names or ()) > most:
            reason = f"A trend has at most {most} lines. Add another trend for the others."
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
