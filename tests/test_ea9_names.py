"""Test the names that the objects of a screen get, by the rule in the docstring of `pycmore.ea9.build`.

`test_ea9_feel.py` checks the rule for every function.
"""

from __future__ import annotations

from collections.abc import Callable
from itertools import permutations
from typing import Any

import pytest

from pycmore.ea9.build import (
    PANEL_7IN,
    button,
    lamp,
    panel,
    recipe_button,
    recipe_table_button,
    screen,
    selector,
    stack,
    switch,
    text,
    trend,
    valve,
    when,
)
from pycmore.tags import Tag, TagDataType


def names(fill: Callable[[], Any]) -> list[str]:
    """Return the names of the objects that *fill* adds to a screen."""
    with panel(PANEL_7IN) as hmi:
        with screen(1, "Test", title_bar=False):
            fill()
    return [str(obj.name) for obj in hmi.screens[0].objects[1:]]


@pytest.mark.parametrize(
    ("fill", "name"),
    [
        (lambda: button("Start", tag="P1_Start", name="My start"), "My start"),
        (lambda: button("Start", tag="P1_Start"), "PB_P1_Start"),
        (lambda: button("Start", tag=Tag("P1 Start!", TagDataType.DISCRETE)), "PB_P1_Start"),
        (lambda: text("Hello"), "ST_Hello"),
        (lambda: button("x", tag="A" * 50), "PB_" + "A" * 37),
        # The first of several tags.
        (lambda: selector("Mode", tags={"Hand": "H", "Auto": "A"}), "SE_Hand"),
        (lambda: selector("Mode", tags={"Hand": "H", "Auto": "A"}, off="Off"), "SE_Hand"),
        (lambda: valve("V1", closed="V1_Closed", opened="V1_Open"), "VA_V1_Open"),
        (lambda: trend("Oven", tags=["Top", "Bottom"], limits=(0, 9)), "TR_Top"),
        # These tags do not count.
        (lambda: recipe_button("Tea", values={"Heat": 90, "Milk": False}), "RC_Tea"),
        (
            lambda: recipe_table_button("Drinks", sheet="S", recipes={"Tea": {"Heat": 9, "Milk": 1}}),
            "RL_Drinks",
        ),
        (lambda: button("Start", tag="P1_Start", lamp="P1_Run"), "LB_P1_Start"),
        (lambda: text("Hello", visible="P1_Run"), "ST_Hello"),
        (lambda: text("Hello", visible=when("Step", ">=", 3)), "ST_Hello"),
        (
            lambda: trend("Oven", tag="Top", limits=(0, 9), settings={"trigger_tag": "Add"}),
            "TR_Top",
        ),
    ],
)  # fmt: skip
def test_the_name_of_an_object(fill: Callable[[], Any], name: str) -> None:
    assert names(fill) == [name]


def test_another_text_or_another_place_keeps_the_name() -> None:
    def fill() -> None:
        lamp("Pump", tag="P1_Run")
        switch("Light", tag="Light")

    def changed() -> None:
        switch("Licht", tag="Light", on="AN")
        text("Hello")
        lamp("Pumpe", tag="P1_Run")

    assert names(fill) == ["IL_P1_Run", "SW_Light"]
    assert names(changed) == ["SW_Light", "ST_Hello", "IL_P1_Run"]


def test_two_objects_with_one_name_get_a_number_in_the_order_of_the_calls() -> None:
    def fill() -> None:
        button("On", tag="Mode", action="set_on")
        button("Off", tag="Mode", action="set_off")
        lamp("Mode", tag="Mode")
        button("Third", tag="mode")

    # C-more does not tell capital letters from small ones in a name.
    assert names(fill) == ["PB_Mode", "PB_Mode_2", "IL_Mode", "PB_mode_3"]


@pytest.mark.parametrize("order", list(permutations(["On", "Off", "Other"])))
def test_a_number_never_gives_the_name_of_another_tag(order: tuple[str, ...]) -> None:
    calls: dict[str, Callable[[], Any]] = {
        "On": lambda: button("On", tag="Mode", action="set_on"),
        "Off": lambda: button("Off", tag="Mode", action="set_off"),
        "Other": lambda: button("Other", tag="Mode_2"),
    }

    def fill() -> None:
        for each in order:
            calls[each]()

    found = dict(zip(order, names(fill), strict=True))
    first, second = (each for each in order if each != "Other")
    assert found == {first: "PB_Mode", second: "PB_Mode_3", "Other": "PB_Mode_2"}


def test_a_name_from_the_caller_comes_before_the_name_of_a_tag() -> None:
    def fill() -> None:
        button("On", tag="Mode")
        button("Off", tag="Mode_2")
        button("Other", tag="Other", name="PB_Mode")

    assert names(fill) == ["PB_Mode_3", "PB_Mode_2", "PB_Mode"]


def test_the_objects_of_a_stack_have_the_names_of_their_tags() -> None:
    def fill() -> None:
        with stack():
            lamp("Pump 1", tag="Fault", visible="Fault")
            lamp("Pump 1", tag="Run")

    assert sorted(names(fill)) == ["IL_Fault", "IL_Run"]
