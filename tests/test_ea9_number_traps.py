"""Check the warnings about a number or a text that C-more shows or writes wrong, or does not show at all.

`tests/test_simulator_numbers_live.py` shows most of these cases in the simulators of C-more 9.03 and of the EA9 editor.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._number_formats import bcd_state
from pycmore.ea9._object import StyledObject
from pycmore.ea9._panels import EA9_PANELS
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
    button,
    clock,
    lamp,
    numeric_display,
    numeric_entry,
    picture,
    row,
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
        assert "it shows nothing for 60." in said(size, _states(kind, tmp_path, 1, 60), bcd)
        assert "BCD" not in said(size, _states(kind, tmp_path, *range(10)), bcd)
        assert "BCD" not in said(size, both, whole)
        assert "BCD" not in said(size, both)  # Nobody knows the type.
    few = _states(kind, tmp_path, 1, 10)
    assert "BCD" not in said(CM5, few, bcd)
    assert "it shows nothing for 10." in said(EA9, few, bcd)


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
MINUS = "-12 writes another number"
PAIRS = [
    # The tag, the display tag, the decimals, and the warning on a CM5 or an EA9 panel and on a C-more Micro.
    (T.FLOATING_PT_32, T.SIGNED_INT_16, 1, FLOATS, FLOATS),
    (T.UNSIGNED_INT_32, T.FLOATING_PT_32, 1, FLOATS, FLOATS),
    (T.FLOATING_PT_32, T.SIGNED_INT_16, 0, None, None),
    (T.SIGNED_INT_16, T.FLOATING_PT_32, 0, None, None),
    (T.UNSIGNED_INT_16, T.FLOATING_PT_32, 0, None, MINUS),
    (T.BCD_INT_16, T.FLOATING_PT_32, 0, None, MINUS),
    (T.UNSIGNED_INT_16, T.BCD_INT_16, 0, LETTERS, None),
    (T.UNSIGNED_INT_32, T.BCD_INT_32, 1, LETTERS, None),
    (T.BCD_INT_16, T.UNSIGNED_INT_16, 1, None, None),
    (T.SIGNED_INT_16, T.BCD_INT_16, 1, None, None),
    (T.SIGNED_INT_16, T.UNSIGNED_INT_16, 1, None, None),
    (T.FLOATING_PT_32, T.FLOATING_PT_32, 1, None, None),
]


@pytest.mark.parametrize(("tag", "display_tag", "decimals", "large", "micro"), PAIRS)
def test_two_tags_that_the_simulators_mix_up_get_a_warning(
    tag: T, display_tag: T, decimals: int, large: str | None, micro: str | None
) -> None:
    tags = Tag("N", tag), Tag("Shown", display_tag)

    def fill() -> None:
        settings: Any = {"use_display_tag": True, "display_tag": "Shown"}
        numeric_entry("N", tag="N", decimals=decimals, settings=settings)

    for size, wanted in ((CM5, large), (EA9, large), (MICRO, micro)):
        found = said(size, fill, *tags)
        assert [each for each in (FLOATS, LETTERS, MINUS) if each in found] == [
            each for each in (wanted,) if each
        ]
        assert not any(each in said(size, fill) for each in (FLOATS, LETTERS, MINUS))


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

EMPTY = "In the simulator of the EA9 editor, it is empty then"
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
}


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


def test_only_the_ea9_panels_have_higher_objects(monkeypatch: pytest.MonkeyPatch) -> None:
    def heights(size: Any) -> list[int]:
        found = []
        for name, add in ADDS.items():
            if size.micro and name in ("thumbwheel", "clock"):
                continue  # A C-more Micro has neither.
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
        for cls in (StyledObject, Thumbwheel):
            monkeypatch.setattr(cls, "ea9_height", lambda self: 200)
        after = [heights(size) for size in (*sizes, *EA9_PANELS.values())]
    assert after[: len(sizes)] == before[: len(sizes)]
    assert all(height == 200 for each in after[len(sizes) :] for height in each)
