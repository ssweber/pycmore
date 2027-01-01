"""Check the warnings about a number or a text that C-more shows or writes wrong, or does not show at all.

`tests/test_simulator_numbers_live.py` shows most of these cases in the simulators of C-more 9.03 and of the EA9 editor.
"""

from __future__ import annotations

import itertools
import re
import warnings
from collections.abc import Callable, Collection
from functools import partial, partialmethod
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._draw import Lines
from pycmore.ea9._number_formats import bcd_state
from pycmore.ea9._object import StyledObject
from pycmore.ea9._panels import EA9_PANELS
from pycmore.ea9.kinds._scales import Scale
from pycmore.ea9.kinds.meters import BarMeter
from pycmore.ea9.kinds.up_downs import Thumbwheel
from pycmore.screens import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PANEL_EA9_6IN,
    PANEL_EA9_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Font,
    Panel,
    Screen,
    Style,
    bar,
    button,
    clock,
    column,
    gauge,
    grid,
    lamp,
    language_button,
    numeric_display,
    numeric_entry,
    picture,
    recipe_button,
    row,
    screen_button,
    selector,
    slider,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
)
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report
from .test_ea9_images import png

T = TagDataType
CM5, EA9, MICRO = PANEL_7IN, PANEL_EA9_7IN, PANEL_EA3_6IN
THEMES = {
    "classic": CLASSIC,
    "material dark": MATERIAL_DARK,
    "material light": MATERIAL_LIGHT,
    "plant dark": PLANT_DARK,
    "plant light": PLANT_LIGHT,
    "plain buttons": PLANT_LIGHT_PLAIN_BUTTONS,
}


def said(size: Any, fill: Callable[[], object], *tags: Tag, theme: Any = PLANT_LIGHT) -> str:
    """Return the warnings of a screen with the objects of *fill*."""

    def build() -> None:
        with Panel(size, theme, tags=tags or None), Screen(1, "Main"), row():
            fill()

    found = report(build)
    assert not found.errors, found.errors
    return " ".join(found.warnings)


# States and a BCD tag


@pytest.mark.parametrize(
    ("number", "states", "cm5", "ea9"),
    [
        (9, (9,), 9, 9),
        (60, (60, 96), 96, 96),
        (96, (60, 96), None, None),
        # C-more 9.03 shows the first of the two that it finds.
        (15, (15, 21), 15, 21),
        (15, (21, 15), 21, 21),
        (15, (15,), 15, None),
        (30, (42,), 42, None),
        (1234, (4660,), 4660, 4660),
    ],
)
def test_a_state_shows_for_the_number_that_the_simulators_showed(
    number: int, states: tuple[int, ...], cm5: int | None, ea9: int | None
) -> None:
    assert bcd_state(number, states, cm5=True) == cm5
    assert bcd_state(number, states, cm5=False) == ea9


def _states(kind: str, tmp_path: Path, *numbers: int) -> Callable[[], object]:
    file = tmp_path / "a.png"
    file.write_bytes(png(1, 1, 8, 2, b"\0\0\0\0"))
    if kind == "text":
        return lambda: text_display("Mode", tag="Mode", states={n: f"Mode {n}" for n in numbers})
    return lambda: picture(tag="Mode", states=dict.fromkeys(numbers, file))


@pytest.mark.parametrize("kind", ["text", "picture"])
@pytest.mark.parametrize("data_type", [T.BCD_INT_16, T.BCD_INT_32])
def test_states_of_a_bcd_tag_get_a_warning(kind: str, data_type: T, tmp_path: Path) -> None:
    bcd, whole = Tag("Mode", data_type), Tag("Mode", T.UNSIGNED_INT_16)
    for size in (CM5, EA9):
        both = _states(kind, tmp_path, 1, 60, 96)
        assert "it shows the state 96 for 60. Use an unsigned tag" in said(size, both, bcd)
        found = said(size, _states(kind, tmp_path, 1, 60), bcd)
        assert "it shows nothing for 60." in found
        assert found.count("its tag is BCD") == 1  # One fault gives one warning.
        assert "BCD" not in said(size, _states(kind, tmp_path, *range(10)), bcd)
        assert "BCD" not in said(size, both, whole)
        assert "BCD" not in said(size, both)  # Nobody knows the type.
    few = _states(kind, tmp_path, 1, 10)
    assert "BCD" not in said(CM5, few, bcd)
    assert "it shows nothing for 10." in said(EA9, few, bcd)


@pytest.mark.parametrize("kind", ["text", "picture"])
def test_the_warning_says_what_the_object_shows_for_an_unknown_number(
    kind: str, tmp_path: Path
) -> None:
    file = tmp_path / "a.png"
    file.write_bytes(png(1, 1, 8, 2, b"\0\0\0\0"))
    field = {"text": "other_number", "picture": "other_value"}[kind]

    def fill(value: str) -> None:
        settings: Any = {field: value}
        if kind == "text":
            text_display("Mode", tag="Mode", states={1: "a", 60: "b"}, settings=settings)
        else:
            picture(tag="Mode", states={1: file, 60: file}, settings=settings)

    for value, does in {
        "nothing": "shows nothing",
        f"last_{kind}": f"keeps the last {kind}",
        "error_message": "shows an error message",
    }.items():
        assert f"it {does} for 60." in said(CM5, partial(fill, value), Tag("Mode", T.BCD_INT_16))


def test_only_the_pictures_of_a_bcd_tag_get_a_warning_on_a_micro(tmp_path: Path) -> None:
    bcd = Tag("Mode", T.BCD_INT_16)
    assert "BCD" not in said(MICRO, _states("text", tmp_path, 1, 60, 96), bcd)
    assert "it shows nothing for 96." in said(MICRO, _states("picture", tmp_path, 1, 96), bcd)
    # No BCD tag has the bits of 60, and EA1-PGM refuses the project.
    found = said(MICRO, _states("picture", tmp_path, 1, 60, 96), bcd)
    assert 'has the state 60, and its tag is BCD. EA1-PGM then shows "Project conversion' in found


# An entry with two types of tags

FLOATS = "only one of its two tags is of the type Floating_PT_32"
LETTERS = "the keypad shows letters then, such as C for 12"
PAIRS = [
    # The tag, the display tag, the decimals, and the warning.
    (T.FLOATING_PT_32, T.SIGNED_INT_16, 1, FLOATS),
    (T.UNSIGNED_INT_32, T.FLOATING_PT_32, 1, FLOATS),
    (T.FLOATING_PT_32, T.SIGNED_INT_16, 0, None),
    (T.SIGNED_INT_16, T.FLOATING_PT_32, 0, None),
    (T.UNSIGNED_INT_16, T.FLOATING_PT_32, 0, None),
    (T.BCD_INT_16, T.FLOATING_PT_32, 0, None),
    (T.UNSIGNED_INT_16, T.BCD_INT_16, 0, LETTERS),
    (T.UNSIGNED_INT_32, T.BCD_INT_32, 1, LETTERS),
    (T.BCD_INT_16, T.UNSIGNED_INT_16, 1, None),
    (T.SIGNED_INT_16, T.BCD_INT_16, 1, None),
    (T.SIGNED_INT_16, T.UNSIGNED_INT_16, 1, None),
    (T.FLOATING_PT_32, T.FLOATING_PT_32, 1, None),
]


@pytest.mark.parametrize(("tag", "display_tag", "decimals", "wanted"), PAIRS)
def test_two_tags_that_the_simulators_mix_up_get_a_warning(
    tag: T, display_tag: T, decimals: int, wanted: str | None
) -> None:
    tags = Tag("N", tag), Tag("Shown", display_tag)

    def fill() -> None:
        settings: Any = {"use_display_tag": True, "display_tag": "Shown"}
        numeric_entry("N", tag="N", decimals=decimals, settings=settings)

    for size in (CM5, EA9):
        found = said(size, fill, *tags)
        assert [each for each in (FLOATS, LETTERS) if each in found] == [
            each for each in (wanted,) if each
        ]
        assert not any(each in said(size, fill) for each in (FLOATS, LETTERS))


def test_an_entry_on_a_micro_has_no_display_tag() -> None:
    """In the simulator of an EA3-T4CL, the entry showed the tag that it writes, 111, and not the display tag, 222."""
    settings: Any = {"use_display_tag": True, "display_tag": "Shown"}
    fill = partial(numeric_entry, "N", tag="N", settings=settings)
    errors, found = report(lambda: _on_a_micro(fill))
    assert found == ()
    # One error for the switch, with the advice, and one for the tag.
    switch, tag = errors
    assert "Add a numeric_display with the other tag next to the entry." in switch
    assert "settings['display_tag'] is 'Shown'. " in tag


def _on_a_micro(fill: Callable[[], object]) -> None:
    tags = [Tag(name, T.SIGNED_INT_16) for name in ("N", "Shown")]
    with Panel(MICRO, tags=tags), Screen(1, "One", title_bar=False):
        fill()


@pytest.mark.parametrize(
    "data_type", [T.SIGNED_INT_16, T.SIGNED_INT_32, T.UNSIGNED_INT_16, T.UNSIGNED_INT_32]
)
def test_a_selector_on_a_micro_warns_that_it_leaves_the_upper_bits(data_type: T) -> None:
    """In the simulator of an EA3-T4CL, the button for 2 wrote -65534 into a tag that held -1.

    In the simulators of C-more 9.03 and of the EA9 editor, it wrote 2.
    """
    fill = partial(selector, "Mode", tag="Mode", states={1: "Hand", 2: "Auto"}, width=200)
    tag, says = Tag("Mode", data_type), "a press changes only the lower 16 bits of the tag"
    long = data_type in (T.SIGNED_INT_32, T.UNSIGNED_INT_32)
    assert (says in said(MICRO, fill, tag)) == long
    assert says not in said(CM5, fill, tag) + said(EA9, fill, tag)


@pytest.mark.parametrize("states", [{-1: "a", 2: "b"}, {65536: "a", 131072: "b"}])
def test_a_selector_refuses_a_number_that_a_micro_cannot_write(states: dict[int, str]) -> None:
    errors, _ = report(lambda: _on_a_micro(partial(selector, "M", tag="N", states=states)))
    assert any("So the numbers must be 1, 2, in this order." in error for error in errors)


def test_a_tag_that_sets_the_point_counts_as_decimals() -> None:
    settings: Any = {"use_display_tag": True, "display_tag": "Shown"}
    settings |= {"use_decimal_point_tag": True, "decimal_point_tag": "Point"}
    tags = (
        Tag("N", T.FLOATING_PT_32),
        Tag("Shown", T.SIGNED_INT_16),
        Tag("Point", T.UNSIGNED_INT_16),
    )
    assert FLOATS in said(CM5, lambda: numeric_entry("N", tag="N", settings=settings), *tags)


# An object that is too low

EMPTY = "In the simulator of the EA9 editor, such an object can be empty."
NUMBER, WORDS, BIT = Tag("N", T.UNSIGNED_INT_16), Tag("S", T.ASCII_STRING), Tag("B", T.DISCRETE)
ADDS: dict[str, Callable[..., object]] = {
    "numeric_display": lambda label, **more: numeric_display(label, tag="N", **more),
    "numeric_entry": lambda label, **more: numeric_entry(label, tag="N", **more),
    "text_display": lambda label, **more: text_display(label, tag="S", **more),
    "states": lambda label, **more: text_display(label, tag="N", states={1: "On"}, **more),
    "text_entry": lambda label, **more: text_entry(label, tag="S", **more),
    "text_lookup": lambda label, **more: text_lookup(label, tag="N", **more),
    "thumbwheel": lambda label, **more: thumbwheel(label, tag="N", **more),
    "clock": lambda label, **more: clock(label, **more),
    "lamp": lambda label, **more: lamp(label or "Run", tag="B", **more),
    "button": lambda label, **more: button(label or "Run", tag="B", **more),
    "text": lambda label, **more: text(label or "Run", **more),
    "screen_button": lambda label, **more: screen_button(label or "Main", to=1, **more),
    "language_button": lambda label, **more: language_button(
        label or "English", language=1, **more
    ),
    "recipe_button": lambda label, **more: recipe_button(label or "Go", values={"N": 1}, **more),
}
ABOUT_SIZE = re.compile("pixels high|has no room|cuts off|may show nothing|No characters fit")


@pytest.mark.parametrize(
    ("font", "height"),
    # Measured in 6.80, on an object without a frame. The height can be up to three pixels too large.
    [
        (Font("Arial", 10), 16),
        (Font("Arial", 18, bold=True), 29),
        (Font("Arial", 48, bold=True), 75),
        (Font("Verdana", 36), 59),
        (Font("Courier New", 18), 27),
        (Font("Times New Roman", 36), 55),
    ],
    ids=str,
)
def test_a_line_without_enough_room_gets_a_warning_on_an_ea9_panel(font: Font, height: int) -> None:
    def low(high: int) -> Callable[[], object]:
        options: Any = {"width": 200, "font": font, "settings": {"frame": "none"}}
        return lambda: numeric_display("", tag="N", digits=1, height=high, **options)

    assert EMPTY in said(EA9, low(height - 1), NUMBER)
    assert EMPTY not in said(EA9, low(height + 3), NUMBER)
    assert EMPTY not in said(CM5, low(height - 1), NUMBER)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("name", ADDS)
def test_no_object_of_the_standard_size_is_empty_on_an_ea9_panel(name: str, theme: str) -> None:
    for size in (PANEL_EA9_6IN, PANEL_EA9_7IN):
        for label in ("", "Label"):
            for frame in (None, "raised", "aqua"):
                settings: Any = {"frame": frame} if frame else {}
                found = said(
                    size,
                    lambda label=label, settings=settings: ADDS[name](label, settings=settings),
                    NUMBER,
                    WORDS,
                    BIT,
                    theme=THEMES[theme],
                )
                assert EMPTY not in found, (label, frame)


@pytest.mark.parametrize("name", ADDS)
def test_the_size_or_the_font_that_a_message_advises_gets_no_message(name: str) -> None:
    """One object also gets only one message about its height."""

    def about_size(size: Any, theme: Any, label: str, **more: Any) -> list[str]:
        def build() -> None:
            with Panel(size, theme, tags=[NUMBER, WORDS, BIT]):
                with Screen(1, "Main", title_bar=False), row():
                    ADDS[name](label, width=300, **more)

        found = report(build)
        return [each for each in (*found.errors, *found.warnings) if ABOUT_SIZE.search(each)]

    fonts = 0
    for size, theme, label, height in itertools.product(
        (PANEL_EA9_7IN, PANEL_EA9_6IN, PANEL_7IN, PANEL_4IN),
        (PLANT_LIGHT, CLASSIC),
        ("", "Label", "Two\nlines"),
        (8, 15, 24, 27, 33, 41, 52, 70, 85),
    ):
        said = about_size(size, theme, label, height=height)
        assert len(said) <= 1
        for message in said:
            heights = re.findall(r"(?:at least|about) (?:\d+ x )?(\d+) pixels(?! wide)", message)
            assert heights, message
            higher = max(map(int, heights))
            assert about_size(size, theme, label, height=higher) == [], message
            for points in re.findall(r'Font\("Arial", (\d+), bold=True\) fits', message):
                fonts += 1
                font = Font("Arial", int(points), bold=True)
                assert about_size(size, theme, label, height=height, font=font) == [], message
    assert bool(fonts) == name.startswith("numeric")


# A bar, a slider or a thumbwheel that is too narrow

WITHOUT = "In the simulator of the EA9 editor, such an object may show no digits."
LONG, POINT, COUNT, SHORT, CODE = (
    Tag("Long", T.SIGNED_INT_32),
    Tag("Point", T.SIGNED_INT_32),
    Tag("Count", T.UNSIGNED_INT_32),
    Tag("Short", T.SIGNED_INT_16),
    Tag("Code", T.BCD_INT_16),
)
ENDS = {LONG: 2_000_000_000, POINT: 200_000_000, COUNT: 400_000_000, SHORT: 30_000}


UP, UP_POINT = (partial(bar, look="up", decimals=decimals) for decimals in (None, 1))


def with_digits(
    kind: Any, tag: Tag, font: Font, width: int, frame: Any = "simple"
) -> Callable[[], object]:
    if kind is thumbwheel:
        style = Style(font=font, frame=frame)
        return lambda: thumbwheel("", tag=tag, at=(2, 2, width, 120), style=style)
    settings: Any = {"divisions.tick_numbers": False, "display.font": font}
    limits, style = (0 if tag == COUNT else -ENDS[tag], ENDS[tag]), Style(frame=frame)
    return lambda: kind(
        "", tag=tag, limits=limits, at=(2, 2, width, 120), settings=settings, style=style
    )


@pytest.mark.parametrize(
    ("kind", "tag", "font", "frame", "hidden", "shown"),
    # Measured in 6.80. *hidden* is the largest width without digits, and *shown* the next one. pycmore can ask for up
    # to 15 pixels more.
    [
        (bar, LONG, Font("Arial", 14, bold=True), "simple", 122, 124),
        (bar, SHORT, Font("Arial", 18, bold=True), "simple", 89, 91),
        (bar, LONG, Font("Arial", 24, bold=True), "simple", 223, 225),
        (bar, LONG, Font("Verdana", 20, bold=True), "simple", 223, 225),
        (bar, LONG, Font("Tahoma", 18, bold=True), "simple", 184, 186),
        (bar, SHORT, Font("Arial", 18, bold=True), "3d2", 107, 109),
        (bar, SHORT, Font("Arial", 18, bold=True), "double", 105, 107),
        (UP, LONG, Font("Arial", 12, bold=True), "simple", 110, 112),
        (UP, LONG, Font("Arial", 18, bold=True), "simple", 156, 161),
        (UP, LONG, Font("Tahoma", 18, bold=True), "simple", 182, 188),
        (UP_POINT, POINT, Font("Arial", 12, bold=True), "simple", 121, 122),
        (UP_POINT, POINT, Font("Arial", 12, bold=True), "raised", 140, 141),
        (UP_POINT, POINT, Font("Arial", 16, bold=True), "simple", 161, 162),
        (UP_POINT, POINT, Font("Arial", 24, bold=True), "simple", 243, 244),
        (UP_POINT, POINT, Font("Times New Roman", 16, bold=True), "simple", 147, 148),
        (UP_POINT, POINT, Font("Arial Black", 16, bold=True), "simple", 201, 202),
        (UP_POINT, COUNT, Font("Arial", 12, bold=True), "simple", 110, 111),
        (UP_POINT, COUNT, Font("Arial", 12, bold=True), "raised", 129, 130),
        (UP_POINT, COUNT, Font("Arial", 16, bold=True), "simple", 147, 148),
        (UP_POINT, COUNT, Font("Arial", 24, bold=True), "simple", 223, 224),
        (UP_POINT, COUNT, Font("Times New Roman", 16, bold=True), "simple", 136, 137),
        (partial(bar, decimals=1), COUNT, Font("Arial", 12, bold=True), "simple", 110, 111),
        (slider, LONG, Font("Arial Black", 20, bold=True), "simple", 197, 199),
        (thumbwheel, CODE, Font("Arial", 12, bold=True), "simple", 72, 76),
        (thumbwheel, CODE, Font("Arial", 18, bold=True), "simple", 88, 92),
    ],
)  # fmt: skip
def test_an_object_without_room_for_its_digits_gets_a_warning_on_an_ea9_panel(
    kind: Any, tag: Tag, font: Font, frame: Any, hidden: int, shown: int
) -> None:
    what = EMPTY if kind is thumbwheel else WITHOUT
    assert what in about(EA9, kind, tag, font, frame, hidden)
    assert what not in about(EA9, kind, tag, font, frame, shown + 15)
    assert what not in about(CM5, kind, tag, font, frame, hidden)


@pytest.mark.parametrize(
    ("kind", "settings", "frame", "label", "hidden", "shown"),
    # Measured in 6.80 with the digits in Arial 12, bold. pycmore can ask for up to 12 pixels more.
    [
        (slider, {}, "raised", "", 108, 110),
        (slider, {}, "simple", "", 92, 94),
        (slider, {"divisions.tick_numbers": False}, "simple", "Tank 1", 94, 96),
        (bar, {"divisions.shown": False}, "simple", "", 56, 58),
        (bar, {"divisions.shown": False}, "double", "", 74, 76),
    ],
)
def test_an_object_that_is_too_low_for_its_digits_gets_a_warning_on_an_ea9_panel(
    kind: Any, settings: Any, frame: Any, label: str, hidden: int, shown: int
) -> None:
    def said(size: Any, height: int) -> str:
        def build() -> None:
            more = {**settings, "display.font": Font("Arial", 12, bold=True)}
            with Panel(size, PLANT_LIGHT, tags=[SHORT]), Screen(1, "Main", title_bar=False):
                at, style = (2, 2, 300, height), Style(frame=frame)
                kind(label, tag=SHORT, limits=(0, 100), at=at, settings=more, style=style)

        found = report(build)
        assert not found.errors
        return " ".join(" ".join(found.warnings).split())

    text = said(EA9, hidden)
    assert WITHOUT in text
    assert f"is {hidden} pixels high" in text
    found = re.search(r"at least (\d+) pixels high", text)
    assert found
    least = int(found[1])
    assert shown <= least <= shown + 12
    assert WITHOUT in said(EA9, least - 1)
    assert WITHOUT not in said(EA9, least)
    assert WITHOUT not in said(CM5, hidden)


@pytest.mark.parametrize(
    ("frame", "label", "shown"),
    [
        ("simple", "", 68),
        ("none", "L", 70),
        ("double", "", 76),
        ("raised", "", 84),
        ("3d2", "", 84),
    ],
)
def test_an_upright_slider_of_an_ea9_panel_has_a_least_width(
    frame: Any, label: str, shown: int
) -> None:
    """In the simulator of 6.80, it showed no digits with one pixel less, also if the number had room."""

    def said(size: Any, width: int) -> str:
        def build() -> None:
            settings: Any = {"display.font": Font("Arial", 12), "divisions.tick_numbers": False}
            with Panel(size, tags=[CODE]), Screen(1, "Main", title_bar=False):
                at, style = (2, 2, width, 200), Style(frame=frame)
                slider(
                    label, tag=CODE, limits=(0, 9), look="up", at=at, settings=settings, style=style
                )

        found = report(build)
        assert not found.errors
        return " ".join(" ".join(found.warnings).split())

    assert f"Make it at least {shown} pixels wide" in said(EA9, shown - 1)
    assert WITHOUT not in said(EA9, shown)
    assert WITHOUT not in said(CM5, shown - 1)


def about(size: Any, kind: Any, tag: Tag, font: Font, frame: Any, width: int) -> str:
    """Return the errors and the warnings about an object that is *width* pixels wide."""

    def build() -> None:
        with Panel(size, tags=[tag]), Screen(1, "Main", title_bar=False):
            with_digits(kind, tag, font, width, frame)()

    found = report(build)
    return " ".join(" ".join((*found.errors, *found.warnings)).split())


def alone(add: Callable[[str], object]) -> None:
    add("A")


def in_a_row(add: Callable[[str], object]) -> None:
    with row():
        add("A")
        add("B")


def in_a_column(add: Callable[[str], object]) -> None:
    with column():
        add("A")


def in_a_grid(add: Callable[[str], object]) -> None:
    with grid(columns=2):
        for name in "AB":
            add(name)


def test_two_bars_without_a_sign_fit_side_by_side_on_the_smallest_panel() -> None:
    """In the simulator of 6.80, such a bar showed no digits with 147 pixels, and all of them with 148."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with Panel(EA9_PANELS["PANEL_EA9_6IN"], CLASSIC, tags=[COUNT]) as hmi:
            with Screen(1, "Main", title_bar=False), row():
                for name in "AB":
                    bar(name, tag=COUNT, limits=(0, 100), look="up", decimals=1)
    bars = [obj for obj in hmi.screens[0].objects if isinstance(obj, BarMeter)]
    assert [obj.rect.width for obj in bars] == [148, 148]


# Each of these bars needs 158 to 160 pixels for a number with a sign, 10 digits and a point, as measured in 6.80. A
# screen of 320 pixels has no room for two of them.
TWO_TOO_WIDE = {("classic", "bar up"), ("classic", "bar down")}
LOOKS = ("up", "down", "right", "left", "circle_1", "circle_3")
DIALS = {
    **{f"bar {look}": partial(bar, look=look) for look in LOOKS},
    "gauge": gauge,
    "slider": slider,
    "thumbwheel": thumbwheel,
}


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("kind", DIALS)
def test_no_object_with_the_standard_width_may_show_no_digits(
    kind: str, theme: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The width for an EA9 panel gives no message in a screen that has none without it, except in `TWO_TOO_WIDE`."""
    several: list[Any] = [alone, in_a_row, in_a_column, in_a_grid]
    options: list[tuple[Tag, Any]] = [
        (tag, {"limits": limits, "decimals": decimals})
        for tag, limits, decimals in (
            (SHORT, (0, 100), 0),
            (LONG, (0, 100), 0),
            (LONG, (0, 1_000_000), 0),
            (POINT, (0, 100), 1),
        )
    ]
    if kind == "thumbwheel":
        options = [(CODE, {})]

    cases = dict(enumerate(((place, *each) for place in several for each in options), 1))

    def with_a_message(panel: str, numbers: Collection[int] = cases.keys()) -> set[int]:
        """Return those of *numbers* whose case has an error or a warning. Each case is on a screen of its own."""

        def build() -> None:
            with Panel(EA9_PANELS[panel], THEMES[theme], tags=[SHORT, LONG, POINT, CODE]):
                for number in numbers:
                    place, tag, more = cases[number]
                    with Screen(number, f"Case {number}", title_bar=False):
                        place(partial(DIALS[kind], tag=tag, **more))

        made = report(build)
        if made.errors and len(numbers) > 1:
            # An error can hide the warnings about the other screens.
            return {number for number in numbers if with_a_message(panel, [number])}
        said = [re.search(r'Screen (\d+) "', text) for text in (*made.errors, *made.warnings)]
        assert all(said), made
        return {int(number[1]) for number in said if number}

    found = {panel: numbers for panel in EA9_PANELS if (numbers := with_a_message(panel))}
    # Two of these objects can be too wide for the 320 pixels of the smallest panel.
    assert found.keys() <= {"PANEL_EA9_6IN"}
    monkeypatch.setattr(Scale, "_ea9_width", lambda *_: 0)
    monkeypatch.setattr(
        Thumbwheel, "_least_width", partialmethod(_without_ea9, Thumbwheel._least_width)
    )  # noqa: SLF001
    added = {
        number for panel, numbers in found.items() for number in numbers - with_a_message(panel)
    }
    wide = {
        number
        for number, (place, tag, _) in cases.items()
        if place in (in_a_row, in_a_grid) and tag == POINT
    }
    assert added == (wide if (theme, kind) in TWO_TOO_WIDE else set())


def _without_ea9(self: Any, least: Any, *args: Any, ea9: bool = False) -> int:
    """Return the least width of a thumbwheel on a CM5."""
    return least(self, *args)


def test_only_the_ea9_panels_have_higher_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    def heights(size: Any) -> list[int]:
        found = []
        for name, add in ADDS.items():
            if size.micro and name in ("thumbwheel", "clock", "language_button"):
                continue  # A C-more Micro has none of them.
            with Panel(size, PLANT_LIGHT, tags=[NUMBER, WORDS, BIT]) as hmi:  # noqa: SIM117
                with Screen(1, "Main", title_bar=False), row():
                    add("Label", width=200)
            objects = [obj for obj in hmi.screens[0].objects if isinstance(obj, StyledObject)]
            found.append(objects[-1].rect.height)
        return found

    sizes = (PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN, PANEL_EA3_6IN)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        before = [heights(size) for size in (*sizes, *EA9_PANELS.values())]
        monkeypatch.setattr(Lines, "ea9_height", 200)
        after = [heights(size) for size in (*sizes, *EA9_PANELS.values())]
    assert after[: len(sizes)] == before[: len(sizes)]
    assert all(height >= 200 for each in after[len(sizes) :] for height in each)
