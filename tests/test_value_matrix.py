"""Test that `value_matrix` has every tag that an object shows, compares or writes.

These tests need no simulator. `tests/test_simulator_values_live.py` runs the screens.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from dataclasses import replace
from fractions import Fraction
from functools import cache
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from pycmore.ea9._number_formats import bcd_state  # noqa: E402
from pycmore.ea9._object import StyledObject, get_field  # noqa: E402
from pycmore.ea9._schema import Each, TagRef  # noqa: E402
from pycmore.tags import TagDataType  # noqa: E402

from . import value_matrix as vm  # noqa: E402
from . import value_parts as parts  # noqa: E402

LIVE, MICRO = "test_simulator_live.py", "test_simulator_micro_"
NUMBERS = "test_simulator_numbers_live.py"
T = TagDataType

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
    # Numbers. The bar of `value_parts` has no line for a target.
    ("BarMeter", "target.tag"): (
        f"{MICRO}dials_live.py",
        "test_the_target_line_and_the_colors_above_it_are_those_of_the_preview",
    ),
    # `write_ea9` cannot write the messages, so this needs a C-more Micro.
    ("LookupText", "tag"): (
        f"{MICRO}words_live.py",
        "test_each_type_of_whole_number_chooses_the_message",
    ),
}
"""The tests of the tags that no screen of `value_parts` has."""

ONLY_SOME_TYPES: dict[tuple[str, str], tuple[str, str, set[TagDataType]]] = {
    ("LineTrendGraph", "tags"): (
        NUMBERS,
        "test_a_trend_draws_a_floating_point_number",
        {T.FLOATING_PT_32, T.SIGNED_INT_32},
    ),
    ("Thumbwheel", "tag"): (
        LIVE,
        "test_a_thumbwheel_with_too_few_wheels_loses_the_first_digit",
        {T.UNSIGNED_INT_16},
    ),
    ("MultiStateBitmap", "tag"): (
        NUMBERS,
        "test_states_compare_the_code_of_a_bcd_tag",
        {T.BCD_INT_16, T.UNSIGNED_INT_16},
    ),
    ("Recipe", "source_tags"): (
        f"{MICRO}words_live.py",
        "test_a_press_copies_the_value_that_the_other_tag_has_then",
        {*T} - {T.ASCII_STRING},
    ),
}
"""The tags that a test uses in a simulator with the types that the last item names, and with no other type."""

DRAGGED = {T.SIGNED_INT_16}
"""The types of tag into which a test drags a slider.

`value_parts` only shows a slider. It writes its tag when a finger moves the handle, and only `drag_slider` in
`test_simulator_live.py` does so.
"""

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


def test_the_table_names_the_types_that_a_test_leaves_out() -> None:
    for (kind, path), (_, test, types) in ONLY_SOME_TYPES.items():
        possible = {row.data_type for row in vm.ROWS if (row.kind, row.path) == (kind, path)}
        assert types < possible, test
    sliders = {row.data_type for row in vm.ROWS if (row.kind, row.path) == ("Slider", "tag")}
    assert DRAGGED < sliders


@pytest.mark.parametrize(
    "name",
    [*ELSEWHERE.values(), *(found[:2] for found in ONLY_SOME_TYPES.values())],
    ids=lambda found: found[1],
)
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


@pytest.mark.parametrize("program", vm.PANELS)
def test_the_sessions_have_each_screen_once_and_reach_all_of_them(program: str) -> None:
    most = parts.most_screens(program)
    projects = parts.sessions(program, parts.PARTS)
    titles = [page.title for project in projects for page in project.pages]
    assert titles == [page.title for page in parts.build(program).pages]
    # The project in C-more 9.03 has one more screen.
    assert most is None or all(len(project.screens) < most for project in projects)
    assert len(projects) == (2 if program == vm.CM5 else 1)


def test_the_parts_have_the_order_of_the_tests() -> None:
    """In another order, the tests in 9.03 change between the two sessions, and each start takes three minutes."""
    text = (Path(__file__).parent / "test_simulator_values_live.py").read_text(encoding="utf-8")
    start = text.index("SHOWN = (")
    shown = re.findall(r'"(\w+)"', text[start : text.index(")", start)])
    marks = re.findall(r'^@pytest\.mark\.part\("(\w+)"\)', text, re.M)
    assert [*shown, *marks] == list(parts.PARTS)


S32, F32 = T.SIGNED_INT_32, T.FLOATING_PT_32


@pytest.mark.parametrize(
    ("text", "number", "data_type", "places", "right"),
    [
        ("-32768", -32768, S32, 0, True),
        ("-3276", -32768, S32, 0, False),  # The last digit is missing.
        ("32768", -32768, S32, 0, False),
        ("032768", 32768, S32, 0, False),
        ("2345.678", "12345.678", S32, 3, False),  # The first digit is missing.
        ("12345.7", "12345.7", S32, 1, True),
        ("12345.6", "12345.7", S32, 1, False),
        ("12,34,5", 12345, S32, 0, False),
        ("12,345", 12345, S32, 0, False),  # The call asked for no commas.
        ("####", 12345, S32, 0, False),
        ("", 0, S32, 0, False),
        ("?5", 15, S32, 0, False),
        # A room that is too narrow takes the last decimal away. What is left looks like a rounded number.
        ("999999.00", 999_999, F32, 3, False),
        ("12.70", "12.7", F32, 3, False),
        ("0.12", "0.125", F32, 3, False),
        ("13", "12.7", F32, 1, False),
        ("0", "0.4", F32, 1, False),
        ("0.4", "0.4", F32, 1, True),
        ("12.700", "12.7", F32, 3, True),
        ("13", "12.7", F32, 0, True),
        ("-8.89e+09", -8_888_880_000, F32, 2, True),
        ("-8.89e+0", -8_888_880_000, F32, 2, False),
        ("-8.9e+09", -8_888_880_000, F32, 2, False),
        ("-1e-06", "-0.000001", F32, 0, True),
        ("0", "-0.000001", F32, 0, False),
        ("1.27e+01", "12.7", F32, 2, False),  # The number has room without an exponent.
    ],
)
def test_a_wrong_number_is_a_fault(
    text: str, number: float | str, data_type: TagDataType, places: int, right: bool
) -> None:
    meant = vm.Meant(Fraction(number), data_type, vm.CM5, places)
    assert meant.right(text) == right
    assert replace(meant, ends=("x", "k")).right(f"x{text}k") == right
    assert not replace(meant, ends=("x", "k")).right(text)


def test_a_number_has_its_commas_and_its_leading_zeros() -> None:
    meant = vm.Meant(Fraction("1234567.8"), S32, vm.CM5, 1, 10, commas=True)
    assert meant.right("1,234,567.8")
    assert not meant.right("1234567.8")
    assert not meant.right("1,234,567.")
    meant = vm.Meant(Fraction("-1.5"), S32, vm.CM5, 3, 10, zeros=True)
    assert meant.right("-0000001.500")
    assert not meant.right("-000001.500")


def test_a_number_that_a_c_more_micro_cuts_keeps_its_commas_and_zeros() -> None:
    """The simulator of an EA3-T4CL showed these texts."""
    cut = vm.Meant(Fraction(-8_888_888), F32, vm.MICRO, 1, commas=True)
    assert cut.warned(()) == "-888,888.0"
    begins = vm.Meant(Fraction("1000567.75"), F32, vm.MICRO, 1, commas=True)
    assert begins.warned(()) == "000,567.8"
    zero = vm.Meant(Fraction(12_345_678), F32, vm.MICRO, 1, zeros=True)
    assert zero.warned(()) == "000000.0"


def test_a_warning_that_names_too_many_numbers_is_an_error() -> None:
    meant = vm.Meant(Fraction("1234.5"), F32, vm.MICRO, 3)
    said = "Above {}, the operator does not see the first digits."
    assert meant.warned([said.format("9999.999")]) is None
    with pytest.raises(AssertionError):
        meant.warned([said.format("999.999")])


def test_a_slider_of_a_cm5_shows_only_a_large_number_with_an_exponent() -> None:
    meant = vm.Meant(Fraction(1, 8), F32, vm.CM5)
    assert meant.right("1e-01") and not meant.right("0")
    slider = replace(meant, rounds=True)
    assert slider.right("0") and not slider.right("1e-01")
    assert replace(slider, number=Fraction(12_345_678)).right("1e+07")


def cells(program: str) -> list[tuple[vm.Cell, tuple[str, ...]]]:
    """Return each `Cell` of the table with the warnings about it."""
    project = parts.build(program)
    found = [cell for page in project.pages for cell in page.cells if isinstance(cell, vm.Cell)]
    return [(cell, vm.said(cell, program)) for cell in found]


@pytest.mark.parametrize("program", vm.PANELS)
def test_each_warning_is_about_a_number_of_the_table(program: str) -> None:
    """The live test compares these texts with the panel. A warning without a wrong number would hide nothing there."""
    idle, right = [], []
    for cell, said in cells(program):
        for load, value in enumerate(vm.VALUES[cell.data_type]):
            meant = cell.meant(value, program, load % 4 if cell.pointed else None)
            text = meant.warned(said)
            if text is not None and meant.right(text):
                right.append((cell.name, value, text))
        if said and not any(
            told(cell, program, value, said) for value in vm.VALUES[cell.data_type]
        ):
            idle.append(cell.name)
    assert (idle, right) == ([], [])


def told(cell: vm.Cell, program: str, value: float, said: tuple[str, ...]) -> bool:
    """Return whether *value* shows as one of the warnings *said* says: wrong, or with an exponent."""
    meant = cell.meant(value, program)
    exponent = any("a number with an exponent" in text for text in said)
    return meant.warned(said) is not None or (exponent and len(meant.digits()) > meant.total)


@pytest.mark.parametrize("program", vm.PANELS)
def test_each_wrong_state_of_a_bcd_tag_follows_from_its_warning(program: str) -> None:
    for state in parts.states():
        said, numbers = vm.said(state, program), vm.VALUES[state.data_type]
        wrong = [
            n
            for n in map(int, numbers)
            if state.shown(n, said, program) != (str(n) if n in state.numbers else "")
        ]
        assert bool(wrong) == bool(said), state.name
        if said:
            # The preview has the same rule.
            shown = {
                n: bcd_state(n, state.numbers, cm5=program == vm.CM5) for n in map(int, numbers)
            }
            for n, other in shown.items():
                assert state.shown(n, said, program) == ("" if other is None else str(other)), n


def test_the_numbers_without_a_warning_are_in_the_docs() -> None:
    """A C-more Micro shows these numbers wrong, and pycmore does not warn about them."""
    found = {
        (cell.places, value)
        for cell, said in cells(vm.MICRO)
        for value in vm.VALUES[cell.data_type]
        if not said and cell.meant(value, vm.MICRO).warned(said) is not None
    }
    assert found == {
        (0, 12_345_678),
        *((1, n) for n in (1_000_567.75, 12_345_678, -8_888_888)),
        *((2, n) for n in (999_999, 1_000_567.75, 12_345_678, -8_888_888)),
    }
    limits = Path(__file__).parents[1] / "docs" / "limits.md"
    text = " ".join(limits.read_text(encoding="utf-8").split())
    assert "With `decimals=1`, 1,234,567.8 shows as 234567.8." in text
    assert "From 10,000,000 on, it shows 0." in text
    assert "pycmore warns only from `decimals=3` on" in text


@pytest.mark.parametrize("program", vm.PANELS)
def test_the_longest_numbers_fill_the_narrowest_object(program: str) -> None:
    """If no number is as long as the room, the live test cannot see that the last digit has none."""
    short = [
        cell.name
        for cell, _ in cells(program)
        if cell.data_type == F32
        and cell.function in ("numeric_display", "numeric_entry")
        and "digits" not in cell.options
        and not cell.scale
        and max(
            len(cell.meant(n, program).digits())
            for n in vm.VALUES[F32]
            if len(cell.meant(n, program).digits()) <= vm.SEVEN
        )
        < vm.SEVEN
    ]
    assert short == []
