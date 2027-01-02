"""Test what pycmore says about a look that C-more Micro cannot show: a blinking text and a light fill effect.

The simulator of C-more Micro 4.51 showed every text of such a file without blinking, and it drew each light fill effect
as dark as the one without an `a`.
"""

from __future__ import annotations

import itertools
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _micro, objects
from pycmore.ea9._container import MICRO
from pycmore.ea9._micro import is_effect
from pycmore.ea9._object import StyledObject
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9._schema import Each, FillEffect, Prop
from pycmore.ea9._script import made_script, write_script
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.screen_buttons import ChangeScreen
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.screens import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    PanelSize,
    Screen,
    brightness,
    button,
    lamp,
    numeric_display,
    numeric_entry,
    screen_button,
    text,
    text_display,
)

from . import micro_fields as fields
from .test_ea9_script import run as run_script

LIGHT = [effect for effect in FillEffect if effect > 0xFF]
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")


def _screens(add: Callable[[], object], size: PanelSize = PANEL_EA3_4IN) -> Any:
    with Panel(size, PLANT_LIGHT) as hmi:
        with Screen(2, "Main", title_bar=False):
            add()
        with Screen(3, "Pumps"):
            text("Pumps")
    return hmi.screens


def _problem(add: Callable[[], object]) -> str:
    with pytest.raises(LayoutError) as caught:
        _screens(add)
    (problem,) = caught.value.problems
    return problem


BLINKING: list[tuple[Callable[..., object], str]] = [
    (lambda **more: button("Run", tag="Run", **more), "on.text_blink"),
    (lambda **more: button("Run", tag="Run", lamp="Runs", **more), "off.text_blink"),
    (lambda **more: lamp("Run", tag="Runs", **more), "on.text_blink"),
    (lambda **more: numeric_display("Level", tag="Level", **more), "value.text_blink"),
    (lambda **more: numeric_entry("Level", tag="Level", **more), "value.text_blink"),
    (lambda **more: text_display("Name", tag="Name", **more), "value.text_blink"),
    (lambda **more: screen_button("Pumps", to=3, **more), "content.text_blink"),
]


@pytest.mark.parametrize(("call", "setting"), BLINKING, ids=str)
def test_a_text_that_would_not_blink_is_refused(call: Callable[..., object], setting: str) -> None:
    problem = _problem(lambda: call(settings={setting: True}))
    assert f"settings['{setting}'] is True. " in problem
    assert problem.endswith("Nothing blinks in the simulator of C-more Micro. Leave it out.")
    # The advice works, and the other panels accept the setting.
    _screens(call)
    _screens(lambda: call(settings={setting: True}), PANEL_4IN)


@pytest.mark.parametrize("effect", LIGHT, ids=lambda effect: effect.name.lower())
def test_a_light_effect_is_refused_with_the_name_of_the_dark_one(effect: FillEffect) -> None:
    name = effect.name.lower()
    problem = _problem(lambda: button("Run", tag="Run", settings={"on.back_effect": name}))
    dark = name.removesuffix("a")
    assert f"C-more Micro draws it dark, like '{dark}'. Use that one, or leave it out." in problem
    _screens(lambda: button("Run", tag="Run", settings={"on.back_effect": dark}))
    _screens(lambda: button("Run", tag="Run", settings={"on.back_effect": name}), PANEL_4IN)


@pytest.mark.parametrize(
    "call",
    [
        lambda effect: text("Run", settings={"content.back_effect": effect}),
        lambda effect: brightness("Light", settings={"label.back_effect": effect}),
        lambda effect: numeric_display(
            "Level", tag="Level", settings={"value.back_effect": effect}
        ),
    ],
    ids=["text", "label of a brightness", "number"],
)
def test_the_effects_of_every_object_are_those_of_ea1_pgm(call: Callable[[str], object]) -> None:
    assert "like 'vertical_2'" in _problem(lambda: call("vertical_2a"))
    _screens(lambda: call("vertical_2"))


@windows
def test_an_old_project_with_such_looks_can_be_read_and_copied(tmp_path: Path) -> None:
    """EA1-PGM keeps such values of a file, although its dialogs do not offer them."""
    path, effect, blink = tmp_path / "old.mgp", 0x328D, 0x128C
    write_micro(path, _screens(lambda: screen_button("Pumps", to=3, name="Go")))
    parts = parse_project(path.read_bytes(), MICRO)

    def change(obj: ObjectRecord) -> ObjectRecord:
        if obj.name != "Go":
            return obj
        kept = [item for item in obj.properties if item.id not in (effect, blink)]
        light = Property(effect, int(FillEffect.VERTICAL_1A))
        return replace(obj, properties=(*kept, light, Property(blink, True)))

    screens = tuple(
        replace(screen, objects=tuple(map(change, screen.objects))) for screen in parts.screens
    )
    path.write_bytes(format_project(replace(parts, screens=screens), MICRO))

    old = read_micro(path)
    (obj,) = [each for each in old.screens[0].objects if each.name == "Go"]
    assert isinstance(obj, ChangeScreen)
    assert (obj.content.back_effect, obj.content.text_blink) == (FillEffect.VERTICAL_1, True)
    (loss,) = old.losses
    told = "'vertical_1a'. C-more Micro draws it dark. The object has 'vertical_1'."
    assert str(loss).endswith(f"content.back_effect is {told}")
    moved = [str(each) for each in move_screens(old, PANEL_7IN).losses]
    assert [each for each in moved if each.endswith(f"content.back_effect is {told}")]
    comment = " ".join(made_script(old).text.replace("#", "").split())
    assert 'content.back_effect was "vertical_1a".' in comment
    assert "C-more Micro draws it dark. The object has 'vertical_1'." in comment

    write_micro(tmp_path / "copy.mgp", old.screens, old.tags)
    again = read_micro(tmp_path / "copy.mgp")
    assert (again.screens, again.losses) == (old.screens, ())
    # The script gets a problem for a blinking text, so it leaves that out.
    code = made_script(old).text
    assert "vertical_1" in code and "text_blink=" not in code
    assert "text_blink': True" not in code and '"content.text_blink": True' not in code


# Old projects with such looks, for every setting of every type


def _settings(wanted: Callable[[Prop], bool]) -> set[tuple[str, str]]:
    """Return the type and the path of each setting of a C-more Micro that *wanted* returns True for."""
    return {
        (name, prop.path)
        for name, kind in _micro.TYPES.items()
        for prop in CLASSES[name].SETTINGS
        if wanted(prop) and kind.has(prop.id) and prop.id not in kind.calculated | {*kind.unused}
    }


EFFECTS = _settings(lambda prop: is_effect(prop.rule))
BLINKS = _settings(lambda prop: "blink" in prop.path)


def _projects(settings: set[tuple[str, str]]) -> list[str]:
    """Return the names of the projects of `micro_fields` with an object that has one of *settings*."""
    types = {name for name, _ in settings}
    return [
        name
        for name, (screens, _) in fields.PROJECTS.items()
        if any(type(obj).__name__ in types for screen in screens for obj in screen.objects)
    ]


def _run_scripts(old: ScreenProject, folder: Path) -> list[str]:
    """Run both scripts for *old* in *folder*, which has its file, and return their texts."""
    texts = []
    for exact in (False, True):
        write_script(folder / "made.py", old, exact=exact)
        texts.append((folder / "made.py").read_text("utf-8"))
        run_script(texts[-1], folder)
    return texts


def _changed(
    path: Path, project: str, paths: set[tuple[str, str]], value: Callable[[int], object]
) -> set[tuple[str, str]]:
    """Write *project* of `micro_fields` to *path* with other values at *paths*, and return those that it has.

    *value* returns each value for a number that counts up. `write_micro` refuses these values, so they go into the
    file afterwards, as an older pycmore or EA1-PGM wrote them.
    """
    screens, tags = fields.PROJECTS[project]
    write_micro(path, screens, tags)
    parts = parse_project(path.read_bytes(), MICRO)
    names = {kind.name: name for name, kind in _micro.TYPES.items()}
    count, seen = itertools.count(), set()

    def change(obj: ObjectRecord) -> ObjectRecord:
        cls = CLASSES[names[obj.type_name]]
        found = [prop for prop in cls.SETTINGS if (cls.__name__, prop.path) in paths]
        seen.update((cls.__name__, prop.path) for prop in found)
        kept = [item for item in obj.properties if item.id not in {prop.id for prop in found}]
        added = []
        for prop in found:
            new: Any = value(next(count))
            added.append(Property(prop.id, ((0, new),) if isinstance(prop.rule, Each) else new))
        return replace(obj, properties=(*kept, *added))

    screens = tuple(
        replace(screen, objects=tuple(map(change, screen.objects))) for screen in parts.screens
    )
    path.write_bytes(format_project(replace(parts, screens=screens), MICRO))
    return seen


def _plain(screens: Iterable[objects.Screen]) -> list[Any]:
    """Return the objects of *screens* without what the reader could not put into a field."""
    return [
        replace(obj, unread=(), project=None) if isinstance(obj, StyledObject) else obj
        for screen in screens
        for obj in screen.objects
    ]


def _moved(project: ScreenProject) -> tuple[list[Any], list[str]]:
    """Return the objects of *project* on a 7 inch panel, and the objects and functions that the move loses."""
    moved = move_screens(project, PANEL_7IN, allow_loss=True)
    return _plain(moved.screens), [str(loss) for loss in moved.losses if not loss.note]


def test_a_light_effect_for_each_state_is_refused_with_the_dark_ones() -> None:
    def add(*effects: str) -> Any:
        states = {0: "Off", 1: "On"}
        return lambda: text_display(
            "Mode", tag="Mode", states=states, settings={"back_effects": effects}
        )

    assert _problem(add("vertical_1a", "solid")).endswith(
        "C-more Micro draws it dark, like ('vertical_1', 'solid'). Use that one, or leave it out."
    )
    _screens(add("vertical_1", "solid"))


def test_the_projects_have_every_such_setting() -> None:
    there = {type(obj).__name__ for obj in fields.objects()}
    assert {name for name, _ in EFFECTS | BLINKS} <= there
    # Without an ID in `_BLINKING`, a call would accept the blink in silence.
    by_id = {
        (name, prop.path)
        for name in _micro.TYPES
        for prop in CLASSES[name].SETTINGS
        if prop.id in _micro._BLINKING
    }
    assert BLINKS <= by_id


@windows
@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
@pytest.mark.parametrize("name", _projects(EFFECTS))
def test_every_light_effect_of_an_old_project_becomes_the_dark_one(
    name: str, tmp_path: Path
) -> None:
    old, dark = tmp_path / "old.mgp", tmp_path / "dark.mgp"
    found = _changed(old, name, EFFECTS, lambda n: int(LIGHT[n % len(LIGHT)]))
    _changed(dark, name, EFFECTS, lambda n: int(LIGHT[n % len(LIGHT)]) & 0xFF)
    light, usual = read_micro(old), read_micro(dark)
    assert _plain(light.screens) == _plain(usual.screens)
    new = [loss for loss in light.losses if loss not in usual.losses]
    assert {(loss.kind, loss.setting) for loss in new} == found
    assert all("draws it dark. The object has " in loss.reason for loss in new)
    # Each says its effects with their words, and only once what the object has.
    assert not [loss for loss in new if re.search(r"\d{4}", str(loss))]
    for loss in move_screens(light, PANEL_7IN, allow_loss=True).losses:
        assert str(loss).count("The object has ") <= 1, loss

    write_micro(tmp_path / "copy.mgp", light.screens, light.tags)
    assert _plain(read_micro(tmp_path / "copy.mgp").screens) == _plain(usual.screens)
    assert _moved(light) == _moved(usual)
    for code in _run_scripts(light, tmp_path):
        # A comment can name the old effect.
        lines = [line for line in code.splitlines() if not line.lstrip().startswith("#")]
        assert not [effect for effect in LIGHT if f'"{effect.name.lower()}"' in "".join(lines)]


@windows
@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
@pytest.mark.parametrize("name", _projects(BLINKS))
def test_every_blink_of_an_old_project_ends(name: str, tmp_path: Path) -> None:
    old, still = tmp_path / "old.mgp", tmp_path / "still.mgp"
    found = _changed(old, name, BLINKS, lambda _: True)
    _changed(still, name, BLINKS, lambda _: False)
    blinking, usual = read_micro(old), read_micro(still)
    # The fields keep the values of the file, and `write_micro` writes them again.
    styled = [obj for obj in _plain(blinking.screens) if isinstance(obj, StyledObject)]
    assert {(type(obj).__name__, path) for obj in styled for path in _micro.blinks(obj)} == found
    write_micro(tmp_path / "copy.mgp", blinking.screens, blinking.tags)
    assert _plain(read_micro(tmp_path / "copy.mgp").screens) == _plain(blinking.screens)

    assert _moved(blinking) == _moved(usual)
    losses = move_screens(blinking, PANEL_7IN, allow_loss=True).losses
    (note,) = [loss for loss in losses if "Nothing blinked on the C-more Micro" in loss.reason]
    assert note.note
    _run_scripts(blinking, tmp_path)
