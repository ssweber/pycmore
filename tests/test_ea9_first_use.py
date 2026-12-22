"""Check what a person sees who writes a screen for the first time and makes a mistake.

Each mistake must be named at the line of the call, in the words and units of the caller, before
C-more sees the file. No mistake may end in a traceback from inside pycmore.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import micro, project
from pycmore.ea9._checks import needed_tag_problems
from pycmore.ea9._fonts import MICRO_FONTS, Font
from pycmore.ea9._layout import PANEL_7IN, LayoutError
from pycmore.ea9._object import StyledObject, get_field, with_fields
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Choice,
    Each,
    FillEffect,
    Frame,
    ObjectStyle,
    Prop,
    Rule,
    Seconds,
    TagRef,
)
from pycmore.ea9.build import (
    PANEL_EA3_4IN,
    ButtonAction,
    alarm_list,
    button,
    gauge,
    lamp,
    lamp_button,
    line,
    numeric_display,
    numeric_entry,
    panel,
    picture,
    screen,
    screen_button,
    selector,
    stepper,
    text,
    thumbwheel,
    when,
)
from pycmore.ea9.kinds import CLASSES, NumberFormat
from pycmore.ea9.kinds.meters import BandSource
from pycmore.ea9.objects import PushButton, Screen
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType

from .ea9_types import TABLE, choices

RECT = Rect(10, 20, 300, 200)
BIT = Tag("Bit", TagDataType.DISCRETE)
WORD = Tag("Word", TagDataType.SIGNED_INT_16)
COUNT = Tag("Count", TagDataType.UNSIGNED_INT_16)
FLOAT = Tag("Float", TagDataType.FLOATING_PT_32)
LOGO = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "go-no-go" / "q1_tagdb_after.png"
NAME = Tag("Name", TagDataType.ASCII_STRING, data_count=10)

needs_jet = pytest.mark.skipif(sys.platform != "win32", reason="the tag database needs Jet")


def single(rule: Rule) -> Rule:
    return rule.rule if isinstance(rule, Each) else rule


def problems(fill: Callable[[], object], size: Any = PANEL_7IN) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught, panel(size), screen(1, "Test"):
        fill()
    return caught.value.problems


def added(fill: Callable[[], object]) -> Any:
    with panel(PANEL_7IN) as hmi, screen(1, "Test", title_bar=False):
        fill()
    return hmi.screens[0].objects[-1]


# The tags that each type needs

NEEDS = [
    pytest.param(cls, prop, single(prop.rule), id=f"{name}-{prop.path}")
    for name, cls in CLASSES.items()
    for prop in cls.SETTINGS
    if isinstance(single(prop.rule), TagRef)
]
# The shapes can have no bit, and a stepper without a read tag shows the tag that it writes.
# `RadioButton.problems` compares the number of its tags with that of its buttons.
OPTIONAL = {("RadioButton", "tags"), ("IncDecValue", "read_tag")}
OPTIONAL |= {(name, "tag") for name in ("Circle", "Line", "Rectangle")}


def switched_on(cls: type[StyledObject], switch: str) -> StyledObject:
    """Return an object of *cls* with no tag, and with the setting at *switch* on."""
    obj: Any = cls("X", RECT)
    if hasattr(obj, "object_style") and switch == "focus.enabled":
        obj = replace(obj, object_style=ObjectStyle.STYLE_2)  # It has no effect with a keypad.
    on = BandSource.TAG if switch.endswith(".source") else True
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

    found = list(project._screen_problems([Screen(1, "One", (obj,))], {}))  # noqa: SLF001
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

FITS = {"tag": WORD, "feedback": BIT}


@pytest.mark.parametrize(
    ("fill", "path", "name"),
    [
        (lambda: button("B", tag=BIT), "tag", "Bit"),
        (lambda: lamp_button("B", tag="Other", feedback=BIT), "feedback", "Bit"),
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
        lamp_button("Run", tag=BIT, feedback=FLOAT)
        text("Late", visible=NAME)
        text("Never", visible=when(BIT, "==", 7))

    start, run, late, never = problems(fill)
    assert "tag is 'Word', a tag of the type Signed_int_16. Pass a Discrete tag." in start
    assert "feedback is 'Float', a tag of the type Floating_PT_32." in run
    assert "visible is 'Name', a tag of the type Ascii_String." in late
    assert "visible.value is 7" in never
    assert len({re.search(r"\.py:(\d+)", found)[1] for found in (start, run, late, never)}) == 4  # ty: ignore[not-subscriptable]


def test_a_type_checks_a_tag_that_it_knows_with_the_layout() -> None:
    fill = lambda: numeric_entry("N", tag=WORD, limits=(0, 40000))  # noqa: E731
    (problem,) = problems(fill)

    assert "N" in problem and "test_ea9_first_use.py:" in problem and "40000" in problem
    # Without the type, only `write_ea9` can know. Its message has the line of the call too.
    obj = added(lambda: numeric_entry("N", tag="Word", limits=(0, 40000)))
    found = list(project._screen_problems([Screen(1, "One", (obj,))], {"Word": WORD}))  # noqa: SLF001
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
    settings = {name: True, f"{name}_seconds": seconds}
    momentary = ButtonAction.MOMENTARY_ON
    (problem,) = problems(lambda: button("B", tag="Bit", action=momentary, settings=settings))

    assert "C-more has the times 0.5 to 10, in steps of 0.5." in problem


def test_the_number_of_a_delay_is_refused_and_not_read_as_seconds() -> None:
    old: Any = "press_delay_time"
    (problem,) = problems(lambda: button("B", tag="Bit", settings={"press_delay": True, old: 3}))

    assert "'press_delay_seconds'" in problem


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
        value: Any = int(member)
        if type(prop.rule) is Each:
            value = (int(member),) * (1 if prop.rule.gaps else prop.rule.most)
        held = get_field(with_fields(cls("X", RECT), {prop.path: value}), prop.path)
        held = held[0] if isinstance(held, tuple) else held
        assert held is member

    wrong: Any = (9999,) if type(prop.rule) is Each else 9999
    with pytest.raises(ValueError, match=f"Pass a member of {rule.enum.__name__}: "):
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


@pytest.mark.parametrize("add", [stepper, thumbwheel])
def test_a_plain_number_for_the_data_type_does_not_crash(add: Any) -> None:
    """The check of the format reads the name of `data_type`, which a plain number does not have."""
    more = {"step": 1} if add is stepper else {}
    obj = added(lambda: add("S", tag="Word", settings={"data_type": 3}, **more))

    assert obj.data_type is NumberFormat(3)
    found = list(project._screen_problems([Screen(1, "One", (obj,))], {"Word": WORD}))  # noqa: SLF001
    assert any("NumberFormat." in text or "data_type" in text for text in found)


# All problems in one round


def test_the_problems_of_all_screens_come_together() -> None:
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN) as hmi:
            with screen(1, "One"):
                button("A", tag=5)
            with screen(2, "Good"):
                button("B", tag="Bit")
            with screen(3, "Three"):
                button("C", tag=BIT, width=5000)
            with screen(3, "Again"):
                button("D", tag="Bit")

    one, three, again = caught.value.problems
    assert one.startswith('Screen 1 "One": button "A"')
    assert three.startswith('Screen 3 "Three": ')
    assert again.startswith('Screen 3 "Again": ') and "number of an earlier screen" in again
    assert [found.number for found in hmi.screens] == [2]


def test_a_call_in_the_wrong_place_comes_with_the_problems_before_it() -> None:
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(1):
                button("A", tag=5)
            button("B", tag="Bit")

    first, second = caught.value.problems
    assert "tag is 5" in first
    assert "must be called inside a screen() block" in second


def test_the_problems_of_the_layout_and_of_a_tag_come_together() -> None:
    def fill() -> None:
        button("Wide", tag="Bit", width=5000)
        numeric_entry("N", tag=WORD, limits=(0, 40000))

    found = " ".join(problems(fill))
    assert "needs 5000" in found or "5000 pixels" in found
    assert "40000" in found


def test_an_error_of_the_caller_stays_the_error() -> None:
    with pytest.raises(KeyError) as caught:
        with panel(PANEL_7IN):
            with screen(1):
                button("A", tag=5)
            raise KeyError("mine")

    (note,) = caught.value.__notes__
    assert "tag is 5" in note


def test_a_screen_button_waits_for_the_list_of_screens() -> None:
    obj = added(lambda: screen_button("Next", to=9))
    (problem,) = project._screen_problems([Screen(1, "One", (obj,))], {})  # noqa: SLF001

    assert problem.startswith("Screen 1 'One', screen_button \"Next\" at ")
    assert "There is no screen with that number" in problem


def test_an_object_that_the_caller_builds_is_named_by_its_type() -> None:
    (problem,) = project._screen_problems([Screen(1, "One", (PushButton("PB", RECT),))], {})  # noqa: SLF001

    assert problem == "Screen 1 'One', PushButton 'PB': tag is None. Pass a Discrete tag."


def test_the_values_of_a_picture_are_checked_with_the_layout() -> None:
    def fill() -> None:
        button("Wide", tag="Bit", width=5000)
        picture(tag=WORD, states={0: LOGO, 40000: LOGO}, height=60)

    states, wide = problems(fill)
    assert "5000" in wide
    assert "test_ea9_first_use.py:" in states
    assert "values has 40000. The tag 'Word' is of the type Signed_int_16" in states


def test_the_projects_name_the_call_of_a_picture_and_of_a_font() -> None:
    def fill() -> None:
        text("Ready", settings={"content.font": Font("Verdana", 11)})
        picture(LOGO, height=60)
        picture(tag="Word", on=LOGO, off=LOGO, height=60)

    with panel(PANEL_7IN) as hmi, screen(1, "Test", title_bar=False):
        fill()
    screens = hmi.screens
    (font,) = project._font_problems(screens, MICRO_FONTS)  # noqa: SLF001
    assert re.match(r"Screen 1 'Test', text \"Ready\" at .*test_ea9_first_use.py:\d+", font)
    assert "content.font is not valid. 'Verdana' is not a font of C-more Micro." in font

    (tag,) = project._screen_problems(screens, {"Word": WORD})  # noqa: SLF001
    assert re.match(r"Screen 1 'Test', picture \(Word\) at .*test_ea9_first_use.py:\d+", tag)
    assert "Pass a Discrete tag." in tag

    refused = [found for found in micro._micro_problems(screens, False) if "Bitmap" in found]  # noqa: SLF001
    assert len(refused) == 2
    assert all(re.match(r"Screen 1 'Test', picture .* at .*:\d+", found) for found in refused)


def test_a_missing_handshake_tag_says_why_it_is_needed() -> None:
    settings = {"notification.enabled": True, "notification.tag": BIT}
    (problem,) = problems(lambda: numeric_entry("N", tag=WORD, settings=settings))

    assert "Add 'notification.handshake_tag' to settings. Pass a Discrete tag, because" in problem
    assert "shows a timeout error" in problem


# No traceback from inside pycmore

ODD: list[Any] = [None, True, False, 0, -1, 3, 10**20, 2.5, float("nan"), "", "x", b"x", object()]
ODD += [(), (1,), ("x",), (None,), [], {}, BIT, WORD, Frame.SIMPLE, "1", "\0"]


CALLS: dict[str, Callable[[dict[str, Any]], None]] = {
    "PushButton": lambda settings: button("B", tag="Bit", settings=settings),
    "IndicatorButton": lambda settings: lamp_button(
        "B", tag="Bit", feedback=BIT, settings=settings
    ),
    "IndicatorLight": lambda settings: lamp("L", tag=BIT, settings=settings),
    "NumericEntry": lambda settings: numeric_entry("N", tag=WORD, settings=settings),
    "NumericDisplay": lambda settings: numeric_display("N", tag="Word", settings=settings),
    "IncDecValue": lambda settings: stepper("S", tag=WORD, step=1, settings=settings),
    "Thumbwheel": lambda settings: thumbwheel("T", tag=WORD, settings=settings),
    "AnalogMeter": lambda settings: gauge("G", tag=WORD, limits=(0, 9), settings=settings),
    "Line": lambda settings: line(settings=settings),
    "RadioButton": lambda settings: selector("S", tags={"A": "a", BIT: "b"}, settings=settings),
    "ChangeScreen": lambda settings: screen_button("S", to=1, settings=settings),
    "AlarmMessage2": lambda settings: alarm_list(settings=settings),
    "StaticBitmap": lambda settings: picture(LOGO, settings=settings),
    "AnimationBitmap": lambda settings: picture(LOGO, visible=BIT, settings=settings),
    "DynamicBitmap": lambda settings: picture(tag=BIT, on=LOGO, off=LOGO, settings=settings),
    "MultiStateBitmap": lambda settings: picture(
        tag=WORD, states={0: LOGO, 5: LOGO}, settings=settings
    ),
}


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["ea9", "micro"])
@pytest.mark.parametrize("name", CALLS)
def test_an_odd_value_of_a_setting_is_a_problem_and_not_a_crash(name: str, size: Any) -> None:
    tags = {tag.tag_name: tag for tag in (BIT, WORD)}
    for prop in CLASSES[name].SETTINGS:
        for value in ODD:
            try:
                with panel(size) as hmi, screen(1, "Test"):
                    CALLS[name]({prop.path: value})
            except LayoutError:
                continue
            list(project._screen_problems(hmi.screens, tags))  # noqa: SLF001


@needs_jet
def test_write_ea9_accepts_what_the_builder_accepts(tmp_path: Path) -> None:
    with panel(PANEL_7IN) as hmi, screen(1, "Test"):
        button("Start", tag=BIT, settings={"press_delay": True, "press_delay_seconds": 2})
        numeric_entry("Pump\nmotor\nspeed", tag=WORD, limits=(0, 100))
        thumbwheel("T", tag=COUNT)
    write_ea9(tmp_path / "a.eap9", hmi.screens, [BIT, WORD, COUNT])
