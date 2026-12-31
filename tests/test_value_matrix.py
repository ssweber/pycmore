"""Test that `value_matrix` has every tag that an object shows, compares or writes.

These tests need no simulator. `tests/test_simulator_values_live.py` runs the screens.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from fractions import Fraction
from functools import cache
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from pycmore.ea9._object import StyledObject, get_field  # noqa: E402
from pycmore.ea9._schema import Each, TagRef  # noqa: E402

from . import value_matrix as vm  # noqa: E402
from . import value_parts as parts  # noqa: E402

LIVE, MICRO = "test_simulator_live.py", "test_simulator_micro_"
NUMBERS = "test_simulator_numbers_live.py"

Paths = dict[tuple[str, str], tuple[str, str]]

ELSEWHERE: Paths = {
    # Discrete tags.
    ("PushButton", "tag"): (LIVE, "test_the_action_of_a_button_changes_its_tag"),
    ("BitmapButton", "tag"): (LIVE, "test_a_picture_button_shows_its_other_picture_during_a_press"),
    ("BitmapButton", "lamp"): (LIVE, "test_a_picture_button_with_a_lamp_shows_only_that_bit"),
    ("IndicatorButton", "tag"): (
        LIVE,
        "test_a_button_with_a_lamp_writes_one_bit_and_shows_another",
    ),
    ("IndicatorButton", "lamp"): (
        LIVE,
        "test_a_button_with_a_lamp_writes_one_bit_and_shows_another",
    ),
    ("IndicatorLight", "tag"): (LIVE, "test_the_action_of_a_button_changes_its_tag"),
    ("Switch", "tag"): (LIVE, "test_a_switch_points_at_its_state"),
    ("TriStateSwitch", "tags"): (LIVE, "test_a_selector_with_off_turns_both_tags_off"),
    ("RadioButton", "tags"): (LIVE, "test_a_selector_with_tags_turns_one_on_and_the_others_off"),
    ("ValveIndicator", "opened"): (LIVE, "test_a_valve_shows_each_state_of_its_two_switches"),
    ("ValveIndicator", "closed"): (LIVE, "test_a_valve_shows_each_state_of_its_two_switches"),
    ("DynamicBitmap", "tag"): (
        f"{MICRO}pictures_live.py",
        "test_a_press_changes_the_pictures_of_the_bit",
    ),
    ("GraphicIndicatorLight", "tag"): (
        f"{MICRO}drawings_live.py",
        "test_on_shows_the_first_drawing_and_off_the_second",
    ),
    ("LineTrendGraph", "record_tag"): (
        LIVE,
        "test_a_trend_with_a_record_tag_records_only_while_the_tag_is_on",
    ),
    ("LineTrendGraph", "trigger_tag"): (
        LIVE,
        "test_a_trigger_tag_adds_a_point_only_when_it_turns_on",
    ),
    ("LineTrendGraph", "clear_tag"): (
        LIVE,
        "test_a_trend_with_a_record_tag_records_only_while_the_tag_is_on",
    ),
    ("ShowPopupWindow", "tag"): (LIVE, "test_the_window_that_opened_last_is_on_top"),
    # Texts.
    ("DynamicText", "tag"): (LIVE, "test_an_operator_types_a_text"),
    ("TextEntry", "tag"): (LIVE, "test_an_operator_types_a_text"),
    ("Recipe", "tags"): (LIVE, "test_a_recipe_button_writes_each_type_of_value"),
    # `write_ea9` cannot write the messages, so this needs a C-more Micro.
    ("LookupText", "tag"): (
        f"{MICRO}words_live.py",
        "test_each_type_of_whole_number_chooses_the_message",
    ),
}
"""The tests of the tags that no screen of `value_parts` has."""

ONLY_SOME_TYPES: Paths = {
    ("LineTrendGraph", "tags"): (NUMBERS, "test_a_trend_draws_a_floating_point_number"),
    ("Thumbwheel", "tag"): (NUMBERS, "test_a_bcd_tag_shows_and_gets_its_number"),
    ("MultiStateBitmap", "tag"): (LIVE, "test_a_picture_with_states_shows_that_of_the_number"),
    ("BarMeter", "target.tag"): (
        f"{MICRO}dials_live.py",
        "test_the_target_line_and_the_colors_above_it_are_those_of_the_preview",
    ),
    ("Recipe", "source_tags"): (
        f"{MICRO}words_live.py",
        "test_a_press_copies_the_value_that_the_other_tag_has_then",
    ),
}
"""The tags that a test uses in a simulator, but not with each type of tag."""

UNTESTED = {
    *(("AnalogMeter", f"{band}.tag") for band in ("low_low", "low", "high", "high_high")),
    ("NumericEntry", "focus.tag"),
    ("TextEntry", "focus.tag"),
    ("NumericEntry", "notification.tag"),
    ("NumericEntry", "notification.handshake_tag"),
    ("Recipe", "notification.tag"),
    ("Recipe", "notification.handshake_tag"),
    ("Recipe", "load_tag"),
    # `up_down` sets only the tag that it writes, and C-more then reads that one.
    ("IncDecValue", "read_tag"),
    # `on=` of a shape, whose color follows a bit.
    ("Rectangle", "tag"),
    ("Circle", "tag"),
    ("Line", "tag"),
}
"""The tags that no test uses in a simulator. If you test one, take it out of here."""


def shared(row: vm.Row) -> bool:
    """Return whether *row* is a condition of an object. C-more has one setting for it, which each type shares.

    The part "visible" of `value_parts` has a condition for each type of number, and
    `test_an_object_shows_while_its_comparison_is_true` one for a bit.
    """
    return row.path == "visibility.tag"


@cache
def used() -> frozenset[vm.Row]:
    """Return the rows that the screens of `value_parts` use in at least one simulator."""
    types = {tag.tag_name: tag.data_type for tag in vm.TAGS}
    found = set()
    for program in vm.PANELS:
        for screen in parts.build(program).screens:
            for obj in screen.objects:
                assert isinstance(obj, StyledObject)
                for prop in obj.SETTINGS:
                    rule = prop.rule.rule if isinstance(prop.rule, Each) else prop.rule
                    value = get_field(obj, prop.path)
                    if isinstance(rule, TagRef):
                        for name in value if isinstance(value, tuple) else (value,):
                            if name in types:
                                found.add(vm.Row(type(obj).__name__, prop.path, types[name]))
    return frozenset(found)


def test_a_test_or_a_reason_belongs_to_each_tag_that_an_object_can_have() -> None:
    """If this fails after you added a type of object, add a screen for it to `value_parts`."""
    named = {*ELSEWHERE, *ONLY_SOME_TYPES, *UNTESTED}
    missing = defaultdict(set)
    for row in vm.ROWS - used():
        if not shared(row) and (row.kind, row.path) not in named:
            missing[row.kind, row.path].add(row.data_type)
    assert missing == {}
    # The table itself is not empty: each type of number is there for a display.
    assert {vm.Row("NumericDisplay", "tag", t) for t in vm.TYPES} <= used() <= vm.ROWS


def test_each_reason_is_still_needed() -> None:
    left = {(row.kind, row.path) for row in vm.ROWS - used()}
    assert {*ELSEWHERE, *ONLY_SOME_TYPES, *UNTESTED} <= left
    assert not (UNTESTED & {*ELSEWHERE, *ONLY_SOME_TYPES})


@pytest.mark.parametrize("name", {**ELSEWHERE, **ONLY_SOME_TYPES}.values(), ids=lambda n: n[1])
def test_each_test_that_the_table_names_exists(name: tuple[str, str]) -> None:
    file, test = name
    text = (Path(__file__).parent / file).read_text(encoding="utf-8")
    assert re.search(rf"^def {test}\(", text, re.M)


@pytest.mark.parametrize("program", vm.PANELS)
def test_every_screen_has_a_button_for_each_number(program: str) -> None:
    project = parts.build(program)
    screens = {screen.number: screen for screen in project.screens}
    assert {page.part for page in project.pages} == {
        part for part in parts.PARTS if parts.PARTS[part](program)
    }
    for page in project.pages:
        names = {str(o.name) for o in screens[page.number].objects if isinstance(o, StyledObject)}
        # Without name=, a recipe button has "RC_" and its text as its name.
        assert {*(f"RC_{load}" for load in vm.LOADS), *(cell.name for cell in page.cells)} <= names


@pytest.mark.parametrize(
    ("text", "meant", "right"),
    [
        ("-32768", -32768, True),
        ("-3276", -32768, False),  # The last digit is missing.
        ("32768", -32768, False),
        ("2345.678", Fraction("12345.678"), False),  # The first digit is missing.
        ("12,345.7", Fraction("12345.678"), True),
        ("12,345.6", Fraction("12345.678"), False),
        ("-8.89e+09", -8888880000, True),
        ("-8.89e+0", -8888880000, False),
        ("####", 12345, False),
        ("", 0, False),
        ("?5", 15, False),
    ],
)
def test_a_wrong_number_is_a_fault(text: str, meant: float | Fraction, right: bool) -> None:
    assert vm.shows(text, Fraction(meant)) == right
    assert vm.shows(f"x{text}k", Fraction(meant), ("x", "k")) == right
    assert not vm.shows(text, Fraction(meant), ("x", "k"))
