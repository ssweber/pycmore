"""Tests of `DigitalClock` and `clock`."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._object import Label, ValueStyle, Visibility
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Condition, LabelPosition
from pycmore.ea9._values import shown
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_7IN,
    PLANT_LIGHT,
    FrameName,
    LayoutError,
    Style,
    Theme,
    clock,
    panel,
    screen,
)
from pycmore.ea9.kinds.clocks import ClockDate, ClockStyle, DigitalClock
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg

from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    choices,
)

FIELDS = [
    *COMMON,
    *LABEL,
    ("content", 1, "Clock Display/Clock Display Style"),
    ("hours_24", True, "Clock Display/24 Hour Mode"),
    ("seconds", True, "Clock Display/Show Second"),
    ("date_format", 3, "Clock Display/Date Format"),
    ("value.text_color", 105, "Clock Display/Text Color"),
    ("value.back_color", 106, "Clock Display/Back Color"),
    ("value.back_effect", 18, "Clock Display/Back Color effect"),
    ("value.font", FONT, "Clock Display/Font"),
    ("value.text_blink", True, "Clock Display/Text Blink"),
    ("value.back_blink", True, "Clock Display/Back Blink"),
]
BARE = {"content": None, "hours_24": None, "seconds": None, "date_format": None}


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(DigitalClock, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(DigitalClock, path, value, label, BARE)


def test_the_settings_agree_with_the_table() -> None:
    check_settings(DigitalClock, {"DISPLAYFRAME", "HIDE"})


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(DigitalClock, FIELDS)


def test_a_member_of_an_enum_has_the_number_of_its_label() -> None:
    styles = choices("DigitalClock", "Clock Display/Clock Display Style")
    assert styles == {0: "Time", 1: "Date", 2: "Time and Date"}
    assert {s.value: s.name.replace("_AND_", " and ").title() for s in ClockStyle} == {
        number: text.title() for number, text in styles.items()
    }
    dates = choices("DigitalClock", "Clock Display/Date Format")
    assert {d.value: d.name for d in ClockDate} == {
        number: text.upper().replace("-", "_").replace("/", "_") for number, text in dates.items()
    }


def test_a_clock_has_every_argument() -> None:
    with panel(PANEL_7IN) as hmi, screen(1, "Test", title_bar=False):
        clock(
            "Time",
            at=(10, 20, 300, 100),
            name="Panel clock",
            visible="Shown",
            settings={"hours_24": False, "date_format": ClockDate.MM_DD_YY},
        )
    colors, label = PLANT_LIGHT.reading, PLANT_LIGHT.label
    assert hmi.screens[0].objects[1] == DigitalClock(
        "Panel clock",
        Rect(10, 20, 300, 100),
        frame=PLANT_LIGHT.frame,
        visibility=Visibility(True, "Shown", Condition.EQUAL, 1),
        content=ClockStyle.TIME_AND_DATE,
        hours_24=False,
        seconds=True,
        date_format=ClockDate.MM_DD_YY,
        value=ValueStyle(colors.text, colors.back, font=PLANT_LIGHT.with_fonts().button_font),
        label=Label(
            shown=True,
            text="Time",
            text_color=label.text,
            back_color=label.back,
            font=PLANT_LIGHT.with_fonts().label_font,
            position=LabelPosition.TOP,
        ),
    )


@pytest.mark.parametrize("content", [None, *ClockStyle])
@pytest.mark.parametrize(
    ("path", "value"),
    [("hours_24", False), ("seconds", False), ("date_format", ClockDate.MM_DD_YY)],
)
def test_a_setting_of_a_part_that_the_clock_does_not_show_is_refused(
    content: ClockStyle | None, path: str, value: Any, tmp_path: Path
) -> None:
    def svg(obj: DigitalClock) -> str:
        return to_svg(Screen(1, "One", (obj,)), PANEL_7IN)

    plain = DigitalClock("CK", RECT, content=content)
    changed = replace(plain, **{path: value})
    assert not list(plain.ignored_problems())
    if svg(changed) != svg(plain):
        assert not list(changed.ignored_problems())
        return
    with pytest.raises(
        ValueError, match=f"{path} is {shown(value)}. It has no effect, because content"
    ):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "One", (changed,))], [])
    refused = rf"settings\['{path}'\] has no effect.*, or leave {path} out\."
    with pytest.raises(LayoutError, match=refused):
        with panel(PANEL_7IN), screen(1, "Test"):
            clock("Time", settings={"content": content, path: value})


@pytest.mark.parametrize(
    ("settings", "text"),
    [({}, "14:05:36 22-DEC-26"), ({"hours_24": False}, "02:05:36 PM 22-DEC-26")],
)
@pytest.mark.parametrize("theme", [PLANT_LIGHT, CLASSIC])
def test_the_time_and_the_date_of_a_standard_clock_fit_on_one_line(
    theme: Theme, settings: dict[str, Any], text: str
) -> None:
    """In the Classic theme, C-more 9.03 cuts off a date below the time."""
    with panel(PANEL_7IN, theme) as hmi, screen(1, "Test"):
        clock("Time", settings=settings)
    svg = to_svg(hmi.screens[0], PANEL_7IN)
    assert text in svg
    assert 'stroke="#ff0000"' not in svg


# The least width at which C-more 9.03 wrote both on one line, in Arial 16 bold.
@pytest.mark.parametrize(
    ("frame", "least"),
    [("none", 187), ("simple", 187), ("classic", 214), ("double", 212), ("raised", 222)],
)
def test_the_date_is_below_the_time_in_a_clock_that_is_too_narrow(
    frame: FrameName, least: int
) -> None:
    for width in (least - 1, least):
        with panel(PANEL_7IN) as hmi, screen(1, "Test"):
            clock("Time", width=width, style=Style(frame=frame))
        assert ("14:05:36 22-DEC-26" in to_svg(hmi.screens[0], PANEL_7IN)) == (width == least)
