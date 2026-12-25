"""Test the arguments that `settings=` accepts too, and the settings that have two fields."""

from __future__ import annotations

import inspect
from dataclasses import fields
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._calls import KINDS
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import get_field
from pycmore.ea9._schema import FONT as FONT_RULE
from pycmore.ea9._schema import OPTION_OF, OPTIONS, Choice, words
from pycmore.ea9.build import PANEL_7IN, LayoutError, button, panel, screen, screen_list, switch
from pycmore.ea9.objects import BarStyle, Screen
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import LIMITS, Theme

from . import test_ea9_feel as feel
from .ea9_reports import report

without_jet = feel.without_jet
FONT = Font("Verdana", 24)

# `look=` changes how an object is drawn, and never what a press does. Each function that has it is
# here with the reason why that is true. The help of C-more 9.03 describes the styles.
LOOKS = {
    "bar": "It has no press. The words are the direction of the bar, or a ring.",
    "box": "It has no press. The words are shapes.",
    "button": "The words are shapes. A press does the same in both.",
    "clock": "It has no press. The words are digits or hands.",
    "gauge": "It has no press. The words are scales with other angles.",
    "lamp": "It has no press.",
    "language_button": "The same two shapes as a button.",
    "recipe_button": "The same two shapes as a button.",
    "recipe_table_button": "The same two shapes as a button.",
    "screen_list": "The words arrange the buttons. Each button shows the same screen in each.",
    "selector": "The words arrange the buttons and make them square or round. With off=, none is round.",
    "slider": "The words are the direction of the scale. A press writes the number at that place.",
    "valve": "It has no press. The words are the side of the actuator.",
    "switch": "The words are pictures. A press changes the tag to its other state in each.",
    "system_button": "The same two shapes as a button.",
}
# Here `object_style` changes what a press does, so `settings=` calls it as C-more does.
STYLES = {
    "numeric_entry": "With no_keypad, a press opens no keypad.",
    "text_entry": "With no_keypad, a press opens no keypad.",
    "thumbwheel": "With direct, each press writes the number.",
    "up_down": "With one_button, no press can change the number in the other direction.",
}
# With `lamp=`, a button is an object of another type.
WITH_A_LAMP = {"lamp": "The lamp"}
OPTIONAL = [
    pytest.param(function, more, name, id=f"{function}-{'lamp-' if more else ''}{name}")
    for function, kind in KINDS.items()
    for more in ({}, WITH_A_LAMP)[: 2 if function == "button" else 1]
    for name in OPTIONS
    if name in {p.name for p in feel._optional(function)}
]


def _call(function: str, /, **more: Any) -> Any:
    return feel._add(function, feel._good(function) | more)


def _problems(function: str, /, **more: Any) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught:
        _call(function, **more)
    return caught.value.problems


def _values(function: str, name: str) -> list[Any]:
    if name == "look":
        rule = KINDS[function].settings()["look"].rule
        assert isinstance(rule, Choice) and rule.enum is not None
        found = list(words(rule.enum))
        # The other words are the drawings of C-more Micro. `tests/test_micro_drawings.py` tests them.
        return found[:2] if function == "lamp" else found
    return {"press_delay": [0.5, 2, 10], "label": ["Pump 1", "Two\nlines"], "font": [FONT]}[name]


def test_a_small_font_is_a_warning_in_every_setting_of_every_function() -> None:
    # Without these settings, the object has no use for the font.
    needed: dict[tuple[str, str], dict[str, Any]] = {
        ("screen_list", "content.font"): {"object_type": "popup", "content.text": "Open"},
        ("up_down", "content.font"): {"object_style": "one_button"},
    }
    seen = set()
    for function, kind in KINDS.items():
        names = [name for name, setting in kind.settings().items() if setting.rule is FONT_RULE]
        more: dict[str, Any] = {"label": "Pump"} if "label.font" in names else {}
        for name in names:
            for points in (8, 12):
                settings = {name: Font("Arial", points)} | needed.get((function, name), {})
                fill = partial(_call, function, **more, settings=settings)
                errors, found = report(fill)
                assert errors == (), (function, name)
                small = [text for text in found if "has a font of 8 points, below the smal" in text]
                assert len(small) == (points == 8), (function, name)
            seen.add((function, name))
    assert {
        ("recipe_table_button", "sheet_font"),
        ("bar", "divisions.font"),
        ("text", "font"),
    } <= seen
    # `panel` checks the fonts of a theme by this table.
    assert set(LIMITS) == {field.name for field in fields(Theme) if field.name.endswith("_font")}


def test_the_functions_that_have_each_argument() -> None:
    """A function has the argument if its object has the fields. `look` has a list of its own."""
    for name in ("press_delay", "label"):
        fields = set(OPTIONS[name])
        for function, kind in KINDS.items():
            has = fields <= {prop.path for prop in kind.cls.SETTINGS}
            assert (name in kind.arguments) == has, (function, name)
    assert [function for function, kind in KINDS.items() if "font" in kind.arguments] == ["text"]
    assert len(OPTIONAL) == 32


def test_look_never_changes_what_a_press_does() -> None:
    kinds = {
        f: k
        for f, k in KINDS.items()
        if k.looks or "object_style" in {p.path for p in k.cls.SETTINGS}
    }
    assert {f for f, kind in kinds.items() if "look" in kind.arguments} == set(LOOKS)
    assert kinds.keys() - LOOKS.keys() == set(STYLES)
    for function, kind in kinds.items():
        assert ("look" in kind.settings()) == (function in LOOKS)
        assert ("object_style" in kind.settings()) == (function in STYLES)
        # `NO_LOOK` has the settings that the picture does not show.
        assert function in STYLES or "object_style" not in kind.cls.NO_LOOK


@pytest.mark.parametrize("function", STYLES)
def test_a_function_without_look_names_the_setting_of_c_more(function: str) -> None:
    (problem,) = _problems(function, look="round")
    assert f"look= is not an argument of {function}. {function} accepts label, tag, " in problem
    (problem,) = _problems(function, settings={"look": "round"})
    assert "settings['look'] is not a setting. Use 'object_style' instead." in problem


@pytest.mark.parametrize("more", [{}, WITH_A_LAMP], ids=["button", "lamp"])
def test_release_delay_has_the_seconds(more: dict[str, Any]) -> None:
    obj = _call("button", settings={"release_delay": 2.5}, **more)
    assert (obj.release_delay, obj.release_delay_seconds) == (True, 2.5)


def test_an_entry_with_one_path_does_not_hide_a_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(OPTIONS, "digits_shown", ("display.total_digits",))  # type: ignore[arg-type]
    monkeypatch.setitem(OPTION_OF, "display.total_digits", "digits_shown")
    settings = {"display.total_digits": 3, "display.shown": False}
    (problem,) = _problems("slider", settings=settings)
    assert "settings['display.total_digits'] has no effect, because display.shown is not" in problem


@pytest.mark.parametrize(("function", "form", "name"), OPTIONAL)
def test_the_argument_and_the_setting_write_the_same_bytes(
    function: str, form: dict[str, Any], name: str, tmp_path: Path, without_jet: None
) -> None:
    for value in _values(function, name):
        files = []
        for more in ({name: value}, {"settings": {name: value}}):
            obj = _call(function, **form, **more)
            # The two looks of a clock are two types, which have no field for it.
            assert function == "clock" or get_field(obj, OPTIONS[name][-1]) is not None
            path = tmp_path / f"{len(files)}.eap9"
            write_ea9(path, [Screen(1, "Test", (obj,)), Screen(2, "Other")], feel._tags(obj))
            files.append((path.read_bytes(), to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)))
        assert files[0] == files[1], value


@pytest.mark.parametrize(("function", "form", "name"), OPTIONAL)
def test_a_wrong_value_has_the_same_reason_in_both_places(
    function: str, form: dict[str, Any], name: str
) -> None:
    for value in (5.75, True, feel.WORDS[name].bad[1]):
        (argument,) = _problems(function, **form, **{name: value})
        (setting,) = _problems(function, **form, settings={name: value})
        assert f": {name} is" in argument
        assert setting == argument.replace(f": {name} is", f": settings['{name}'] is")


@pytest.mark.parametrize(("function", "form", "name"), OPTIONAL)
def test_the_same_setting_in_both_places_is_an_error(
    function: str, form: dict[str, Any], name: str
) -> None:
    value = _values(function, name)[0]
    (problem,) = _problems(function, **form, **{name: value, "settings": {name: value}})
    assert f"settings['{name}'] sets a field that {name}= decides. Use {name}= instead." in problem


@pytest.mark.parametrize("function", KINDS)
def test_the_error_for_the_old_name_gives_the_argument(function: str) -> None:
    known = KINDS[function].settings()
    for name in OPTIONS.keys() & known.keys():
        for path in OPTIONS[name]:
            if path == name:
                continue  # `press_delay` is also the name of a field.
            assert path not in known
            (problem,) = _problems(function, settings={path: 1})
            instead = f"{name}=" if name in KINDS[function].arguments else repr(name)
            advice = f"Use {instead} instead"
            label = inspect.signature(KINDS[function].function).parameters.get("label")
            if path == "label.shown" and label is not None and label.default is label.empty:
                advice = 'Pass "" as the label for an object without a label.'
            assert f"settings['{path}']" in problem and advice in problem


@pytest.mark.parametrize("function", KINDS)
def test_settings_can_set_every_field(function: str) -> None:
    for cls in KINDS[function].classes:
        settings = KINDS[function].settings(cls)
        props = [prop for setting in settings.values() for prop in setting.props]
        assert sorted(prop.path for prop in props) == sorted(prop.path for prop in cls.SETTINGS)


def test_a_label_that_is_the_first_argument_is_not_a_setting() -> None:
    (problem,) = _problems("lamp", settings={"label": "Pump 1"})
    assert "settings['label'] sets a field that label= decides. Use label= instead." in problem


def test_none_in_settings_turns_the_option_off() -> None:
    settings = {"press_delay": None, "label": None, "look": None}
    obj = _call("button", settings=settings)
    assert (obj.press_delay, obj.press_delay_seconds) == (False, None)
    assert (obj.label.shown, obj.label.text, obj.object_style) == (False, None, None)


@pytest.mark.parametrize(
    ("function", "more"),
    [
        ("button", {"action": "toggle"}),
        ("button", {"action": "toggle", **WITH_A_LAMP}),
        ("switch", {}),
    ],
)
def test_a_release_delay_without_effect_is_reported_once(
    function: str, more: dict[str, Any]
) -> None:
    (problem,) = _problems(function, settings={"release_delay": 2}, **more)
    assert problem.count("settings['release_delay'] has no effect") == 1


def test_none_in_settings_is_the_default_of_c_more() -> None:
    """Without the setting, a bar goes to the right. C-more's own default goes up."""
    assert _call("bar").object_style is BarStyle.RIGHT
    assert _call("bar", look=None).object_style is BarStyle.RIGHT
    obj = _call("bar", settings={"look": None})
    assert obj.object_style is None and obj.rect.height > obj.rect.width


def test_a_reason_names_what_the_caller_wrote() -> None:
    with pytest.raises(LayoutError) as caught, panel(PANEL_7IN), screen(1, "Test"):
        switch("Mode", tag="A", look="rocker_up", settings={"on.text_blink": True})
        screen_list(to=(1,), look="grid", settings={"object_type": "popup", "content.text": "S"})
        button("Go", tag="A", action="toggle", press_delay=2, settings={"password": True})
    rocker, popup, password = caught.value.problems
    assert "a rocker shows no text. Pass another look, or leave it out." in rocker
    assert ": look has no effect, because object_type is 'popup'" in popup
    assert "settings['password'] has no effect, because press_delay is on." in password
