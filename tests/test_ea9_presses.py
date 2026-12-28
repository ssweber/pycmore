"""Tests of the warnings about what a press does and what the operator sees of it.

`tests/test_ea9_popup_windows.py` has those about a Stop below a window, and `tests/test_ea9_feel.py` checks
that each type says what a press writes.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from typing import Any

import pytest

from pycmore.ea9._fonts import Font
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._schema import Press
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA9_8IN,
    PLANT_LIGHT,
    box,
    button,
    group,
    lamp,
    line,
    numeric_display,
    panel,
    picture,
    picture_button,
    popup,
    recipe_button,
    recipe_table_button,
    screen,
    screen_button,
    stack,
    switch,
    text,
    trend,
    when,
)
from pycmore.ea9.kinds import LineTrendGraph, PushButton, Recipe
from pycmore.ea9.objects import NumericEntry
from pycmore.ea9.themes import STATES, Colors, Style, replace
from pycmore.tags import Device, Tag

from .ea9_reports import report
from .ea9_types import RECT
from .test_ea9_feel import PICTURES

FILE, OTHER = PICTURES
RUN: dict[str, Any] = {"tag": "Run", "action": "toggle"}
STOP_BIT: dict[str, Any] = {"tag": "Stop", "role": "stop"}
HIDES = "The operator may then not see or press the Stop."
UNSEEN = "looks the same while 'Run' is on and off"
SAME = "do the same to 'Run'"


def said(*screens: Callable[[], Any], size: PanelSize = PANEL_7IN, **options: Any) -> list[str]:
    """Return the warnings of a panel with *screens*. It must have no error."""

    def fill() -> None:
        with panel(size, **options):
            for number, each in enumerate(screens, 1):
                with screen(number, f"S{number}"):
                    each()

    errors, warnings = report(fill)
    assert not errors
    return list(warnings)


def both(*fills: Callable[[], Any]) -> Callable[[], None]:
    def fill() -> None:
        for each in fills:
            each()

    return fill


# ---------------------------------------------------------------- a button that hides its state


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["7", "EA3-T4CL"])
def test_a_toggle_that_always_looks_the_same_gets_a_warning(size: PanelSize) -> None:
    (warning,) = said(partial(button, "Pump", **RUN), size=size)
    # The warning is about the line of the button.
    assert f"{__file__}:" in warning
    assert ': Screen 1 "S1": button "Pump" (Run) toggles' in warning and UNSEEN in warning
    assert "Pass on= with what the button shows while 'Run' is on" in warning
    assert "or add a lamp with tag='Run' to the screen." in warning


@pytest.mark.parametrize(
    "fill",
    [
        partial(button, "Pump", role="success", **RUN),
        partial(button, "Pump", on="Pump", **RUN),
        partial(picture_button, FILE, **RUN),
        partial(picture_button, FILE, lamp="Other", **RUN),
        # The lamp is on another screen, or shows another bit.
        both(partial(button, "Pump", **RUN), partial(lamp, "Pump", tag="Other")),
        # These write the bit, and do not show it.
        both(partial(button, "Pump", **RUN), partial(button, "Off", tag="Run", action="set_off")),
        both(partial(button, "Pump", **RUN), partial(recipe_button, "Off", values={"Run": False})),
    ],
)
def test_each_way_to_hide_the_state_gets_a_warning(fill: Callable[[], Any]) -> None:
    found = [each for each in said(fill, partial(lamp, "Pump", tag="Run")) if UNSEEN in each]
    assert len(found) == 1


@pytest.mark.parametrize(
    "fill",
    [
        partial(button, "Pump off", on="Pump on", **RUN),
        partial(button, "Pump", settings={"on.back_color": 90}, **RUN),
        partial(picture_button, on=FILE, off=OTHER, **RUN),
        partial(button, "Pump", lamp="Other", **RUN),
        partial(switch, "Pump", tag="Run"),
        # The button itself comes and goes.
        partial(button, "Pump", visible="Run", **RUN),
        both(partial(button, "Pump", **RUN), partial(lamp, "Pump", tag="Run")),
        both(partial(button, "Pump", **RUN), partial(text, "RUNS", visible="Run")),
        both(partial(button, "Pump", **RUN), partial(switch, "Pump", tag="Run")),
        both(
            partial(button, "Pump", **RUN),
            partial(button, "Pump", tag="Other", lamp="Run"),
        ),
        # The other actions say what they do.
        *(
            partial(button, "Pump", tag="Run", action=action)
            for action in ("momentary_on", "momentary_off", "set_on", "set_off")
        ),
    ],
)
def test_a_state_that_the_operator_sees_gets_no_warning(fill: Callable[[], Any]) -> None:
    assert not [each for each in said(fill) if "looks the same" in each]


@pytest.mark.parametrize(
    "add",
    [
        partial(picture_button, FILE, lamp="Run_Fb"),
        partial(button, "Pump", lamp="Run_Fb", role="stop"),
    ],
    ids=["picture_button", "button"],
)
def test_a_button_that_shows_another_bit_gets_the_advice_of_a_lamp(add: Any) -> None:
    (warning,) = [each for each in said(partial(add, **RUN)) if UNSEEN in each]
    assert warning.endswith("Add a lamp with tag='Run' to the screen.")
    assert "on=" not in warning
    found = said(both(partial(add, **RUN), partial(lamp, "Pump", tag="Run")))
    assert not [each for each in found if UNSEEN in each]


SETS: dict[str, Any] = {"tag": "Command", "lamp": "Fed"}
NOT_LIT = "looks the same while 'Fed' is on and off"


@pytest.mark.parametrize(
    ("add", "advice"),
    [
        (
            partial(button, "Pump", role="stop"),
            "Pass on= with what the button shows while 'Fed' is on",
        ),
        (partial(button, "Pump", role="secondary"), "Pass on= with what the button shows"),
        (partial(button, "Pump", on="Pump", role="stop"), "Pass on= with what the button shows"),
        # A style is for both states.
        (
            partial(button, "Pump", role="stop", style=Style(font=Font("Arial", 18))),
            "Pass on= with what the button shows",
        ),
        (
            partial(button, "Pump", role="stop", action="toggle"),
            "Pass on= with what the button shows",
        ),
        (partial(picture_button, FILE), "Pass two pictures, one as on= and the other as off="),
        (partial(picture_button, on=FILE, off=FILE), "Pass two pictures, one as on= and"),
    ],
)
def test_a_lamp_that_changes_nothing_gets_a_warning(add: Any, advice: str) -> None:
    (warning,) = [each for each in said(partial(add, **SETS)) if NOT_LIT in each]
    assert " has lamp='Fed', and it " in warning
    assert "So the operator cannot see the state of 'Fed'. " in warning
    assert advice in warning and warning.endswith(", or leave lamp= out.")
    # Another lamp for the bit does not give this lamp= a use.
    found = said(both(partial(add, **SETS), partial(lamp, "Fed", tag="Fed")))
    assert len([each for each in found if NOT_LIT in each]) == 1


STOP_LAMP = partial(button, "Pump", role="stop", **SETS)


@pytest.mark.parametrize(
    "add",
    [
        partial(button, "Pump", **SETS),
        partial(STOP_LAMP, on="Pump runs"),
        partial(STOP_LAMP, settings={"on.back_color": 90}),
        partial(STOP_LAMP, settings={"off.text_color": 90}),
        partial(STOP_LAMP, settings={"on.text_blink": True}),
        partial(STOP_LAMP, settings={"on.font": Font("Arial", 18)}),
        partial(picture_button, on=FILE, off=OTHER, **SETS),
        partial(picture_button, FILE, settings={"on.back_color": 90}, **SETS),
        # Without lamp=, there is nothing to see.
        partial(button, "Pump", tag="Command"),
        partial(picture_button, FILE, tag="Command"),
    ],
)
def test_a_lamp_that_the_operator_sees_gets_no_warning(add: Any) -> None:
    assert said(add) == []


def test_a_toggle_in_a_popup_can_have_its_lamp_on_any_screen() -> None:
    def warned(shown: str) -> list[str]:
        def fill() -> None:
            with panel(PANEL_7IN):
                with screen(1, "Pumps"):
                    screen_button("Pump", to="Pump")
                with screen(2, "Lamps"):
                    lamp("Pump", tag=shown)
                with popup(101, "Pump", tag="Show"):
                    button("Pump", **RUN)

        errors, warnings = report(fill)
        assert not errors
        return list(warnings)

    assert warned("Run") == []
    (warning,) = warned("Other")
    assert warning.endswith("or add a lamp with tag='Run' to the window.")


def test_a_theme_can_show_the_state() -> None:
    theme = replace(PLANT_LIGHT, pressed=Colors(0, 15))
    assert said(partial(button, "Pump", **RUN), theme=theme) == []


def test_a_window_shows_the_state_of_its_own_bit() -> None:
    def fill() -> None:
        toggle = partial(button, "Pump", tag="Show", action="toggle")
        with panel(PANEL_7IN) as hmi:
            with screen(1, "Pumps"):
                toggle()
            with popup(101, "Pump", tag="Show"):
                toggle()
        assert hmi.warnings == ()

    fill()


# ---------------------------------------------------------------- a Stop with the role of a state


UNCHECKED = "If this button stops something, pass"


@pytest.mark.parametrize("role", STATES)
@pytest.mark.parametrize(
    "stop",
    [
        partial(button, "Stop", tag="Stop"),
        partial(button, "HALT", tag="Q", action="set_off"),
        partial(button, "Stop pump", tag="Pump_Stop"),
    ],
)
def test_a_stop_with_the_role_of_a_state_gets_a_warning(stop: Any, role: str) -> None:
    (warning,) = said(partial(stop, role=role))
    assert f"has the role '{role}'. {UNCHECKED} role=\"stop\"." in warning


@pytest.mark.parametrize("role", [None, "secondary", "primary", "start", "stop"])
def test_a_stop_without_the_role_of_a_state_gets_no_warning(role: str | None) -> None:
    assert said(partial(button, "Stop", tag="Stop", role=role)) == []


@pytest.mark.parametrize(
    "add",
    [
        partial(button, "Reset", tag="Fault_Reset"),
        partial(button, "Stop reset", tag="Stop"),
        partial(button, "Stop", tag="Pump", action="toggle", on="Runs"),
        # Its color shows the lamp, so `start_or_stop` guesses nothing.
        partial(button, "Stop", tag="Stop", lamp="Stopped"),
    ],
)
def test_another_button_with_the_role_of_a_state_gets_no_warning(add: Any) -> None:
    assert said(partial(add, role="danger")) == []


@pytest.mark.parametrize("role", ["fault", "error", "Fault"])
def test_the_error_about_the_role_of_a_stop_names_stop(role: Any) -> None:
    def problem(text: str) -> str:
        def fill() -> None:
            with panel(PANEL_7IN), screen(1, "Pumps"):
                button(text, tag="Bit", role=role)

        (found,), _ = report(fill)
        return found

    assert f"role is '{role}'. Did you mean 'stop'? Pass one of secondary" in problem("Stop")
    assert f"role is '{role}'. Did you mean 'danger'? Pass one of secondary" in problem("Clear")


# ---------------------------------------------------------------- a Stop below another object


def stacked(*fills: Callable[..., Any]) -> Callable[[], None]:
    def fill() -> None:
        with stack():
            both(*fills)()

    return fill


ALWAYS, RUNNING = (
    partial(button, "Stop", **STOP_BIT),
    partial(button, "S", visible="Run", **STOP_BIT),
)
START = partial(button, "Start", tag="Go", role="start")
RESET = partial(button, "Reset", tag="Reset", role="primary", visible="Fault")
NOT_RUNNING = when("Run", "==", 0)


@pytest.mark.parametrize(
    ("fill", "cover", "advice"),
    [
        (stacked(RESET, ALWAYS), 'button "Reset"', "nothing can lie above it. If the operator"),
        (stacked(RESET, RUNNING), 'button "Reset"', "or give the upper object a visible= that is false while the Stop shows."),
        (stacked(partial(lamp, "L", tag="Fault", visible="Fault"), ALWAYS), 'lamp "L"', "Place the Stop"),
        # It stops something else, or only after a longer press.
        (stacked(partial(button, "S 2", tag="S2", role="stop", visible="Fault"), ALWAYS), "S 2", "Place"),
        (stacked(partial(ALWAYS, press_delay=1, visible="Fault"), ALWAYS), 'button "Stop"', "Place"),
        (
            both(
                partial(RUNNING, at=(0, 0, 160, 80)),
                partial(RESET, at=(100, 0, 160, 80), on_top=True),
            ),
            'button "Reset"',
            "or give the upper object a visible= that is false while the Stop shows.",
        ),
        # The second Stop has a Start above it, so a fault hides both.
        (both(stacked(RESET, ALWAYS), stacked(partial(START, visible="Fault"), ALWAYS)), 'button "Reset"', "Place"),
        # The Start never hides, or it hides together with the Stop.
        (both(partial(ALWAYS, at=(0, 0, 160, 80)), partial(START, at=(0, 0, 160, 80), on_top=True)), 'button "Start"', "Place"),
        (stacked(partial(START, visible="Run"), RUNNING), 'button "Start"', "Place"),
    ],
)  # fmt: skip
def test_a_stop_that_another_object_can_cover_gets_a_warning(
    fill: Any, cover: str, advice: str
) -> None:
    (warning,) = said(fill)
    assert re.search(
        rf'{cover}.* can lie above button "S(top)?" \(Stop\) at .* on screen 1\. ', warning
    )
    assert HIDES in warning and advice in warning


COVERS = {
    "box": box,
    "picture": partial(picture, FILE),
    "button": partial(button, "Go", tag="Go", action="set_on"),
    "lamp": partial(lamp, "Lit", tag="Fault"),
    "text": partial(text, "Level"),
    "number": partial(numeric_display, "Level", tag="Level", digits=3),
}


@pytest.mark.parametrize("among", [False, True], ids=["alone", "among others"])
@pytest.mark.parametrize("visible", [None, "Fault"], ids=["always", "condition"])
@pytest.mark.parametrize("cover", COVERS)
@pytest.mark.parametrize(
    "size", [PANEL_EA3_4IN, PANEL_4IN, PANEL_EA9_8IN], ids=["micro", "cm5", "ea9"]
)
def test_a_covered_stop_always_has_its_own_warning(
    size: PanelSize, cover: str, visible: str | None, among: bool
) -> None:
    def fill() -> None:
        for n in range(5 * among):
            button(f"B{n}", tag=f"B{n}", action="set_on", at=(10 + 90 * n, 10, 80, 60))
        button("Stop", **STOP_BIT, at=(10, 80, 80, 60))
        COVERS[cover](at=(0, 0, 470, 160), visible=visible, on_top=cover not in ("box", "picture"))

    (warning,) = [each for each in said(fill, size=size) if HIDES in each]
    name = "numeric_display" if cover == "number" else cover
    assert re.search(rf': {name}\b.* can lie above button "Stop" \(Stop\) at ', warning)


def _overlap_of(fill: Callable[[], Any], size: PanelSize = PANEL_7IN) -> list[str]:
    return [each for each in said(fill, size=size) if " overlaps " in each]


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN, PANEL_EA9_8IN], ids=["4", "7", "ea9"])
@pytest.mark.parametrize("cover", ["box", "button", "lamp"])
@pytest.mark.parametrize("above", [RESET, partial(picture, FILE, visible="Fault")])
def test_the_warning_about_a_covered_stack_names_its_stop(
    above: Any, cover: str, size: PanelSize
) -> None:
    def fill() -> None:
        with stack(at=(0, 10, 160, 80)):
            above()
            ALWAYS()
        COVERS[cover](at=(100, 0, 120, 100))

    (warning,) = _overlap_of(fill, size)
    assert re.search(
        rf': {cover}\b.* overlaps button "Stop" \(Stop\) at line \d+ by 60 x 80', warning
    )


def test_a_covered_stack_names_its_stop_if_only_a_lower_object_of_another_stack_covers_it() -> None:
    def fill() -> None:
        with stack(at=(0, 0, 160, 80)):
            RESET()
            RUNNING()
        with stack(at=(100, 0, 160, 80)):
            START(visible=NOT_RUNNING)  # It never shows together with the Stop.
            lamp("Lit", tag="Fault")

    (warning,) = _overlap_of(fill)
    assert re.search(r'lamp "Lit" .* overlaps button "S" \(Stop\) at line', warning)


def test_a_warning_that_names_a_stop_also_names_two_other_buttons() -> None:
    def fill(jog: int = 2) -> None:
        with stack(at=(0, 0, 160, 80)):
            button("Jog", tag="Jog", visible=when("Step", "<", jog))
            button("Halt", tag="Stop", role="stop", visible=when("Step", ">", 1))
        with stack(at=(80, 0, 160, 80)):
            button("Go", tag="Go", action="set_on", visible=when("Step", "==", 1))
            lamp("Lit", tag="Lit", visible="Run")

    (warning,) = _overlap_of(fill)
    assert re.search(
        r': lamp "Lit" .* overlaps button "Halt" \(Stop\) at line \d+ by 80 x 80 pixels\. A press where button "Go" '
        r'\(Go\) at line \d+ lies above button "Jog" \(Jog\) at line \d+ works only the upper one\. Move',
        warning,
    )
    (warning,) = _overlap_of(partial(fill, jog=1))  # Then Jog and Go never show together.
    assert 'overlaps button "Halt"' in warning and "A press" not in warning


def test_a_warning_that_names_a_stop_names_the_button_above_it() -> None:
    def fill() -> None:
        with stack(at=(0, 0, 160, 80)):
            RESET()
            button("Halt", tag="Stop", role="stop")
        with stack(at=(80, 0, 160, 80)):
            text("Note", visible="Note")
            button("Go", tag="Go", action="set_on")

    (warning,) = _overlap_of(fill)
    assert re.search(
        r': button "Go" .* overlaps button "Halt" \(Stop\) .*\. A press there works only button "Go" \(Go\) at line \d+\. '
        "Move",
        warning,
    )


def test_a_group_with_a_covered_stop_in_a_stack_has_one_warning() -> None:
    def fill() -> None:
        with group("Pump", at=(0, 0, 300, 200)):
            stacked(RESET, ALWAYS)()
        START(at=(0, 40, 300, 100))

    (warning,) = _overlap_of(fill)
    assert 'overlaps group "Pump" at line' in warning


@pytest.mark.parametrize("upper", ["box", "picture", "button", "lamp", "text"])
@pytest.mark.parametrize("on_top", [False, True])
@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["7", "EA3-T4CL"])
def test_objects_that_are_never_there_together_get_no_warning(
    size: PanelSize, on_top: bool, upper: str
) -> None:
    def fill(visible: Any = NOT_RUNNING) -> None:
        RUNNING(at=(0, 0, 160, 80))
        COVERS[upper](at=(50, 0, 160, 80), visible=visible, on_top=on_top)

    assert said(fill, size=size) == []
    assert said(partial(fill, "Fault"), size=size)


def test_a_group_above_a_stop_has_the_warning_too() -> None:
    def fill() -> None:
        button("Stop", **STOP_BIT, at=(10, 40, 80, 60))
        with group("Pump", at=(0, 0, 300, 200)):
            lamp("Lit", tag="Fault")

    (warning,) = [each for each in said(fill) if HIDES in each]
    assert 'group "Pump"' in warning


def test_the_warning_about_a_covered_stop_names_every_cover() -> None:
    lamps = [partial(lamp, name, tag=name, visible=name) for name in ("Fault", "Manual")]
    (warning,) = said(stacked(*lamps, ALWAYS))
    assert re.search('lamp "Manual".* and lamp "Fault".* can lie above button "Stop"', warning)


@pytest.mark.parametrize(
    "fill",
    [
        # The two never show together.
        stacked(partial(lamp, "Off", tag="Run", visible=NOT_RUNNING), RUNNING),
        # The Stop shows as soon as the Start is hidden.
        stacked(partial(button, "Start", tag="Go", role="start", visible=NOT_RUNNING), ALWAYS),
        stacked(partial(recipe_button, "Go", values={"Go": 1}, role="start", visible="Ready"), ALWAYS),
        stacked(RUNNING, partial(button, "Start", tag="Go", role="start")),
        # The screen has the same Stop beside the stack.
        both(stacked(RESET, ALWAYS), ALWAYS),
        # One of the two stops always.
        stacked(partial(button, "STOP!", visible="Fault", **STOP_BIT), ALWAYS),
        # The operator sees the Stop in the frame, and can press it.
        both(
            partial(ALWAYS, at=(10, 10, 160, 80)),
            partial(box, at=(0, 0, 200, 100), on_top=True, settings={"fill": False}, visible="Fault"),
        ),
        # A line is at most 4 pixels wide.
        both(
            partial(ALWAYS, at=(10, 10, 160, 80)),
            partial(line, at=(0, 50, 200, 1), on_top=True, visible="Fault"),
        ),
        # Without the role, pycmore does not know that it is a Stop.
        stacked(RESET, partial(button, "Stop", tag="Stop")),
    ],
)  # fmt: skip
def test_a_stop_that_the_operator_can_reach_gets_no_warning(fill: Any) -> None:
    assert not [each for each in said(fill) if HIDES in each]


def test_a_start_that_never_hides_covers_the_stop_in_a_window() -> None:
    def fill() -> None:
        with panel(PANEL_7IN):
            with screen(1, "Pumps"):
                screen_button("Pump", to="Pump")
                ALWAYS()
            with popup(101, "Pump", tag="Show"):
                ALWAYS(at=(20, 60, 160, 80))
                START(at=(20, 60, 160, 80), on_top=True)

    errors, warnings = report(fill)
    assert not errors
    assert any('the operator cannot press button "Stop"' in each for each in warnings)


def test_a_covered_stop_in_a_popup_gets_a_warning_without_a_stop_below() -> None:
    def fill() -> None:
        with panel(PANEL_7IN):
            with screen(1, "Pumps"):
                screen_button("Pump", to="Pump")
            with popup(101, "Pump", tag="Show"):
                stacked(RESET, ALWAYS)()

    errors, (warning,) = report(fill)
    assert not errors
    assert HIDES in warning and "on popup 101." in warning


# ---------------------------------------------------------------- a Start and a Stop


def pair(start: Any, stop: Any) -> Callable[[], None]:
    return both(partial(start, role="start"), partial(stop, role="stop"))


STOP = partial(button, "Stop", tag="Run", action="set_off")


@pytest.mark.parametrize(
    ("start", "stop"),
    [
        (partial(button, "Start", tag="Run"), partial(button, "Stop", tag="Run")),
        (partial(button, "Start", tag="Run", action="set_off"), STOP),
        (partial(button, "Start", tag="Run"), partial(button, "S", tag="Run", lamp="Fb", on="T")),
        (partial(recipe_button, "Start", values={"Run": False}), STOP),
        # The recipe also sets a speed.
        (partial(recipe_button, "Start", values={"Run": False, "Speed": 5}), STOP),
        (partial(button, "Start", on="ON", **RUN), partial(button, "Stop", on="ON", **RUN)),
    ],
)
def test_a_start_and_a_stop_that_do_the_same_get_a_warning(start: Any, stop: Any) -> None:
    for screens in (
        (pair(start, stop),),
        (partial(start, role="start"), partial(stop, role="stop")),
    ):
        (warning,) = said(*screens)
        assert SAME in warning and "the Stop does not undo what the Start does" in warning
        assert "Give one of them another tag, action or value." in warning


def in_turns(action: Any) -> Callable[[], None]:
    def fill() -> None:
        with stack():
            button("Stop", tag="Run", role="stop", action=action, visible="Run")
            start: Any = partial(button, "Start", tag="Run", role="start", action=action)
            start(visible=when("Run", "==", 0))

    return fill


@pytest.mark.parametrize(
    "fill",
    [
        pair(partial(button, "Start", tag="Run", action="set_on"), STOP),
        pair(partial(button, "Start", tag="Run_1"), partial(button, "Stop", tag="Run_2")),
        # Both clear the same fault.
        pair(
            partial(recipe_button, "Start", values={"Run": True, "Fault": False}),
            partial(recipe_button, "Stop", values={"Run": False, "Fault": False}),
        ),
        # Without the roles, pycmore does not know which is which.
        both(partial(button, "Start", tag="Run"), partial(button, "Stop", tag="Run")),
        in_turns("toggle"),
        # The PLC changes the state at each press.
        in_turns("momentary_on"),
        in_turns("momentary_off"),
    ],
)
def test_a_start_and_a_stop_that_differ_get_no_warning(fill: Callable[[], Any]) -> None:
    assert said(fill) == []


def test_a_start_and_a_stop_that_take_turns_cannot_both_turn_the_bit_on() -> None:
    (warning,) = said(in_turns("set_on"))
    assert SAME in warning


def test_two_screens_with_the_same_mistake_get_one_warning() -> None:
    fill = pair(partial(button, "Start", tag="Run"), partial(button, "Stop", tag="Run"))
    assert len(said(fill, fill)) == 1


# ---------------------------------------------------------------- the types


@pytest.mark.parametrize(
    ("obj", "effect"),
    [
        (PushButton("B", RECT, tag="Run"), {"Run": Press.TOGGLE}),
        (PushButton("B", RECT), {}),
        (Recipe("R", RECT, tags=("A", "B"), numbers=(3,)), {"A": 3, "B": False}),
        (NumericEntry("N", RECT, tag="Speed"), {"Speed": Press.ANY}),
    ],
)
def test_an_object_says_what_a_press_writes(obj: Any, effect: dict[str, object]) -> None:
    assert obj.press_effect() == effect


def test_the_button_stop_of_a_trend_writes_its_bit() -> None:
    settings: Any = {"record_tag": "Record"}
    tags = [Tag("Record", "Discrete", address="X001", device=Device("click", "A"))]

    def fill(**more: Any) -> None:
        with panel(PANEL_7IN) as hmi, screen(1, "S"):
            trend(tag="Level", limits=(0, 9), settings=settings | {"record_tag": tags[0]} | more)
        (*_, graph) = hmi.screens[0].objects
        assert isinstance(graph, LineTrendGraph) and graph.press_effect() == {}

    fill()
    (error,) = report(partial(fill, **{"buttons.stop": True})).errors
    assert "is 'Record'. The address X001 is read-only in C-more." in error


# ---------------------------------------------------------------- what a call says


def problem(fill: Callable[[], Any]) -> str:
    def build() -> None:
        with panel(PANEL_7IN), screen(1, "S"):
            fill()

    (error,) = report(build).errors
    return error


def test_a_stop_with_a_lamp_has_the_color_of_a_stop_all_the_time() -> None:
    def colors(**options: Any) -> list[tuple[int | None, int | None]]:
        with panel(PANEL_7IN) as hmi, screen(1, "S"):
            button("Stop", tag="Stop", lamp="Run", **options)
        obj: Any = hmi.screens[0].objects[-1]
        return [(state.back_color, state.text_color) for state in (obj.off, obj.on)]

    stop, secondary = PLANT_LIGHT.stop, PLANT_LIGHT.secondary
    assert colors(role="stop") == [(stop.back, stop.text)] * 2
    assert colors()[0] == (secondary.back, secondary.text)


def test_true_is_not_the_number_of_a_word() -> None:
    wrong: Any = True
    error = problem(partial(button, "A", tag="T", action=wrong))
    assert "action is True. Pass one of 'toggle'," in error


def test_the_number_of_a_sound_from_the_library_gets_no_word() -> None:
    def add(sound: Any) -> None:
        button("A", tag="T", settings={"sound": sound})

    error = problem(partial(add, 1))
    assert "Pass 'beep', or leave it out." in error and "sound_library" not in error
    assert said(partial(add, "beep")) == []


# `problem` checks that there is one error, so the number 3 gets no word that a switch refuses too.
@pytest.mark.parametrize("action", ["set_off", "toggle", 3])
def test_a_switch_has_no_other_action(action: Any) -> None:
    error = problem(partial(switch, "S", tag="Run", settings={"action": action}))
    assert "A switch always toggles its tag. For another action, use button()." in error


def test_a_release_delay_of_a_switch_is_an_error() -> None:
    error = problem(partial(switch, "S", tag="Run", settings={"release_delay": 2}))
    assert "has no effect, because only a momentary action has a release delay" in error


def test_a_list_without_edit_cannot_allow_editing() -> None:
    def add(access: Any, **more: Any) -> None:
        recipes = {"Cola": {"Speed": 5}}
        recipe_table_button(
            "Load", sheet="Mix", recipes=recipes, settings={"access": access}, **more
        )

    for more in ({}, {"edit": False}):
        error = problem(partial(add, "edit", **more))
        assert "settings['access'] is 'edit'. edit= is False. Pass edit=True instead." in error
    assert "Use edit= instead." in problem(partial(add, "look", edit=True))
    # `edit=` has no word for this one.
    assert said(partial(add, "look")) == said(partial(add, "load", edit=False)) == []


def test_a_screen_button_writes_no_tag() -> None:
    assert said(partial(screen_button, "B", to=2), partial(text, "Two")) == []
