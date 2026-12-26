"""Test `screen_list` and `brightness` for a C-more Micro: what the call accepts, and what the project then has.

`tests/test_simulator_micro_panel_live.py` tests what the operator sees.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _micro
from pycmore.ea9._container import MICRO
from pycmore.ea9._draw import hex_color
from pycmore.ea9._fonts import Font, cell
from pycmore.ea9._records import format_project, parse_project
from pycmore.ea9._schema import LabelPosition
from pycmore.ea9._script import made_script
from pycmore.ea9.kinds.screen_buttons import ScreenListText, ScreenListType, ScreenSelector
from pycmore.ea9.kinds.system_controls import AdjustContrast
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.ea9.objects import Label, StaticText
from pycmore.ea9.svg import to_svg
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PLANT_LIGHT,
    LayoutError,
    PanelSize,
    Style,
    brightness,
    panel,
    row,
    screen,
    screen_button,
    screen_list,
    text,
    write_ea9,
)

FIXTURES = Path(__file__).parent / "fixtures/cmore-micro/v4.51"
POPUP: Any = {"object_type": "popup", "content.text": "Screens"}
SIZES = pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_EA3_6IN], ids=["4 inch", "6 inch"])
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")


def _screens(add: Callable[[], None], size: PanelSize = PANEL_EA3_4IN) -> Any:
    """Return the screens of a panel, the first with what *add* adds, and two others."""
    with panel(size, PLANT_LIGHT) as hmi:
        with screen(2, "Main", title_bar=False):
            add()
        for number, title in ((3, "Pumps"), (4, "Tanks")):
            with screen(number, title):
                text(title)
    return hmi.screens


def _added(add: Callable[[], None], size: PanelSize = PANEL_EA3_4IN) -> list[Any]:
    return list(_screens(add, size)[0].objects)


def _problem(add: Callable[[], None]) -> str:
    with pytest.raises(LayoutError) as caught:
        _screens(add)
    (problem,) = caught.value.problems
    return problem


def _read(folder: Path, add: Callable[[], None]) -> ScreenProject:
    write_micro(folder / "new.mgp", _screens(add))
    return read_micro(folder / "new.mgp")


def _refused(folder: Path, obj: Any) -> str:
    first, *others = _screens(lambda: text("Here"))
    with pytest.raises(ValueError) as caught:
        write_micro(folder / "no.mgp", [replace(first, objects=(obj,)), *others])
    return str(caught.value)


def _without(folder: Path, add: Callable[[], None], *keys: int) -> ScreenProject:
    """Return what `read_micro` reads if the first object of *add* lacks the settings *keys*."""
    write_micro(folder / "new.mgp", _screens(add))
    project = parse_project((folder / "new.mgp").read_bytes(), MICRO)
    page = next(each for each in project.screens if each.number == 2)
    record, *others = page.objects
    left = tuple(item for item in record.properties if item.id not in keys)
    changed = replace(page, objects=(replace(record, properties=left), *others))
    screens = tuple(changed if each is page else each for each in project.screens)
    (folder / "old.mgp").write_bytes(format_project(replace(project, screens=screens), MICRO))
    return read_micro(folder / "old.mgp")


# ---------------------------------------------------------------- screen_list


@pytest.mark.parametrize("look", [None, "row", "column", "grid"])
def test_a_list_that_is_always_open_is_an_error_whose_advice_works(look: Any) -> None:
    problem = _problem(lambda: screen_list(to=["Pumps", "Tanks"], look=look))
    assert "C-more Micro has no list with a button for each screen." in problem
    found = re.search(r"settings=(\{.*?\})", problem)
    assert found is not None
    settings = eval(found[1])  # noqa: S307 -- It is a dict of words from pycmore's own error.
    (obj,) = _added(lambda: screen_list(to=["Pumps", "Tanks"], settings=settings))
    assert obj.object_type is ScreenListType.POPUP

    assert "Use a row with a screen_button for each screen." in problem

    def buttons() -> None:
        with row():
            for title in ("Pumps", "Tanks"):
                screen_button(title, to=title)

    assert [obj.screen for obj in _added(buttons)] == [3, 4]


@SIZES
def test_a_popup_list_has_nothing_that_a_micro_lacks(size: PanelSize) -> None:
    add = lambda: screen_list(to=["Tanks", 3], label="Menu", settings=POPUP)  # noqa: E731
    (obj,) = _added(add, size)
    assert (obj.screens, obj.all_screens) == ((4, 3), False)
    assert [*_micro.refusals(obj)] == []
    # The same call on a CM5 also has the colors of a list that is always open.
    assert obj.on.back_color is None and _added(add, PANEL_4IN)[-1].on.back_color is not None


@pytest.mark.parametrize(
    "setting",
    [{"on.text_color": 3}, {"off.back_color": 3}, {"next_page": True}, {"rollover": True}],
    ids=str,
)
def test_a_setting_of_the_open_list_is_refused(setting: dict[str, Any]) -> None:
    problem = _problem(lambda: screen_list(to=[3], settings={**POPUP, **setting}))
    assert next(iter(setting)) in problem and problem.endswith("Leave it out.")


@pytest.mark.parametrize("object_type", [None, ScreenListType.STATIC])
def test_write_micro_refuses_a_list_that_is_always_open(tmp_path: Path, object_type: Any) -> None:
    (obj,) = _added(lambda: screen_list(to=[3], settings=POPUP))
    problem = _refused(tmp_path, replace(obj, object_type=object_type))
    assert "C-more Micro has no list with a button for each screen." in problem


@windows
def test_a_list_reads_back_and_moves(tmp_path: Path) -> None:
    project = _read(tmp_path, lambda: screen_list(to=[4, 3], label="Menu", settings=POPUP))
    (obj,) = project.screens[0].objects
    assert project.losses == () and isinstance(obj, ScreenSelector)
    assert (obj.screens, obj.object_type, obj.label.text) == ((4, 3), ScreenListType.POPUP, "Menu")
    moved = move_screens(project, PANEL_4IN)
    new = next(o for o in moved.screens[0].objects if isinstance(o, ScreenSelector))
    # EA1-PGM shows the list in the order of the numbers, and C-more in the order of `screens`.
    assert (new.screens, new.object_type) == ((3, 4), ScreenListType.POPUP)
    write_ea9(tmp_path / "moved.eap9", moved.screens, moved.tags)


@windows
def test_the_loss_of_a_list_that_is_always_open_says_why(tmp_path: Path) -> None:
    project = _read(tmp_path, lambda: screen_list(to=[3], settings=POPUP))
    page, *others = project.screens
    (obj,) = page.objects
    static = replace(obj, object_type=ScreenListType.STATIC)
    old = replace(project, screens=(replace(page, objects=(static,)), *others))
    (loss, _) = move_screens(old, PANEL_4IN, allow_loss=True).losses
    assert loss.reason.startswith("pycmore cannot move it. C-more Micro has no list with a button")


@windows
def test_a_list_without_settings_has_the_defaults_of_ea1_pgm(tmp_path: Path) -> None:
    ids = {prop.path: prop.id for prop in ScreenSelector.SETTINGS}
    keys = [ids[path] for path in ("all_screens", "screens", "object_type", "button_text")]
    project = _without(
        tmp_path, lambda: screen_list(to=[3], settings=POPUP), *keys, ids["content.text"]
    )
    (obj,) = project.screens[0].objects
    assert project.losses == () and isinstance(obj, ScreenSelector)
    assert (obj.all_screens, obj.screens) == (True, None)
    assert obj.button_text is ScreenListText.SCREEN_NUMBER_AND_NAME
    assert (obj.object_type, obj.content.text) == (ScreenListType.POPUP, "Screen Selector")


@windows
def test_the_script_makes_both(tmp_path: Path) -> None:
    def add() -> None:
        with row():
            screen_list(to=[3, 4], settings=POPUP)
            brightness("Light")

    script = made_script(_read(tmp_path, add))
    assert script.missing == 0
    assert "screen_list(" in script.text and "brightness(" in script.text
    # The script gives the screens other numbers. That is no difference.
    assert "Different" not in script.text


# ---------------------------------------------------------------- brightness


@SIZES
def test_the_label_of_a_brightness_is_a_text(size: PanelSize) -> None:
    obj, label = _added(lambda: brightness("Light", at=(8, 8, 150, 130)), size)
    assert (type(obj), type(label)) == (AdjustContrast, StaticText)
    assert (label.content.text, obj.shown_label()) == ("Light", None)
    # Together they have the rectangle of the call.
    assert (label.rect.y, label.rect.bottom, obj.rect.bottom) == (8, obj.rect.y, 138)
    assert {(each.rect.x, each.rect.width) for each in (obj, label)} == {(8, 150)}
    assert [r for each in (obj, label) for r in _micro.refusals(each)] == []
    assert obj.frame is None and cell(obj.value.font.name) is not None
    below = {"label.position": LabelPosition.BOTTOM}
    obj, label = _added(lambda: brightness("Light", settings=below), size)
    assert obj.rect.bottom == label.rect.y


def test_a_brightness_without_a_label_is_one_object() -> None:
    (obj,) = _added(lambda: brightness(""))
    assert isinstance(obj, AdjustContrast)


@SIZES
@pytest.mark.parametrize("label", ["Light", ""])
def test_each_arrow_has_room_for_a_finger(size: PanelSize, label: str) -> None:
    obj = _added(lambda: brightness(label), size)[0]
    box = obj.pressed_box(obj.rect)
    assert box.width // 2 >= size.touch and box.height >= size.touch


def test_a_font_without_a_number_is_an_error_whose_advice_works() -> None:
    arial: Any = {"value.font": Font("Arial", 14)}
    problem = _problem(lambda: brightness("Light", settings=arial))
    found = re.search(r'Use Font\("(\w+)", (\d+)\)', problem)
    assert found is not None
    font = Font(found[1], int(found[2]))
    obj, _ = _added(lambda: brightness("Light", settings={"value.font": font}))
    assert obj.value.font == font


def test_the_font_of_a_style_goes_to_the_text_that_the_object_has() -> None:
    style = Style(font=Font("Arial", 14), label_font=Font("Arial", 11))
    (obj,) = _added(lambda: screen_list(to=[3], label="Menu", settings=POPUP, style=style))
    # Only a list that is always open has `on.font`.
    assert (obj.content.font, obj.label.font, obj.on.font) == (style.font, style.label_font, None)
    # The number of a brightness shows only in a KOYO font. A font of the theme changes too.
    obj, label = _added(lambda: brightness("Light", style=style))
    assert (obj.value.font, label.content.font) == (Font("KOYO8x16LO", 12), style.label_font)


def test_the_label_of_a_brightness_has_only_effects_of_ea1_pgm() -> None:
    problem = _problem(lambda: brightness("Light", settings={"label.back_effect": "mixed_1"}))
    assert "settings['label.back_effect'] is " in problem
    assert "In C-more Micro, it can be only one of " in problem
    settings: Any = {"label.back_effect": "vertical_1"}
    _, label = _added(lambda: brightness("Light", settings=settings))
    assert label.content.back_effect is not None and [*_micro.refusals(label)] == []


@pytest.mark.parametrize(
    "options",
    [
        {"settings": {"frame": "raised"}},
        {"style": Style(frame="raised")},
        {"settings": {"value.text_blink": True}},
        {"settings": {"value.back_effect": "vertical_1"}},
    ],
    ids=str,
)
def test_what_a_brightness_does_not_have_is_refused(options: Any) -> None:
    problem = _problem(lambda: brightness("Light", **options))
    assert "An AdjustContrast does not have this setting in C-more Micro. Leave it out." in problem


def test_write_micro_refuses_a_label_that_ea1_pgm_does_not_have(tmp_path: Path) -> None:
    (obj,) = _added(lambda: brightness(""))
    label = Label(shown=True, text="Light")
    problem = _refused(tmp_path, replace(obj, label=label))
    assert "Leave it out, and add a StaticText." in problem


@windows
def test_a_brightness_reads_back_and_moves(tmp_path: Path) -> None:
    project = _read(tmp_path, lambda: brightness("Light"))
    obj, label = project.screens[0].objects
    assert project.losses == () and isinstance(label, StaticText)
    assert (type(obj), label.content.text) == (AdjustContrast, "Light")
    moved = move_screens(project, PANEL_4IN)
    assert [loss for loss in moved.losses if loss.name == obj.name] == []
    kinds = [type(each) for each in moved.screens[0].objects if each.name != "ST_Page"]
    assert kinds == [AdjustContrast, StaticText]
    write_ea9(tmp_path / "moved.eap9", moved.screens, moved.tags)


@windows
def test_the_font_and_the_place_of_the_arrows_are_those_of_ea1_pgm() -> None:
    path = FIXTURES / "panel.mgp"
    # EA1-PGM saved the bottom edge of the number of each object, which is above the line.
    bottoms = {
        record.name: next(item.value for item in record.properties if item.id == 0x3775)
        for page in parse_project(path.read_bytes(), MICRO).screens
        for record in page.objects
        if record.type_name == "AdjustContrast"
    }
    old = read_micro(path)
    found = {o.name: o for s in old.screens for o in s.objects if isinstance(o, AdjustContrast)}
    assert {name: obj.pressed_box(obj.rect).y - 1 for name, obj in found.items()} == bottoms
    # EA1-PGM left out the font of this one.
    plain = found["AC Plain"]
    assert plain.value.font == Font("KOYO6x8LO", 6)
    script = made_script(old, exact=True).text
    assert "value.font was" not in script
    assert 'name="AC Plain", style=Style(frame="none", font=Font("KOYO6x8LO", 6))' in script
    moved = move_screens(old, PANEL_4IN, allow_loss=True)
    new = next(o for s in moved.screens for o in s.objects if o.name == "AC Plain")
    assert isinstance(new, AdjustContrast) and new.value.font is not None
    assert new.value.font.size < 10


def test_a_brightness_without_a_back_color_is_light_gray() -> None:
    # The simulator of an EA3-T6CL showed color 12.
    page = _screens(lambda: brightness("", at=(40, 100, 160, 100)))[0]
    (obj,) = page.objects
    bare = replace(obj, value=replace(obj.value, back_color=None))
    picture = to_svg(replace(page, objects=(bare,)), PANEL_EA3_4IN)
    assert f'<rect x="40" y="100" width="160" height="100" fill="{hex_color(12)}"' in picture


def test_the_preview_has_the_lines_of_ea1_pgm() -> None:
    # In the simulator of an EA3-T4CL, an object of 200 x 40 with a font of 16 pixels had these.
    font: Any = {"value.font": Font("KOYO8x16LO", 12), "value.text_color": 24}
    page = _screens(lambda: brightness("", at=(40, 170, 200, 40), settings=font))[0]
    (obj,) = page.objects
    assert obj.pressed_box(obj.rect).y == 170 + 18
    picture = to_svg(page, PANEL_EA3_4IN)
    assert '<rect x="40" y="187" width="200" height="1"' in picture
    assert '<rect x="139" y="187" width="1" height="23"' in picture
    assert picture.count("<polygon") == 2
