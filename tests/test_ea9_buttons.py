"""Tests of the switch and the button with a lamp in `pycmore.ea9.kinds.buttons`.

`tests/test_ea9_objects.py` tests the push button.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from typing import Any

import pytest

from pycmore.ea9 import kinds, objects, project
from pycmore.ea9._checks import needed_tag_problems
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import Picture
from pycmore.ea9._object import ProjectContents
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9._records import Property
from pycmore.ea9._schema import ButtonAction, Condition, LabelPosition, SoundType
from pycmore.ea9.build import (
    Panel,
    Screen,
    button,
    group,
    language_button,
    numeric_entry,
    picture_button,
    recipe_button,
    recipe_table_button,
    screen_button,
    selector,
    switch,
    text_entry,
)
from pycmore.ea9.kinds import (
    AlarmMessage2,
    BitmapButton,
    ChangeScreen,
    Image,
    IndicatorButton,
    NumericEntry,
    PushButton,
    RadioButton,
    Recipe,
    ScreenSelector,
    SetLanguage,
    Switch,
    SwitchStyle,
    TextEntry,
)
from pycmore.ea9.objects import Caption, Label, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import BUTTONS, MEANINGS, Theme
from pycmore.tags import Tag, TagDataType

from .ea9_one_call import added, problem
from .ea9_reports import report
from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    THEMES,
    caption_rows,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)
from .test_ea9_feel import PICTURES


def words_rows(prefix: str, group: str) -> list[tuple[str, Any, str]]:
    return [
        (f"{prefix}.text", "Words", f"{group}/Text"),
        (f"{prefix}.text_color", 101, f"{group}/Text Color"),
        (f"{prefix}.font", FONT, f"{group}/Font"),
        (f"{prefix}.text_blink", True, f"{group}/Text Blink"),
    ]


PRESS = [
    ("press_delay", True, "Option/Press Delay"),
    ("press_delay_seconds", 2.5, "Option/Press Delay/Value"),
    ("release_delay", True, "Option/Release Delay"),
    ("release_delay_seconds", 3.0, "Option/Release Delay/Value"),
    ("sound", 1, "Option/Sound/Sound Type"),
    ("password", True, "Password"),
]
SWITCH = [
    *COMMON,
    *LABEL,
    *words_rows("on", "On Text"),
    *words_rows("off", "Off Text"),
    *PRESS,
    ("tag", "tag2", "General/Button Tag"),
    ("action", ButtonAction.SET_ON, "General/Object Type"),
    ("object_style", SwitchStyle.LEVER_UP, "General/Object Style"),
    ("back_color", 77, "General/Back Color"),
]
WITH_A_LAMP = [
    *COMMON,
    *LABEL,
    *caption_rows("on", "On Text"),
    *caption_rows("off", "Off Text"),
    *PRESS,
    ("tag", "tag2", "General/Button Tag"),
    ("lamp", "tag3", "General/Indicator Tag"),
    ("action", ButtonAction.SET_ON, "General/Object Type"),
    ("object_style", 1, "General/Object Style"),
]


BIT = Tag("T", TagDataType.DISCRETE)


def refused(tmp_path: Any, obj: Any, *tags: Tag) -> str:
    with pytest.raises(ValueError) as caught:
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "Test", (obj,))], tags)
    return str(caught.value)


# The switch.


def test_every_field_of_a_switch_has_a_row() -> None:
    check_fields_are_complete(Switch, SWITCH)


@pytest.mark.parametrize(("path", "value", "label"), SWITCH)
def test_a_field_of_a_switch_writes_the_property_of_its_label(
    path: str, value: Any, label: str
) -> None:
    check_field(Switch, path, value, label, {"action": None})


def test_the_settings_of_a_switch_agree_with_the_table() -> None:
    check_settings(
        Switch,
        without_a_field={
            "DISPLAYFRAME", "EXTENSION", "HIDE", "INTERLOCK", "INTERLOCKCONDITION",
            "INTERLOCKTAGID", "INTERLOCKVALUE", "PASSWORDMASTER", "PASSWORDGROUP", "SOUNDNAME",
        },
    )  # fmt: skip


def test_a_switch_reads_back_as_it_was_written() -> None:
    check_round_trip(Switch, SWITCH)


def test_switch_puts_each_argument_in_its_field() -> None:
    obj = added(
        lambda: switch(
            "Valve",
            tag="Valve_Cmd",
            on="OPEN",
            off="SHUT",
            name="SW_1",
            visible="Ready",
            at=(10, 20, 170, 150),
            look="lever_up",
            press_delay=2,
            settings={"locked": True},
        )
    )

    font = Font("Arial", 16, bold=True)
    assert obj == Switch(
        "SW_1",
        obj.rect,
        tag="Valve_Cmd",
        action=ButtonAction.TOGGLE,
        object_style=SwitchStyle.LEVER_UP,
        frame=25,
        back_color=5,
        on=Caption(text="OPEN", text_color=15, font=font),
        off=Caption(text="SHUT", text_color=15, font=font),
        label=Label(
            shown=True,
            text="Valve",
            text_color=0,
            back_color=12,
            font=Font("Arial", 12),
            position=LabelPosition.TOP,
        ),
        press_delay=True,
        press_delay_seconds=2,
        visibility=Visibility(True, "Ready", Condition.EQUAL, 1),
        locked=True,
    )
    assert (obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height) == (10, 20, 170, 150)


def _shown(style: SwitchStyle, state: str) -> str:
    obj = added(lambda: switch("S", tag="T", settings={"look": style}))
    return to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN, state=state)


def _middle(svg: str, text: str) -> tuple[float, float]:
    (found,) = re.findall(rf'<text x="([\d.]+)" y="([\d.]+)"[^>]*>{text}</text>', svg)
    return float(found[0]), float(found[1])


@pytest.mark.parametrize("style", SwitchStyle)
def test_the_preview_has_the_texts_where_cmore_has_them(style: SwitchStyle) -> None:
    svg = _shown(style, "off")

    assert svg != _shown(style, "on")
    if style in (SwitchStyle.ROCKER_ACROSS, SwitchStyle.ROCKER_UP):
        assert ">ON<" not in svg and ">OFF<" not in svg
        return
    on, off = _middle(svg, "ON"), _middle(svg, "OFF")
    if style in (SwitchStyle.SLIDE_UP, SwitchStyle.LEVER_UP):
        assert on[0] == off[0] and on[1] < off[1]
    else:
        assert off[0] < on[0] and on[1] == off[1]


def test_the_knob_of_the_preview_points_at_the_text_of_the_state() -> None:
    for state, side in (("off", -1), ("on", 1)):
        svg = _shown(SwitchStyle.ROTARY, state)
        (ends,) = re.findall(r'<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="([\d.]+)"', svg)
        x1, y1, x2, y2 = map(float, ends)
        assert y2 < y1
        assert (x2 - x1) * side > 0


@pytest.mark.parametrize("key", [0x13ED, 0x23EF, 0x307B, 0x53F0])
@pytest.mark.parametrize(
    "cls",
    [
        PushButton,
        IndicatorButton,
        BitmapButton,
        Switch,
        RadioButton,
        ChangeScreen,
        ScreenSelector,
        TextEntry,
        SetLanguage,
        Recipe,
        AlarmMessage2,
    ],
)
def test_an_interlock_is_refused(tmp_path: Any, cls: Any, key: int) -> None:
    value = {0x13ED: True, 0x23EF: 1, 0x307B: 1, 0x53F0: 1.0}[key]
    obj = cls("S", RECT, extra=(Property(key, value),))

    assert "C-more drops the interlock of this object" in refused(tmp_path, obj, BIT)


@pytest.mark.parametrize("cls", [PushButton, ChangeScreen])
def test_an_interlock_that_is_off_is_accepted(cls: Any) -> None:
    obj = cls("S", RECT, extra=(Property(0x13ED, False),))

    assert not list(project._extra_problems("S", obj))  # noqa: SLF001


def test_a_switch_refuses_a_tag_and_a_sound_that_do_not_fit(tmp_path: Any) -> None:
    obj = Switch("S", RECT, tag="N", sound=SoundType.SOUND_LIBRARY)

    text = refused(tmp_path, obj, Tag("N", TagDataType.SIGNED_INT_16))

    assert "tag is 'N', a tag of the type Signed_int_16. Pass a Discrete tag." in text
    assert "sound is 'sound_library'" in text


def test_a_switch_has_no_back_color_for_a_text() -> None:
    found = problem(lambda: switch("S", tag="T", settings={"on.back_color": 5}))

    assert "settings['on.back_color'] is not a setting." in found


# A button with a lamp.


def test_every_field_of_a_button_with_a_lamp_has_a_row() -> None:
    check_fields_are_complete(IndicatorButton, WITH_A_LAMP)


@pytest.mark.parametrize(("path", "value", "label"), WITH_A_LAMP)
def test_a_field_of_a_button_with_a_lamp_writes_the_property_of_its_label(
    path: str, value: Any, label: str
) -> None:
    check_field(IndicatorButton, path, value, label)


def test_the_settings_of_a_button_with_a_lamp_agree_with_the_table() -> None:
    check_settings(
        IndicatorButton,
        without_a_field={
            "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
            "INTERLOCKVALUE", "PASSWORDMASTER", "PASSWORDGROUP", "SOUNDNAME",
        },
    )  # fmt: skip


def test_a_button_with_a_lamp_reads_back_as_it_was_written() -> None:
    check_round_trip(IndicatorButton, WITH_A_LAMP)


def test_a_button_with_a_lamp_puts_each_argument_in_its_field() -> None:
    obj = added(
        lambda: button(
            "Start",
            tag="Pump_Start",
            lamp="Pump_Run",
            on="Runs",
            role="warning",
            action="momentary_off",
            name="LB_1",
            visible="Ready",
            at=(10, 20, 170, 90),
            settings={"release_delay": 2, "off.text_blink": True},
        )
    )

    font = Font("Arial", 16, bold=True)
    assert obj == IndicatorButton(
        "LB_1",
        obj.rect,
        tag="Pump_Start",
        lamp="Pump_Run",
        action=ButtonAction.MOMENTARY_OFF,
        frame=25,
        on=Caption(text="Runs", text_color=0, back_color=24, font=font),
        off=Caption(text="Start", text_color=15, back_color=5, font=font, text_blink=True),
        release_delay=True,
        release_delay_seconds=2,
        visibility=Visibility(True, "Ready", Condition.EQUAL, 1),
    )
    assert (obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height) == (10, 20, 170, 90)


def test_the_lamp_of_the_button_shows_without_another_text() -> None:
    for theme in THEMES:
        obj = added(lambda: button("Start", tag="A", lamp="B"), theme)

        assert (obj.on.text, obj.off.text) == ("Start", "Start")
        assert obj.action == ButtonAction.MOMENTARY_ON
        assert obj.on.back_color != obj.off.back_color


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("role", IndicatorButton.ROLES)
@pytest.mark.filterwarnings("ignore:.* has lamp=")
def test_a_button_with_a_lamp_has_the_color_of_its_role_while_the_lamp_is_on(
    role: Any, theme: Theme
) -> None:
    obj = added(lambda: button("Go", tag="A", lamp="B", role=role), theme)

    look = getattr(theme, role)
    dark = look if role == "stop" else theme.secondary
    assert (obj.on.back_color, obj.on.text_color) == (look.back, look.text)
    assert (obj.off.back_color, obj.off.text_color) == (dark.back, dark.text)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.filterwarnings("ignore:.* has lamp=")
def test_the_role_of_a_button_without_role_depends_on_the_lamp(theme: Theme) -> None:
    def button_with(**options: Any) -> Any:
        return added(lambda: button("Go", tag="A", name="N", **options), theme)

    assert button_with() == button_with(role="secondary")
    assert button_with(lamp="B") == button_with(lamp="B", role="success")
    assert button_with(lamp="B") != button_with(lamp="B", role="secondary")


EACH_BUTTON: dict[str, Any] = {
    "button": lambda **role: button("Go", tag="A", **role),
    "button with a lamp": lambda **role: button("Go", tag="A", lamp="B", **role),
    "switch": lambda **role: switch("Go", tag="A", **role),
    "picture_button": lambda **role: picture_button(PICTURES[0], tag="A", **role),
    "recipe_button": lambda **role: recipe_button("Go", values={"A": True}, **role),
}


@pytest.mark.parametrize("kind", EACH_BUTTON)
@pytest.mark.filterwarnings("ignore:.* has lamp=")
def test_each_button_accepts_every_role_for_a_button(kind: str) -> None:
    looks = {repr(added(partial(EACH_BUTTON[kind], role=role))) for role in BUTTONS}

    # A theme can give two roles one color, and PLANT_LIGHT does not.
    assert len(looks) == len(BUTTONS) == 9


@pytest.mark.parametrize("kind", EACH_BUTTON)
def test_a_wrong_role_lists_each_role_of_a_button_with_its_meaning(kind: str) -> None:
    found = problem(partial(EACH_BUTTON[kind], role="stopp"))

    assert "role is 'stopp'. Did you mean 'stop'? Pass one of secondary (any other" in found
    assert all(f"{role} ({MEANINGS[role]})" in found for role in BUTTONS)


@pytest.mark.parametrize("role", ["start", "stop"])
def test_a_button_that_writes_no_tag_is_no_start_and_no_stop(role: str) -> None:
    found = problem(lambda: screen_button("Go", to=1, role=role))

    assert f"role is '{role}'. Pass one of secondary (any other button), primary" in found
    assert found.endswith("light (on, and nothing to do), current.")


@pytest.mark.parametrize(
    "add",
    [
        lambda: button("Start", tag="A", lamp="A"),
        lambda: button("Start", tag=Tag("A", TagDataType.DISCRETE), lamp="A"),
        lambda: picture_button(PICTURES[0], tag="A", lamp="A"),
    ],
    ids=["button", "a Tag", "picture_button"],
)
def test_a_lamp_that_is_the_tag_is_refused(add: Any) -> None:
    found = problem(add)

    assert "lamp is 'A'. It is the same as tag. Leave lamp= out, and the " in found
    assert found.endswith(" shows its tag.")


@pytest.mark.parametrize("options", [{}, {"lamp": "B"}], ids=["without a lamp", "with a lamp"])
def test_settings_are_no_second_way_to_pass_the_lamp(options: dict[str, Any]) -> None:
    def said(setting: str) -> str:
        return problem(lambda: button("Go", tag="A", settings={setting: "C"}, **options))

    assert "settings['lamp'] sets a field that lamp= decides. Use lamp= instead." in said("lamp")
    assert "settings['feedback'] is not a setting." in said("feedback")


def test_the_settings_of_a_button_work_with_a_lamp_too() -> None:
    settings: Any = {"look": "round", "on.back_blink": True, "label.text_color": 5}
    obj = added(lambda: button("Go", tag="A", lamp="B", label="P", settings=settings))

    assert isinstance(obj, IndicatorButton)
    assert (obj.object_style, obj.on.back_blink, obj.label.text_color) == (1, True, 5)
    wrong: Any = {"on.back_blink": 7}
    assert "settings['on.back_blink'] is 7." in problem(
        lambda: button("Go", tag="A", lamp="B", settings=wrong)
    )


def test_the_names_of_the_two_buttons_start_with_the_letters_of_their_types() -> None:
    assert added(lambda: button("Go", tag="A")).name == "PB_A"
    assert added(lambda: button("Go", tag="A", lamp="B")).name == "LB_A"


def test_a_button_with_a_lamp_needs_both_tags(tmp_path: Any) -> None:
    text = refused(tmp_path, IndicatorButton("B", RECT))

    assert "tag is None. Pass a Discrete tag." in text
    assert "lamp is None. Pass a Discrete tag." in text


def test_both_tags_of_a_button_with_a_lamp_are_discrete(tmp_path: Any) -> None:
    number = Tag("N", TagDataType.SIGNED_INT_16)
    text = refused(tmp_path, IndicatorButton("B", RECT, tag="N", lamp="N"), number)

    for path in ("tag", "lamp"):
        assert f"{path} is 'N', a tag of the type Signed_int_16. Pass a Discrete tag." in text


# The settings that C-more ignores.

CLASSES: list[Any] = [PushButton, IndicatorButton, BitmapButton, Switch]
_SHOWN = Image(Picture(1, 1, bytes(3)))
# What a type needs besides its tag.
NEEDED: dict[Any, dict[str, Any]] = {
    IndicatorButton: {"lamp": "T"},
    BitmapButton: {"lamp": "T", "on": _SHOWN, "off": _SHOWN},
}
MOMENTARY = (ButtonAction.MOMENTARY_ON, ButtonAction.MOMENTARY_OFF)


def pressed(cls: Any, **fields: Any) -> Any:
    """Return a button with every tag that it needs."""
    more = NEEDED.get(cls, {})
    return cls("B", RECT, tag="T", **more, **fields)


def problems_of(obj: Any) -> list[str]:
    """Return the problems of *obj* that `write_ea9` reports.

    A `write_ea9` that succeeds takes seconds, because it makes the tag database.
    """
    contents = ProjectContents({"T": BIT}, (1,))
    return [*needed_tag_problems(obj), *obj.problems(contents), *obj.ignored_problems()]


def test_write_ea9_reports_a_setting_with_no_effect(tmp_path: Any) -> None:
    obj = pressed(PushButton, action=ButtonAction.MOMENTARY_ON, password=True)

    assert "PushButton 'B': password is True. It has no effect" in refused(tmp_path, obj, BIT)


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("action", [None, *ButtonAction])
@pytest.mark.parametrize("delay", [False, True])
def test_write_ea9_refuses_a_password_that_cmore_ignores(
    cls: Any, action: ButtonAction | None, delay: bool
) -> None:
    fields = {"action": action, "press_delay": delay}
    found = problems_of(pressed(cls, password=True, **fields))

    assert problems_of(pressed(cls, **fields)) == []
    assert len(found) == (action in MOMENTARY or delay)
    for text in found:
        assert "password is True. It has no effect, because" in text
        assert ("C-more has no password for a momentary action" in text) == (action in MOMENTARY)
        assert ("no password for a button with a press delay" in text) == (action not in MOMENTARY)


@pytest.mark.parametrize("state", ["on", "off"])
def test_the_advice_about_a_password_says_what_another_action_changes(state: str) -> None:
    (found,) = problems_of(pressed(PushButton, action=f"momentary_{state}", password=True))

    assert found.endswith(
        f"because action is 'momentary_{state}'. C-more has no password for a momentary action, so "
        "anyone could press the button. Leave password out. For a password, pass "
        f"'set_{state}' or 'toggle', and set the password in C-more after the import. With "
        f"these actions, the tag stays {state} after the operator lets go."
    )


@pytest.mark.parametrize("cls", CLASSES)
@pytest.mark.parametrize("action", [None, *ButtonAction])
def test_write_ea9_refuses_a_release_delay_without_a_momentary_action(
    cls: Any, action: ButtonAction | None
) -> None:
    obj = pressed(cls, action=action, release_delay=True)
    found = problems_of(obj)

    assert len(found) == (action not in MOMENTARY)
    assert all("release_delay is True. It has no effect, because only" in text for text in found)


@pytest.mark.parametrize("cls", CLASSES)
def test_write_ea9_refuses_the_time_of_a_delay_that_is_not_on(cls: Any) -> None:
    (found,) = problems_of(pressed(cls, press_delay_seconds=3))

    assert "press_delay_seconds is 3. It has no effect, because press_delay is not on." in found


@pytest.mark.parametrize("cls", CLASSES)
def test_write_ea9_refuses_a_button_with_no_tag(cls: Any) -> None:
    more = NEEDED.get(cls, {})
    (found,) = problems_of(cls("B", RECT, **more))

    assert "tag is None. Pass a Discrete tag." in found


NO_GROUP = "pycmore cannot set the password group of an object yet"
WITH_PASSWORD = [
    cls for cls in kinds.CLASSES.values() if any(p.path == "password" for p in cls.SETTINGS)
]


@pytest.mark.parametrize("cls", WITH_PASSWORD)
def test_write_ea9_refuses_a_password_without_a_group(tmp_path: Any, cls: Any) -> None:
    more = {"action": ButtonAction.TOGGLE} if cls in CLASSES else {}
    found = refused(tmp_path, cls("B", RECT, password=True, **more), BIT)

    assert f"{cls.__name__} 'B': password is True. {NO_GROUP}" in found
    assert "set the password of the object in C-more after the import" in found


@pytest.mark.parametrize(
    ("cls", "key"),
    [(ChangeScreen, 0x141B), (ChangeScreen, 0x141C), (PushButton, 0x141C), (NumericEntry, 0x141C)],
)
def test_write_ea9_refuses_a_password_in_extra(tmp_path: Any, cls: Any, key: int) -> None:
    assert NO_GROUP in refused(tmp_path, cls("B", RECT, extra=(Property(key, True),)), BIT)


@pytest.mark.parametrize(
    "fill",
    [
        lambda settings: button("Go", tag="A", action="toggle", settings=settings),
        lambda settings: button("Go", tag="A", lamp="B", action="set_on", settings=settings),
        lambda settings: switch("Go", tag="A", settings=settings),
        lambda settings: selector("Go", tag="N", states={1: "a", 2: "b"}, settings=settings),
        lambda settings: numeric_entry("Go", tag="N", settings=settings),
        lambda settings: text_entry("Go", tag="S", settings=settings),
        lambda settings: language_button("Go", language=1, settings=settings),
        lambda settings: recipe_button("Go", values={"N": 1}, settings=settings),
        lambda settings: recipe_table_button(
            "Go", sheet="S", recipes={"R": {"N": 1}}, settings=settings
        ),
    ],
)
def test_the_call_refuses_a_password_without_a_group(fill: Callable[[Any], None]) -> None:
    assert f"settings['password'] is True. {NO_GROUP}" in problem(lambda: fill({"password": True}))
    added(lambda: fill({"password": False}))


@pytest.mark.parametrize(
    "fill",
    [
        lambda: button("Go", tag="A", settings={"password": True}),
        lambda: button("Go", tag="A", lamp="B", settings={"password": True}),
        lambda: switch("Go", tag="A", settings={"password": True}, press_delay=2),
    ],
)
def test_the_call_names_a_password_that_cmore_ignores(fill: Callable[[], None]) -> None:
    assert "settings['password'] has no effect, because" in problem(fill)


def test_a_rocker_refuses_texts() -> None:
    rocker = {"look": SwitchStyle.ROCKER_UP}
    obj = added(lambda: switch("S", tag="T", on="OPEN", off="SHUT", settings=rocker))
    found = problems_of(obj)

    assert len(found) == 2
    assert "on.text is 'OPEN'. It has no effect, because a rocker shows no text." in found[0]
    assert "off.text is 'SHUT'. It has no effect, because a rocker shows no text." in found[1]
    assert problems_of(added(lambda: switch("S", tag="T", settings=rocker))) == []


# The sizes.


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(
    ("style", "size"),
    [
        (SwitchStyle.ROTARY, (160, 144)),
        (SwitchStyle.SLIDE_ACROSS, (256, 144)),
        (SwitchStyle.LEVER_ACROSS, (240, 144)),
        (SwitchStyle.SLIDE_UP, (160, 168)),
        (SwitchStyle.LEVER_UP, (160, 168)),
    ],
)
def test_the_standard_texts_fit_beside_the_picture(
    theme: Theme, style: SwitchStyle, size: tuple[int, int]
) -> None:
    obj = added(lambda: switch("S", tag="T", settings={"look": style}), theme)

    assert (obj.rect.width, obj.rect.height) == size
    assert "stroke-dasharray" not in to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)


def test_a_switch_has_room_for_a_finger_inside_its_label_and_frame() -> None:
    errors, (found, texts) = report(lambda: added(lambda: switch("S", tag="T", height=60)))

    assert errors == ()
    assert "C-more has no room for the text 'OFF'" in texts
    assert (
        "is 160 x 60 pixels. Its label, its frame and what it shows leave 142 x 23 pixels to press. "
        "60 x 60 is recommended for a finger on this panel." in found
    )


@pytest.mark.parametrize("label", ["Valve", "Valve\n2", "Valve\n2\nnorth"])
@pytest.mark.parametrize("theme", THEMES)
def test_the_check_for_a_finger_counts_the_frame_and_the_font_of_the_theme(
    theme: Theme, label: str
) -> None:
    def placed(height: int | None) -> Any:
        def fill() -> None:
            with group("Valves"):
                switch(label, tag="T", height=height)

        with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test", title_bar=False):
            fill()
        return hmi.screens[0].objects[-1]

    standard = placed(None)
    assert standard.frame == theme.frame and standard.label.back_color == theme.panel.back
    spare = standard.pressed_box(standard.rect).height - PANEL_7IN.touch
    lowest = placed(standard.rect.height - spare)
    assert lowest.pressed_box(lowest.rect).height == PANEL_7IN.touch

    errors, (found,) = report(lambda: placed(lowest.rect.height - 1))
    assert errors == ()
    assert re.search(f"leave [0-9]+ x {PANEL_7IN.touch - 1} pixels to press", found)


@pytest.mark.parametrize("theme", THEMES)
def test_a_button_with_a_lamp_and_a_label_has_room_for_a_finger(theme: Theme) -> None:
    settings = {"label": "Pump"}
    obj = added(lambda: button("Go", tag="A", lamp="B", settings=settings), theme)

    assert obj.pressed_box(obj.rect).height >= PANEL_7IN.touch
