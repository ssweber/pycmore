"""Test `visible=`, `when` and `settings=`, which every function that adds an object accepts.

`test_ea9_feel.py` checks that every function accepts them. The tests here use a few functions and
check the problems in detail.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass, replace
from enum import IntEnum
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9 import project
from pycmore.ea9._object import ProjectContents
from pycmore.ea9._schema import COMPARED, DISCRETE, Condition, SoundType
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    ButtonAction,
    LayoutError,
    Panel,
    Popup,
    Screen,
    button,
    lamp,
    language_button,
    numeric_display,
    numeric_entry,
    pages,
    recipe_button,
    recipe_table_button,
    screen_button,
    screen_list,
    selector,
    text,
    text_display,
    text_entry,
    when,
)
from pycmore.ea9.objects import LabelPosition, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report


def added(fill: Any, size: Any = PANEL_7IN) -> list[Any]:
    """Return the objects that *fill* adds to a screen."""
    with Panel(size) as hmi:
        with Screen(1, "Test", title_bar=False):
            fill()
    return list(hmi.screens[0].objects[1:])


def problems(fill: Any) -> list[str]:
    """Return the problems of the screen that *fill* fills, without the place of each call."""
    with pytest.raises(LayoutError) as caught:
        added(fill)
    where = f"{__file__}:{inspect.getsourcelines(fill)[1]}"
    for problem in caught.value.problems:
        assert where in problem, problem
    place = re.compile(r"^.*? at .*?\.py:\d+( \(.*?:\d+\))?: ")
    return [place.sub("", problem) for problem in caught.value.problems]


# The same functions for a type checker, which would reject the values of these tests.
any_button: Any = button
any_lamp: Any = lamp
any_when: Any = when
any_entry: Any = numeric_entry


@dataclass
class Named:
    name: str


# Conditions.


@pytest.mark.parametrize(
    ("comparison", "condition"),
    [
        ("==", Condition.EQUAL),
        ("!=", Condition.NOT_EQUAL),
        ("<", Condition.LESS),
        (">", Condition.GREATER),
        ("<=", Condition.LESS_OR_EQUAL),
        (">=", Condition.GREATER_OR_EQUAL),
    ],
)
def test_each_comparison_of_when(comparison: str, condition: Condition) -> None:
    (obj,) = added(lambda: lamp("L", tag="T", visible=when("Step", comparison, 3)))

    assert obj.visibility == Visibility(True, "Step", condition, 3)


def test_a_tag_alone_means_that_the_bit_is_on() -> None:
    def fill() -> None:
        lamp("A", tag="T", visible="Fault")
        lamp("B", tag="T", visible=Named("Fault"))
        lamp("C", tag="T", visible=when("Fault"))
        lamp("D", tag="T", visible=when(Named("Fault"), "==", 1))

    expected = Visibility(True, "Fault", Condition.EQUAL, 1)
    assert [obj.visibility for obj in added(fill)] == [expected] * 4


def test_without_visible_an_object_always_shows() -> None:
    def fill() -> None:
        lamp("A", tag="T")
        lamp("B", tag="T", visible=None)

    assert [obj.visibility for obj in added(fill)] == [Visibility()] * 2


@pytest.mark.parametrize(
    ("visible", "problem"),
    [
        (5, "visible is 5. Pass a tag, or a condition such as when('Step', '>=', 3)."),
        (True, "visible is True. Pass a tag, or a condition"),
        ("", "visible is ''. Pass the name of a tag."),
        (any_when(5), "visible is when(5, '==', 1). Pass a tag, or a condition"),
        (
            any_when("Step", "=>", 3),
            "visible is when('Step', '=>', 3). The comparison must be one of ==, !=, <, >, <=, >=.",
        ),
        (any_when("Step", ["=="], 3), "The comparison must be one of"),
        (any_when("Step", ">", "3"), "The value is '3'. Pass a finite number"),
        (any_when("Step", ">", float("nan")), "The value is nan. Pass a finite number"),
        (any_when("Step", ">", 10**5000), "The value is <a number with over 4300 digits>."),
    ],
    ids=lambda value: None,
)
def test_a_condition_that_is_not_allowed(visible: Any, problem: str) -> None:
    (found,) = problems(lambda: any_lamp("L", tag="T", visible=visible))

    assert problem in found


def test_write_ea9_checks_the_tag_of_a_condition() -> None:
    def fill() -> None:
        text("Fault", visible="Fault")
        text("Gone", visible="Gone")

    with Panel(PANEL_7IN) as hmi, Screen(1):
        fill()
    tags = {"Fault": Tag("Fault", TagDataType.ASCII_STRING, data_count=2)}

    fault, gone = project._screen_problems(hmi.screens, tags)  # noqa: SLF001
    assert "visible is 'Fault', a tag of the type Ascii_String. Pass a Discrete" in fault
    assert "visible is 'Gone'. There is no tag with that name" in gone


@pytest.mark.parametrize("data_type", COMPARED.types - DISCRETE.types)
def test_a_tag_alone_must_be_discrete(data_type: TagDataType) -> None:
    def fill() -> None:
        text("Alone", visible="N")
        text("Compared", visible=when("N"))
        text("Too", visible=when("N", "==", 1))

    with Panel(PANEL_7IN) as hmi, Screen(1):
        fill()

    (problem,) = project._screen_problems(hmi.screens, {"N": Tag("N", data_type)})  # noqa: SLF001
    assert 'text "Alone" at ' in problem
    assert "visible is 'N', a tag of the type" in problem
    assert problem.endswith('pass a condition, such as when("N", "==", 1).')
    assert not list(
        project._screen_problems(hmi.screens, {"N": Tag("N", TagDataType.DISCRETE)})  # noqa: SLF001
    )


def test_a_replaced_condition_can_compare_a_number() -> None:
    (obj,) = added(lambda: lamp("L", tag="T", visible="B"))
    changed = replace(obj.visibility, tag="N", condition=Condition.GREATER, value=3)
    tags = {"N": Tag("N", TagDataType.SIGNED_INT_16), "T": Tag("T", TagDataType.DISCRETE)}
    screens = [ea9_objects.Screen(1, "S", (replace(obj, visibility=changed),))]

    assert not list(project._screen_problems(screens, tags))  # noqa: SLF001


@pytest.mark.parametrize(
    ("data_type", "comparison", "value", "problem"),
    [
        ("Signed_int_16", "==", 3.5, "which holds whole numbers. Pass a whole number."),
        ("Discrete", "==", 2, "which holds 0 to 1. So the comparison is never true."),
        ("Discrete", "!=", 2, "always true"),
        ("Signed_int_16", ">", 99999, "which holds -32768 to 32767. So the comparison is never"),
        ("Signed_int_16", ">", 32767, "never true"),
        ("Signed_int_16", ">", 32766, None),
        ("Signed_int_16", "<", -32768, "never true"),
        ("Signed_int_16", "<", 32768, "always true"),
        ("Signed_int_16", ">=", -32768, "always true"),
        ("Signed_int_16", ">=", 32767, None),
        ("Unsigned_int_16", "==", -1, "never true"),
        ("Unsigned_int_16", ">=", 1, None),
        ("Unsigned_int_16", "<=", 65535, "always true"),
        ("Unsigned_int_16", "<=", 0, None),
        ("BCD_int_16", "==", 10000, "which holds 0 to 9999."),
        ("Unsigned_int_32", "==", 2**32 - 1, None),
        ("Signed_int_32", "==", 2**31, "never true"),
        ("BCD_int_32", "<=", 99999998, None),
    ],
)
def test_a_comparison_that_never_changes_is_refused(
    data_type: str, comparison: str, value: float, problem: str | None
) -> None:
    (obj,) = added(lambda: text("A", visible=when("N", comparison, value)))
    tags = {"N": Tag("N", TagDataType(data_type))}
    found = list(project._screen_problems([ea9_objects.Screen(1, "S", (obj,))], tags))  # noqa: SLF001

    if problem is None:
        assert not found
    else:
        (only,) = found
        assert f"visible.value is {value}. The tag 'N' is of the type {data_type}" in only
        assert problem in only


BITS = {name: Tag(name, TagDataType.DISCRETE) for name in ("T", "B")}


@pytest.mark.parametrize(
    ("comparison", "value", "bit"),
    [
        ("==", 1, 1),
        ("==", 0, 0),
        ("!=", 1, 0),
        ("!=", 0, 1),
        ("<", 1, 0),
        (">", 0, 1),
        ("<=", 0, 0),
        (">=", 1, 1),
    ],
)
def test_write_ea9_writes_a_comparison_with_a_bit_as_equal_to_on_or_off(
    comparison: str, value: float, bit: int
) -> None:
    objects = added(lambda: lamp("L", tag="T", visible=when("B", comparison, value)))
    screens = [ea9_objects.Screen(1, "S", tuple(objects))]
    assert not list(project._screen_problems(screens, BITS))  # noqa: SLF001

    contents = ProjectContents(BITS, (1,))
    fitted: Any = project._fitted(screens[0], contents).objects[0]  # noqa: SLF001
    assert fitted.visibility == Visibility(True, "B", Condition.EQUAL, bit)


def test_write_ea9_keeps_a_comparison_with_a_number() -> None:
    tags = BITS | {"B": Tag("B", TagDataType.SIGNED_INT_16)}
    objects = tuple(added(lambda: lamp("L", tag="T", visible=when("B", "!=", 1))))
    fitted = project._fitted(ea9_objects.Screen(1, "S", objects), ProjectContents(tags, (1,)))  # noqa: SLF001

    assert fitted.objects == objects


@pytest.mark.parametrize(
    ("condition", "value", "bit"),
    [(Condition.NOT_EQUAL, 1, 0), (Condition.NOT_EQUAL, None, 0), (Condition.GREATER, 0, 1)],
)
def test_a_dataclass_cannot_compare_a_bit_with_another_comparison_than_equal(
    condition: Condition, value: float | None, bit: int
) -> None:
    (obj,) = added(lambda: numeric_entry("N", tag="N", settings={"object_style": "no_keypad"}))
    group: dict[str, Any] = {"enabled": True, "tag": "B", "condition": condition, "value": value}
    obj = replace(obj, visibility=Visibility(**group), focus=replace(obj.focus, **group))
    tags = BITS | {"N": Tag("N", TagDataType.SIGNED_INT_16)}

    found = list(project._screen_problems([ea9_objects.Screen(1, "S", (obj,))], tags))  # noqa: SLF001
    assert len(found) == 2
    for name, problem in zip(("visibility", "focus"), sorted(found, reverse=True), strict=True):
        assert (
            f"{name}.condition is {condition.name.lower()!r}. The tag 'B' is of the type Discrete"
            in problem
        )
        assert f"Set {name}.condition to 'equal' and {name}.value to {bit}." in problem


@pytest.mark.parametrize(
    ("condition", "result"), [(Condition.GREATER, "never"), (Condition.LESS_OR_EQUAL, "always")]
)
def test_a_comparison_with_a_bit_and_no_value_counts_as_one(
    condition: Condition, result: str
) -> None:
    (obj,) = added(lambda: numeric_entry("N", tag="N", settings={"object_style": "no_keypad"}))
    group: dict[str, Any] = {"enabled": True, "tag": "B", "condition": condition}
    obj = replace(obj, visibility=Visibility(**group), focus=replace(obj.focus, **group))
    tags = BITS | {"N": Tag("N", TagDataType.SIGNED_INT_16)}

    found = list(project._screen_problems([ea9_objects.Screen(1, "S", (obj,))], tags))  # noqa: SLF001
    assert len(found) == 2
    for problem in found:
        assert "value is None, and C-more then uses 1. The tag 'B' is of the type" in problem
        assert f"So the comparison is {result} true." in problem


def test_the_comparison_of_a_focus_is_checked_while_it_is_on() -> None:
    settings = {
        "object_style": "no_keypad",
        "focus.enabled": True,
        "focus.tag": "B",
        "focus.value": 2,
    }
    (obj,) = added(lambda: numeric_entry("N", tag="N", settings=settings))
    off = replace(obj, focus=replace(obj.focus, enabled=False))
    tags = {"N": Tag("N", TagDataType.SIGNED_INT_16), "B": Tag("B", TagDataType.DISCRETE)}

    (problem,) = project._screen_problems([ea9_objects.Screen(1, "S", (obj,))], tags)  # noqa: SLF001
    assert "focus.value is 2. The tag 'B' is of the type Discrete" in problem
    assert not list(project._screen_problems([ea9_objects.Screen(1, "S", (off,))], tags))  # noqa: SLF001


def test_two_objects_in_the_same_place_need_on_top_if_both_can_show() -> None:
    place = (0, 0, 100, 80)

    def fill(on_top: bool, visible: Any) -> None:
        lamp("A", tag="T", at=place, visible=when("Step", "==", 1))
        lamp("B", tag="T", at=place, visible=visible, on_top=on_top)

    errors, (found,) = report(lambda: added(lambda: fill(False, "Fault")))
    assert errors == () and "overlaps" in found
    assert report(lambda: added(lambda: fill(True, "Fault"))) == ((), ())
    for on_top in (False, True):
        assert report(lambda on=on_top: added(lambda: fill(on, when("Step", "==", 2)))) == ((), ())


# Settings.


def test_settings_reach_every_kind_of_field() -> None:
    settings = {
        "press_delay": 3,
        "on.text_blink": True,
        "off.back_color": 5,
        "label": "Above",
        "description": "two\nlines",
        "sound": SoundType.BEEP,
        "visibility.enabled": True,
        "visibility.tag": "Fault",
    }
    (obj,) = added(lambda: button("Go", tag="T", settings=settings))

    assert (obj.press_delay, obj.press_delay_seconds, obj.sound) == (True, 3, SoundType.BEEP)
    assert (obj.on.text_blink, obj.on.text, obj.off.back_color) == (True, "Go", 5)
    # The theme does not change the color, and it gives the label its colors.
    assert (obj.label.text, obj.label.text_color) == ("Above", 2)
    assert obj.description == "two\r\nlines"
    assert obj.visibility == Visibility(True, "Fault")
    assert obj.name == "PB_T"


def test_a_text_of_the_settings_can_have_nine_languages() -> None:
    words = ("a\nb", *"bcdefghi")
    settings = {"label": words}
    (obj,) = added(lambda: button("Go", tag="T", settings=settings))

    assert obj.label.text == ("a\r\nb", *"bcdefghi")


def test_settings_can_move_a_label() -> None:
    settings = {"label.position": LabelPosition.BOTTOM}
    (obj,) = added(lambda: lamp("L", tag="T", settings=settings))

    assert obj.label.position is LabelPosition.BOTTOM


def test_settings_that_depend_on_each_other_are_set_together() -> None:
    settings = {"fractional_digits": 5, "total_digits": 6}
    (obj,) = added(lambda: numeric_display("N", tag="T", settings=settings))

    assert (obj.fractional_digits, obj.total_digits) == (5, 6)
    # The data type of the tag decides the digits, so `decimals` leaves `total_digits` free.
    settings = {"total_digits": 8}
    (obj,) = added(lambda: numeric_display("N", tag="T", decimals=5, settings=settings))

    assert (obj.fractional_digits, obj.total_digits) == (5, 8)


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        (
            [("locked", True)],
            "settings is [('locked', True)]. Pass a mapping of paths to values, as "
            '{"locked": True}.',
        ),
        (
            {"off.text": "Stop"},
            "settings['off.text'] sets a field that text= decides. Use text= instead.",
        ),
        (
            {"on.text": "Stop"},
            "settings['on.text'] sets a field that text= decides. Use on= instead.",
        ),
        ({"tag": "Other"}, "settings['tag'] sets a field that tag= decides. Use tag= instead."),
        ({"action": ButtonAction.TOGGLE}, "sets a field that action= decides."),
        ({"name": "PB"}, "settings['name'] has no effect. Pass name= instead."),
        (
            {"press_dely": 2},
            "settings['press_dely'] is not a setting. Did you mean 'press_delay' or",
        ),
        ({"text_blink": True}, "Did you mean 'on.text_blink' or 'off.text_blink'?"),
        ({"on.colour": 1}, "settings['on.colour'] is not a setting."),
        (
            {"visibility": Visibility()},
            "It is a group of settings. Set one of 'visibility.enabled', 'visibility.tag', "
            "'visibility.condition', 'visibility.value'.",
        ),
        ({"rect": None}, "The layout sets the rectangle. Use width=, height= or at=."),
        (
            {"extra": ()},
            "settings['extra'] is not a setting. "
            '"Screen settings API" in the docs of pycmore lists the settings of button.',
        ),
        ({5: True}, 'settings[5] is not a setting. "Screen settings API" in the docs'),
        (
            {"press_delay": True},
            "settings['press_delay'] is True. Pass a number of seconds. C-more has the times 0.5 to "
            "10, in steps of 0.5.",
        ),
        (
            {"object_style": "no_keypad"},
            "settings['object_style'] is not a setting. Use look= instead, or 'look' in settings.",
        ),
        ({"press_delay_seconds": 2}, "Use press_delay= instead, or 'press_delay' in settings."),
        ({"release_delay_seconds": 2}, "is not a setting. Use 'release_delay' instead."),
        ({"release_delay": True}, "settings['release_delay'] is True. Pass a number of seconds."),
        ({"label.shown": True}, "Use label= instead, or 'label' in settings."),
        ({"label.text": "Pump"}, "Use label= instead, or 'label' in settings."),
        ({"label.position": "top"}, "has no effect, because label is not set. Pass label= too."),
        ({"locked": None}, "settings['locked'] is None. Pass True or False."),
        ({"on.back_color": 200}, "settings['on.back_color'] is 200. It must be 0 to 127."),
        (
            {"description": "x" * 399 + "\n"},
            "It has 401 characters. The most is 400. A line break counts as two characters.",
        ),
        ({"visibility.tag": Named("T")}, "Pass the name of a tag."),
    ],
    ids=lambda value: None,
)
def test_settings_that_are_not_allowed(settings: Any, problem: str) -> None:
    (found,) = problems(lambda: any_button("Go", tag="T", settings=settings))

    assert problem in found


def test_a_path_of_the_visibility_is_free_only_without_visible() -> None:
    settings = {"visibility.value": 0}
    (problem,) = problems(lambda: lamp("L", tag="T", visible="Fault", settings=settings))

    assert "settings['visibility.value'] sets a field that visible= decides." in problem


@pytest.mark.parametrize(
    ("arguments", "settings", "problem"),
    [
        # The limits need the digits before the point, so a fraction would take one of them.
        (
            {"limits": (0, 1800)},
            {"fractional_digits": 1},
            "settings['fractional_digits'] sets a field that limits= decides. Use decimals= "
            "instead.",
        ),
        (
            {"limits": (0, 100), "decimals": 0},
            {"fractional_digits": 2},
            "sets a field that decimals= decides. Use decimals= instead.",
        ),
        ({"decimals": 0}, {"fractional_digits": 1}, "that decimals= decides."),
        ({"digits": 5}, {"total_digits": 8}, "that digits= decides. Use digits= instead."),
    ],
)
def test_settings_cannot_contradict_a_calculation(
    arguments: Any, settings: Any, problem: str
) -> None:
    (found,) = problems(lambda: any_entry("N", tag="T", settings=settings, **arguments))

    assert problem in found


@pytest.mark.parametrize(
    ("settings", "switch"),
    [
        ({"visibility.value": 3, "press_delay": 2}, "visibility.enabled"),
        ({"visibility.tag": "Fault"}, "visibility.enabled"),
    ],
)
def test_a_setting_whose_switch_is_off_has_no_effect(settings: Any, switch: str) -> None:
    (problem,) = problems(lambda: button("Go", tag="T", settings=settings))

    assert (
        f"has no effect, because {switch} is not on. Add '{switch}': True to settings." in problem
    )


def test_the_switch_of_a_group_can_come_from_an_argument_or_the_settings() -> None:
    def fill() -> None:
        lamp("L", tag="T", settings={"label.back_color": 5})
        numeric_entry("N", tag="T", limits=(0, 50))
        numeric_entry("M", tag="T", settings={"scaling.enabled": True, "scaling.plc1": 1})

    assert len(added(fill)) == 3


@pytest.mark.parametrize("path", ["range.maximum", "scaling.plc1", "focus.value"])
def test_each_group_of_an_entry_has_its_switch(path: str) -> None:
    settings = {"object_style": "no_keypad", path: 1}
    (problem,) = problems(lambda: numeric_entry("N", tag="T", settings=settings))

    assert f"because {path.partition('.')[0]}.enabled is not on" in problem


@pytest.mark.parametrize("add", [numeric_entry, text_entry])
def test_an_entry_with_a_keypad_has_no_focus(add: Any) -> None:
    """C-more 9.03 shows the group Object Focus of such a text entry in gray."""
    settings = {"focus.enabled": True, "focus.tag": "B"}
    found = problems(lambda: add("N", tag="T", settings=settings))

    assert len(found) == 2
    assert all("set object_style to 'no_keypad'" in problem for problem in found)
    assert added(lambda: add("N", tag="T", settings={"focus.enabled": False}))
    (obj,) = added(lambda: add("N", tag="T", settings=settings | {"object_style": "no_keypad"}))
    assert not list(obj.ignored_problems())
    assert list(replace(obj, object_style=None).ignored_problems())


@pytest.mark.parametrize("add", [numeric_entry, text_entry])
def test_an_entry_for_an_input_device_has_no_keypad(add: Any) -> None:
    keypad = 11005 if add is text_entry else 11402
    assert added(lambda: add("N", tag="T", settings={"keypad": keypad}))
    (obj,) = added(lambda: add("N", tag="T", settings={"object_style": "no_keypad"}))
    assert not list(obj.ignored_problems())
    settings = {"object_style": "no_keypad", "keypad": keypad}
    (problem,) = problems(lambda: add("N", tag="T", settings=settings))
    assert "settings['keypad'] has no effect, because object_style is 'no_keypad'" in problem
    assert list(replace(obj, keypad=keypad).ignored_problems())


@pytest.mark.parametrize("kind", [TagDataType.FLOATING_PT_32, TagDataType.SIGNED_INT_16])
@pytest.mark.parametrize("keypad", [0, 11004, 11402])
def test_a_keypad_for_an_input_device_is_one_problem(
    keypad: int, kind: TagDataType, tmp_path: Path
) -> None:
    (obj,) = added(lambda: numeric_entry("N", tag="T", settings={"object_style": "no_keypad"}))
    screens = [ea9_objects.Screen(1, "One", (replace(obj, keypad=keypad),))]
    with pytest.raises(ValueError, match=f"keypad is {keypad}. It has no effect") as caught:
        write_ea9(tmp_path / "a.eap9", screens, [Tag("T", kind)])
    assert str(caught.value).count("keypad is") == 1
    assert "Pass one of" not in str(caught.value)


def test_an_entry_for_an_input_device_on_a_float_tag_is_written() -> None:
    """`write_ea9` gives it the keypad for such a tag, and must not refuse its own value."""
    (obj,) = added(lambda: numeric_entry("N", tag="T", settings={"object_style": "no_keypad"}))
    tags = {"T": Tag("T", TagDataType.FLOATING_PT_32)}
    fitted = obj.fitted(ProjectContents(tags, {1}))
    assert fitted.keypad == 11404
    assert not list(fitted.ignored_problems())


def test_each_wrong_setting_is_a_problem() -> None:
    settings = {"tag": "T", "locked": 1, "no_such": 1}

    assert len(problems(lambda: lamp("L", tag="T", settings=settings))) == 3


def test_settings_that_do_not_fit_together() -> None:
    settings = {"fractional_digits": 5}
    (alone,) = problems(lambda: numeric_entry("N", tag="T", digits=4, settings=settings))
    settings = {"total_digits": 1}
    (other,) = problems(lambda: numeric_display("N", tag="T", decimals=2, settings=settings))

    assert alone == (
        "settings['fractional_digits'] is 5. It must be at most total_digits, which is 4."
    )
    assert other == (
        "With these settings, fractional_digits does not fit. It must be at most total_digits, "
        "which is 1."
    )


# The small panel.


def test_the_4_inch_panel_is_480_x_272() -> None:
    (obj,) = added(lambda: button("Go", tag="T", grow=1), PANEL_4IN)

    assert (PANEL_4IN.width, PANEL_4IN.height) == (480, 272)
    assert (obj.rect.right, obj.rect.bottom) == (480 - 8, 272 - 8)


# A member of an `IntEnum` in place of a number.


class Step(IntEnum):
    FILL = 1
    HEAT = 2


def _linked(first: Any, second: Any) -> None:
    with Screen(first, "A", next=second):
        pass
    with Screen(second, "B", back=first):
        pass


def _window(first: Any, second: Any, *, several: bool) -> None:
    with Screen(first, "A"):
        pass
    with Popup(second, "B", tag="Show", over=[first] if several else first):
        pass


def _pages(first: Any, _: Any) -> None:
    for _item in pages("P", ["A", "B"], per_screen=1, start=first):
        text("T")


def _on_a_screen(add: Any) -> Any:
    def fill(first: Any, second: Any) -> None:
        with Screen(1, "A"):
            add(first, second)
        with Screen(2, "B"):
            pass

    return fill


WITH_NUMBERS: dict[str, Any] = {
    "states of text_display": _on_a_screen(
        lambda a, b: text_display("T", tag="N", states={a: "A", b: "B"})
    ),
    "roles": _on_a_screen(
        lambda a, b: text_display("T", tag="N", states={1: "A", 2: "B"}, roles={b: "danger"})
    ),
    "states of selector": _on_a_screen(
        lambda a, b: selector("T", tag="N", states={a: "A", b: "B"})
    ),
    "when": _on_a_screen(lambda a, b: text("T", visible=when("N", "==", b))),
    "recipe_button": _on_a_screen(lambda a, b: recipe_button("T", values={"N": b, "M": a})),
    "recipe_table_button": _on_a_screen(
        lambda a, b: recipe_table_button("T", sheet="S", recipes={"R": {"N": b, "M": a}})
    ),
    "screen_button": _on_a_screen(lambda a, b: screen_button("T", to=b)),
    "language_button": _on_a_screen(lambda a, b: language_button("T", language=b)),
    "screen_list": _on_a_screen(lambda a, b: screen_list(to=[a, b])),
    "screen, back and next": _linked,
    "popup and over": lambda a, b: _window(a, b, several=False),
    "over with a list": lambda a, b: _window(a, b, several=True),
    "pages": _pages,
}


@pytest.mark.parametrize("name", WITH_NUMBERS)
def test_a_member_of_an_int_enum_counts_as_its_number(name: str) -> None:
    def screens(first: Any, second: Any) -> str:
        with Panel(PANEL_7IN) as hmi:
            WITH_NUMBERS[name](first, second)
        return repr(hmi.screens)

    # `repr` writes a member as `<Step.FILL: 1>`, so this also finds a member that is left.
    assert screens(Step.FILL, Step.HEAT) == screens(1, 2)


def test_an_error_about_a_member_shows_its_number() -> None:
    any_display: Any = text_display
    texts, roles = {Step.FILL: "A", Step.HEAT: None}, {Step.HEAT: "danger"}

    (found,) = problems(lambda: any_display("A", tag="N", states=texts))
    assert found == "states has None for 2. Pass a string."
    (found,) = problems(lambda: any_display("A", tag="N", states={1: "A"}, roles=roles))
    assert found.endswith("It has 2, which is not a number of states.")
    (found,) = problems(lambda: text("A", visible=any_when("N", "=>", Step.HEAT)))
    assert found.startswith("visible is when('N', '=>', 2).")
