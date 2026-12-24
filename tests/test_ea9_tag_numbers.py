"""Check the warnings that a tag is not one number to the operator, or that an object cannot show it.

A Signed_int_16 tag that has 505 shows as 50.5 with `decimals=1`. The tests of `tests/test_simulator_live.py`
show what C-more does with such a number.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any

import pytest

from pycmore.ea9 import project
from pycmore.ea9._schema import Each, Number
from pycmore.ea9.build import (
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
    recipe_list,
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
    """Return the warnings about the numbers of *calls*, each on a screen of its own."""

    def fill() -> None:
        with panel(size, tags=tags):
            for number, call in enumerate(calls, 1):
                with screen(number, "Test"):
                    call()

    errors, found = report(fill)
    assert errors == ()
    return tuple(text.partition(": ")[2] for text in found)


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


def test_each_object_gets_one_warning_that_names_the_first() -> None:
    others = [partial(numeric_display, f"Display {n}", tag="Level") for n in range(4)]
    again = partial(numeric_entry, "Again", tag="Level", limits=(0, 100), decimals=1)
    found = said(ENTRY, *others, again, partial(numeric_display, "Speed", tag="Speed"))

    assert [warning.partition(" (")[0] for warning in found] == [
        f'numeric_display "Display {n}"' for n in range(4)
    ]
    for number, warning in enumerate(found, 2):
        assert f"on screen {number} uses the tag 'Level'" in warning
        assert 'than numeric_entry "Entry"' in warning and "on screen 1." in warning


def test_a_thumbwheel_beside_a_number_with_a_point_warns() -> None:
    first = partial(numeric_display, "Shows", tag="Word", decimals=1)
    (warning,) = said(first, partial(thumbwheel, "Wheels", tag="Word"))

    assert "505 in the tag shows as 505 here and as 50.5 there." in warning
    assert "The first object has no decimals=. Use a numeric_entry in its place." in warning
    # What it asks for is possible, and ends the warning.
    assert said(first, partial(numeric_entry, "Wheels", tag="Word", decimals=1)) == ()


def test_a_tag_that_sets_the_point() -> None:
    first = partial(numeric_display, "First", tag="Level", settings=by_tag("Point"))
    (warning,) = said(first, partial(numeric_display, "Second", tag="Level"))

    assert "505 in the tag shows as 505 here. The tag 'Point' sets the point there" in warning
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
        (NARROW, partial(text, "AT", visible=when("Level", "==", 50)), "5.0", "50.0", "500"),
        (NARROW, partial(recipe_button, "R", values={"Speed": 50, "Level": 50}), "5.0", "50.0", "500"),
        (
            NARROW,
            partial(recipe_list, "R", sheet="S", recipes={"A": {"Level": 500}, "B": {"Level": 50}}),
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
    assert warning.endswith(f"shows the tag with decimals=1. If you mean {meant}, pass {needed}.")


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
                *((">", 800), (">=", 900), (">", 0), (">", 5), (">", 50), (">", 100), (">", 1000)),
                *(("<", 100), ("<", 20), ("<", 80), ("<=", 80), ("==", 0), ("!=", 0), ("==", 50)),
            )
        ),
        *((ENTRY, partial(recipe_button, "R", values={"Level": n})) for n in (0, 50, 100, 500)),
        (NARROW, partial(recipe_button, "R", values={"Level": 0})),
        (NARROW, partial(recipe_button, "R", values={"Level": 200})),
        # The gauge puts the point into the edges of its zones, so 5.0 is 50 in the tag.
        (
            NARROW,
            partial(
                gauge, "G", tag="Level", limits=(0, 100), decimals=1, zones={"warning": (0, 5)}
            ),
        ),
        # Without limits, nothing tells the author's number from that of the tag.
        (DISPLAY, partial(trend, tag="Level", limits=(0, 100))),
        (DISPLAY, partial(text, "T", visible=when("Level", ">", 80))),
    ],
)
def test_a_number_that_can_be_right_gives_no_warning(first: Fill, second: Fill) -> None:
    assert said(first, second) == ()


def test_a_number_that_is_right_for_one_of_two_objects_gives_no_warning() -> None:
    line = partial(trend, tag="Level", limits=(0, 100))
    close = partial(gauge, "Close", tag="Level", limits=(0, 10), decimals=1)

    assert len(said(ENTRY, line)) == 1
    assert said(ENTRY, close, line) == ()


def test_the_condition_of_the_entry_itself_counts() -> None:
    (warning,) = said(partial(ENTRY, visible=when("Level", ">", 80)))

    assert "that is 8.0, because it shows the tag with decimals=1." in warning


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
            project._warn_about_tags(hmi.screens, {tag.tag_name: tag for tag in TAGS})  # noqa: SLF001
        return len(hmi.warnings), [str(each.message) for each in found]

    assert written(TAGS) == (1, [])
    count, (warning,) = written(None)
    assert count == 0 and "505 here and as 50.5 there" in warning


def test_every_number_of_a_type_has_a_tag_or_a_reason() -> None:
    reasons = {
        # A step can be small. The scaled numbers are not those of the tag.
        *("add_amount", "subtract_amount", "scaling.plc1", "scaling.plc2"),
        *("scaling.display1", "scaling.display2"),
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
        gauge, "Level, %", tag="Level", limits=(0, 100), decimals=1, zones={"fault": (90, 100)}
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
        recipe_list, "Bread", sheet="B", recipes={"Rye": {"Speed": 2200}, "Rolls": {"Speed": 1800}}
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
        f"shows {digits} of the {most} digits that {tag} can have. A{above}, the operator sees {sees}."
        in warning
    )
    more = f"digits={most}" if options == "digits" else f'"total_digits": {most} in settings'
    assert warning.endswith(f"Pass {more}, or make sure that the PLC never has a number a{above}.")
    assert said(partial(add, "N", tag=tag, decimals=decimals, **call(most))) == ()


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


def test_the_digits_of_a_scaled_number_count_for_its_numbers_on_the_panel() -> None:
    def scaled(digits: int) -> tuple[str, ...]:
        return said(partial(numeric_display, "N", tag="Level", digits=digits, settings=SCALED))

    assert scaled(3) == ()
    (warning,) = scaled(2)
    assert "shows 2 of the 3 digits that the scaled number of Level can have." in warning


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
