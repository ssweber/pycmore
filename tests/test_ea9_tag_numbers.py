"""Check the warnings that a tag is not one number to the operator, or that an object cannot show it.

A Signed_int_16 tag that has 505 shows as 50.5 with `decimals=1`. The tests of `tests/test_simulator_live.py`
show what C-more does with such a number.
"""

from __future__ import annotations

import ast
import inspect
import re
import runpy
import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from enum import StrEnum
from functools import partial
from itertools import permutations
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9 import project
from pycmore.ea9._calls import KINDS
from pycmore.ea9._decimals import PLACES as IN_TAG
from pycmore.ea9._micro_alarms import MicroAlarm, comparisons, problems_of
from pycmore.ea9._object import StyledObject
from pycmore.ea9._schema import Condition, Each, Number
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_10IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    LayoutWarning,
    Panel,
    PanelSize,
    Popup,
    Screen,
    bar,
    gauge,
    numeric_display,
    numeric_entry,
    recipe_button,
    recipe_table_button,
    row,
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
from pycmore.ea9.kinds import CLASSES, NumericDisplay
from pycmore.screens import read_ea9, write_ea9, write_micro, write_script
from pycmore.tags import Tag, TagDataType
from tests.ea9_reports import report

from .ea9_reports import warns, whole_texts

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
        with Panel(size, tags=tags):
            for number, call in enumerate(calls, 1):
                with Screen(number, "Test"):
                    call()

    errors, found = report(fill)
    assert errors == ()
    return tuple(text.partition(": ")[2] for text in found if "Please check what" not in text)


def listed(fill: Callable[[], object]) -> tuple[str, list[str]]:
    """Return the first line of the list of the numbers to check, and its other lines, for a panel with the screen
    that *fill* fills. The lines have ``line N`` in place of their number.
    """
    kept = []

    def panels() -> None:
        with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Test"):
            kept.append(hmi)
            fill()

    errors, found = report(panels)
    assert errors == ()
    printed = [text for text in found if "Please check what" in text]
    whole = [text for text in kept[0].warnings if "Please check what" in text]
    assert len(printed) == len(whole) <= 1
    if not whole:
        return "", []
    first, *lines = re.sub(r"line \d+", "line N", whole[0]).split("\n")
    return first, lines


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


def test_each_number_to_check_has_a_short_line() -> None:
    def fill(count: int) -> None:
        with Panel(PANEL_10IN, tags=TAGS), Screen(1, "Test"):
            ENTRY(visible=when("Level", ">", 505))
            for number in range(1, count):
                trend(tag="Level", limits=(0, 1000 + number))

    for count, kept in ((3, 3), (10, 10), (14, 10)):
        with pytest.warns(LayoutWarning) as caught:
            fill(count)
        (warning,) = caught
        lines = [line.partition(": ")[2] for line in str(warning.message).splitlines()]
        # The kinds have the width of the longest one, so more than two spaces can follow.
        found = [line.removeprefix("check").strip() for line in lines if line.startswith("check")]
        assert len(found) == kept
        assert found[0] == "when('Level', '>', 505) means 50.5"
        assert found[1] == "trend limits=(0, 1001) in the tag 'Level' means 0.0 to 100.1"
        assert ("4 more like these." in str(warning.message)) == (count == 14)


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
    assert printed.startswith("1 place uses")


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
        with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Test"):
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
    with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Test"):
        DISPLAY()
    hmi.save_preview(tmp_path)
    assert "pre-wrap" not in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_the_writer_lists_only_what_the_panel_did_not() -> None:
    def written(known: Any, alarms: Any = ()) -> list[str]:
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            with Panel(PANEL_10IN, tags=known) as hmi, Screen(1, "Main"):
                ENTRY(visible=when("Level", ">", 505))
            del found[:]
            tags = {tag.tag_name: tag for tag in TAGS}
            project.checked(hmi.screens, tags, lambda *_: None, alarms=alarms)
        return whole_texts(found)

    assert written(TAGS) == []
    (warning,) = written(None)
    # No panel is open, so the place has the name of its file.
    assert re.search(r"test_ea9_tag_numbers.py:\d+: when\('Level', '>', 505\) means 50.5", warning)
    alarm = "Alarm 'Hot'", "Level", Condition.GREATER, 900, None
    (warning,) = written(TAGS, [(*alarm, False)])
    assert warning.endswith("Alarm 'Hot': when('Level', '>', 900) means 90.0")
    # An alarm of an old project is not in the list because of a new display.
    assert written(TAGS, [(*alarm, True)]) == []


def test_a_new_alarm_on_the_screens_of_an_old_project_is_in_the_list() -> None:
    tags = {tag.tag_name: tag for tag in TAGS}
    with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Main"):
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
    (warning,) = whole_texts(caught)
    assert warning.endswith("Alarm 'New': when('Word', '>', 60) means 6.0")


def test_the_objects_of_an_old_project_are_not_in_the_list() -> None:
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with Panel(PANEL_10IN) as hmi, Screen(1, "Main"):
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
            Panel(PANEL_10IN, tags=[Tag(name, T.SIGNED_INT_16) for name in names]) as hmi,
            Screen(1, "Main"),
        ):
            for name in names:
                with row():
                    numeric_display("D", tag=name, decimals=1)
                    text("HOT", visible=when(name, ">", 505))
        write_ea9(tmp_path / "old.eap9", hmi)
        path = tmp_path / "new.py"
        write_script(path, read_ea9(tmp_path / "old.eap9"))
    code = path.read_text(encoding="utf-8")
    assert code.count('">", 505)') == 6 and "Decimal" not in code

    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        runpy.run_path(str(path))
    (warning,) = [text for text in whole_texts(found) if "Please check what" in text]
    assert warning.startswith("6 places") and warning.count("505) means 50.5") == 6
    page = (tmp_path / "preview tidy" / "index.html").read_text(encoding="utf-8")
    assert page.count("505) means 50.5") == 6


# A Decimal says what the operator reads


def in_file(call: Fill, tags: Any = TAGS, shows: Fill = lambda: None) -> Any:
    """Return the object that *call* adds. *shows* adds the objects of another screen."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with Panel(PANEL_10IN, tags=tags) as hmi:
            with Screen(1, "Test", title_bar=False):
                call()
            with Screen(2, "Other"):
                shows()
    objects = [each for each in hmi.screens[0].objects if isinstance(each, StyledObject)]
    (obj,) = [each for each in objects if each.added_by and not each.is_label]
    return obj


def errors_of(*calls: Fill, tags: Any = TAGS) -> list[str]:
    """Return the errors of a panel with *calls*, without the file and the line."""

    def fill() -> None:
        with Panel(PANEL_10IN, tags=tags), Screen(1, "Test"):
            for call in calls:
                call()

    return [
        re.sub(r" at \S*test_ea9_tag_numbers.py:\d+( \(.*?\))?", "", each)
        for each in report(fill).errors
    ]


# Each call with a number, and the path of the number in the object.
PLACES: dict[str, tuple[Callable[[Any, str], object], Callable[[Any], object]]] = {
    "visible": (lambda n, tag: text("X", visible=when(tag, ">", n)), lambda o: o.visibility.value),
    "trend": (lambda n, tag: trend(tag=tag, limits=(0, n)), lambda o: o.range.maximum),
    "up_down": (
        lambda n, tag: up_down("U", tag=tag, step=1, limits=(0, n)),
        lambda o: o.range.maximum,
    ),
    "step": (lambda n, tag: up_down("U", tag=tag, step=n), lambda o: o.add_amount),
    "values": (lambda n, tag: recipe_button("R", values={tag: n}), lambda o: o.numbers[0]),
    "recipes": (
        lambda n, tag: recipe_table_button("R", sheet="A", recipes={"Rye": {tag: n}}),
        lambda o: o.recipes.recipes[0][1][0],
    ),
}


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize(
    ("value", "number"),
    [("50.5", 505), ("50.0", 500), ("50", 50), ("0.05", 5), ("5E+1", 50), ("12.34", 1234)],
)
def test_a_decimal_is_the_number_in_the_tag(place: str, value: str, number: int) -> None:
    add, get = PLACES[place]
    places = {"50.5": 1, "50.0": 1, "0.05": 2, "12.34": 2}.get(value, 0)
    # Without this object, the operator reads the number in the tag on the scale of a trend.
    shows = partial(numeric_display, "Shows", tag="Level", decimals=places)
    obj = in_file(lambda: add(Decimal(value), "Level"), shows=shows)
    assert get(obj) == number and type(get(obj)) is int
    # The file has the same as with the number itself.
    assert obj == in_file(lambda: add(number, "Level"))


@pytest.mark.parametrize("place", [each for each in PLACES if each != "visible"])
def test_a_decimal_stays_the_same_number_for_a_floating_point_tag(place: str) -> None:
    add, get = PLACES[place]
    assert get(in_file(lambda: add(Decimal("50.5"), "Flow"))) == 50.5


def test_a_negative_decimal_and_a_tag_object() -> None:
    level = next(tag for tag in TAGS if tag.tag_name == "Level")
    obj = in_file(lambda: text("X", visible=when(level, "<", Decimal("-5.0"))), tags=None)
    assert obj.visibility.value == -50
    obj = in_file(
        lambda: trend(tags=[level], limits=(Decimal("-40.0"), Decimal("0.0"))),
        tags=None,
        shows=partial(numeric_display, "Shows", tag=level, decimals=1),
    )
    assert (obj.range.minimum, obj.range.maximum) == (-400, 0)


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize(
    ("value", "says"),
    [
        (
            50.5,
            'holds whole numbers, -32768 to 32767. Pass a whole number. Or pass what the operator reads, Decimal("50.5").',
        ),
        (
            "50.5",
            'Pass a whole number, without quotes. Or pass what the operator reads, Decimal("50.5").',
        ),
        (
            Decimal(50.1),
            'Write the number in quotes, with only the digits that the operator reads, such as Decimal("50.1").',
        ),
        # The advice is not a number that causes the same error.
        (0.1 + 0.2, 'Or pass what the operator reads, such as Decimal("50.5").'),
        (
            Decimal(str(0.1 + 0.2)),
            "It has 17 digits after the point. Write the number in quotes, with only the digits that the operator "
            'reads, such as Decimal("50.5").',
        ),
        (Decimal("0.00000000001"), 'the digits that the operator reads, such as Decimal("50.5").'),
        (Decimal("NaN"), "Pass a finite number."),
        (Decimal("sNaN"), "Pass a finite number."),
        (Decimal("-Infinity"), "Pass a finite number."),
    ],
)
def test_a_number_that_is_not_clear_gets_one_error(place: str, value: Any, says: str) -> None:
    (error,) = errors_of(lambda: PLACES[place][0](value, "Level"))
    assert error.endswith(says) and "for 'Level'" in error


def test_a_decimal_needs_the_type_of_its_tag() -> None:
    def hot(tag: str) -> Fill:
        return lambda: text("X", visible=when(tag, ">", Decimal("50.5")))

    (error,) = errors_of(hot("Level"), tags=None)
    assert error.endswith(
        "so it cannot tell which number the tag has. Pass the tag to Panel(tags=...)."
    )
    # The error about the name is enough.
    (error,) = errors_of(hot("Levle"))
    assert "There is no tag with that name" in error
    (error,) = errors_of(lambda: recipe_button("R", values={"Name": Decimal("50.5")}))
    assert "a tag of the type Ascii_String" in error


def test_a_point_does_not_move_for_a_discrete_tag() -> None:
    add, get = PLACES["values"]
    for value in ("1", "1.0"):
        assert get(in_file(partial(add, Decimal(value), "Show"))) == 1
    for wrong in (0.5, "0.5", Decimal("0.5")):
        (error,) = errors_of(partial(add, wrong, "Show"))
        assert "Discrete" in error and "what the operator reads" not in error


@pytest.mark.parametrize("value", [Decimal("1E+400"), "9" * 400 + ".5"])
@pytest.mark.parametrize("tags", [TAGS, None])
def test_a_number_that_no_float_holds_is_an_error(value: Any, tags: Any) -> None:
    assert errors_of(lambda: PLACES["values"][0](value, "Level"), tags=tags)


def test_an_error_names_the_recipe() -> None:
    def table(value: Any) -> Fill:
        recipes = {"Rye": {"Level": 5}, "Oat": {"Level": value}}
        return lambda: recipe_table_button("R", sheet="A", recipes=recipes)

    (error,) = errors_of(table(50.5))
    assert "recipes has 50.5 for 'Level' in 'Oat'. The tag is of the type" in error
    (error,) = errors_of(DISPLAY, table(Decimal("50")))
    assert "recipes has Decimal(\"50\") for 'Level' in 'Oat'. The operator reads" in error


def test_a_decimal_for_lines_of_two_kinds_is_an_error() -> None:
    (error,) = errors_of(lambda: trend(tags=["Level", "Flow"], limits=(0, Decimal("50.0"))))
    assert "not the same number in each tag: 500 in 'Level', 50 in 'Flow'" in error
    # The tag with whole numbers does not make this one an error: the scale is for both.
    obj = in_file(lambda: trend(tags=["Level", "Flow"], limits=(-12.5, 87.5)))
    assert (obj.range.minimum, obj.range.maximum) == (-12.5, 87.5)


def test_a_decimal_that_does_not_fit_the_tag_is_an_error() -> None:
    for add, _ in PLACES.values():
        if errors := errors_of(lambda add=add: add(Decimal("5000.0"), "Level")):
            assert "50000" in errors[0]
        else:
            assert add is PLACES["trend"][0]  # A scale can be larger than the numbers of its tag.


@pytest.mark.parametrize("place", PLACES)
def test_a_decimal_must_have_the_decimals_of_the_objects_that_show_its_tag(place: str) -> None:
    def call(value: str) -> Fill:
        return lambda: PLACES[place][0](Decimal(value), "Level")

    assert errors_of(DISPLAY, call("50.0")) == []
    for value, advice in (
        ("50", 'Write Decimal("50.0").'),
        ("50.00", 'Write Decimal("50.0").'),
        ("50.25", "Write a number with 1 digit after the point."),
    ):
        for calls in ((DISPLAY, call(value)), (call(value), DISPLAY)):
            (error,) = errors_of(*calls)
            assert f"has Decimal(\"{value}\") for 'Level'" in error
            assert "The operator reads 'Level' with 1 decimal in numeric_display \"Shows\"" in error
            assert error.endswith(advice)
    two = partial(numeric_display, "Two", tag="Level", decimals=2)
    assert errors_of(DISPLAY, two, call("50.0")) == errors_of(DISPLAY, two, call("50.00")) == []
    (error,) = errors_of(DISPLAY, two, call("50"))
    assert error.endswith('Write Decimal("50.0") or Decimal("50.00").')


def test_a_decimal_is_not_in_the_list_and_gets_no_warning() -> None:
    def fill() -> None:
        ENTRY()
        text("X", visible=when("Level", ">", Decimal("5.0")))
        up_down("U", tag="Level", step=Decimal("0.5"), limits=(0, Decimal("90.0")))
        recipe_button("R", values={"Level": Decimal("3.0"), "Speed": 7})
        text("Y", visible=when("Level", ">", 700))

    printed, lines = listed(fill)
    assert [line for line in lines if line.startswith("  ")] == [
        "  line N: when('Level', '>', 700) means 70.0"
    ]
    assert printed.endswith('write what the operator reads, such as Decimal("50.5"):')
    # As a number in the tag, 8 is very likely wrong.
    raw, meant = (partial(text, "X", visible=when("Level", ">", n)) for n in (80, Decimal("8.0")))
    assert len(said(ENTRY, raw)) == 1 and said(ENTRY, meant) == ()


def test_limits_that_the_operator_reads_accept_a_decimal() -> None:
    limits: Any = (0, Decimal("99.5"))
    one = in_file(partial(ENTRY, limits=limits))
    assert one == in_file(partial(ENTRY, limits=(0, 99.5))) and type(one.range.maximum) is float


def test_an_alarm_accepts_a_decimal() -> None:
    tags = {tag.tag_name: tag for tag in TAGS}

    def compared(value: Any) -> tuple[Any, list[str]]:
        alarm = MicroAlarm("Hot", when("Word", ">", value))
        return next((each[1][:3] for each in comparisons([alarm], tags)), None), [
            *problems_of(alarm, tags)
        ]

    assert compared(Decimal("90.0")) == compared(900) == (("Word", Condition.GREATER, 900), [])
    assert compared(50.5)[1][0].endswith('Decimal("50.5").')
    assert compared("50.5")[1][0].endswith('Decimal("50.5").')
    assert compared(Decimal(50.1))[1][0].endswith('such as Decimal("50.1").')
    with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Main"):
        numeric_display("W", tag="Word", decimals=1)
    for value, fits in (("90.0", True), ("90", False)):
        found = [
            ("Alarm 'Hot'", *each)
            for _, each in comparisons([MicroAlarm("Hot", when("Word", ">", Decimal(value)))], tags)
        ]
        if fits:
            assert project.checked(hmi.screens, tags, lambda *_: None, alarms=found)
        else:
            with pytest.raises(
                ValueError, match=r"Alarm 'Hot': condition has Decimal.*Write Decimal\(\"90.0\"\)"
            ):
                project.checked(hmi.screens, tags, lambda *_: None, alarms=found)


def test_the_values_of_a_preview_accept_a_decimal(tmp_path: Path) -> None:
    with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Main"):
        DISPLAY()
    (one, _), (two, _) = (
        hmi.save_preview(tmp_path / str(n), values={"Level": value})[:1] * 2
        for n, value in enumerate((Decimal("50.5"), 505))
    )
    assert one.read_bytes() == two.read_bytes()
    with pytest.raises(ValueError, match=r'on screen 1\. Write Decimal\("50.0"\)'):
        hmi.save_preview(tmp_path / "c", values={"Level": Decimal("50")})
    # A number with more digits than the usual precision of `decimal`.
    with pytest.raises(ValueError, match=r'Write Decimal\("10{40}\.0"\)'):
        hmi.save_preview(tmp_path / "c", values={"Level": Decimal("1E+40")})


def test_the_same_check_finds_each_argument_that_takes_a_decimal() -> None:
    """A number of a type that is not in `PLACES` of `_decimals.py` would refuse a `Decimal`."""
    paths = {path for each in IN_TAG.values() for path in each}
    for cls in CLASSES.values():
        if not hasattr(cls, "POINT"):
            assert set(cls.IN_TAG) <= paths, cls


# What each argument of `PLACES` in `_decimals.py` can have at each of its places, and the code of that place in the
# list if the number is 50. A `Decimal` that is the lowest or the highest number has another number beside it.
SPOTS: dict[str, dict[str, tuple[Callable[[Any], Any], str]]] = {
    "limits": {
        "lowest": (lambda n: (n, 800), "limits=(50, 800)"),
        "highest": (lambda n: (0, n), "limits=(0, 50)"),
    },
    "step": {"": (lambda n: n, "step=50")},
    "values": {"": (lambda n: {"Level": n}, "'Level': 50 in values")},
    "recipes": {
        "Rye": (lambda n: {"Rye": {"Level": n}}, "'Level': 50 in recipes['Rye']"),
        "Oat": (lambda n: {"Oat": {"Level": n}}, "'Level': 50 in recipes['Oat']"),
    },
    "visible": {"": (lambda n: when("Level", ">", n), "when('Level', '>', 50)")},
}
# What each function needs besides.
NEEDS: dict[str, dict[str, Any]] = {
    "trend": {"tag": "Level", "limits": (0, 800)},
    "up_down": {"label": "U", "tag": "Level", "step": 1},
    "recipe_button": {"text": "R", "values": {"Level": 0}},
    "recipe_table_button": {
        "text": "T",
        "sheet": "A",
        "recipes": {"Rye": {"Level": 0}, "Oat": {"Level": 0}},
    },
}


def spots_of(function: str) -> list[tuple[str, str]]:
    parameters = [*inspect.signature(KINDS[function].function).parameters, "visible"]
    return [(name, spot) for name in IN_TAG if name in parameters for spot in SPOTS[name]]


def pairs() -> list[Any]:
    """Return each two places that one call can have."""
    return [
        pytest.param(function, one, two, id=f"{function}-{' '.join(one)}-{' '.join(two)}")
        for function in NEEDS
        for one, two in permutations(spots_of(function), 2)
        if {one, two} != {("limits", "lowest"), ("limits", "highest")}  # They cannot be equal.
    ]


def test_the_pairs_have_every_place_that_accepts_a_decimal() -> None:
    assert SPOTS.keys() == IN_TAG.keys()
    for name, kind in KINDS.items():
        own = set(inspect.signature(kind.function).parameters) & set(IN_TAG)
        assert bool(own and not hasattr(kind.cls, "POINT")) == (name in NEEDS), name


@pytest.mark.parametrize(("function", "meant", "plain"), pairs())
def test_a_decimal_says_nothing_about_an_equal_number_in_another_place(
    function: str, meant: tuple[str, str], plain: tuple[str, str]
) -> None:
    """The plain 50 is in the list, or has a warning of its own, as if the `Decimal` were not there."""
    options = dict(NEEDS[function])
    for (name, spot), number in ((meant, Decimal("5.0")), (plain, 50)):
        value = SPOTS[name][spot][0](number)
        options[name] = options[name] | value if name == "recipes" else value

    def fill() -> None:
        DISPLAY()
        KINDS[function].function(**options)

    lines = "\n".join(listed(fill)[1])
    assert SPOTS[plain[0]][plain[1]][1] in lines or "uses 50 as a number" in "".join(said(fill))
    assert SPOTS[meant[0]][meant[1]][1] not in lines


def test_a_decimal_says_nothing_about_the_other_end_of_a_range() -> None:
    five, ninety = Decimal("5.0"), Decimal("90.0")
    for limits, code in (
        ((five, 900), 'limits=(Decimal("5.0"), 900) means 5.0 to 90.0'),
        ((50, ninety), 'limits=(50, Decimal("90.0")) means 5.0 to 90.0'),
    ):

        def fill(limits: Any = limits) -> None:
            DISPLAY()
            trend(tag="Level", limits=limits)

        assert listed(fill)[1][1:] == [f"  line N: trend {code}"]
    # 100 is very likely 100.0, and the advice does not change the 5.0.
    (warning,) = said(ENTRY, partial(trend, tag="Level", limits=(five, 100)))
    assert "If you mean 5.0 to 100.0, pass 50 to 1000." in warning


def test_a_decimal_says_nothing_about_a_number_in_settings() -> None:
    focus = {
        "object_style": "no_keypad",
        "focus.enabled": True,
        "focus.tag": "Level",
        "focus.condition": "greater",
        "focus.value": 50,
    }

    def fill() -> None:
        DISPLAY()
        numeric_entry("E", tag="Speed", settings=focus, visible=when("Level", "<", Decimal("5.0")))

    assert listed(fill)[1][1:] == ["  line N: focus.value=50 means 5.0"]


@pytest.mark.parametrize(
    "call",
    [
        partial(
            up_down,
            "U",
            tag="Level",
            step=Decimal("1.0"),
            limits=(0, 100),
            visible=when("Level", "<", Decimal("10.0")),
        ),
        partial(trend, tag="Level", limits=(0, 100), visible=when("Level", "<", Decimal("10.0"))),
    ],
)
def test_a_decimal_does_not_end_the_warning_about_another_number(call: Fill) -> None:
    (warning,) = said(ENTRY, call)
    assert "uses 0 to 100 as numbers in the tag 'Level'" in warning


# What another screen shows for the tag, and the digits after the point of the `Decimal` that the operator reads there.
SHOWN: dict[str, tuple[list[Fill], tuple[int, ...]]] = {
    "nothing": ([], (0, 1, 2)),
    "0 decimals": ([partial(numeric_display, "D", tag="Level")], (0,)),
    "1 decimal": ([DISPLAY], (1,)),
    "2 decimals": ([partial(numeric_display, "D", tag="Level", decimals=2)], (2,)),
    "0 or 2 decimals": (
        [
            partial(numeric_display, "D", tag="Level"),
            partial(numeric_display, "E", tag="Level", decimals=2),
        ],
        (0, 2),
    ),
    "scaled": ([partial(numeric_display, "D", tag="Level", settings=SCALED)], ()),
    "scaled with 1 decimal": (
        [partial(numeric_display, "D", tag="Level", decimals=1, settings=SCALED)],
        (),
    ),
    "point from a tag": (
        [partial(numeric_display, "D", tag="Level", settings=by_tag("Point"))],
        (),
    ),
    "1 decimal and a point from a tag": (
        [DISPLAY, partial(numeric_display, "D", tag="Level", settings=by_tag("Point"))],
        (1,),
    ),
    "1 decimal and scaled": (
        [DISPLAY, partial(numeric_display, "D", tag="Level", settings=SCALED)],
        (1,),
    ),
    "a gauge": ([partial(gauge, "G", tag="Level", limits=(0, 1000))], (0,)),
    "a trend": ([partial(trend, tag="Level", limits=(0, 1000))], (0,)),
    "a trend and 1 decimal": ([partial(trend, tag="Level", limits=(0, 1000)), DISPLAY], (1,)),
    "only buttons": ([partial(up_down, "U", tag="Level", step=1)], (0, 1, 2)),
}
WRITTEN = {0: "50", 1: "50.0", 2: "50.00"}


@pytest.mark.parametrize("shown", SHOWN)
@pytest.mark.parametrize("place", [*PLACES, "preview", "alarm"])
def test_a_decimal_matches_an_object_that_shows_its_tag(
    place: str, shown: str, tmp_path: Path
) -> None:
    calls, fits = SHOWN[shown]
    if place == "trend" and shown in ("nothing", "only buttons"):
        fits = (0,)  # The scale of the trend shows the number in the tag.

    def errors(value: Decimal, first: bool) -> list[str]:
        """Return the errors. If *first*, the place is before the objects that show the tag."""
        if place in PLACES:
            call = partial(PLACES[place][0], value, "Level")
            return errors_of(*([call, *calls] if first else [*calls, call]))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Test"):
                text_display("T", tag="Level", states={50: "A"})
                for call in calls:
                    call()
            tags = {tag.tag_name: tag for tag in TAGS}
            _, (_, condition, number, meant, old) = next(
                comparisons([MicroAlarm("Hot", when("Word", ">", value))], tags)
            )
            assert meant is not None
            alarm = "Alarm", "Level", condition, number, meant._replace(tag="Level"), old
            try:
                if place == "preview":
                    hmi.save_preview(tmp_path, values={"Level": value})
                else:
                    project.checked(hmi.screens, tags, lambda *_: None, alarms=[alarm])
            except ValueError as error:
                return str(error).splitlines()
        return []

    for digits, value in WRITTEN.items():
        for first in (False, True):
            found = errors(Decimal(value), first)
            assert len(found) == (digits not in fits), (value, found)
            if not found:
                continue
            assert f"has Decimal('{value}') for" in found[0] or f'has Decimal("{value}") for' in found[0]  # fmt: skip
            if fits:
                advice = " or ".join(f'Decimal("{WRITTEN[each]}")' for each in fits)
                assert f" Write {advice}." in found[0]
            else:
                assert found[0].endswith(" Write the number in the tag, without Decimal().")


def test_only_a_scaled_object_contradicts_a_decimal_for_a_floating_point_tag(
    tmp_path: Path,
) -> None:
    show = partial(numeric_display, "D", tag="Flow")
    scaled = partial(show, settings=SCALED)
    for place in (each for each in PLACES if each not in ("visible", "trend")):
        for value in ("50", "50.25"):
            call = partial(PLACES[place][0], Decimal(value), "Flow")
            for shows in ([show], [partial(show, decimals=1)], [show, scaled], [scaled, show], []):
                assert errors_of(*shows, call) == []
            (error,) = errors_of(scaled, call)
            assert "scales the number. Write the number in the tag, without Decimal()." in error
    with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Main"):
        scaled()
    with pytest.raises(ValueError, match="scales the number"):
        hmi.save_preview(tmp_path, values={"Flow": Decimal("50.5")})


@pytest.mark.parametrize("shows", [SCALED, by_tag("Point")])
def test_zero_is_the_same_number_unless_an_object_scales_it(shows: dict[str, Any]) -> None:
    show = partial(numeric_display, "D", tag="Level", settings=shows)
    found = errors_of(show, partial(text, "X", visible=when("Level", ">", Decimal("0.0"))))
    assert len(found) == (shows is SCALED)


def test_lines_with_different_decimals_need_a_trend_each() -> None:
    two = partial(numeric_display, "Two", tag="Speed", decimals=2)

    def both(value: str) -> Fill:
        return lambda: trend(tags=["Level", "Speed"], limits=(0, Decimal(value)))

    for value in ("100", "100.0", "100.00"):
        (error,) = errors_of(DISPLAY, two, both(value))
        assert (
            f"limits has Decimal(\"{value}\") for 'Level' and 'Speed'. The operator reads" in error
        )
        assert "'Level' with 1 decimal in" in error and "'Speed' with 2 decimals in" in error
        assert error.endswith(" Make a trend for each tag.")
    # If no object but the trend shows a tag, the other tag decides.
    assert errors_of(DISPLAY, both("100.0")) == []
    (error,) = errors_of(DISPLAY, both("100"))
    assert error.endswith('Write Decimal("100.0").')
    one = partial(numeric_display, "One", tag="Speed", decimals=1)
    assert errors_of(DISPLAY, two, one, both("100.0")) == []
    # The advice fits both tags.
    (error,) = errors_of(DISPLAY, two, one, both("100.00"))
    assert error.endswith('Write Decimal("100.0").')


@pytest.mark.parametrize("number", [-5.5, Decimal("-5.5")])
def test_an_error_quotes_what_the_author_wrote(number: Any) -> None:
    last = errors_of(partial(trend, tag="Level", limits=(0, number)))[-1]
    assert f"limits is (0, {number!r})" in last
    last = errors_of(partial(up_down, "U", tag="Level", step=number))[-1]
    assert f"step is {number!r}. Pass a number above 0." in last


def test_a_message_about_a_step_does_not_mix_two_numbers() -> None:
    limits = (0, Decimal("1.0"))
    (error,) = errors_of(partial(up_down, "U", tag="Level", step=Decimal("1.5"), limits=limits))
    assert error.endswith(
        "step is Decimal('1.5'). It is larger than the distance between limits, (0, Decimal('1.0')). "
        "In the tag, step is 15 and limits is (0, 10)."
    )
    (error,) = errors_of(partial(up_down, "U", tag="Level", step=15, limits=(0, 10)))
    assert error.endswith("distance between limits, (0, 10).")


def test_a_display_without_decimals_can_lack_them() -> None:
    call = partial(text, "X", visible=when("Level", ">", Decimal("50.5")))
    (error,) = errors_of(partial(numeric_display, "D", tag="Level"), call)
    assert " Or pass decimals=1 to that numeric_display. If you mean 505 in the tag" in error
    assert errors_of(partial(numeric_display, "D", tag="Level", decimals=1), call) == []
    for scale in (gauge, trend):
        label = {} if scale is trend else {"label": "S"}
        (error,) = errors_of(partial(scale, tag="Level", limits=(0, 1000), **label), call)
        assert "decimals=" not in error


def test_the_name_of_a_recipe_can_be_an_enum() -> None:
    class Row(StrEnum):
        OAT = "Oat"
        RYE = "Rye"

    def fill() -> None:
        DISPLAY()
        rows: Any = {Row.OAT: {"Level": 50}, Row.RYE: {"Level": Decimal("7.0")}}
        recipe_table_button("T", sheet="B", recipes=rows)

    lines = "\n".join(listed(fill)[1])
    assert "'Level': 50 in recipes['Oat'] means 5.0" in lines and "Rye" not in lines


# One button copies the number of a tag to another tag, and the operator reads that one


def copies(*pairs: tuple[str, str]) -> list[Fill]:
    """Return a button for each pair, the tag that it reads and the tag that it writes."""
    return [partial(recipe_button, "Load", values_from={to: source}) for source, to in pairs]


# The numbers go from Level to Speed, which an object shows with 1 decimal.
COPIES: dict[str, list[Fill]] = {
    "once": copies(("Level", "Speed")),
    "twice": copies(("Level", "Other"), ("Other", "Speed")),
    "a circle": copies(("Level", "Other"), ("Other", "Speed"), ("Speed", "Level")),
}
FAR = partial(numeric_display, "Far", tag="Speed", decimals=1)
COPY_TAGS = [Tag(name, T.UNSIGNED_INT_16) for name in ("Level", "Speed", "Other")]


@pytest.mark.parametrize("way", COPIES)
@pytest.mark.parametrize("place", [*PLACES, "preview", "alarm"])
def test_a_number_that_a_button_copies_is_read_as_the_other_tag(
    place: str, way: str, tmp_path: Path
) -> None:
    def result(value: Any) -> str:
        """Return the errors, or the warnings if there is none."""
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            try:
                with Panel(PANEL_10IN, tags=COPY_TAGS) as hmi:
                    with Screen(1, "Test"):
                        if place in PLACES:
                            PLACES[place][0](value, "Level")
                    with Screen(2, "Copies"):
                        for call in COPIES[way]:
                            call()
                    with Screen(3, "Far"):
                        FAR()
                if place == "preview":
                    hmi.save_preview(tmp_path, values={"Level": value})
                tags = {tag.tag_name: tag for tag in COPY_TAGS}
                hot = [MicroAlarm("Hot", when("Level", ">", value))] if place == "alarm" else []
                alarms = [(call, *each) for call, each in comparisons(hot, tags)]
                project.checked(hmi.screens[:1], tags, lambda *_: None, alarms=alarms)
            except ValueError as error:
                return str(error)
        return "\n".join(whole_texts(found))

    right = result(Decimal("50.0"))
    if place == "up_down":  # Its step is 1, and that is a number to check.
        assert right.startswith("1 place uses the number in a tag")
        assert re.findall(r"^  line \d+: (.*)$", right, re.MULTILINE) == [
            "up_down step=1 means 0.1"
        ]
    else:
        assert right == ""
    for wrong in ("50", "50.00"):
        error = result(Decimal(wrong))
        assert (
            "The number of 'Level' goes to 'Speed'. The operator reads 'Level' with 1 decimal"
            in error
        )
        assert 'Write Decimal("50.0").' in error
    if place != "preview":  # The picture shows what the number means.
        assert "50" in (warning := result(50)) and "means " in warning and "5.0" in warning


def test_the_list_says_where_the_number_goes() -> None:
    def fill() -> None:
        FAR()
        recipe_button("Set", values={"Level": 50})
        recipe_button("Load", values_from={"Speed": "Level"})

    assert "Level (its number goes to 'Speed') shows with 1 decimal:" in listed(fill)[1]


def test_objects_of_several_copies_with_different_decimals() -> None:
    """One of the objects must match, as for several objects of one tag."""
    two = partial(numeric_display, "Two", tag="Word", decimals=2)
    ways = copies(("Level", "Speed"), ("Level", "Word"))
    tags = [Tag(name, T.UNSIGNED_INT_16) for name in ("Level", "Speed", "Word")]
    for value, fits in (("50", False), ("50.0", True), ("50.00", True)):
        call = partial(recipe_button, "Set", values={"Level": Decimal(value)})
        assert (errors_of(FAR, two, *ways, call, tags=tags) == []) == fits
    # Speed and Word get the same number, but nothing copies the number of Speed to Word.
    call = partial(recipe_button, "Set", values={"Speed": Decimal("50.00")})
    (error,) = errors_of(FAR, two, *ways, call, tags=tags)
    assert "2 decimals" not in error


def test_a_step_is_added_to_the_number_of_another_tag() -> None:
    def errors(value: Any) -> list[str]:
        call = partial(up_down, "U", tag="Other", step=value, settings={"read_tag": "Speed"})
        return errors_of(FAR, call, tags=COPY_TAGS)

    assert errors(Decimal("0.5")) == []
    (error,) = errors(Decimal("5"))
    assert "The number of 'Other' comes from 'Speed'." in error and 'Write Decimal("5.0")' in error

    def fill() -> None:
        numeric_display("Far", tag="Level", decimals=1)
        up_down("U", tag="Speed", step=5, settings={"read_tag": "Level"})

    start, lines = listed(fill)
    assert "Speed (its number comes from 'Level') shows with 1 decimal:" in lines
    assert any("step=5 means 0.5" in line for line in lines)


# A writer that gets only some of the screens


@pytest.mark.parametrize("raw", [False, True])
def test_the_writer_reads_a_tag_as_the_whole_panel(raw: bool) -> None:
    """Another screen shows the tag with 1 decimal. With *raw*, the first screen shows it without."""
    tags = {tag.tag_name: tag for tag in TAGS}

    def written(value: Any, known: Any = TAGS) -> list[str]:
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            with Panel(PANEL_10IN, tags=known) as hmi:
                with Screen(1, "One"):
                    trend(tag="Level", limits=(0, value))
                    if raw:
                        numeric_display("Raw", tag="Level")
                with Screen(2, "Two"):
                    DISPLAY()
            del found[:]
            project.checked(hmi.screens[:1], tags, lambda *_: None)
        return whole_texts(found)

    assert written(Decimal("100.0")) == written(1000) == []
    # The panel did not know the type of the tag, and the writer does.
    (warning,) = [each for each in written(1000, None) if "Please check what" in each]
    ways = "0 to 1000 with 0 decimals or 0.0 to 100.0 with 1 decimal"
    assert (ways if raw else "means 0.0 to 100.0") in warning


@pytest.mark.skipif(sys.platform != "win32", reason="The writers need Windows for tags")
@pytest.mark.parametrize("micro", [False, True])
def test_a_file_can_have_some_of_the_screens(micro: bool, tmp_path: Path) -> None:
    with Panel(PANEL_EA3_6IN if micro else PANEL_10IN, tags=COPY_TAGS) as hmi:
        with Screen(1, "One"):
            trend(tag="Level", limits=(0, Decimal("100.0")))
        with Screen(2, "Two"):
            recipe_button("Load", values_from={"Speed": "Level"})
        with Screen(3, "Three"):
            FAR()
    if not micro:
        write_ea9(tmp_path / "some.eap9", hmi.screens[:1], tags=COPY_TAGS)
        return

    def write(value: Any) -> None:
        alarm = MicroAlarm("Hot", when("Level", ">", value))
        write_micro(tmp_path / "some.mgp", hmi.screens[:1], tags=COPY_TAGS, alarms=[alarm])

    write(Decimal("50.0"))
    with pytest.raises(ValueError, match=r"goes to 'Speed'.* Write Decimal\(\"50.0\"\)"):
        write(Decimal("50"))
    with warns("means 5.0"):
        write(50)


def test_the_advice_for_the_screens_of_two_panels_works() -> None:
    tags = {tag.tag_name: tag for tag in TAGS}

    def written(value: Any) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Panel(PANEL_10IN, tags=TAGS) as one, Screen(1, "One"):
                trend(tag="Level", limits=(0, value))
            with Panel(PANEL_10IN, tags=TAGS) as two, Screen(2, "Two"):
                DISPLAY()
            project.checked((*one.screens, *two.screens), tags, lambda *_: None)

    # The first panel would refuse Decimal("100.0"), so the error does not say to write it.
    with pytest.raises(
        ValueError, match="do not all come from one Panel.* write the number in the tag"
    ) as caught:
        written(Decimal("100"))
    assert "Write Decimal" not in str(caught.value)
    written(1000)


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
def test_the_advice_beside_an_old_project_works(tmp_path: Path) -> None:
    with Panel(PANEL_10IN, tags=TAGS) as first, Screen(1, "Old"):
        DISPLAY()
    write_ea9(tmp_path / "old.eap9", first)
    old = read_ea9(tmp_path / "old.eap9")

    def written(value: Any) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(10, "New"):
                trend(tag="Level", limits=(0, value))
            write_ea9(tmp_path / "both.eap9", (*old.screens, *hmi.screens), tags=TAGS)

    with pytest.raises(ValueError, match="do not all come from one Panel") as caught:
        written(Decimal("100"))
    assert "Write Decimal" not in str(caught.value)
    written(1000)


@pytest.mark.parametrize("decimals", [None, 2])
def test_the_writer_uses_the_display_as_it_is(tmp_path: Path, decimals: int | None) -> None:
    def changed(value: Any) -> ea9_objects.Screen:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "One", title_bar=False):
                DISPLAY()
                text("Hot", visible=when("Level", ">", value))
        (one,) = hmi.screens
        objects = [
            replace(each, fractional_digits=decimals) if isinstance(each, NumericDisplay) else each
            for each in one.objects
        ]
        return replace(one, objects=tuple(objects))

    with pytest.raises(ValueError, match=f"with {decimals or 0} decimals"):
        write_ea9(tmp_path / "one.eap9", [changed(Decimal("50.0"))], tags=TAGS)


@pytest.mark.parametrize("label", ["", "State"])
@pytest.mark.parametrize("size", [PANEL_10IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_the_list_has_the_condition_of_a_text_display_and_no_number_of_its_states(
    size: Any, label: str
) -> None:
    states = {60: "One", 250: "Two"}

    def means(**options: Any) -> list[str]:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Panel(size, tags=TAGS) as hmi, Screen(1, "One", title_bar=False):
                DISPLAY()
                text_display(label, tag="Level", states=states, **options)
        return re.findall(r"means \S+", "\n".join(hmi.warnings))

    assert means() == []
    assert means(visible=when("Level", ">", 55)) == ["means 5.5"]
    assert means(visible=when("Level", ">", Decimal("5.5"))) == []
    with pytest.raises(ValueError, match=r'Write Decimal\("5.0"\)'):
        means(visible=when("Level", ">", Decimal("5")))


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
def test_the_warning_about_many_alarms_names_no_page(tmp_path: Path) -> None:
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(1, "One"):
        numeric_display("Shows", tag="Word", decimals=1)
    alarms = [MicroAlarm(f"Hot {n}", when("Word", ">", 500 + n)) for n in range(5)]
    with warns("Please check what") as found:
        write_micro(tmp_path / "one.mgp", hmi, TAGS, alarms=alarms)
    (told,) = [str(each.message) for each in found]
    assert told.count("check  Alarm 'Hot") == 5 and "index.html" not in told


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
        with Panel(PANEL_10IN, tags=TAGS):
            with Screen(1, "One"):
                ENTRY()
                header()
            with Screen(2, "Two"):
                header()
            with Screen(3, "Three"):
                header()

    found = report(three_screens)
    assert found.errors == ()
    (warning,) = found.warnings
    assert warning.endswith("The same line of code does this on 3 screens.")

    def one_screen() -> None:
        with Panel(PANEL_10IN, tags=TAGS), Screen(1, "One"):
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
        with Panel(PANEL_10IN, tags=TAGS):
            with Screen(1, "Main"):
                ENTRY()
                screen_button("Open", to="Window")
            with Popup(2, "Window", tag="Show"):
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
            with Panel(PANEL_10IN, tags=known) as hmi, Screen(1, "Main"):
                ENTRY()
                numeric_display("D", tag="Level")
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            tags = {tag.tag_name: tag for tag in TAGS}
            project.checked(hmi.screens, tags, lambda *_: None)
        return len(hmi.warnings), whole_texts(found)

    assert written(TAGS) == (1, [])
    count, (warning,) = written(None)
    assert count == 0 and "505 here and as 50.5 there" in warning


def test_the_writer_does_not_repeat_the_warning_of_a_panel() -> None:
    """The writer compares the objects of two panels, so another object can be the first."""
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with Panel(PANEL_10IN, tags=TAGS) as one, Screen(1, "One"):
            ENTRY()
        with Panel(PANEL_10IN, tags=TAGS) as two:
            with Screen(3, "Three"):
                numeric_entry("Two places", tag="Level", limits=(0, 100), decimals=2)
            with Screen(4, "Four"):
                numeric_display("Raw", tag="Level")
        (raw,) = whole_texts(found)
        assert raw.startswith('numeric_display "Raw"')
        tags = {tag.tag_name: tag for tag in TAGS}
        project.checked((*one.screens, *two.screens), tags, lambda *_: None)

    (_, warning) = whole_texts(found)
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
        with Panel(PANEL_10IN, tags=TAGS), Screen(1, "Test"):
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
        with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Test"):
            numeric_display("N", tag="Level", digits=5, **options)
        return hmi.screens[0].objects

    assert written() == written(limits=(0, 99999))


def written_later(call: Fill) -> tuple[str, ...]:
    """Return what a writer warns about if the panel has no tags. The panel must not warn."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with Panel(PANEL_10IN) as hmi, Screen(1, "Test"):
            call()
    contents = project.ProjectContents({tag.tag_name: tag for tag in TAGS}, {1})
    return tuple(each.text for each in project._object_warnings(hmi.screens[0], contents))  # noqa: SLF001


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
            with Panel(PANEL_10IN, tags=TAGS), Screen(1, "Test"):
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
            with Panel(PANEL_10IN, tags=tags), Screen(1, "Test"):
                numeric_entry("N", tag=tag, **options, **more)

        return report(fill)

    assert answer(settings=in_settings) == answer(limits=limits)


def test_digits_and_range_in_settings_are_compared() -> None:
    def fill() -> None:
        with Panel(PANEL_10IN, tags=TAGS), Screen(1, "Test"):
            numeric_entry("N", tag="Word", settings=RANGE | {"total_digits": 3})

    (problem,) = report(fill).errors
    assert problem.endswith("digits is 3. The limits need 4 digits.")


def test_a_step_is_compared_with_a_range_in_settings() -> None:
    def fill() -> None:
        with Panel(PANEL_10IN, tags=TAGS), Screen(1, "Test"):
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
        with Panel(PANEL_10IN, tags=TAGS) as hmi, Screen(1, "Test"):
            call()
        assert len(found) == 1
        contents = project.ProjectContents(hmi.tags, {1})
        page = replace(hmi.screens[0])
        assert not list(project._object_warnings(page, contents))  # noqa: SLF001


def test_too_few_digits_in_a_loop_give_one_table_that_names_each_tag() -> None:
    def fill() -> None:
        for tag in ("Level", "Speed"):
            numeric_display("", tag=tag, digits=2)

    tags = [Tag(name, "Signed_int_16") for name in ("Level", "Speed")]
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with Panel(PANEL_7IN, tags=tags), Screen(1, "Test"):
            fill()
    (text,) = whole_texts(found)
    assert re.findall(r"  numeric_display \((\w+)\)  -99 to 99", text) == ["Level", "Speed"]


def test_a_micro_warns_that_it_cuts_the_first_digits_of_a_large_float() -> None:
    """In the simulator of an EA3-T4CL, 12345.678 with 3 decimals showed as 2345.678."""
    call = partial(numeric_display, "", tag="Flow", decimals=3)
    (warning,) = said(call, size=PANEL_EA3_4IN)
    assert (
        "Above 9999.999 or below -9999.999, the operator does not see the first digits." in warning
    )
    # With fewer decimals, only a number above 99999.99 loses a digit. `docs/limits.md` says so.
    for places in (1, 2):
        assert said(partial(call, decimals=places), size=PANEL_EA3_4IN) == ()
    # A CM5 shows such a number with an exponent, and without decimals the number is whole.
    assert said(call) == ()
    assert said(partial(numeric_display, "", tag="Flow"), size=PANEL_EA3_4IN) == ()
    # The limits say that no longer number comes.
    limits = (0, 5000)
    assert said(partial(call, limits=limits), size=PANEL_EA3_4IN) == ()


def test_too_few_digits_for_the_shown_tag_of_an_entry_name_that_tag() -> None:
    settings = {"use_display_tag": True, "display_tag": "Speed"}
    (warning,) = said(partial(numeric_entry, "Setpoint", tag="Level", digits=2, settings=settings))
    assert "digits that Speed can have." in warning
