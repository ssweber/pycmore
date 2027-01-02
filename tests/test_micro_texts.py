"""Test `text_entry` and `text_display` for the text of a tag on a C-more Micro."""

from __future__ import annotations

import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._container import MICRO
from pycmore.ea9._fonts import Font, koyo_font
from pycmore.ea9._object import StyledObject, Visibility
from pycmore.ea9._records import Property, format_project, parse_project
from pycmore.ea9._schema import Condition
from pycmore.ea9.kinds.strings import DynamicText, TextEntry
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import MoveError, move_screens
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    Panel,
    Screen,
    lamp,
    numeric_display,
    text_display,
    text_entry,
    when,
)
from pycmore.tags import Tag, TagDataType

windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")

NAME = Tag("NAME", TagDataType.ASCII_STRING, data_count=8)
LONG = Tag("LONG", TagDataType.ASCII_STRING, data_count=40)
RUN = Tag("RUN", TagDataType.DISCRETE)
STEP = Tag("STEP", TagDataType.SIGNED_INT_16)
# The trigger of a text display: its tag, its state, and the comparison and the value for a number.
TAG, STATE, COMPARISON, VALUE = 0x3074, 0x26A0, 0x26AA, 0x56AB
TRIGGER = {TAG, STATE, COMPARISON, VALUE}
OWN = ((TAG, 30002), (STATE, 0))


def _built(theme: Any = PLANT_LIGHT, visible: Any = None) -> Any:
    with (
        Panel(PANEL_EA3_4IN, theme, tags=[NAME, RUN, STEP]) as hmi,
        Screen(1, "Main", title_bar=False),
    ):
        text_display("Name", tag="NAME", **({} if visible is None else {"visible": visible}))
        text_entry("Name", tag="NAME")
        lamp("Run", tag="RUN")
        numeric_display("Step", tag="STEP")
    return hmi


def _with_trigger(folder: Path, trigger: Callable[[dict[str, Any]], Any]) -> ScreenProject:
    """Return the project of `_built`, whose text display has the settings of *trigger* as its trigger.

    *trigger* gets the numbers of the tags.
    """
    path = folder / "old.mgp"
    write_micro(path, _built())
    project = parse_project(path.read_bytes(), MICRO)
    (page,) = project.screens
    display, _, light, number = page.objects
    numbers: dict[str, Any] = {
        tag: next(item.value for item in obj.properties if item.id == 0x3065)
        for tag, obj in (("RUN", light), ("STEP", number))
    }
    own = tuple(item for item in display.properties if item.id not in TRIGGER)
    assert {(item.id, item.value) for item in display.properties if item not in own} == {*OWN}
    settings = tuple(Property(*each) for each in trigger(numbers))
    objects = (replace(display, properties=(*own, *settings)), *page.objects[1:])
    changed = replace(project, screens=(replace(page, objects=objects),))
    path.write_bytes(format_project(changed, MICRO))
    return read_micro(path)


@pytest.mark.parametrize(
    ("size", "name", "points"),
    [
        (7, "KOYO6x8LO", 6),
        (8, "KOYO8x16LO", 12),
        (14, "KOYO8x16LO", 12),
        (15, "KOYO16x32LO", 24),
        (30, "KOYO16x32LO", 24),
        (31, "KOYO16x64LO", 48),
        (500, "KOYO16x64LO", 48),
    ],
)
def test_a_font_becomes_the_koyo_font_of_about_its_size(size: int, name: str, points: int) -> None:
    assert koyo_font(Font("Arial", size, bold=True)) == Font(name, points)
    own = Font(name, points)
    assert koyo_font(own) is own


@pytest.mark.parametrize("size", [7, 14, 16, 31])
def test_a_text_of_a_tag_gets_the_koyo_font_for_the_theme(size: int) -> None:
    theme = replace(PLANT_LIGHT, value_font=Font("Arial", size), smallest_label=6)
    display, entry, *_ = _built(theme).screens[0].objects
    assert display.value.font == entry.value.font == koyo_font(Font("Arial", size))


@windows
@pytest.mark.parametrize(
    ("trigger", "condition"),
    [
        (lambda tags: [(TAG, tags["RUN"])], when("RUN", "==", 1)),
        (lambda tags: [(TAG, tags["RUN"]), (STATE, 1)], when("RUN", "==", 1)),
        (lambda tags: [(TAG, tags["RUN"]), (STATE, 0)], when("RUN", "==", 0)),
        (
            lambda tags: [(TAG, tags["STEP"]), (COMPARISON, 5), (VALUE, 3.0)],
            when("STEP", ">=", 3),
        ),
        # These name no condition.
        (lambda tags: [(TAG, tags["STEP"])], None),
        (lambda tags: [(TAG, tags["RUN"]), (STATE, 255)], None),
        (lambda tags: [(TAG, 30001), (STATE, 1)], None),
        (lambda tags: [(TAG, 30001)], None),
        (lambda tags: [(TAG, 30002)], None),
        (lambda tags: [(TAG, 30002), (STATE, 1)], None),
        (lambda tags: [(STATE, 0)], None),
        (lambda tags: [(STATE, 1)], None),
        (lambda tags: [*OWN, (TAG, tags["RUN"]), (STATE, 1)], None),
    ],
)
def test_a_trigger_of_the_user_is_a_loss_with_a_way_out(
    tmp_path: Path, trigger: Any, condition: Any
) -> None:
    old = _with_trigger(tmp_path, trigger)
    display = old.screens[0].objects[0]
    assert isinstance(display, StyledObject)
    settings = {display.setting_name(item.id) for item in display.extra}
    assert settings and {loss.setting for loss in old.losses} == settings
    assert not any(loss.note for loss in old.losses)

    with pytest.raises(ValueError, match="pycmore sets the trigger itself"):
        write_micro(tmp_path / "new.mgp", old.screens, old.tags)
    with pytest.raises(MoveError) as caught:
        move_screens(old, PANEL_7IN)
    if condition is None:
        assert "visible=" not in str(caught.value)
        return
    # Both messages name the condition, and following them gives the same object as a call with it.
    (loss,) = [loss for loss in old.losses if loss.setting == "TRIGGERTAGID"]
    assert loss.value == condition.tag
    assert f"use visible={condition}." in loss.reason and loss.reason in str(caught.value)
    built = _built(visible=condition).screens[0].objects[0]
    fixed = replace(display, extra=(), visibility=built.visibility)
    screens = [replace(old.screens[0], objects=(fixed, *old.screens[0].objects[1:]))]
    write_micro(tmp_path / "new.mgp", screens, old.tags)
    write_micro(tmp_path / "built.mgp", _built(visible=condition))
    new, wanted = (read_micro(tmp_path / name) for name in ("new.mgp", "built.mgp"))
    assert (new.screens, new.losses) == (wanted.screens, ())
    assert move_screens(replace(old, screens=tuple(screens)), PANEL_7IN).losses == (
        move_screens(wanted, PANEL_7IN).losses
    )


@windows
def test_a_display_with_a_condition_and_a_trigger_needs_one_bit_for_both(tmp_path: Path) -> None:
    old = _with_trigger(tmp_path, lambda tags: [(TAG, tags["RUN"])])
    path = tmp_path / "old.mgp"
    project = parse_project(path.read_bytes(), MICRO)
    (page,) = project.screens
    first = page.objects[0]
    number = next(item.value for item in first.properties if item.id == TAG)
    seen = [(0x13E9, True), (0x307D, number), (0x23EB, 0), (0x53EC, 1.0)]
    changed = replace(first, properties=(*first.properties, *(Property(*each) for each in seen)))
    page = replace(page, objects=(changed, *page.objects[1:]))
    path.write_bytes(format_project(replace(project, screens=(page,)), MICRO))
    (loss,) = read_micro(path).losses
    assert "Let your PLC write one bit for both." in loss.reason
    assert old.losses[0].reason != loss.reason


@windows
def test_a_display_without_a_trigger_is_a_note(tmp_path: Path) -> None:
    old = _with_trigger(tmp_path, lambda tags: ())
    (loss,) = old.losses
    assert (loss.setting, loss.value, loss.note) == ("TRIGGERTAGID", None, True)
    assert "two wrong characters" in loss.reason
    write_micro(tmp_path / "new.mgp", old.screens, old.tags)
    assert read_micro(tmp_path / "new.mgp").losses == ()
    assert loss.reason in [each.reason for each in move_screens(old, PANEL_7IN).losses if each.note]


@windows
@pytest.mark.parametrize("add", [text_display, text_entry])
def test_a_tag_with_more_characters_than_fit_is_a_note(tmp_path: Path, add: Any) -> None:
    path = tmp_path / "old.mgp"
    with Panel(PANEL_EA3_4IN, tags=[LONG]) as hmi, Screen(1, "Main", title_bar=False):
        add("Long", tag="LONG", width=120, height=60, longest_text=5)
    write_micro(path, hmi)
    old = read_micro(path)
    ((obj,),) = (page.objects for page in old.screens)
    assert isinstance(obj, DynamicText | TextEntry)
    fitting = obj.longest_text
    assert fitting is not None
    (loss,) = old.losses
    assert (loss.setting, loss.value, loss.note) == ("longest_text", fitting, True)
    assert loss.reason.startswith(f"'LONG' can hold 40 characters, and about {fitting} fit")
    assert 5 <= fitting < 40
    write_micro(tmp_path / "new.mgp", old.screens, old.tags)

    assert loss.reason in [each.reason for each in move_screens(old, PANEL_7IN).losses if each.note]
    # With a number that the user chose, the note is gone.
    chosen = replace(old.screens[0], objects=(replace(obj, longest_text=fitting - 1),))
    moved = move_screens(replace(old, screens=(chosen,)), PANEL_7IN)
    assert "longest_text" not in {each.setting for each in moved.losses}


def test_visibility_is_the_condition_of_when() -> None:
    display = _built(visible=when("RUN", "==", 0)).screens[0].objects[0]
    assert display.visibility == Visibility(True, "RUN", Condition.EQUAL, 0)


# The least width at which a lamp showed "Stopped" on one line in the simulator of an EA3-T4CL. With one pixel less, it
# showed "Stoppe" and "d". In a bold font, each character has one pixel more.
WHOLE_IN_KOYO = [
    (Font("KOYO6x8LO", 6), 48),
    (Font("KOYO6x8LO", 6, bold=True), 55),
    (Font("KOYO8x16LO", 12), 62),
    (Font("KOYO8x16LO", 12, bold=True), 69),
    (Font("KOYO16x16LO", 12), 118),
    (Font("KOYO16x16LO", 12, bold=True), 125),
    (Font("KOYO16x32LO", 24), 118),
    (Font("KOYO16x32LO", 24, bold=True), 125),
]


@pytest.mark.parametrize(("font", "least"), WHOLE_IN_KOYO)
@pytest.mark.parametrize("warned", [True, False])
def test_a_word_in_a_koyo_font_that_is_a_pixel_too_wide_gets_a_warning(
    font: Font, least: int, warned: bool
) -> None:
    with (
        warnings.catch_warnings(),
        Panel(PANEL_EA3_4IN, PLANT_LIGHT.with_fonts(small=True), tags=[RUN]) as hmi,
        Screen(1, "Main", title_bar=False),
    ):
        warnings.simplefilter("ignore")
        at = (4, 4, least - warned, 80)
        lamp("", tag="RUN", on="Runs", off="Stopped", font=font, at=at)
    found = [str(each) for each in hmi.warnings if "breaks the word 'Stopped'" in str(each)]
    assert bool(found) is warned
    assert all(f"Make it at least {least} pixels wide" in each for each in found)
