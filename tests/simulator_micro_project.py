"""The projects that `tests/test_simulator_micro_live.py`, `tests/test_simulator_micro_controls_live.py`,
`tests/test_simulator_micro_words_live.py`, `tests/test_simulator_micro_alarms_live.py`,
`tests/test_simulator_micro_dials_live.py`, `tests/test_simulator_micro_drawings_live.py`,
`tests/test_simulator_micro_pictures_live.py`, `tests/test_simulator_micro_panel_live.py`,
`tests/test_simulator_micro_overlaps_live.py`, `tests/test_simulator_micro_states_live.py`,
`tests/test_simulator_micro_labels_live.py` and
`tests/test_simulator_micro_trends_live.py` run.

Together they have each function of `pycmore.screens` that a C-more Micro accepts. The Screen List of the simulator of
C-more Micro shows four rows, so a project has at most four screens. The blank project for a CM5 panel has
a screen 1, so the numbers start at 2.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from cmore_simulator import marks
from micro_folder import with_folder

from pycmore import Tag, TagDataType
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._draw import micro_text_edges
from pycmore.ea9._images import PictureFile, png_of
from pycmore.ea9._object import StyledObject, with_fields
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import FRAME
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PLANT_LIGHT,
    Font,
    MicroAlarm,
    MicroMessage,
    Panel,
    Screen,
    bar,
    box,
    brightness,
    button,
    circle,
    column,
    gauge,
    grid,
    group,
    lamp,
    line,
    numeric_display,
    numeric_entry,
    picture,
    picture_button,
    recipe_button,
    row,
    screen_button,
    screen_list,
    selector,
    stack,
    text,
    text_display,
    text_entry,
    text_lookup,
    trend,
    up_down,
    when,
    write_ea9,
)


@dataclass(frozen=True)
class Number:
    """An entry with limits and decimals, and what the operator must get."""

    name: str
    data_type: TagDataType
    decimals: int
    limits: tuple[float, float]
    accepted: dict[str, int | None]  # What the operator types, and the number in the tag then.
    refused: tuple[str, ...]


_T = TagDataType
# The limits of an unsigned number are above those of a signed one of the same size.
VALUES = [
    Number(
        "S32",
        _T.SIGNED_INT_32,
        2,
        (-1000, 1000),
        {"-1000.00": -100000, "1000.00": 100000},
        ("-1000.01", "1000.01"),
    ),
    Number("U32", _T.UNSIGNED_INT_32, 2, (0, 3e7), {"30000000.00": 3000000000}, ("30000000.01",)),
    Number("B32", _T.BCD_INT_32, 2, (0, 500), {"500.00": 50000}, ("500.01",)),
    Number(
        "S16", _T.SIGNED_INT_16, 1, (-10, 100), {"-10.0": -100, "100.0": 1000}, ("-10.1", "100.1")
    ),
    Number(
        "U16", _T.UNSIGNED_INT_16, 1, (10, 6000), {"10.0": 100, "6000.0": 60000}, ("9.9", "6000.1")
    ),
    Number("B16", _T.BCD_INT_16, 1, (0, 500), {"500.0": 5000}, ("500.1",)),
    # C-more cannot compare such a tag with "==", so it has no marks.
    Number("F32", _T.FLOATING_PT_32, 1, (0, 100), {"100.0": None, "99.5": None}, ("100.1",)),
]
TAGS = [
    *(Tag(name, _T.DISCRETE) for name in "Press Release Pair_Run Test Hand Auto".split()),
    Tag("Count", _T.SIGNED_INT_16),
    *(Tag(number.name, number.data_type) for number in VALUES),
]
ENTRIES, SHOWN, BUTTONS, SHAPES = "Entries", "Shown", "Buttons", "Shapes"


# A text that looks like the number of a `numeric_display` in this theme.
SAME: Any = {
    "font": Font("Arial", 18, bold=True),
    "height": 28,
    "settings": {"content.text_color": 0, "content.back_color": 14},
}


def _numbers() -> None:
    """Add the screen with the entries, and the one with what the operator must read then."""
    rows = VALUES[:3], VALUES[3:]
    with Screen(2, ENTRIES):
        with row(gap=2):
            for number in VALUES:
                marks(number.name, *(n for n in number.accepted.values() if n is not None))
        for numbers in rows:
            with row():
                for number in numbers:
                    name, limits = number.name, number.limits
                    numeric_entry(name, tag=name, decimals=number.decimals, limits=limits)
    with Screen(3, SHOWN):
        for numbers in rows:
            with row(gap=5):
                for number in numbers:
                    with column(gap=2):
                        numeric_display(number.name, tag=number.name, decimals=number.decimals)
                        text([*number.accepted][-1], name=f"Same {number.name}", **SAME)


def build(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` for a panel of *size*. Only an EA3-T4CL has room for every object."""
    with Panel(size, PLANT_LIGHT, tags=TAGS) as hmi:
        if size == PANEL_EA3_4IN:
            _numbers()
        with Screen(4, BUTTONS, title_bar=False):
            with row(gap=2):
                for tag in ("Press", "Release", "Pair_Run", "Test", "Hand", "Auto"):
                    marks(tag, 0, 1)
            with row(grow=1):
                button("Hold", tag="Press", grow=1)
                button("Break", tag="Release", action="momentary_off", grow=1)
                with stack(grow=1):
                    button("Stop", tag="Pair_Run", action="set_off", visible="Pair_Run")
                    stopped = when("Pair_Run", "!=", 1)
                    button("Start", tag="Pair_Run", action="set_on", visible=stopped)
                if size == PANEL_EA3_4IN:
                    selector("Mode", tags={"Hand": "H", "Auto": "A"}, off="O", width=186)
            with row(grow=1):
                with group("Group", grow=1):
                    button(
                        "Test", tag="Test", on="Test is on", role="success", action="toggle", grow=1
                    )
                lamp("Pump", tag="Pair_Run", on="Runs", off="Stopped", grow=1)
                if size == PANEL_EA3_4IN:
                    words: Any = {"on": "Up", "off": "Closed"}
                    text_display("Door", tag="Test", name="Door", grow=1, **words)
                screen_button("Go", to=SHAPES, grow=1)
        with Screen(5, SHAPES):
            with row(grow=1):
                numeric_entry("Count", tag="Count", grow=1)
                box(name="box", role="success", visible=when("Count", ">", 5), grow=1)
                circle(name="circle", role="success", visible=when("Count", "<", 5), grow=1)
                line(name="line", visible=when("Count", ">=", 5))
            with row(grow=1):
                text("Text", name="text", visible=when("Count", "<=", 5), grow=1)
                lamp("Lamp", tag="Test", name="lamp", visible=when("Count", "!=", 5), grow=1)
                numeric_display(
                    "Same", tag="Count", name="display", visible=when("Count", "==", 5), grow=1
                )
                screen_button("Back", to=4, grow=1)
    return hmi


@dataclass(frozen=True)
class Step:
    """An `up_down` without limits, and the numbers in its tag after presses that reach both ends."""

    name: str
    data_type: TagDataType
    step: int
    up: tuple[
        int, int
    ]  # After one press and after two. The second number is the highest of the type.
    down: tuple[int, int, int]  # The third number is the lowest of the type.


STEPS = [
    Step("S16", _T.SIGNED_INT_16, 30000, (30000, 32767), (2767, -27233, -32768)),
    Step("U16", _T.UNSIGNED_INT_16, 40000, (40000, 65535), (25535, 0, 0)),
    Step("U32", _T.UNSIGNED_INT_32, 3 * 10**9, (3 * 10**9, 2**32 - 1), (1294967295, 0, 0)),
    Step(
        "S32",
        _T.SIGNED_INT_32,
        2 * 10**9,
        (2 * 10**9, 2**31 - 1),
        (147483647, -1852516353, -(2**31)),
    ),
    Step("B16", _T.BCD_INT_16, 6000, (6000, 9999), (3999, 0, 0)),
    Step("B32", _T.BCD_INT_32, 6 * 10**7, (6 * 10**7, 10**8 - 1), (39999999, 0, 0)),
]
CONTROL_TAGS = [
    *(Tag(name, _T.DISCRETE) for name in "Press Release Flip Set Run".split()),
    Tag("Speed", _T.UNSIGNED_INT_16),
    *(Tag(name, _T.SIGNED_INT_16) for name in "Limited More Less".split()),
    *(Tag(step.name, step.data_type) for step in STEPS),
]
COMMANDS, NUMBERS, CHOICE = "Commands", "Numbers", "Choice"


def build_controls(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with the buttons with a lamp, the `up_down` objects and a `selector` of one number."""
    whole = size == PANEL_EA3_4IN
    with Panel(size, PLANT_LIGHT, tags=CONTROL_TAGS) as hmi:
        with Screen(2, COMMANDS, title_bar=False):
            with row(gap=2):
                for tag in ("Press", "Release", "Flip", "Set", "Run"):
                    marks(tag, 0, 1)
            with row(grow=1):
                button("Hold", tag="Press", lamp="Run", on="Running", grow=1)
                button("Lamp", tag="Run", action="toggle", grow=1)
            if whole:
                with row(grow=1):
                    button("Break", tag="Release", lamp="Run", action="momentary_off", grow=1)
                    button("Flip", tag="Flip", lamp="Run", action="toggle", grow=1)
                    button("On", tag="Set", lamp="Run", action="set_on", grow=1)
                    button("Off", tag="Set", lamp="Run", action="set_off", grow=1)
        with Screen(3, NUMBERS, title_bar=False):
            if whole:
                with row(gap=2):
                    for step in STEPS[:3]:
                        marks(step.name, *dict.fromkeys((*step.up, *step.down)))
                    marks("More", 4, 8)
                    marks("Less", -4, -8)
                with row(gap=2):
                    for step in STEPS[3:]:
                        marks(step.name, *dict.fromkeys((*step.up, *step.down)))
                    marks("Limited", 5, 10, 12, 7, 2, -3)
                with grid(3):
                    for step in STEPS:
                        up_down(step.name, tag=step.name, step=step.step, height=66)
                    up_down("Limited", tag="Limited", step=5, limits=(-3, 12), height=66)
                    one: Any = {"object_style": "one_button", "content.text": "Step"}
                    less: Any = {**one, "operation": "subtract"}
                    up_down("More", tag="More", step=4, settings=one, height=66)
                    up_down("Less", tag="Less", step=4, settings=less, height=66)
            else:
                with row():
                    up_down("Limited", tag="Limited", step=5, limits=(-3, 12))
        with Screen(4, CHOICE, title_bar=False):
            with row(gap=2):
                marks("Speed", 0, 1, 2, 4, 8)
            states = {1: "Slow", 2: "Mid", 4: "Fast", 8: "Max"}
            selector("Speed", tag="Speed", states=states if whole else {1: "Slow", 2: "Mid"})
    return hmi


@dataclass(frozen=True)
class Limited:
    """An `up_down` with limits, and the numbers in its tag after each press on one of its two buttons."""

    name: str
    data_type: TagDataType
    step: float
    limits: tuple[float, float]
    up: tuple[float, ...]
    down: tuple[float, ...]
    settings: Any = None


# The last press on each button is at the limit, and it must change nothing. Each tag starts at 0. If that is below
# the lower limit, the first press sets the lower limit.
LIMITED = [
    Limited(
        "U16",
        _T.UNSIGNED_INT_16,
        40000,
        (100, 60000),
        (100, 40100, 60000, 60000),
        (20000, 100, 100),
    ),
    Limited(
        "S32",
        _T.SIGNED_INT_32,
        70000,
        (-100000, 100000),
        (70000, 100000, 100000),
        (30000, -40000, -100000, -100000),
    ),
    Limited(
        "U32",
        _T.UNSIGNED_INT_32,
        3 * 10**9,
        (5, 4 * 10**9),
        (5, 3 * 10**9 + 5, 4 * 10**9, 4 * 10**9),
        (10**9, 5, 5),
    ),
    Limited("B16", _T.BCD_INT_16, 3000, (10, 5000), (10, 3010, 5000, 5000), (2000, 10, 10)),
    Limited(
        "B32",
        _T.BCD_INT_32,
        3 * 10**7,
        (10, 5 * 10**7),
        (10, 3 * 10**7 + 10, 5 * 10**7, 5 * 10**7),
        (2 * 10**7, 10, 10),
    ),
    Limited(
        "F32",
        _T.FLOATING_PT_32,
        0.1,
        (-0.25, 0.25),
        (0.1, 0.2, 0.25, 0.25),
        (0.15, 0.05, -0.05, -0.15, -0.25, -0.25),
    ),
]
# In the tag, 10 in octal is 8, and 10 in hexadecimal is 16.
FORMATS = [
    Limited(
        f"{word}{bits}",
        data_type,
        step,
        limits,
        up,
        down,
        {"data_type": word.lower()},
    )
    for word in ("Hex", "Octal")
    for bits, data_type, step, limits, up, down in (
        (16, _T.UNSIGNED_INT_16, 10, (0, 25), (10, 20, 25, 25), (15, 5, 0, 0)),
        (
            32,
            _T.UNSIGNED_INT_32,
            3 * 10**9,
            (0, 4 * 10**9),
            (3 * 10**9, 4 * 10**9, 4 * 10**9),
            (10**9, 0, 0),
        ),
    )
]
# How many buttons each `selector` has. Button 16 of a Signed_int_16 would write 32768, which is an error.
WORDS = {
    "W_S16": (_T.SIGNED_INT_16, 15),
    "W_U16": (_T.UNSIGNED_INT_16, 16),
    "W_S32": (_T.SIGNED_INT_32, 16),
    "W_U32": (_T.UNSIGNED_INT_32, 16),
}
VALUE_TAGS = [
    *(Tag(each.name, each.data_type) for each in (*LIMITED, *FORMATS)),
    *(Tag(name, data_type) for name, (data_type, _) in WORDS.items()),
    *(Tag(name, _T.FLOATING_PT_32) for name in ("Tenth_Up", "Tenth_Down")),
    Tag("Held", _T.SIGNED_INT_16),
]
LIMITS, FORMS, BITS, TENTHS = "Limits", "Forms", "Bits", "Tenths"


def _limited(each: Limited, height: int) -> None:
    up_down(
        each.name,
        tag=each.name,
        step=each.step,
        limits=each.limits,
        settings=each.settings or {},
        height=height,
    )


def build_values(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with the types of tag and the formats that `build_controls` does not have."""
    with Panel(size, PLANT_LIGHT, tags=VALUE_TAGS) as hmi:
        with Screen(2, LIMITS, title_bar=False):
            with row(gap=2):
                for each in LIMITED[:-1]:
                    marks(each.name, *dict.fromkeys((*each.up, *each.down)))
            with grid(3):
                for each in LIMITED[:-1]:
                    _limited(each, 80)
        with Screen(3, FORMS, title_bar=False):
            for word in ("Hex", "Octal"):
                with row(gap=2):
                    for each in FORMATS:
                        if each.name.startswith(word):
                            marks(each.name, *dict.fromkeys((*each.up, *each.down)))
            with row(gap=2):
                marks("Held", 0, 1, 2, 3)
            with grid(3):
                for each in FORMATS:
                    _limited(each, 80)
                up_down("Held", tag="Held", step=1, limits=(0, 3), height=80)
        with Screen(4, BITS, title_bar=False):
            for names in (["W_S16", "W_U16"], ["W_S32", "W_U32"]):
                with row(gap=2):
                    for name in names:
                        marks(name, *(2**n for n in range(WORDS[name][1])))
            for name, (_, count) in WORDS.items():
                states = {2**n: str(n + 1) for n in range(count)}
                selector(name, tag=name, states=states, width=464, height=48)
        with Screen(5, TENTHS, title_bar=False):
            with row():
                _limited(LIMITED[-1], 80)
                one: Any = {"object_style": "one_button", "content.text": "Step"}
                less: Any = {**one, "operation": "subtract"}
                up_down("Tenth_Up", tag="Tenth_Up", step=0.1, settings=one, height=80)
                up_down("Tenth_Down", tag="Tenth_Down", step=0.1, settings=less, height=80)
            with row():
                for name in ("F32", "Tenth_Up", "Tenth_Down"):
                    numeric_display(name, tag=name, decimals=2)
            # C-more cannot compare such a tag, so the test compares the number on the screen with these.
            values = sorted({*LIMITED[-1].up, *LIMITED[-1].down, -0.1, -0.2})
            for some in (values[:5], values[5:]):
                with row(gap=5):
                    for value in some:
                        text(f"{value:.2f}", name=f"Same {value:.2f}", width=80, **SAME)
    return hmi


VALUES_OF_A_RECIPE: dict[str, tuple[TagDataType, float]] = {
    "Bit": (_T.DISCRETE, True),
    "Low": (_T.SIGNED_INT_16, -32768),
    "Lowest": (_T.SIGNED_INT_32, -(2**31)),
    "High": (_T.UNSIGNED_INT_16, 65535),
    "Highest": (_T.UNSIGNED_INT_32, 2**32 - 1),
    "Nines": (_T.BCD_INT_16, 9999),
    "All nines": (_T.BCD_INT_32, 10**8 - 1),
}
WORD_TAGS = [
    Tag("State", _T.UNSIGNED_INT_16),
    Tag("Ratio", _T.FLOATING_PT_32),
    *(Tag(name, data_type) for name, (data_type, _) in VALUES_OF_A_RECIPE.items()),
]
# The color of each message. C-more Micro shows none for the number 3.
MESSAGES = [
    MicroMessage(1, "Idle", 50),
    MicroMessage(2, "Runs", 20, Font("KOYO16x32LO", 24)),
    MicroMessage(255, "Last", 33, Font("KOYO32x32LO", 24)),
    MicroMessage(16, "Whole", 80, Font("KOYO16x32LO", 24)),
    # The bits of a BCD tag that holds 16 are those of the binary number 22.
    MicroMessage(22, "Bits", 64, Font("KOYO16x32LO", 24)),
]
WHOLE_TAGS = [
    Tag("S16", _T.SIGNED_INT_16),
    Tag("U16", _T.UNSIGNED_INT_16),
    Tag("B16", _T.BCD_INT_16),
    Tag("S32", _T.SIGNED_INT_32),
    Tag("U32", _T.UNSIGNED_INT_32),
    Tag("B32", _T.BCD_INT_32),
]
STATES, RECIPES, COPIES, WHOLE = "States", "Recipes", "Copies", "Whole numbers"
# The tags that a button writes, by name: the types of the tag that it copies and of this tag, and two values.
COPIED: dict[str, tuple[TagDataType, TagDataType, float, float]] = {
    "To bit": (_T.DISCRETE, _T.DISCRETE, True, False),
    "To S16": (_T.SIGNED_INT_16, _T.SIGNED_INT_16, -5, 1234),
    "To S32": (_T.SIGNED_INT_32, _T.SIGNED_INT_32, -100000, 2**31 - 1),
    "To U16": (_T.UNSIGNED_INT_16, _T.UNSIGNED_INT_16, 65535, 1),
    "To U32": (_T.UNSIGNED_INT_32, _T.UNSIGNED_INT_32, 2**32 - 1, 7),
    "To B16": (_T.BCD_INT_16, _T.BCD_INT_16, 9999, 12),
    "To B32": (_T.BCD_INT_32, _T.BCD_INT_32, 99999999, 34),
    "Wide U": (_T.UNSIGNED_INT_16, _T.UNSIGNED_INT_32, 65535, 3),
    "Wide B": (_T.BCD_INT_16, _T.BCD_INT_32, 1234, 8),
}
FIXED, TYPED = 77, -300  # The value of the button "Both", and the one that the operator enters.
WORD_TAGS += [
    Tag(f"{name}{of}", data_type)
    for name, (source, written, *_) in COPIED.items()
    for of, data_type in ((" from", source), ("", written))
]
WORD_TAGS += [Tag(name, _T.FLOATING_PT_32) for name in ("Real", "Real from")]


def build_words(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with the `text_lookup` and `recipe_button` objects."""
    with Panel(size, PLANT_LIGHT, tags=[*WORD_TAGS, *WHOLE_TAGS]) as hmi:
        with Screen(2, STATES, title_bar=False):
            with row(grow=1):
                numeric_entry("State", tag="State", grow=1)
                text_lookup("Pump", tag="State", grow=1)
        with Screen(3, RECIPES, title_bar=False):
            with row(gap=2):
                for name, (_, value) in VALUES_OF_A_RECIPE.items():
                    marks(name, *dict.fromkeys((0, int(value))))
            with row(grow=1):
                values = {name: value for name, (_, value) in VALUES_OF_A_RECIPE.items()}
                recipe_button("Load", values={**values, "Ratio": 1.25}, grow=1)
                zeros = {name: type(value)(0) for name, value in values.items()}
                recipe_button("Clear", values={**zeros, "Ratio": 0.0}, look="round", grow=1)
                recipe_button("Some", values={"Low": 0, "High": 65535}, grow=1)
            with row():
                numeric_display("Ratio", tag="Ratio", decimals=2)
                text("1.25", name="Same", **SAME)
        with Screen(4, COPIES, title_bar=False):
            for names in (list(COPIED)[:5], list(COPIED)[5:]):
                with row(gap=2):
                    for name in names:
                        more = (FIXED, TYPED) if name == "To S16" else ()
                        marks(name, *dict.fromkeys(map(int, (0, *COPIED[name][2:], *more))))
            with row():
                numeric_entry("Cola", tag="To S16 from")
                numeric_display("Cola", tag="Real from", decimals=2)
                numeric_display("Real", tag="Real", decimals=2)
            with row(grow=1):
                for n, real in ((1, 12.5), (2, -2.25)):
                    values = {f"{name} from": found[1 + n] for name, found in COPIED.items()}
                    recipe_button(f"Set {n}", values={**values, "Real from": real}, grow=1)
                pairs = {name: f"{name} from" for name in (*COPIED, "Real")}
                recipe_button("Copy", values_from=pairs, grow=1)
                pairs = {name: pairs[name] for name in ("To U32", "To bit")}
                recipe_button("Both", values={"To S16": FIXED}, values_from=pairs, grow=1)
        if size != PANEL_EA3_4IN:
            return hmi
        with Screen(5, WHOLE, title_bar=False):
            with row():
                recipe_button("16", values={tag.tag_name: 16 for tag in WHOLE_TAGS}, height=60)
                # The lower 16 bits of the number are 16.
                high = {tag.tag_name: 2**16 + 16 for tag in WHOLE_TAGS if "32" in tag.tag_name}
                recipe_button("65552", values=high, height=60)
            with grid(3):
                for tag in WHOLE_TAGS:
                    text_lookup(tag.tag_name, tag=tag.tag_name, height=88)
    return hmi


TEXT_TAGS = [
    *(Tag(name, _T.ASCII_STRING, data_count=12) for name in ("First", "Second", "Swapped")),
    Tag("Eight", _T.ASCII_STRING, data_count=8),
    Tag("Two", _T.ASCII_STRING, data_count=2),
    Tag("Twelve", _T.ASCII_STRING, data_count=12),
    Tag("Shown", _T.DISCRETE),
]
# What the buttons write, and then what the operator types.
WRITTEN = ("Mix 7 long", "second", "AB")
TYPED_TEXTS = ("ab 1", "ABC12345")
TEXTS, SAME_TEXTS, FRAMES = "Texts", "Same texts", "Frames"
# Texts with 12 characters, each with its lines in an object that is 8 characters wide.
TWELVE = {"ABCDEFGHIJKL": "ABCDEFGH\nIJKL", "ABCD EFGHIJK": "ABCD\nEFGHIJK"}
# A red. No other object has it, so a test finds the points of the letters by it.
LETTERS = 20
_LETTERS: Any = {"value.text_color": LETTERS}


def build_texts(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with `text_entry` and `text_display`, and with the texts that they show."""
    with Panel(size, PLANT_LIGHT, tags=TEXT_TAGS) as hmi:
        with Screen(2, TEXTS, title_bar=False, gap=4, padding=4):
            if size == PANEL_EA3_4IN:
                with row():
                    values = {"First": WRITTEN[0], "Second": WRITTEN[1]}
                    recipe_button("Long", values=values)
                    recipe_button("Short", values={"First": WRITTEN[2]})
                    recipe_button("Copy", values_from={"Second": "First"})
            pairs = ("First", "Second"), ("Eight", "Swapped")
            for names in pairs if size == PANEL_EA3_4IN else pairs[:1]:
                with row() if size == PANEL_EA3_4IN else column():
                    for name in names:
                        swapped: Any = {"byte_swap": True} if name == "Swapped" else {}
                        text_entry(name, tag=name, settings=_LETTERS | swapped)
            if size == PANEL_EA3_4IN:
                with row():
                    text_display("First", tag="First", settings=_LETTERS)
                    # Without byte_swap, the display shows the characters as they are in the tag.
                    text_display("Swapped", tag="Swapped", settings=_LETTERS)
        if size != PANEL_EA3_4IN:
            return hmi
        same: Any = {
            "font": Font("KOYO16x32LO", 24),
            "settings": {"content.text_color": LETTERS, "content.back_color": 14},
        }
        with Screen(3, SAME_TEXTS, title_bar=False), grid(2):
            for words in (*WRITTEN, *TYPED_TEXTS, "ba1 "):
                text(words, name=words, height=40, **same)
        with Screen(4, FRAMES, title_bar=False):
            with row():
                recipe_button("AB", values={"Two": WRITTEN[2]})
                for name, words in zip(("Word", "Words"), TWELVE, strict=True):
                    recipe_button(name, values={"Twelve": words})
                button("Seen", tag="Shown", action="toggle")
            with row(gap=4):
                for frame in ("none", "default", "simple", "raised", "double"):
                    # The lowest object that pycmore accepts.
                    high = 32 + micro_text_edges(FRAME.held(frame), None, groove=True, height=0)[1]
                    settings = {**_LETTERS, "frame": frame}
                    text_display(
                        "", tag="Two", name=frame, width=88, height=high, settings=settings
                    )
            small = Font("KOYO8x16LO", 12)
            bare: Any = {"settings": {**_LETTERS, "frame": "none", "value.font": small}}
            with row():
                # The smallest objects that pycmore accepts for 12 characters.
                text_display("", tag="Twelve", name="line", width=96, height=16, **bare)
                text_display("", tag="Twelve", name="lines", width=64, height=32, **bare)
                text_display(
                    "", tag="Two", name="seen", width=88, height=32, visible="Shown", **bare
                )
            with row(gap=4):
                for words in (each for pair in TWELVE.items() for each in pair):
                    text(
                        words,
                        name=words,
                        width=110,
                        height=32,
                        font=small,
                        settings=same["settings"],
                    )
    return hmi


@dataclass(frozen=True)
class Compared:
    """An alarm that compares a number: its color, a number for which it is silent, and what each number does."""

    color: Any
    comparison: str
    limit: int
    silent: int
    acts: dict[int, bool]


# Each has a tag of its own, and the numbers just before, at and just after the limit.
COMPARED = {
    "EQ": Compared("red", "==", 300, 0, {299: False, 300: True, 301: False}),
    "NE": Compared("blue", "!=", 300, 300, {299: True, 300: False, 301: True}),
    "LT": Compared("purple", "<", 300, 300, {299: True, 300: False, 301: False}),
    "GT": Compared("green", ">", 300, 0, {299: False, 300: False, 301: True}),
    "LE": Compared("cyan", "<=", 300, 301, {299: True, 300: True, 301: False}),
    "GE": Compared("yellow", ">=", 300, 0, {299: False, 300: True, 301: True}),
    # 258 is 0x258 in a BCD tag. Compared as such a number, 257 would act too.
    "BCD": Compared("off", ">=", 258, 0, {257: False, 258: True, 259: True}),
}
# The numbers of the tags for which no alarm acts. The alarm of DOOR acts while it is off.
SILENT = {name: each.silent for name, each in COMPARED.items()} | {
    "FAULT": 0,
    "DOOR": 1,
    "QUIET": 0,
}
FAULT, DOOR_OPEN = "Pump fault", "Door open"
ALARMS = [
    MicroAlarm(FAULT, when("FAULT", "==", 1)),
    MicroAlarm(DOOR_OPEN, when("DOOR", "==", 0), ("red", "normal")),
    MicroAlarm("", when("QUIET", "!=", 0), "normal"),
    *(MicroAlarm("", when(tag, c.comparison, c.limit), c.color) for tag, c in COMPARED.items()),
]
ALARM_TAGS = [
    *(Tag(name, _T.DISCRETE) for name in ("FAULT", "DOOR", "QUIET")),
    *(Tag(name, _T.UNSIGNED_INT_16) for name in COMPARED if name != "BCD"),
    Tag("BCD", _T.BCD_INT_16),
]
# The buttons that set the tags of several alarms.
TOGETHER: dict[str, dict[str, int]] = {
    "Silent": {},
    "Fault": {"FAULT": 1},
    "Door": {"DOOR": 0},
    "Both": {"FAULT": 1, "DOOR": 0},
    "Fault, 300": {"FAULT": 1, "EQ": 300},
    "300": {"EQ": 300},
    "Quiet, 300": {"QUIET": 1, "EQ": 300},
}
STATES_OF_ALARMS, FIRST_NUMBERS, MORE_NUMBERS = "Alarms", "Numbers", "More numbers"


def build_alarms(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with a button for each state that a test of `ALARMS` needs.

    A backlight changes the color of everything, also that of the keypad and of a mark. So the tests press buttons,
    and type nothing.
    """
    screens = {
        STATES_OF_ALARMS: TOGETHER,
        FIRST_NUMBERS: {"Silent": {}} | _numbers_of("EQ", "NE", "LT"),
        MORE_NUMBERS: {"Silent": {}} | _numbers_of("GT", "LE", "GE"),
        "BCD": {"Silent": {}} | _numbers_of("BCD"),
    }
    with Panel(size, PLANT_LIGHT, tags=ALARM_TAGS) as hmi:
        for number, (title, buttons) in enumerate(screens.items(), 2):
            with Screen(number, title, title_bar=False):
                with column(gap=4):
                    if title == STATES_OF_ALARMS:
                        for words in (FAULT, DOOR_OPEN):
                            text(words, name=f"Same {words}", font=_BANNER, height=36)
                    with grid(4, gap=4):
                        for label, values in buttons.items():
                            recipe_button(label, values=SILENT | values, width=112, height=60)
    return hmi


_BANNER = Font("KOYO16x32LO", 24)


def _numbers_of(*names: str) -> dict[str, dict[str, int]]:
    """Return the buttons that give the tag of each alarm of *names* its numbers."""
    return {f"{name} {number}": {name: number} for name in names for number in COMPARED[name].acts}


# The limits of a scale for each type of tag. The numbers of the buttons follow from them.
SCALES: dict[str, tuple[TagDataType, float, float]] = {
    "S16": (_T.SIGNED_INT_16, -100, 300),
    "U16": (_T.UNSIGNED_INT_16, 10000, 60000),
    "S32": (_T.SIGNED_INT_32, -100000, 100000),
    "U32": (_T.UNSIGNED_INT_32, 10**9, 39 * 10**8),
    "B16": (_T.BCD_INT_16, 1000, 9000),
    "B32": (_T.BCD_INT_32, 10**7, 9 * 10**7),
    "F32": (_T.FLOATING_PT_32, -0.5, 0.5),
}
# The buttons, and which part of the scale is below the number that each of them writes. "Below" and "Above"
# write a number that is outside the limits.
PARTS = {"Below": -0.1, "Low": 0.0, "Quarter": 0.25, "High": 1.0, "Above": 1.1}
DIAL_TAGS = [
    *(Tag(name, data_type) for name, (data_type, *_) in SCALES.items()),
    Tag("Tenths", _T.SIGNED_INT_16),
]
SET, BARS, GAUGES, LOOKS = "Set", "Bars", "Gauges", "Looks"
# The colors of the needle and of the filled part of a bar. No other object has them.
NEEDLE, FILLED, TRACK = 20, 21, 80
# A light color that differs from the color of the page.
_BACK = 14
_BAR: Any = {"bar_color": FILLED, "track_color": TRACK, "back_color": _BACK}
_GAUGE: Any = {"needle_color": NEEDLE, "back_color": _BACK}
ARCS = ((90, 180), (180, 180), (0, 180), (315, 90), (135, 90), (225, 90), (45, 90))


def written(part: float) -> dict[str, float]:
    """Return the number of each tag of `build_dials` for a *part* of its scale."""
    numbers: dict[str, float] = {
        name: round(low + part * (high - low), 6) for name, (_, low, high) in SCALES.items()
    }
    whole = {name: int(number) for name, number in numbers.items() if name != "F32"}
    return {**numbers, **whole, "Tenths": round(1000 * part)}


def build_dials(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with the `bar` and `gauge` objects. Only an EA3-T4CL has room for every object."""
    whole = size == PANEL_EA3_4IN
    names = [*SCALES] if whole else ["S16"]
    with Panel(size, PLANT_LIGHT, tags=DIAL_TAGS) as hmi:
        with Screen(2, SET, title_bar=False), grid(3):
            for name, part in PARTS.items():
                recipe_button(name, values=written(part), width=92, height=100)
        with Screen(3, BARS, title_bar=False, gap=2, padding=2), grid(2 if whole else 1, gap=2):
            for name in names:
                few: Any = {"divisions.major": 2, "divisions.minor": 1}
                bar("", tag=name, limits=SCALES[name][1:], height=64, settings=_BAR | few)
            if whole:
                tenths: Any = {"divisions.tick_numbers": False}
                bar(
                    "Tenths",
                    tag="Tenths",
                    limits=(0, 100),
                    decimals=1,
                    height=64,
                    settings=_BAR | tenths,
                )
        with Screen(4, GAUGES, title_bar=False, gap=2, padding=2), grid(3 if whole else 1, gap=2):
            for name in names:
                few = {"divisions.major": 2, "divisions.minor": 1}
                if name in ("U32", "B32"):  # These numbers are too long for the size.
                    few["divisions.tick_numbers"] = False
                gauge(
                    "",
                    tag=name,
                    limits=SCALES[name][1:],
                    width=157,
                    height=86,
                    settings=_GAUGE | few,
                )
            if whole:
                zones: Any = {"warning": (50, 80), "danger": (80, 100)}
                hidden: Any = {**_GAUGE, "divisions.tick_numbers": False}
                gauge(
                    "Tenths",
                    tag="Tenths",
                    limits=(0, 100),
                    decimals=1,
                    zones=zones,
                    width=157,
                    height=86,
                    settings=hidden,
                )
        if not whole:
            return hmi
        with Screen(5, LOOKS, title_bar=False, gap=2, padding=2):
            with row():
                for look in ("up", "down", "left"):
                    bar(
                        "",
                        tag="S16",
                        limits=(-100, 300),
                        look=look,
                        name=look,
                        width=80,
                        height=84,
                        settings=_BAR | few,
                    )
                back = {**_GAUGE, "movement": "counter_clockwise", "start_angle": 90}
                gauge(
                    "",
                    tag="S16",
                    limits=(-100, 300),
                    name="Back",
                    width=200,
                    height=84,
                    settings=back,
                )
            with grid(4, gap=2):
                for start, sweep in ARCS:
                    arc = {**_GAUGE, "start_angle": start, "sweep": sweep, "divisions.major": 2}
                    gauge(
                        "",
                        tag="S16",
                        limits=(-100, 300),
                        name=f"Arc {start} {sweep}",
                        width=117,
                        height=88,
                        settings=arc,
                    )
    return hmi


KINDS, PENS, LEVEL = "Kinds", "Pens", "Level"
ADD = Tag("Add", _T.DISCRETE)
# The numbers of the two lines of `PENS`. Both have the scale of "S16", so they are at 3/4 and 1/4 of it.
PEN_VALUES = {"S16": 200, "Tenths": 0}
_TWENTY_SECONDS = 1 / 3  # In minutes.


def build_trends(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with the `trend` objects. Only an EA3-T4CL has room for each type of number."""
    names = [*SCALES] if size == PANEL_EA3_4IN else ["S16"]
    with Panel(size, PLANT_LIGHT, tags=[*DIAL_TAGS, ADD]) as hmi:
        with Screen(2, KINDS, title_bar=False, gap=4, padding=4):
            with row(gap=2):
                for name, part in PARTS.items():
                    recipe_button(name, values=written(part), width=60, height=40)
            with grid(3 if len(names) > 1 else 1):
                for name in names:
                    trend(
                        "",
                        tag=name,
                        limits=SCALES[name][1:],
                        minutes=_TWENTY_SECONDS,
                        name=f"TR_{name}",
                        height=66,
                        settings={"y_axis.major": 2},
                    )
        with Screen(3, PENS, title_bar=False):
            with row():
                recipe_button("Numbers", values=PEN_VALUES, width=140, height=44)
                button("Add", tag=ADD, action="toggle", width=140, height=44)
            pens: Any = {"S16": "Tank", "Tenths": "Set point"}
            by_tag = {"trigger_tag": ADD, "points": 5}
            limits = SCALES["S16"][1:]
            trend(
                "Two lines", tags=pens, limits=limits, name="TR_Pens", height=160, settings=by_tag
            )
        with Screen(4, LEVEL, title_bar=False):
            axes = {"x_axis.title": "20 seconds", "y_axis.title": "Liters"}
            trend(
                "Level",
                tag="S16",
                limits=SCALES["S16"][1:],
                minutes=_TWENTY_SECONDS,
                name="TR_Level",
                settings=axes,
            )
    return hmi


def write(folder: Path, size: Any = PANEL_EA3_4IN, make: Callable[[Any], Any] = build) -> Path:
    """Write a project for C-more Micro to *folder*, which it also stores as its own folder.

    *make* is `build`, `build_controls`, `build_values`, `build_words`, `build_texts`, `build_alarms`,
    `build_dials`, `build_drawings`, `build_overlaps`, `build_panel`, `build_states` or `build_trends`.
    """
    path = folder / "simulator.mgp"
    write_micro(
        path,
        make(size),
        messages=MESSAGES if make is build_words else None,
        alarms=ALARMS if make is build_alarms else None,
    )
    _store_folder(path)
    return path


def _store_folder(path: Path) -> None:
    """Make the folder of the project at *path* the one that it stores as its own."""
    container = parse_container(path.read_bytes(), MICRO)
    first, *others = container.sections
    assert first is not None  # `write_micro` always writes it.
    sections = (with_folder(first, f"{path.parent}\\"), *others)
    path.write_bytes(format_container(type(container)(sections, container.screens), MICRO))


# The color of each label. No other part of an object has it.
LABEL_BACK = 56
LABELS, FONTS, LOOKUPS = "Labels", "Label fonts", "Lookups"
_ARIAL_12 = Font("Arial", 12)
_BIG, _PLAIN = Font("KOYO16x32LO", 24), Font("KOYO8x16LO", 12)


@dataclass(frozen=True)
class Labeled:
    """An object with a label, and how many lines of the label EA1-PGM has room for."""

    kind: str
    size: tuple[int, int]
    lines: int
    given: int
    font: Font = _ARIAL_12
    frame: str = "simple"


KINDS_WITH_LABEL = (
    *("numeric_entry", "numeric_display", "text_lookup", "text_display", "text_entry", "lamp"),
    *("lock", "button", "up_down", "selector"),
)
# A line of Arial 12 has 18 pixels.
LABELED = [
    Labeled(kind, (38, height), 2, given)
    for height, given in ((112, 5), (76, 3), (75, 2))
    for kind in KINDS_WITH_LABEL
]
_ARIAL_24 = Font("Arial", 24)  # A line has 36 pixels.
LABELED += [
    Labeled("bar", (38, 108), 2, 2, _ARIAL_24, frame=""),
    Labeled("bar", (38, 107), 2, 1, _ARIAL_24, frame=""),
    Labeled("bar", (38, 71), 2, 2, frame=""),
]
LABELED_FONTS = [
    Labeled("numeric_entry", (183, 84), 2, 2, Font("Arial", 16, bold=True)),
    Labeled("numeric_entry", (60, 84), 2, 9, Font("KOYO6x8LO", 6)),
    Labeled("numeric_entry", (60, 84), 3, 4, Font("Arial", 9)),
    Labeled("numeric_entry", (60, 84), 2, 1, Font("Arial", 18)),
    Labeled("numeric_entry", (60, 84), 1, 1, Font("Arial", 9)),
    *(
        Labeled("lamp", (40, height), 2, given, frame=frame)
        for height, given in ((58, 2), (57, 1))
        for frame in ("none", "default", "raised", "double")
    ),
]
"""The labels that lose a line, and those that get one more, in each frame."""


@dataclass(frozen=True)
class Lookup:
    """A `text_lookup`, its message in digits, and how many of the digits an operator sees."""

    text: str
    size: tuple[int, int]
    seen: int
    font: Font = _BIG
    frame: str = "simple"
    label: str = ""


LOOKUP_CASES = [
    # The lowest object with a line of 32 pixels in each frame, and one that is a pixel lower.
    *(
        Lookup("88", (60, high + more), 2 * (more == 0), frame=frame)
        for frame, high in (
            ("none", 32),
            ("simple", 38),
            ("raised", 41),
            ("default", 42),
            ("double", 44),
        )
        for more in (0, -1)
    ),
    # A character has 16 pixels.
    Lookup("8", (22, 40), 1),
    Lookup("8", (21, 40), 0),
    Lookup("8", (26, 44), 1, frame="default"),
    Lookup("8", (25, 44), 0, frame="default"),
    # A long text goes on in the next line, at a space if there is one.
    Lookup("88 88", (60, 70), 4),
    Lookup("88 88", (60, 69), 2),
    Lookup("888 88888", (70, 38), 8, _PLAIN),
    Lookup("888 88888", (70, 37), 3, _PLAIN),
    Lookup("8" * 12, (70, 38), 12, _PLAIN),
    Lookup("8" * 12, (70, 37), 8, _PLAIN),
    # A label of two lines takes three lines from 76 pixels on.
    *(
        Lookup("88", (60, high), seen, label="L\nL")
        for high, seen in ((73, 0), (74, 2), (75, 2), (76, 0))
    ),
]


def with_messages(cases: list[Lookup]) -> tuple[list[Tag], dict[int, MicroMessage]]:
    """Return the tag and the message of each of *cases*. The number of the message is the last part of the tag."""
    messages = {
        n: MicroMessage(n, each.text, LETTERS, each.font) for n, each in enumerate(cases, 1)
    }
    return [Tag(f"M{n}", _T.UNSIGNED_INT_16) for n in messages], messages


def _large(tags: list[Tag]) -> dict[str, StyledObject]:
    """Return a large object of each kind. A call with a size that shows no number would raise an error."""
    big: Any = {"width": 200, "height": 116}
    look: Any = {"settings": {"label.back_color": LABEL_BACK}}
    number: Any = {"settings": {**look["settings"], **_LETTERS}, "digits": 1}
    hidden = {"divisions.tick_numbers": False, "display.shown": False}
    plain: Any = {"settings": {**look["settings"], **hidden}}
    red: Any = {
        "settings": {**look["settings"], "on.text_color": LETTERS, "off.text_color": LETTERS}
    }
    made: dict[str, Callable[[], None]] = {
        "numeric_entry": lambda: numeric_entry("L", tag="N", limits=(0, 9), **big, **number),
        "numeric_display": lambda: numeric_display("L", tag="N", **big, **number),
        "text_lookup": lambda: text_lookup("L", tag="N", **big, **look),
        "text_display": lambda: text_display("L", tag="S", font=_PLAIN, **big, **look),
        "text_entry": lambda: text_entry("L", tag="S", font=_PLAIN, **big, **look),
        "lamp": lambda: lamp("L", tag="B", on="On", off="Off", **big, **red),
        "lock": lambda: lamp("L", tag="B", look="lock", **big, **look),
        "button": lambda: button("Go", tag="B", action="toggle", label="L", **big, **look),
        "up_down": lambda: up_down("L", tag="N", step=1, **big, **look),
        "selector": lambda: selector("L", tag="N", states={1: "A", 2: "B"}, **big, **look),
        "bar": lambda: bar("L", tag="N", limits=(0, 100), **big, **plain),
    }
    found = {}
    for kind, make in made.items():
        with (
            Panel(PANEL_EA3_4IN, PLANT_LIGHT, tags=tags) as hmi,
            Screen(1, "Large", title_bar=False),
        ):
            make()
        (obj, *_) = hmi.screens[0].objects
        assert isinstance(obj, StyledObject)
        found[kind] = replace(obj, from_call=None, added_by=None)
    return found


def _placed(sizes: list[tuple[int, int]]) -> list[Rect]:
    """Return a place for each of *sizes*, in rows from the top of an EA3-T4CL."""
    x = y = high = 0
    found = []
    for width, height in sizes:
        if x + width > PANEL_EA3_4IN.width:
            x, y, high = 0, y + high + 1, 0
        found.append(Rect(x, y, width, height))
        x, high = x + width + 1, max(high, height)
    assert y + high <= PANEL_EA3_4IN.height
    return found


def write_labels(folder: Path) -> tuple[Path, list[ea9_objects.Screen], list[Tag]]:
    """Write the project with the labels and the lookups. Return its path, its screens and its tags.

    pycmore refuses some of the objects in a call, or warns.
    """
    more, messages = with_messages(LOOKUP_CASES)
    tags = [
        Tag("N", _T.UNSIGNED_INT_16),
        Tag("B", _T.DISCRETE),
        Tag("S", _T.ASCII_STRING, data_count=2),
    ]
    tags += more
    large = _large(tags)

    def labeled(number: int, each: Labeled, rect: Rect) -> StyledObject:
        label = {"label.text": "\n".join("L" * each.lines), "label.font": each.font}
        fields = {**label, **({"frame": FRAME.held(each.frame)} if each.frame else {})}
        return replace(with_fields(large[each.kind], fields), name=f"L{number}", rect=rect)

    def lookup(number: int, each: Lookup, rect: Rect) -> StyledObject:
        label = {"label.shown": bool(each.label), "label.text": each.label, "label.font": _ARIAL_12}
        fields = {**label, "frame": FRAME.held(each.frame), "tag": f"M{number}"}
        return replace(with_fields(large["text_lookup"], fields), name=f"M{number}", rect=rect)

    pages: dict[str, list[StyledObject]] = {}
    for title, cases in ((LABELS, LABELED), (FONTS, LABELED_FONTS)):
        # The highest ones come first, so that the rows are low.
        order = sorted(enumerate(cases), key=lambda each: -each[1].size[1])
        places = _placed([each.size for _, each in order])
        pages[title] = [labeled(*each, rect) for each, rect in zip(order, places, strict=True)]
    order = sorted(enumerate(LOOKUP_CASES, 1), key=lambda each: -each[1].size[1])
    *places, below = _placed([*(each.size for _, each in order), (60, 40)])
    pages[LOOKUPS] = [lookup(*each, rect) for each, rect in zip(order, places, strict=True)]
    with Panel(PANEL_EA3_4IN, PLANT_LIGHT, tags=tags) as hmi, Screen(1, "Set", title_bar=False):
        recipe_button("Set", values={f"M{n}": n for n in messages}, width=60, height=60)
    (press, *_) = hmi.screens[0].objects
    assert isinstance(press, StyledObject)
    pages[LOOKUPS].append(replace(press, rect=below, from_call=None, added_by=None))
    screens = [
        ea9_objects.Screen(n, title, tuple(objects), panel=PANEL_EA3_4IN)
        for n, (title, objects) in enumerate(pages.items(), 2)
    ]
    path = folder / "labels.mgp"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        write_micro(path, screens, tags, messages=messages)
    _store_folder(path)
    return path, screens, tags


def write_moved(folder: Path, make: Callable[[Any], Any] = build) -> tuple[Path, ScreenProject]:
    """Write the same project after `move_screens` moved it to a CM5-T4W. Return the path and the screens."""
    moved = move_screens(read_micro(write(folder, make=make)), PANEL_4IN)
    path = folder / "moved.eap9"
    write_ea9(path, moved.screens, moved.tags)
    return path, moved


CLAMP = Tag("Clamp", _T.DISCRETE)
DRAWINGS = "Drawings"
# The lamps that hide while the clamp is on.
OPEN_ONLY = "Open only"


def build_drawings(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with the lamps that show a drawing. An EA3-T6CL has no room for two of the objects.

    It has one screen, because EA1-PGM can ask whether to save a project with several screens before it starts
    the simulator.
    """
    none: Any = {"frame": "none"}
    with (
        Panel(size, PLANT_LIGHT, tags=[CLAMP]) as hmi,
        Screen(2, DRAWINGS, title_bar=False, gap=4, padding=4),
    ):
        with row():
            double: Any = {"frame": "double"}
            big: Any = {"width": 156, "height": 125, "settings": double}
            lamp("Clamp", tag=CLAMP, look="lock", name="Clamp", **big)
            tall: Any = {"width": 97, "height": 124, "settings": none}
            lamp("Fill", tag=CLAMP, look="green_lamp", name="Fill", **tall)
            if size != PANEL_EA3_6IN:
                hidden: Any = {"visible": when(CLAMP, "==", 0), "width": 90, "height": 60}
                lamp(OPEN_ONLY, tag=CLAMP, look="lock", name=OPEN_ONLY, **hidden)
                button("Toggle", tag=CLAMP, action="toggle", width=100, height=60)
        with row():
            for look, side in (("lock", 38), ("face", 60), ("red_led", 45), ("yellow_square", 50)):
                word: Any = look
                lamp(
                    "", tag=CLAMP, look=word, name=look, width=side + 20, height=side, settings=none
                )
    return hmi


LISTS, LIGHT, PUMPS = "Lists", "Light", "Pumps"


def build_panel(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with the objects that change what the panel shows: `screen_list` and `brightness`."""
    opens: Any = {"object_type": "popup", "content.text": "Screens"}
    numbers = {**opens, "content.text": "Numbers", "button_text": "screen_number"}
    with Panel(size, PLANT_LIGHT) as hmi:
        with Screen(2, LISTS):
            # The simulator lists the screens in the order of their numbers.
            screen_list(to=[PUMPS, LIGHT], label="Menu", settings=opens, at=(8, 74, 140, 90))
            screen_list(to=[PUMPS, LIGHT], settings=numbers, at=(170, 74, 140, 90))
        with Screen(3, LIGHT):
            brightness("Brightness", at=(8, 40, 149, 128), name="Labeled")
            brightness("", at=(170, 60, 140, 80), name="Plain")
        with Screen(4, PUMPS):
            text("The pumps")
    return hmi


PICTURES = "Pictures"
RED, GREEN, BLUE, YELLOW = (200, 0, 0), (0, 144, 0), (0, 0, 200), (240, 240, 0)
# The colors of the upper left, upper right, lower left and lower right quarter of each file. None is clear.
QUARTERS: dict[str, tuple[Any, Any, Any, Any]] = {
    "all": (RED, GREEN, BLUE, YELLOW),
    "clear": (None, GREEN, BLUE, None),
    "on": (GREEN, GREEN, GREEN, YELLOW),
    "off": (RED, RED, RED, YELLOW),
    "one": (BLUE, BLUE, YELLOW, YELLOW),
    "two": (YELLOW, YELLOW, BLUE, BLUE),
}
_COLORS = (RED, GREEN, BLUE, YELLOW)
# The files of an object with as many pictures as EA1-PGM offers. Each has other colors.
MANY = [f"many{n}" for n in range(17)]
QUARTERS |= {
    name: (_COLORS[n // 16], _COLORS[n // 4 % 4], _COLORS[n % 4], YELLOW)
    for n, name in enumerate(MANY)
}


def save_pictures(folder: Path) -> dict[str, str]:
    """Save a file of 32 x 20 pixels for each of `QUARTERS`, and a large one, and return their paths."""
    found = {}
    for name, colors in [*QUARTERS.items(), ("large", QUARTERS["all"])]:
        width, height = (96, 60) if name == "large" else (32, 20)
        points = [
            colors[2 * (y >= height // 2) + (x >= width // 2)]
            for y in range(height)
            for x in range(width)
        ]
        pixels = b"".join(bytes(color or (0, 0, 0)) for color in points)
        path = folder / f"{name}.png"
        path.write_bytes(
            png_of(PictureFile(width, height, pixels, bytes(255 * (c is not None) for c in points)))
        )
        found[name] = str(path)
    return found


BIT, STEP = Tag("PICTURE BIT", _T.DISCRETE), Tag("PICTURE STEP", _T.UNSIGNED_INT_16)
MANY_STEP = Tag("PICTURE MANY", _T.UNSIGNED_INT_16)


def build_pictures(folder: Path, size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with pictures of files that `save_pictures` puts into *folder*.

    An EA3-T6CL has only the pictures that do not need a press.
    """
    files = save_pictures(folder)
    simple: Any = {"settings": {"frame": "simple"}}
    with (
        Panel(size, PLANT_LIGHT, tags=[BIT, STEP, MANY_STEP]) as hmi,
        Screen(2, PICTURES, title_bar=False),
    ):
        picture(files["all"], at=(8, 8, 32, 20), name="Own")
        picture(files["all"], at=(48, 8, 64, 40), name="Twice")
        picture(files["all"], at=(120, 8, 60, 60), name="High")
        picture(files["large"], at=(188, 8, 48, 30), name="Less")
        picture(files["clear"], at=(244, 8, 32, 20), name="Clear")
        picture(
            tag=BIT, on=files["on"], off=files["off"], at=(8, 80, 76, 60), name="Lamp", **simple
        )
        picture(files["all"], at=(92, 80, 32, 20), visible=BIT, name="Seen")
        picture_button(
            tag=BIT,
            on=files["on"],
            off=files["off"],
            action="toggle",
            label="Go",
            at=(132, 80, 80, 90),
            name="Button",
        )
        if size != PANEL_EA3_6IN:
            picture(
                tag=STEP,
                states={1: files["one"], 3: files["two"]},
                at=(300, 8, 32, 20),
                name="States",
            )
            up_down("", tag=STEP, step=1, at=(300, 100, 140, 80), name="Step")
            states = {n: files[name] for n, name in enumerate(MANY)}
            picture(tag=MANY_STEP, states=states, at=(340, 8, 32, 20), name="Many")
            numeric_entry("", tag=MANY_STEP, at=(300, 190, 140, 70), name="Many Step")
    return hmi


ON_BOXES, ON_EACH_OTHER, PRESSED = "On boxes", "On each other", "Pressed"
OVERLAP_TAGS = [
    Tag("Level", _T.SIGNED_INT_16),
    *(Tag(name, _T.DISCRETE) for name in ("Shown", "Run", "Fault", "Low", "High", "Under")),
]
EDGES = (1, 3, 10)
"""By how many pixels a number and a text overlap."""


def build_overlaps(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with objects that lie on each other. pycmore warns about most of these places."""
    seen = when("Shown", "==", 1)
    toggle: Any = {"action": "toggle"}
    filled: Any = {"settings": {"on_color": 45}}
    no_numbers: Any = {"settings": {"divisions.tick_numbers": False}}
    with Panel(size, PLANT_LIGHT, tags=OVERLAP_TAGS) as hmi:
        with Screen(2, ON_BOXES, title_bar=False):
            numeric_entry("Level", tag="Level", at=(4, 4, 100, 60))
            button("Show", tag="Shown", at=(110, 4, 90, 60), name="Show", **toggle)
            for name, x, condition in (("Still", 4, None), ("Changes", 242, seen)):
                box(at=(x, 70, 234, 198), visible=condition, name=name, **filled)
                numeric_display("N", tag="Level", at=(x + 6, 76, 100, 60), name=f"{name} number")
                numeric_entry("E", tag="Level", at=(x + 114, 76, 100, 60), name=f"{name} entry")
                lamp("L", tag="Run", at=(x + 6, 142, 60, 60), name=f"{name} lamp")
                button("B", tag="Run", at=(x + 6, 208, 60, 50), name=f"{name} button", **toggle)
                bar(
                    "B",
                    tag="Level",
                    limits=(0, 100),
                    at=(x + 74, 142, 94, 116),
                    name=f"{name} bar",
                    **no_numbers,
                )
        with Screen(3, ON_EACH_OTHER, title_bar=False):
            numeric_entry("Level", tag="Level", at=(4, 4, 100, 60))
            button("Run", tag="Run", at=(110, 4, 90, 60), name="Run", **toggle)
            button("Fault", tag="Fault", at=(206, 4, 90, 60), name="Fault", **toggle)
            for n, shared in enumerate(EDGES):
                x = 4 + 110 * n
                numeric_display("", tag="Level", at=(x, 70, 100, 36), name=f"Number {shared}")
                text("Speed", at=(x, 106 - shared, 100, 24), name=f"Text {shared}")
            lamp("Low", tag="Run", at=(4, 150, 140, 80), name="Low lamp")
            numeric_display("", tag="Level", at=(50, 180, 86, 40), name="High number")
            numeric_display("Low", tag="Level", at=(160, 150, 140, 80), name="Low number")
            lamp("High", tag="Fault", at=(240, 160, 50, 50), name="High lamp")
            bar(
                "Low", tag="Level", limits=(0, 100), at=(320, 150, 140, 100), name="Low bar",
                **no_numbers,
            )  # fmt: skip
            lamp("", tag="Fault", visible=when("Run", "==", 1), at=(350, 180, 60, 40), name="Seen")
        with Screen(4, PRESSED, title_bar=False):
            with row(gap=2):
                for tag in ("Low", "High", "Under"):
                    marks(tag, 0, 1)
            button("Low", tag="Low", at=(4, 40, 120, 70), name="Low", **toggle)
            button("High", tag="High", at=(64, 40, 120, 70), name="High", **toggle)
            button("Under", tag="Under", at=(200, 40, 130, 70), name="Under", **toggle)
            lamp("Lamp", tag="Fault", at=(270, 50, 50, 50), name="Lamp")
            button("Under 2", tag="Low", at=(4, 130, 120, 70), name="Under a label", **toggle)
            numeric_entry("Label", tag="Level", at=(4, 180, 120, 70), name="Entry")
            button("Under 3", tag="Under", at=(350, 40, 120, 60), name="Under a button", **toggle)
            button("Up", label="Label", tag="High", at=(350, 80, 120, 90), name="Labeled", **toggle)
            numeric_entry("Level", tag="Level", at=(200, 130, 130, 70), name="Covered entry")
            lamp("Lamp 2", tag="Fault", at=(270, 140, 50, 50), name="Lamp 2")
            button(
                "Under 4", tag="Under", at=(350, 176, 120, 92), name="Under an up_down", **toggle
            )
            up_down("Step", tag="Level", step=1, at=(350, 176, 120, 92), name="Step")
            button("Under 5", tag="Under", at=(200, 204, 130, 64), name="Under a number", **toggle)
            numeric_display("Shown", tag="Level", at=(200, 204, 130, 64), name="Number")
    return hmi


DISPLAYS, LOOK_ALIKES = "Displays", "Same looks"
WORDS_OF_STATES = {-2: "Jam", 0: "Off", 2: "Stopped", 6: "Running", 9: "Fault", 11: "Held"}
ROLES_OF_STATES = {-2: "warning", 0: "light", 6: "success", 9: "danger", 11: "info"}
"""The number 2 has no role."""
WITHOUT_TEXT = (1, 7, -1)


def build_states(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` with displays of a text for each number, and a text that looks the same for each number."""
    place: Any = {"width": 148, "height": 70, "font": Font("Arial", 16, bold=True)}
    states: Any = {"states": WORDS_OF_STATES, "roles": ROLES_OF_STATES}
    with Panel(size, PLANT_LIGHT, tags=[Tag("State", _T.SIGNED_INT_16)]) as hmi:
        with Screen(2, DISPLAYS, title_bar=False), row():
            numeric_entry("Number", tag="State", name="Entry")
            with column():
                text_display("Label", tag="State", name="Labeled", **states, **place)
                text_display("", tag="State", name="Plain", **states, **place)
                text_display(
                    "", tag="State", name="Seen", visible=when("State", ">", 2), **states, **place
                )
        with Screen(3, LOOK_ALIKES, title_bar=False), grid(3):
            for number, words in WORDS_OF_STATES.items():
                look = PLANT_LIGHT.colors(ROLES_OF_STATES.get(number, "reading"))
                colors = {"content.text_color": look.text, "content.back_color": look.back}
                text(
                    words,
                    name=f"Same {number}",
                    settings={"frame": "simple", **colors},
                    **place,
                )
    return hmi
