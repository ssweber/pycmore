"""Tests of the warning about objects with different labels that write the same tag in the same way."""

from __future__ import annotations

import re
import warnings
from collections.abc import Callable
from functools import partial
from typing import Any, cast

import pytest

from pycmore.ea9._blocks import LayoutWarning
from pycmore.ea9.build import (
    PANEL_7IN,
    bar,
    button,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    popup,
    recipe_button,
    screen,
    selector,
    slider,
    switch,
    text_entry,
    thumbwheel,
    up_down,
    when,
)
from pycmore.tags import Device, Tag

plc = Device("click")
TAGS = [
    plc.tag("Batch", "DS1"),
    plc.tag("Other", "DS2"),
    plc.tag("Mode", "DS3"),
    plc.tag("Run", "C1"),
    plc.tag("Hand", "C2"),
    plc.tag("Auto", "C3"),
    plc.tag("Open", "C4"),
    plc.tag("Name", "TXT1", data_count=8),
    Tag("Unsigned", "Unsigned_int_16"),
]
FINE = "Fine if you want that. Otherwise correct the tag of one."

entry = partial(numeric_entry, tag="Batch", limits=(0, 100))
run = partial(button, tag="Run")
turn_on = partial(run, action="set_on")
write_5 = partial(recipe_button, values={"Batch": 5})
FIRST, SECOND = when("Mode", "==", 0), when("Mode", "==", 1)
"""The conditions of two objects that never show together."""


def lines(*screens: Callable[[], Any]) -> tuple[list[str], list[str]]:
    """Return the short lines and the whole texts about shared tags on *screens*. A line starts after its kind."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(PANEL_7IN, tags=TAGS) as hmi:
            for number, each in enumerate(screens, 1):
                with screen(number, f"S{number}"):
                    each()
    found = [line for w in caught for line in str(w.message).splitlines() if ": tags  " in line]
    whole = [text for text in hmi.warnings if text.endswith(FINE)]
    assert len(found) == len(whole)
    assert all(
        whole_text in cast(LayoutWarning, w.message).texts for w in caught for whole_text in whole
    )
    # Each call is in a function that the body of a screen calls.
    found = [re.sub(r" \(called from [^()]*\)$", "", line) for line in found]
    return [line.partition(": tags")[2].strip() for line in found], whole


def both(one: Callable[[], Any], two: Callable[[], Any]) -> Callable[[], Any]:
    def fill() -> None:
        one()
        two()

    return fill


def test_two_entries_with_different_labels_give_a_warning() -> None:
    def fill() -> None:
        entry("Batch size")
        entry("Batch timeout")

    first = fill.__code__.co_firstlineno + 1
    (line,), (text,) = lines(fill)
    assert (
        line == f'"Batch size" and "Batch timeout" (line {first + 1}) set the same tag, \'Batch\''
    )
    assert 'numeric_entry "Batch size" (Batch) at ' in text
    assert "on screen 1 set the same tag, 'Batch'." in text
    assert "A change of one changes the other." in text


def test_different_limits_are_in_the_line() -> None:
    line = lines(both(partial(entry, "Size"), partial(entry, "On", limits=(0, 1))))[0][0]
    assert line.endswith("set the same tag, 'Batch', with different limits")


@pytest.mark.parametrize(
    ("one", "two", "does"),
    [
        (
            partial(entry, "A"),
            partial(slider, "B", tag="Batch", limits=(0, 100)),
            "set the same tag, 'Batch'",
        ),
        (
            partial(text_entry, "A", tag="Name"),
            partial(text_entry, "B", tag="Name"),
            "set the same tag, 'Name'",
        ),
        (
            partial(thumbwheel, "A", tag="Unsigned"),
            partial(numeric_entry, "B", tag="Unsigned", limits=(0, 9)),
            "set the same tag, 'Unsigned'",
        ),
        (
            partial(selector, "A", tag="Mode", states={1: "Hand", 2: "Auto"}),
            partial(selector, "B", tag="Mode", states={1: "Slow", 2: "Fast"}),
            "set the same tag, 'Mode'",
        ),
        (
            partial(selector, "A", tags={"Hand": "Hand", "Auto": "Auto"}),
            partial(selector, "B", tags={"Hand": "Hand", "Auto": "Auto"}),
            "set the same tags, 'Auto' and 'Hand'",
        ),
        (partial(turn_on, "Clear"), partial(turn_on, "Go"), "both turn on 'Run'"),
        (
            partial(run, "A", action="set_off"),
            partial(run, "B", action="set_off"),
            "both turn off 'Run'",
        ),
        (partial(run, "A"), partial(run, "B"), "both turn 'Run' on while they are pressed"),
        (
            partial(run, "A", action="toggle", on="X"),
            partial(switch, "B", tag="Run"),
            "both toggle 'Run'",
        ),
        (partial(write_5, "A"), partial(write_5, "B"), "both write 5 to 'Batch'"),
        (
            partial(turn_on, "A"),
            partial(recipe_button, "B", values={"Run": 1}),
            "both turn on 'Run'",
        ),
        (
            partial(recipe_button, "A", values={"Batch": 5, "Run": True}),
            partial(recipe_button, "B", values={"Run": True, "Batch": 5}),
            "both write the same to 'Batch' and 'Run'",
        ),
    ],
)
def test_objects_that_write_a_tag_in_the_same_way_give_a_warning(
    one: Callable[[], Any], two: Callable[[], Any], does: str
) -> None:
    for found, _ in (lines(both(one, two)), lines(one, two)):
        assert len(found) == 1
        assert found[0].endswith(does)


@pytest.mark.parametrize(
    ("one", "two"),
    [
        (partial(turn_on, "Go"), partial(run, "Halt", action="set_off")),
        (partial(turn_on, "Go"), partial(run, "Jog")),
        (partial(write_5, "Small"), partial(recipe_button, "Large", values={"Batch": 9})),
        (
            partial(recipe_button, "Small", values={"Batch": 5, "Other": 1}),
            partial(recipe_button, "Large", values={"Batch": 5, "Other": 2}),
        ),
        (partial(up_down, "+", tag="Batch", step=1), partial(up_down, "-", tag="Batch", step=1)),
        (partial(entry, "Size"), partial(up_down, "More", tag="Batch", step=1)),
        (partial(entry, "Size"), partial(numeric_display, "Now", tag="Batch", limits=(0, 100))),
        (partial(entry, "Size"), partial(bar, "Now", tag="Batch", limits=(0, 100))),
        (partial(entry, "Size"), partial(write_5, "Five")),
        (partial(entry, "Size"), partial(entry, "")),
        (partial(run, "Go", action="toggle", on="Going"), partial(lamp, "Runs", tag="Run")),
        # They take turns.
        (
            partial(run, "Start", action="toggle", on="Start", visible=FIRST),
            partial(run, "Stop", action="toggle", on="Stop", visible=SECOND),
        ),
        (partial(turn_on, "Start", visible=FIRST), partial(turn_on, "Resume", visible=SECOND)),
        (partial(run, "Start", visible=FIRST), partial(run, "Resume", visible=SECOND)),
        (partial(write_5, "Oat", visible=FIRST), partial(write_5, "Rye", visible=SECOND)),
    ],
)
def test_other_pairs_give_no_warning(one: Callable[[], Any], two: Callable[[], Any]) -> None:
    assert lines(both(one, two)) == ([], [])


def test_two_entries_that_take_turns_are_two_labels_for_one_value() -> None:
    fill = both(partial(entry, "Size", visible=FIRST), partial(entry, "Speed", visible=SECOND))
    assert len(lines(fill)[0]) == 1


@pytest.mark.parametrize("add", [run, turn_on, write_5])
def test_buttons_that_take_turns_do_not_hide_another_button(add: Callable[..., Any]) -> None:
    def fill() -> None:
        add("Jog A", visible=FIRST)
        add("Jog B", visible=SECOND)
        add("Other")

    (line,), _ = lines(fill)
    assert all(f'"{name}"' in line for name in ("Jog A", "Jog B", "Other"))

    def with_a_condition() -> None:
        add("Jog A", visible=FIRST)
        add("Jog B", visible=SECOND)
        add("Other", visible=FIRST)

    # Jog B never shows together with one of the others.
    (line,), _ = lines(with_a_condition)
    assert '"Jog A"' in line and '"Other"' in line and "Jog B" not in line


def test_a_button_that_is_there_twice_does_not_count_as_another_one() -> None:
    def fill() -> None:
        turn_on("Go", visible=FIRST)
        turn_on("Go")
        turn_on("Clear", visible=SECOND)

    (line,), _ = lines(fill)
    assert line.startswith('"Go" and "Clear"')

    def turns() -> None:
        turn_on("Go", visible=FIRST)
        turn_on("Go", visible=FIRST)
        turn_on("Clear", visible=SECOND)

    assert lines(turns) == ([], [])


def test_the_label_of_a_button_counts_like_its_text() -> None:
    def fill() -> None:
        turn_on("Start", label="Pump 1")
        turn_on("Start", label="Pump 2")

    first = fill.__code__.co_firstlineno + 1
    (line,), (text,) = lines(fill)
    assert line == (
        f'"Start" with the label "Pump 1" and "Start" with the label "Pump 2" (line {first + 1}) '
        "both turn on 'Run'"
    )
    assert 'with the label "Pump 1" on screen 1 and button "Start" (Run) at ' in text

    def same() -> None:
        turn_on("Start", label="Pump 1")
        turn_on("Start", label="Pump 1")

    assert lines(same) == ([], [])


def test_a_button_without_the_label_of_the_other_one_is_no_second_label() -> None:
    def fill() -> None:
        turn_on("Start")
        turn_on("Start", label="Pump 1")

    assert lines(fill) == ([], [])

    def two_pumps() -> None:
        turn_on("Start")
        turn_on("Start", label="Pump 1")
        turn_on("Start", label="Pump 2")

    (line,), _ = lines(two_pumps)
    assert '"Pump 1"' in line and '"Pump 2"' in line

    def another_text() -> None:
        turn_on("Go")
        turn_on("Start", label="Pump 1")

    assert len(lines(another_text)[0]) == 1


def test_no_stop_is_cut_from_the_list() -> None:
    def fill() -> None:
        for n in range(8):
            run(f"Off {n}", action="set_off", role="stop" if n == 7 else "secondary")

    (line,), (text,) = lines(fill)
    assert line == '"Off 0", "Off 1", "Off 2", "Off 7" and 4 more turn off \'Run\''
    assert 'button "Off 7" (Run)' in text


@pytest.mark.parametrize(
    ("one", "two", "same"),
    [
        ("Speed", "Speed", True),
        ("Speed", "SPEED:", True),
        ("Drum Speed", "Drum\nSpeed", True),
        ("Speed", "Speed (Hz)", True),
        ("Speed [rpm]", "Speed", True),
        ("Speed", "Speed rpm", True),
        ("Temperature °C", "Temperature", True),
        ("Zone C", "Zone F", False),
        ("Zone", "Zone C", False),
        ("Speed", "Speed (m/min)", True),
        ("Speed", "Speed m/min", True),
        ("Speed", "Speed m/s", True),
        ("Dose", "Dose (kg/h)", True),
        ("Torque", "Torque (Nm)", True),
        ("Delay", "Delay (0.1 s)", True),
        ("Time", "Time, s", True),
        ("Delay (s)", "Delay (0.1 s)", False),
        ("Fan", "Fan a/c", False),
        ("Fan", "Fan (2)", False),
        ("Fill", "Fill, Slow", False),
        ("Temperature (°C)", "Temperature (°F)", False),
        ("Fill", "Fill (Slow)", False),
        ("Pump 1", "Pump 2", False),
    ],
)
def test_case_spaces_and_a_unit_do_not_make_two_labels(one: str, two: str, same: bool) -> None:
    assert len(lines(both(partial(entry, one), partial(entry, two)))[0]) == (not same)


def test_three_objects_are_one_line_with_each_label_once() -> None:
    def fill() -> None:
        turn_on("Go")
        turn_on("Clear")

    def more() -> None:
        turn_on("Go")
        turn_on("Reset")

    (line,), _ = lines(fill, more)
    first = fill.__code__.co_firstlineno + 1
    assert (
        line == f'"Go", "Clear" (line {first + 1}) and "Reset" (line {first + 5}) turn on \'Run\''
    )


def test_a_loop_names_each_object_without_its_line() -> None:
    def fill() -> None:
        for name in ("Fill", "Rinse", "Drain"):
            turn_on(name)

    assert lines(fill)[0] == ['"Fill", "Rinse" and "Drain" turn on \'Run\'']


def test_buttons_that_open_one_window_give_no_warning() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with panel(PANEL_7IN, tags=TAGS) as hmi:
            with screen(1, "Main"):
                button("Details", tag="Open", action="set_on")
                button("Help", tag="Open", action="set_on")
            with popup(2, "Window", tag="Open", over=1):
                lamp("Runs", tag="Run")
    assert hmi.warnings == ()


def test_a_start_and_a_stop_have_only_the_other_warning() -> None:
    fill = both(partial(turn_on, "Go", role="start"), partial(turn_on, "Halt", role="stop"))
    assert lines(fill) == ([], [])
