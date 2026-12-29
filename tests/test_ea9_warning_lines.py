"""Tests of the form of the warnings: the short lines that Python prints, the tables and the page."""

from __future__ import annotations

import copy
import os
import pickle
import re
import runpy
import subprocess
import sys
import warnings
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _warned
from pycmore.ea9._blocks import LayoutError, LayoutWarning
from pycmore.ea9._warned import KINDS, near
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    Panel,
    box,
    button,
    grid,
    group,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    popup,
    row,
    screen,
    thumbwheel,
    trend,
    when,
)
from pycmore.ea9.micro import write_micro
from pycmore.ea9.project import write_ea9
from pycmore.ea9.read import read_ea9
from pycmore.tags import Tag

NUMBERS = ("Signed_int_16", "Signed_int_32", "Unsigned_int_16", "Unsigned_int_32")
NUMBERS = (*NUMBERS, "BCD_int_16", "BCD_int_32", "Floating_PT_32")
TAGS = [
    *(Tag(name, name) for name in NUMBERS),
    *(Tag(f"Level_{n}", "Signed_int_16") for n in range(30)),
    *(Tag(f"Bit_{n}", "Discrete") for n in range(30)),
    Tag("Point", "Unsigned_int_16"),
]
SCALED = {
    "scaling.enabled": True,
    "scaling.plc1": 0,
    "scaling.plc2": 4000,
    "scaling.display1": 0,
    "scaling.display2": 100,
}
BY_TAG = {"use_decimal_point_tag": True, "decimal_point_tag": "Point"}
END = "None of them stops pycmore. save_preview() explains each one in index.html."


def said(*screens: Callable[[], Any], size: Any = PANEL_7IN) -> tuple[list[str], tuple[str, ...]]:
    """Return the lines that Python prints about a panel with *screens*, and `Panel.warnings`."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(size, tags=TAGS) as hmi:
            for number, fill in enumerate(screens, 1):
                with screen(number, f"S{number}"):
                    fill()
    assert len(caught) <= 1
    return [line for each in caught for line in str(each.message).splitlines()], hmi.warnings


def found_lines(lines: list[str]) -> list[str]:
    """Return the lines about objects in *lines*, without their places and the place of the call."""
    found = [re.sub(r"^\S.*?:\d+: ", "", line) for line in lines if re.match(r"\S.*:\d+: ", line)]
    return [re.sub(r" \(called from [^()]*\)$", "", line) for line in found]


# The ranges


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_6IN], ids=["cm5", "micro"])
@pytest.mark.parametrize(
    ("tag", "options", "shows", "holds"),
    [
        ("Signed_int_16", {"digits": 2}, "-99 to 99", "-32768 to 32767"),
        ("Signed_int_32", {"digits": 4}, "-9999 to 9999", "-2147483648 to 2147483647"),
        ("Unsigned_int_16", {"digits": 3}, "0 to 999", "0 to 65535"),
        ("Unsigned_int_32", {"digits": 3}, "0 to 999", "0 to 4294967295"),
        ("BCD_int_16", {"digits": 3}, "0 to 999", "0 to 9999"),
        ("BCD_int_32", {"digits": 3}, "0 to 999", "0 to 99999999"),
        ("Floating_PT_32", {"digits": 4, "decimals": 1}, "-999.9 to 999.9", "any number"),
        ("Signed_int_16", {"digits": 3, "decimals": 1}, "-99.9 to 99.9", "-3276.8 to 3276.7"),
        ("Signed_int_16", {"digits": 2, "decimals": 2}, "-0.99 to 0.99", "-327.68 to 327.67"),
        ("Unsigned_int_16", {"digits": 3, "decimals": 1}, "0.0 to 99.9", "0.0 to 6553.5"),
        ("BCD_int_16", {"digits": 3, "decimals": 2}, "0.00 to 9.99", "0.00 to 99.99"),
        # A tag sets the point, so nobody knows the numbers here.
        ("Signed_int_16", {"digits": 2, "settings": BY_TAG}, "2 digits", "up to 5 digits"),
    ],
)
def test_the_table_has_the_range_of_the_object_and_of_its_tag(
    size: Any, tag: str, options: dict[str, Any], shows: str, holds: str
) -> None:
    lines, (text,) = said(lambda: numeric_display("N", tag=tag, **options), size=size)
    assert found_lines(lines) == [f'digits  "N" shows {shows}, its tag can hold {holds}']
    digits = options["digits"]
    assert f"shows {digits} of the " in text


def test_a_scaled_number_has_the_range_of_its_scaling() -> None:
    def fill() -> None:
        numeric_display("N", tag="Signed_int_16", digits=2, settings=SCALED)

    (line,) = found_lines(said(fill)[0])
    assert line == 'digits  "N" shows -99 to 99, its scaling goes from 0 to 100'
    # A C-more Micro can put the point into the scaled number, so only the digits are known.
    (line,) = found_lines(said(fill, size=PANEL_EA3_6IN)[0])
    assert line == 'digits  "N" shows 2 digits, its scaling needs up to 3 digits'


def test_a_row_says_where_the_number_comes_from_and_what_helps() -> None:
    """The object can show another tag than its own, or a scaled number, or have its digits in settings=."""

    def fill() -> None:
        numeric_entry("Own", tag="Level_1", digits=2)
        numeric_entry("Set", tag="Level_2", settings={"total_digits": 2})
        other = {"use_display_tag": True, "display_tag": "Unsigned_int_16"}
        numeric_entry("Other", tag="Level_3", digits=2, settings=other)
        numeric_display("Scaled", tag="Level_4", digits=2, settings=SCALED)

    lines, texts = said(fill)
    (table,) = (text for text in texts if text.startswith("4 numbers"))
    rows = [re.split("  +", line.strip())[1:] for line in table.splitlines()[2:6]]
    assert rows == [
        ["Own", "-99 to 99", "-32768 to 32767", "digits=5"],
        ["Set", "-99 to 99", "-32768 to 32767", '"total_digits": 5 in settings'],
        ["Other", "0 to 99", "0 to 65535 (Unsigned_int_16)", "digits=5"],
        ["Scaled", "-99 to 99", "0 to 100 (scaling)", "digits=3"],
    ]
    other = 'digits  "Other" shows 0 to 99, Unsigned_int_16 can hold 0 to 65535'
    assert other in found_lines(lines)
    printed = " ".join(" ".join(lines).split())
    assert 'If "total_digits" is in settings=, pass a higher number there.' in printed


@pytest.mark.parametrize(
    ("tag", "form", "digits", "shows", "holds"),
    [
        ("Unsigned_int_16", None, 2, "0 to 99", "0 to 65535"),
        ("BCD_int_16", None, 2, "0 to 99", "0 to 9999"),
        ("Unsigned_int_16", "hex", 2, "0 to FF in hexadecimal", "0 to FFFF in hexadecimal"),
        ("Unsigned_int_16", "octal", 3, "0 to 777 in octal", "0 to 177777 in octal"),
    ],
)
def test_a_thumbwheel_has_its_range(
    tag: str, form: str | None, digits: int, shows: str, holds: str
) -> None:
    settings: Any = {"data_type": form} if form else {}
    lines, _ = said(lambda: thumbwheel("N", tag=tag, digits=digits, settings=settings))
    assert found_lines(lines) == [f'digits  "N" shows {shows}, its tag can hold {holds}']


# The tables in `Panel.warnings`


def digits(label: str, n: int = 0, **options: Any) -> None:
    numeric_display(label, tag=f"Level_{n}", digits=2, **options)


def test_a_table_over_two_screens_names_the_screens() -> None:
    first = test_a_table_over_two_screens_names_the_screens.__code__.co_firstlineno
    with warnings.catch_warnings(), panel(PANEL_7IN, tags=TAGS) as hmi:
        warnings.simplefilter("ignore")
        with screen(1, "Main"):
            numeric_display("Speed", tag="Level_1", digits=2)
        with screen(2, "Set"):
            numeric_entry("Limit", tag="Unsigned_int_16", digits=3)
    (table,) = hmi.warnings
    assert table.splitlines() == [
        "2 numbers can be longer than their display shows.",
        "  line  screen  object  shows      tag can hold     to show more",
        f"  {first + 5:>4}  1 Main  Speed   -99 to 99  -32768 to 32767  digits=5",
        f"  {first + 7:>4}  2 Set   Limit   0 to 999   0 to 65535       digits=5",
        "  A longer number shows as #### or with an exponent.",
        '  Fine if the PLC never goes past "shows". Otherwise pass what "to show more" has.',
        "  To end this on a numeric_display, pass limits= with the real range.",
    ]


def test_the_advice_about_limits_is_only_for_a_display() -> None:
    def entries() -> None:
        numeric_entry("A", tag="Level_1", digits=2)
        numeric_entry("B", tag="Level_2", digits=2)

    lines, (table,) = said(entries)
    assert "limits=" not in table and "limits=" not in "\n".join(lines)


def test_one_object_has_a_sentence_and_no_table() -> None:
    _, (text,) = said(lambda: digits("Speed"))
    assert "\n" not in text
    assert "shows 2 of the 5 digits that its tag can have." in text


def test_the_lines_of_two_files_name_each_file(tmp_path: Path) -> None:
    path = tmp_path / "tiles.py"
    path.write_text(
        "from pycmore.screens import numeric_display\n"
        "def tile():\n"
        "    numeric_display('Other', tag='Level_2', digits=2)\n",
        encoding="utf-8",
    )
    tile = runpy.run_path(str(path))["tile"]

    def fill() -> None:
        digits("Here", 1)
        tile()

    lines, (table,) = said(fill)
    assert sum(near(__file__) in line and '"Here"' in line for line in lines) == 1
    assert sum(near(str(path)) in line and '"Other"' in line for line in lines) == 1
    here, other = (line for line in table.splitlines() if "-99 to 99" in line)
    assert "test_ea9_warning_lines.py:" in here and "tiles.py:3" in other


def test_a_loop_and_a_popup_have_one_row_for_each_object() -> None:
    with warnings.catch_warnings(), panel(PANEL_7IN, tags=TAGS) as hmi:
        warnings.simplefilter("ignore")
        with screen(1, "Main"), row():
            for n in range(3):
                numeric_display("Speed", tag=f"Level_{n}", digits=2)
        with popup(2, "Window", tag="Bit_1", over=1):
            numeric_display("Level", tag="Level_9", digits=2)
    table = next(text for text in hmi.warnings if text.startswith("4 numbers"))
    rows = [re.split("  +", line.strip()) for line in table.splitlines() if "-99 to 99" in line]
    assert [each[1:3] for each in rows] == [
        ["1 Main", "Speed"],
        ["1 Main", "Speed (call 2)"],
        ["1 Main", "Speed (call 3)"],
        ["2 Window", "Level"],
    ]


# The lines that Python prints


def many_kinds() -> None:
    lamp("Wide", tag="Bit_1", width=900)
    button("Small", tag="Bit_2", at=(500, 300, 50, 50))
    digits("Speed", 1, at=(100, 300, 200, 60))
    button("Lower", tag="Bit_3", at=(300, 200, 100, 60))
    button("Upper", tag="Bit_4", at=(350, 200, 100, 60))
    button("Mode", tag="Bit_5", action="toggle", at=(600, 100, 100, 60))
    button("Go", tag="Bit_6", at=(100, 100, 100, 60))
    button("Clear", tag="Bit_6", at=(100, 200, 100, 60))


def test_the_kinds_are_in_order_and_each_advice_comes_once() -> None:
    lines, texts = said(many_kinds)
    kinds = [line.split()[0] for line in found_lines(lines)]
    assert kinds == sorted(kinds, key=[*KINDS].index)
    assert {"tags", "press", "overlap", "digits", "small", "layout"} <= {*kinds}
    # The advice follows after an empty line, in the same order.
    start, stop = (n for n, line in enumerate(lines) if not line)
    advice = [line.split()[0] for line in lines[start + 1 : stop] if not line.startswith(" ")]
    assert advice == [*dict.fromkeys(kinds)]
    assert lines[-1] == f"Found {len(kinds)} warnings. {END}"
    assert lines[0] == "Please check these lines:"
    # One text for each warning, with what the short line leaves out.
    assert len(texts) == len(kinds)


def test_no_line_has_a_path_twice_or_is_a_line_of_code() -> None:
    lines, _ = said(many_kinds)
    for line in lines:
        assert line.count("test_ea9_warning_lines.py") <= 1
        assert "button(" not in line and "^" not in line
        assert len(line) <= 160


def test_a_long_list_ends_and_never_leaves_out_a_stop() -> None:
    def fill() -> None:
        with grid(6):
            # Each line of code gives a line of its own, so each button is in a line of its own here.
            for n in range(24):
                role = "stop" if n == 20 else "secondary"
                code = compile(
                    "\n" * n + "button(f'B{n}', tag=f'Bit_{n}', role=role, width=80, height=30)",
                    __file__,
                    "exec",
                )
                exec(code, globals() | {"n": n, "role": role})

    lines, texts = said(fill)
    small = [line for line in found_lines(lines) if line.startswith("small")]
    assert len(small) == _warned._MOST  # noqa: SLF001
    assert any('"B20"' in line for line in small)
    assert "14 more like these." in "\n".join(lines)
    assert "index.html" in lines[-1] and lines[-1].startswith("Found 24 warnings.")
    (table,) = texts
    assert table.count("80 x 30") == 24


STOPS = [Tag(f"{name}_{n}", "Discrete") for n in range(24) for name in ("Go", "Halt")]


@pytest.mark.parametrize("above", [True, False])
@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_6IN], ids=["cm5", "micro"])
def test_each_stop_that_another_object_covers_is_in_a_list(size: Any, above: bool) -> None:
    """With *above*, a button lies above each Stop. Otherwise one large lamp does."""

    def fill() -> None:
        for n in range(14):
            place = (n % 7 * 45, n // 7 * 60, 40, 50)
            code = f"button('Stop {n}', tag='Halt_{n}', role='stop', action='set_off', at={place})"
            exec(compile("\n" * n + code, __file__, "exec"), globals())
            if above:
                code = f"button('Go {n}', tag='Go_{n}', at={place})"
                exec(compile("\n" * (20 + n) + code, __file__, "exec"), globals())
        if not above:
            lamp("Big", tag="Go_0", at=(0, 0, 320, 120))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(size, tags=STOPS), screen(1, "Main", title_bar=False):
            fill()
    lines = found_lines(str(caught[0].message).splitlines())
    # On a C-more Micro, 40 pixels are enough for a finger.
    for kind in ("stop", "overlap", *["small"] * (size is PANEL_7IN)):
        own = "\n".join(line for line in lines if line.startswith(kind))
        assert [n for n in range(14) if f'"Stop {n}"' not in own] == []


def test_a_stop_in_a_group_has_a_line_below_a_box_that_hides_nothing() -> None:
    def fill() -> None:
        with group("Pump", at=(0, 40, 200, 190)):
            button("Halt", tag="Bit_1", role="stop", action="set_off", grow=1)
            button("Go", tag="Bit_2", action="set_on", grow=1)
        box(at=(0, 40, 250, 195), settings={"fill": False})

    lines = found_lines(said(fill, size=PANEL_EA3_6IN)[0])
    assert not any(line.startswith("stop") for line in lines)
    assert [line for line in lines if '"Halt" is a Stop, and lies below another object' in line]


def test_the_stops_of_a_loop_in_a_group_are_counted() -> None:
    def fill() -> None:
        with group("Pumps", at=(0, 30, 300, 145)):
            for n in range(3):
                button(f"Halt {n}", tag=f"Bit_{n}", role="stop", action="set_off", grow=1)
        box(at=(0, 30, 310, 148), settings={"fill": False})

    lines = found_lines(said(fill, size=PANEL_EA3_6IN)[0])
    (line,) = [line for line in lines if "is a Stop, and lies below" in line]
    assert line.endswith('"Halt 0" is a Stop, and lies below another object (2 more like it)')


@pytest.mark.parametrize(
    ("size", "form"),
    [(PANEL_7IN, "(2 more like it)"), (PANEL_EA3_6IN, "3 of them)")],
    ids=["cm5", "micro"],
)
def test_objects_with_one_name_and_one_line_are_counted(size: Any, form: str) -> None:
    def fill() -> None:
        for n in range(3):
            button("Halt", tag=f"Bit_{n}", role="stop", action="set_off", at=(70 * n, 0, 60, 60))
        lamp("Big", tag="Bit_4", at=(0, 0, 220, 120))

    lines = found_lines(said(fill, size=size)[0])
    (line,) = [line for line in lines if line.startswith("overlap")]
    assert '"Halt" (line ' in line
    assert form in line


def test_a_list_counts_the_objects_that_it_leaves_out() -> None:
    def fill() -> None:
        for name in "DABC":
            for n in range(5 if name == "D" else 1):
                lamp(name, tag="Bit_1", at=(n * 40, "DABC".index(name) * 40, 38, 38))
        lamp("Big", tag="Bit_4", at=(0, 0, 200, 160))

    lines = found_lines(said(fill, size=PANEL_EA3_6IN)[0])
    (line,) = [line for line in lines if line.startswith("overlap")]
    named = re.findall(r'"([ABCD])"', line)
    left = re.search(r"and (\d) more", line)
    counts = {name: 5 if name == "D" else 1 for name in "ABCD"}
    assert left and int(left[1]) == 8 - sum(counts[name] for name in named)


def test_a_window_counts_the_stops_of_the_other_windows() -> None:
    """One function opens three windows, each with a Stop of its own."""

    def pump(number: int) -> None:
        place = (10 + 130 * number, 60, 120, 200)
        with popup(30 + number, "Pump", tag=f"Bit_{number}", over=[1], modal=False, at=place):
            tag = f"Bit_{10 + number}"
            button("Stop", tag=tag, role="stop", action="set_off", at=(0, 0, 90, 60))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(PANEL_7IN, tags=TAGS):
            with screen(1, "Main"):
                lamp("Run", tag="Bit_20", at=(700, 400, 60, 40))
            for number in range(3):
                pump(number)
            with popup(50, "Setup", tag="Bit_21", over=[1], modal=True, at=(420, 60, 200, 200)):
                lamp("In", tag="Bit_22")
    lines = found_lines(str(caught[0].message).splitlines())
    (line,) = [line for line in lines if "nobody can press" in line]
    assert re.search(r'"Stop" \(line \d+, 3 of them\)$', line), line


def test_the_page_has_what_concerns_all_screens_first(tmp_path: Path) -> None:
    with pytest.warns(LayoutWarning), panel(PANEL_7IN, tags=TAGS) as hmi, screen(1, "Main"):
        numeric_entry("Size", tag="Level_1", limits=(0, 9))
        numeric_entry("Time", tag="Level_1", limits=(0, 9))
    hmi.save_preview(tmp_path)
    page = (tmp_path / "index.html").read_text("utf-8")
    assert page.index("<h2>All screens</h2>") < page.index("<h2>1 Main</h2>")


@pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")
def test_a_writer_names_each_object_that_has_no_line_of_code(tmp_path: Path) -> None:
    word = Tag("Word", "Unsigned_int_16")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(PANEL_7IN, tags=[word]) as hmi:
            for number in range(1, 6):
                with screen(number, f"S{number}"):
                    numeric_display("Level", tag="Word", digits=5, decimals=int(number == 1))
        write_ea9(tmp_path / "one.eap9", hmi)
        old = read_ea9(tmp_path / "one.eap9")
        caught.clear()
        write_ea9(tmp_path / "two.eap9", old.screens, old.tags)
    lines = found_lines(str(caught[0].message).splitlines())
    numbers = [line for line in lines if line.startswith("numbers")]
    assert [n for n in range(2, 6) if not any(f"on screen {n}" in line for line in numbers)] == []
    assert not any("more like it" in line for line in lines)


def test_numbers_of_one_line_that_differ_on_several_screens_are_counted() -> None:
    def level(places: int) -> None:
        numeric_display("Level", tag="Level_1", digits=5, decimals=places)

    lines = found_lines(said(partial(level, 1), partial(level, 0), partial(level, 0))[0])
    (line,) = [line for line in lines if line.startswith("numbers")]
    assert line.endswith("(1 more like it)"), line


def test_a_line_for_several_warnings_says_how_many() -> None:
    def fill() -> None:
        for n in range(3):
            button(f"Jog {n}", tag=f"Bit_{n}", at=(0, 100 * n, 100, 30))

    assert found_lines(said(fill)[0]) == [
        'small  "Jog 0" is 100 x 30, 60 x 60 is recommended (2 more like it)'
    ]


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_6IN], ids=["cm5", "micro"])
def test_a_function_for_three_screens_gives_each_line_once(size: Any) -> None:
    def pair() -> None:
        button("Stop", tag="Bit_1", role="stop", action="set_off", at=(0, 0, 100, 60))
        button("Go", tag="Bit_2", at=(0, 0, 100, 60))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(size, tags=TAGS):
            for number in range(1, 4):
                with screen(number, f"S{number}", title_bar=False):
                    pair()
    lines = found_lines(str(caught[0].message).splitlines())
    assert [line.split()[0] for line in lines] == ["stop", "overlap"]
    assert all(line.endswith(" (2 more like it)") for line in lines), lines


TILE = """\
from pycmore.screens import button, row

def stop_tile(at):
    # The call is in line 5.
    button("Halt", tag="Bit_1", role="stop", action="set_off", at=at)
"""


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_6IN], ids=["cm5", "micro"])
def test_a_line_names_the_file_of_an_object_in_another_file(size: Any, tmp_path: Path) -> None:
    path = tmp_path / "tile.py"
    path.write_text(TILE, encoding="utf-8")
    stop_tile = runpy.run_path(str(path))["stop_tile"]

    def fill() -> None:
        stop_tile((0, 100, 100, 60))
        button("Go", tag="Bit_1", role="start", action="set_off", at=(200, 100, 100, 60))
        button("Off", tag="Bit_1", action="set_off", at=(20, 120, 100, 60))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(size, tags=TAGS) as hmi:
            with screen(1, "Main"):
                fill()
            if size is PANEL_7IN:  # pycmore writes no popup for a C-more Micro.
                with popup(2, "Ask", tag="Bit_2", over=1, at=(0, 80, 200, 200)):
                    lamp("Sure", tag="Bit_3")
                with screen(3, "Other"):
                    button("Ask", tag="Bit_2", action="set_on")
    lines = str(caught[0].message).splitlines()
    kinds = set()
    for line in lines:
        if '"Halt"' in line and not line.startswith(str(path)):
            # A line of this file or a line about the popup.
            assert '"Halt" (tile.py:5)' in line, line
            kinds.add(line.partition(": ")[2].split()[0])
        # Each other number after "line" is one of this file.
        for number in re.findall(r"\bline (\d+)", line):
            assert int(number) > 100, line
    assert kinds == {"press", "overlap", *["stop"] * (size is PANEL_7IN)}, lines
    assert any("Halt" in text for text in hmi.warnings)


def test_two_files_with_one_name_and_line_are_counted(tmp_path: Path) -> None:
    tiles = []
    for name in ("one", "two"):
        path = tmp_path / name / "tile.py"
        path.parent.mkdir()
        path.write_text(TILE, encoding="utf-8")
        tiles.append(runpy.run_path(str(path))["stop_tile"])

    def fill() -> None:
        for n, tile in enumerate(tiles):
            tile((100 * n, 0, 90, 60))
        lamp("Big", tag="Bit_4", at=(0, 0, 220, 100))

    lines = found_lines(said(fill, size=PANEL_EA3_6IN)[0])
    (line,) = [line for line in lines if line.startswith("overlap")]
    assert '"Halt" (tile.py:5, 2 of them)' in line


def test_a_button_on_each_screen_that_closes_a_window_too_soon_is_counted() -> None:
    def opener() -> None:
        button("Ask", tag="Bit_2", action="momentary_on")

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(PANEL_7IN, tags=TAGS):
            for number in range(1, 4):
                with screen(number, f"S{number}"):
                    opener()
            with popup(20, "Sure", tag="Bit_2", at=(0, 80, 200, 200)):
                lamp("Run", tag="Bit_3")
    lines = found_lines(str(caught[0].message).splitlines())
    (line,) = [line for line in lines if "lets go of" in line]
    assert line.endswith("(2 more like it)"), line


@pytest.mark.parametrize(
    "words", ["Motor No. 5 running at full speed", "Is it on? Vac. pump 2! Or off: see p. 3"]
)
def test_a_text_of_the_user_does_not_end_a_line(words: str) -> None:
    def fill() -> None:
        button(words, tag="Bit_1", at=(0, 0, 70, 60))
        button(words, tag="Bit_1", action="set_on", at=(0, 100, 70, 60))
        button("Two", tag="Bit_1", action="set_on", at=(100, 100, 70, 60))

    lines = found_lines(said(fill, size=PANEL_EA3_6IN)[0])
    cut = [line for line in lines if line.startswith("text")]
    # The line has the name of the object, and then the text that does not fit and why.
    assert len(cut) == 2 and all(line.count(words) == 2 for line in cut), lines
    assert all("which needs" in line for line in cut), lines


def test_all_lines_with_one_caller_leave_it_out() -> None:
    def one() -> None:
        button("One", tag="Bit_1", at=(0, 0, 100, 30))
        button("Two", tag="Bit_2", at=(0, 100, 100, 30))

    def two() -> None:
        button("Three", tag="Bit_3", at=(0, 200, 100, 30))

    def fill() -> None:
        one()
        two()

    def called(*screens: Any) -> list[str]:
        return re.findall(r"\(called from line \d+\)", "\n".join(said(*screens)[0]))

    # `said` calls the functions in one line, so all objects have that caller.
    assert called(one) == called(one, two) == called(fill) == []
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with panel(PANEL_7IN, tags=TAGS), screen(1, "Main"):
            one()
            two()
    assert str(caught[0].message).count("(called from line ") == 3


@pytest.mark.parametrize(
    ("add", "tag", "words"),
    [(lamp, "Bit", "lamps"), (numeric_display, "Level", "objects")],
)
def test_several_objects_in_one_place_have_a_plural(add: Any, tag: str, words: str) -> None:
    def fill() -> None:
        for n in range(3):
            add(f"S{n}", tag=f"{tag}_{n}", at=(0, 0, 200, 100))

    lines = found_lines(said(fill, size=PANEL_EA3_6IN)[0])
    (line,) = (line for line in lines if line.startswith("overlap"))
    assert line.split("  ")[1].startswith(f"3 {words} share one place")


def test_a_panel_without_a_flaw_says_nothing() -> None:
    assert said(lambda: lamp("Run", tag="Bit_1")) == ([], ())


def test_a_file_below_the_folder_has_a_short_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "work"
    (folder / "sub").mkdir(parents=True)
    monkeypatch.chdir(folder)
    assert near(str(folder / "sub" / "a.py")) == str(Path("sub", "a.py"))
    assert near(str(folder / "a.py")) == "a.py"
    assert near(str(tmp_path / "a.py")) == str(tmp_path / "a.py")
    assert near("<string>") == "<string>"


def test_python_prints_no_line_of_code(tmp_path: Path) -> None:
    script = tmp_path / "plant.py"
    script.write_text(
        "from pycmore.screens import PANEL_7IN, button, panel, screen\n"
        "with panel(PANEL_7IN), screen(1, 'Main'):\n"
        "    button('Go', tag='Run', height=30)\n",
        encoding="utf-8",
    )
    done = subprocess.run(
        [sys.executable, "plant.py"], cwd=tmp_path, capture_output=True, text=True, check=True
    )
    assert done.stderr.splitlines() == [
        "panel() at plant.py:2: LayoutWarning: Please check these lines:",
        'plant.py:3: small  "Go" is 160 x 30, 60 x 60 is recommended',
        "",
        "small  Make them larger if there is room.",
        "",
        "Found 1 warning. It does not stop pycmore. save_preview() explains it in index.html.",
    ]
    assert done.stdout == ""


# The page


def test_the_page_has_the_table_of_each_screen(tmp_path: Path) -> None:
    def one() -> None:
        digits("Speed <1>", 1)
        digits("Feed", 2)

    with warnings.catch_warnings(), panel(PANEL_7IN, tags=TAGS) as hmi:
        warnings.simplefilter("ignore")
        with screen(1, "One"):
            one()
        with screen(2, "Two"):
            digits("Level", 3)
            digits("Flow", 4)
    hmi.save_preview(tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    tables = re.findall(r"<table>.*?</table>", page, re.DOTALL)
    assert len(tables) == 2
    assert tables[0].startswith(
        "<table><tr><th>line</th><th>object</th><th>shows</th><th>tag can hold</th><th>to show more</th></tr>"
    )
    assert "<td>Speed &lt;1&gt;" in tables[0] and "Level" not in tables[0]
    assert tables[0].count("<td>-99 to 99</td><td>-32768 to 32767</td>") == 2
    assert "Level" in tables[1] and "Flow" in tables[1]
    # Each table is next to the picture of its screen.
    assert page.index(tables[0]) < page.index("<h2>2 Two<") < page.index(tables[1])
    assert page.count("2 numbers can be longer than their display shows.") == 2


# The filters, and warnings as errors


def one_flaw() -> Panel:
    with panel(PANEL_7IN, tags=TAGS) as hmi, screen(1, "Main"):
        button("Go", tag="Bit_1", at=(0, 0, 100, 30))
        digits("Speed", 1, at=(200, 0, 200, 60))
    return hmi


def test_the_filters_of_python_work() -> None:
    show, form, before = warnings.showwarning, warnings.formatwarning, [*warnings.filters]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        warnings.simplefilter("ignore", LayoutWarning)
        # The texts are there all the same.
        assert len(one_flaw().warnings) == 2
    assert caught == []
    with warnings.catch_warnings():
        warnings.simplefilter("error", LayoutWarning)
        with pytest.raises(LayoutWarning) as raised:
            one_flaw()
    text = str(raised.value)
    assert '"Go" is 100 x 30, 60 x 60 is recommended' in text
    assert "Make them larger if there is room." in text
    assert (warnings.showwarning, warnings.formatwarning) == (show, form)
    assert warnings.filters == before


def test_a_warning_can_be_copied_and_pickled() -> None:
    with pytest.warns(LayoutWarning) as caught:
        hmi = one_flaw()
    message: Any = caught[0].message
    for each in (copy.copy(message), copy.deepcopy(message), pickle.loads(pickle.dumps(message))):
        assert (type(each), str(each), each.texts) == (LayoutWarning, str(message), hmi.warnings)


def test_a_layout_error_comes_after_the_warnings() -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(LayoutError), panel(PANEL_7IN, tags=TAGS), screen(1, "Main"):
            button("Go", tag="Bit_1", height=30)
            button("Wrong", tag="No_Such_Tag")
    (warning,) = caught
    assert str(warning.message).endswith("The LayoutError says what stops pycmore.")


# The writers


@pytest.mark.skipif(sys.platform != "win32", reason="The writers need Windows for tags")
@pytest.mark.parametrize("micro", [False, True], ids=["write_ea9", "write_micro"])
def test_a_writer_says_only_what_the_panel_did_not(micro: bool, tmp_path: Path) -> None:
    write: Any = write_micro if micro else write_ea9
    path = tmp_path / ("a.mgp" if micro else "a.eap9")

    def written(known: Any) -> tuple[tuple[str, ...], list[Any]]:
        with warnings.catch_warnings(record=True):
            warnings.simplefilter("always")
            with panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=known) as hmi:
                with screen(1, "Main"):
                    digits("Speed", 1)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            write(path, hmi, TAGS)
        return hmi.warnings, [each.message for each in caught]

    said, later = written(TAGS)
    assert len(said) == 1 and later == []
    # The panel did not know the type of the tag, and the writer does.
    said, (message,) = written(None)
    assert said == ()
    name = "write_micro" if micro else "write_ea9"
    lines = str(message).splitlines()
    assert found_lines(lines) == [
        'digits  "Speed" shows -99 to 99, its tag can hold -32768 to 32767'
    ]
    assert lines[-1] == f"Found 1 warning. It does not stop {name}."


def test_the_numbers_to_check_come_after_what_is_wrong() -> None:
    def fill() -> None:
        numeric_display("Shown", tag="Level_1", decimals=1, visible=when("Level_1", ">", 505))
        trend(tag="Level_1", limits=(0, 1000))
        button("Go", tag="Bit_1", height=30)
        digits("Speed", 2)

    kinds = [line.split()[0] for line in found_lines(said(fill)[0])]
    assert [kind for kind in kinds if kind != "layout"] == ["check", "check", "digits", "small"]


def test_the_current_folder_can_be_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    def gone() -> str:
        raise FileNotFoundError

    monkeypatch.setattr(os, "getcwd", gone)
    assert near(__file__) == __file__
