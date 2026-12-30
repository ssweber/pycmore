"""Check what a person sees who writes a screen for the first time and makes a mistake.

Each mistake must be named at the line of the call, in the words and units of the caller, before
C-more sees the file. No mistake may end in a traceback from inside pycmore.
"""

from __future__ import annotations

import contextlib
import re
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import micro, objects, project
from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._calls import KINDS
from pycmore.ea9._checks import needed_tag_problems
from pycmore.ea9._fonts import MICRO_FONTS, Font
from pycmore.ea9._micro import IN_PARTS, TYPES
from pycmore.ea9._object import StyledObject, Visibility, get_field, with_fields
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Choice,
    Condition,
    Each,
    FillEffect,
    Frame,
    Prop,
    Rule,
    Seconds,
    TagRef,
    listed,
)
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    Panel,
    Screen,
    alarm_list,
    bar,
    box,
    button,
    column,
    gauge,
    grid,
    group,
    lamp,
    line,
    numeric_display,
    numeric_entry,
    picture,
    row,
    screen_button,
    selector,
    slider,
    switch,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    trend,
    up_down,
    when,
)
from pycmore.ea9.kinds import CLASSES, NumberFormat
from pycmore.ea9.kinds.meters import BandSource
from pycmore.ea9.kinds.trends import SampleBy
from pycmore.ea9.objects import EntryStyle, PushButton
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType

from .ea9_reports import CUT, report
from .ea9_types import TABLE, choices
from .test_ea9_feel import SHORTEST, _add, _good
from .test_ea9_images import png

# Many screens here are wrong on purpose, so their warnings are expected. `report` still collects them.
pytestmark = pytest.mark.filterwarnings("ignore::pycmore.ea9.build.LayoutWarning")

RECT = Rect(10, 20, 300, 200)
BIT = Tag("Bit", TagDataType.DISCRETE)
WORD = Tag("Word", TagDataType.SIGNED_INT_16)
COUNT = Tag("Count", TagDataType.UNSIGNED_INT_16)
FLOAT = Tag("Float", TagDataType.FLOATING_PT_32)
# A small picture, because pycmore reads and resizes it in each call.
_FOLDER = tempfile.TemporaryDirectory(prefix="pycmore-")  # Python deletes it at the end.
LOGO = Path(_FOLDER.name) / "logo.png"
LOGO.write_bytes(png(70, 50, 8, 2, (b"\0" + bytes((0, 128, 0)) * 70) * 50))
NAME = Tag("Name", TagDataType.ASCII_STRING, data_count=10)

needs_jet = pytest.mark.skipif(sys.platform != "win32", reason="the tag database needs Jet")


def single(rule: Rule) -> Rule:
    return rule.rule if isinstance(rule, Each) else rule


def problems(fill: Callable[[], object], size: Any = PANEL_7IN) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught, Panel(size), Screen(1, "Test"):
        fill()
    return caught.value.problems


def said_about(fill: Callable[[], object], size: Any = PANEL_7IN) -> tuple[str, ...]:
    """Return the errors and then the warnings of a screen."""

    def build_screen() -> None:
        with Panel(size), Screen(1, "Test"):
            fill()

    errors, found = report(build_screen)
    return (*errors, *found)


def added(fill: Callable[[], object]) -> Any:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        fill()
    return hmi.screens[0].objects[-1]


# The tags that each type needs

NEEDS = [
    pytest.param(cls, prop, single(prop.rule), id=f"{name}-{prop.path}")
    for name, cls in CLASSES.items()
    for prop in cls.SETTINGS
    if isinstance(single(prop.rule), TagRef)
]
# The shapes can have no bit, and an `up_down` without a read tag shows the tag that it writes.
# `problems` of the two types of a `selector` checks the number of their tags. That of a recipe checks that each
# value that the button copies has a tag.
OPTIONAL = {("RadioButton", "tags"), ("TriStateSwitch", "tags"), ("IncDecValue", "read_tag")}
OPTIONAL |= {(name, "tag") for name in ("Circle", "Line", "Rectangle")} | {
    ("Recipe", "source_tags")
}


def switched_on(cls: type[StyledObject], switch: str) -> StyledObject:
    """Return an object of *cls* with no tag, and with the setting at *switch* on."""
    obj: Any = cls("X", RECT)
    if hasattr(obj, "object_style") and switch == "focus.enabled":
        obj = replace(obj, object_style=EntryStyle.NO_KEYPAD)  # It has no effect with a keypad.
    on: Any = {"sample_by": SampleBy.TAG, "source": BandSource.TAG}
    on = on.get(switch.rpartition(".")[2], True)
    if switch.endswith(".source"):
        obj = with_fields(obj, {f"{switch.partition('.')[0]}.enabled": True})
    return with_fields(obj, {switch: on})


@pytest.mark.parametrize(("cls", "prop", "rule"), NEEDS)
def test_each_tag_says_when_an_object_needs_it(cls: Any, prop: Prop, rule: TagRef) -> None:
    if rule.needed is False:
        assert (cls.__name__, prop.path) in OPTIONAL
        return
    assert rule.needed is not None, "A type must say when it needs its tag."
    obj = cls("X", RECT)
    if isinstance(rule.needed, str):
        assert prop.path not in [path for path, _, _ in obj.missing_tags()]
        obj = switched_on(cls, rule.needed)
    assert prop.path in [path for path, _, _ in obj.missing_tags()]

    found = list(project._screen_problems([objects.Screen(1, "One", (obj,))], {}))  # noqa: SLF001
    (problem,) = [text for text in found if f"{prop.path} is None. Pass a" in text]
    assert f"{cls.__name__} 'X'" in problem
    if isinstance(rule.needed, str):
        assert f"{rule.needed} is " in problem

    value: Any = ("Tag",) if isinstance(prop.rule, Each) else "Tag"
    given = with_fields(obj, {prop.path: value})
    assert prop.path not in [path for path, _, _ in given.missing_tags()]
    # The reader takes what C-more wrote, also without the tag.
    assert not [text for text in needed_tag_problems(given) if f"{prop.path} is None" in text]


OPTIONS: list[tuple[Callable[..., Any], str, str]] = [
    (numeric_entry, "use_display_tag", "display_tag"),
    (numeric_entry, "use_decimal_point_tag", "decimal_point_tag"),
    (numeric_display, "use_decimal_point_tag", "decimal_point_tag"),
    (numeric_entry, "notification.enabled", "notification.tag"),
    (numeric_entry, "notification.enabled", "notification.handshake_tag"),
]


@pytest.mark.parametrize(("add", "switch", "path"), OPTIONS)
def test_a_call_names_the_option_that_needs_a_tag(add: Any, switch: str, path: str) -> None:
    found = problems(lambda: add("N", tag="Word", settings={switch: True}))

    (problem,) = [text for text in found if f"Add '{path}' to settings." in text]
    assert f"settings['{switch}'] is True. It needs a tag." in problem
    assert "test_ea9_first_use.py:" in problem


@pytest.mark.parametrize(("add", "switch", "path"), OPTIONS)
def test_a_tag_for_an_option_that_is_off_has_no_effect(add: Any, switch: str, path: str) -> None:
    (problem,) = problems(lambda: add("N", tag="Word", settings={path: "Other"}))

    assert f"settings['{path}'] has no effect, because {switch} is not on." in problem


def test_an_object_that_shows_on_a_condition_needs_the_tag() -> None:
    (problem,) = problems(lambda: text("T", settings={"visibility.enabled": True}))

    assert "settings['visibility.enabled'] is True. It needs a tag." in problem
    assert "pass visible= instead" in problem


# A tag can be a Tag

FITS = {"tag": WORD, "lamp": BIT}


@pytest.mark.parametrize(
    ("fill", "path", "name"),
    [
        (lambda: button("B", tag=BIT), "tag", "Bit"),
        (lambda: button("B", tag="Other", lamp=BIT), "lamp", "Bit"),
        (lambda: text("T", visible=BIT), "visibility.tag", "Bit"),
        (lambda: text("T", visible=when(WORD, ">", 3)), "visibility.tag", "Word"),
        (lambda: selector("S", tags={BIT: "Hand", "Auto": "Auto"}), "tags", ("Bit", "Auto")),
        (
            lambda: numeric_entry(
                "N", tag=WORD, settings={"use_display_tag": True, "display_tag": FLOAT}
            ),
            "display_tag",
            "Float",
        ),
    ],
)
def test_a_tag_can_be_a_tag(fill: Any, path: str, name: object) -> None:
    assert get_field(added(fill), path) == name


def test_the_type_of_a_tag_is_checked_with_the_layout() -> None:
    def fill() -> None:
        button("Start", tag=WORD)
        button("Run", tag=BIT, lamp=FLOAT)
        text("Late", visible=NAME)
        text("Never", visible=when(BIT, "==", 7))

    start, run, late, never = problems(fill)
    assert "tag is 'Word', a tag of the type Signed_int_16. Pass a Discrete tag." in start
    assert "lamp is 'Float', a tag of the type Floating_PT_32." in run
    assert "visible is 'Name', a tag of the type Ascii_String." in late
    assert "visible.value is 7" in never
    assert len({re.search(r"\.py:(\d+)", found)[1] for found in (start, run, late, never)}) == 4  # ty: ignore[not-subscriptable]


def test_a_type_checks_a_tag_that_it_knows_with_the_layout() -> None:
    fill = lambda: numeric_entry("N", tag=WORD, limits=(0, 40000))  # noqa: E731
    (problem,) = problems(fill)

    assert "N" in problem and "test_ea9_first_use.py:" in problem and "40000" in problem
    # Without the type, only `write_ea9` can know. Its message has the line of the call too.
    obj = added(lambda: numeric_entry("N", tag="Word", limits=(0, 40000)))
    found = list(project._screen_problems([objects.Screen(1, "One", (obj,))], {"Word": WORD}))  # noqa: SLF001
    assert any("40000" in text and "test_ea9_first_use.py:" in text for text in found)


# Real units and names

DELAYS = ("press_delay", "release_delay")


@pytest.mark.parametrize("seconds", [0.5, 1, 2.0, 10])
def test_a_delay_is_in_seconds(seconds: float) -> None:
    rule = Seconds()

    assert rule.check(seconds) is None
    assert rule.decode(rule.encode(seconds)) == seconds
    codes = choices("PushButton", "Option/Press Delay/Value")
    assert float(codes[rule.encode(seconds)].split()[0]) == seconds


@pytest.mark.parametrize("name", DELAYS)
@pytest.mark.parametrize("seconds", [0, 0.25, 10.5, 1.2, True, "2", float("nan")])
def test_a_delay_that_c_more_does_not_have_is_refused(name: str, seconds: Any) -> None:
    (problem,) = problems(lambda: button("B", tag="Bit", settings={name: seconds}))

    assert "C-more has the times 0.5 to 10, in steps of 0.5." in problem


def test_the_number_of_a_delay_is_refused_and_not_read_as_seconds() -> None:
    old: Any = "press_delay_time"
    (problem,) = problems(lambda: button("B", tag="Bit", settings={old: 3}))

    assert "'press_delay'" in problem


CHOICES = [
    pytest.param(cls, prop, single(prop.rule), id=f"{name}-{prop.path}")
    for name, cls in CLASSES.items()
    for prop in cls.SETTINGS
    if isinstance(single(prop.rule), Choice)
]


@pytest.mark.parametrize(("cls", "prop", "rule"), CHOICES)
def test_a_number_of_a_list_becomes_its_name(cls: Any, prop: Prop, rule: Choice) -> None:
    # The project gives the keypads their numbers, and `sides` is the number of sides of a polygon.
    assert rule.enum is not None or prop.path in ("keypad", "sides"), f"{prop.path} has no names."
    if rule.enum is None:
        return
    for member in rule.enum:
        if member not in rule.values:
            continue
        value: Any = int(member)
        if type(prop.rule) is Each:
            value = (int(member),) * (1 if prop.rule.gaps else prop.rule.most)
        held = get_field(with_fields(cls("X", RECT), {prop.path: value}), prop.path)
        held = held[0] if isinstance(held, tuple) else held
        assert held is member

    wrong: Any = (9999,) if type(prop.rule) is Each else 9999
    with pytest.raises(ValueError, match=f"Pass (one of )?{listed(rule.enum, rule.values)}[.]$"):
        with_fields(cls("X", RECT), {prop.path: wrong})


def test_the_names_of_the_frames_and_the_effects_are_those_of_the_editor() -> None:
    def words(text: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", text.upper().replace("DWN", "DOWN"))

    effects = {int(number): text for number, text in TABLE["lists"]["fill effects"].items()}
    for enum, texts in ((Frame, choices("PushButton", "Misc/Frame Type")), (FillEffect, effects)):
        names = {int(member): member.name.replace("THREE_D_", "3D") for member in enum}
        assert {n: words(name) for n, name in names.items()} == {
            n: words(text) for n, text in texts.items()
        }


@pytest.mark.parametrize("add", [up_down, thumbwheel])
def test_a_plain_number_for_the_data_type_does_not_crash(add: Any) -> None:
    """The check of the format reads the name of `data_type`, which a plain number does not have."""
    # A thumbwheel does not accept a signed tag, and the format of a refused tag is not checked.
    more, tag, number = ({"step": 1}, WORD, 3) if add is up_down else ({}, COUNT, 0)
    plain = {"data_type": number}
    obj = with_fields(added(lambda: add("S", tag=tag.tag_name, **more)), plain)

    def fill() -> None:
        add("S", tag=tag.tag_name, settings={"data_type": NumberFormat(number)}, **more)

    if add is up_down:
        assert added(fill).data_type is NumberFormat(number)
    else:
        # No type that a thumbwheel accepts is signed, so this is an error also for an unknown tag.
        (problem,) = problems(fill)
        assert "wrong for every type" in problem and "data_type is 'signed'" in problem
    assert obj.data_type is NumberFormat(number)
    found = list(project._screen_problems([objects.Screen(1, "One", (obj,))], {tag.tag_name: tag}))  # noqa: SLF001
    assert any("data_type" in text for text in found)


# All problems in one round


def test_the_problems_of_all_screens_come_together() -> None:
    with pytest.raises(LayoutError) as caught:
        with Panel(PANEL_7IN) as hmi:
            with Screen(1, "One"):
                button("A", tag=5)
            with Screen(2, "Good"):
                button("B", tag="Bit")
            with Screen(3, "Three"):
                button("C", tag=BIT, width=0)
            with Screen(3, "Again"):
                button("D", tag="Bit")

    one, three, again = caught.value.problems
    assert one.startswith('Screen 1 "One": button "A"')
    assert three.startswith('Screen 3 "Three": ')
    assert again.startswith('Screen 3 "Again": ') and "number of an earlier screen" in again
    assert [found.number for found in hmi.screens] == [2]


def test_a_call_in_the_wrong_place_comes_with_the_problems_before_it() -> None:
    with pytest.raises(LayoutError) as caught:
        with Panel(PANEL_7IN):
            with Screen(1):
                button("A", tag=5)
            button("B", tag="Bit")

    first, second = caught.value.problems
    assert "tag is 5" in first
    assert "must be called inside a Screen() block" in second


def test_the_problems_of_the_layout_and_of_a_tag_come_together() -> None:
    def fill() -> None:
        button("Wide", tag="Bit", width=5000)
        numeric_entry("N", tag=WORD, limits=(0, 40000))

    limits, wide = said_about(fill)
    assert "40000" in limits
    assert "needs 5000" in wide


def two_lamps(**options: Any) -> None:
    lamp("One", tag="Bit", **options)
    lamp("Two", tag="Bit", **options)


def wrong_gap() -> None:
    with row(gap=-1):
        lamp("In a row", tag="Bit")


# A mistake for each kind of check of a screen, with a part of its only message.
MISTAKES: dict[str, tuple[Callable[[], object], str]] = {
    "argument": (lambda: button("A", tag=5), "tag is 5. Pass a Tag"),
    "form of arguments": (lambda: picture(), "This call has none of them"),
    "setting": (lambda: button("A", tag="Bit", settings={"sound": 77}), "'sound'] is 77"),
    "setting without effect": (
        lambda: button("A", tag="Bit", settings={"visibility.value": 2}),
        "visibility.enabled is not on",
    ),
    "type of a tag": (lambda: lamp("A", tag=WORD), "tag is 'Word', a tag of the type"),
    "missing tag": (
        lambda: numeric_entry("A", tag="Word", settings={"use_display_tag": True}),
        "It needs a tag",
    ),
    "comparison": (lambda: text("A", visible=when(BIT, "==", 7)), "visible.value is 7"),
    "check of a type": (
        lambda: numeric_entry("A", tag="Word", settings={"keypad": 5}),
        "keypad is 5",
    ),
    "check of a type with a tag": (
        lambda: numeric_entry("A", tag=WORD, limits=(0, 40000)),
        "range.maximum is 40000",
    ),
    "size of a type": (lambda: numeric_display("A", tag="Word", height=30), "for the number"),
    "size for a finger": (lambda: button("A", tag="Bit", height=20), "60 x 60 is recommended"),
    "option": (lambda: lamp("A", tag="Bit", width=0), "width=0. Use a whole number"),
    "option of a block": (wrong_gap, "gap=-1. Use a whole number"),
    "width of the screen": (lambda: lamp("A", tag="Bit", width=5000), "needs 5000 pixels"),
    "position": (lambda: lamp("A", tag="Bit", at=(700, 300, 200, 50)), "ends at x = 900"),
    "overlap": (lambda: two_lamps(at=(600, 300, 100, 50)), "overlaps"),
    "name": (lambda: two_lamps(name="Same"), "That is the name of"),
    "forgotten with": (lambda: row(), "was never opened"),
}
# These checks need the places of the objects, so they need the whole screen.
PLACES = {"size for a finger", "width of the screen", "position", "overlap"}


@pytest.mark.parametrize("first", MISTAKES)
def test_two_mistakes_on_one_screen_come_in_one_round(first: str) -> None:
    one, said = MISTAKES[first]
    assert [said in problem for problem in said_about(one)] == [True]
    for other, also in MISTAKES.values():
        found = said_about(lambda: (one(), other()))  # noqa: B023
        if one is not other:
            assert len(found) == 2, found
        assert any(said in problem for problem in found)
        assert any(also in problem for problem in found)


@pytest.mark.parametrize("first", MISTAKES)
def test_the_mistakes_of_two_screens_come_in_one_round(first: str) -> None:
    def fill(second: str) -> None:
        with Panel(PANEL_7IN):
            with Screen(1, "One"):
                MISTAKES[first][0]()
            with Screen(1, "\0", title_bar=5):  # ty: ignore[invalid-argument-type]
                MISTAKES[second][0]()

    for second in MISTAKES:
        errors, warned = report(lambda: fill(second))  # noqa: B023
        found = errors + warned
        words = [
            MISTAKES[first][1],
            MISTAKES[second][1],
            "an earlier screen",
            "title is",
            "title_bar",
        ]
        # One warning covers both screens if it is true of both.
        merged = first == second and first in PLACES
        assert len(found) == len(words) - merged, found
        assert all(any(word in problem for problem in found) for word in words)


@pytest.mark.parametrize("name", MISTAKES)
def test_a_call_in_the_wrong_place_keeps_the_mistakes_of_its_screen(name: str) -> None:
    fill, said = MISTAKES[name]
    for blocks in ((), (row,), (lambda: grid(2), column)):
        with pytest.raises(LayoutError) as caught, Panel(PANEL_7IN), Screen(1, "Test"):
            with contextlib.ExitStack() as stack:
                for block in blocks:
                    stack.enter_context(block())
                fill()
                stack.enter_context(Screen(9))
        *found, last = caught.value.problems
        assert "must be called directly inside a Panel() block" in last
        assert [said in problem for problem in found] == ([] if name in PLACES else [True])


@pytest.mark.parametrize("before", [False, True])
@pytest.mark.parametrize(
    "wrong", [lambda: button("B", tag="Bit"), row, lambda: grid(2), lambda: group("G")]
)
@pytest.mark.parametrize("forgotten", [lambda: Screen(2, "Two"), lambda: Panel(PANEL_7IN)])
def test_a_forgotten_with_is_the_first_problem(forgotten: Any, wrong: Any, before: bool) -> None:
    with pytest.raises(LayoutError) as caught, Panel(PANEL_7IN):
        if before:
            with Screen(1, "One"):
                button("A", tag=5)
        forgotten()
        wrong()
    first, *others, last = caught.value.problems
    assert "() at " in first and 'was never opened. Write "with ' in first
    assert ["tag is 5" in other for other in others] == [True] * before
    assert "must be called inside a Screen() block" in last


def test_an_error_names_the_block_of_a_generator_that_is_the_cause() -> None:
    def pages(*numbers: int) -> Any:
        for number in numbers:
            with Screen(number):
                yield number

    with pytest.raises(LayoutError) as caught, Panel(PANEL_7IN):
        for _ in pages(1, 2):
            break  # The screen ends here.
        button("B", tag="Bit")
    cause, _ = caught.value.problems
    assert "was in a generator that was closed before the block ended" in cause

    with pytest.raises(LayoutError) as caught, Panel(PANEL_7IN):
        kept = pages(1, 2)
        next(kept)
        with Screen(3):
            pass
    (problem,) = caught.value.problems
    assert re.search(
        r"directly inside a Panel\(\) block\. It is inside Screen\(\) at \S+:\d+", problem
    )


@pytest.mark.parametrize(
    "options", [{"width": 0}, {"height": "a"}, {"grow": -1}, {"on_top": 5}, {"at": (1, 2)}]
)
def test_the_options_of_an_open_block_are_checked(options: dict[str, Any]) -> None:
    def fill() -> None:
        with row(**options), Screen(9):
            pass

    own, _ = problems(fill)
    assert f"{next(iter(options))}=" in own


def test_a_call_in_the_wrong_place_reports_its_own_mistakes_too() -> None:
    for call in (lambda: button("A", tag=5), lambda: group(5)):  # ty: ignore[invalid-argument-type]
        with pytest.raises(LayoutError) as caught, Panel(PANEL_7IN):
            call()
        place, own = caught.value.problems
        assert "must be called inside a Screen() block" in place and " is 5. Pass a " in own
    place, title = problems(lambda: Screen(9, 5).__enter__())  # ty: ignore[invalid-argument-type]
    assert "must be called directly inside" in place and "title is 5. Pass a string." in title


# A mistake for each kind of check of one call of `button`: the arguments and the settings, with a
# part of the message.
WRONG: dict[str, tuple[dict[str, Any], dict[str, Any], str]] = {
    "tag": ({"tag": 5}, {}, "tag is 5"),
    "type of a tag": ({"tag": WORD}, {}, "tag is 'Word', a tag of the type"),
    "name": ({"name": 5}, {}, "name is 5"),
    "visible": ({"visible": 6}, {}, "visible is 6"),
    "type in visible": ({"visible": NAME}, {}, "visible is 'Name', a tag of the type"),
    "grow": ({"grow": -1}, {}, "grow=-1"),
    "value": ({}, {"sound": 77}, "settings['sound'] is 77"),
    "switch": ({}, {"release_delay": 50}, "settings['release_delay'] is 50"),
    "path": ({}, {"colour": 1}, "settings['colour'] is not a setting"),
    "decided": ({}, {"on.text": "x"}, "settings['on.text'] sets a field"),
}


@pytest.mark.parametrize("first", WRONG)
def test_two_mistakes_in_one_call_come_in_one_round(first: str) -> None:
    for second in WRONG:
        options: dict[str, Any] = {"tag": "Bit"}
        settings: dict[str, Any] = {}
        for name in (second, first):
            options |= WRONG[name][0]
            settings |= WRONG[name][1]
        found = problems(lambda: button("A", settings=settings, **options))  # noqa: B023
        words = {WRONG[first][2], WRONG[second][2]}
        if {first, second} in ({"tag", "type of a tag"}, {"visible", "type in visible"}):
            words = {WRONG[first][2]}  # Both are for the same argument.
        assert len(found) == len(words), found
        assert all(any(word in problem for problem in found) for word in words)


def test_an_object_with_a_refused_setting_waits_with_its_later_checks() -> None:
    """The size and the limits are checked when the object is complete."""

    def fill(settings: dict[str, Any]) -> None:
        numeric_entry("N", tag=WORD, limits=(0, 40000), settings=settings)

    (setting,) = problems(lambda: fill({"value.text_blink": 5}))
    assert "text_blink" in setting
    (limit,) = problems(lambda: fill({}))
    assert "40000" in limit


def test_all_mistakes_in_the_numbers_of_an_entry_come_together() -> None:
    fill = lambda: numeric_entry("N", tag="W", decimals=-1, digits=0, limits=(5, 1))  # noqa: E731
    assert [re.findall(r"(\w+) is ", text)[0] for text in problems(fill)] == [
        "decimals",
        "digits",
        "limits",
    ]
    fill = lambda: text("X", visible=when(5, "=>", "x"))  # ty: ignore[invalid-argument-type]  # noqa: E731
    assert len(problems(fill)) == 3


def test_a_number_that_is_too_low_can_also_be_too_small_for_a_finger() -> None:
    low, small = said_about(lambda: numeric_entry("N", tag="W", width=30, height=40))
    assert "for the number" in low and "60 x 60 is recommended" in small


def test_a_theme_with_a_mistake_comes_with_the_other_mistakes() -> None:
    def fill() -> None:
        theme = replace(PLANT_LIGHT, frame=Frame.CLASSIC_2)
        with Panel(PANEL_EA3_4IN, theme), Screen(1, "Test"):
            button("A", tag="Bit", width=5000)
            button("B", tag=5)

    (refused,), (look, wide) = report(fill)
    assert "tag is 5" in refused and "needs 5000 pixels" in wide
    assert "The frame of the theme is 'classic2'." in look

    font = replace(PLANT_LIGHT, button_font=Font("Tahoma", 14))
    for size, theme, words in (
        (5, 6, ["size=5", "gap=-1", "theme=6"]),
        (PANEL_EA3_4IN, font, ["gap=-1", "button_font"]),
    ):
        with pytest.raises(LayoutError) as caught:
            Panel(size, theme, gap=-1)  # ty: ignore[invalid-argument-type]
        found = caught.value.problems
        assert all(any(word in problem for problem in found) for word in words)


def test_an_error_of_the_caller_stays_the_error() -> None:
    with pytest.raises(KeyError) as caught:
        with Panel(PANEL_7IN):
            with Screen(1):
                button("A", tag=5)
            raise KeyError("mine")

    (note,) = caught.value.__notes__
    assert "tag is 5" in note


def test_a_screen_button_waits_for_the_list_of_screens() -> None:
    obj = added(lambda: screen_button("Next", to=9))
    (problem,) = project._screen_problems([objects.Screen(1, "One", (obj,))], {})  # noqa: SLF001

    assert problem.startswith(
        "Screen 1 'One', ChangeScreen 'SB_Next' from screen_button \"Next\" at "
    )
    assert "In pycmore.screens, that is to=, back= or next=." in problem
    assert "There is no screen with that number" in problem


def test_an_object_that_the_caller_builds_is_named_by_its_type() -> None:
    (problem,) = project._screen_problems([objects.Screen(1, "One", (PushButton("PB", RECT),))], {})  # noqa: SLF001

    assert problem == "Screen 1 'One', PushButton 'PB': tag is None. Pass a Discrete tag."


def test_the_values_of_a_picture_are_checked_with_the_layout() -> None:
    def fill() -> None:
        button("Wide", tag="Bit", width=5000)
        picture(tag=WORD, states={0: LOGO, 40000: LOGO}, height=60)

    states, wide = said_about(fill)
    assert "5000" in wide
    assert "test_ea9_first_use.py:" in states
    assert "values has 40000. The tag 'Word' is of the type Signed_int_16" in states


def test_the_projects_name_the_call_of_a_picture_and_of_a_font() -> None:
    def fill() -> None:
        text("Ready", font=Font("Verdana", 11))
        picture(LOGO, height=60)
        picture(tag="Word", on=LOGO, off=LOGO, height=60)

    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        fill()
    screens = hmi.screens
    (font,) = project._font_problems(screens, MICRO_FONTS)  # noqa: SLF001
    assert re.match(
        r"Screen 1 'Test', StaticText 'ST_Ready' from text \"Ready\" at .*test_ea9_first_use.py:\d+",
        font,
    )
    assert "font is not valid. 'Verdana' is not a font of C-more Micro." in font

    (tag,) = project._screen_problems(screens, {"Word": WORD})  # noqa: SLF001
    assert re.match(r"Screen 1 'Test', DynamicBitmap '\w+' from picture \(Word\) at .*:\d+", tag)
    assert "Pass a Discrete tag." in tag

    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        picture(LOGO, height=60, settings={"angle": 180})
    turned, *_ = micro._micro_problems(hmi.screens, False)  # noqa: SLF001
    assert re.match(r"Screen 1 'Test', StaticBitmap '\w+' from picture \"logo\" at .*:\d+", turned)


def test_a_missing_handshake_tag_says_why_it_is_needed() -> None:
    settings = {"notification.enabled": True, "notification.tag": BIT}
    (problem,) = problems(lambda: numeric_entry("N", tag=WORD, settings=settings))

    assert "Add 'notification.handshake_tag' to settings. Pass a Discrete tag." in problem
    assert "shows an error if it does not come on in time" in problem


@pytest.mark.parametrize("changed", [False, True])
def test_a_copy_of_an_object_is_named_by_its_own_name(changed: bool) -> None:
    """`replace` keeps the call of the first object, whose line can be right."""
    obj = added(lambda: button("Start", tag="P1_Start", name="PB_Start_1"))
    other = replace(obj, name="PB_Start_2", tag="P2_Start")
    if changed:
        other = replace(other, rect=Rect(0, 0, 60, 60))
    tags = {"P2_Start": replace(WORD, tag_name="P2_Start")}
    (problem,) = project._screen_problems([objects.Screen(2, "Two", (other,))], tags)  # noqa: SLF001

    assert problem.startswith(
        "Screen 2 'Two', PushButton 'PB_Start_2' from button \"Start\" (P1_Start) at "
    )
    assert "tag is 'P2_Start', a tag of the type Signed_int_16." in problem


# The words of the caller


def test_a_tag_in_an_error_is_shown_by_its_name() -> None:
    def fill() -> None:
        text("A", visible=when(WORD, "=>", 3))
        numeric_entry("B", tag="Word", limits=WORD)  # ty: ignore[invalid-argument-type]
        selector("C", tags={BIT: 5, WORD: "b"})  # ty: ignore[invalid-argument-type]

    shows, limits, texts, types = problems(fill)
    assert "tags has 'Word', a tag of the type Signed_int_16." in types
    assert "visible is when('Word', '=>', 3). The comparison must be one of" in shows
    assert "limits is 'Word'. Pass (lowest, highest)" in limits
    assert "tags has 5 for 'Bit'. Pass a string." in texts


def test_a_problem_of_a_condition_names_what_the_caller_wrote() -> None:
    def fill() -> None:
        settings = {"visibility.enabled": True, "visibility.tag": BIT, "visibility.value": 1}
        text("B", settings=settings | {"visibility.condition": Condition.NOT_EQUAL})
        selector("C", tags={BIT: "a", WORD: "b"})

    condition, tags = problems(fill)
    assert "settings['visibility.condition'] is 'not_equal'." in condition
    assert "settings['visibility.value'] to 0." in condition
    assert "tags has 'Word', a tag of the type Signed_int_16." in tags


def test_write_ea9_says_visible_for_a_condition_of_visible() -> None:
    def found(visible: object) -> str:
        obj = added(lambda: text("A", visible=visible))
        tags = {"Bit": BIT, "Word": WORD}
        (problem,) = project._screen_problems([objects.Screen(1, "One", (obj,))], tags)  # noqa: SLF001
        return problem

    assert "visible.value is 4." in found(when("Bit", "==", 4))
    assert "visible is 'Word', a tag of the type" in found("Word")
    assert "visible is 'Gone'. There is no tag with that name" in found("Gone")
    obj = replace(added(lambda: text("A")), visibility=Visibility(True, "Bit", None, 4))
    (problem,) = project._screen_problems([objects.Screen(1, "One", (obj,))], {"Bit": BIT})  # noqa: SLF001
    assert "visibility.value is 4." in problem


# The height of a number

# The least height at which 123 was whole in C-more 9.03, on 2026-12-23, for a display and for an entry. With
# one pixel less, the 3 lost its lowest row, which is faint. The value font was Arial bold, and the label had
# one line in Arial 11.
WHOLE_DIGITS = [
    (PLANT_LIGHT, 22, 47, 47),
    (PLANT_LIGHT, 14, 37, 37),
    (CLASSIC, 22, 82, 79),
    (CLASSIC, 14, 72, 69),
]
# The least height at which EA1-PGM 4.51 showed the number at all, on the same day, by the frame. The value
# font was Arial bold, and the label had one line in Arial 11.
SHOWN_DIGITS = [(16, 14, 45), (16, 18, 52), (16, 22, 57), (16, 28, 67)]
SHOWN_DIGITS += [(0, 22, 51), (1, 22, 61), (25, 22, 60)]


def least_height(add: Callable[..., None], size: Any, theme: Any) -> int:
    """Return the smallest height that pycmore accepts for a number."""
    small = replace(size, touch=1)

    def fits(height: int) -> bool:
        try:
            with Panel(small, theme), Screen(1, "Test"):
                add("N", tag="Word", height=height)
        except LayoutError as error:
            assert f"at least {height} pixels high" not in str(error)
            assert "for the number, which needs" in str(error)
            return False
        return True

    return next(height for height in range(20, 200) if fits(height))


@pytest.mark.parametrize(("theme", "points", "display", "entry"), WHOLE_DIGITS)
def test_a_number_needs_the_height_that_c_more_showed(
    theme: Any, points: int, display: int, entry: int
) -> None:
    fonts = {"value_font": Font("Arial", points, bold=True), "label_font": Font("Arial", 11)}
    theme = replace(theme, **fonts)

    assert least_height(numeric_display, PANEL_7IN, theme) == display
    assert least_height(numeric_entry, PANEL_7IN, theme) == entry


@pytest.mark.parametrize(("frame", "points", "least"), SHOWN_DIGITS)
def test_a_number_needs_the_height_that_ea1_pgm_showed(frame: int, points: int, least: int) -> None:
    font = Font("Arial", points, bold=True)
    theme = replace(PLANT_LIGHT, frame=Frame(frame), value_font=font, label_font=Font("Arial", 11))

    assert least_height(numeric_display, PANEL_EA3_4IN, theme) == least


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["ea9", "micro"])
@pytest.mark.parametrize("lines", [1, 2, 3])
@pytest.mark.parametrize("add", [numeric_display, numeric_entry])
@pytest.mark.parametrize("name", ["Arial", "Georgia"])
def test_the_standard_height_has_room_for_the_number(
    add: Any, name: str, lines: int, size: Any
) -> None:
    # Under a label of several lines, EA1-PGM shows no number in a font of this size.
    if size.micro and (name != "Arial" or lines > 1):
        return
    theme = replace(CLASSIC, value_font=Font(name, 48))
    with Panel(size, theme), Screen(1, "Test"):
        add("\n".join("abc"[:lines]), tag="Word")


@pytest.mark.parametrize("lines", [1, 2])
def test_only_a_label_of_several_lines_can_have_fewer(lines: int) -> None:
    (problem,) = problems(lambda: numeric_display("\n".join("ab"[:lines]), tag="Word", height=30))

    assert problem.endswith("pixels high.") is (lines == 1)
    assert ("or give its label fewer lines." in problem) is (lines == 2)


# No traceback from inside pycmore

# Every call that takes a tag, with a value for each of its other arguments.
TAGGED: dict[str, Callable[[Any], None]] = {
    "button": lambda tag: button("X", tag=tag),
    "lamp": lambda tag: lamp("X", tag=tag),
    "button with a lamp": lambda tag: button("X", tag=tag, lamp="Second"),
    "lamp of a button": lambda tag: button("X", tag="Second", lamp=tag),
    "switch": lambda tag: switch("X", tag=tag),
    "numeric_entry": lambda tag: numeric_entry("X", tag=tag, limits=(0, 1)),
    "numeric_display": lambda tag: numeric_display("X", tag=tag),
    "display_tag": lambda tag: numeric_entry(
        "X", tag="Second", settings={"use_display_tag": True, "display_tag": tag}
    ),
    "up_down": lambda tag: up_down("X", tag=tag, step=1, limits=(0, 1)),
    "read_tag": lambda tag: up_down("X", tag="Second", step=1, settings={"read_tag": tag}),
    "thumbwheel": lambda tag: thumbwheel("X", tag=tag),
    "slider": lambda tag: slider("X", tag=tag, limits=(0, 1)),
    "bar": lambda tag: bar("X", tag=tag, limits=(0, 1)),
    "gauge": lambda tag: gauge("X", tag=tag, limits=(0, 1)),
    "gauge band": lambda tag: gauge(
        "X", tag="Second", limits=(0, 1), settings={"high.source": BandSource.TAG, "high.tag": tag}
    ),
    "text_display": lambda tag: text_display("X", tag=tag),
    "text_entry": lambda tag: text_entry("X", tag=tag),
    "text_lookup": lambda tag: text_lookup("X", tag=tag),
    "selector": lambda tag: selector("X", tag=tag, states={1: "a", 2: "b"}),
    "selector tags": lambda tag: selector("X", tags={tag: "a", "Second": "b"}),
    "box": lambda tag: box(tag=tag),
    "line": lambda tag: line(tag=tag),
    "visible": lambda tag: text("X", visible=tag),
    "when": lambda tag: text("X", visible=when(tag, "<", 5)),
    "picture": lambda tag: picture(tag=tag, on=LOGO, off=LOGO, height=60),
    "picture states": lambda tag: picture(tag=tag, states={0: LOGO, 5: LOGO}, height=60),
}


def typed(name: str, data_type: TagDataType) -> Tag:
    return Tag(name, data_type, data_count=10 if data_type == TagDataType.ASCII_STRING else 1)


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["ea9", "micro"])
@pytest.mark.parametrize("name", TAGGED)
def test_a_tag_of_a_wrong_type_is_a_problem_and_not_a_crash(name: str, size: Any) -> None:
    """A check of what a tag can hold has no meaning for a tag of a type that is refused."""
    for data_type in TagDataType:
        tag = typed("Main", data_type)
        for given in ("Main", tag):
            try:
                with Panel(size) as hmi, Screen(1, "Test"):
                    TAGGED[name](given)
            except LayoutError:
                continue  # Of a `Tag`, or because C-more Micro does not have the type.
            obj: Any = hmi.screens[0].objects[-1]
            has_second = any(used == "Second" for _, used, _ in obj.used_tags())
            for second in TagDataType if has_second else [TagDataType.DISCRETE]:
                tags = {"Main": tag, "Second": typed("Second", second)}
                found = list(project._screen_problems(hmi.screens, tags))  # noqa: SLF001
                assert len(found) == len(set(found))
                micro_found = micro._micro_problems(hmi.screens, False)  # noqa: SLF001
                assert not size.micro or not list(micro_found)


@needs_jet
@pytest.mark.parametrize("add", [slider, bar, gauge])
@pytest.mark.parametrize("data_type", [TagDataType.ASCII_STRING, TagDataType.DISCRETE])
def test_the_projects_refuse_a_scale_of_a_tag_with_a_wrong_type(
    add: Any, data_type: TagDataType, tmp_path: Path
) -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test"):
        add("Level", tag="Main", limits=(0, 1))
    with pytest.raises(ValueError, match="tag is 'Main', a tag of the type") as caught:
        write_ea9(tmp_path / "a.eap9", hmi.screens, [typed("Main", data_type)])
    assert len(str(caught.value).splitlines()) == 1


ODD: list[Any] = [None, True, False, 0, -1, 3, 10**20, 2.5, float("nan"), "", "x", b"x", object()]
ODD += [(), (1,), ("x",), (None,), [], {}, BIT, WORD, Frame.SIMPLE, "1", "\0"]


CALLS: dict[str, Callable[[dict[str, Any]], None]] = {
    "PushButton": lambda settings: button("B", tag="Bit", settings=settings),
    "IndicatorButton": lambda settings: button("B", tag="Bit", lamp=BIT, settings=settings),
    "IndicatorLight": lambda settings: lamp("L", tag=BIT, settings=settings),
    "NumericEntry": lambda settings: numeric_entry("N", tag=WORD, settings=settings),
    "NumericDisplay": lambda settings: numeric_display("N", tag="Word", settings=settings),
    "IncDecValue": lambda settings: up_down("S", tag=WORD, step=1, settings=settings),
    "Thumbwheel": lambda settings: thumbwheel("T", tag=WORD, settings=settings),
    "AnalogMeter": lambda settings: gauge("G", tag=WORD, limits=(0, 9), settings=settings),
    "Line": lambda settings: line(settings=settings),
    "RadioButton": lambda settings: selector("S", tags={"A": "a", BIT: "b"}, settings=settings),
    "TriStateSwitch": lambda settings: selector(
        "S", tags={"A": "a", BIT: "b"}, off="o", settings=settings
    ),
    "MultiStateIndicator": lambda settings: text_display(
        "S", tag=WORD, states={0: "a", -5: "b"}, settings=settings
    ),
    "ChangeScreen": lambda settings: screen_button("S", to=1, settings=settings),
    "AlarmMessage2": lambda settings: alarm_list(settings=settings),
    "LineTrendGraph": lambda settings: trend("T", tag=WORD, limits=(0, 9), settings=settings),
    "StaticBitmap": lambda settings: picture(LOGO, settings=settings),
    "AnimationBitmap": lambda settings: picture(LOGO, visible=BIT, settings=settings),
    "DynamicBitmap": lambda settings: picture(tag=BIT, on=LOGO, off=LOGO, settings=settings),
    "MultiStateBitmap": lambda settings: picture(
        tag=WORD, states={0: LOGO, 5: LOGO}, settings=settings
    ),
}


def refuses(prop: Prop, value: object) -> bool:
    """Return whether `settings=` refuses *value* for *prop*. None leaves a setting out."""
    return value is not None and prop.rule.check(value) is not None


def each_value(cls: type[StyledObject], values: Sequence[Any]) -> Iterator[tuple[str, Any]]:
    """Yield the path of each setting of *cls* with each of *values*.

    If several settings have the same rule and it refuses a value, only the first of them gets that value.
    """
    refused = set()
    for prop in cls.SETTINGS:
        for number, value in enumerate(values):
            if refuses(prop, value):
                if (prop.rule, number) in refused:
                    continue
                refused.add((prop.rule, number))
            yield prop.path, value


def refused_together(cls: type[StyledObject], values: Sequence[Any]) -> Iterator[dict[str, Any]]:
    """Yield each of *values* for all the settings of *cls* that refuse it.

    Some functions read a setting before `Call.place` checks it. This finds a crash there, also in a setting that
    `each_value` skips.
    """
    for value in values:
        yield {prop.path: value for prop in cls.SETTINGS if refuses(prop, value)}


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["ea9", "micro"])
@pytest.mark.parametrize("name", CALLS)
def test_an_odd_value_of_a_setting_is_a_problem_and_not_a_crash(name: str, size: Any) -> None:
    tags = {tag.tag_name: tag for tag in (BIT, WORD)}
    cls = CLASSES[name]
    tried: list[dict[str, Any]] = [*refused_together(cls, ODD)]
    # A C-more Micro refuses the whole object if it does not have the type.
    if not size.micro or name in {*TYPES, *IN_PARTS}:
        tried += [{path: value} for path, value in each_value(cls, ODD)]
    for settings in tried:
        try:
            with Panel(size) as hmi, Screen(1, "Test"):
                CALLS[name](settings)
        except LayoutError:
            continue
        list(project._screen_problems(hmi.screens, tags))  # noqa: SLF001


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_a_micro_refuses_a_type_that_it_does_not_have(function: str, form: int) -> None:
    arguments = _good(function, form)
    if type(_add(function, arguments)).__name__ in {*TYPES, *IN_PARTS}:
        pytest.skip("C-more Micro has this type.")
    first = [arguments.pop(name) for name in ("text", "label", "file") if name in arguments]
    with pytest.raises(LayoutError, match="for C-more Micro") as caught:
        with Panel(PANEL_EA3_4IN), Screen(1, "Test"):
            KINDS[function].function(*first, **arguments)
    assert len(caught.value.problems) == 1


@needs_jet
def test_write_ea9_accepts_what_the_builder_accepts(tmp_path: Path) -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test"):
        button("Start", tag=BIT, press_delay=2)
        numeric_entry("Pump\nmotor\nspeed", tag=WORD, limits=(0, 100))
        thumbwheel("T", tag=COUNT)
    write_ea9(tmp_path / "a.eap9", hmi.screens, [BIT, WORD, COUNT])


# What waits for a complete object with a place


def reported(fill: Callable[[], object], size: Any = PANEL_7IN) -> set[str]:
    """Return the errors and warnings of *fill* without the places of the calls.

    An object with a refused value is measured without its look. That can add 1 pixel, so leave out the
    problems of the space on the screen.
    """
    # A warning starts with its place.
    place = r"^\S+:\d+: | at \S+:\d+( \([^)]*\))?"
    found = {re.sub(place, "", problem) for problem in said_about(fill, size)}
    return {problem for problem in found if not re.search(r"Remove \d+ pixels\.$", problem)}


# A C-more Micro refuses the whole object if it does not have the type, whatever the settings are.
@pytest.mark.parametrize(
    ("size", "name"),
    [
        pytest.param(size, name, id=f"{'micro' if size.micro else 'ea9'}-{name}")
        for size in (PANEL_7IN, PANEL_EA3_4IN)
        for name in (*CALLS, "switch", "text_entry")
        if not size.micro or name in {*TYPES, *IN_PARTS, "IndicatorButton"}
    ],
)
def test_no_advice_depends_on_a_refused_setting(name: str, size: Any) -> None:
    """A setting never gets other advice because another setting of the call was refused."""
    others: dict[str, Any] = {
        "switch": lambda settings: switch("S", tag=BIT, settings=settings),
        "text_entry": lambda settings: text_entry("E", tag=NAME, settings=settings),
    }
    add = CALLS.get(name) or others[name]
    cls = CLASSES[{"switch": "PushButton", "text_entry": "TextEntry"}.get(name, name)]
    wrong: list[dict[str, Any]] = [{"colour": 1}]
    wrong += [{prop.path: "\0"} for prop in cls.SETTINGS if prop.path in ("sound", "frame")]
    alone = [reported(lambda: add(other), size) for other in wrong]  # noqa: B023
    for path, value in each_value(cls, (True, 2, BIT)):
        advice = reported(lambda: add({path: value}), size)  # noqa: B023
        for other, own in zip(wrong, alone, strict=True):
            if path not in other:
                found = reported(lambda: add({path: value} | other), size)  # noqa: B023
                assert found <= advice | own, (path, value, other)


def test_no_advice_depends_on_a_refused_argument() -> None:
    def fill(decimals: int) -> None:
        settings = {"range.minimum": 1, "focus.tag": "Bit"}
        numeric_entry("S", tag=WORD, limits=(0, 5), decimals=decimals, settings=settings)

    (problem,) = reported(lambda: fill(-1))
    assert "decimals is -1" in problem
    assert not any("'range.enabled': True" in problem for problem in reported(lambda: fill(0)))


LONG = Tag("Long", TagDataType.ASCII_STRING, data_count=255)
DOUBLE = Tag("Double", TagDataType.SIGNED_INT_32)


@pytest.mark.parametrize("points", [14, 48, 92, 150])
def test_an_object_without_a_place_has_no_problem_with_a_size(points: int) -> None:
    font = Font("Arial", points)
    scale: dict[str, Any] = {"tag": DOUBLE, "limits": (0, 2000000)}
    calls: dict[Callable[..., None], dict[str, Any]] = {
        text_display: {"tag": LONG, "settings": {"value.font": font}},
        text_entry: {"tag": LONG, "settings": {"value.font": font}},
        **{add: scale | {"settings": {"display.font": font}} for add in (bar, slider, gauge)},
        lambda _, **options: picture(tag=BIT, on=LOGO, off=LOGO, **options): {},
        lambda _, **options: picture(tag=WORD, states={0: LOGO, 5: LOGO}, **options): {},
    }
    for add, options in calls.items():
        for place, size in (
            ({"width": 5000, "height": 300}, "5000 x 300"),
            ({"at": (700, 0, 320, 300)}, "320 x 300"),
            ({"width": 0, "height": 300}, "no size"),
        ):
            found = said_about(lambda: add("G", **options, **place))  # noqa: B023
            assert not any("1000 x 1000" in problem for problem in found)
            # One of them is about the place. The checks of the type name the size of the object.
            assert len(found) - 1 == sum(f" {size} pixels" in problem for problem in found)


@pytest.mark.parametrize("shown", [True, False])
@pytest.mark.parametrize(
    ("width", "height"), [(50, 20), (50, 300), (59, 59), (700, 20), (100, 300)]
)
def test_an_alarm_list_has_one_problem_for_the_finger(shown: bool, width: int, height: int) -> None:
    settings = {"buttons.shown": shown, "header.title": False}
    said = reported(lambda: alarm_list(width=width, height=height, settings=settings))
    # The texts of the list have a warning of their own.
    found = [problem for problem in said if not CUT.search(problem)]
    assert len(said) - len(found) <= 1
    # Room for no alarm is an error. The rest is one warning. Six buttons need 362 pixels.
    no_alarm = height == 20 or (shown and height == 59)
    flawed = width < (362 if shown else 60) or (height < 60 and not no_alarm)
    assert ["no room for an alarm" in problem for problem in found].count(True) == no_alarm
    assert len(found) == no_alarm + flawed
    assert sum(problem.count("finger") for problem in found) <= 1 + (height == 59)
