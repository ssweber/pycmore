"""Tests of `LineTrendGraph` and `trend`.

`FIELDS` has the editor's name of each setting. `SEEN` has what C-more 9.03 showed of trends at different
sizes, in pictures of 2026-12-23. `tests/test_ea9_trends_live.py` compares a converted trend with its
dataclass, and `tests/test_simulator_live.py` checks what a trend does.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._object import Label, ProjectContents, Visibility
from pycmore.ea9._palette import contrast
from pycmore.ea9._records import Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import PANEL_4IN, PANEL_7IN, Panel, Screen
from pycmore.ea9.kinds.meters import gauge
from pycmore.ea9.kinds.numbers import Range, numeric_display, numeric_entry
from pycmore.ea9.kinds.trends import (
    _UNITS,
    IntervalUnit,
    LineTrendGraph,
    SampleBy,
    TrendAxis,
    TrendButtons,
    TrendDate,
    TrendLine,
    TrendPoint,
    TrendTime,
    _plan,
    trend,
)
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT,
    Style,
    Theme,
)
from pycmore.screens import Font
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report
from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")


T = TagDataType
_AXES = [
    row
    for number, (name, axis) in enumerate((("x_axis", "X-Axis"), ("y_axis", "Y-Axis")))
    for row in (
        (f"{name}.shown", False, f"{axis}/Divisions"),
        (f"{name}.major", 11 + number, f"{axis}/Divisions/Major Divison"),
        (f"{name}.minor", 13 + number, f"{axis}/Divisions/Minor Divison"),
        (f"{name}.grid", False, f"{axis}/Divisions/Axis Grid"),
        (f"{name}.tick_numbers", name == "x_axis", f"{axis}/Divisions/Tick Numbers"),
        (f"{name}.title_shown", True, f"{axis}/Label"),
        (f"{name}.title", f"The {axis}", f"{axis}/Label/Text"),
        (f"{name}.title_color", 110 + number, f"{axis}/Label/Text Color"),
    )
]
_SAMPLES = "X-Axis/Number of Sample"
_TIMES = "Option/Date & Time is Displayed on X-Axis"
FIELDS = [
    *COMMON,
    *LABEL,
    *_AXES,
    ("tags", ("tag2", "tag3"), "TAGIDARRAY"),
    ("line_names", ("First", "Second"), "LEGENDSARRAY"),
    ("line_colors", (31, 32), "PENCOLORARRAY"),
    ("line_styles", (TrendLine.THIN_DOTTED, TrendLine.THICK_DASHED), "PENSTYLEARRAY"),
    ("point_styles", (TrendPoint.CIRCLE, TrendPoint.SQUARE), "POINTSTYLEARRAY"),
    ("legend", True, "General/Display Legends"),
    ("hide_lines", True, "General/Display Legends/Mode"),
    ("range.minimum", -5, "Y-Axis/Axis Range/Min"),
    ("range.maximum", 250, "Y-Axis/Axis Range/Max"),
    ("decimals", 3, "Y-Axis/Axis Range/Floating Point"),
    ("points", 90, f"{_SAMPLES}/Points per Chart"),
    ("stored_points", 9000, f"{_SAMPLES}/Total Stored Points"),
    ("sample_by", SampleBy.TAG, "Sample Rate Setup"),
    ("interval", 17, "Sample Rate Setup/Timed Sample Rate Value"),
    ("interval_unit", IntervalUnit.HOURS, "Sample Rate Setup/Timed Sample Rate Unit"),
    ("trigger_tag", "tag4", "Sample Rate Setup/Trigger Tag"),
    ("trigger_state", 1, "Sample Rate Setup/Trigger State is"),
    ("times", False, _TIMES),
    ("time_format", TrendTime.HOURS_12_SECONDS, f"{_TIMES}/Time Format"),
    ("date_format", TrendDate.YY_MM_DD, f"{_TIMES}/Date Format"),
    ("buttons.scroll", False, "Option/Display Scroll Buttons"),
    ("buttons.pause", True, "Option/Display Pause Button"),
    ("buttons.stop", True, "Option/Start & Stop/Display Start & Stop Button"),
    ("buttons.clear", True, "Option/Clear/Display Clear Button"),
    ("record_by_tag", True, "Option/Start & Stop/Use Start & Stop Tag"),
    ("record_tag", "tag5", "Option/Start & Stop/Use Start & Stop Tag/Start & Stop Tag"),
    ("clear_by_tag", True, "Option/Clear/Use Clear Tag"),
    ("clear_tag", "tag6", "Option/Clear/Use Clear Tag/Clear Tag"),
    ("back_color", 105, "General/Object Fill Color"),
    ("chart_color", 106, "General/Chart Fill Color"),
    ("chart_effect", 18, "General/Chart Fill Color effect"),
    ("axis_color", 107, "General/Axis Color"),
    ("grid_color", 108, "General/Grid Lines Color"),
    ("number_color", 109, "General/Axis Numbers Color"),
    ("number_font", FONT, "General/Font"),
]
WITHOUT_A_FIELD = {
    *(
        "DISPLAYFRAME",
        "HIDE",
        "LOG",
        "STRAGE",
        "DATATYPE",
        "AVERAGEPERSAMPLE",
        "OPERATE",
        "NUMBERTYPE",
        "BUTTONICONTYPE",
    ),
    *("SOURCENOTAGID", "Y_AXISMINTAGID", "Y_AXISMAXTAGID", "LOGFILENAME"),
}
TAGS = [
    *(Tag(name, T.SIGNED_INT_16) for name in ("Level", "Boiler_PV", "Supply_PV", "Return_PV")),
    Tag("Flow", T.FLOATING_PT_32),
    Tag("Total", T.UNSIGNED_INT_32),
    Tag("Run", T.DISCRETE),
    Tag("Words", T.ASCII_STRING, data_count=20),
    *(Tag(f"T{n}", T.SIGNED_INT_16) for n in range(17)),
]
THREE = {"Boiler_PV": "Boiler", "Supply_PV": "Supply", "Return_PV": "Return"}


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(LineTrendGraph, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(LineTrendGraph, path, value, label)


def test_the_settings_agree_with_the_table() -> None:
    check_settings(LineTrendGraph, WITHOUT_A_FIELD)


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(LineTrendGraph, FIELDS)


def made(*args: Any, theme: Theme = PLANT_LIGHT, size: Any = PANEL_7IN, **kwargs: Any) -> Any:
    """Return the object that `trend` adds, as `write_ea9` writes it."""
    with Panel(size, theme, tags=TAGS) as hmi, Screen(1, "Main"):
        trend(*args, **kwargs)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, LineTrendGraph)
    return obj.fitted(ProjectContents({tag.tag_name: tag for tag in TAGS}, None))


def said(*args: Any, theme: Theme = PLANT_LIGHT, size: Any = PANEL_7IN, **kwargs: Any) -> Any:
    """Return the errors and the warnings of a screen with this trend."""

    def fill() -> None:
        with Panel(size, theme, tags=TAGS), Screen(1, "Main", title_bar=False):
            trend(*args, **kwargs)

    return report(fill)


# ---------------------------------------------------------------- the calls


def test_a_trend_of_one_tag() -> None:
    obj = made("Level", tag="Level", limits=(0, 100))
    assert obj == LineTrendGraph(
        "TR_Level",
        Rect(16, 76, 768, 240),
        frame=Frame.SIMPLE,
        tags=("Level",),
        line_names=("Level",),
        line_colors=(51,),
        line_styles=(TrendLine.THICK_SOLID,),
        point_styles=(TrendPoint.NONE,),
        legend=False,
        range=Range(minimum=0, maximum=100),
        decimals=0,
        points=75,
        stored_points=750,
        interval=8,
        interval_unit=IntervalUnit.SECONDS,
        x_axis=TrendAxis(major=5, tick_numbers=False),
        y_axis=TrendAxis(major=5, tick_numbers=True),
        buttons=TrendButtons(scroll=True, pause=False, stop=False, clear=False),
        back_color=PLANT_LIGHT.label.back,
        chart_color=PLANT_LIGHT.setpoint.back,
        axis_color=PLANT_LIGHT.label.text,
        grid_color=PLANT_LIGHT.border,
        number_color=PLANT_LIGHT.label.text,
        number_font=PLANT_LIGHT.with_fonts().note_font,
        label=Label(
            shown=True,
            text="Level",
            text_color=PLANT_LIGHT.label.text,
            back_color=PLANT_LIGHT.label.back,
            font=PLANT_LIGHT.with_fonts().label_font,
        ),
        visibility=Visibility(),
        locked=False,
        extra=LineTrendGraph.FIXED,
    )


def test_several_tags_have_names_and_colors() -> None:
    obj = made("Temperatures", tags=THREE, limits=(0, 120), minutes=60)
    assert obj.tags == tuple(THREE)
    assert obj.line_names == tuple(THREE.values())
    assert obj.legend is True
    assert len(set(obj.line_colors)) == 3
    # The names of the tags name the lines of a list.
    listed = made("Temperatures", tags=list(THREE), limits=(0, 120))
    assert listed.line_names == tuple(THREE)


def test_the_seventh_line_repeats_a_color_with_dashes() -> None:
    obj = made(tags=[Tag(f"T{n}", T.SIGNED_INT_16) for n in range(16)], limits=(0, 9))
    pairs = list(zip(obj.line_colors, obj.line_styles, strict=True))
    assert len(set(pairs)) == 16
    assert obj.line_colors[:6] == obj.line_colors[6:12]
    assert obj.line_styles[6] == TrendLine.THICK_DASHED


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK])
def test_the_lines_are_readable_on_the_chart_of_each_theme(theme: Theme) -> None:
    obj = made(tags=[Tag(f"T{n}", T.SIGNED_INT_16) for n in range(6)], limits=(0, 9), theme=theme)
    assert all(contrast(color, obj.chart_color) >= 3 for color in obj.line_colors)


@pytest.mark.parametrize(
    ("minutes", "points", "interval", "unit"),
    [
        (10, 75, 8, IntervalUnit.SECONDS),
        (None, 75, 8, IntervalUnit.SECONDS),
        (1, 60, 1, IntervalUnit.SECONDS),
        (10 / 60, 10, 1, IntervalUnit.SECONDS),
        (60, 90, 40, IntervalUnit.SECONDS),
        (24 * 60, 96, 15, IntervalUnit.MINUTES),
        (99 * 168 * 60, 99, 168, IntervalUnit.HOURS),
    ],
)
def test_the_points_cover_the_minutes(
    minutes: float | None, points: int, interval: int, unit: IntervalUnit
) -> None:
    obj = made(tag="Level", limits=(0, 100), minutes=minutes)
    assert (obj.points, obj.interval, obj.interval_unit) == (points, interval, unit)
    seconds = {0: 1, 1: 60, 2: 3600}[unit]
    assert points * interval * seconds == pytest.approx((10 if minutes is None else minutes) * 60)
    assert obj.stored_points == points * 10
    # C-more divides the graph into 5 parts, whatever the time is.
    assert obj.x_axis.major == 5


def test_no_time_is_shown_shorter_or_much_longer() -> None:
    long = (3599, 3601, 86399, 86401, 604801, 5_000_017, 41 * 604_800)
    for seconds in (*range(10, 700), *long):
        count, step, unit = _plan(seconds)
        size, longest = _UNITS[unit]
        assert step <= longest, seconds
        assert seconds <= count * step * size <= seconds * 1.02, seconds


def test_an_interval_replaces_the_minutes() -> None:
    settings = {"interval": 15, "interval_unit": "minutes", "points": 96}
    obj = made(tag="Level", limits=(0, 100), settings=settings)
    assert (obj.points, obj.interval, obj.interval_unit) == (96, 15, IntervalUnit.MINUTES)


def test_a_tag_can_add_the_points() -> None:
    obj = made(tag="Level", limits=(0, 100), settings={"trigger_tag": "Run"})
    assert (obj.sample_by, obj.trigger_tag, obj.trigger_state) == (SampleBy.TAG, "Run", 1)


@pytest.mark.parametrize(
    ("tags", "limits", "decimals"),
    [
        (["Level"], (0, 100), 0),
        (["Level"], (-50, 50), 0),
        (["Total"], (0, 4_000_000_000), 0),
        (["Level", "Total"], (-50, 50), 0),
        (["Flow"], (0, 100), 0),
        (["Flow"], (0, 1.5), 2),
        (["Level", "Flow"], (0, 5), 2),
    ],
)
def test_the_scale_has_the_digits_that_its_numbers_need(
    tags: list[str], limits: tuple[float, float], decimals: int
) -> None:
    obj = made(tags=tags, limits=limits)
    assert obj.decimals == decimals
    # With another data type, C-more changes the limit 4000000000 to 2147483647.
    assert Property(0x267D, 2) in obj.extra


@pytest.mark.parametrize(("decimals", "numbers"), [(1, ">100.0</text>"), (3, ">100.000</text>")])
def test_decimals_are_the_digits_of_a_floating_point_tag(decimals: int, numbers: str) -> None:
    assert made(tag="Flow", limits=(0, 100), decimals=decimals).decimals == decimals
    with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(1, "Main"):
        trend(tag="Flow", limits=(0, 100), decimals=decimals)
    assert numbers in to_svg(hmi.screens[0], PANEL_7IN)


def test_the_numbers_of_the_error_about_decimals_are_right() -> None:
    assert said(tag="Level", limits=(0, 1000)) == ((), ())


# ---------------------------------------------------------------- errors


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"tag": "Words"}, "the type Ascii_String. Pass a tag that holds a number"),
        ({"tag": "Run"}, "the type Discrete. Pass a tag that holds a number"),
        ({}, "This call has none of them"),
        ({"tag": "Level", "tags": ["Flow"]}, "This call has tag= and tags="),
        ({"tags": "Level"}, "Pass a sequence of tags"),
        ({"tags": []}, "with at least one"),
        ({"tags": [f"T{n}" for n in range(17)]}, "at most 16 lines"),
        ({"tags": ["Level", "Flow", "Level"]}, "It has a tag two times"),
        ({"tags": {"Level": "A", TAGS[0]: "B"}}, "It has a tag two times"),
        ({"tag": "Level", "limits": (100, 0)}, "Pass (lowest, highest)"),
        ({"tag": "Level", "limits": (0, 1.5)}, "whole numbers"),
        ({"tag": "Level", "minutes": 0}, "minutes is 0"),
        ({"tag": "Level", "minutes": 0.1}, "10 seconds"),
        ({"tag": "Level", "minutes": 1_000_000}, "99 weeks"),
        ({"tag": "Level", "settings": {"points": 98}}, "['points'] sets a field that minutes="),
        ({"tag": "Level", "minutes": 50_400, "settings": {"points": 4}}, "that minutes= decides"),
        ({"tag": "Level", "minutes": "10"}, "Pass a number of minutes"),
        # 10 is also what a call without minutes= shows.
        *(
            ({"tag": "Level", "minutes": minutes, "settings": settings}, "Leave it out, or leave")
            for minutes in (5, 10)
            for settings in ({"interval": 60}, {"interval": 3600}, {"trigger_tag": "Run"})
        ),
        (
            {"tag": "Level", "settings": {"sample_by": "time", "trigger_tag": "Run"}},
            "Leave sample_by",
        ),
        ({"tag": "Level", "settings": {"trigger_state": 0}}, "the trend has no trigger_tag"),
        ({"tag": "Level", "settings": {"interval": 7200}}, "at most 3600 seconds"),
        ({"tag": "Level", "settings": {"decimals": 1}}, "also pass limits=(0, 1000)."),
        (
            {"tag": "Level", "decimals": 1},
            "If the tag has 1000 for 100.0, also pass limits=(0, 1000).",
        ),
        ({"tag": "Level", "decimals": 2, "limits": (-5, 0.5)}, "also pass limits=(-500, 50)."),
        ({"tag": "Flow", "decimals": 6}, "The most is 5."),
        ({"tag": "Flow", "decimals": "1"}, "Use a whole number of 0 or more."),
        ({"tag": "Flow", "decimals": 1, "settings": {"decimals": 2}}, "Use decimals= instead"),
        ({"tag": "Flow", "settings": {"decimals": 0}, "limits": (0, 0.5)}, "round"),
        ({"tag": "Level", "settings": {"y_axis.major": 3}}, "round"),
    ],
)
def test_a_wrong_call_is_refused(arguments: dict[str, Any], expected: str) -> None:
    arguments = {"limits": (0, 100), **arguments}

    def fill() -> None:
        with Panel(PANEL_7IN, tags=TAGS):
            with Screen(1, "Main"):
                trend("S", **arguments)

    errors = report(fill).errors
    if not errors:  # `write_ea9` compares the range with the data type of the tags.
        obj = made("S", **arguments)
        errors = tuple(obj.problems(ProjectContents({tag.tag_name: tag for tag in TAGS}, None)))
    assert any(expected in error for error in errors), errors


def test_write_ea9_refuses_what_the_call_cannot_see(tmp_path: Any) -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Main"):
        trend("S", tag="Level", limits=(0, 100), settings={"decimals": 2})
    with pytest.raises(ValueError, match="every tag holds whole numbers"):
        write_ea9(tmp_path / "a.eap9", hmi, TAGS)


# ---------------------------------------------------------------- warnings


def test_the_standard_call_has_no_warning() -> None:
    assert said("Level", tag="Level", limits=(0, 100)) == ((), ())


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK])
@pytest.mark.parametrize("count", [1, 3, 6, 16])
def test_the_standard_size_shows_everything(theme: Theme, count: int) -> None:
    tags = {Tag(f"T{n}", T.SIGNED_INT_16): f"Line {n}" for n in range(count)}
    assert said("Lines", tags=tags, limits=(0, 100), theme=theme) == ((), ())


def test_a_trend_without_scroll_buttons_warns() -> None:
    arguments: dict[str, Any] = {"tag": "Level", "limits": (0, 100)}
    (warning,) = said("L", **arguments, settings={"buttons.scroll": False}).warnings
    assert "nothing brings back the present" in warning


@pytest.mark.parametrize(
    ("other", "limits", "needed"),
    [
        (partial(numeric_entry, tag="Level", limits=(0, 100), decimals=1), (0, 100), "0 to 1000"),
        (partial(gauge, tag="Level", limits=(-20, 60), decimals=2), (-20, 60), "-2000 to 6000"),
        (partial(numeric_entry, tag="Level", limits=(0, 80), decimals=1), (0, 100), "0 to 1000"),
        (partial(numeric_entry, tag="Level", limits=(0, 50), decimals=1), (0, 100), "0 to 1000"),
        (partial(numeric_entry, tag="Level", decimals=1), (0, 100), None),
        # The trend shows 45.0 to 55.0, and then 0.0 to 40.0, a part of the numbers.
        (partial(numeric_entry, tag="Level", limits=(0, 100), decimals=1), (450, 550), None),
        (partial(numeric_entry, tag="Level", limits=(0, 100), decimals=1), (0, 400), None),
        (partial(numeric_entry, tag="Level", limits=(0, 100), decimals=1), (0, 1000), None),
        (partial(numeric_entry, tag="Level", limits=(0, 100)), (0, 100), None),
        (partial(numeric_entry, tag="Supply_PV", limits=(0, 100), decimals=1), (0, 100), None),
        # A Floating_PT_32 tag holds the number that the operator sees.
        (partial(numeric_entry, tag="Flow", limits=(0, 100), decimals=1), (0, 100), None),
        (partial(numeric_display, tag="Level", decimals=1), (0, 100), None),
    ],
)
def test_limits_that_another_object_reads_in_tenths_warn(
    other: Any, limits: tuple[int, int], needed: str | None
) -> None:
    def fill() -> None:
        with Panel(PANEL_7IN, tags=TAGS):
            with Screen(1, "Entry"):
                other("Pressure")
            with Screen(3, "Again"):
                other("Pressure again")
            with Screen(2, "Trend"):
                trend("Pressure", tags=["Level", "Flow"], limits=limits)

    found = report(fill)
    assert not found.errors
    # Another warning can ask the user to check the limits. `tests/test_ea9_tag_numbers.py` tests it.
    warned = [text for text in found.warnings if "Please check what" not in text]
    assert len(warned) == (needed is not None)
    if needed is not None:
        assert warned[0].endswith(
            f", pass {needed}. If the other tags of the trend have no point, make a trend for each."
        )


@windows
@pytest.mark.parametrize(
    "arguments",
    [
        {"minutes": 1, "settings": {"times": False}},
        {"settings": {"interval": 1, "times": False}},
    ],
)
def test_a_short_trend_without_times_can_be_written(
    tmp_path: Path, arguments: dict[str, Any]
) -> None:
    with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(1, "Main"):
        trend("P", tag="Level", limits=(0, 100), **arguments)
    write_ea9(tmp_path / "trend.eap9", hmi)


def test_fewer_stored_points_than_points_warn() -> None:
    settings = {"stored_points": 20}
    (warning,) = said("L", tag="Level", limits=(0, 100), settings=settings).warnings
    assert "keeps 20 points and has room for 75" in warning


SMALL: dict[str, Any] = {"tags": THREE, "limits": (0, 120), "size": PANEL_4IN}


def test_three_lines_below_the_title_bar_of_a_4_inch_panel() -> None:
    (warning,) = said("Hot", **SMALL).warnings
    assert "C-more has no room for its legend." in warning
    assert warning.endswith("Make it 222 pixels high.")

    def fill() -> None:
        with Panel(PANEL_4IN), Screen(1, "Main"):
            trend("Hot", tags=THREE, limits=(0, 120))

    # The title bar leaves no room for 222 pixels. The guide leaves out the label too.
    (warning,) = report(fill).warnings
    assert warning.endswith("Leave out its label or some lines, or use a larger panel.")


def test_the_ways_to_show_three_lines_on_a_4_inch_panel() -> None:
    assert not said("Hot", **SMALL, grow=1).warnings  # The screen has no title bar.
    assert not said(None, **SMALL, settings={"times": False}).warnings
    assert not said(None, **SMALL, height=200).warnings


# ---------------------------------------------------------------- what C-more leaves out

# The arguments, the width, the height, whether the scale is there, and the rows of the legend.
SEEN: list[tuple[dict[str, Any], int, int, bool, int]] = [
    ({}, 260, 151, False, 0),
    ({}, 260, 152, True, 0),
    ({}, 157, 200, False, 0),
    ({}, 158, 200, True, 0),
    ({"label": None}, 260, 131, False, 0),
    ({"label": None}, 260, 132, True, 0),
    ({"label": None}, 155, 200, False, 0),
    ({"label": None}, 156, 200, True, 0),
    ({"font": 12}, 260, 173, False, 0),
    ({"font": 12}, 260, 174, True, 0),
    ({"font": 14}, 260, 187, False, 0),
    ({"font": 14}, 260, 188, True, 0),
    ({"lines": 3}, 260, 210, True, 0),
    ({"lines": 3}, 260, 211, False, 1),
    ({"lines": 3}, 260, 218, False, 1),
    ({"lines": 3}, 260, 219, True, 1),
    ({"lines": 3, "label": None}, 260, 190, True, 0),
    ({"lines": 3, "label": None}, 260, 191, False, 1),
    ({"lines": 3, "label": None}, 260, 199, True, 1),
    ({"lines": 3, "label": None, "times": False}, 464, 196, True, 1),
    ({"lines": 3, "frame": "double"}, 260, 226, True, 0),
    ({"lines": 3, "frame": "double"}, 260, 227, False, 1),
    ({"lines": 3, "frame": "double"}, 260, 235, True, 1),
    ({"frame": "raised"}, 260, 187, False, 0),
    ({"frame": "raised"}, 260, 188, True, 0),
    ({"frame": "raised"}, 189, 200, False, 0),
    ({"frame": "raised"}, 190, 200, True, 0),
    ({"lines": 6}, 390, 268, True, 2),
    ({"lines": 6, "frame": "raised"}, 390, 268, False, 2),
]
NAMES = {
    1: ("L1",),
    3: ("L1", "L2", "L3"),
    6: ("Boiler", "Supply", "Return", "Tank level", "Flow", "Pressure"),
}


@pytest.mark.parametrize(("options", "width", "height", "scale", "rows"), SEEN)
def test_the_preview_leaves_out_what_cmore_left_out(
    options: dict[str, Any], width: int, height: int, scale: bool, rows: int
) -> None:
    lines = options.get("lines", 1)
    settings = {
        "number_font": Font("Arial", options.get("font", 10)),
        "frame": options.get("frame", "simple"),
        "times": options.get("times", True),
    }
    label = options.get("label", "Level")
    if label:
        settings["label.font"] = Font("Arial", 11)
    tags = {Tag(f"T{n}", T.SIGNED_INT_16): name for n, name in enumerate(NAMES[lines])}

    def fill() -> None:
        with Panel(PANEL_7IN, PLANT_LIGHT) as hmi, Screen(1, title_bar=False):
            trend(label, tags=tags, limits=(0, 100), at=(0, 0, width, height), settings=settings)
        shown.append(to_svg(hmi.screens[0], PANEL_7IN))

    shown: list[str] = []
    warned = [text for text in report(fill).warnings if "no room for its" in text]
    texts = shown[0]
    assert (">100</text>" in texts) == scale
    assert ("22-DEC-26</text>" in texts) == (scale and settings["times"])
    found = [name for name in NAMES[lines] if f">{name}</text>" in texts]
    assert len(found) == (lines if rows else 0)
    # A graph of one line has no names, so nothing is missing.
    whole = scale and (rows > 0 or lines == 1)
    whole = whole and width >= 260  # A narrow one has no button >>|.
    assert bool(warned) == (not whole)
    assert ("#ff0000" in texts) == (not whole)


@pytest.mark.parametrize(
    ("width", "buttons", "missing"),
    [
        (225, {}, "button >>|"),
        (226, {}, None),
        (289, {"buttons.stop": True}, "button Stop"),
        (290, {"buttons.stop": True}, None),
        (353, {"buttons.stop": True, "buttons.clear": True}, "button Clear"),
        (354, {"buttons.stop": True, "buttons.clear": True}, None),
        (289, {"buttons.pause": True, "buttons.stop": True}, "button Stop"),
        (290, {"buttons.pause": True, "buttons.stop": True}, None),
    ],
)
def test_the_least_width_of_the_buttons(
    width: int, buttons: dict[str, bool], missing: str | None
) -> None:
    arguments: dict[str, Any] = {"tag": "Level", "limits": (0, 100), "width": width}
    warned = said("Level", **arguments, settings=buttons).warnings
    if missing is None:
        assert not warned
    else:
        assert missing in warned[0]
        assert warned[0].endswith(f"Make it {width + 1} pixels wide.")


WATER = [f"Temperature of the return water {n}" for n in range(16)]
EVERY_BUTTON = dict.fromkeys(("buttons.pause", "buttons.stop", "buttons.clear"), True)
UPRIGHT = PANEL_4IN.portrait


def small(names: Sequence[str], *, size: Any = PANEL_4IN, label: Any = "Hot", **more: Any) -> str:
    """Return what the warning about the size of a trend says, or nothing."""
    font, padding = more.pop("font", None), more.pop("padding", None)
    settings = {
        **more.pop("settings", {}),
        **({"number_font": Font("Arial", font)} if font else {}),
    }
    tags = dict(zip([f"T{n}" for n in range(16)], names, strict=False))

    def fill() -> None:
        with Panel(size), Screen(1, "Main", padding=padding):
            trend(label, tags=tags, limits=(0, 100), settings=settings, **more)

    found = report(fill)
    assert not found.errors
    # An object that is too large for the screen gets another warning.
    assert len(found.warnings) <= 1, found.warnings
    return "".join(found.warnings).partition(" pixels. ")[2]


ONE: list[str] = ["Level"]


@pytest.mark.parametrize(
    ("options", "advice", "follow"),
    [
        # A height of 214 to 230 pixels gives C-more less room for the scale than 177 pixels.
        (
            {"size": PANEL_7IN, "font": 12, "height": 170},
            "Make it 177 pixels high.",
            {"height": 177},
        ),
        (
            {"size": PANEL_7IN, "font": 12, "height": 220},
            "Make it 231 pixels high.",
            {"height": 231},
        ),
        ({"size": PANEL_7IN, "width": 200}, "Make it 226 pixels wide.", {"width": 226}),
        (
            {"size": PANEL_7IN, "width": 200, "height": 100},
            "Make it wider and higher.",
            {"width": 226, "height": 155},
        ),
        # Without the label, the legend needs 3 pixels more than the standard padding leaves.
        (
            {"names": ["A", "B", "C"]},
            "Leave out its label or some lines, or use a larger panel.",
            {"label": None, "height": 199, "padding": (8, 6)},
        ),
        (
            {"names": ["A", "B", "C"], "label": None},
            "Make it 199 pixels high. Pass a smaller padding= to Screen().",
            {"height": 199, "padding": (8, 6)},
        ),
        (
            {"names": ["A", "B", "C"], "label": None, "size": PANEL_7IN, "height": 150},
            "Make it 199 pixels high.",
            {"height": 199},
        ),
        (
            {"size": UPRIGHT, "settings": {"frame": "raised"}},
            "Make it 258 pixels wide. Pass a smaller padding= to Screen().",
            {"width": 258, "padding": (7, 8)},
        ),
        (
            {"size": UPRIGHT, "settings": EVERY_BUTTON},
            "Leave out some buttons, or use a larger panel.",
            {"settings": {}},
        ),
        (
            {"size": PANEL_7IN, "names": WATER},
            "C-more cuts names in the legend. Leave out some lines, use shorter names, or use a larger panel.",
            {"names": [f"Return {n}" for n in range(16)]},
        ),
        ({"size": PANEL_7IN, "names": WATER}, "Leave out some lines", {"names": WATER[:12]}),
    ],
)
def test_the_advice_about_the_size_helps(
    options: dict[str, Any], advice: str, follow: dict[str, Any]
) -> None:
    options = {"names": ONE, **options}
    assert advice in small(**options)
    assert small(**{**options, **follow}) == ""


def test_the_preview_draws_every_setting_that_changes_the_look() -> None:
    svg = to_svg(_screen_with(), PANEL_7IN)
    assert "Not shown" not in svg
    svg = to_svg(_screen_with(settings={"x_axis.title": "Time"}), PANEL_7IN)
    assert "Not shown: x_axis.title" in svg
    svg = to_svg(_screen_with(settings={"point_styles": ("circle",)}), PANEL_7IN)
    assert "Not shown: point_styles" in svg


@pytest.mark.parametrize(
    ("tag", "limits", "numbers"),
    [
        # The numbers of a Floating_PT_32 tag from 0 to 10 are those of a picture of C-more 9.03.
        ("Flow", (0, 10), ["10.0", "8.0", "6.0", "4.0", "2.0", "0.0"]),
        ("Flow", (0, 7), ["7.00", "5.60", "4.20", "2.80", "1.40", "0.00"]),
        ("Flow", (0, 1), ["1.00", "0.80", "0.60", "0.40", "0.20", "0.00"]),
        ("Flow", (0, 100), ["100", "80", "60", "40", "20", "0"]),
        ("Level", (0, 10), ["10", "8", "6", "4", "2", "0"]),
        ("Level", (0, 7), ["7", "6", "5", "4", "3", "2", "1", "0"]),
    ],
)
def test_the_preview_and_the_file_have_the_same_scale(
    tag: str, limits: tuple[int, int], numbers: list[str]
) -> None:
    with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(1, title_bar=False):
        trend(tag=tag, limits=limits, settings={"times": False})
    svg = to_svg(hmi.screens[0], PANEL_7IN)
    assert re.findall(r">(-?[\d.]+)</text>", svg) == numbers
    assert "scale has other numbers" not in svg
    obj = made(tag=tag, limits=limits)
    step = (limits[1] - limits[0]) / obj.y_axis.major
    written = [f"{limits[1] - n * step:.{obj.decimals}f}" for n in range(obj.y_axis.major + 1)]
    assert written == numbers


@pytest.mark.parametrize(("limits", "differs"), [((0, 7), True), ((0, 100), False)])
def test_the_preview_says_that_the_type_of_the_tag_can_change_the_scale(
    limits: tuple[int, int], differs: bool
) -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, title_bar=False):
        trend("L", tag="Not known", limits=limits)
    svg = to_svg(hmi.screens[0], PANEL_7IN)
    assert ("With a Floating_PT_32 tag, the scale has other numbers." in svg) == differs


@pytest.mark.parametrize(
    ("minutes", "time_format", "first", "last"),
    [
        (180, "hours_12", "11:05 AM", "02:05 PM"),
        (180, "hours_12_seconds", "11:05:36 AM", "02:05:36 PM"),
        (180, "hours_24", "11:05", "14:05"),
        (1, "hours_24_seconds", "14:04:36", "14:05:36"),
        # Without the seconds, both ends of a short graph would have the same time.
        (0.5, None, "14:05:06", "14:05:36"),
        (5, None, "14:00:36", "14:05:36"),
        (6, None, "13:59", "14:05"),
        (14 * 60, "hours_12", "12:05 AM", "02:05 PM"),
    ],
)
def test_the_preview_shows_the_time_of_both_ends(
    minutes: float, time_format: str | None, first: str, last: str
) -> None:
    settings = {"time_format": time_format} if time_format else {}
    svg = to_svg(_screen_with(minutes=minutes, settings=settings), PANEL_7IN)
    assert re.findall(r">([\d:]+(?: [AP]M)?)</text>", svg)[-2:] == [first, last]


def test_a_short_interval_shows_the_seconds_too() -> None:
    settings = {"interval": 1, "points": 20}
    svg = to_svg(_screen_with(settings=settings), PANEL_7IN)
    assert ">14:05:16</text>" in svg
    settings = {"interval": 1, "points": 20, "time_format": "hours_24"}
    assert ">14:05</text>" in to_svg(_screen_with(settings=settings), PANEL_7IN)


def test_the_preview_says_that_a_tag_decides_the_times() -> None:
    says = "The times depend on trigger_tag."
    assert says in to_svg(_screen_with(settings={"trigger_tag": "Run"}), PANEL_7IN)
    assert says not in to_svg(_screen_with(), PANEL_7IN)
    settings = {"trigger_tag": "Run", "times": False}
    assert says not in to_svg(_screen_with(settings=settings), PANEL_7IN)


def test_the_preview_shows_the_first_of_several_languages() -> None:
    page = _screen_with(settings={"legend": True})
    obj = page.objects[-1]
    assert isinstance(obj, LineTrendGraph)
    names = (("Tank", *(f"Tank {n}" for n in range(2, 10))),)
    svg = to_svg(replace(page, objects=(replace(obj, line_names=names),)), PANEL_7IN)
    assert ">Tank</text>" in svg
    assert ">Tank 2</text>" not in svg


def _screen_with(**more: Any) -> objects.Screen:
    with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(1, "Main", title_bar=False):
        trend("Level", tag="Level", limits=(0, 100), **more)
    return hmi.screens[0]


# A line of the grid across the chart, and one from the top to the bottom.
ACROSS, DOWN = (rf'd="M\d+ \d+{to}\d+" stroke="#\w+" stroke-dasharray="3 2"' for to in "hv")


@pytest.mark.parametrize(
    ("settings", "gone"),
    [
        ({"x_axis.shown": False}, [DOWN]),
        ({"y_axis.shown": False}, [">60</text>", ACROSS]),
        ({"x_axis.grid": False}, [DOWN]),
        ({"y_axis.grid": False}, [ACROSS]),
        ({"y_axis.tick_numbers": False}, [">60</text>"]),
        ({"times": False}, ["22-DEC-26</text>"]),
    ],
)
def test_a_part_can_be_off(settings: dict[str, bool], gone: list[str]) -> None:
    whole = to_svg(_screen_with(), PANEL_7IN)
    svg = to_svg(_screen_with(settings=settings), PANEL_7IN)
    for pattern in gone:
        assert re.search(pattern, whole)
        assert not re.search(pattern, svg)


@windows
@pytest.mark.parametrize("part", ["x_axis.shown", "y_axis.shown", "y_axis.tick_numbers", "times"])
def test_a_trend_without_a_part_can_be_written(tmp_path: Path, part: str) -> None:
    write_ea9(tmp_path / "a.eap9", [_screen_with(settings={part: False})], TAGS)


def test_style_sets_the_frame_and_the_font_of_the_label() -> None:
    style = Style(frame="none", font=Font("Arial", 12), label_font=Font("Arial", 14))
    obj = made("Level", tag="Level", limits=(0, 100), style=style)
    assert obj.label.font == Font("Arial", 14)
    # The numbers of a scale keep the font of the theme, as those of a gauge do.
    assert obj.number_font == PLANT_LIGHT.with_fonts().note_font
    assert obj.frame == Frame.NONE


def test_the_title_of_an_axis_that_is_too_long() -> None:
    """C-more breaks it into two lines and cuts both."""
    title = "The temperature of the water in tank two"
    settings = {"x_axis.title": title, "y_axis.title": title}
    options: dict[str, Any] = {"tag": "Level", "limits": (0, 100), "size": PANEL_4IN}
    # A picture of C-more 9.03 showed the title of the X axis whole, and that of the left axis cut.
    (left,) = said("A", at=(0, 0, 320, 240), settings=settings, **options).warnings
    assert re.findall("cuts off the title .*? pixels (wide|high)", left) == ["high"]
    # Pictures of C-more 9.03 showed the title of the X axis whole with 265 pixels, and cut with 254.
    for width in (240, 254):
        at = (0, 0, width, 200)
        (narrow,) = said("A", at=at, settings={"x_axis.title": title}, **options).warnings
        assert "Make it at least 265 pixels wide, or use a shorter title." in narrow
    assert (
        said("A", at=(0, 0, 265, 200), settings={"x_axis.title": title}, **options).warnings == ()
    )
    # A chart that has no room for its scale needs another size first.
    (small,) = said("A", at=(0, 0, 200, 150), settings=settings, **options).warnings
    assert "no room for its scale" in small and "cuts off the title" not in small
    short = {"x_axis.title": "Time", "y_axis.title": "Bar"}
    assert said("A", at=(0, 0, 320, 240), settings=short, **options).warnings == ()
    # A title that does not show needs no room.
    assert said("A", at=(0, 0, 320, 240), **options).warnings == ()


def test_a_title_of_an_axis_with_characters_that_the_font_lacks() -> None:
    (warning,) = said("A", tag="Level", limits=(0, 100), settings={"x_axis.title": "水"}).warnings
    assert "C-more shows an empty box in place of '水'" in warning


@pytest.mark.parametrize(
    ("size", "title", "times"),
    [
        ((266, 200), "Temperature in tank two", True),
        ((236, 230), "Temperature in tank two m", True),
        ((470, 260), "Temperature in the second tank of m", True),
        ((236, 196), "Temperature in tank two", False),
    ],
)
def test_the_title_of_the_left_axis_that_c_more_cut(
    size: tuple[int, int], title: str, times: bool
) -> None:
    """C-more's simulator broke each of these titles into two lines."""
    settings = {"y_axis.title": title, "times": times}
    options: dict[str, Any] = {"tag": "Level", "limits": (0, 100), "size": PANEL_4IN}
    (problem,) = said("T", at=(0, 0, *size), settings=settings, **options).warnings
    assert "C-more cuts off the title" in problem
    (high,) = re.findall(r"Make it at least (\d+) pixels high", problem)
    options["size"] = PANEL_7IN
    assert not said("T", at=(0, 0, size[0], int(high)), settings=settings, **options).warnings
