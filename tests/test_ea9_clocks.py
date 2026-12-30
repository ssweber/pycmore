"""Tests of `DigitalClock`, `AnalogClock` and `clock`."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._draw import Lines
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Label, ValueStyle, Visibility
from pycmore.ea9._palette import contrast
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Condition, LabelPosition
from pycmore.ea9._values import shown
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PANEL_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    FrameName,
    LayoutError,
    Panel,
    Screen,
    Style,
    Theme,
    clock,
)
from pycmore.ea9.kinds.clocks import AnalogClock, ClockDate, ClockStyle, DigitalClock
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg

from .ea9_reports import report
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
ANALOG_FIELDS = [
    *COMMON,
    *LABEL,
    ("second_hand", True, "General/Display Second Hand"),
    ("back_color", 105, "General/Background Color"),
    ("back_effect", 18, "General/Background Color effect"),
    ("digit_color", 106, "General/Digits Color"),
    ("hand_color", 107, "General/Hour/Minute Hand Color"),
    ("second_hand_color", 108, "General/Display Second Hand/Second Hand Color"),
]


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(DigitalClock, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(DigitalClock, path, value, label, BARE)


def test_the_settings_agree_with_the_table() -> None:
    check_settings(DigitalClock, {"DISPLAYFRAME", "HIDE"})


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(DigitalClock, FIELDS)


def test_every_field_of_an_analog_clock_has_a_row() -> None:
    check_fields_are_complete(AnalogClock, ANALOG_FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), ANALOG_FIELDS)
def test_a_field_of_an_analog_clock_writes_the_property_of_its_label(
    path: str, value: Any, label: str
) -> None:
    check_field(AnalogClock, path, value, label, {"second_hand": None})


def test_the_settings_of_an_analog_clock_agree_with_the_table() -> None:
    check_settings(AnalogClock, {"DISPLAYFRAME", "HIDE"})


def test_an_analog_clock_reads_back_as_it_was_written() -> None:
    check_round_trip(AnalogClock, ANALOG_FIELDS)


def _analog(theme: Theme = PLANT_LIGHT, **common: Any) -> AnalogClock:
    with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test", title_bar=False):
        clock("Time", look="analog", **common)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, AnalogClock)
    return obj


def test_a_clock_with_hands_has_no_second_hand_unless_the_caller_sets_it() -> None:
    plain = _analog()
    assert plain.second_hand is False and plain.second_hand_color is None
    assert (plain.rect.width, plain.rect.height) == (160, 184)
    with_hand = _analog(settings={"second_hand": True})
    assert with_hand.second_hand is True and with_hand.second_hand_color is not None


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK])
def test_each_part_of_a_clock_with_hands_shows_on_its_face(theme: Theme) -> None:
    obj = _analog(theme, settings={"second_hand": True})
    assert obj.back_color is not None
    for color in (obj.digit_color, obj.hand_color, obj.second_hand_color):
        assert color is not None and contrast(color, obj.back_color) >= 3


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK])
def test_the_second_hand_shows_on_every_back_color(theme: Theme) -> None:
    for back in range(128):
        obj = _analog(theme, settings={"second_hand": True, "back_color": back})
        assert obj.back_color == back and obj.second_hand_color is not None
        assert contrast(obj.second_hand_color, back) >= 3, back
    own = _analog(theme, settings={"second_hand": True, "back_color": 17, "second_hand_color": 17})
    assert own.second_hand_color == 17


@pytest.mark.parametrize(
    ("look", "settings", "problem"),
    [
        ("analog", {"second_hand_color": 5}, "second_hand is False. Pass True, or leave"),
        ("analog", {"hours_24": False}, "look='analog' does not have it."),
        ("analog", {"value.text_color": 5}, "look='analog' does not have it."),
        (None, {"second_hand": True}, "Only look='analog' has it."),
        ("digital", {"hand_color": 5}, "Only look='analog' has it."),
        ("round", {}, "look is 'round'. Pass one of 'digital', 'analog'."),
    ],
)
def test_a_setting_of_the_other_look_is_refused(look: Any, settings: Any, problem: str) -> None:
    with pytest.raises(LayoutError) as caught, Panel(PANEL_7IN), Screen(1, "Test"):
        clock("Time", look=look, settings=settings)
    (found,) = caught.value.problems
    assert problem in found


def test_a_clock_whose_face_is_too_small_names_the_size_that_it_needs() -> None:
    def fill(width: int, height: int) -> Any:
        with Panel(PANEL_7IN), Screen(1, "Test"):
            clock("Time", look="analog", width=width, height=height)

    errors, (warned,) = report(lambda: fill(50, 70))
    assert errors == ()
    size = re.search(
        r"wide, so its numbers are hard to read. Make it at least (\d+) x (\d+)", warned
    )
    assert size is not None
    assert report(lambda: fill(int(size[1]), int(size[2]))) == ((), ())
    assert len(report(lambda: fill(int(size[1]) - 1, int(size[2]))).warnings) == 1


def test_the_preview_of_a_clock_with_hands() -> None:
    def picture(obj: AnalogClock) -> str:
        return to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)

    plain, seconds = picture(_analog()), picture(_analog(settings={"second_hand": True}))
    # Two hands, or three.
    assert (plain.count("<path"), seconds.count("<path")) == (2, 3)
    assert re.findall(r"<text[^>]*>([^<]*)</text>", plain) == ["Time", "3", "6", "9", "12"]
    # Without a label, C-more 9.03 draws only the face.
    bare = picture(AnalogClock("CK", RECT, frame=PLANT_LIGHT.frame))
    assert "Time" not in bare
    # The page of the screen, and a mark for each hour that has no number.
    assert bare.count("<rect") == 1 + 8 and plain.count("<rect") > 1 + 8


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
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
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
        return to_svg(objects.Screen(1, "One", (obj,)), PANEL_7IN)

    plain = DigitalClock("CK", RECT, content=content)
    changed = replace(plain, **{path: value})
    assert not list(plain.ignored_problems())
    if svg(changed) != svg(plain):
        assert not list(changed.ignored_problems())
        return
    with pytest.raises(
        ValueError, match=f"{path} is {shown(value)}. It has no effect, because content"
    ):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (changed,))], [])
    refused = rf"settings\['{path}'\] has no effect.*, or leave {path} out\."
    with pytest.raises(LayoutError, match=refused):
        with Panel(PANEL_7IN), Screen(1, "Test"):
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
    with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test"):
        clock("Time", settings=settings)
    svg = to_svg(hmi.screens[0], PANEL_7IN)
    assert text in svg
    assert 'stroke="#ff0000"' not in svg


@pytest.mark.parametrize("points", range(8, 29))
def test_a_clock_never_gets_a_line_that_is_too_long(points: int) -> None:
    """The date goes to a line of its own exactly at the widths at which the line would get a red mark."""
    font = Font("Arial", points)
    whole = Lines(("14:05:36 22-DEC-26",), font).text_width("14:05:36 22-DEC-26", micro=False)[0]
    for width in (whole - 1, whole):
        settings = {"content": "time_and_date", "value.font": font, "frame": "none"}
        with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
            clock("", width=int(width), height=120, settings=settings)
        svg = to_svg(hmi.screens[0], PANEL_7IN)
        assert ("14:05:36 22-DEC-26" in svg) == (width == whole)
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
        with Panel(PANEL_7IN) as hmi, Screen(1, "Test"):
            clock("Time", width=width, style=Style(frame=frame))
        assert ("14:05:36 22-DEC-26" in to_svg(hmi.screens[0], PANEL_7IN)) == (width == least)
