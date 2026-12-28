"""Tests of the roles that a user adds to a theme with `Theme.roles`."""

from __future__ import annotations

import copy
import pickle
import sys
from collections.abc import Callable
from dataclasses import asdict, replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import build
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._panels import PanelSize
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA9_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    Theme,
    box,
    button,
    circle,
    gauge,
    lamp,
    panel,
    picture_button,
    popup,
    recipe_button,
    screen,
    screen_button,
    switch,
    text,
    text_display,
)
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.ea9.objects import IndicatorLight
from pycmore.ea9.project import write_ea9
from pycmore.ea9.read import read_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import BUTTONS, STATES, Colors, meant_role
from pycmore.tags import Device

from .ea9_reports import report
from .test_ea9_feel import PICTURES

CLEANING = Colors(text=15, back=60)
THEME = replace(PLANT_LIGHT, roles={"cleaning": CLEANING})

# Each call that accepts a role for a state, with the role as its argument.
CALLS: dict[str, Callable[[Any], None]] = {
    "lamp": lambda role: lamp("L", tag="T", role=role),
    "box": lambda role: box(tag="T", role=role),
    "box without a tag": lambda role: box(role=role),
    "circle": lambda role: circle(tag="T", role=role),
    "line": lambda role: build.line(tag="T", role=role),
    "text_display": lambda role: text_display("D", tag="N", states={2: "CIP"}, roles={2: role}),
    "gauge": lambda role: gauge("G", tag="N", limits=(0, 100), zones={role: (0, 100)}),
    "button": lambda role: button("B", tag="T", role=role),
    "button with a lamp": lambda role: button("B", tag="T", lamp="Run", on="CIP", role=role),
    "switch": lambda role: switch("S", tag="T", role=role),
    "picture_button": lambda role: picture_button(PICTURES[0], tag="T", role=role),
    "recipe_button": lambda role: recipe_button("R", values={"T": True}, role=role),
    "screen_button": lambda role: screen_button("Go", to=1, role=role),
}
# A C-more Micro has no switch, no text for each number of a tag, and no shape that shows a tag.
NOT_ON_MICRO = {"switch", "text_display", "box", "circle", "line"}


def last(hmi: Any) -> Any:
    """Return the last object of the first screen of *hmi*."""
    return hmi.screens[0].objects[-1]


def built(fill: Callable[[], None], size: PanelSize = PANEL_7IN, theme: Theme = THEME) -> Any:
    """Return the panel with one screen that *fill* fills. There must be no warning."""
    made: list[Any] = []

    def run() -> None:
        with panel(size, theme) as hmi, screen(1, "Test"):
            fill()
        made.append(hmi)

    assert report(run) == ((), ())
    return made[0]


def problem(fill: Callable[[], None], theme: Theme = THEME, own: Theme | None = None) -> str:
    """Return the only error of a screen with the theme *own* on a panel with *theme*."""

    def run() -> None:
        with panel(PANEL_7IN, theme), screen(1, "Test", theme=own):
            fill()

    (found,), _ = report(run)
    return found


# The objects


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA9_7IN, PANEL_EA3_4IN], ids=str)
@pytest.mark.parametrize("call", CALLS)
def test_each_object_and_its_preview_show_the_color(call: str, size: PanelSize) -> None:
    if size.micro and call in NOT_ON_MICRO:
        pytest.skip("A C-more Micro does not have it.")
    hmi = built(partial(CALLS[call], "cleaning"), size)

    color = f"#{PALETTE[CLEANING.back].lower()}"
    values = {"N": 2} if call == "text_display" else {}
    assert color in to_svg(hmi.screens[0], size, state="on", values=values).lower()


@pytest.mark.parametrize("call", CALLS)
def test_an_object_looks_as_with_a_built_in_role_of_the_same_colors(call: str) -> None:
    theme = replace(THEME, info=CLEANING)
    own, usual = (
        last(built(partial(CALLS[call], role), theme=theme)) for role in ("cleaning", "info")
    )

    # The two objects are from different calls, so compare what the file would have.
    assert own.look(theme, "cleaning") == usual.look(theme, "info")
    assert repr(replace(own, added_by="")) == repr(replace(usual, added_by=""))


def test_a_text_on_a_box_gets_the_colors_of_the_role() -> None:
    def fill() -> None:
        box(role="cleaning", at=(0, 0, 400, 200))
        text("CIP", at=(20, 20, 200, 60))

    # For a color that no role has, pycmore would choose black or white.
    theme = replace(PLANT_LIGHT, roles={"cleaning": Colors(text=24, back=60)})
    words = last(built(fill, theme=theme))
    assert (words.content.text_color, words.content.back_color) == (24, 60)


def test_a_popup_accepts_a_role_of_the_theme() -> None:
    with panel(PANEL_7IN, THEME) as hmi:
        with screen(1, "Main"):
            screen_button("CIP", to="CIP")
        with popup(101, "CIP", tag="Show_CIP"):
            lamp("CIP", tag="T", role="cleaning")
    lamps = [obj for obj in hmi.screens[1].objects if isinstance(obj, IndicatorLight)]
    assert [obj.on.back_color for obj in lamps] == [60]


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
@pytest.mark.parametrize(
    ("size", "write", "read"),
    [
        (PANEL_7IN, write_ea9, read_ea9),
        (PANEL_EA9_7IN, write_ea9, read_ea9),
        (PANEL_EA3_4IN, write_micro, read_micro),
    ],
    ids=["CM5", "EA9", "Micro"],
)
def test_the_file_has_the_colors_of_the_role(
    size: PanelSize, write: Any, read: Any, tmp_path: Path
) -> None:
    tag = Device("click").tag("CIP", "C1")
    with panel(size, THEME) as hmi, screen(1, "Test"):
        lamp("CIP", tag=tag, role="cleaning")
        button("Clean", tag=tag, role="cleaning")
    path = tmp_path / ("a.mgp" if size.micro else "a.eap9")
    write(path, hmi)

    objects = {type(obj).__name__: obj for obj in read(path).screens[0].objects}
    light, push = objects["IndicatorLight"], objects["PushButton"]
    for caption in (light.on, push.on, push.off):
        assert (caption.text_color, caption.back_color) == (15, 60)
    assert light.off.back_color == PLANT_LIGHT.idle.back


@pytest.mark.parametrize("name", ["cleaning", "stop_cip", "E_Stop"])
def test_pycmore_never_takes_a_role_for_a_stop(name: str) -> None:
    def fill(role: str) -> None:
        button("Jog", tag="Jog", visible="Fault", at=(0, 0, 200, 100), on_top=True)
        button("CIP", tag="CIP", role=role, at=(0, 0, 200, 100), on_top=True)
        button("Next", tag="Next", visible="Ready", at=(0, 0, 200, 100), on_top=True)

    def warnings(role: str) -> list[str]:
        theme = replace(PLANT_LIGHT, roles={name: CLEANING})

        def run() -> None:
            with panel(PANEL_7IN, theme), screen(1, "Test"):
                fill(role)

        errors, found = report(run)
        assert errors == ()
        return [each.partition(": ")[2] for each in found]

    assert warnings(name) == warnings("secondary") != warnings("stop")


@pytest.mark.parametrize("own", [None, THEME], ids=["panel", "screen"])
def test_a_stop_with_a_role_of_your_own_gets_a_warning(own: Theme | None) -> None:
    def fill() -> None:
        with panel(PANEL_7IN, PLANT_LIGHT if own else THEME), screen(1, "Test", theme=own):
            button("Stop", tag="Stop", role="cleaning")

    errors, (warning,) = report(fill)
    assert errors == ()
    assert "has the role 'cleaning'. If this button stops something, pass role=\"stop\"." in warning


def test_the_error_about_the_role_of_a_stop_lists_the_role_too() -> None:
    found = problem(lambda: button("Stop", tag="Stop", role="fault"))
    assert "Did you mean 'stop'? Pass one of " in found
    assert found.endswith("cleaning.")


# The errors


@pytest.mark.parametrize("word", ["step", "top", "stopped", "starting", "started", "restart"])
def test_another_word_is_not_taken_for_start_or_stop(word: str) -> None:
    assert meant_role(word, BUTTONS) is None
    assert "Did you mean" not in problem(lambda: button("B", tag="T", role=word))


@pytest.mark.parametrize(
    ("word", "role"),
    [
        ("stopp", "stop"),
        ("Stop", "stop"),
        ("stat", "start"),
        ("starts", "start"),
        ("ligth", "light"),
    ],
)
def test_a_typo_gets_a_hint(word: str, role: str) -> None:
    assert meant_role(word, BUTTONS) == role


def test_the_next_role_gets_the_hint_if_start_is_too_far() -> None:
    assert meant_role("restart", ["start", "restart_cip"]) == "restart_cip"


@pytest.mark.parametrize("call", CALLS)
def test_a_wrong_name_gets_a_hint_and_the_list_has_the_role(call: str) -> None:
    found = problem(partial(CALLS[call], "cleening"))
    assert "'cleening'" in found
    assert "Did you mean 'cleaning'? Pass one of " in found
    assert found.endswith("cleaning.")


@pytest.mark.parametrize("call", CALLS)
def test_a_theme_without_the_role_does_not_know_it(call: str) -> None:
    found = problem(partial(CALLS[call], "cleaning"), PLANT_LIGHT)
    assert "'cleaning'" in found and "Did you mean" not in found
    assert "cleaning" not in found.partition("Pass one of ")[2]


def test_a_shape_with_a_tag_lists_the_role_too() -> None:
    assert problem(lambda: box(tag="T", role="panel")).endswith(", cleaning.")


def test_the_theme_of_the_screen_counts_before_that_of_the_panel() -> None:
    def cip() -> None:
        lamp("CIP", tag="T", role="cleaning")

    with panel(PANEL_7IN, PLANT_LIGHT) as hmi, screen(1, "Test", theme=THEME):
        cip()
    assert last(hmi).on.back_color == 60
    assert "role is 'cleaning'. Pass one of" in problem(cip, THEME, own=PLANT_DARK)


@pytest.mark.parametrize("wrong", ["idle", "title", "border", "roles", "colors", "with_fonts"])
def test_another_name_of_the_theme_is_no_role(wrong: str) -> None:
    assert f"role is '{wrong}'. " in problem(lambda: lamp("L", tag="T", role=wrong))


def test_an_object_without_a_role_for_a_state_has_none_of_your_own() -> None:
    assert THEME.known_roles(("setpoint", "reading")) == ("setpoint", "reading")
    assert THEME.known_roles(BUTTONS) == (*BUTTONS, "cleaning")


def test_a_common_word_is_a_role_if_the_theme_has_it() -> None:
    mine = replace(PLANT_LIGHT, roles={"fault": CLEANING})
    built(lambda: lamp("L", tag="T", role="fault"), theme=mine)
    assert "Did you mean 'fault'?" in problem(lambda: lamp("L", tag="T", role="Fault"), mine)
    # The other words still get the hint of pycmore.
    assert "Did you mean 'danger'?" in problem(lambda: lamp("L", tag="T", role="error"), mine)
    assert "Did you mean 'danger'?" in problem(lambda: lamp("L", tag="T", role="fault"))


# The theme


def test_a_theme_copies_the_roles() -> None:
    mine = {"cleaning": CLEANING}
    theme = replace(PLANT_LIGHT, roles=mine)
    mine["other"] = CLEANING
    assert type(theme.roles) is dict
    assert theme.roles == {"cleaning": CLEANING}
    assert replace(theme, border=3).roles is not theme.roles
    assert PLANT_LIGHT.roles == {}


def test_the_repr_of_a_theme_shows_the_roles_as_code() -> None:
    assert repr(PLANT_LIGHT).endswith(", roles={})")
    assert repr(THEME).endswith(", roles={'cleaning': Colors(text=15, back=60)})")


def test_asdict_of_a_theme_has_the_roles() -> None:
    assert asdict(PLANT_LIGHT)["roles"] == {}
    assert asdict(THEME)["roles"] == {"cleaning": {"text": 15, "back": 60}}


def test_a_theme_with_roles_compares_and_has_a_hash() -> None:
    same = replace(PLANT_LIGHT, roles={"cleaning": CLEANING})
    assert same == THEME != PLANT_LIGHT
    assert hash(same) == hash(THEME)
    assert THEME != replace(PLANT_LIGHT, roles={"cleaning": Colors(0, 60)})


@pytest.mark.parametrize(
    "change",
    [
        Theme.with_fonts,
        lambda theme: theme.on(60, "cleaning"),
        lambda theme: replace(theme, border=3),
        copy.copy,
        copy.deepcopy,
        lambda theme: pickle.loads(pickle.dumps(theme)),
    ],
    ids=["with_fonts", "on", "replace", "copy", "deepcopy", "pickle"],
)
def test_a_copy_of_a_theme_keeps_the_roles(change: Callable[[Theme], Theme]) -> None:
    assert change(THEME).roles == THEME.roles


@pytest.mark.parametrize("name", [*STATES, "title", "start", "secondary", "current", "Success"])
def test_a_color_of_the_theme_cannot_be_a_role_of_your_own(name: str) -> None:
    with pytest.raises(ValueError) as caught:
        replace(PLANT_LIGHT, roles={name: CLEANING})
    assert str(caught.value) == (
        f"{name!r} cannot be a role of your own, because the theme has a color with that name. "
        "Change that color of the theme instead, or choose another name."
    )


@pytest.mark.parametrize("name", ["frame", "border", "title_font", "roles"])
def test_another_field_of_the_theme_cannot_be_a_role_of_your_own(name: str) -> None:
    with pytest.raises(ValueError, match="because the theme has a field with that name"):
        replace(PLANT_LIGHT, roles={name: CLEANING})


@pytest.mark.parametrize("name", ["", "in place", "clean-up", "kühlen", "cleaning\n", 5, None])
def test_a_name_has_only_letters_digits_and_underscores(name: Any) -> None:
    with pytest.raises(ValueError, match="Use only the letters A to Z, digits and _"):
        replace(PLANT_LIGHT, roles={name: CLEANING})


@pytest.mark.parametrize("roles", [None, "cleaning", ["cleaning"], CLEANING])
def test_the_roles_are_a_dictionary(roles: Any) -> None:
    with pytest.raises(TypeError, match="Pass roles of a theme as a dictionary, such as "):
        replace(PLANT_LIGHT, roles=roles)


@pytest.mark.parametrize("value", [None, 60, (15, 60), {"text": 15, "back": 60}])
def test_the_value_of_a_role_is_colors(value: Any) -> None:
    with pytest.raises(TypeError, match="Pass the role cleaning of a theme as Colors, as in "):
        replace(PLANT_LIGHT, roles={"cleaning": value})
