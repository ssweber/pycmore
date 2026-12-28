"""Check the warnings that a tag is not one number to the operator, or that an object cannot show it.

A Signed_int_16 tag that has 505 shows as 50.5 with `decimals=1`. The tests of `tests/test_simulator_live.py`
show what C-more does with such a number.
"""

from __future__ import annotations

import ast
import re
import runpy
import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from enum import StrEnum
from functools import partial
from itertools import permutations
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import project
from pycmore.ea9._micro_alarms import MicroAlarm, comparisons
from pycmore.ea9._object import StyledObject
from pycmore.ea9._schema import Condition, Each, Number
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_10IN,
    PANEL_EA3_4IN,
    PanelSize,
    bar,
    gauge,
    numeric_display,
    numeric_entry,
    panel,
    popup,
    recipe_button,
    recipe_table_button,
    row,
    screen,
    screen_button,
    slider,
    text,
    text_display,
    text_entry,
    thumbwheel,
    trend,
    up_down,
    when,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.screens import read_ea9, write_ea9, write_script
from pycmore.tags import Tag, TagDataType
from tests.ea9_reports import report

T = TagDataType
TAGS = [
    *(Tag(name, T.SIGNED_INT_16) for name in ("Level", "Speed", "High")),
    *(Tag(name, T.UNSIGNED_INT_16) for name in ("Word", "Point", "Other_Point")),
    Tag("Flow", T.FLOATING_PT_32),
    Tag("Bcd", T.BCD_INT_16),
    Tag("Name", T.ASCII_STRING, data_count=40),
    Tag("Show", T.DISCRETE),
]
Fill = Callable[[], object]


def said(*calls: Fill, tags: Any = TAGS, size: PanelSize = PANEL_10IN) -> tuple[str, ...]:
    """Return the warnings about the numbers of *calls*, each on a screen of its own.

    Leave out the list of the numbers that the user has to check. The tests of `listed` are about that one.
    """

    def fill() -> None:
        with panel(size, tags=tags):
            for number, call in enumerate(calls, 1):
                with screen(number, "Test"):
                    call()

    errors, found = report(fill)
    assert errors == ()
    return tuple(text.partition(": ")[2] for text in found if "Please check what" not in text)


def listed(fill: Callable[[], object]) -> tuple[str, list[str]]:
    """Return what Python prints about the numbers to check, and the lines of the whole list, for a panel with the
    screen that *fill* fills. The lines have ``line N`` in place of their number.
    """
    kept = []

    def panels() -> None:
        with panel(PANEL_10IN, tags=TAGS) as hmi, screen(1, "Test"):
            kept.append(hmi)
            fill()

    errors, found = report(panels)
    assert errors == ()
    printed = [text for text in found if "Please check what" in text]
    whole = [text for text in kept[0].warnings if "Please check what" in text]
    assert len(printed) == len(whole) <= 1
    if not whole:
        return "", []
    return printed[0].partition(": ")[2], re.sub(r"line \d+", "line N", whole[0]).split("\n")[1:]


def by_tag(name: str) -> dict[str, Any]:
    return {"use_decimal_point_tag": True, "decimal_point_tag": name}


# An entry whose operator reads 0.0 to 100.0, and enters 505 for 50.5.
ENTRY = partial(numeric_entry, "Entry", tag="Level", limits=(0, 100), decimals=1)
NARROW = partial(numeric_entry, "Entry", tag="Level", limits=(20, 80), decimals=1)
BELOW = partial(numeric_entry, "Entry", tag="Level", limits=(-100, 0), decimals=1)
DISPLAY = partial(numeric_display, "Shows", tag="Level", decimals=1)
RANGE = {"range.enabled": True, "range.minimum": 0, "range.maximum": 5000}
SCALED = {
    "scaling.enabled": True,
    "scaling.plc1": 0,
    "scaling.plc2": 4000,
    "scaling.display1": 0,
    "scaling.display2": 100,
}


# The numbers that the user has to check


def test_the_list_has_each_number_in_the_tag_with_what_the_operator_reads() -> None:
    def fill() -> None:
        ENTRY(visible=when("Level", ">", 505))
        trend(tag="Level", limits=(0, 1000))
        up_down("U", tag="Level", step=10, limits=(0, 900))
        recipe_button("R", values={"Level": 250, "Speed": 7})
        recipe_table_button(
            "T", sheet="B", recipes={"Rye": {"Level": 220}, "Rolls": {"Level": 180}}
        )
        numeric_entry("E", tag="Speed", settings={"object_style": "no_keypad", "focus.enabled": True, "focus.tag": "Level", "focus.condition": "greater", "focus.value": 600})  # fmt: skip

    printed, lines = listed(fill)
    assert lines == [
        "Level shows with 1 decimal:",
        "  line N: when('Level', '>', 505) means 50.5",
        "  line N: trend limits=(0, 1000) means 0.0 to 100.0",
        "  line N: up_down limits=(0, 900) means 0.0 to 90.0",
        "  line N: up_down step=10 means 1.0",
        "  line N: recipe_button 'Level': 250 in values means 25.0",
        "  line N: recipe_table_button 'Level': 220 in recipes['Rye'] means 22.0",
        "  line N: recipe_table_button 'Level': 180 in recipes['Rolls'] means 18.0",
        "  line N: focus.value=600 means 60.0",
    ]
    assert printed.startswith(
        "8 places use the number in a tag that the operator reads with decimals."
    )
    assert "\n" not in printed and re.search(
        r"when\('Level', '>', 505\) \(line \d+\) means 50.5, ", printed
    )
    assert printed.endswith(" and 5 more. index.html of save_preview() lists all of them.")


def test_the_list_leaves_out_what_needs_no_check() -> None:
    def fill() -> None:
        ENTRY(visible=when("Level", ">", 0))  # 0 is 0.0.
        gauge("G", tag="Level", limits=(0, 100), decimals=1)  # It has the numbers of the operator.
        numeric_display("F", tag="Flow", decimals=1)
        trend(tag="Flow", limits=(0, 50))
        numeric_display("S", tag="Speed", visible=when("Speed", ">", 50))  # No decimals.
        text("X", visible=when("Show", "==", 1))

    assert listed(fill) == ("", [])


def test_a_number_with_a_warning_of_its_own_is_not_in_the_list() -> None:
    def fill() -> None:
        ENTRY()
        text("HOT", visible=when("Level", ">", 80))
        text("WARM", visible=when("Level", ">", 700))

    printed, lines = listed(fill)
    assert lines == ["Level shows with 1 decimal:", "  line N: when('Level', '>', 700) means 70.0"]
    assert printed.startswith("1 place uses") and printed.endswith("means 70.0.")


def test_the_list_does_not_pick_one_of_several_decimals() -> None:
    def fill() -> None:
        DISPLAY(visible=when("Level", ">", 505))
        numeric_display("B", tag="Level", decimals=2)
        numeric_display("C", tag="Speed", settings=by_tag("Point"), visible=when("Speed", ">", 505))

    assert listed(fill)[1] == [
        "Level shows with 1 decimal or 2 decimals:",
        "  line N: when('Level', '>', 505) means 50.5 with 1 decimal or 5.05 with 2 decimals",
        "Speed shows with the decimals that the tag 'Point' sets:",
        "  line N: when('Speed', '>', 505) means 505 with the decimals that the tag 'Point' sets",
    ]


def test_a_warning_about_one_place_does_not_hide_an_equal_number_in_another() -> None:
    def fill() -> None:
        ENTRY()
        recipe_button("R", values={"Level": 101}, visible=when("Level", "!=", 101))
        recipe_table_button("T", sheet="B", recipes={"A": {"Level": 7}, "B": {"Level": 7}})
        up_down("U", tag="Level", step=50, limits=(0, 100), visible=when("Level", "<", 1005))

    # One of these has the warning about a number that is very likely wrong.
    assert [text for text in said(fill) if "uses 0 to 100 as numbers in the tag" in text]
    assert [line for line in listed(fill)[1] if line.startswith("  ")] == [
        "  line N: recipe_button 'Level': 101 in values means 10.1",
        "  line N: when('Level', '!=', 101) means 10.1",
        "  line N: recipe_table_button 'Level': 7 in recipes['A'] means 0.7",
        "  line N: recipe_table_button 'Level': 7 in recipes['B'] means 0.7",
        "  line N: up_down step=50 means 5.0",
        "  line N: when('Level', '<', 1005) means 100.5",
    ]

    def equal() -> None:
        NARROW()
        recipe_button("R", values={"Level": 50}, visible=when("Level", "==", 50))

    # The warning is about the 50 in values, so the list has the one in when.
    assert len(said(equal)) == 1
    assert listed(equal)[1][1:] == ["  line N: when('Level', '==', 50) means 5.0"]


def test_the_list_does_not_round() -> None:
    def fill() -> None:
        DISPLAY()
        trend(tags=["Level", "Flow"], limits=(-0.5, 50.5))

    assert listed(fill)[1][1:] == ["  line N: trend limits=(-0.5, 50.5) means -0.05 to 5.05"]


def test_a_loop_has_one_line_for_each_tag() -> None:
    def fill() -> None:
        for tag in ("Level", "Level", "Speed"):
            numeric_display("D", tag=tag, decimals=1, visible=when(tag, ">", 700))

    assert [line for line in listed(fill)[1] if line.startswith("  ")] == [
        "  line N: when('Level', '>', 700) means 70.0",
        "  line N: when('Speed', '>', 700) means 70.0",
    ]


def test_the_page_has_the_whole_list(tmp_path: Path) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with panel(PANEL_10IN, tags=TAGS) as hmi, screen(1, "Test"):
            DISPLAY()
            for value in range(501, 509):
                text("X", visible=when("Level", ">", value))
    hmi.save_preview(tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert all(
        f"&gt;&#x27;, {value}) means 50.{value - 500}\n" in page for value in range(501, 508)
    )
    assert page.count("white-space: pre-wrap") == 1
    # Another page has nothing for the list.
    with panel(PANEL_10IN, tags=TAGS) as hmi, screen(1, "Test"):
        DISPLAY()
    hmi.save_preview(tmp_path)
    assert "pre-wrap" not in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_the_writer_lists_only_what_the_panel_did_not() -> None:
    def written(known: Any, alarms: Any = ()) -> list[str]:
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            with panel(PANEL_10IN, tags=known) as hmi, screen(1, "Main"):
                ENTRY(visible=when("Level", ">", 505))
            del found[:]
            tags = {tag.tag_name: tag for tag in TAGS}
            project.checked(hmi.screens, tags, lambda *_: None, alarms=alarms)
        return [str(each.message) for each in found]

    assert written(TAGS) == []
    (warning,) = written(None)
    # No panel is open, so the place has the name of its file.
    assert re.search(
        r"when\('Level', '>', 505\) \(test_ea9_tag_numbers.py:\d+\) means 50.5", warning
    )
    alarm = "Alarm 'Hot'", "Level", Condition.GREATER, 900
    (warning,) = written(TAGS, [(*alarm, False)])
    assert warning.endswith(": when('Level', '>', 900) (Alarm 'Hot') means 90.0.")
    # An alarm of an old project is not in the list because of a new display.
    assert written(TAGS, [(*alarm, True)]) == []


def test_a_new_alarm_on_the_screens_of_an_old_project_is_in_the_list() -> None:
    tags = {tag.tag_name: tag for tag in TAGS}
    with panel(PANEL_10IN, tags=TAGS) as hmi, screen(1, "Main"):
        numeric_display("W", tag="Word", decimals=1)
    (page,) = hmi.screens
    key: Any = object()
    objects = tuple(replace(obj, project=key, added_by="") for obj in page.objects)
    old = replace(MicroAlarm("Old", when("Word", ">", 50)), project=key)
    new = MicroAlarm("New", when("Word", ">", 60))
    found = [(call, *each) for call, each in comparisons([old, new], tags)]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        project.checked((replace(page, objects=objects),), tags, lambda *_: None, alarms=found)
    (warning,) = [str(each.message) for each in caught]
    assert warning.endswith(": when('Word', '>', 60) (Alarm 'New') means 6.0.")


def test_the_objects_of_an_old_project_are_not_in_the_list() -> None:
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with panel(PANEL_10IN) as hmi, screen(1, "Main"):
            ENTRY(visible=when("Level", ">", 505))
        (page,) = hmi.screens
        key: Any = object()
        old = tuple(replace(obj, project=key, added_by="") for obj in page.objects)
        tags = {tag.tag_name: tag for tag in TAGS}
        project.checked((replace(page, objects=old),), tags, lambda *_: None)
    assert found == []


@pytest.mark.skipif(sys.platform != "win32", reason="write_ea9 needs Windows")
def test_the_script_of_an_old_project_gives_one_short_warning(tmp_path: Path) -> None:
    names = [f"T{n}" for n in range(6)]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with (
            panel(PANEL_10IN, tags=[Tag(name, T.SIGNED_INT_16) for name in names]) as hmi,
            screen(1, "Main"),
        ):
            for name in names:
                with row():
                    numeric_display("D", tag=name, decimals=1)
                    text("HOT", visible=when(name, ">", 505))
        write_ea9(tmp_path / "old.eap9", hmi)
        path = tmp_path / "new.py"
        write_script(path, read_ea9(tmp_path / "old.eap9"))
    code = path.read_text(encoding="utf-8")
    assert code.count('">", 505)') == 6

    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        runpy.run_path(str(path))
    (warning,) = [str(each.message) for each in found if "Please check what" in str(each.message)]
    assert warning.startswith("6 places") and "and 3 more. index.html" in warning
    page = (tmp_path / "preview tidy" / "index.html").read_text(encoding="utf-8")
    assert page.count("505) means 50.5") == 6


def test_the_name_of_a_recipe_can_be_an_enum() -> None:
    class Row(StrEnum):
        OAT = "Oat"

    def fill() -> None:
        DISPLAY()
        rows: Any = {Row.OAT: {"Level": 50}}
        recipe_table_button("T", sheet="B", recipes=rows)

    assert "'Level': 50 in recipes['Oat'] means 5.0" in "\n".join(listed(fill)[1])


@pytest.mark.parametrize("raw", [False, True])
def test_the_writer_reads_a_tag_as_the_whole_panel(raw: bool) -> None:
    """Another screen shows the tag with 1 decimal. With *raw*, the first screen shows it without."""
    tags = {tag.tag_name: tag for tag in TAGS}

    def written(value: Any, known: Any = TAGS) -> list[str]:
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            with panel(PANEL_10IN, tags=known) as hmi:
                with screen(1, "One"):
                    trend(tag="Level", limits=(0, value))
                    if raw:
                        numeric_display("Raw", tag="Level")
                with screen(2, "Two"):
                    DISPLAY()
            del found[:]
            project.checked(hmi.screens[:1], tags, lambda *_: None)
        return [str(each.message) for each in found]

    assert written(1000) == []
    # The panel did not know the type of the tag, and the writer does.
    (warning,) = [each for each in written(1000, None) if "Please check what" in each]
    ways = "0 to 1000 with 0 decimals or 0.0 to 100.0 with 1 decimal"
    assert (ways if raw else "means 0.0 to 100.0") in warning


# One button copies the number of a tag to another tag, and the operator reads that one


def copies(*pairs: tuple[str, str]) -> list[Fill]:
    """Return a button for each pair, the tag that it reads and the tag that it writes."""
    return [partial(recipe_button, "Load", values_from={to: source}) for source, to in pairs]


@pytest.mark.parametrize(
    "ways",
    [
        copies(("Level", "Speed")),
        copies(("Level", "High"), ("High", "Speed")),
        copies(("Level", "High"), ("High", "Speed"), ("Speed", "Level")),
    ],
)
def test_the_list_says_where_the_number_goes(ways: list[Fill]) -> None:
    def fill() -> None:
        numeric_display("Far", tag="Speed", decimals=1)
        recipe_button("Set", values={"Level": 50})
        for call in ways:
            call()

    lines = listed(fill)[1]
    assert "Level (its number goes to 'Speed') shows with 1 decimal:" in lines
    assert any("50 in values means 5.0" in line for line in lines)


def test_a_step_is_added_to_the_number_of_another_tag() -> None:
    def fill() -> None:
        numeric_display("Far", tag="Level", decimals=1)
        up_down("U", tag="Speed", step=5, settings={"read_tag": "Level"})

    lines = listed(fill)[1]
    assert "Speed (its number comes from 'Level') shows with 1 decimal:" in lines
    assert any("step=5 means 0.5" in line for line in lines)


# Two objects that show one tag


@pytest.mark.parametrize(
    ("first", "second", "here", "there"),
    [
        (ENTRY, partial(numeric_display, "Second", tag="Level"), "505", "50.5"),
        (partial(numeric_display, "Second", tag="Level"), ENTRY, "505", "50.5"),
        (ENTRY, partial(numeric_display, "Second", tag="Level", decimals=2), "5.05", "50.5"),
        (DISPLAY, partial(gauge, "Second", tag="Level", limits=(0, 1000)), "505", "50.5"),
        (DISPLAY, partial(slider, "Second", tag="Level", limits=(0, 100)), "505", "50.5"),
        (
            partial(bar, "Entry", tag="Level", limits=(0, 100), decimals=2),
            partial(numeric_entry, "Second", tag="Level"),
            "505",
            "5.05",
        ),
        (
            partial(numeric_display, "Shows", tag="Level", settings={"fractional_digits": 1}),
            partial(numeric_display, "Second", tag="Level"),
            "505",
            "50.5",
        ),
    ],
)
def test_other_decimals_give_a_warning_with_both_numbers(
    first: Fill, second: Fill, here: str, there: str
) -> None:
    (warning,) = said(first, second)

    assert (
        warning.startswith('numeric_display "Second"')
        or '"Second"' in warning.partition(" uses")[0]
    )
    assert f"505 in the tag shows as {here} here and as {there} there." in warning
    assert warning.endswith("Pass the same decimals= to both.")


@pytest.mark.parametrize("places", [1, 2, 3])
def test_the_same_decimals_give_no_warning(places: int) -> None:
    adds = [numeric_entry, gauge, bar, slider]
    calls = [partial(add, "N", tag="Level", limits=(0, 10), decimals=places) for add in adds]

    assert said(*calls, partial(numeric_display, "N", tag="Level", decimals=places)) == ()


def test_each_line_gets_one_warning_that_names_the_first() -> None:
    def displays() -> None:
        numeric_display("Display 0", tag="Level")
        numeric_display("Display 1", tag="Level")
        numeric_display("Display 2", tag="Level")

    again = partial(numeric_entry, "Again", tag="Level", limits=(0, 100), decimals=1)
    found = said(ENTRY, displays, again, partial(numeric_display, "Speed", tag="Speed"))

    assert [warning.partition(" (")[0] for warning in found] == [
        f'numeric_display "Display {n}"' for n in range(3)
    ]
    for warning in found:
        assert "on screen 2 uses the tag 'Level'" in warning
        assert 'than numeric_entry "Entry"' in warning and "on screen 1." in warning
        assert "The same line" not in warning


def test_a_line_that_adds_several_objects_gets_one_warning() -> None:
    def pump(name: str) -> None:
        numeric_display(name, tag="Level")

    pages = [partial(pump, f"Pump {n}") for n in range(5)]
    (warning,) = said(ENTRY, *pages)
    assert warning.startswith('numeric_display "Pump 0"')
    assert warning.endswith("The same line of code does this on 5 screens.")

    def entry_and_display(tag: str) -> None:
        numeric_entry("Entry", tag=tag, limits=(0, 100), decimals=1)
        numeric_display("Display", tag=tag)

    (warning,) = said(*(partial(entry_and_display, tag) for tag in ("Level", "Speed", "High")))
    assert "the tag 'Level'" in warning
    assert warning.endswith(
        "The same line of code does this on 3 screens, for the tags 'Level', 'Speed', 'High'."
    )
    # Two values of one call are two faults, and each has its own numbers.
    values = {"Level": 60, "Speed": 50}
    entries = [partial(NARROW, tag=tag) for tag in values]
    level, speed = said(*entries, partial(recipe_button, "R", values=values))
    assert "uses 60 " in level and "uses 50 " in speed
    assert "The same line" not in level + speed


def test_both_tags_of_a_copy_need_the_same_decimals() -> None:
    copy = partial(recipe_button, "Cola", values_from={"Level": "Speed"})
    entry = partial(numeric_entry, "Entry", tag="Speed", limits=(0, 100), decimals=1)

    for calls in (
        (copy, entry),
        (copy, entry, partial(numeric_display, "L", tag="Level", decimals=1)),
    ):
        assert said(*calls) == ()
    for decimals, seen in ((0, "505"), (2, "5.05")):
        display = partial(numeric_display, "L", tag="Level", decimals=decimals)
        for calls in ((copy, entry, display), (display, entry, copy)):
            (warning,) = said(*calls)
            assert warning.startswith('recipe_button "Cola"')
            assert "writes the number of the tag 'Speed' to 'Level'. The operator reads" in warning
            assert "505 shows as 50.5 in numeric_entry" in warning
            assert f"and as {seen} in numeric_display" in warning
            assert warning.endswith("Pass the same decimals= to both.")


def test_two_tags_that_go_to_one_tag_need_the_same_decimals() -> None:
    cola, water = (
        partial(recipe_button, name, values_from={"Level": tag})
        for name, tag in (("Cola", "Speed"), ("Water", "High"))
    )
    speed = partial(numeric_display, "S", tag="Speed", decimals=1)
    assert said(cola, water, speed, partial(numeric_display, "H", tag="High", decimals=1)) == ()

    # No object shows the tag Level.
    (warning,) = said(cola, water, speed, partial(numeric_display, "H", tag="High", decimals=0))
    assert warning.startswith('recipe_button "Water"')
    assert "writes the number of the tag 'High' to 'Level'. recipe_button \"Cola\"" in warning
    assert "writes the number of 'Speed' to 'Level' too." in warning
    assert (
        "The operator reads 'High' and 'Speed' with different decimals. 505 shows as 505" in warning
    )


def test_a_loop_and_a_helper_give_one_warning() -> None:
    def header() -> None:
        numeric_display("Head", tag="Level")

    def three_screens() -> None:
        with panel(PANEL_10IN, tags=TAGS):
            with screen(1, "One"):
                ENTRY()
                header()
            with screen(2, "Two"):
                header()
            with screen(3, "Three"):
                header()

    found = report(three_screens)
    assert found.errors == ()
    (warning,) = found.warnings
    assert warning.endswith("The same line of code does this on 3 screens.")

    def one_screen() -> None:
        with panel(PANEL_10IN, tags=TAGS), screen(1, "One"):
            for tag in ("Level", "Speed", "High"):
                with row():
                    numeric_entry("E", tag=tag, limits=(0, 100), decimals=1)
                    numeric_display("D", tag=tag)

    (warning,) = report(one_screen).warnings
    assert warning.endswith(
        "The same line of code does this for the tags 'Level', 'Speed', 'High'."
    )


FIXED = {
    places: partial(numeric_display, f"Fixed {places}", tag="Level", decimals=places)
    for places in (1, 2)
}
BY_TAG = partial(numeric_display, "By tag", tag="Level", settings=by_tag("Point"))
PLAIN = partial(gauge, "Plain", tag="Level", limits=(0, 1000))


@pytest.mark.parametrize(
    ("calls", "expected"),
    [
        ((BY_TAG, ENTRY, FIXED[2]), 1),
        ((BY_TAG, ENTRY, FIXED[1]), 0),
        ((BY_TAG, ENTRY, PLAIN), 1),
        ((BY_TAG, FIXED[2], PLAIN), 1),
        ((ENTRY, FIXED[1], FIXED[2]), 1),
        ((ENTRY, FIXED[2], PLAIN), 2),
        ((FIXED[1], partial(trend, tag="Level", limits=(0, 1000)), partial(up_down, "U", tag="Level", step=1, limits=(0, 100))), 1),
        ((FIXED[1], partial(trend, tag="Level", limits=(0, 1000)), partial(trend, "Close", tag="Level", limits=(450, 550))), 0),
        ((ENTRY, partial(FIXED[2], visible=when("Level", ">", 8000)), BY_TAG), 1),
    ],
)  # fmt: skip
def test_the_order_of_the_objects_does_not_matter(calls: tuple[Fill, ...], expected: int) -> None:
    def fill(order: tuple[Fill, ...]) -> tuple[str, ...]:
        # Each call is on a line of its own.
        first, second, third = order
        return said(lambda: first(), lambda: second(), lambda: third())  # noqa: PLW0108

    for order in permutations(calls):
        assert len(fill(order)) == expected, order


def test_a_thumbwheel_beside_a_number_with_a_point_warns() -> None:
    first = partial(numeric_display, "Shows", tag="Word", decimals=1)
    (warning,) = said(first, partial(thumbwheel, "Wheels", tag="Word"))

    assert "505 in the tag shows as 505 here and as 50.5 there." in warning
    assert "A thumbwheel has no decimals=. Use a numeric_entry in its place." in warning
    # What it asks for is possible, and ends the warning.
    assert said(first, partial(numeric_entry, "Wheels", tag="Word", decimals=1)) == ()


def test_a_tag_that_sets_the_point() -> None:
    first = partial(numeric_display, "First", tag="Level", settings=by_tag("Point"))
    (warning,) = said(first, partial(numeric_display, "Second", tag="Level"))

    assert "505 in the tag shows as 505 here. The tag 'Point' sets the point there" in warning
    advice = "Let 'Point' set the point in both, or pass the same decimals= to both."
    assert warning.endswith(advice)
    # Each half of the advice ends the warning.
    second = partial(numeric_display, "Second", tag="Level", settings=by_tag("Point"))
    assert said(first, second) == said(DISPLAY, DISPLAY) == ()
    (warning,) = said(
        ENTRY,
        partial(numeric_display, "Zero", tag="Speed"),
        first,
        partial(up_down, "U", tag="Level", step=1, limits=(0, 100)),
    )
    assert warning.startswith("up_down")
    # Each of these can have the same point.
    assert said(first, DISPLAY) == ()
    other = partial(numeric_display, "Second", tag="Level", settings=by_tag("Other_Point"))
    assert said(first, other) == said(first, first) == ()


def test_the_edge_of_a_band_from_a_tag_has_the_decimals_of_its_gauge() -> None:
    band = {"high.enabled": True, "high.source": "tag", "high.tag": "High"}
    first = partial(gauge, "G", tag="Level", limits=(0, 100), decimals=1, settings=band)
    edge = partial(numeric_entry, "Edge", tag="High", limits=(0, 100))

    (warning,) = said(first, edge)
    assert warning.startswith('numeric_entry "Edge"') and "than gauge" in warning
    assert said(first, partial(edge, decimals=1)) == ()


def test_a_number_that_c_more_scales_or_a_real_number_gives_no_warning() -> None:
    scaled = partial(numeric_display, "Percent", tag="Level", settings=SCALED)
    assert said(DISPLAY, scaled) == ()

    real = partial(numeric_entry, "Entry", tag="Flow", limits=(0, 100), decimals=1)
    others = [
        partial(numeric_display, "D", tag="Flow"),
        partial(trend, "T", tag="Flow", limits=(0, 100)),
        partial(up_down, "U", tag="Flow", step=1, limits=(0, 100)),
        partial(recipe_button, "R", values={"Flow": 50}),
    ]
    assert said(real, *others) == ()


# Numbers in the tag


@pytest.mark.parametrize(
    ("first", "second", "seen", "meant", "needed"),
    [
        (ENTRY, partial(trend, tag="Level", limits=(0, 100)), "0.0 to 10.0", "0.0 to 100.0", "0 to 1000"),
        (ENTRY, partial(up_down, "U", tag="Level", step=1, limits=(0, 100)), "0.0 to 10.0", "0.0 to 100.0", "0 to 1000"),
        (BELOW, partial(trend, tag="Level", limits=(-100, 0)), "-10.0 to 0.0", "-100.0 to 0.0", "-1000 to 0"),
        (ENTRY, partial(text, "HIGH", visible=when("Level", ">", 80)), "8.0", "80.0", "800"),
        (ENTRY, partial(text, "HIGH", visible=when("Level", ">=", 80)), "8.0", "80.0", "800"),
        (BELOW, partial(text, "LOW", visible=when("Level", "<", -80)), "-8.0", "-80.0", "-800"),
        (NARROW, partial(text, "LOW", visible=when("Level", "<", 15)), "1.5", "15.0", "150"),
        (NARROW, partial(text, "AT", visible=when("Level", "==", 50)), "5.0", "50.0", "500"),
        (NARROW, partial(recipe_button, "R", values={"Speed": 50, "Level": 50}), "5.0", "50.0", "500"),
        (
            NARROW,
            partial(recipe_table_button, "R", sheet="S", recipes={"A": {"Level": 500}, "B": {"Level": 50}}),
            "5.0",
            "50.0",
            "500",
        ),
        (
            ENTRY,
            partial(
                bar, "B", tag="Level", limits=(0, 100),
                settings={"display.shown": False, "divisions.tick_numbers": False},
            ),
            "0.0 to 10.0",
            "0.0 to 100.0",
            "0 to 1000",
        ),
    ],
)  # fmt: skip
def test_a_number_of_the_operator_in_place_of_that_of_the_tag_warns(
    first: Fill, second: Fill, seen: str, meant: str, needed: str
) -> None:
    (warning,) = said(first, second)

    assert (
        "in the tag 'Level'. To the operator, that is " + seen + ", because numeric_entry"
        in warning
    )
    assert "shows the tag with decimals=1. The limits there are " in warning
    assert warning.endswith(f" If you mean {meant}, pass {needed}.")


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (ENTRY, partial(trend, tag="Level", limits=(0, 1000))),
        (ENTRY, partial(trend, tag="Level", limits=(450, 550))),
        (BELOW, partial(trend, tag="Level", limits=(-1000, 0))),
        # A close view, from -55.0 to -45.0.
        (BELOW, partial(trend, tag="Level", limits=(-550, -450))),
        (ENTRY, partial(up_down, "U", tag="Level", step=5, limits=(0, 1000))),
        (ENTRY, partial(up_down, "U", tag="Level", step=5, limits=(200, 800))),
        (ENTRY, partial(up_down, "U", tag="Level", step=1)),
        *(
            (ENTRY, partial(text, "T", visible=when("Level", comparison, value)))
            for comparison, value in (
                *((">", 800), (">=", 900), (">", 0), (">", 5), (">", 50), (">", 100)),
                # An alarm above or below the limits.
                *((">", 1000), (">", 1050), (">=", 1200), ("==", 1050), ("<", -50), ("<", -600)),
                *(
                    ("<", 100),
                    ("<", 20),
                    ("<", 80),
                    ("<=", 80),
                    ("==", 0),
                    ("!=", 0),
                    ("==", 50),
                    ("<", 0),
                ),
            )
        ),
        *(
            (ENTRY, partial(recipe_button, "R", values={"Level": n}))
            for n in (0, 50, 100, 500, 1050, 4990, -600)
        ),
        (NARROW, partial(recipe_button, "R", values={"Level": 0})),
        (NARROW, partial(recipe_button, "R", values={"Level": 200})),
        # An alarm or a recipe outside the limits, and the number of a broken sensor.
        *(
            (first, partial(text, "T", visible=when("Level", comparison, value)))
            for first, comparison, value in (
                *(
                    (ENTRY, ">", 8000),
                    (ENTRY, "<", 8000),
                    (ENTRY, "!=", 5000),
                    (ENTRY, "==", 32767),
                ),
                *(
                    (NARROW, "==", -1),
                    (NARROW, "<", 5),
                    (NARROW, ">", 15),
                    (partial(ENTRY, limits=(15, 25)), "<", 30),
                ),
            )
        ),
        (ENTRY, partial(recipe_button, "R", values={"Level": 12345})),
        (NARROW, partial(recipe_button, "R", values={"Level": 5})),
        # A wide view beside an entry for a few numbers, and a close view.
        (partial(ENTRY, limits=(0, 20)), partial(trend, tag="Level", limits=(0, 1000))),
        (partial(ENTRY, limits=(5, 20)), partial(trend, tag="Level", limits=(0, 1000))),
        (partial(ENTRY, limits=(0, 10)), partial(trend, tag="Level", limits=(0, 500))),
        (ENTRY, partial(trend, tag="Level", limits=(0, 300))),
        (ENTRY, partial(trend, tag="Level", limits=(200, 400))),
        (ENTRY, partial(up_down, "U", tag="Level", step=1, limits=(0, 300))),
        (partial(ENTRY, decimals=2), partial(trend, tag="Level", limits=(0, 1000))),
        *((NARROW, partial(text, "LOW", visible=when("Level", low, 150))) for low in ("<", "<=")),
        (NARROW, partial(recipe_button, "R", values={"Level": 150})),
        # The gauge puts the point into the edges of its zones, so 5.0 is 50 in the tag.
        (
            NARROW,
            partial(
                gauge, "G", tag="Level", limits=(0, 100), decimals=1, zones={"warning": (0, 5)}
            ),
        ),
        # A view of 0.0 to 100.0 beside an entry for 45.0 to 55.0.
        (partial(ENTRY, limits=(45, 55)), partial(trend, tag="Level", limits=(0, 1000))),
        # The widest range counts, and a close view is a part of it.
        (
            DISPLAY,
            partial(trend, tags=["Level"], limits=(0, 1000), visible=when("Level", ">", 100)),
        ),
        # Without limits, nothing tells the author's number from that of the tag.
        (DISPLAY, partial(trend, tag="Level", limits=(0, 100))),
        (DISPLAY, partial(text, "T", visible=when("Level", ">", 80))),
    ],
)
def test_a_number_that_can_be_right_gives_no_warning(first: Fill, second: Fill) -> None:
    assert said(first, second) == ()


@pytest.mark.parametrize(
    ("second", "seen", "advice"),
    [
        (partial(trend, tag="Level", limits=(0, 100)), "0.00 to 1.00", "0.00 to 100.00, pass 0 to 10000"),
        (partial(text, "T", visible=when("Level", ">", 80)), "0.80", "80.00, pass 8000"),
    ],
)  # fmt: skip
def test_a_number_of_the_operator_warns_with_two_decimals(
    second: Fill, seen: str, advice: str
) -> None:
    (warning,) = said(partial(ENTRY, decimals=2), second)

    assert f"that is {seen}, because" in warning and warning.endswith(f"If you mean {advice}.")


@pytest.mark.parametrize("limits", [(20, 80), (45, 55), (0, 100), (0, 200)])
def test_a_range_of_the_operator_that_is_wider_than_the_limits_warns(
    limits: tuple[int, int],
) -> None:
    entry, line = partial(ENTRY, limits=limits), partial(trend, tag="Level", limits=(0, 100))

    (warning,) = said(entry, line)
    assert warning.endswith("If you mean 0.0 to 100.0, pass 0 to 1000.")


def test_the_advice_has_the_usual_decimals_in_any_order() -> None:
    alarm = partial(text, "HIGH", visible=when("Level", ">", 80))
    entries = [partial(ENTRY, decimals=2), ENTRY, DISPLAY]

    for order in permutations(entries):
        assert any(each.endswith("If you mean 80.0, pass 800.") for each in said(*order, alarm))


@pytest.mark.parametrize(
    "other",
    [
        partial(trend, "Limits", tag="Level", limits=(0, 1000)),
        partial(up_down, "Limits", tag="Level", step=1, limits=(0, 1000)),
    ],
)
def test_the_range_of_another_object_counts_if_none_with_a_point_has_limits(other: Fill) -> None:
    alarm = partial(text, "HIGH", visible=when("Level", ">", 80))

    (warning,) = said(DISPLAY, other, alarm)
    assert warning.startswith('text "HIGH"')
    assert 'because numeric_display "Shows"' in warning
    assert re.search(
        r"The limits of \w+ \"Limits\" .* are 0\.0 to 100\.0\. If you mean 80\.0, pass 800\.$",
        warning,
    )
    assert said(DISPLAY, other, partial(alarm, visible=when("Level", ">", 800))) == ()
    # The limits of an object with a point come first. For 0.0 to 50.0, 8.0 can be right.
    assert said(partial(ENTRY, limits=(0, 50)), other, alarm) == ()


HIDDEN = {"display.shown": False}
NO_TICKS = {"divisions.tick_numbers": False}
# A scale without digits, on a CM5 and on a C-more Micro.
BARE = [
    *((add, PANEL_10IN, HIDDEN) for add in (bar, gauge, slider)),
    *((add, PANEL_EA3_4IN, {}) for add in (bar, gauge)),
]


@pytest.mark.parametrize("shows", [DISPLAY, ENTRY], ids=["display", "entry"])
@pytest.mark.parametrize(("add", "size", "hidden"), BARE)
@pytest.mark.parametrize(
    ("options", "says"),
    [
        # The operator sees 100 next to the end of the scale, and 10.0 or 100.0 in the display.
        ({"limits": (0, 100)}, "505 in the tag stands for 505 here and for 50.5 there."),
        ({"limits": (0, 1000)}, "505 in the tag stands for 505 here and for 50.5 there."),
        (
            {"limits": (0, 100), "decimals": 2, "settings": NO_TICKS},
            "505 in the tag stands for 5.05 here and for 50.5 there.",
        ),
        # At 505, the bar is full.
        ({"limits": (0, 100), "settings": NO_TICKS}, "0.0 to 10.0"),
        ({"limits": (0, 100), "decimals": 1, "settings": NO_TICKS}, None),
    ],
    ids=["plain", "raw", "two", "no-numbers", "right"],
)
def test_a_scale_without_digits_beside_a_number_with_decimals(
    add: Any, size: PanelSize, hidden: Any, options: dict[str, Any], says: str | None, shows: Fill
) -> None:
    settings = {**hidden, **options.get("settings", {})}
    scale = partial(add, "Scale", tag="Level", **{**options, "settings": settings})
    for calls in ((shows, scale), (scale, shows)):
        found = said(*calls, size=size)
        if says is None:
            assert found == ()
            continue
        (warning,) = found
        assert "Scale" in warning.partition(" on screen")[0] and says in warning


@pytest.mark.parametrize(("add", "size", "hidden"), BARE)
def test_the_advice_about_a_scale_without_digits_works(add: Any, size: Any, hidden: Any) -> None:
    def scale(limits: tuple[float, float], **options: Any) -> tuple[str, ...]:
        settings = {**hidden, **options.pop("settings", {})}
        call = partial(add, "S", tag="Level", limits=limits, settings=settings, **options)
        return said(DISPLAY, call, size=size)

    (plain,) = scale((0, 1000))
    advice = "Pass decimals=1 and settings={"
    assert f'{advice}"divisions.tick_numbers": False}} to this one, with limits=' in plain
    assert scale((0, 100), decimals=1, settings=NO_TICKS) == ()

    (bare,) = scale((5, 1005), settings=NO_TICKS)
    assert "its limits are the numbers in the tag 'Level', 5 to 1005." in bare
    assert "that is 0.5 to 100.5. Pass limits=(0.5, 100.5), decimals=1 for that range." in bare
    assert bare.endswith("If you mean 5.0 to 1005.0, pass limits=(5, 1005), decimals=1.")
    assert scale((0.5, 100.5), decimals=1, settings=NO_TICKS) == ()
    assert scale((5, 1005), decimals=1, settings=NO_TICKS) == ()


@pytest.mark.parametrize(("add", "size", "hidden"), BARE)
def test_a_scale_without_digits_can_say_where_the_point_is(
    add: Any, size: Any, hidden: Any
) -> None:
    settings = {**hidden, **NO_TICKS}
    scale = partial(add, "S", tag="Level", limits=(0, 100), settings=settings)
    whole = partial(numeric_display, "Whole", tag="Level")

    # The display shows 1000 when the scale is at its end.
    (warning,) = said(partial(scale, decimals=1), whole, size=size)
    assert warning.startswith('numeric_display "Whole"')
    assert "505 in the tag stands for 505 here and for 50.5 there." in warning
    assert said(scale, whole, size=size) == ()
    # An entry with the same limits proves that those of the scale are right.
    assert said(ENTRY, partial(scale, limits=(0, 1000)), size=size) == ()
    for entry, limits in ((ENTRY, (0, 500)), (NARROW, (0, 100))):
        (warning,) = said(entry, partial(scale, limits=limits), size=size)
        assert warning.endswith(f"pass limits={limits}, decimals=1.")
        assert said(entry, partial(scale, limits=limits, decimals=1), size=size) == ()


def test_the_tag_of_the_point_beside_a_scale_without_digits() -> None:
    by_other = partial(numeric_display, "N", tag="Level", settings=by_tag("Point"))
    (warning,) = said(by_other, partial(bar, "B", tag="Level", limits=(0, 100)), size=PANEL_EA3_4IN)
    assert "505 in the tag stands for 505 here. The tag 'Point' sets the point there" in warning
    assert "Pass the same decimals= to both, and settings={" in warning


@pytest.mark.parametrize(("add", "size", "hidden"), BARE)
def test_a_scale_without_any_numbers_beside_the_tag_of_a_point(
    add: Any, size: Any, hidden: Any
) -> None:
    by_other = partial(numeric_display, "N", tag="Level", settings=by_tag("Point"))
    scale = partial(add, "S", tag="Level", settings={**hidden, **NO_TICKS})
    raw = partial(scale, limits=(0, 100))
    for calls in ((by_other, raw), (raw, by_other)):
        (warning,) = said(*calls, size=size)
        assert "The tag 'Point' sets the point in numeric_display \"N\"" in warning
        assert "If 'Point' is 1, that is 0.0 to 10.0. Pass limits=(0, 10), decimals=1" in warning
    for limits in ((0, 10), (0, 100)):
        assert said(by_other, partial(scale, limits=limits, decimals=1), size=size) == ()


def test_a_copy_to_the_tag_of_a_scale_without_any_numbers() -> None:
    copy = partial(recipe_button, "R", values_from={"Speed": "Level"})
    scale = partial(bar, "B", tag="Speed", settings=NO_TICKS)
    by_other = partial(numeric_display, "N", tag="Level", settings=by_tag("Point"))
    for shows, places in ((DISPLAY, "With the decimals of"), (by_other, "If 'Point' is 1, that")):
        (warning,) = said(copy, shows, partial(scale, limits=(0, 100)), size=PANEL_EA3_4IN)
        assert "writes the number of the tag 'Level' to 'Speed'. bar \"B\"" in warning
        assert places in warning and "Pass limits=(0, 10), decimals=1 for that range." in warning
        right = partial(scale, limits=(0, 10), decimals=1)
        assert said(copy, shows, right, size=PANEL_EA3_4IN) == ()
    # The entry has the same range, so the limits of the bar are right.
    assert said(copy, ENTRY, partial(scale, limits=(0, 1000)), size=PANEL_EA3_4IN) == ()
    whole = partial(numeric_display, "N", tag="Level")
    assert said(copy, whole, partial(scale, limits=(0, 1000)), size=PANEL_EA3_4IN) == ()


@pytest.mark.parametrize(("scale_tag", "other_tag"), [("Speed", "Level"), ("Level", "Speed")])
def test_the_advice_about_a_copy_works_for_a_scale_without_digits(
    scale_tag: str, other_tag: str
) -> None:
    copy = partial(recipe_button, "R", values_from={"Speed": "Level"})
    shows = partial(numeric_display, "N", tag=other_tag, decimals=1)
    scale = partial(bar, "B", tag=scale_tag, limits=(0, 100))
    (warning,) = said(copy, shows, scale, size=PANEL_EA3_4IN)
    advice = 'Pass decimals=1 and settings={"divisions.tick_numbers": False} to bar "B"'
    assert advice in warning and "Pass the same decimals=" not in warning
    right = partial(scale, decimals=1, settings=NO_TICKS)
    assert said(copy, shows, right, size=PANEL_EA3_4IN) == ()


def test_the_advice_about_a_scale_names_its_other_numbers() -> None:
    level = partial(gauge, "G", tag="Level")
    raw = partial(level, limits=(0, 1000), zones={"danger": (800, 1000)})
    (warning,) = said(DISPLAY, raw, size=PANEL_EA3_4IN)
    assert warning.endswith("limits= and the numbers of its zones as the operator reads them.")
    (warning,) = said(DISPLAY, partial(raw, settings=NO_TICKS), size=PANEL_EA3_4IN)
    assert "for that range, and change the numbers of its zones in the same way. If you" in warning
    right = partial(level, limits=(0, 100), zones={"danger": (80, 100)}, decimals=1)
    assert said(DISPLAY, partial(right, settings=NO_TICKS), size=PANEL_EA3_4IN) == ()
    # Without zones, there is nothing else to change.
    (warning,) = said(
        DISPLAY, partial(level, limits=(0, 1000), settings=NO_TICKS), size=PANEL_EA3_4IN
    )
    assert "zones" not in warning

    settings = {**HIDDEN, **NO_TICKS, "bipolar.enabled": True, "bipolar.value": 10}
    (warning,) = said(DISPLAY, partial(bar, "B", tag="Level", limits=(0, 100), settings=settings))
    assert "for that range, and change bipolar.value in the same way." in warning


def test_a_number_that_is_right_for_one_of_two_objects_gives_no_warning() -> None:
    line = partial(trend, tag="Level", limits=(0, 100))
    close = partial(gauge, "Close", tag="Level", limits=(0, 10), decimals=1)

    assert len(said(ENTRY, line)) == 1
    assert said(ENTRY, close, line) == ()


def test_the_condition_of_the_entry_itself_counts() -> None:
    (warning,) = said(partial(ENTRY, visible=when("Level", ">", 80)))

    assert "that is 8.0, because it shows the tag with decimals=1. Its limits are 0.0" in warning


def test_a_popup_and_a_micro_get_the_warning_too() -> None:
    def fill() -> None:
        with panel(PANEL_10IN, tags=TAGS):
            with screen(1, "Main"):
                ENTRY()
                screen_button("Open", to="Window")
            with popup(2, "Window", tag="Show"):
                numeric_display("D", tag="Level")

    (warning,) = report(fill).warnings
    assert "505 here and as 50.5 there" in warning
    small = {"width": 200}
    calls = [partial(ENTRY, **small), partial(numeric_display, "D", tag="Level", **small)]
    (warning,) = said(*calls, size=PANEL_EA3_4IN)
    assert "505 here and as 50.5 there" in warning


def test_the_writer_warns_if_the_panel_did_not_know_the_type() -> None:
    def written(known: Any) -> tuple[int, list[str]]:
        """Return the number of the warnings of the panel, and the warnings of the writer."""
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            with panel(PANEL_10IN, tags=known) as hmi, screen(1, "Main"):
                ENTRY()
                numeric_display("D", tag="Level")
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            tags = {tag.tag_name: tag for tag in TAGS}
            project.checked(hmi.screens, tags, lambda *_: None)
        return len(hmi.warnings), [str(each.message) for each in found]

    assert written(TAGS) == (1, [])
    count, (warning,) = written(None)
    assert count == 0 and "505 here and as 50.5 there" in warning


def test_the_writer_does_not_repeat_the_warning_of_a_panel() -> None:
    """The writer compares the objects of two panels, so another object can be the first."""
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with panel(PANEL_10IN, tags=TAGS) as one, screen(1, "One"):
            ENTRY()
        with panel(PANEL_10IN, tags=TAGS) as two:
            with screen(3, "Three"):
                numeric_entry("Two places", tag="Level", limits=(0, 100), decimals=2)
            with screen(4, "Four"):
                numeric_display("Raw", tag="Level")
        assert len(found) == 1 and str(found[0].message).startswith('numeric_display "Raw"')
        tags = {tag.tag_name: tag for tag in TAGS}
        project.checked((*one.screens, *two.screens), tags, lambda *_: None)

    (_, warning) = [str(each.message) for each in found]
    assert warning.startswith('numeric_entry "Two places"') and "on screen 1." in warning


def test_every_type_with_a_number_of_digits_says_where_its_point_is() -> None:
    names = ("total_digits", "wheels")
    shows = {
        cls
        for cls in CLASSES.values()
        if any(prop.path.rpartition(".")[2] in names for prop in cls.SETTINGS)
    }
    assert len(shows) >= 6
    for cls in shows:
        assert cls.tag_points is not StyledObject.tag_points, cls


def test_every_number_of_a_type_has_a_tag_or_a_reason() -> None:
    reasons = {
        # The scaled numbers are not those of the tag.
        *("scaling.plc1", "scaling.plc2", "scaling.display1", "scaling.display2"),
        # `_comparisons` of `pycmore.ea9._checks` finds these.
        *("visibility.value", "focus.value"),
        "corner",  # The corner of a rectangle has no tag.
    }
    for cls in CLASSES.values():
        rules = {p.path: p.rule.rule if isinstance(p.rule, Each) else p.rule for p in cls.SETTINGS}
        numbers = {path for path, rule in rules.items() if isinstance(rule, Number)}
        assert numbers - reasons == set(cls.IN_TAG), cls
        assert set(cls.IN_TAG.values()) <= rules.keys(), cls


# Ordinary panels


TANK = [
    ENTRY,
    partial(
        gauge, "Level, %", tag="Level", limits=(0, 100), decimals=1, zones={"danger": (90, 100)}
    ),
    partial(up_down, "Level", tag="Level", step=10, limits=(0, 1000)),
    partial(text, "TOO HIGH", visible=when("Level", ">", 900)),
    partial(text, "LOW", visible=when("Level", "<", 150)),
    partial(recipe_button, "Half", values={"Level": 500, "Speed": 100}),
]
OVEN = [
    partial(numeric_entry, "Oven", tag="Speed", limits=(50, 250), decimals=1),
    partial(numeric_display, "Oven", tag="Speed", decimals=1),
    partial(text, "HOT", visible=when("Speed", ">=", 600)),
    partial(
        recipe_table_button,
        "Bread",
        sheet="B",
        recipes={"Rye": {"Speed": 2200}, "Rolls": {"Speed": 1800}},
    ),
]
FREEZER = [
    partial(numeric_entry, "Freezer", tag="High", limits=(-40, 0), decimals=1),
    partial(trend, "Freezer", tag="High", limits=(-400, 0)),
    partial(text, "WARM", visible=when("High", ">", -150)),
]
DRIVE = [
    partial(numeric_entry, "Speed, rpm", tag="Word", limits=(0, 1800), digits=4),
    partial(thumbwheel, "Speed", tag="Word"),
    partial(up_down, "Speed", tag="Word", step=10, limits=(0, 1800)),
    partial(text, "RUNS", visible=when("Word", ">", 0)),
]


@pytest.mark.parametrize(
    "calls", [TANK, OVEN, FREEZER, DRIVE], ids=["tank", "oven", "freezer", "drive"]
)
def test_ordinary_panels_have_no_warning(calls: list[Fill]) -> None:
    assert said(*calls) == ()


# Too few digits


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("options", ["digits", "settings"])
@pytest.mark.parametrize("add", [numeric_display, numeric_entry])
@pytest.mark.parametrize(
    ("tag", "digits", "decimals", "most", "above", "sees"),
    [
        ("Level", 4, None, 5, "bove 9999 or below -9999", "####"),
        ("Level", 4, 1, 5, "bove 999.9 or below -999.9", "####"),
        ("Word", 3, None, 5, "bove 999", "###"),
        ("Word", 2, 2, 5, "bove 0.99", "##"),
        ("Bcd", 3, None, 4, "bove 999", "###"),
        ("Flow", 4, 1, 7, "bove 999.9 or below -999.9", "a number with an exponent, such as 1e+04"),
        ("Level", 5, 1, None, "", ""),
        ("Bcd", 4, None, None, "", ""),
        ("Flow", 7, 2, None, "", ""),
    ],
)
def test_too_few_digits_for_the_type_warn(
    add: Any, tag: str, digits: int, decimals: Any, most: Any, above: str, sees: str, options: str, known: bool
) -> None:  # fmt: skip
    def call(count: int) -> dict[str, Any]:
        settings = {"total_digits": count}
        return {"digits": count} if options == "digits" else {"settings": settings}

    if known:
        found = said(partial(add, "N", tag=tag, decimals=decimals, **call(digits)))
    else:
        found = written_later(partial(add, "N", tag=tag, decimals=decimals, **call(digits)))
    if most is None:
        assert found == ()
        return
    (warning,) = found
    assert (
        f"shows {digits} of the {most} digits that its tag can have. A{above}, the operator sees {sees}."
        in warning
    )
    more = f"digits={most}" if options == "digits" else f'"total_digits": {most} in settings'
    if add is numeric_entry:
        more += " or limits="
    if add is numeric_entry or digits == decimals:
        assert warning.endswith(
            f"Pass {more}, or make sure that the PLC never has a number a{above}."
        )
    else:
        start, _, promise = warning.rpartition(" pass limits=")
        assert start.endswith(f"Pass {more}, or, if the PLC never has a number a{above},")
        limits = ast.literal_eval(promise.removesuffix(" too."))
        assert (
            said(partial(add, "N", tag=tag, decimals=decimals, limits=limits, **call(digits))) == ()
        )
    assert said(partial(add, "N", tag=tag, decimals=decimals, **call(most))) == ()


@pytest.mark.parametrize(
    ("options", "problem"),
    [
        ({"digits": 3, "limits": (0, 999)}, None),
        ({"digits": 3, "limits": (-999, 999)}, None),
        ({"digits": 3, "limits": (0, 99.9), "decimals": 1}, None),
        ({"limits": (0, 999)}, None),
        ({"digits": 3, "limits": (0, 1000)}, "digits is 3. The limits need 4 digits."),
        ({"digits": 3, "limits": (-1000, 0)}, "digits is 3. The limits need 4 digits."),
        (
            {"digits": 3, "limits": (0, 100), "decimals": 1},
            "digits is 3. The limits need 4 digits.",
        ),
        ({"limits": (0, 1000), "decimals": 2}, "The limits need 6 digits. The tag 'Level'"),
        ({"limits": (9, 1)}, "Pass (lowest, highest), two numbers with the lowest first."),
        ({"limits": 9}, "Pass (lowest, highest), two numbers with the lowest first."),
    ],
)
def test_the_limits_of_a_display_are_a_promise(
    options: dict[str, Any], problem: str | None
) -> None:
    def fill() -> None:
        with panel(PANEL_10IN, tags=TAGS), screen(1, "Test"):
            numeric_display("N", tag="Level", **options)

    problems, found = report(fill)
    assert found == ()
    if problem is None:
        assert problems == ()
    else:
        assert problem in "".join(problems)


def test_no_limits_are_offered_if_a_tag_sets_the_point() -> None:
    settings = {"use_decimal_point_tag": True, "decimal_point_tag": "Word"}
    call = partial(numeric_display, "N", tag="Level", digits=3, decimals=1, settings=settings)
    (warning,) = said(call)
    assert "make sure that the PLC never has a number" in warning and "limits=" not in warning


def test_c_more_does_not_get_the_limits_of_a_display() -> None:
    def written(**options: Any) -> tuple[object, ...]:
        with panel(PANEL_10IN, tags=TAGS) as hmi, screen(1, "Test"):
            numeric_display("N", tag="Level", digits=5, **options)
        return hmi.screens[0].objects

    assert written() == written(limits=(0, 99999))


def written_later(call: Fill) -> tuple[str, ...]:
    """Return what a writer warns about if the panel has no tags. The panel must not warn."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with panel(PANEL_10IN) as hmi, screen(1, "Test"):
            call()
    contents = project.ProjectContents({tag.tag_name: tag for tag in TAGS}, {1})
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        project._fitted(hmi.screens[0], contents)  # noqa: SLF001
    return tuple(str(each.message) for each in found)


def test_automatic_digits_and_limits_that_fit_give_no_warning() -> None:
    for tag in ("Level", "Word", "Bcd", "Flow"):
        assert said(partial(numeric_display, "N", tag=tag)) == ()
        assert said(partial(numeric_entry, "N", tag=tag, limits=(0, 999), digits=3)) == ()
    for add in (gauge, bar, slider):
        assert said(partial(add, "N", tag="Level", limits=(0, 1800), digits=4)) == ()


@pytest.mark.parametrize("tag", ["Level", "Flow"])
@pytest.mark.parametrize("add", [gauge, bar, slider, numeric_entry])
def test_digits_in_settings_get_the_answer_of_digits(add: Any, tag: str) -> None:
    path = "total_digits" if add is numeric_entry else "display.total_digits"

    def answer(**options: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
        def fill() -> None:
            with panel(PANEL_10IN, tags=TAGS), screen(1, "Test"):
                add("N", tag=tag, limits=(0, 100), decimals=0, **options)

        return report(fill)

    assert answer(digits=3) == answer(settings={path: 3}) == ((), ())
    for options in ({"digits": 2}, {"settings": {path: 2}}):
        (problem,), found = answer(**options)
        assert "is 2. The " in problem and "need 3 digits." in problem and found == ()


def test_the_digits_of_a_scaled_number_count_for_its_numbers_on_the_panel() -> None:
    def scaled(digits: int) -> tuple[str, ...]:
        return said(partial(numeric_display, "N", tag="Level", digits=digits, settings=SCALED))

    assert scaled(3) == ()
    (warning,) = scaled(2)
    assert "shows 2 of the 3 digits that the scaled number can have." in warning


def test_the_warning_of_a_micro_does_not_say_what_its_digits_look_like() -> None:
    call = partial(numeric_display, "N", tag="Level", digits=4, width=200)
    (warning,) = said(call, size=PANEL_EA3_4IN)

    assert "the operator does not see the whole number." in warning


# A range in settings


@pytest.mark.parametrize(
    ("tag", "limits", "options"),
    [
        ("Word", (0, 5000), {"digits": 3}),
        ("Flow", (0, 100), {"digits": 3, "decimals": 1}),
        ("Flow", (0, 20.55), {"decimals": 1}),
        ("Word", (0, 5000), {"digits": 4}),
        ("Word", (0, 100), {"digits": 4, "decimals": 1}),
    ],
)
@pytest.mark.parametrize("tags", [TAGS, None])
def test_a_range_in_settings_gets_the_answer_of_limits(
    tag: str, limits: tuple[float, float], options: dict[str, Any], tags: Any
) -> None:
    in_settings = dict(zip(RANGE, (True, *limits), strict=True))

    def answer(**more: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
        def fill() -> None:
            with panel(PANEL_10IN, tags=tags), screen(1, "Test"):
                numeric_entry("N", tag=tag, **options, **more)

        return report(fill)

    assert answer(settings=in_settings) == answer(limits=limits)


def test_digits_and_range_in_settings_are_compared() -> None:
    def fill() -> None:
        with panel(PANEL_10IN, tags=TAGS), screen(1, "Test"):
            numeric_entry("N", tag="Word", settings=RANGE | {"total_digits": 3})

    (problem,) = report(fill).errors
    assert problem.endswith("digits is 3. The limits need 4 digits.")


def test_a_step_is_compared_with_a_range_in_settings() -> None:
    def fill() -> None:
        with panel(PANEL_10IN, tags=TAGS), screen(1, "Test"):
            up_down("N", tag="Word", step=6000, settings=RANGE)

    (problem,) = report(fill).errors
    assert "step is 6000. It is larger than the distance between limits, (0, 5000)." in problem


# Too few characters


@pytest.mark.parametrize("add", [text_display, text_entry])
def test_a_text_that_c_more_would_cut_off_warns(add: Any) -> None:
    call = partial(add, "N", tag="Name", longest_text=5)
    (warning,) = said(call)

    assert (
        "characters that Name can have. C-more cuts off the rest of a longer text without"
        in warning
    )
    # The object shows each text of the tag, so there is nothing to say.
    assert said(partial(call, width=600, height=200)) == ()


def test_only_one_of_the_panel_and_the_writer_warns_about_a_text() -> None:
    call = partial(text_display, "N", tag="Name", longest_text=5)
    (late,) = written_later(call)
    assert "characters that Name can have." in late

    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with panel(PANEL_10IN, tags=TAGS) as hmi, screen(1, "Test"):
            call()
        assert len(found) == 1
        contents = project.ProjectContents(hmi.tags, {1})
        page = replace(hmi.screens[0])
        project._fitted(page, contents)  # noqa: SLF001
    assert len(found) == 1


def test_too_few_digits_in_a_loop_give_one_warning_that_names_each_tag() -> None:
    def fill() -> None:
        for tag in ("Level", "Speed"):
            numeric_display("", tag=tag, digits=2)

    tags = [Tag(name, "Signed_int_16") for name in ("Level", "Speed")]
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with panel(PANEL_7IN, tags=tags), screen(1, "Test"):
            fill()
    (warning,) = found
    assert "numeric_display (Level) and numeric_display (Speed)" in str(warning.message)


def test_too_few_digits_for_the_shown_tag_of_an_entry_name_that_tag() -> None:
    settings = {"use_display_tag": True, "display_tag": "Speed"}
    (warning,) = said(partial(numeric_entry, "Setpoint", tag="Level", digits=2, settings=settings))
    assert "digits that Speed can have." in warning
