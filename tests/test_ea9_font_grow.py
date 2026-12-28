"""Tests of ``font=`` on a block, and of ``font="grow"``."""

from __future__ import annotations

import random
import re
import sys
import warnings
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _blocks
from pycmore.ea9._calls import with_set
from pycmore.ea9._draw import Canvas, Lines, size_flaws, text_room
from pycmore.ea9._fonts import SIZES, koyo_font, larger_fonts
from pycmore.ea9._layout import Leaf
from pycmore.ea9._object import (
    GROW_MARGIN,
    ProjectContents,
    StyledObject,
    get_field,
    reason_for,
    with_fields,
)
from pycmore.ea9.kinds.numbers import TYPE_DIGITS
from pycmore.screens import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PANEL_EA9_7IN,
    PLANT_LIGHT,
    Font,
    LayoutError,
    LayoutWarning,
    Panel,
    PanelSize,
    Style,
    Theme,
    alarm_list,
    bar,
    box,
    brightness,
    button,
    clock,
    column,
    grid,
    group,
    lamp,
    line,
    numeric_display,
    numeric_entry,
    pages,
    panel,
    popup,
    read_ea9,
    row,
    screen,
    screen_list,
    stack,
    switch,
    text,
    text_display,
    text_entry,
    thumbwheel,
    title_bar,
    up_down,
    valve,
    when,
    write_ea9,
    write_script,
)
from pycmore.tags import Tag, TagDataType

from .ea9_reports import cut_texts, report
from .test_ea9_feel import EACH_FORM, _add, _good

BIT, WORD, REAL = TagDataType.DISCRETE, TagDataType.SIGNED_INT_16, TagDataType.FLOATING_PT_32
TAGS = [
    Tag("Bit", BIT),
    Tag("Shut", BIT),
    Tag("Speed", WORD),
    Tag("Level", REAL),
    Tag("Step", WORD),
    Tag("Name", TagDataType.ASCII_STRING, data_count=8),
]
VERDANA = Font("Verdana", 14)
TAHOMA = Font("Tahoma", 13)
# The settings that ``font=`` sets.
FONTS = (
    *("on.font", "off.font", "content.font", "value.font"),
    *("display.font", "number.font", "font", "fonts"),
)


def made(
    fill: Callable[[], object],
    size: PanelSize = PANEL_7IN,
    *,
    theme: Theme | None = PLANT_LIGHT,
    title: bool = False,
    **options: Any,
) -> tuple[Panel, list[str]]:
    """Return a panel with a screen that *fill* fills, and the warnings without the file and the line."""
    hmis = []

    def build() -> None:
        with panel(size, theme, tags=TAGS) as hmi, screen(1, "Test", title_bar=title, **options):
            fill()
        hmis.append(hmi)

    errors, warned = report(build)
    assert errors == ()
    cut_texts(hmis[0].screens, size, warned)
    return hmis[0], [re.sub(r"^.*?:\d+: | \([^()]*\.py:\d+[^()]*\)", "", each) for each in warned]


def objects(hmi: Panel) -> list[Any]:
    """Return the objects of the first screen without its background."""
    return [
        obj for obj in hmi.screens[0].objects if not str(obj.name).startswith(("ST_Page", "ST_Ti"))
    ]


def fonts_of(obj: Any) -> dict[str, Font]:
    """Return each font that ``font=`` sets in *obj*, by its path."""
    reasons = obj.ignored()
    paths = [prop.path for prop in obj.SETTINGS if prop.path in FONTS]
    values = {path: get_field(obj, path) for path in paths if not reason_for(path, reasons)}
    return {path: v[0] if isinstance(v, tuple) else v for path, v in values.items() if v}


def font_of(obj: Any) -> Font | None:
    """Return the first of `fonts_of`, or None if there is none."""
    return next(iter(fonts_of(obj).values()), None)


def with_font(obj: Any, path: str, font: Font) -> Any:
    old = get_field(obj, path)
    return with_fields(obj, {path: (font,) * len(old) if isinstance(old, tuple) else font})


def fonts(fill: Callable[[], object], *args: Any, **options: Any) -> list[Font | None]:
    hmi, warned = made(fill, *args, **options)
    assert warned == []
    return [font_of(obj) for obj in objects(hmi)]


def sizes(fill: Callable[[], object], *args: Any, **options: Any) -> list[int | None]:
    return [font.size if font else None for font in fonts(fill, *args, **options)]


# A font for each object in a block

BLOCKS: dict[str, Callable[..., AbstractContextManager[object]]] = {
    "row": row,
    "column": column,
    "grid": partial(grid, 2),
    "group": partial(group, ""),
    "stack": stack,
}


@pytest.mark.parametrize("name", BLOCKS)
def test_a_font_of_a_block_is_the_font_of_its_objects(name: str) -> None:
    def fill() -> None:
        with BLOCKS[name](font=VERDANA):
            button("Start", tag="Bit", visible=when("Step", "==", 1))
            numeric_display("Speed", tag="Speed")

    hmi, warned = made(fill)
    found = {obj.name: obj for obj in objects(hmi)}
    start, speed = found["PB_Bit"], found["ND_Speed"]
    assert (start.on.font, start.off.font, speed.value.font) == (VERDANA,) * 3
    assert speed.label.font == Font("Arial", 12)
    assert warned == []


def test_a_font_of_a_block_means_the_same_as_that_of_each_object() -> None:
    def around() -> None:
        with row(font=Font("Arial", 40)):
            button("Start", tag="Bit")
            numeric_display("Speed", tag="Speed")

    def inside() -> None:
        with row():
            button("Start", tag="Bit", font=Font("Arial", 40))
            numeric_display("Speed", tag="Speed", font=Font("Arial", 40))

    assert objects(made(around)[0]) != objects(made(lambda: None)[0])
    one, other = ([(o.rect, font_of(o)) for o in objects(made(f)[0])] for f in (around, inside))
    assert one == other


def test_the_nearest_font_counts() -> None:
    def fill() -> None:
        button("A", tag="Bit")
        with row(font=VERDANA):
            button("B", tag="Bit")
            button("C", tag="Bit", font=TAHOMA)
            button("D", tag="Bit", style=Style(font=TAHOMA))
            button("E", tag="Bit", style=Style(frame="none"))
        with row(font=VERDANA), column(font=TAHOMA), row():
            button("F", tag="Bit")

    outer = Font("Georgia", 14)
    assert fonts(fill, font=outer) == [outer, VERDANA, TAHOMA, TAHOMA, VERDANA, TAHOMA]


def test_a_setting_keeps_its_font() -> None:
    def fill() -> None:
        with row(font=VERDANA):
            button("A", tag="Bit", settings={"on.font": TAHOMA})

    (obj,) = objects(made(fill)[0])
    assert (obj.on.font, obj.off.font) == (TAHOMA, VERDANA)


@pytest.mark.parametrize("font", [VERDANA, "grow"])
def test_an_object_without_a_font_ignores_the_font_of_its_block(font: Any) -> None:
    def fill() -> None:
        with row(font=font):
            line()
            box(width=60, height=60)
            valve("Inlet", opened="Bit", closed="Shut")

    def fill_plain() -> None:
        with row():
            line()
            box(width=60, height=60)
            valve("Inlet", opened="Bit", closed="Shut")

    assert objects(made(fill)[0]) == objects(made(fill_plain)[0])


def test_a_panel_gives_its_font_to_every_screen() -> None:
    with panel(PANEL_7IN, PLANT_LIGHT, font=VERDANA) as hmi:
        with screen(1, "One", title_bar=False):
            button("A", tag="Bit")
        with screen(2, "Two", title_bar=False, font=TAHOMA):
            button("A", tag="Bit")
        for part in pages("Three", ["A"], per_screen=1, start=3):
            button(part[0], tag="Bit")
    found = [font_of(obj) for page in hmi.screens for obj in page.objects if obj.name == "PB_Bit"]
    assert found == [VERDANA, TAHOMA, VERDANA]
    title = next(obj for obj in hmi.screens[2].objects if obj.name == "ST_Title")
    assert isinstance(title, StyledObject) and font_of(title) == Font("Arial", 20, bold=True)


# Wrong values


@pytest.mark.parametrize(
    ("font", "size", "reason"),
    [
        (12, PANEL_7IN, 'font is 12. Pass a Font, such as Font("Arial", 16), or "grow".'),
        ("Grow", PANEL_7IN, 'font is \'Grow\'. Pass a Font, such as Font("Arial", 16), or "grow".'),
        (VERDANA, PANEL_EA3_4IN, "font is not valid. 'Verdana' is not a font of C-more Micro."),
    ],
)
def test_a_wrong_font_has_one_error(font: Any, size: PanelSize, reason: str) -> None:
    def on_object() -> None:
        with screen(1, "One"):
            button("A", tag="Bit", font=font)

    def on_block(block: Callable[..., AbstractContextManager[object]]) -> None:
        with screen(1, "One"), block(font=font):
            button("A", tag="Bit")
            button("B", tag="Bit")

    def on_screen() -> None:
        with screen(1, "One", font=font):
            button("A", tag="Bit")

    blocks = [partial(on_block, block) for block in BLOCKS.values()]
    for fill in (on_object, on_screen, *blocks):

        def build(fill: Callable[[], None] = fill) -> None:
            with panel(size, PLANT_LIGHT):
                fill()

        errors = report(build).errors
        assert len(errors) == 1 and reason in errors[0], errors
    with pytest.raises(LayoutError, match=re.escape(reason)):
        panel(size, PLANT_LIGHT, font=font)


def test_a_style_does_not_accept_grow() -> None:
    with pytest.raises(TypeError, match='"grow" works only as font=.'):
        Style(font="grow")  # ty: ignore[invalid-argument-type]


# The largest font


def buttons(*texts: str, font: Any = None, size: tuple[int, int] = (160, 80)) -> None:
    for each in texts:
        button(each, tag="Bit", width=size[0], height=size[1], font=font)


def in_row(*texts: str, **options: Any) -> None:
    with row(**options):
        buttons(*texts)


WORDS = ("Stop", "Conveyor", "Reset all faults")


def test_each_button_finds_its_own_size_and_a_row_finds_one() -> None:
    alone = sizes(lambda: buttons(*WORDS, font="grow"))
    assert len(set(alone)) > 1 and min(filter(None, alone)) > 16
    assert sizes(lambda: in_row(*WORDS, font="grow")) == [min(filter(None, alone))] * 3
    assert sizes(lambda: in_row(*WORDS, font="grow")) == sizes(lambda: in_row(*WORDS), font="grow")


def test_grow_keeps_the_face_and_the_style_of_the_theme() -> None:
    theme = replace(PLANT_LIGHT, button_font=Font("Verdana", 13, italic=True))
    (font,) = fonts(lambda: buttons("Stop", font="grow"), theme=theme)
    assert font is not None and font == Font("Verdana", font.size, italic=True) and font.size > 13


def test_grow_moves_nothing() -> None:
    def fill() -> None:
        with row(grow=1):
            button("Start", tag="Bit", grow=1)
            button("Reset all faults", tag="Bit")
        with grid(2):
            text("Speed of the conveyor")
            numeric_entry("Speed, rpm", tag="Speed", limits=(0, 100))

    for size in (PANEL_7IN, PANEL_4IN, PANEL_EA9_7IN, PANEL_EA3_4IN, PANEL_EA3_6IN):
        (off, before), (on, after) = (
            made(fill, size, title=True),
            made(fill, size, title=True, font="grow"),
        )
        assert [obj.rect for obj in objects(off)] == [obj.rect for obj in objects(on)]
        assert before == after
        pairs = [(font_of(a), font_of(b)) for a, b in zip(objects(off), objects(on), strict=True)]
        assert all(a and b and a.size <= b.size for a, b in pairs)
        assert any(a and b and a.size < b.size for a, b in pairs)


def grown(fill: Callable[[], object], size: PanelSize = PANEL_7IN) -> int:
    """Return the size of the first object of *fill* on a screen with ``font="grow"``."""
    found = sizes(fill, size, font="grow")[0]
    assert found is not None
    return found


def test_every_text_counts() -> None:
    lamps = partial(lamp, "", tag="Bit", width=160, height=80)
    short = grown(lambda: lamps(on="On", off="Off"))
    assert grown(lambda: lamps(on="Overloaded", off="Off")) < short
    assert grown(lambda: lamps(on="On", off="Overloaded")) < short
    assert grown(lambda: buttons("On")) == grown(lambda: lamps(on="On", off="On"))

    states = partial(text_display, "", tag="Step", width=160, height=80)
    assert grown(lambda: states(states={1: "On", 2: "Overloaded"})) < grown(
        lambda: states(states={1: "On", 2: "Off"})
    )

    number = partial(numeric_entry, "", tag="Speed", width=160, height=120, limits=(0, 99))
    assert grown(lambda: number()) < grown(lambda: number(digits=2))
    assert grown(lambda: number(digits=2, suffix=" rpm")) < grown(lambda: number(digits=2))


def test_each_language_counts() -> None:
    def fill(*texts: str) -> None:
        buttons("Stop")
        # No function that adds an object accepts a text for each language.
        placed = _blocks._STACK.get()[-1].children
        leaf = placed[-1]
        assert isinstance(leaf, Leaf)
        placed[-1] = with_set(leaf, dict.fromkeys(("on.text", "off.text"), texts))

    same = ["Stop"] * 7
    assert grown(lambda: fill("Stop", "Stillsetzen", *same)) < grown(lambda: buttons("Stop"))
    assert grown(lambda: fill("Stop", "Halt", *same)) == grown(lambda: buttons("Stop"))


def test_an_object_with_a_font_of_its_own_does_not_count() -> None:
    def fill(**options: Any) -> None:
        with row(font="grow"):
            buttons("Stop")
            button("Conveyors", tag="Bit", width=110, height=80, **options)

    alone = sizes(lambda: buttons("Stop", font="grow"))[0]
    assert sizes(fill)[0] != alone
    assert sizes(lambda: fill(font=Font("Arial", 13))) == [alone, 13]
    assert sizes(lambda: fill(style=Style(font=Font("Arial", 13)))) == [alone, 13]
    with_own_size = sizes(lambda: fill(font="grow"))
    assert with_own_size[0] == alone and with_own_size[1] == sizes(fill)[0]


def test_a_block_in_a_block_finds_its_own_size() -> None:
    def fill(font: Any) -> None:
        with column(font="grow"):
            buttons("Stop")
            with row(font=font):
                buttons("Reset all faults")

    one, other = sizes(lambda: fill(None))
    assert one == other
    large, small = sizes(lambda: fill("grow"))
    assert large > small == one  # ty: ignore[unsupported-operator]


def test_buttons_match_buttons_and_numbers_match_numbers() -> None:
    def fill() -> None:
        with row(font="grow"):
            numeric_display("Speed", tag="Speed", width=250, height=200)
            button("Overload", tag="Bit")
            lamp("", tag="Bit", on="On", off="Off")
            numeric_display("Level", tag="Step", width=150, height=200)

    speed, overload, on, level = sizes(fill)
    assert (speed, overload) == (level, on) and speed != overload


def test_a_text_that_does_not_fit_keeps_the_font_of_the_theme() -> None:
    def fill() -> None:
        with row():
            buttons("Stop")
            button("Conveyor", tag="Bit", width=60, height=60)

    (off, before), (on, after) = made(fill), made(fill, font="grow")
    assert len(before) == 1 and "C-more breaks the" in before[0]
    assert (objects(off), before) == (objects(on), after)


def test_the_title_bar_keeps_its_fonts() -> None:
    def fill(own: Any = None, around: Any = None) -> None:
        with title_bar():
            button("Menu", tag="Bit", font=own)
            with row(font=around):
                button("Go", tag="Bit")
        buttons("Stop")

    usual = Font("Arial", 16, bold=True)
    alone = sizes(lambda: buttons("Stop"), font="grow")
    menu, go, stop = fonts(fill, title=True, font="grow")
    assert menu == go == usual and stop and [stop.size] == alone
    assert fonts(fill, title=True, font=VERDANA) == [usual, usual, VERDANA]
    menu, go, _ = fonts(lambda: fill("grow", TAHOMA), title=True, font="grow")
    assert menu and menu.size > 16 and go == TAHOMA


def test_an_object_whose_texts_nobody_knows_keeps_its_font() -> None:
    def fill(font: Any = None) -> None:
        with row(height=260):
            alarm_list(width=500, font=font)
            screen_list(to=[1], width=200, font=font)
        with row():
            text_display("Name", tag="Other", width=300, font=font)

    with panel(PANEL_7IN, PLANT_LIGHT) as hmi, screen(1, title_bar=False):
        fill()
    with panel(PANEL_7IN, PLANT_LIGHT, font="grow") as same, screen(1, title_bar=False):
        fill()
    assert [replace(o, added_by=None) for o in objects(hmi)] == [
        replace(o, added_by=None) for o in objects(same)
    ]

    def build() -> None:
        with panel(PANEL_7IN, PLANT_LIGHT), screen(1, title_bar=False):
            fill("grow")

    warned = [each for each in report(build).warnings if 'has font="grow", which changes' in each]
    assert len(warned) == 3
    ends = (
        "With larger letters, the list has room for fewer alarms.",
        "pycmore does not check whether the titles of the screens fit.",
        "pycmore does not know how many characters the tag 'Other' can have.",
    )
    assert all(f"{end} Pass a Font to change the size." in "".join(warned) for end in ends)


@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
def test_a_number_of_an_unknown_type_has_room_for_every_type() -> None:
    """Without this, `write_ea9` would refuse the number after it finds the type of its tag."""

    def accepted(obj: Any) -> set[str]:
        """Return the types with which `write_ea9` accepts the tags of *obj*."""
        found = set()
        for each in TYPE_DIGITS:
            tags = {
                name: Tag(name, each) for _, name, types in obj.used_tags() if each in types.types
            }
            if tags and not obj.all_problems(ProjectContents(tags, None)):
                found.add(each)
        return found

    larger = set()
    for function, form in EACH_FORM.values():
        good = _good(function, form)
        if "limits" in good:
            good["limits"] = (0, 1800)
        for width, height in ((160, 120), (240, 300), (376, 388), (700, 150)):
            place = good | {"width": width, "height": height}
            try:
                off = _add(function, place)
            except LayoutError:
                continue  # The function has no width or height, or the object is too small.
            on = _add(function, place | {"font": "grow"})
            if font_of(on) != font_of(off):
                assert accepted(off) <= accepted(on), (function, width, height)
                larger |= {function} if accepted(off) else set()
    assert larger >= {"numeric_display", "numeric_entry", "thumbwheel", "bar", "gauge", "slider"}


def test_a_rotary_switch_keeps_its_font() -> None:
    """Its texts have the knob between them, and pycmore does not check whether they cover it."""

    def fill(font: Any = None) -> None:
        switch("Mode", tag="Bit", on="ON", off="OFF", font=font)
        switch("Mode", tag="Bit", on="ON", off="OFF", look="slide_up", height=250, font=font)

    (rotary, _), (keeps, slides) = sizes(fill), sizes(fill, font="grow")
    assert keeps == rotary == 16 and slides and slides > 16
    _, (warning,) = made(lambda: fill("grow"))
    assert warning.endswith(
        'has font="grow", which changes nothing. Larger texts could cover the knob of the switch. Pass a Font to '
        "change the size."
    )


def test_a_number_in_a_warning_does_not_hold_the_others_back() -> None:
    def low(font: Any = None, more: bool = True) -> None:
        with row(font=font):
            buttons("Start", "Stop", size=(120, 80))
            if more:
                brightness("Light", width=160, height=100)

    alone = sizes(lambda: low("grow", more=False), PANEL_4IN)
    (off, before), (on, after) = made(low, PANEL_4IN), made(lambda: low("grow"), PANEL_4IN)
    assert len(before) == 1 and "pixels to press" in before[0] and before == after
    *grew, light = map(font_of, objects(on))
    assert light == font_of(objects(off)[-1])
    assert [font and font.size for font in grew] == alone and min(filter(None, alone)) > 12

    def long(font: Any = None, more: bool = True) -> None:
        with column(font=font):
            numeric_display("Speed", tag="Speed", width=300, height=120)
            if more:
                text_display("", tag="Long", longest_text=4, width=300, height=60)

    tags = [*TAGS, Tag("Long", TagDataType.ASCII_STRING, data_count=20)]
    alone = sizes(lambda: long("grow", more=False))

    def build(font: Any) -> Panel:
        with panel(PANEL_7IN, PLANT_LIGHT, tags=tags) as hmi, screen(1, title_bar=False):
            long(font)
        return hmi

    with pytest.warns(LayoutWarning, match="of the 20 characters"):
        off, on = build(None), build("grow")
    assert len(off.warnings) == len(on.warnings) == 1
    number, name = map(font_of, objects(on))
    assert number and [number.size] == alone and number.size > 22
    assert name == font_of(objects(off)[-1])


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN], ids=["7in", "4in"])
def test_an_object_that_would_get_a_warning_does_not_hold_the_others_back(size: PanelSize) -> None:
    """Larger digits in a `brightness` leave its arrows too low for a finger."""

    def fill(light: bool = True) -> None:
        with row():
            buttons("Start", "Stop", size=(140, 160))
            if light:
                brightness("Light")

    alone = sizes(lambda: fill(light=False), size, font="grow")
    hmi, warned = made(fill, size, font="grow")
    assert not warned
    *grew, light = map(font_of, objects(hmi))
    assert [font and font.size for font in grew] == alone
    own = sizes(lambda: brightness("Light", font="grow"), size)
    assert light and [light.size] == own and 12 < light.size < min(filter(None, alone))


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN, PANEL_EA3_4IN], ids=["7in", "4in", "micro"])
@pytest.mark.parametrize("add", [text_display, text_entry])
def test_a_word_from_a_tag_stays_whole(add: Callable[..., None], size: PanelSize) -> None:
    """pycmore knows only the length of the text, and C-more breaks a word that is wider than the line."""
    words = {8: "RUNNING", 10: "STOPPED", 20: "RECIRCULATE", 40: "RECIRCULATE"}
    tags = [Tag(f"T{n}", TagDataType.ASCII_STRING, data_count=n) for n in words]
    larger = 0

    def drawn(obj: Any, word: str) -> str:
        canvas = Canvas(micro=size.micro)
        replace(obj, seen={obj.tag: word}).draw(canvas, "off")
        return "".join(canvas.out)

    for n, word in words.items():
        for width in range(120, 400, 20):
            for height in (60, 100, 186, 240):
                found = []
                for font in (None, "grow"):
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        try:
                            with panel(size, PLANT_LIGHT, tags=tags) as hmi:
                                with screen(1, "Texts", title_bar=False):
                                    add("", tag=f"T{n}", width=width, height=height, font=font)
                        except LayoutError:
                            break  # The text of the tag does not fit.
                    found += objects(hmi)
                if len(found) < 2 or font_of(found[0]) == font_of(found[1]):
                    continue
                larger += 1
                off, on = found
                if f">{word}<" in drawn(off, word):
                    assert f">{word}<" in drawn(on, word), (n, width, height)
    assert larger > 20


def test_grow_has_no_effect_on_an_object_without_a_font() -> None:
    _, (warning,) = made(lambda: box(width=60, height=60, font="grow"))
    assert warning.endswith(" has font=, which changes nothing. It has no setting for a font.")


# Each panel


def test_each_panel_finds_its_own_size() -> None:
    def fill() -> None:
        with row(grow=1):
            for each in ("Start", "Stop"):
                button(each, tag="Bit", height=80)

    found = [sizes(fill, size, font="grow") for size in (PANEL_7IN, PANEL_4IN, PANEL_EA3_4IN)]
    assert all(one == other for one, other in found)
    assert found[0][0] > found[1][0] >= found[2][0] > 12  # ty: ignore[unsupported-operator]


def test_each_screen_finds_its_own_size() -> None:
    with panel(PANEL_7IN, PLANT_LIGHT, font="grow") as hmi:
        for number, word in enumerate(("Stop", "Reset all faults"), 1):
            with screen(number, title_bar=False):
                buttons(word)
    one, other = (font_of(page.objects[-1]) for page in hmi.screens)
    assert one and other and one.size > other.size


def test_a_popup_and_a_stack_have_the_font_of_the_block_around_them() -> None:
    with panel(PANEL_7IN, PLANT_LIGHT, font="grow") as hmi:
        with screen(1, title_bar=False):
            button("Open", tag="Show", action="set_on")
            with stack():
                lamp("", tag="Bit", on="FAULT", off="", visible="Bit")
                lamp("", tag="Bit", on="RUN", off="STOP")
        with popup(2, "Window", tag="Show"):
            buttons("Stop")
    first, window = hmi.screens
    open_it, *stacked = (obj for obj in first.objects if str(obj.name).startswith(("PB", "IL")))
    upper, lower = stacked
    assert font_of(upper) == font_of(lower) == font_of(open_it)
    fonts_there = {obj.name: font_of(obj) for obj in window.objects}
    assert fonts_there["PB_Close"] == Font("Arial", 16, bold=True)
    assert fonts_there["PB_Bit"] == Font(
        "Arial", sizes(lambda: buttons("Stop"), font="grow")[0] or 0, bold=True
    )


def test_the_text_of_a_tag_gets_a_koyo_font_on_a_micro() -> None:
    def fill(height: int) -> None:
        text_display("Name", tag="Name", width=200, height=height)

    assert fonts(lambda: fill(60), PANEL_EA3_4IN) == [Font("KOYO16x32LO", 24)]
    assert fonts(lambda: fill(60), PANEL_EA3_4IN, font="grow") == [Font("KOYO16x32LO", 24)]
    assert fonts(lambda: fill(120), PANEL_EA3_4IN, font="grow") == [Font("KOYO16x64LO", 48)]


def test_a_koyo_font_of_the_theme_grows_to_a_larger_koyo_font() -> None:
    theme = replace(PLANT_LIGHT, button_font=Font("KOYO8x16LO", 12, bold=True))
    (font,) = fonts(lambda: buttons("Stop", font="grow"), PANEL_EA3_4IN, theme=theme)
    assert font == Font("KOYO16x64LO", 48, bold=True)
    assert larger_fonts(Font("KOYO32x64LO", 48)) == []
    assert larger_fonts(Font("KOYO16x16LO", 12)) == [
        Font("KOYO16x64LO", 48),
        Font("KOYO16x32LO", 24),
    ]


def test_a_popup_and_pages_accept_a_font() -> None:
    def build(font: Any) -> Panel:
        with panel(PANEL_7IN, PLANT_LIGHT) as hmi:
            with screen(1, title_bar=False):
                button("Open", tag="Show", action="set_on")
            with popup(2, "Window", tag="Show", font=font):
                buttons("Stop")
            for part in pages("Pages", WORDS, per_screen=2, start=3, font=font):
                buttons(*part)
        return hmi

    def by_name(hmi: Panel, number: int) -> dict[str, Font | None]:
        return {str(obj.name): font_of(obj) for obj in hmi.screens[number].objects}

    alone = [
        Font("Arial", sizes(lambda word=word: buttons(word), font="grow")[0] or 0, bold=True)
        for word in WORDS
    ]
    off, on = build(None), build("grow")
    assert by_name(on, 0) == by_name(off, 0)
    assert by_name(on, 1) == by_name(off, 1) | {"PB_Bit": alone[0]}
    assert by_name(on, 2) == by_name(off, 2) | dict.fromkeys(("PB_Bit", "PB_Bit_2"), alone[1])
    assert by_name(on, 3) == by_name(off, 3) | {"PB_Bit": alone[2]}
    assert {by_name(on, 1)["PB_Close"], by_name(on, 2)["SB_Next"]} == {Font("Arial", 16, bold=True)}


# The margin


def free(obj: Any, size: PanelSize) -> float:
    """Return the pixels that the drawn text of *obj* leaves free, for the width or the height, whichever is less."""
    canvas, font, label = Canvas(micro=size.micro), font_of(obj), obj.shown_label()
    obj.draw(canvas, "off")
    lines = [line for each in canvas.out for line in re.findall("<text [^>]*>(.*?)</text>", each)]
    assert font and lines and not canvas.flaws
    # `draw_control` draws the label last.
    text = Lines(tuple(lines[:1] if label else lines), font)
    wide = max(text.text_width(line, micro=size.micro)[0] for line in text.lines)
    line_height = text.micro_height if size.micro else text.line_height
    room = text_room(
        (obj.rect.width, obj.rect.height),
        obj.shown_frame(),
        label,
        groove=not obj.PRESSABLE,
        circle=False,
        micro=size.micro,
    )
    return min(room[0] - wide, room[1] - line_height * len(text.lines))


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
@pytest.mark.parametrize("word", ["Stop", "Drain tank", "Reset all faults", "Pump\nrunning"])
def test_a_larger_text_leaves_a_margin(word: str, size: PanelSize) -> None:
    counts = set()
    for width in range(90, 300, 7):
        for height in (60, 90, 130):
            hmi, _ = made(
                partial(button, word, tag="Bit", width=width, height=height), size, font="grow"
            )
            (obj,) = objects(hmi)
            font = font_of(obj)
            assert font is not None
            if font.size == (12 if size.small else 16):
                continue
            assert free(obj, size) >= 2 * GROW_MARGIN == 8, (width, height)
            obj_lines = Canvas(micro=size.micro)
            obj.draw(obj_lines, "off")
            counts.add("".join(obj_lines.out).count("<text "))
            if larger := larger_fonts(font):
                more = with_fields(obj, dict.fromkeys(("on.font", "off.font"), larger[-1]))
                assert (
                    size_flaws(f for _, f in more.text_flaws(micro=size.micro))
                    or free(more, size) < 8
                )
    assert counts and (word != "Drain tank" or counts == {1, 2})


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
@pytest.mark.parametrize("label", ["", "Speed", "Speed of\nthe pump"])
def test_a_larger_number_leaves_a_margin(label: str, size: PanelSize) -> None:
    larger = 0
    for width in (130, 190, 280):
        # On a C-more Micro, the label of two lines has more lines in some of these heights.
        for height in range(90, 260, 4):
            add = partial(numeric_display, label, tag="Speed", width=width, height=height)
            try:
                hmi, _ = made(add, size, font="grow")
            except AssertionError:
                continue  # The lines of the label leave no room for the number.
            (obj,) = objects(hmi)
            font = font_of(obj)
            if font and font.size > (18 if size.small else 22):
                larger += 1
                assert free(obj, size) >= 8, (width, height)
    assert larger > 20


def test_the_margin_makes_no_text_smaller() -> None:
    assert sizes(lambda: buttons("Conveyor", size=(94, 60)), font="grow") == [16]
    assert made(lambda: buttons("Conveyor", size=(94, 60)), font="grow")[1] == []


def test_the_texts_of_states_have_one_size_on_a_micro() -> None:
    def fill(*states: str) -> None:
        text_display("", tag="Step", states=dict(enumerate(states)), width=220, height=80)

    found = fonts(lambda: fill("On", "Overloaded"), PANEL_EA3_4IN, font="grow")
    assert len(found) == 2 and len(set(found)) == 1
    assert found[0] and found[0].size > 18
    assert found[0].size < grown(lambda: fill("On", "Off"), PANEL_EA3_4IN)


# Any screen


def random_objects(seed: int) -> Callable[[], None]:
    """Return a function that adds a row or a grid with random objects of random sizes."""

    def fill() -> None:
        pick = random.Random(seed)
        words = ("Go", "Stop", "Conveyor", "Reset faults", "Pump\nrunning", "Tür schließen", "WWW")
        states = {1: "Fill", 2: "Heating", 3: "Drain"}
        adds: list[Callable[..., None]] = [
            lambda **o: button(pick.choice(words), tag="Bit", **o),
            lambda **o: button(pick.choice(words), tag="Bit", look="round", **o),
            lambda **o: lamp(pick.choice(("", "Pump")), tag="Bit", on="Running", off="Off", **o),
            lambda **o: numeric_display("Speed", tag="Speed", decimals=pick.randint(0, 2), **o),
            lambda **o: numeric_entry("", tag="Level", limits=(0, pick.choice((9, 5000))), **o),
            lambda **o: text_display("Name", tag="Name", **o),
            lambda **o: text_display(pick.choice(("", "Step")), tag="Step", states=states, **o),
            lambda **o: text(pick.choice(words), **o),
            lambda **o: clock("Time", **o),
            lambda **o: up_down(pick.choice(words), tag="Speed", step=1, **o),
            lambda **o: thumbwheel("Count", tag="Speed", **o),
            lambda **o: bar("", tag="Speed", range=(0, 100), **o),
        ]
        with row() if pick.random() < 0.5 else grid(2):
            for _ in range(pick.randint(1, 4)):
                size = {"width": pick.randint(90, 220), "height": pick.randint(50, 180)}
                with_size = {side: size[side] for side in size if pick.random() < 0.8}
                pick.choice(adds)(**with_size)

    return fill


def complaints(obj: StyledObject, size: PanelSize) -> bool:
    """Return whether *obj* does not show each text or number whole on a panel of *size*."""
    project = ProjectContents({tag.tag_name: tag for tag in TAGS}, None, size.micro, size)
    with panel(size, PLANT_LIGHT):  # Some types ask for the open panel.
        flaws = [flaw for _, flaw in obj.text_flaws(micro=size.micro)]
        return bool(
            size_flaws(flaws)
            or (obj.whole and obj.whole.flaws)
            or obj.size_problem(obj.rect, touch=1, project=project)
            or obj.size_warning(obj.rect, touch=1)
            or obj.all_problems(project)
            or [*obj.number_warnings(project)]
        )


def tight(obj: StyledObject, size: PanelSize) -> set[str]:
    """Return a sentence for each text of *obj* that leaves no margin."""
    if not (margin := obj.grow_margin()):
        return set()
    project = ProjectContents({tag.tag_name: tag for tag in TAGS}, None, size.micro, size)
    canvas = Canvas(micro=size.micro, margin=margin)
    lower = replace(obj.rect, width=obj.rect.width - 8, height=obj.rect.height - 8)
    with panel(size, PLANT_LIGHT):
        for state in obj.states():
            obj.draw(canvas, state)
        small = replace(obj, rect=lower)
        wrong = small.size_problem(lower, touch=1, project=project) or small.all_problems(project)
    return {*canvas.flaws, *([LESS] if wrong else [])}


def letters(obj: StyledObject, size: PanelSize, less: int = 0) -> int:
    """Return `StyledObject.longest_word` of *obj* in a rectangle that is *less* pixels smaller."""
    project = ProjectContents({tag.tag_name: tag for tag in TAGS}, None, size.micro, size)
    rect = replace(obj.rect, width=obj.rect.width - less, height=obj.rect.height - less)
    with panel(size, PLANT_LIGHT):
        return replace(obj, rect=rect).longest_word(project)


LESS = "The number leaves no margin."
SEEDS = range(60)


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN, PANEL_EA3_4IN], ids=["7", "4", "micro"])
def test_no_larger_size_fits(size: PanelSize) -> None:
    larger = 0
    value_font = PLANT_LIGHT.with_fonts(small=size.small).value_font
    assert value_font is not None
    for seed in SEEDS:
        fill = random_objects(seed)
        try:
            off, before = made(fill, size)
        except AssertionError:
            continue  # An object is too small for its number, so the panel refuses the screen.
        on, after = made(fill, size, font="grow")
        assert before == after, seed
        assert [obj.rect for obj in objects(off)] == [obj.rect for obj in objects(on)], seed
        groups: dict[Font, list[tuple[Any, str]]] = {}
        for old, new in zip(objects(off), objects(on), strict=True):
            # On a C-more Micro, the label of a `text_display` with states is an object too.
            if not (new.whole and new.whole.placed.shown_label() and "_Text" not in new.name):
                for path, font in fonts_of(old).items():
                    # On a C-more Micro, the text of a tag has a KOYO font in place of the value_font.
                    font = value_font if font.name.startswith("KOYO") else font
                    groups.setdefault(font, []).append((new, path))
        for font, members in groups.items():
            found = {fonts_of(new)[path] for new, path in members}
            koyo = {each for each in found if each.name.startswith("KOYO")}
            assert len(koyo) <= 1 and len(found - koyo) <= 1, (seed, found)
            (now,) = found - koyo or koyo
            if any(complaints(new, size) for new, _ in members):
                assert now in (font, koyo_font(font)), seed
                continue
            assert now.size >= font.size, seed
            larger += now != font
            if not (next_fonts := larger_fonts(now)):
                continue
            if now != font:
                assert not any(
                    LESS in tight(new, size)
                    for new, path in members
                    if fonts_of(new)[path] not in (font, koyo_font(font))
                )
            grew = [
                with_font(
                    new,
                    path,
                    koyo_font(next_fonts[-1]) if fonts_of(new)[path] in koyo else next_fonts[-1],
                )
                for new, path in members
            ]
            assert any(
                complaints(obj, size)
                or tight(obj, size) - tight(new, size)
                or letters(obj, size, 8) < letters(new, size)
                or (LESS in tight(obj, size) and font_of(obj) != font_of(new))
                for obj, (new, _) in zip(grew, members, strict=True)
            ), (seed, now)
    assert larger > len(SEEDS) / 3


def test_the_largest_size_is_the_last_one_of_the_list() -> None:
    large = grown(lambda: buttons("I", size=(400, 300)))
    assert large == SIZES[-1] == 72


# The files


def test_grow_does_not_hide_too_many_fonts(tmp_path: Path) -> None:
    if sys.platform != "win32":
        pytest.skip("The tags of a project need Windows.")
    names = ["Arial", "Verdana", "Tahoma", "Georgia", "Times New Roman", "Courier New", "Impact"]
    names += ["Trebuchet MS", "Comic Sans MS", "Arial Black", "Kino MT"]
    looks = [(name, bold, italic) for name in names for bold in (0, 1) for italic in (0, 1)]

    def build(font: Any) -> Panel:
        with panel(PANEL_7IN, PLANT_LIGHT, tags=TAGS) as hmi:
            for number, (name, bold, italic) in enumerate(looks, 1):
                fitting = replace(
                    PLANT_LIGHT, button_font=Font(name, 12, bold=bool(bold), italic=bool(italic))
                )
                with screen(number, title_bar=False, theme=fitting), grid(3):
                    for wide in (60, 70, 90, 110, 140, 180):
                        button("Go", tag="Bit", width=wide, height=wide, font=font)
        return hmi

    write_ea9(tmp_path / "few.eap9", build(None))
    with pytest.warns(LayoutWarning, match="cannot open a file with so many"):
        write_ea9(tmp_path / "many.eap9", build("grow"))


def test_a_script_has_the_size_and_not_grow(tmp_path: Path) -> None:
    if sys.platform != "win32":
        pytest.skip("The tags of a project need Windows.")
    hmi, _ = made(lambda: in_row(*WORDS), title=True, font="grow")
    write_ea9(tmp_path / "old.eap9", hmi)
    write_script(tmp_path / "new.py", read_ea9(tmp_path / "old.eap9"), exact=True)
    code = (tmp_path / "new.py").read_text(encoding="utf-8")
    font = font_of(objects(hmi)[0])
    assert font and f'Font("Arial", {font.size}' in code
    assert "grow" not in re.sub(r"grow=\d", "", code)
