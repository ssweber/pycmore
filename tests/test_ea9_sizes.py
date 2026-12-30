"""Test the standard sizes of a 4 inch panel, ``stretch`` and the tags of a panel."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import fields, replace
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _sizes, objects, project
from pycmore.ea9._calls import KINDS
from pycmore.ea9._draw import side_of, text_edges, text_lines
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import get_field
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    Panel,
    PanelSize,
    Screen,
    Style,
    alarm_list,
    bar,
    box,
    brightness,
    button,
    circle,
    clock,
    column,
    gauge,
    grid,
    group,
    lamp,
    language_button,
    numeric_display,
    numeric_entry,
    qr,
    recipe_button,
    recipe_table_button,
    row,
    screen_button,
    screen_list,
    selector,
    slider,
    spacer,
    switch,
    system_button,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    trend,
    up_down,
    valve,
    volume,
)
from pycmore.ea9.kinds import FUNCTIONS
from pycmore.ea9.objects import (
    BarStyle,
    Rect,
    SelectorStyle,
    SliderInput,
    SliderStyle,
    SwitchStyle,
    ThumbwheelStyle,
)
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import CLASSIC, MATERIAL_LIGHT, PLANT_DARK, PLANT_LIGHT, Theme
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report

HERE = __file__
T = TagDataType
PORTRAIT = PanelSize(272, 480, small=True)
MICRO_PORTRAIT = PanelSize(272, 480, micro=True, small=True)
PANELS = {"4 inch": PANEL_4IN, "4 inch portrait": PORTRAIT, "7 inch": PANEL_7IN}
THEMES = [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT]
# One frame for each width of a side. The size of a slider, a bar or a gauge depends on nothing else of the
# frame, and such an object takes long to check.
SIDES = [
    Frame.NONE,
    Frame.SIMPLE,
    Frame.GRAY_2,
    Frame.CLASSIC_2,
    Frame.CLASSIC,
    Frame.THREE_D_1,
]
TEXT = Tag("Name", T.ASCII_STRING, data_count=12)
TAGS = [
    Tag("Bit", T.DISCRETE),
    Tag("Bit2", T.DISCRETE),
    TEXT,
    *(Tag(kind.name, kind) for kind in T if kind not in (T.DISCRETE, T.ASCII_STRING)),
]
NUMBERS = [tag.tag_name for tag in TAGS[3:]]
STATES = {1: "Hand", 2: "Off", 4: "Auto"}
LIMITS = (0, 100)


def added(
    fill: Callable[[], object],
    size: PanelSize = PANEL_4IN,
    theme: Theme = PLANT_LIGHT,
    **options: Any,
) -> list[Any]:
    """Return the objects that *fill* adds to a screen without a title bar. A warning is an error."""
    options.setdefault("tags", TAGS)
    hmis = []

    def build() -> None:
        with Panel(size, theme, **options) as hmi, Screen(1, "Test", title_bar=False):
            fill()
        hmis.append(hmi)

    assert report(build) == ((), ())
    # A screen of a C-more Micro has no object for its background.
    return [obj for obj in hmis[0].screens[0].objects if obj.name != "ST_Page"]


def said(
    fill: Callable[[], object], size: PanelSize = PANEL_7IN, **options: Any
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return the errors and the warnings of a screen that *fill* fills."""

    def build() -> None:
        with Panel(size, **options), Screen(1, "Test", title_bar=False):
            fill()

    return report(build)


def rects(objects: list[Any]) -> list[tuple[int, int, int, int]]:
    return [(o.rect.x, o.rect.y, o.rect.width, o.rect.height) for o in objects]


# The standard sizes for 4 inch.

# A call of each function, by its name and what is special about it.
CALLS: dict[str, Callable[[], object]] = {
    "button": lambda: button("Start", tag="Bit"),
    "button label": lambda: button("Start", tag="Bit", label="P1"),
    "button lamp": lambda: button("Start", tag="Bit", lamp="Bit2"),
    "button lamp label": lambda: button("Start", tag="Bit", lamp="Bit2", settings={"label": "P1"}),
    "language_button": lambda: language_button("Deutsch", language=1),
    "recipe_button": lambda: recipe_button("Cola", values={"Bit": True}),
    "recipe_button label": lambda: recipe_button(
        "Cola", values={"Bit": True}, settings={"label": "P1"}
    ),
    "recipe_table_button": lambda: recipe_table_button(
        "Recipes", sheet="Drinks", recipes={"Cola": {"Bit": True}}
    ),
    "recipe_table_button label": lambda: recipe_table_button(
        "Recipes",
        sheet="Drinks",
        recipes={"Cola": {"Bit": True}},
        settings={"label": "P1"},
    ),
    "lamp": lambda: lamp("Running", tag="Bit"),
    "switch": lambda: switch("Pump", tag="Bit"),
    "screen_button": lambda: screen_button("Next", to=2),
    "screen_list": lambda: screen_list(to=(1, 2, 3)),
    "clock": lambda: clock("Time"),
    "clock 12": lambda: clock("Time", settings={"hours_24": False}),
    "clock hands": lambda: clock("Time", look="analog"),
    "qr": lambda: qr("https://example.com/manual"),
    "qr label": lambda: qr("https://example.com/manual", label="Manual"),
    "qr long": lambda: qr("x" * 200),
    "system_button": lambda: system_button("Screen off", action="screen_off"),
    "system_button hour": lambda: system_button("+1 h", action="hour_up", label="Clock"),
    "brightness": lambda: brightness("Brightness"),
    "volume": lambda: volume("Volume"),
    "selector": lambda: selector("Mode", tag="UNSIGNED_INT_16", states=STATES),
    "selector off": lambda: selector("Mode", tags={"Bit": "Hand", "Bit2": "Auto"}, off="Off"),
    "up_down": lambda: up_down("Speed", tag="UNSIGNED_INT_16", step=1),
    "valve": lambda: valve("V1", opened="Bit", closed="Bit2"),
    "text": lambda: text("Pump 1"),
    "text_display": lambda: text_display("Name", tag="Name"),
    "text_display bit": lambda: text_display("Guard", tag="Bit", on="Open", off="Closed"),
    "text_display states": lambda: text_display("Step", tag="UNSIGNED_INT_16", states=STATES),
    "text_entry": lambda: text_entry("Name", tag="Name"),
    "text_lookup": lambda: text_lookup("Step", tag="UNSIGNED_INT_16"),
    "thumbwheel": lambda: thumbwheel("Speed", tag="UNSIGNED_INT_16"),
    "box": lambda: box(),
    "circle": lambda: circle(),
}
# These depend on the data type of the tag.
SCALES: dict[str, Callable[[str], object]] = {
    "numeric_entry": lambda tag: numeric_entry("Speed", tag=tag),
    "numeric_display": lambda tag: numeric_display("Speed", tag=tag),
    "slider": lambda tag: slider("Speed", tag=tag, limits=LIMITS),
    "slider enter": lambda tag: slider(
        "Speed", tag=tag, limits=LIMITS, settings={"input_type": SliderInput.ON_DEMAND}
    ),
    "bar": lambda tag: bar("Speed", tag=tag, limits=LIMITS),
    "gauge": lambda tag: gauge("Speed", tag=tag, limits=LIMITS),
}
UPRIGHT: dict[str, Callable[[str], object]] = {
    "slider up": lambda tag: slider(
        "Speed", tag=tag, limits=LIMITS, settings={"look": SliderStyle.UP}
    ),
    "slider up enter": lambda tag: slider(
        "Speed",
        tag=tag,
        limits=LIMITS,
        settings={"look": SliderStyle.UP, "input_type": SliderInput.ON_DEMAND},
    ),
    "bar up": lambda tag: bar("Speed", tag=tag, limits=LIMITS, settings={"look": BarStyle.UP}),
}
# These have no standard size, or it does not depend on the panel.
SAME_SIZE = {"line", "picture", "picture_button"}


def test_each_function_has_a_call_here() -> None:
    known = {name.partition(" ")[0] for name in (*CALLS, *SCALES)}
    assert known | SAME_SIZE | {"alarm_list", "trend"} == set(FUNCTIONS)


@pytest.mark.parametrize("function", sorted(set(FUNCTIONS) - SAME_SIZE))
def test_the_size_for_4_inch_is_smaller(function: str) -> None:
    kind = KINDS[function]
    for small, normal in zip(kind.small, kind.size, strict=True):
        # An object that fills a side does so on every panel.
        assert (small is None) == (normal is None)
        assert small is None or normal is None or small < normal
    # An operator presses the object, or reads it next to one that he presses. A text has one line.
    height = kind.small[1] or 0
    assert height == 24 if function == "text" else height >= _sizes.TOUCH


def framed(frame: Frame) -> Theme:
    return replace(PLANT_LIGHT, frame=frame)


def test_the_frames_have_each_width_of_a_side() -> None:
    assert sorted(map(side_of, SIDES)) == sorted(set(map(side_of, Frame)))


@pytest.mark.parametrize("size", PANELS)
@pytest.mark.parametrize("name", CALLS)
def test_a_plain_call_has_no_problem_in_any_frame(name: str, size: str) -> None:
    for theme in (*THEMES, *map(framed, Frame)):
        added(CALLS[name], PANELS[size], theme)


@pytest.mark.parametrize("size", PANELS)
@pytest.mark.parametrize("name", SCALES)
def test_a_number_of_each_type_has_no_problem_in_any_frame(name: str, size: str) -> None:
    # Every type with one frame, and the longest numbers with each of the others.
    for frame in Frame if name.startswith("numeric") else SIDES:
        for tag in NUMBERS if frame == Frame.SIMPLE else ["SIGNED_INT_32", "FLOATING_PT_32"]:
            for tags in (
                TAGS,
                None,
            ):  # Without the tags, the object has room for the longest number.
                (obj,) = added(
                    lambda: SCALES[name](tag),  # noqa: B023
                    PANELS[size],
                    framed(frame),
                    tags=tags,
                )
                shown = objects.Screen(1, "T", (obj,))
                assert [*project._screen_problems([shown], _known(), micro=False)] == []  # noqa: SLF001
                assert "#ff0000" not in to_svg(shown, PANELS[size])


@pytest.mark.parametrize(
    ("name", "path"),
    [
        ("clock", "value.font"),
        ("text_display", "value.font"),
        ("text_display bit", "on.font"),
        ("text_display states", "fonts"),
    ],
)
@pytest.mark.parametrize("size", PANELS)
def test_a_text_has_room_for_its_line_in_every_frame(name: str, path: str, size: str) -> None:
    for frame in Frame:
        (obj,) = added(CALLS[name], PANELS[size], framed(frame))
        edges = text_edges(frame, obj.label, groove=True)
        # The part of a line below the digits counts too, because a text can have a "g".
        font = get_field(obj, path)
        font = font[0] if isinstance(font, tuple) else font
        assert obj.rect.height - edges[1] >= text_lines("Pg", font).label_height


def _known() -> dict[str, Tag]:
    return {tag.tag_name: tag for tag in TAGS}


@pytest.mark.parametrize("frame", SIDES)
@pytest.mark.parametrize("size", PANELS)
@pytest.mark.parametrize("name", UPRIGHT)
def test_an_upright_scale_has_no_problem_in_any_frame(name: str, size: str, frame: Frame) -> None:
    for tag in NUMBERS:
        added(lambda: UPRIGHT[name](tag), PANELS[size], framed(frame))  # noqa: B023


@pytest.mark.parametrize("function", [slider, bar, gauge])
@pytest.mark.parametrize("size", ["4 inch", "7 inch"])
def test_a_scale_gets_the_width_that_its_numbers_need(function: Any, size: str) -> None:
    widths = {}
    for limits in ((0, 100), (0, 1800), (0, 10000)):
        for frame in SIDES:
            fill = partial(function, "Speed", tag="SIGNED_INT_16", limits=limits)
            (obj,) = added(fill, PANELS[size], framed(frame))
            widths[limits, frame] = obj.rect.width
    usual = 228 if size == "4 inch" else KINDS[function.__name__].size[0]
    assert usual is not None
    assert widths[(0, 100), Frame.SIMPLE] == usual
    assert widths[(0, 1800), Frame.SIMPLE] == max(usual, 240 if function is bar else 0)


def two(function: Any, **options: Any) -> Callable[[], None]:
    def fill() -> None:
        with row():
            for label in "AB":
                function(label, tag="SIGNED_INT_16", **options)

    return fill


def test_a_scale_wider_than_the_panel_gets_the_advice_about_its_divisions() -> None:
    for size, limits, major in ((PANEL_4IN, (0, 20000), 20), (PORTRAIT, (-30000, 30000), None)):
        settings = {} if major is None else {"divisions.major": major}
        fill = partial(bar, "B", tag="SIGNED_INT_16", limits=limits)
        (error,), _ = said(partial(fill, settings=settings), size, tags=TAGS)
        assert "Set divisions.major to 4, or set" in error and "Make it" not in error
        added(partial(fill, settings={"divisions.major": 4}), size)


def test_a_row_of_scales_that_is_too_long_names_what_makes_them_narrower() -> None:
    _, (warned,) = said(two(bar, limits=(0, 1800)), PANEL_4IN, tags=TAGS)
    assert 'To make bar "A" (SIGNED_INT_16) and bar "B" (SIGNED_INT_16) narrower, set ' in warned
    assert "narrower, set divisions.major to 5, or set divisions.tick_numbers to False." in warned
    added(two(bar, limits=(0, 1800), settings={"divisions.major": 5}))
    # Without its tags, pycmore leaves room for a number of 32 bits.
    _, (warned,) = said(two(gauge, limits=LIMITS), PANEL_4IN, theme=CLASSIC)
    assert "narrower, pass Panel(tags=...) or the Tag, if its type has short numbers." in warned
    added(two(gauge, limits=LIMITS), theme=CLASSIC)
    # In a column, the object itself is too wide.
    settings = {"divisions.major": 20}
    fill = partial(bar, "B", tag="SIGNED_INT_16", limits=(0, 20000), settings=settings)
    _, (warned,) = said(fill, tags=TAGS)
    assert "Remove 21 pixels. To make bar" in warned
    # That does not help an object with a width of its own.
    _, (warned,) = said(two(bar, limits=(0, 1800), width=300), PANEL_4IN, tags=TAGS)
    assert "narrower" not in warned


@pytest.mark.parametrize("wheels", [1, 2, 3])
@pytest.mark.parametrize("style", [ThumbwheelStyle.DIRECT, ThumbwheelStyle.ENTER])
def test_the_buttons_of_a_thumbwheel_are_large_enough(style: ThumbwheelStyle, wheels: int) -> None:
    def fill() -> None:
        settings = {"object_style": style}
        thumbwheel("Speed", tag="UNSIGNED_INT_16", digits=wheels, settings=settings)

    for frame in SIDES:
        errors, (few_wheels,) = said(fill, PORTRAIT, theme=framed(frame), tags=TAGS)
        assert errors == ()
        assert f"shows {wheels} of the 5 digits" in few_wheels


@pytest.mark.parametrize("history", [False, True])
def test_an_alarm_list_fits_in_landscape(history: bool) -> None:
    for frame in Frame:
        added(lambda: alarm_list(history=history), PANEL_4IN, framed(frame))


@pytest.mark.parametrize("size", [PANEL_EA3_4IN, MICRO_PORTRAIT], ids=["landscape", "portrait"])
# A C-more Micro has only one more frame, None, and a button cannot have it.
@pytest.mark.parametrize("frame", [Frame.DEFAULT, Frame.SIMPLE, Frame.THREE_D_1, Frame.THREE_D_3])
def test_the_types_of_a_micro_have_no_problem(size: PanelSize, frame: Frame) -> None:
    for name in ("button", "lamp", "screen_button", "text", "box", "circle"):
        added(CALLS[name], size, framed(frame))
    for name in ("numeric_entry", "numeric_display"):
        for tag in NUMBERS:
            (obj,) = added(lambda: SCALES[name](tag), size, framed(frame))  # noqa: B023
            assert obj.rect.height == 60
            assert "#ff0000" not in to_svg(objects.Screen(1, "T", (obj,)), size)


def test_three_rows_of_four_fit_a_4_inch_panel() -> None:
    def fill() -> None:
        for _ in range(3):
            with row():
                for n in range(4):
                    button(f"B{n}", tag="Bit")

    found = rects(added(fill))
    assert found[:5] == [
        (8, 8, 110, 60),
        (126, 8, 110, 60),
        (244, 8, 110, 60),
        (362, 8, 110, 60),
    ] + [(8, 76, 110, 60)]


def test_the_grid_of_the_sizes() -> None:
    gap, (width, height) = _sizes.SMALL_GAP, _sizes.SMALL_BUTTON
    assert 4 * width + 3 * gap <= 480 - 2 * gap
    assert 3 * height + 2 * gap == 272 - _sizes.TITLE_HEIGHT - 2 * gap


@pytest.mark.parametrize("side", [44, 48, 52, 56, 60])
def test_a_button_that_is_small_for_a_finger_is_a_warning_and_is_built(side: int) -> None:
    built: list[Any] = []

    def build() -> None:
        with Panel(PANEL_4IN) as hmi, Screen(1, "Test", title_bar=False):
            button("1", tag="Bit", width=side, height=side)
        built.extend(hmi.screens[0].objects)

    errors, warned = report(build)
    assert errors == ()
    assert len(warned) == (side < _sizes.TOUCH)
    assert all(f"is {side} x {side} pixels" in warning for warning in warned)
    assert (built[-1].rect.width, built[-1].rect.height) == (side, side)


WORDS = ["Pump 1", "Motor room", "Automatic", "Acknowledge", "Speed, rpm", "Temperature, °C"]
# Each has the text above it or on it.
WORDED: list[Callable[[str], object]] = [
    lambda words: button(words, tag="Bit"),
    lambda words: screen_button(words, to=2),
    lambda words: recipe_button(words, values={"Bit": True}),
    lambda words: lamp(words, tag="Bit"),
    lambda words: switch(words, tag="Bit"),
    lambda words: selector(words, tag="UNSIGNED_INT_16", states=STATES),
    lambda words: up_down(words, tag="UNSIGNED_INT_16", step=1),
    lambda words: numeric_entry(words, tag="SIGNED_INT_16"),
    lambda words: gauge(words, tag="SIGNED_INT_16", limits=LIMITS),
    lambda words: text(words),
]


@pytest.mark.parametrize("size", PANELS)
@pytest.mark.parametrize("frame", ["simple", "raised", "double"])
@pytest.mark.parametrize("words", WORDS)
def test_a_typical_text_fits_in_the_standard_size(words: str, frame: Any, size: str) -> None:
    cut = []
    for call in WORDED:
        _, warned = said(
            lambda: call(words),  # noqa: B023
            PANELS[size],
            theme=replace(PLANT_LIGHT, frame=frame),
            tags=TAGS,
        )
        cut += warned
    # A thick frame leaves too little of the 110 pixels for one of the labels. Four such objects fill the
    # width of the panel, so the standard size cannot be larger.
    long = words == "Temperature, °C" and frame != "simple" and size != "7 inch"
    # C-more breaks this word on each of the three buttons, because it is 3 pixels too wide.
    broken = words == "Acknowledge" and frame == "raised" and size != "7 inch"
    assert len(cut) == (3 if long or broken else 0)
    flaw = "breaks the word 'Acknowledge'" if broken else "leaves out a part of its label"
    assert all(flaw in warning for warning in cut)


# Every function with a text in it or above it.
LABELED: dict[str, Callable[..., object]] = {
    "button": partial(button, tag="Bit"),
    "button label": lambda words, **look: button("Go", tag="Bit", label=words, **look),
    "button lamp": partial(button, tag="Bit", lamp="Bit2"),
    "language_button": partial(language_button, language=1),
    "recipe_button": partial(recipe_button, values={"Bit": True}),
    "recipe_table_button": partial(
        recipe_table_button, sheet="Drinks", recipes={"Cola": {"Bit": True}}
    ),
    "screen_button": partial(screen_button, to=2),
    "lamp": partial(lamp, tag="Bit"),
    "switch": partial(switch, tag="Bit"),
    "clock": clock,
    "clock hands": partial(clock, look="analog"),
    "qr label": lambda words, **look: qr("https://example.com", label=words, **look),
    "system_button": partial(system_button, action="screen_off"),
    "brightness": brightness,
    "volume": volume,
    "selector": partial(selector, tag="UNSIGNED_INT_16", states=STATES),
    "selector off": partial(selector, tags={"Bit": "Hand", "Bit2": "Auto"}, off="Off"),
    "up_down": partial(up_down, tag="UNSIGNED_INT_16", step=1),
    "valve": partial(valve, opened="Bit", closed="Bit2"),
    "text": text,
    "text_display": partial(text_display, tag="Name"),
    "text_display bit": partial(text_display, tag="Bit", on="Open", off="Closed"),
    "text_display states": partial(text_display, tag="UNSIGNED_INT_16", states=STATES),
    "text_entry": partial(text_entry, tag="Name"),
    "text_lookup": partial(text_lookup, tag="UNSIGNED_INT_16"),
    "thumbwheel": partial(thumbwheel, tag="UNSIGNED_INT_16"),
    "numeric_display": partial(numeric_display, tag="FLOATING_PT_32"),
    "numeric_entry": partial(numeric_entry, tag="FLOATING_PT_32"),
    "slider": partial(slider, tag="SIGNED_INT_16", limits=LIMITS),
    "bar": partial(bar, tag="SIGNED_INT_32", limits=LIMITS),
    "gauge": partial(gauge, tag="SIGNED_INT_32", limits=LIMITS),
    "trend": partial(trend, tag="SIGNED_INT_32", limits=LIMITS),
}
ON_MICRO = ["button", "button label", "screen_button", "lamp", "text"]
ON_MICRO += ["numeric_display", "numeric_entry", "text_display bit", "selector off"]


def test_each_function_with_a_text_is_in_the_table() -> None:
    known = {name.partition(" ")[0] for name in LABELED}
    without = SAME_SIZE | {"alarm_list", "screen_list", "box", "circle"}
    assert known | without == set(FUNCTIONS)


@pytest.mark.parametrize("frame", ["none", "simple", "raised", "double"])
@pytest.mark.parametrize(
    ("size", "name"),
    [
        *((size, name) for size in PANELS.values() for name in LABELED),
        *((PANEL_EA3_4IN, name) for name in ON_MICRO),
    ],
    ids=str,
)
def test_the_standard_size_has_room_for_each_line_of_a_text(
    size: PanelSize, name: str, frame: Any
) -> None:
    looks: list[tuple[Theme, dict[str, Any]]] = [
        (framed(frame), {}),
        (PLANT_LIGHT, {"settings": {"frame": frame}}),
        (PLANT_LIGHT, {"style": Style(frame=frame)}),
    ]
    if size.micro and frame == "none":
        looks = [] if "button" in name else looks[1:]  # A button there cannot have this frame.
    # The most lines need the most room, so only they get the frame in each way.
    for words, ways in (("Speed", 1), ("Speed\nrpm", 1), ("Speed\nrpm\nnow", 3)):
        for theme, look in looks[:ways]:
            fill = partial(LABELED[name], words, **look)
            if size.micro and name == "numeric_display" and frame == "double" and "\n" in words:
                # EA1-PGM gives a label of several lines a part of each pixel of height that you add.
                (error,), _ = said(fill, size, theme=theme, tags=TAGS)
                assert "Give its label one line." in error
            elif size.micro and name == "selector off" and "\n" in words:
                # The label takes the height that a finger needs, and a press on it does nothing.
                errors, (warning,) = said(fill, size, theme=theme, tags=TAGS)
                assert not errors
                assert "60 x 60 is recommended for a finger" in warning
            elif name == "trend" and size == PORTRAIT and frame == "raised":
                # The panel is 2 pixels too narrow for the last button of a trend with this frame.
                errors, (warning,) = said(fill, size, theme=theme, tags=TAGS)
                assert not errors
                assert "no room for its button >>|" in warning
            else:
                added(fill, size, theme)


@pytest.mark.parametrize("size", [*PANELS.values(), PANEL_EA3_4IN], ids=str)
def test_a_text_is_high_enough_for_many_lines(size: PanelSize) -> None:
    heights = []
    for count in range(1, 12):
        (obj,) = added(partial(text, "\n".join("abcdefghijk"[:count])), size)
        heights.append(obj.rect.height)
    # Each line adds the same height, also the seventh one.
    assert len({high - low for low, high in pairwise(heights[1:])}) == 1


@pytest.mark.parametrize(
    ("words", "frame", "cut", "whole"),
    [
        # At the height *cut*, C-more 9.03 cut off a part of the text OFF, and at *whole* it did not.
        ("Speed\nrpm", "double", 82, 84),
        ("Speed\nrpm\nnow", "double", 100, 102),
        ("Speed\nrpm\nnow", "raised", 109, 112),
    ],
)
def test_the_standard_height_shows_the_whole_text_under_a_label_of_several_lines(
    words: str, frame: Any, cut: int, whole: int
) -> None:
    (obj,) = added(partial(LABELED["lamp"], words), PANEL_4IN, framed(frame))
    assert cut < obj.rect.height == whole


def test_three_lamps_with_a_label_fit_beside_each_other_on_an_upright_ea3_t6cl() -> None:
    def warned(columns: int) -> bool:
        def fill() -> None:
            with grid(columns, grow=1):
                for n in range(1, 9):
                    lamp(f"Pump {n}", tag="Bit", horizontal="stretch", vertical="stretch")

        errors, found = said(fill, PANEL_EA3_6IN.portrait, tags=TAGS)
        assert errors == ()
        return any("leaves out a part of its label" in text for text in found)

    assert (warned(3), warned(4)) == (False, True)


@pytest.mark.parametrize("size", PANELS)
def test_a_standard_label_adds_nothing_to_the_standard_height(size: str) -> None:
    small = PANELS[size].small
    for name in ("button lamp label", "switch", "up_down", "thumbwheel"):
        kind = KINDS[name.partition(" ")[0]]
        full, less = kind.labeled if kind.labeled and "label" in name else (kind.size, kind.small)
        (obj,) = added(CALLS[name], PANELS[size])
        assert obj.rect.height == (less if small else full)[1]


def test_the_frame_of_a_theme_makes_a_labeled_object_larger() -> None:
    (simple,) = added(CALLS["up_down"])
    (raised,) = added(CALLS["up_down"], theme=CLASSIC)
    (medium,) = added(CALLS["up_down"], theme=framed(Frame.CLASSIC))
    (go,) = added(CALLS["button"], theme=CLASSIC)

    assert (simple.rect.width, simple.rect.height) == (149, 94)
    assert (raised.rect.width, raised.rect.height) == (149 + 16, 94 + 32)
    assert (medium.rect.width, medium.rect.height) == (149, 94 + 16)
    # This button has no label, so its frame is there only once.
    assert (go.rect.width, go.rect.height) == (110, 60)


def test_only_a_narrow_object_gets_wider_for_the_frame() -> None:
    def fill() -> None:
        with row():
            slider("Speed", tag="SIGNED_INT_32", limits=LIMITS)
            clock("Time")

    # Two halves of the panel still fit side by side.
    assert [r[2] for r in rects(added(fill, theme=CLASSIC))] == [228, 228]


def test_a_selector_and_a_switch_have_a_size_for_each_look() -> None:
    column_style = {"look": SelectorStyle.COLUMN}
    across = {"look": SwitchStyle.SLIDE_ACROSS}

    def fill() -> None:
        with row():
            selector("M", tag="UNSIGNED_INT_16", states=STATES)
            switch("P", tag="Bit", settings=across)

    def tall() -> None:
        selector("M", tag="UNSIGNED_INT_16", states=STATES, settings=column_style)

    assert [r[2:] for r in rects(added(fill))] == [(228, 94), (208, 94)]
    assert [r[2:] for r in rects(added(tall))] == [(110, 204)]


def test_the_advice_about_two_wide_bars_makes_them_fit() -> None:
    def fill(**settings: Any) -> None:
        with row():
            for name in ("Speed", "Level"):
                bar(name, tag="SIGNED_INT_16", limits=(0, 180), decimals=1, settings=settings)

    errors, (warning,) = said(fill, PANEL_4IN, tags=TAGS)
    assert errors == ()
    assert "set divisions.major to 5, or set divisions.tick_numbers to False." in warning
    for path, value in {"divisions.major": 5, "divisions.tick_numbers": False}.items():
        assert said(partial(fill, **{path: value}), PANEL_4IN, tags=TAGS) == ((), ())


# The gaps and the fonts.


def test_the_gaps_and_the_padding_of_a_4_inch_panel() -> None:
    def fill() -> None:
        button("A", tag="Bit")
        with group("Pump"):
            button("B", tag="Bit")

    first, back, label, second = added(fill)

    assert (first.rect.x, first.rect.y) == (8, 8)
    assert back.rect.y == 8 + 60 + 8
    assert (label.rect.x, label.rect.y) == (8 + 8, back.rect.y + 8)
    assert second.rect.x == 8 + 8


def test_the_caller_can_choose_the_gaps_of_a_4_inch_panel() -> None:
    def fill() -> None:
        button("A", tag="Bit")
        button("B", tag="Bit")

    assert rects(added(fill, gap=20, padding=(3, 5))) == [(3, 5, 110, 60), (3, 85, 110, 60)]


@pytest.mark.parametrize(
    ("size", "fonts"),
    [
        (PANEL_4IN, _sizes.SMALL_FONTS),
        (PANEL_EA3_4IN, _sizes.SMALL_FONTS),
        (PANEL_7IN, _sizes.FONTS),
    ],
)
def test_the_panel_decides_the_fonts(size: PanelSize, fonts: dict[str, Font]) -> None:
    def fill() -> None:
        text("T", role="title")
        button("B", tag="Bit")
        numeric_display("N", tag="UNSIGNED_INT_16")

    title, go, number = added(fill, size)
    assert title.content.font == fonts["title_font"]
    assert go.off.font == fonts["button_font"]
    assert (number.label.font, number.value.font) == (fonts["label_font"], fonts["value_font"])
    names = {f.name for f in fields(Theme) if f.name.endswith("_font")}
    assert set(fonts) == names - {"alarm_button_font"}


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN])
def test_a_font_of_the_theme_is_the_font_on_every_panel(size: PanelSize) -> None:
    own = Font("Verdana", 12)
    (go,) = added(CALLS["button"], size, replace(PLANT_LIGHT, button_font=own))
    assert go.off.font == own


def test_the_style_of_a_theme_has_the_fonts_of_a_large_panel() -> None:
    (go,) = added(CALLS["button"], PANEL_7IN)
    assert PLANT_LIGHT.button_font is None
    assert PLANT_LIGHT.with_fonts().button_font == Font("Arial", 16, bold=True)
    assert PLANT_LIGHT.style(replace(go, off=replace(go.off, font=None)), "secondary").off.font == (
        Font("Arial", 16, bold=True)
    )


# The tags of the panel.


@pytest.mark.parametrize("tags", [TAGS, _known()], ids=["list", "mapping"])
def test_a_name_counts_as_the_tag_of_the_panel(tags: Any) -> None:
    def named() -> None:
        numeric_display("N", tag="UNSIGNED_INT_16")

    def passed() -> None:
        numeric_display("N", tag=_known()["UNSIGNED_INT_16"])

    (by_name,) = added(named, PANEL_7IN, tags=tags)
    (by_tag,) = added(passed, PANEL_7IN, tags=None)
    (unknown,) = added(named, PANEL_7IN, tags=None)

    assert by_name == by_tag
    assert by_name.rect.width <= unknown.rect.width


def test_the_preview_shows_the_digits_of_the_type() -> None:
    def fill() -> None:
        numeric_display("N", tag="SIGNED_INT_32")

    def shown(**options: Any) -> list[str]:
        (obj,) = added(fill, PANEL_7IN, **options)
        svg = to_svg(objects.Screen(1, "T", (obj,)), PANEL_7IN)
        return re.findall(r">([0-9]+)<", svg)

    assert [len(digits) for digits in shown()] == [10]
    assert [len(digits) for digits in shown(tags=None)] == [4]


@pytest.mark.parametrize(
    ("call", "field"),
    [
        (lambda: lamp("L", tag="Nope"), "tag"),
        (lambda: lamp("L", tag="Bit", visible="Nope"), "visible"),
        (
            lambda: numeric_display(
                "N",
                tag="UNSIGNED_INT_16",
                decimals=1,
                settings={"use_decimal_point_tag": True, "decimal_point_tag": "Nope"},
            ),
            "decimal_point_tag",
        ),
    ],
)
def test_a_tag_that_the_panel_does_not_have(call: Any, field: str) -> None:
    errors, _ = said(call, tags=TAGS)

    (error,) = [text for text in errors if "Nope" in text]
    assert error.endswith("'Nope'. There is no tag with that name in tags.")
    assert field in error and f"{HERE}:{call.__code__.co_firstlineno}" in error
    assert not any("There is no tag" in text for text in said(call)[0])


def test_a_tag_of_the_wrong_type_is_an_error_at_the_call() -> None:
    def fill() -> None:
        lamp("L", tag="UNSIGNED_INT_16")

    (error,), _ = said(fill, tags=TAGS)
    assert f"{HERE}:{fill.__code__.co_firstlineno + 1}" in error and "Unsigned_int_16" in error
    assert said(fill) == ((), ())


def test_too_many_digits_are_an_error_at_the_call() -> None:
    def fill() -> None:
        numeric_display("N", tag="UNSIGNED_INT_16", digits=9)

    assert any("at most 5 digits" in text for text in said(fill, tags=TAGS)[0])
    assert said(fill)[0] == ()


@pytest.mark.parametrize("tags", [5, ["Bit"], [TAGS[0], TAGS[0]]])
def test_tags_that_are_not_tags(tags: Any) -> None:
    (error,), _ = said(lambda: None, tags=tags)
    assert error.startswith(f"Panel() at {HERE}:") and "tags is not valid. " in error


def test_the_tags_can_come_from_an_iterator() -> None:
    def fill() -> None:
        lamp("A", tag="Bit")
        lamp("B", tag="Bit2")

    assert len(added(fill, tags=iter(TAGS))) == 2


def test_an_empty_list_of_tags_has_no_tag() -> None:
    errors, _ = said(lambda: lamp("L", tag="Bit"), tags=[])
    assert "There is no tag with that name in tags." in errors[0]


def test_write_ea9_checks_the_tags_that_it_gets(tmp_path: Path) -> None:
    with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(1, "Test"):
        lamp("L", tag="Bit")

    with pytest.raises(ValueError, match="There is no tag with that name in tags"):
        write_ea9(tmp_path / "a.eap9", hmi.screens, [Tag("Other", T.DISCRETE)])
    assert not (tmp_path / "a.eap9").exists()


def test_the_tags_of_a_panel_end_with_it() -> None:
    with Panel(PANEL_7IN, tags=TAGS), Screen(1, "Test"):
        lamp("L", tag="Bit")

    assert said(lambda: lamp("L", tag="Nope")) == ((), ())


# stretch


def test_stretch_in_a_column_and_in_a_row() -> None:
    def fill() -> None:
        with row(grow=1):
            with column(grow=1):
                button("A", tag="Bit", horizontal="stretch")
                button("B", tag="Bit")
            button("C", tag="Bit", vertical="stretch")

    assert rects(added(fill, PANEL_7IN)) == [
        (16, 16, 592, 80),
        (16, 112, 160, 80),
        (624, 16, 160, 448),
    ]


def test_stretch_in_a_grid() -> None:
    def fill() -> None:
        with grid(2, height=200):
            button("A", tag="Bit", horizontal="stretch")
            button("B", tag="Bit", vertical="stretch")
            button("C", tag="Bit", horizontal="stretch", vertical="stretch")

    a, b, c = rects(added(fill, PANEL_7IN))
    assert (a[2], a[3]) == (376, 80)
    assert (b[2], b[3]) == (160, 92)
    assert (c[2], c[3]) == (376, 92)


def test_a_column_with_no_size_counts_the_standard_size() -> None:
    def fill() -> None:
        with row():
            with column():
                button("A", tag="Bit", horizontal="stretch")
                switch("B", tag="Bit", width=200)
            lamp("C", tag="Bit")

    a, b, c = rects(added(fill, PANEL_7IN))
    assert (a[2], b[2]) == (200, 200)
    assert c[0] == 16 + 200 + 16


def test_a_stretched_number_keeps_its_least_width() -> None:
    def fill() -> None:
        with column(width=80):
            numeric_display("N", tag="SIGNED_INT_32", horizontal="stretch")

    errors, (warning,) = said(fill, tags=TAGS)
    assert errors == () and "pixels of width" in warning


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (
            lambda: button("A", tag="Bit", vertical="stretch"),
            "has vertical=. A screen places its objects from top to bottom. Use grow=1 to make an "
            "object fill the space.",
        ),
        (
            lambda: button("A", tag="Bit", width=200, horizontal="stretch"),
            'has width= and horizontal="stretch". Both set the width, and width= counts. Remove one.',
        ),
    ],
)
def test_a_stretch_that_has_no_effect(call: Any, message: str) -> None:
    errors, (warning,) = said(call)
    assert errors == () and warning.endswith(message)


def test_stretch_on_an_object_that_fills_already_is_fine() -> None:
    (label,) = added(lambda: text("T", horizontal="stretch"), PANEL_7IN)
    assert label.rect == Rect(16, 16, 768, 32)


# A screen with too many objects.


@pytest.mark.parametrize(("count", "fit"), [(5, 4), (6, 4), (9, 4)])
def test_a_screen_that_is_too_full_says_how_many_items_fit(count: int, fit: int) -> None:
    def fill() -> None:
        for n in range(count):
            button(f"B{n}", tag="Bit")

    # Four buttons of 80 pixels and their gaps need 368 of the 448 pixels.
    warning = next(text for text in said(fill)[1] if "the screen needs" in text)
    said_items = (
        f" The first {fit} of its {count} items fit. You can put the others on another screen."
    )
    # Six buttons of 61 pixels also fit, and nine would be too small for a finger.
    grow = " Or pass grow=1 to each button in it, and they fit." if count < 9 else ""
    assert warning.endswith(said_items + grow)


def test_a_screen_with_room_for_one_item_says_so() -> None:
    def fill() -> None:
        button("A", tag="Bit")
        button("B", tag="Bit", height=400)

    (warning,) = (text for text in said(fill)[1] if "the screen needs" in text)
    assert warning.endswith(
        " Only the first of its 2 items fits. You can put the others on another screen. Or lower each "
        "height= above 352 to 352 (button), and they fit."
    )


def test_a_spacer_is_not_an_item() -> None:
    def fill(count: int, end: int) -> None:
        text("T")
        spacer(height=8)
        for n in range(count):
            button(f"B{n}", tag="Bit")
        spacer(height=end)

    # The text, the spacer, four buttons and their gaps need 440 of the 448 pixels.
    warning = next(text for text in said(lambda: fill(5, 1))[1] if "the screen needs" in text)
    assert " The first 5 of its 6 items fit. " in warning
    # Only the last spacer is too much here, so there is nothing to put on another screen.
    warning = next(text for text in said(lambda: fill(4, 1))[1] if "the screen needs" in text)
    assert "items" not in warning


def test_a_first_item_that_does_not_fit_gets_no_such_advice() -> None:
    _, warned = said(lambda: button("B", tag="Bit", height=900))
    assert warned and not any("items fit" in text for text in warned)


@pytest.mark.parametrize(
    ("values", "problem"),
    [
        ({"Spede": 1}, "values has 'Spede'. There is no tag with that name in tags."),
        ({"SIGNED_INT_16": 40000}, "values has 40000 for 'SIGNED_INT_16'."),
        ({"Bit": True, "Name": 5}, "values has 'Name', a tag of the type Ascii_String."),
    ],
)
def test_the_tags_of_a_panel_check_a_recipe_at_its_call(
    values: dict[str, Any], problem: str
) -> None:
    errors, warnings = said(lambda: recipe_button("Cola", values=values), tags=TAGS)
    assert len(errors) == 1 and problem in errors[0]
    assert warnings == ()
