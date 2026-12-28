"""Tests of `stack`, which places objects in one spot where each shows by its own condition."""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable
from functools import partial
from itertools import product
from typing import Any

import pytest

from pycmore.ea9._blocks import column, grid, row
from pycmore.ea9._calls import COMPARISONS
from pycmore.ea9._object import COMPARE, Visibility
from pycmore.ea9._overlaps import PASSES_PRESS, STOPS_PRESS, pairs_of
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN
from pycmore.ea9._schema import Condition
from pycmore.ea9.build import (
    alarm_list,
    box,
    brightness,
    button,
    clock,
    group,
    lamp,
    language_button,
    numeric_display,
    numeric_entry,
    panel,
    recipe_button,
    recipe_table_button,
    screen,
    screen_list,
    selector,
    slider,
    spacer,
    stack,
    switch,
    system_button,
    text,
    thumbwheel,
    title_bar,
    up_down,
    volume,
    when,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.objects import Screen
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType

from .ea9_reports import Report, report

TAGS = [Tag(name, TagDataType.DISCRETE) for name in ("Run", "Manual", "Fault")] + [
    Tag("Step", TagDataType.UNSIGNED_INT_16)
]
SIGNS = ("==", "!=", "<", ">", "<=", ">=")


def three() -> None:
    lamp("Pump 1", tag="Fault", role="danger", on="FAULT", visible="Fault")
    lamp("Pump 1", tag="Manual", role="warning", on="MANUAL", visible="Manual")
    lamp("Pump 1", tag="Run", on="RUN", off="STOP")


def two() -> None:
    lamp("Pump 1", tag="Fault", role="danger", visible="Fault")
    lamp("Pump 1", tag="Run")


def page(fill: Callable[[], None], size: Any = PANEL_7IN) -> Screen:
    with panel(size, tags=TAGS) as hmi, screen(1, "Test", title_bar=False):
        fill()
    return hmi.screens[0]


def objects(fill: Callable[[], None], size: Any = PANEL_7IN) -> list[Any]:
    """Return the objects of a screen with what *fill* adds, the lowest first, without the page."""
    return [obj for obj in page(fill, size).objects if obj.name != "ST_Page"]


def said(fill: Callable[[], None], size: Any = PANEL_7IN) -> Report:
    return report(lambda: page(fill, size))


def stacked(fill: Callable[[], None], **options: Any) -> Callable[[], None]:
    def add() -> None:
        with stack(**options):
            fill()

    return add


def both(*parts: Callable[[], None]) -> Callable[[], None]:
    def add() -> None:
        for part in parts:
            part()

    return add


def rects(found: list[Any]) -> set[tuple[int, int, int, int]]:
    return {(obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height) for obj in found}


# Places and names


def test_the_objects_have_one_place_and_the_first_lies_on_top() -> None:
    found = objects(stacked(three))

    assert said(stacked(three)) == ((), ())
    assert rects(found) == {(16, 16, 160, 80)}
    # The first call lies on top, so it comes last.
    assert [obj.name for obj in found] == ["IL_Run", "IL_Manual", "IL_Fault"]


def test_the_first_call_of_a_stack_has_the_first_name() -> None:
    def fill() -> None:
        lamp("Upper", tag="Run", visible="Fault")
        lamp("Lower", tag="Run")

    names = [(obj.name, obj.label.text) for obj in objects(stacked(fill))]
    assert names == [("IL_Run_2", "Lower"), ("IL_Run", "Upper")]


def test_a_stack_is_as_large_as_its_largest_object() -> None:
    def fill() -> None:
        with row():
            with stack():
                lamp("A", tag="Run", width=200)
                lamp("B", tag="Fault", height=100, visible="Fault")
            lamp("C", tag="Manual")

    first, second, beside = objects(fill)
    assert rects([first, second]) == {(16, 16, 200, 100)}
    assert beside.rect.x == 16 + 200 + 16
    # The size that a call names is only the least one of the spot.
    errors, warned = said(stacked(both(lambda: lamp("A", tag="Run", width=100), two)))
    assert errors == ()
    assert any(
        "has width=100, and its stack gives every object 160 pixels of width." in w for w in warned
    )


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, (16, 16, 160, 80)),
        ({"width": 300}, (16, 16, 300, 80)),
        ({"width": 90, "height": 70}, (16, 16, 90, 70)),
        ({"grow": 1}, (16, 16, 768, 448)),
        ({"horizontal": "right"}, (624, 16, 160, 80)),
        ({"horizontal": "stretch"}, (16, 16, 768, 80)),
        ({"at": (5, 6, 170, 90)}, (5, 6, 170, 90)),
    ],
)
def test_a_stack_takes_the_options_of_a_column(options: Any, expected: Any) -> None:
    assert rects(objects(stacked(two, **options))) == {expected}


def test_the_signature_is_that_of_a_column_without_a_gap_and_a_padding() -> None:
    of_column = dict(inspect.signature(column).parameters)
    del of_column["gap"], of_column["padding"]
    assert dict(inspect.signature(stack).parameters) == of_column


def test_a_growing_object_makes_the_stack_grow() -> None:
    def fill() -> None:
        with row():
            with stack():
                lamp("A", tag="Run")
                lamp("B", tag="Fault", grow=1, visible="Fault")
            lamp("C", tag="Manual")

    assert rects(objects(fill)[:2]) == {(16, 16, 768 - 160 - 16, 448)}


@pytest.mark.parametrize("around", [column, row, lambda: grid(2), lambda: group("G"), title_bar])
def test_a_stack_works_in_every_block(around: Callable[[], Any]) -> None:
    def fill() -> None:
        with around():
            with stack():
                button("Stop", tag="Manual", visible="Run")
                button("Start", tag="Run")
            button("Beside", tag="Fault")

    with panel(PANEL_7IN, tags=TAGS) as hmi, screen(1, "Test"):
        fill()
    found: list[Any] = list(hmi.screens[0].objects[-3:])
    start, stop, beside = found
    assert (start.name, stop.name) == ("PB_Run", "PB_Manual")
    assert start.rect == stop.rect
    assert not (
        start.rect.x < beside.rect.right
        and beside.rect.x < start.rect.right
        and start.rect.y < beside.rect.bottom
        and beside.rect.y < start.rect.bottom
    )


def test_a_number_that_needs_more_room_makes_every_object_wider() -> None:
    def fill() -> None:
        with stack(width=60):
            numeric_display("Flow", tag="Step", digits=5)
            lamp("Fault", tag="Fault", visible="Fault")

    errors, (warning, *_) = said(fill)
    assert errors == () and "pixels of width and the stack at" in warning
    found = objects(fill)
    assert len(rects(found)) == 1 and found[0].rect.width > 60


def test_only_a_stack_turns_the_order_around() -> None:
    def fill() -> None:
        lamp("Before", tag="Run")
        with row():
            for name in ("A", "B"):
                with stack(on_top=name == "A"):
                    lamp(name, tag="Fault", visible="Fault")
                    lamp(name, tag="Run")
        lamp("After", tag="Run")

    found = [(obj.label.text, obj.tag) for obj in objects(fill)]
    assert found == [
        ("Before", "Run"),
        ("B", "Run"),
        ("B", "Fault"),
        ("After", "Run"),
        ("A", "Run"),
        ("A", "Fault"),
    ]


def test_two_stacks_do_not_mix() -> None:
    def fill() -> None:
        with row():
            for _ in range(2):
                with stack():
                    three()

    assert said(fill) == ((), ())
    assert len(rects(objects(fill))) == 2


def test_a_stack_that_covers_another_object_has_one_warning() -> None:
    def fill() -> None:
        lamp("Other", tag="Run", at=(0, 0, 160, 80))
        with stack(at=(0, 0, 160, 80)):
            three()

    errors, warned = said(fill)
    assert errors == () and len(warned) == 1 and "overlaps" in warned[0]


# Conditions


def test_each_object_has_only_the_condition_of_its_call() -> None:
    for fill in (two, three):
        lowest, *others = objects(stacked(fill))
        assert not lowest.visibility.enabled
        tags = ("Fault",) if fill is two else ("Manual", "Fault")
        assert [obj.visibility for obj in others] == [
            Visibility(True, tag, Condition.EQUAL, 1) for tag in tags
        ]


def test_a_stack_keeps_its_place_if_every_object_has_a_condition() -> None:
    def fill() -> None:
        with column():
            with stack():
                lamp("Pump 1", tag="Fault", visible="Fault")
                lamp("Pump 1", tag="Manual", visible="Manual")
            lamp("Below", tag="Run")

    assert said(fill) == ((), ())
    lower, upper, below = objects(fill)
    assert lower.visibility == Visibility(True, "Manual", Condition.EQUAL, 1)
    assert upper.visibility == Visibility(True, "Fault", Condition.EQUAL, 1)
    # The spot keeps its place.
    assert below.rect.y == 16 + 80 + 16


def test_one_object_and_no_object_are_allowed() -> None:
    def one() -> None:
        with stack():
            pass
        with stack():
            lamp("Pump 1", tag="Fault", visible="Fault")

    assert said(one) == ((), ())
    assert rects(objects(one)) == {(16, 16, 160, 80)}


@pytest.mark.parametrize(
    ("sign", "value", "other", "with_value"), list(product(SIGNS, (3, 4), SIGNS, (3, 4, 5)))
)
def test_two_conditions_are_compared_for_every_number(
    sign: str, value: int, other: str, with_value: int
) -> None:
    one = Visibility(True, "Step", COMPARISONS[sign], value)
    two = Visibility(True, "Step", COMPARISONS[other], with_value)
    numbers = range(0, 10)
    results = [
        (COMPARE[COMPARISONS[sign]](n, value), COMPARE[COMPARISONS[other]](n, with_value))
        for n in numbers
    ]

    assert one.never_with(two) == (not any(a and b for a, b in results))
    assert not one.never_with(Visibility(True, "Other", two.condition, two.value))
    assert not one.never_with(Visibility())


# What cannot work


def test_an_object_without_a_condition_always_lies_above() -> None:
    def fill() -> None:
        lamp("Fault", tag="Fault")
        lamp("Run", tag="Run", visible="Run")

    errors, (warning,) = said(stacked(fill))
    assert errors == ()
    assert re.search(
        r'lamp "Fault" .* has no visible=, so it always lies above lamp "Run" ', warning
    )
    assert "Give it a visible=, or write it last." in warning


def test_a_lamp_above_a_button_has_a_warning_unless_the_button_is_hidden() -> None:
    def fill() -> None:
        lamp("Fault", tag="Fault", visible="Fault")
        button("Mode", tag="Manual", action="toggle", visible="Manual")
        button("Start", tag="Run", action="set_on")

    errors, (warning,) = said(stacked(fill))
    assert errors == ()
    assert re.search(r'lamp "Fault" .* can lie above button "Mode" \(Manual\) at', warning)
    assert (
        "A touch goes through it, so it may press the object that the operator does not see."
        in warning
    )

    def pair() -> None:
        lamp("Fault", tag="Fault", visible="Fault")
        button("Start", tag="Run", action="set_on", visible=when("Fault", "==", 0))

    assert said(stacked(pair)) == ((), ())


@pytest.mark.parametrize(
    "lower",
    [lambda: slider("Step", tag="Step", limits=(0, 100)), alarm_list],
    ids=["slider", "alarm_list"],
)
def test_a_lamp_above_a_slider_or_an_alarm_list_has_a_warning(lower: Callable[[], None]) -> None:
    def fill() -> None:
        lamp("Fault", tag="Fault", visible="Fault")
        lower()

    errors, warnings = said(stacked(fill))
    assert errors == ()
    assert any("lamp" in each and "A touch goes through it" in each for each in warnings)


def above_a_button(upper: Callable[..., None]) -> Report:
    """Return what `panel` says about a stack with *upper* above a button."""
    return said(
        stacked(
            both(
                lambda: upper(visible="Manual"),
                lambda: button("Start", tag="Run", action="set_on"),
            )
        )
    )


@pytest.mark.parametrize(
    ("upper", "goes"),
    [
        (partial(up_down, "Up", tag="Step", step=1), "goes through its label"),
        (partial(text, "Up"), "goes through it"),
        # Nobody has tried these.
        (partial(system_button, "Up", action="hour_up", label="Hour"), "may go through its label"),
        (partial(clock, "Up", look="analog"), "may go through it"),
    ],
    ids=["up_down", "text", "hour", "analog clock"],
)
def test_a_touch_can_go_through_a_type_unless_a_trial_showed_that_it_does_not(
    upper: Callable[..., None], goes: str
) -> None:
    errors, warned = above_a_button(upper)
    assert errors == ()
    (warning,) = [each for each in warned if "A touch" in each]
    assert re.search(rf'can lie above button "Start" .* A touch {goes}, so it may press', warning)


@pytest.mark.parametrize(
    "upper",
    [
        partial(switch, "Up", tag="Manual"),
        partial(button, "Up", label="Up", tag="Run", action="set_off"),
        partial(button, "Up", label="Up", tag="Run", lamp="Fault", on="Lit", action="set_off"),
        partial(selector, "Up", tags={"Manual": "A", "Run": "B"}),
        partial(slider, "Up", tag="Step", limits=(0, 100)),
        partial(numeric_entry, "Up", tag="Step"),
        partial(thumbwheel, "Up", tag="Step"),
        partial(volume, "Up"),
        partial(brightness, "Up"),
        partial(system_button, "Up", action="screen_off", label="Up"),
        partial(screen_list, to=[1], label="Up"),
        partial(language_button, "Up", language=1, label="Up"),
        partial(recipe_button, "Up", values={"Run": True}, label="Up"),
        partial(recipe_table_button, "Up", sheet="S", recipes={"A": {"Step": 1}}, label="Up"),
    ],
)
def test_no_touch_goes_through_the_label_of_a_type_that_stopped_it_in_the_trial(
    upper: Callable[..., None],
) -> None:
    errors, warned = above_a_button(upper)
    assert errors == () and not [each for each in warned if "A touch" in each]


def test_each_type_of_the_trial_is_a_type() -> None:
    assert (PASSES_PRESS | STOPS_PRESS) <= CLASSES.keys()
    assert not PASSES_PRESS & STOPS_PRESS
    assert "IncDecHour" not in PASSES_PRESS | STOPS_PRESS  # A press sets the clock of the computer.


def test_start_and_stop_with_a_condition_each_have_no_warning() -> None:
    def pair() -> None:
        button("Start", tag="Run", role="start", visible=when("Fault", "==", 0))
        button("Stop", tag="Manual", role="stop", visible="Fault")

    for size in (PANEL_7IN, PANEL_EA3_4IN):
        assert said(stacked(pair), size) == ((), ())


def test_a_text_gets_the_size_of_the_others_and_room_for_its_words() -> None:
    def short() -> None:
        text("CALL", visible="Fault")
        lamp("A", tag="Run")

    def long() -> None:
        text("Call the service of the machine at once", visible="Fault")
        lamp("A", tag="Run")

    assert rects(objects(stacked(short))) == {(16, 16, 160, 80)}
    ((_, _, width, height),) = rects(objects(stacked(long)))
    assert 160 < width < 768 and height == 80
    # Without another size, a text fills the width, as it does in a column.
    ((_, _, width, _),) = rects(objects(stacked(lambda: text("CALL"))))
    assert width == 768


@pytest.mark.parametrize(
    ("add", "expected"),
    [
        (
            lambda: lamp("A", tag="Run", at=(0, 0, 9, 9)),
            "has at=. A stack puts all its objects in one spot",
        ),
        (
            lambda: lamp("A", tag="Run", on_top=True),
            "has on_top=. A stack puts all its objects in one spot",
        ),
        (spacer, "is in a stack, which holds only objects"),
        (lambda: nested(row), "row at"),
        (lambda: nested(column), "column at"),
        (lambda: nested(lambda: grid(2)), "grid at"),
        (lambda: nested(lambda: group("G")), 'group "G" at'),
        (lambda: nested(stack), "stack at"),
    ],
)
def test_what_a_stack_cannot_hold_is_an_error(add: Callable[[], None], expected: str) -> None:
    errors, _ = said(stacked(both(add, two)))
    assert len(errors) == 1
    assert expected in errors[0]


def nested(block: Callable[[], Any]) -> None:
    with block():
        lamp("In it", tag="Run")


def test_an_alignment_in_a_stack_has_no_effect() -> None:
    errors, warned = said(stacked(both(lambda: lamp("A", tag="Run", horizontal="right"), two)))
    assert errors == ()
    assert any("so horizontal= cannot move it. Remove horizontal=." in text for text in warned)


def test_a_wrong_condition_is_reported_one_time() -> None:
    def fill() -> None:
        lamp("Pump 1", tag="Run")
        lamp("Pump 1", tag="Fault", visible=when("Nothing", "==", 1))

    (error,), _ = said(stacked(fill))
    assert "visible is 'Nothing'. There is no tag with that name in tags." in error


def test_a_text_does_not_get_the_color_of_a_box_that_never_shows_with_it() -> None:
    def fill() -> None:
        text("Ready", visible="Run")
        box(role="danger", width=160, height=80, visible=when("Run", "==", 0))

    def alone() -> None:
        text("Ready", visible="Run")

    assert objects(stacked(fill))[1].content == objects(alone)[0].content


# The preview


def test_the_preview_shows_the_last_object() -> None:
    svg = to_svg(page(stacked(three)), PANEL_7IN)
    assert ">STOP<" in svg and "Manual" not in svg and svg.count(">Pump 1<") == 1

    def fill() -> None:
        lamp("Pump 1", tag="Fault", off="FAULT", visible="Fault")
        lamp("Pump 1", tag="Manual", off="HAND", visible="Manual")

    svg = to_svg(page(stacked(fill)), PANEL_7IN)
    assert ">HAND<" in svg and ">FAULT<" not in svg
    # Without a stack, the preview draws every object.
    svg = to_svg(page(both(two, two)), PANEL_7IN)
    assert svg.count(">Pump 1<") == 4


def test_the_preview_says_that_a_stack_has_more_objects() -> None:
    def marks(fill: Any) -> list[str]:
        svg = to_svg(page(fill), PANEL_7IN)
        dots = svg.count('stroke-dasharray="1 5"')
        found = re.findall(
            r"This is a stack of (\d+) objects\. The picture shows only the last one in your code",
            svg,
        )
        assert len(found) == dots
        return found

    assert marks(stacked(three)) == ["3"]
    assert marks(both(stacked(two), stacked(three))) == ["2", "3"]
    assert marks(both(two, three)) == []

    def under_a_lamp() -> None:
        stacked(two, at=(0, 0, 160, 80))()
        lamp("Other", tag="Run", at=(0, 0, 160, 80), on_top=True)

    # The preview draws the other lamp, so it does not belong to the stack.
    assert marks(under_a_lamp) == ["2"]


# C-more Micro


def test_a_micro_accepts_two_objects_and_the_values_of_one_number() -> None:
    def numbers() -> None:
        for value, words in enumerate(("Fill", "Heat", "Mix")):
            lamp("Step", tag="Run", on=words, off=words, visible=when("Step", "==", value))

    def without_a_stack() -> None:
        lamp("Pump 1", tag="Run", at=(0, 0, 100, 60), visible=when("Fault", "==", 0))
        lamp("Pump 1", tag="Fault", at=(0, 0, 100, 60), visible="Fault")

    def pair() -> None:
        lamp("Pump 1", tag="Run", visible=when("Fault", "==", 0))
        lamp("Pump 1", tag="Fault", visible="Fault")

    for fill in (stacked(pair), stacked(numbers), without_a_stack):
        assert said(fill, PANEL_EA3_4IN) == ((), ())
    # On another panel, two objects without a stack need on_top=True.
    assert said(stacked(numbers), PANEL_4IN) == ((), ())
    errors, (warning,) = said(without_a_stack, PANEL_4IN)
    assert errors == () and "set on_top=True" in warning


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (when("Fault", "<", 1), when("Fault", ">", 0)),
        (when("Fault", "!=", 0), when("Fault", "!=", 1)),
        (when("Step", "<", 3), when("Step", ">", 2)),
    ],
)
def test_panel_and_write_micro_compare_the_same_conditions(first: Any, second: Any) -> None:
    def fill() -> None:
        lamp("A", tag="Run", visible=first)
        lamp("B", tag="Run", visible=second)

    assert said(stacked(fill), PANEL_EA3_4IN) == ((), ())
    found = objects(stacked(fill), PANEL_EA3_4IN)
    assert not list(pairs_of(dict(enumerate(found)), micro=True))


def test_a_micro_warns_once_about_objects_that_can_show_at_the_same_time() -> None:
    def without_a_stack() -> None:
        for tag in ("Run", "Manual", "Fault"):
            lamp(tag, tag=tag, at=(0, 0, 100, 60), visible=tag)

    errors, (warning,) = said(stacked(three), PANEL_EA3_4IN)
    assert errors == ()
    assert re.search(
        r'lamp "Pump 1" \(Fault\).* lies above lamp "Pump 1" \(Manual\) at .* and lamp "Pump 1" \(Run\) at .*'
        r"More than one of them can show at a time\. EA1-PGM warns",
        warning,
    )
    errors, (warning,) = said(without_a_stack, PANEL_EA3_4IN)
    assert errors == ()
    assert re.search(r'lamp "Fault".* lies above lamp "Manual".* and lamp "Run"', warning)


@pytest.mark.parametrize("visible", [None, "Fault"])
def test_a_micro_warns_about_an_object_that_always_covers_another_one(visible: str | None) -> None:
    def in_one_place() -> None:
        lamp("Below", tag="Run", visible="Fault", at=(0, 0, 100, 60))
        lamp("Above", tag="Run", visible=visible, at=(0, 0, 100, 60))

    def in_a_stack() -> None:
        lamp("Above", tag="Run", visible=visible)
        lamp("Below", tag="Run", visible="Fault")

    for fill, advice in (
        (stacked(in_a_stack), "Let visible= show only one of them at a time."),
        (in_one_place, "Move them apart, or let visible= show only one at a time, as in a stack."),
    ):
        errors, (warning,) = said(fill, PANEL_EA3_4IN)
        assert errors == () and advice in warning
        assert re.search(r'lamp "Above".* lies above lamp "Below" \(Run\) at .*, and they', warning)
        assert [obj.name for obj in objects(fill, PANEL_EA3_4IN)] == [
            "IL_Run" if fill is in_one_place else "IL_Run_2",
            "IL_Run_2" if fill is in_one_place else "IL_Run",
        ]


@pytest.mark.parametrize("above", [True, False])
def test_a_micro_says_which_button_works_if_a_group_is_there(above: bool) -> None:
    def the_group() -> None:
        with group("G", at=(4, 4, 200, 230)):
            button("One", tag="Run")
            button("Two", tag="Manual")

    out = partial(button, "Out", tag="Fault", at=(10, 60, 100, 150))
    errors, (warning,) = said(
        both(*((the_group, out) if above else (out, the_group))), PANEL_EA3_4IN
    )
    assert errors == ()
    upper, lower = r'button "Out" \(Fault\)', r'button "(One|Two)" \(\w+\)'
    if not above:
        upper, lower = lower, upper
    # The place of each object is the line. The file is that of the warning.
    assert re.search(
        rf"A press where {upper} at line \d+[^:]* lies above {lower} at line \d+[^:]* works only the upper one\.",
        warning,
    )
    names = ['button "Out" (Fault)', 'group "G"']
    first, second = names if above else reversed(names)
    assert re.search(
        rf"{re.escape(first)}.* lies above {re.escape(second)} at line \d+, and", warning
    )


def _starts() -> list[Callable[[], None]]:
    return [
        partial(button, f"Start {n}", tag="Run", role="start", visible=when("Step", "!=", n))
        for n in range(4)
    ]


def _in_a_long_stack() -> None:
    with stack():
        both(*_starts())()
        button("Stop", tag="Manual", role="stop", visible="Run")
        button("Step 2", tag="Fault", visible="Manual")
        button("Step 1", tag="Fault", visible="Fault")


def _in_a_group() -> None:
    with group("G", at=(4, 4, 200, 230)):
        button("Stop", tag="Manual", role="stop")
        button("One", tag="Fault")
    button("Start", tag="Run", role="start", visible="Run", at=(10, 20, 100, 200))


@pytest.mark.parametrize("fill", [_in_a_long_stack, _in_a_group])
def test_the_warning_about_a_place_names_each_covered_stop(fill: Callable[[], None]) -> None:
    errors, warned = said(fill, PANEL_EA3_4IN)
    assert errors == ()
    (warning,) = (each for each in warned if "EA1-PGM warns" in each)
    assert re.search(
        r'button "Stop" \(Manual\) at line \d+ also lies below another object\.', warning
    )


def test_a_cm5_names_the_line_of_the_other_object() -> None:
    def fill() -> None:
        button("One", tag="Run", at=(0, 0, 100, 80))
        button("Two", tag="Manual", at=(50, 0, 100, 80))

    errors, (warning,) = said(fill)
    assert errors == ()
    assert re.search(
        r'overlaps button "One" \(Run\) at line \d+ by 50 x 80 pixels\. A press there works only button "Two" '
        r"\(Manual\) at line \d+\. ",
        warning,
    )


def test_a_warning_names_the_file_of_the_other_object_if_it_is_not_that_of_the_caller() -> None:
    # The two lines of `add` are in another file than its callers, as in a module with helpers.
    names: dict[str, Any] = {"button": button}
    source = "def add(name, x):\n    button(name, tag='Run', at=(x, 0, 100, 80))\n"
    exec(compile(source, "helpers.py", "exec"), names)

    def fill() -> None:
        names["add"]("One", 0)
        names["add"]("Two", 50)

    errors, (warning,) = said(fill)
    assert errors == ()
    assert 'overlaps button "One" (Run) at helpers.py:2 (called from ' in warning
    assert 'works only button "Two" (Run) at helpers.py:2 (called from ' in warning


def test_a_frame_of_a_group_under_an_object_gives_the_usual_warning() -> None:
    def fill() -> None:
        with group("G", at=(4, 4, 200, 230)):
            button("One", tag="Run", height=60)
        lamp("Out", tag="Fault", at=(10, 190, 100, 40))

    errors, (warning,) = said(fill, PANEL_EA3_4IN)
    assert (
        errors == ()
        and 'lamp "Out" (Fault)' in warning
        and 'overlaps group "G" at line ' in warning
    )


def test_a_micro_warns_about_a_stop_that_another_object_can_cover() -> None:
    def fill() -> None:
        button("Reset", tag="Manual", action="set_on", visible="Fault")
        button("Stop", tag="Run", role="stop", action="set_off", visible="Run")

    def stop_warnings(size: Any) -> list[str]:
        return [each for each in said(stacked(fill), size)[1] if "lies above" not in each]

    assert stop_warnings(PANEL_EA3_4IN) == stop_warnings(PANEL_7IN)
    assert any("Stop" in each for each in stop_warnings(PANEL_EA3_4IN))
