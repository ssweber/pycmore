"""Tests of `save_preview` with ``values=``, and of the page with all pictures."""

from __future__ import annotations

import html
import re
import warnings
from collections.abc import Callable
from functools import partial
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._draw import hex_color
from pycmore.screens import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA9_7IN,
    LayoutWarning,
    Panel,
    Popup,
    Screen,
    bar,
    button,
    gauge,
    lamp,
    numeric_display,
    numeric_entry,
    picture,
    screen_button,
    selector,
    slider,
    stack,
    switch,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    trend,
    valve,
    when,
)
from pycmore.tags import Tag, TagDataType

from .test_ea9_images import png

BIT = TagDataType.DISCRETE
S16, U16 = TagDataType.SIGNED_INT_16, TagDataType.UNSIGNED_INT_16
S32, FLOAT = TagDataType.SIGNED_INT_32, TagDataType.FLOATING_PT_32
BCD, STRING = TagDataType.BCD_INT_16, TagDataType.ASCII_STRING
ZEROS, LEFT = {"justify": "leading_zeros"}, {"justify": "trailing_spaces"}
COMMAS = {"comma_separator": True}
ZEROS_IN_DIGITS = {"divisions.decimals": 0, "display.justify": "leading_zeros"}
SCALED = {
    "scaling.enabled": True,
    "scaling.plc1": 0,
    "scaling.plc2": 1000,
    "scaling.display1": 0,
    "scaling.display2": 100,
}


def made(fill: Callable[[], Any], *tags: Tag, size: Any = PANEL_7IN) -> Panel:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        with Panel(size, tags=tags or None) as hmi, Screen(1, "Main", title_bar=False):
            fill()
    return hmi


def seen(hmi: Panel, folder: Path, values: Any = None, **options: Any) -> str:
    return hmi.save_preview(folder, values=values, **options)[0].read_text(encoding="utf-8")


def texts(svg: str) -> list[str]:
    """Return each text that the picture shows, with its spaces."""
    drawn = re.sub(r"<title>.*?</title>", "", svg, flags=re.DOTALL)
    return [html.unescape(each) for each in re.findall(r"<text[^>]*>(.*?)</text>", drawn)]


def area(svg: str, color: int) -> tuple[int, ...]:
    """Return the place and the size of the only rectangle with *color*."""
    ((*box, _),) = re.findall(
        rf'<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)" fill="({hex_color(color)})"/>',
        svg,
    )
    return tuple(map(int, box))


# The digits. The simulators of C-more 9.03 and of C-more Micro 4.51 showed these texts.


@pytest.mark.parametrize(
    ("data_type", "value", "digits", "decimals", "settings", "cm5", "micro"),
    [
        (S16, 72, 5, None, {}, "   72", "72"),
        (S16, -72, 5, None, {}, "   -72", "-72"),
        (S16, 72, 5, None, LEFT, "72   ", "72"),
        (S16, -72, 5, None, ZEROS, "-00072", "-00072"),
        (S16, 5, 4, 2, {}, " 0.05", "0.05"),
        (S16, 5, 4, 2, ZEROS, "00.05", "00.05"),
        (S16, 12345, 4, None, {}, "####", "2345"),
        (S16, -12345, 4, None, {}, "####", "-2345"),
        (S16, 12345, 4, 2, {}, "####", "23.45"),
        (S16, -1234, 4, None, {}, "-1234", "-1234"),
        (S32, 10005, 4, 2, {}, "####", "00.05"),
        (U16, 65535, 5, 3, {}, "65.535", "65.535"),
        (BCD, 72, 4, 1, {}, "  7.2", "7.2"),
        (FLOAT, 72.456, 7, None, {}, "     72", "72"),
        (FLOAT, 72.5, 7, None, {}, "     73", "73"),
        (FLOAT, 72.456, 7, 2, ZEROS, "00072.46", "00072.46"),
        (FLOAT, 0, 7, 2, {}, "    0.00", "0.00"),
        # A number with too many digits, or with only zeros after the point.
        (FLOAT, 12345, 4, None, {}, "    1e+04", "2345"),
        (FLOAT, 12345, 4, None, LEFT, "1e+04    ", "2345"),
        (FLOAT, 1234.5, 4, 1, {}, "    1.2e+03", "234.5"),
        (FLOAT, 999.96, 4, 1, {}, "    1.0e+03", "000.0"),
        (FLOAT, -0.04, 7, 1, {}, "       -4.0e-02", "-0.0"),
        (FLOAT, 0.01, 7, 2, {}, "       1.00e-02", "0.01"),
        (FLOAT, 0.1, 7, 1, {}, "     0.1", "0.1"),
        (FLOAT, 9999999, 7, None, {}, "9999999", "9999999"),
        (FLOAT, 1.5e9, 7, 2, {}, "       1.50e+09", "0.00"),
        (S32, -123456, 10, 2, COMMAS, "    -1,234.56", "-1,234.56"),
        (S32, 1234, 10, None, {**ZEROS, **COMMAS}, "0,000,001,234", "0,000,001,234"),
        (S16, -5, 5, None, {"prefix": "$", "suffix": "%"}, "    $-5%", "$-5%"),
        (S32, -123456, 5, None, {**COMMAS, "suffix": " l"}, "#####", "-23,456 l"),
        # A CM5 rounds a scaled number of a whole tag before it puts the point.
        (S16, 725, 5, None, SCALED, "   73", "725"),
        (S16, 725, 5, 1, SCALED, "   7.3", "72.5"),
        (S16, 1995, 5, None, SCALED, "  200", "1995"),
        (FLOAT, 725, 7, 1, SCALED, "    72.5", "725.0"),
        # Numbers near 0.
        (FLOAT, 0.4, 7, None, {}, "       4e-01", "0"),
        (FLOAT, 0.6, 7, None, ZEROS, "       6e-01", "0000001"),
        (FLOAT, 0.99, 7, None, {}, "       1e+00", "1"),
        (FLOAT, -0.4, 7, None, {}, "       -4e-01", "-0"),
        (FLOAT, -0.99, 7, None, {}, "       -1e+00", "-1"),
        (FLOAT, 0.00001, 7, 3, {}, "       1.000e-05", "0.000"),
        (S16, -4, 5, None, SCALED, "    0", "-4"),
        (S16, -6, 5, None, SCALED, "    -1", "-6"),
        (S16, -4, 5, 1, SCALED, "   0.0", "-0.4"),
        (S16, -4, 5, None, {**SCALED, **ZEROS}, "00000", "-00004"),
        (S32, -4, 10, 2, SCALED, "       0.00", "-0.04"),
        (BCD, 72, None, None, ZEROS, "0072", "0072"),
    ],
)
def test_a_number_has_the_digits_of_the_simulator(
    data_type: TagDataType,
    value: float,
    digits: int | None,
    decimals: int | None,
    settings: dict[str, Any],
    cm5: str,
    micro: str,
    tmp_path: Path,
) -> None:
    def fill(settings: dict[str, Any]) -> None:
        numeric_display("", tag="N", digits=digits, decimals=decimals, settings=settings, width=300)

    # The simulator of C-more Micro showed the number in the tag with the scaling on, and pycmore refuses it there.
    plain = {path: value for path, value in settings.items() if path not in SCALED}
    for size, given, expected in ((PANEL_4IN, settings, cm5), (PANEL_EA3_4IN, plain, micro)):
        hmi = made(partial(fill, given), Tag("N", data_type), size=size)
        svg = seen(hmi, tmp_path, {"N": value})
        assert texts(svg) == [expected]
        assert "Not shown" not in svg


@pytest.mark.parametrize(("settings", "anchor"), [({}, "end"), (LEFT, "start")])
def test_a_number_of_a_micro_stands_at_one_side(
    settings: dict[str, Any], anchor: str, tmp_path: Path
) -> None:
    hmi = made(
        lambda: numeric_display("", tag="N", settings=settings), Tag("N", S16), size=PANEL_EA3_4IN
    )
    for values in (None, {"N": 7}):
        assert f'text-anchor="{anchor}"' in seen(hmi, tmp_path, values)


def test_a_standard_object_of_a_micro_has_no_mark(tmp_path: Path) -> None:
    def fill() -> None:
        numeric_display("Speed", tag="N")
        numeric_entry("Setpoint", tag="N")
        selector("Mode", tag="N", states={1: "Hand", 2: "Auto"})
        gauge("Level", tag="N", limits=(0, 100))
        bar("Level", tag="N", limits=(0, 100))

    svg = seen(made(fill, Tag("N", S16), size=PANEL_EA3_4IN), tmp_path)
    assert "#ff00ff" not in svg and "Not shown" not in svg


def test_an_entry_shows_its_display_tag(tmp_path: Path) -> None:
    settings: Any = {"use_display_tag": True, "display_tag": "Real"}
    hmi = made(
        lambda: numeric_entry("", tag="N", settings=settings), Tag("N", S16), Tag("Real", S16)
    )
    assert [each.strip() for each in texts(seen(hmi, tmp_path, {"N": 5, "Real": 7}))] == ["7"]


@pytest.mark.parametrize(
    ("size", "value", "decimals", "marked"),
    [
        (PANEL_7IN, 72, None, False),  # Only the number of spaces before it depends on the type.
        (PANEL_7IN, 72, 1, True),
        (PANEL_7IN, 72.5, 1, False),
        (PANEL_EA3_4IN, 72, None, False),
        (PANEL_EA3_4IN, 72, 1, True),
    ],
)
def test_a_number_of_a_tag_that_nobody_knows_has_a_mark_if_the_type_changes_it(
    size: Any, value: float, decimals: int | None, marked: bool, tmp_path: Path
) -> None:
    hmi = made(lambda: numeric_display("", tag="N", decimals=decimals), size=size)
    svg = seen(hmi, tmp_path, {"N": value})
    assert ("differently for each data type. Pass Panel(tags=...)" in svg) == marked
    assert ("#ff00ff" in svg) == marked
    known = made(
        lambda: numeric_display("", tag="N", decimals=decimals), Tag("N", FLOAT), size=size
    )
    assert "#ff00ff" not in seen(known, tmp_path, {"N": value})


# The scales.


@pytest.mark.parametrize(
    ("look", "value", "expected"),
    [
        ("right", 25, (0, 0.25, 0, 1)),
        ("left", 25, (0.75, 1, 0, 1)),
        ("up", 25, (0, 1, 0.75, 1)),
        ("down", 25, (0, 1, 0, 0.25)),
        ("right", 150, (0, 1, 0, 1)),
        ("right", -20, (0, 0, 0, 1)),
    ],
)
def test_a_bar_is_as_long_as_its_number(
    look: Any, value: float, expected: tuple[float, ...], tmp_path: Path
) -> None:
    style: Any = {"track_color": 40, "bar_color": 41}
    hmi = made(
        lambda: bar("", tag="N", limits=(0, 100), look=look, settings=style, width=300, height=300),
        Tag("N", S16),
    )
    svg = seen(hmi, tmp_path, {"N": value})
    (x, y, width, height), (a, b, c, d) = (area(svg, color) for color in (40, 41))
    places = ((a - x) / width, (a + c - x) / width, (b - y) / height, (b + d - y) / height)
    assert places == pytest.approx(expected, abs=0.01)
    assert str(value) in [each.strip() for each in texts(svg)]


@pytest.mark.parametrize("look", ["circle_1", "circle_2", "circle_3", "circle_4"])
def test_a_ring_of_an_ea9_panel_shows_the_nearest_limit(look: Any, tmp_path: Path) -> None:
    """In the simulator of 6.80, the other dials show the number of the tag. In that of C-more 9.03, a ring does too."""

    def digits(size: Any, look: Any, value: int) -> str:
        plain: Any = {"divisions.tick_numbers": False}
        hmi = made(
            lambda: bar("", tag="N", limits=(0, 100), look=look, settings=plain),
            Tag("N", S16),
            size=size,
        )
        (text,) = texts(seen(hmi, tmp_path, {"N": value}))
        return text.strip()

    assert [digits(PANEL_EA9_7IN, look, value) for value in (-5, 50, 120)] == ["0", "50", "100"]
    assert digits(PANEL_7IN, look, 120) == "120"
    assert digits(PANEL_EA9_7IN, "up", 120) == "120"


def test_the_digits_of_a_gauge_have_the_color_of_the_zone_of_the_number(tmp_path: Path) -> None:
    hmi = made(
        lambda: gauge("", tag="N", limits=(0, 100), zones={"danger": (80, 100)}), Tag("N", S16)
    )
    pictures = [seen(hmi, tmp_path, {"N": value}) for value in (40, 90)]
    # The box of the digits is the last area that the gauge fills.
    colors = [re.findall(r'<rect [^>]*fill="(#\w+)"/>', svg)[-1] for svg in pictures]
    zone = re.findall(r'<polygon [^>]*fill="(#\w+)"', pictures[0])
    assert colors[0] != colors[1] and colors[1] in zone


def test_the_box_of_a_bar_to_the_left_is_as_narrow_as_its_number(tmp_path: Path) -> None:
    """In C-more's simulator, the box of a bar to the right had room for every digit."""

    def width(look: Any, value: int) -> int:
        hmi = made(lambda: bar("", tag="N", limits=(0, 100), look=look), Tag("N", S16))
        svg = seen(hmi, tmp_path, {"N": value})
        return int(re.findall(r'<g class="digits">.*?width="(\d+)"', svg, re.DOTALL)[0])

    assert width("left", 1) < width("left", 37) < width("right", 1) <= width("right", 37)


@pytest.mark.parametrize("add", [gauge, bar, slider])
def test_a_number_without_a_known_type_gets_no_mark_for_its_box(add: Any, tmp_path: Path) -> None:
    hmi = made(lambda: add("", tag="N", limits=(0, 100), settings={"divisions.decimals": 0}))
    svg = seen(hmi, tmp_path, {"N": 37})
    assert "37" in [each.strip() for each in texts(svg)]
    assert "#ff00ff" not in svg
    zeros = made(lambda: add("", tag="N", limits=(0, 100), settings=ZEROS_IN_DIGITS))
    assert "#ff00ff" in seen(zeros, tmp_path, {"N": 37})  # Each type has another number of zeros.


def test_the_handle_of_a_slider_stops_at_the_ends(tmp_path: Path) -> None:
    hmi = made(lambda: slider("", tag="N", limits=(0, 100)), Tag("N", S16))

    def handle(value: float) -> int:
        svg = seen(hmi, tmp_path, {"N": value})
        return int(re.findall(r'<rect x="(\d+)"[^>]*fill="#404040"/>', svg)[0])

    assert handle(-20) == handle(0) < handle(50) < handle(100) == handle(150)


# The states.


def test_each_object_with_a_state_shows_that_of_its_tag(tmp_path: Path) -> None:
    def fill() -> None:
        lamp("", tag="A", on="A1", off="A0")
        button("B0", tag="B", on="B1", lamp="A")
        text_display("", tag="N", states={1: "One", 2: "Two", 5: "Five"})
        valve("", opened="A", closed="B", settings={"texts": ("OPEN", "CLOSED", "MOVING")})

    hmi = made(fill, Tag("A", BIT), Tag("B", BIT), Tag("N", S16))
    shown = texts(seen(hmi, tmp_path, {"A": True, "B": 0, "N": 5}))
    assert {"A1", "B1", "Five", "OPEN"} == set(shown)
    shown = texts(seen(hmi, tmp_path, {"A": False, "B": True}, state="on"))
    assert {"A0", "B0", "Two", "CLOSED"} == set(shown)  # N has no value, so `state` decides.
    assert "MOVING" in texts(seen(hmi, tmp_path, {"A": True, "B": True}))


def test_a_number_without_a_text(tmp_path: Path) -> None:
    states = {1: "One", 2: "Two"}

    def shown(settings: Any) -> str:
        size: Any = {"width": 170, "height": 60, "settings": settings}
        hmi = made(lambda: text_display("", tag="N", states=states, **size), Tag("N", S16))
        return seen(hmi, tmp_path, {"N": 72})

    assert texts(shown({})) == []
    svg = shown({"other_number": "error_message"})
    assert texts(svg) == ["MESSAGE 72 NOT", "PROGRAMMED"]
    assert 'fill="#c6c3c6"' in svg and 'fill="#c6c3c6"' in shown({})
    assert "C-more keeps the last text for 72" in shown({"other_number": "last_text"})


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_a_selector_lights_each_button_whose_bit_is_on(size: Any, tmp_path: Path) -> None:
    def lit(hmi: Panel, values: Any) -> list[str]:
        svg = seen(hmi, tmp_path, values)
        usual = re.findall(r'<text[^>]*fill="(#\w+)"[^>]*>(.*?)</text>', svg)
        dark = {name for color, name in usual if color == "#ffffff"}
        return sorted(dark)

    words = made(
        lambda: selector("", tag="N", states={1: "A", 2: "B", 4: "C"}), Tag("N", U16), size=size
    )
    assert lit(words, {"N": 3}) == ["A", "B"]
    assert lit(words, {"N": 8}) == []
    pair = made(
        lambda: selector("", tags={"A": "A", "B": "B"}, off="Off"),
        Tag("A", BIT),
        Tag("B", BIT),
        size=size,
    )
    assert lit(pair, {"A": 1, "B": 1}) == ["A", "B"]
    assert lit(pair, {"A": 0, "B": 0}) == ["Off"]


def test_a_switch_points_at_its_value(tmp_path: Path) -> None:
    hmi = made(lambda: switch("", tag="A", on="AUTO", off="HAND"), Tag("A", BIT))
    on, off = (seen(hmi, tmp_path, {"A": value}) for value in (True, False))
    assert on == seen(hmi, tmp_path, state="on") != off == seen(hmi, tmp_path)


def test_a_picture_with_states(tmp_path: Path) -> None:
    files = {}
    for value, color in ((1, (255, 0, 0)), (2, (0, 0, 255))):
        file = tmp_path / f"{value}.png"
        file.write_bytes(png(4, 4, 8, 2, (b"\0" + bytes(color) * 4) * 4))
        files[value] = str(file)
    hmi = made(lambda: picture(tag="N", states=files), Tag("N", U16))
    first, second, none = (seen(hmi, tmp_path, {"N": value}) for value in (1, 2, 3))
    assert first == seen(hmi, tmp_path) != second
    assert "<image" in second and "<image" not in none


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
@pytest.mark.parametrize("add", [text_display, text_entry])
def test_byte_swap_changes_the_places_of_two_characters(
    size: Any, add: Any, tmp_path: Path
) -> None:
    hmi = made(
        lambda: add("", tag="Name", longest_text=10, settings={"byte_swap": True}),
        Tag("Name", STRING, data_count=20),
        size=size,
    )
    for text_of_tag, expected in (
        ("Lemon", "eLom"),
        ("Cola", "oCal"),
        ("Lemon soda", "eLom nosad"),
    ):
        assert texts(seen(hmi, tmp_path, {"Name": text_of_tag})) == [expected]


def test_a_text_with_characters_that_no_simulator_showed_has_a_mark(tmp_path: Path) -> None:
    hmi = made(
        lambda: text_display("", tag="Name", longest_text=8), Tag("Name", STRING, data_count=20)
    )
    assert "#ff00ff" not in seen(hmi, tmp_path, {"Name": "72 %"})
    for value in ("caf\xe9", "a\nb"):
        assert "#ff00ff" in seen(hmi, tmp_path, {"Name": value})


@pytest.mark.parametrize(
    ("kind", "value", "settings", "expected"),
    [
        (U16, 72, {}, "00072"),
        (BCD, 72, {}, "0072"),
        (U16, 2748, {"data_type": "hex"}, "0ABC"),
        (U16, 72, {"data_type": "octal"}, "000110"),
    ],
)
def test_the_wheels_of_a_thumbwheel_depend_on_its_tag(
    kind: TagDataType, value: int, settings: Any, expected: str, tmp_path: Path
) -> None:
    hmi = made(lambda: thumbwheel("", tag="N", settings=settings), Tag("N", kind))
    assert texts(seen(hmi, tmp_path, {"N": value})) == [*expected]


def test_what_pycmore_cannot_show_has_a_mark(tmp_path: Path) -> None:
    def marked(add: Callable[[], Any], values: Any) -> bool:
        hmi = made(add, Tag("N", S16), Tag("Real", FLOAT))
        assert "#ff00ff" not in seen(hmi, tmp_path)
        return "#ff00ff" in seen(hmi, tmp_path, values)

    states = {1: "A", 2: "B"}
    assert marked(lambda: text_lookup("", tag="N"), {"N": 1})
    assert marked(lambda: trend("", tag="Real", limits=(0, 100), minutes=10), {"Real": 7})
    # The simulator of C-more 9.03 showed all buttons as pressed for -5.
    assert marked(lambda: selector("", tag="N", states=states), {"N": -5})
    assert not marked(lambda: selector("", tag="N", states=states), {"N": 5})


@pytest.mark.parametrize("state", ["off", "on"])
def test_a_valve_or_a_selector_with_one_of_its_two_values_has_a_mark(
    state: str, tmp_path: Path
) -> None:
    def fill() -> None:
        valve("", opened="A", closed="B")
        selector("", tags={"A": "1", "B": "2"}, off="Off")

    hmi = made(fill, Tag("A", BIT), Tag("B", BIT))
    for given, missing in (("A", "B"), ("B", "A")):
        for value in (0, 1):
            svg = seen(hmi, tmp_path, {given: value}, state=state)
            assert html.unescape(svg).count(f"values= has no value for '{missing}'.") == 2
            assert svg.count("#ff00ff") == 2
    assert "#ff00ff" not in seen(hmi, tmp_path, {"A": 1, "B": 0}, state=state)
    assert "#ff00ff" not in seen(hmi, tmp_path, state=state)


def test_the_value_of_visible_and_that_of_the_object_belong_together(tmp_path: Path) -> None:
    hmi = made(lambda: lamp("", tag="A", visible="B"), Tag("A", BIT), Tag("B", BIT))
    for given, missing in (("A", "B"), ("B", "A")):
        svg = seen(hmi, tmp_path, {given: 1})
        assert "#ff00ff" in svg and f"no value for '{missing}'." in html.unescape(svg)
    assert "#ff00ff" not in seen(hmi, tmp_path, {"A": 1, "B": 1})


def test_a_number_that_scaling_makes_too_large_has_a_mark(tmp_path: Path) -> None:
    settings: Any = {**SCALED, "scaling.plc2": 1}

    def fill() -> None:
        numeric_display("", tag="N", settings=settings)

    hmi = made(fill, Tag("N", FLOAT))
    assert "scaling makes it too large" in seen(hmi, tmp_path, {"N": 3e38})
    assert "#ff00ff" not in seen(hmi, tmp_path, {"N": 3e30})


def test_a_picture_without_the_state_of_its_tag(tmp_path: Path) -> None:
    file = tmp_path / "1.png"
    file.write_bytes(png(4, 4, 8, 2, (b"\0" + bytes(12)) * 4))

    def svg(**settings: Any) -> str:
        more: Any = {"settings": settings} if settings else {}
        return seen(
            made(lambda: picture(tag="N", states={1: str(file)}, **more), Tag("N", U16)),
            tmp_path / "new",
            {"N": 9},
        )

    assert "#ff00ff" not in svg() and "<image" not in svg()  # C-more shows nothing.
    assert "#ff00ff" in svg(other_value="last_picture")
    assert "#ff00ff" in svg(other_value="error_message")


@pytest.mark.parametrize(
    ("other", "value", "one", "two"),
    [
        (partial(text_display, "", tag="N", longest_text=8), "abc", "tag of", "tag of DynamicText"),
        (partial(text_display, "", tag="N", longest_text=8), 3, "tag of", "tag of DynamicText"),
        (partial(lamp, "", tag="N"), 1, "tag of", "tag of IndicatorLight"),
    ],
)
def test_two_uses_that_need_two_types_of_tag_are_an_error(
    other: Any, value: Any, one: str, two: str, tmp_path: Path
) -> None:
    def fill() -> None:
        numeric_display("", tag="N")
        other()

    with pytest.raises(
        ValueError, match=f"fits both {one} NumericDisplay .* and {two} .*Use another"
    ):
        seen(made(fill), tmp_path / "new", {"N": value})
    assert not (tmp_path / "new").exists()


def test_a_condition_and_a_text_cannot_have_one_tag(tmp_path: Path) -> None:
    def fill() -> None:
        text_display("", tag="N", longest_text=8)
        text("High", visible=when("N", ">", 1))

    with pytest.raises(
        ValueError, match=r"tag of DynamicText .* and visibility\.tag of StaticText "
    ):
        seen(made(fill), tmp_path, {"N": 3})


def test_the_screen_below_an_open_popup_has_a_mark(tmp_path: Path) -> None:
    with Panel(PANEL_7IN, tags=[Tag("Open", BIT)]) as hmi:
        with Screen(1, "Main"):
            text("Ready")
        with Popup(101, "Pump", tag="Open", over=["Main"]):
            text("Pump")
    below = [
        hmi.save_preview(tmp_path, values={"Open": n})[0].read_text(encoding="utf-8")
        for n in (0, 1)
    ]
    assert ["This window is open. It has its own picture." in svg for svg in below] == [False, True]
    assert ["#ff00ff" in svg for svg in below] == [False, True]


def test_a_text_and_the_digits_of_a_thumbwheel(tmp_path: Path) -> None:
    def fill() -> None:
        text_display("", tag="Name", longest_text=8, width=100)
        thumbwheel("", tag="N", digits=4)

    hmi = made(fill, Tag("Name", STRING, data_count=20), Tag("N", U16))
    assert texts(seen(hmi, tmp_path, {"Name": "Lemon", "N": 72})) == ["Lemon", *"0072"]
    long = seen(hmi, tmp_path, {"Name": "Lemon soda with ice", "N": 12345})
    assert "#ff0000" in long and texts(long)[-4:] == [*"2345"]
    assert "Text" not in texts(seen(hmi, tmp_path, {"Name": ""}))


# What shows.


def _pump() -> Panel:
    def fill() -> None:
        with stack():
            lamp("", tag="Fault", on="FAULT", visible="Fault")
            lamp("", tag="Manual", on="MANUAL", visible="Manual")
            lamp("", tag="Run", on="RUN", off="STOP")
        text("Too fast", visible=when("Speed", ">", 100))

    bits = [Tag(name, BIT) for name in ("Fault", "Manual", "Run")]
    return made(fill, *bits, Tag("Speed", S16))


@pytest.mark.parametrize(
    ("values", "expected", "blue"),
    [
        ({"Fault": 0, "Manual": 0, "Run": 1, "Speed": 101}, ["RUN", "Too fast"], False),
        # The object on top comes last in the picture.
        ({"Fault": 1, "Manual": 1, "Run": 0, "Speed": 100}, ["STOP", "MANUAL", "FAULT"], False),
        ({"Fault": 0, "Manual": 0}, ["STOP", "Too fast"], False),
        ({"Fault": 0}, ["STOP", "Too fast"], True),
        ({"Run": 1}, ["RUN", "Too fast"], True),
    ],
)
def test_only_what_shows_is_in_the_picture(
    values: Any, expected: list[str], blue: bool, tmp_path: Path
) -> None:
    svg = seen(_pump(), tmp_path, values)
    assert texts(svg) == expected
    assert ("#0060ff" in svg) == blue == ("values= does not say whether they show" in svg)


def test_a_stack_whose_lowest_object_is_hidden(tmp_path: Path) -> None:
    def fill() -> None:
        with stack():
            for name in ("A", "B", "C"):
                lamp("", tag=name, on=name, off=name, visible=name)

    hmi = made(fill, *(Tag(name, BIT) for name in "ABC"))
    assert texts(seen(hmi, tmp_path, {"C": 0})) == ["B"]
    assert texts(seen(hmi, tmp_path, {"B": 0, "C": 0})) == ["A"]
    assert texts(seen(hmi, tmp_path, {"A": 0, "B": 0, "C": 0})) == []


def test_a_popup_and_the_screen_below_it_show_the_values(tmp_path: Path) -> None:
    with Panel(PANEL_7IN, tags=[Tag("N", S16), Tag("Open", BIT)]) as hmi:
        with Screen(1, "Main"):
            numeric_display("", tag="N")
            screen_button("Pump", to="Pump")
        with Popup(101, "Pump", tag="Open"):
            numeric_display("", tag="N")
    svg = hmi.save_preview(tmp_path, values={"N": 7})[1].read_text(encoding="utf-8")
    assert [each.strip() for each in texts(svg)].count("7") == 2


# The names and the values.


def test_names_follow_the_rules_of_tags(tmp_path: Path) -> None:
    tag = Tag("Pump_Run", BIT)

    def shown(size: Any, key: Any) -> list[str]:
        hmi = made(lambda: lamp("", tag=tag, on="RUN", off="STOP"), tag, size=size)
        return texts(seen(hmi, tmp_path, {key: True}))

    assert shown(PANEL_7IN, "Pump_Run") == shown(PANEL_7IN, tag) == ["RUN"]
    assert shown(PANEL_EA3_4IN, "PUMP_RUN") == ["RUN"]
    with pytest.raises(ValueError, match=r"has 'PUMP_RUN'.* Did you mean 'Pump_Run'\?"):
        shown(PANEL_7IN, "PUMP_RUN")


@pytest.mark.parametrize(
    ("tag", "value", "reason"),
    [
        ("Word", 72.5, 'Or pass what the operator reads, Decimal("72.5").'),
        ("Word", "72.5", 'without quotes. Or pass what the operator reads, Decimal("72.5").'),
        ("Word", 40000, "Pass a whole number, -32768 to 32767."),
        ("Word", True, "only for a Discrete tag"),
        ("Word", "72", "only an Ascii_String tag holds one"),
        ("Word", None, "Pass True, False, a number or a text."),
        ("Bit", 2, "Pass a whole number, 0 to 1."),
        ("Word", float("nan"), "Pass True, False, a number or a text."),
        ("Real", 1e39, "The number is too large for the tag."),
        ("Name", 5, "The tag holds a text. Pass a text."),
        ("Name", "x" * 21, "the tag holds 20"),
        ("Unknown", "a", "only an Ascii_String tag holds one"),
    ],
)
def test_a_value_that_the_tag_cannot_have(
    tag: str, value: Any, reason: str, tmp_path: Path
) -> None:
    known = [
        Tag("Word", S16),
        Tag("Bit", BIT),
        Tag("Real", FLOAT),
        Tag("Name", STRING, data_count=20),
    ]

    def fill() -> None:
        for name in ("Word", "Real"):
            numeric_display("", tag=name)
        lamp("", tag="Bit")
        text_display("", tag="Name")

    hmi = made(lambda: numeric_display("", tag=tag)) if tag == "Unknown" else made(fill, *known)
    with pytest.raises(ValueError, match=re.escape(reason)) as caught:
        hmi.save_preview(tmp_path / "new", values={tag: value, "Wrong": 1})
    assert len(str(caught.value).splitlines()) == 2  # One line for each mistake.
    assert not (tmp_path / "new").exists()


def test_a_micro_has_one_tag_for_all_capitals(tmp_path: Path) -> None:
    def fill() -> None:
        lamp("", tag="Pump_Run", on="RUN 1", off="STOP 1")
        lamp("", tag="PUMP_RUN", on="RUN 2", off="STOP 2")

    hmi = made(fill, size=PANEL_EA3_4IN)
    assert texts(seen(hmi, tmp_path, {"pump_run": True})) == ["RUN 1", "RUN 2"]
    assert texts(seen(hmi, tmp_path, {"pump_run": 0, "Pump_Run": False})) == ["STOP 1", "STOP 2"]
    with pytest.raises(ValueError, match=r"^values has two values for 'PUMP_RUN'\. Pass one\.$"):
        seen(hmi, tmp_path, {"Pump_Run": True, "PUMP_RUN": False})


def test_a_tag_and_its_name_have_one_value(tmp_path: Path) -> None:
    tag = Tag("A", BIT)
    hmi = made(lambda: lamp("", tag="A", on="RUN", off="STOP"), tag)
    assert texts(seen(hmi, tmp_path, {tag: 1, "A": True})) == ["RUN"]
    with pytest.raises(ValueError, match="values has two values for 'A'"):
        seen(hmi, tmp_path, {tag: 1, "A": 0})


@pytest.mark.parametrize("values", [[("A", 1)], "A", 5])
def test_values_is_a_dict(values: Any, tmp_path: Path) -> None:
    with pytest.raises(
        ValueError, match=r"^values is .*\. Pass a dict with the value of each tag\.$"
    ):
        seen(made(lambda: lamp("", tag="A")), tmp_path, values)


@pytest.mark.parametrize(
    ("add", "good", "wrong", "reason"),
    [
        (lamp, (0, 1, True), (2, 0.5), "Pass a whole number, 0 to 1."),
        (
            partial(selector, states={1: "A", 2: "B"}),
            (-(2**31), 2**32 - 1, 3.0),
            (2**32, 2.5),
            "Pass a whole number, -2147483648 to 4294967295.",
        ),
        (partial(text_display, longest_text=8), ("x" * 200,), (5,), "Pass a text."),
        (numeric_display, (72, -7, 0.5, 3e38), (1e39,), "The number is too large for the tag."),
        (numeric_display, (0,), (True,), "Pass a number or a text that fits the tag."),
    ],
)
def test_a_tag_that_nobody_knows_can_have_the_values_of_its_types(
    add: Any, good: Any, wrong: Any, reason: str, tmp_path: Path
) -> None:
    hmi = made(lambda: add("", tag="N"))
    for value in good:
        seen(hmi, tmp_path, {"N": value})
    for value in wrong:
        with pytest.raises(ValueError, match=re.escape(reason)):
            seen(hmi, tmp_path, {"N": value})


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_a_value_changes_only_the_objects_of_its_tag(size: Any, tmp_path: Path) -> None:
    def fill() -> None:
        numeric_display("", tag="N")
        lamp("", tag="A")
        bar("", tag="M", limits=(0, 100))
        lamp("", tag="Other")

    hmi = made(fill, Tag("N", S16), Tag("M", S16), Tag("A", BIT), Tag("Other", BIT), size=size)
    before, after = (
        re.findall(r"<g>.*?</g>", seen(hmi, tmp_path, values), re.DOTALL)
        for values in (None, {"Other": True})
    )
    assert [a == b for a, b in zip(before, after, strict=True)].count(False) == 1


# The page.


class _Page(HTMLParser):
    def __init__(self, code: str) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.links: list[str] = []
        self.feed(code)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        self.links += [v or "" for k, v in attrs if k in ("src", "href", "xlink:href")]


def test_the_page_has_each_screen_with_its_warnings(tmp_path: Path) -> None:
    with pytest.warns(LayoutWarning), Panel(PANEL_4IN) as hmi:
        with Screen(7, "First & <best>"):
            text("Ready")
        with Screen(2, "Second"):
            text("W" * 80, width=200)
    paths = hmi.save_preview(tmp_path)
    assert [path.name for path in paths] == ["7 - First & _best_.svg", "2 - Second.svg"]
    code = (tmp_path / "index.html").read_text(encoding="utf-8")
    places = [code.index("<h2>7 First &amp; &lt;best&gt;</h2>"), code.index("<h2>2 Second</h2>")]
    assert places == sorted(places)
    assert all(path.read_text(encoding="utf-8") in code for path in paths)
    (warning,) = hmi.warnings
    # The heading has the screen already, and the picture comes before the warnings.
    start = 'Screen 2 "Second": '
    assert warning.startswith(start)
    item = html.escape(warning.removeprefix(start))
    assert code.index("<svg", places[1]) < code.index(f"<li>{item} <small>")
    assert re.search(r"<small>test_ea9_preview_values\.py:\d+</small></li>\n</ul>", code)
    page = _Page(code)
    assert "script" not in page.tags and page.links == []
    assert 'name="viewport"' in code
    # A warning with a long path does not make the page wider than a phone.
    assert "li { overflow-wrap: anywhere;" in code


def test_the_page_names_a_file_without_its_folder(tmp_path: Path) -> None:
    def add() -> None:
        text("Ready", at=(10, 10, 100, 40))
        text("Low", at=(60, 20, 100, 40))

    # Each warning names the line that calls the function.
    with pytest.warns(LayoutWarning), Panel(PANEL_4IN) as hmi, Screen(7, "First"):
        add()
    assert all(str(Path(__file__).parent) in each for each in hmi.warnings)
    hmi.save_preview(tmp_path)
    code = (tmp_path / "index.html").read_text(encoding="utf-8")
    items = re.findall("<li>(.*)</li>", code)
    assert len(items) == len(hmi.warnings) > 0
    assert Path(__file__).name in items[0] and Path(__file__).parent.name not in "".join(items)


def test_only_a_page_of_pycmore_is_replaced(tmp_path: Path) -> None:
    index = tmp_path / "index.html"
    hmi = made(lambda: text("Ready"))
    hmi.save_preview(tmp_path)
    index.write_text(index.read_text(encoding="utf-8") + "old", encoding="utf-8")
    hmi.save_preview(tmp_path)
    assert not index.read_text(encoding="utf-8").endswith("old")
    index.write_bytes(b"<h1>caf\xe9</h1>")
    with pytest.warns(UserWarning, match=r"index\.html is not from pycmore"):
        (path,) = hmi.save_preview(tmp_path)
    assert path.is_file() and index.read_bytes() == b"<h1>caf\xe9</h1>"
