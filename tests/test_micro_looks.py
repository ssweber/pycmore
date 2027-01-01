"""Test what pycmore says about a look that C-more Micro cannot show: a blinking text and a light fill effect.

The simulator of C-more Micro 4.51 showed every text of such a file without blinking, and it drew each light fill effect
as dark as the one without an `a`.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._container import MICRO
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9._schema import FillEffect
from pycmore.ea9._script import made_script
from pycmore.ea9.kinds.screen_buttons import ChangeScreen
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.screens import (
    PANEL_4IN,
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
    assert "draws this effect dark, so the object has 'vertical_1'" in loss.reason

    write_micro(tmp_path / "copy.mgp", old.screens, old.tags)
    again = read_micro(tmp_path / "copy.mgp")
    assert (again.screens, again.losses) == (old.screens, ())
    # The script gets a problem for a blinking text, so it leaves that out.
    code = made_script(old).text
    assert "vertical_1" in code and "text_blink=" not in code
    assert "text_blink': True" not in code and '"content.text_blink": True' not in code
