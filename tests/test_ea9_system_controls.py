"""Tests of `system_button`, `brightness` and `volume`, and of their four types."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._object import Caption, ProjectContents
from pycmore.ea9._palette import contrast
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Frame, ObjectStyle
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PANEL_4IN,
    PANEL_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    Screen,
    Theme,
    brightness,
    system_button,
    volume,
)
from pycmore.ea9.kinds.system_controls import (
    ActiveScreenSaver,
    AdjustContrast,
    IncDecHour,
    VolumeControl,
)
from pycmore.ea9.kinds.up_downs import StepOperation
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg

from .ea9_reports import report
from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    caption_rows,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    choices,
    properties,
)

BACK = [
    ("value.back_color", 106, "Back Color"),
    ("value.back_effect", 18, "Back Color effect"),
    ("value.back_blink", True, "Back Blink"),
]
BUTTON: Any = [*COMMON, *LABEL, *caption_rows("content", "Object Text")]
PASSWORD = ("password", True, "Password")
FIELDS: dict[type, Any] = {
    ActiveScreenSaver: [*BUTTON, ("object_style", 1, "General/Object Style"), PASSWORD],
    IncDecHour: [*BUTTON, ("operation", 1, "General/Operation Type"), PASSWORD],
    AdjustContrast: [
        *COMMON,
        *LABEL,
        ("value.text_color", 105, "Object Digits/Text Color"),
        ("value.font", FONT, "Object Digits/Font"),
        ("value.text_blink", True, "Object Digits/Text Blink"),
        *((path, value, f"Object Digits/{label}") for path, value, label in BACK),
        PASSWORD,
    ],
    VolumeControl: [
        *COMMON,
        *LABEL,
        *((path, value, f"Object Text/{label}") for path, value, label in BACK),
        # C-more's Property List of this type has no label for the password.
        ("password", True, "PASSWORD"),
    ],
}
HIDDEN = {
    "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID", "INTERLOCKVALUE",
    "PASSWORDMASTER", "PASSWORDGROUP",
}  # fmt: skip
WITHOUT: dict[type, set[str]] = {
    ActiveScreenSaver: set(),
    IncDecHour: {"OBJECTSTYLE"},
    AdjustContrast: set(),
    # The first is in `FIXED`. The others have an effect only in the style with a text.
    VolumeControl: {
        "OBJECTSTYLE", "OPERATE", "TEXT", "TEXTFORECOLOR", "TEXTFONTID", "TEXTFOREBLINK",
        "TEXTALIGNMENT",
    },
}  # fmt: skip
THEMES = [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK]
ARROWS = {"brightness": brightness, "volume": volume}


@pytest.mark.parametrize("cls", FIELDS)
def test_every_field_has_a_row(cls: type) -> None:
    check_fields_are_complete(cls, FIELDS[cls])


@pytest.mark.parametrize(
    ("cls", "path", "value", "label"),
    [
        pytest.param(cls, *row, id=f"{cls.__name__}-{row[0]}")
        for cls, rows in FIELDS.items()
        for row in rows
    ],
)
def test_a_field_writes_the_property_of_its_label(
    cls: type, path: str, value: Any, label: str
) -> None:
    check_field(cls, path, value, label)


@pytest.mark.parametrize("cls", FIELDS)
def test_the_settings_agree_with_the_table(cls: type) -> None:
    check_settings(cls, HIDDEN | WITHOUT[cls])


@pytest.mark.parametrize("cls", FIELDS)
def test_an_object_reads_back_as_it_was_written(cls: type) -> None:
    check_round_trip(cls, FIELDS[cls])


def test_the_buttons_of_the_hour_have_the_numbers_of_c_more() -> None:
    texts = choices("IncDecHour", "General/Operation Type")
    assert texts == {StepOperation.ADD: "+(Increment)", StepOperation.SUBTRACT: "-(Decrement)"}


def test_a_volume_control_has_the_style_with_the_bars() -> None:
    fitted = VolumeControl("V", RECT).fitted(ProjectContents({}, frozenset()))
    assert properties(fitted)[0x2674] == 1
    assert choices("VolumeControl", "General/Object Style")[1]


def _added(fill: Any, size: Any = PANEL_7IN, theme: Theme = PLANT_LIGHT) -> Any:
    with Panel(size, theme) as hmi, Screen(1, "Test", title_bar=False):
        fill()
    return hmi.screens[0].objects[-1]


def _problem(fill: Any) -> str:
    with pytest.raises(LayoutError) as caught:
        _added(fill)
    (problem,) = caught.value.problems
    return problem


def test_a_button_turns_the_screen_off() -> None:
    obj = _added(lambda: system_button("Screen off", action="screen_off", look="round", name="N"))
    colors, font = PLANT_LIGHT.secondary, PLANT_LIGHT.with_fonts().button_font
    assert obj == ActiveScreenSaver(
        "N",
        obj.rect,
        frame=PLANT_LIGHT.frame,
        content=Caption("Screen off", colors.text, colors.back, font=font),
        object_style=ObjectStyle.ROUND,
    )


@pytest.mark.parametrize(
    ("action", "operation"),
    [("hour_up", StepOperation.ADD), ("hour_down", StepOperation.SUBTRACT)],
)
def test_a_button_changes_the_hour(action: Any, operation: StepOperation) -> None:
    obj = _added(lambda: system_button("Hour", action=action, label="Clock"))
    assert type(obj) is IncDecHour
    assert (obj.operation, obj.content.text, obj.label.text) == (operation, "Hour", "Clock")
    assert obj.pressed_box(obj.rect).height >= PANEL_7IN.touch


@pytest.mark.parametrize("word", ["round", "oval"])
@pytest.mark.parametrize("where", ["look", "settings['look']"])
def test_a_button_for_the_hour_is_always_a_rectangle(where: str, word: str) -> None:
    def add(look: Any) -> None:
        more: Any = {"look": look} if where == "look" else {"settings": {"look": look}}
        system_button("Hour", action="hour_up", name="N", **more)

    problem = _problem(lambda: add(word))
    assert problem.endswith(
        f": {where} is '{word}'. The button with action='hour_up' is always a rectangle. Pass "
        "'rectangle', or leave look= out."
    )
    plain = _added(lambda: system_button("Hour", action="hour_up", name="N"))
    assert _added(lambda: add("rectangle")) == _added(lambda: add(None)) == plain


@pytest.mark.parametrize("action", ["screen_on", "HOUR_UP", None, 3])
def test_a_wrong_action_names_the_words(action: Any) -> None:
    problem = _problem(lambda: system_button("Go", action=action))
    assert "Pass one of 'screen_off', 'hour_up', 'hour_down'." in problem


@pytest.mark.parametrize("frame", Frame)
@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN])
@pytest.mark.parametrize("function", ARROWS)
def test_each_arrow_has_room_for_a_finger_in_every_frame(
    function: str, size: Any, frame: Frame
) -> None:
    obj = _added(lambda: ARROWS[function]("Panel"), size, replace(PLANT_LIGHT, frame=frame))
    box = obj.pressed_box(obj.rect)
    assert box.width // obj.BUTTONS >= size.touch and box.height >= size.touch


@pytest.mark.parametrize(
    ("function", "size", "buttons"),
    [
        ("brightness", (110, 136), "2 buttons is 53 x 65"),
        ("volume", (150, 136), "3 buttons is 43 x 67"),
        ("volume", (240, 90), "3 buttons is 70 x 30"),
    ],
)
def test_arrows_that_are_too_small_are_a_warning(
    function: str, size: tuple[int, int], buttons: str
) -> None:
    width, height = size
    errors, (warned,) = report(
        lambda: _added(lambda: ARROWS[function]("P", width=width, height=height))
    )
    assert errors == ()
    assert f"Each of its {buttons} pixels. 60 x 60 is recommended for a finger" in warned


@pytest.mark.parametrize("theme", THEMES)
def test_the_black_bars_of_a_volume_show_on_every_theme(theme: Theme) -> None:
    obj = _added(lambda: volume("Volume"), theme=theme)
    assert contrast(0, obj.value.back_color) >= 4.5


def test_a_dark_color_behind_the_bars_is_refused(tmp_path: Path) -> None:
    problem = _problem(lambda: volume("Volume", settings={"value.back_color": 0}))
    advice = "C-more draws the bars in black, so the operator could not see them. Pass a lighter"
    assert f"settings['value.back_color'] is 0. {advice}" in problem

    obj = _added(lambda: volume("Volume"))
    dark = replace(obj, value=replace(obj.value, back_color=0))
    with pytest.raises(ValueError, match=re.escape(advice)):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (dark,))], [])


@pytest.mark.parametrize("name", ["value.text_color", "value.font", "content.text"])
def test_a_setting_without_effect_on_a_volume_is_refused(name: str) -> None:
    assert f"settings['{name}'] is not a setting" in _problem(
        lambda: volume("Volume", settings={name: 5})
    )


def test_the_preview_shows_the_arrows() -> None:
    def picture(fill: Any) -> str:
        return to_svg(objects.Screen(1, "Test", (_added(fill),)), PANEL_7IN)

    light, loud = picture(lambda: brightness("Light")), picture(lambda: volume("Sound"))
    assert light.count("<polygon") == 2 and ">10</text>" in light and ">Light</text>" in light
    # Two arrows and a speaker.
    assert loud.count("<polygon") == 3 and ">MIN</text>" in loud and ">Sound</text>" in loud


@pytest.mark.parametrize("cls", [AdjustContrast, VolumeControl])
@pytest.mark.parametrize("side", [1, 20, 40])
def test_the_preview_of_a_tiny_object_has_no_error(cls: type, side: int) -> None:
    obj = PLANT_LIGHT.style(cls("X", Rect(0, 0, side, side)), "reading")
    assert "NaN" not in to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)
    assert 'width="-' not in to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)
