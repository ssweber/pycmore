"""Check ``Panel(exponents=False)`` and the box Disable Exponent Notation in an `.eap9` file.

`tests/test_simulator_exponents_live.py` compares the same numbers with C-more's simulators.
"""

from __future__ import annotations

import inspect
import io
import re
import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._devices import ProjectDevices
from pycmore.ea9._object import ProjectContents
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._records import Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Justify
from pycmore.ea9._script import made_script
from pycmore.ea9.kinds._scales import DigitalDisplay, Divisions, Scale
from pycmore.ea9.kinds.meters import AnalogMeter, BarMeter
from pycmore.ea9.kinds.numbers import Pointed, Range, lost_digits, number_text
from pycmore.ea9.kinds.sliders import Slider
from pycmore.ea9.move import move_screens
from pycmore.ea9.objects import Screen as PlainScreen
from pycmore.ea9.project import _base
from pycmore.ea9.svg import to_svg
from pycmore.screens import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_10IN,
    PANEL_12IN,
    PANEL_15IN,
    PANEL_22IN,
    PANEL_EA3_4IN,
    PANEL_EA9_7IN,
    PANEL_RHMI,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Font,
    Panel,
    Screen,
    Style,
    bar,
    column,
    gauge,
    grid,
    numeric_display,
    numeric_entry,
    read_ea9,
    read_micro,
    row,
    slider,
    write_ea9,
    write_micro,
)
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report

FLOAT = Tag("Float", TagDataType.FLOATING_PT_32)
CM5, EA9 = PANEL_7IN, PANEL_EA9_7IN
writes_tags = pytest.mark.skipif(sys.platform != "win32", reason="write_ea9 needs Jet for tags")

VALUES = ["0", "0.02", "-0.004", "0.5", "12.7", "999999", "12345678", "1e20", "0.00006", "-0.4"]
VALUES += ["99.96", "1234.567", "-12.7", "9999999", "0.05"]

# What a display with some digits and decimals showed for VALUES with the box checked, in the simulator of C-more 9.03 for
# a CM5-T4W and in that of the EA9 editor 6.80 for an EA9-T7CL.
SHOWN: list[tuple[int, int, dict[str, Any], str, str]] = [
    (
        7,
        0,
        {},
        "0 0 0 1 13 999999 ####### ####### 0 0 100 1235 -13 9999999 0",
        "0 0 0 1 13 999999 2345678 8000000 0 0 100 1235 -13 9999999 0",
    ),
    (
        7,
        1,
        {},
        "0.0 0.0 -0.0 0.5 12.7 999999.0 ####### ####### 0.0 -0.4 100.0 1234.6 -12.7 ####### 0.1",
        "0.0 0.0 -0.0 0.5 12.7 999999.0 345678.0 000000.0 0.0 -0.4 100.0 1234.6 -12.7 999999.0 0.1",
    ),
    (
        7,
        2,
        {},
        "0.00 0.02 -0.00 0.50 12.70 ####### ####### ####### 0.00 -0.40 99.96 1234.57 -12.70 ####### 0.05",
        "0.00 0.02 -0.00 0.50 12.70 99999.00 45678.00 00000.00 0.00 -0.40 99.96 1234.57 -12.70 99999.00 0.05",
    ),
    (
        7,
        3,
        {},
        "0.000 0.020 -0.004 0.500 12.700 ####### ####### ####### 0.000 -0.400 99.960 1234.567 -12.700 ####### 0.050",
        "0.000 0.020 -0.004 0.500 12.700 9999.000 5678.000 0000.000 0.000 -0.400 99.960 1234.567 -12.700 9999.000 "
        "0.050",
    ),
    (
        3,
        0,
        {},
        "0 0 0 1 13 ### ### ### 0 0 100 ### -13 ### 0",
        "0 0 0 1 13 999 678 000 0 0 100 235 -13 999 0",
    ),
    (
        4,
        2,
        {},
        "0.00 0.02 -0.00 0.50 12.70 #### #### #### 0.00 -0.40 99.96 #### -12.70 #### 0.05",
        "0.00 0.02 -0.00 0.50 12.70 99.00 78.00 00.00 0.00 -0.40 99.96 34.57 -12.70 99.00 0.05",
    ),
    (
        2,
        1,
        {},
        "0.0 0.0 -0.0 0.5 ## ## ## ## 0.0 -0.4 ## ## ## ## 0.1",
        "0.0 0.0 -0.0 0.5 2.7 9.0 8.0 0.0 0.0 -0.4 0.0 4.6 -2.7 9.0 0.1",
    ),
    (
        7,
        1,
        {"commas": True},
        "0.0 0.0 -0.0 0.5 12.7 999,999.0 ####### ####### 0.0 -0.4 100.0 1,234.6 -12.7 ####### 0.1",
        "0.0 0.0 -0.0 0.5 12.7 999,999.0 345,678.0 000,000.0 0.0 -0.4 100.0 1,234.6 -12.7 999,999.0 0.1",
    ),
    (
        7,
        1,
        {"justify": Justify.LEADING_ZEROS},
        "000000.0 000000.0 -000000.0 000000.5 000012.7 999999.0 ####### ####### 000000.0 -000000.4 000100.0 001234.6 "
        "-000012.7 ####### 000000.1",
        "000000.0 000000.0 -000000.0 000000.5 000012.7 999999.0 345678.0 000000.0 000000.0 -000000.4 000100.0 "
        "001234.6 -000012.7 999999.0 000000.1",
    ),
    (
        7,
        1,
        {"ends": ("x", "k")},
        "x0.0k x0.0k x-0.0k x0.5k x12.7k x999999.0k ####### ####### x0.0k x-0.4k x100.0k x1234.6k x-12.7k ####### x0.1k",
        "x0.0k x0.0k x-0.0k x0.5k x12.7k x999999.0k x345678.0k x000000.0k x0.0k x-0.4k x100.0k x1234.6k x-12.7k "
        "x999999.0k x0.1k",
    ),
]


@pytest.mark.parametrize("ea9", [False, True], ids=["CM5", "EA9"])
@pytest.mark.parametrize(("total", "places", "options", "cm5", "ea9_text"), SHOWN)
def test_a_number_shows_as_in_the_simulators(
    total: int, places: int, options: dict[str, Any], cm5: str, ea9_text: str, ea9: bool
) -> None:
    more: dict[str, Any] = {"justify": None, **options}
    found = [
        number_text(
            Fraction(value),
            TagDataType.FLOATING_PT_32,
            total,
            places,
            micro=False,
            ea9=ea9,
            exponents=False,
            **more,
        ).strip()
        for value in VALUES
    ]
    assert found == (ea9_text if ea9 else cm5).split()


def screens(size: Any, *adds: Callable[[], object], number: int = 1, **options: Any) -> Any:
    """Return the panel with a screen that has the objects of *adds*, without a warning."""
    with warnings.catch_warnings(), Panel(size, PLANT_LIGHT, tags=[FLOAT], **options) as hmi:
        warnings.simplefilter("ignore")
        with Screen(number, f"Page {number}", title_bar=False):
            for add in adds:
                add()
    return hmi


def objects(hmi: Any) -> list[Any]:
    """Return the objects of the first screen that show a number."""
    return [obj for obj in hmi.screens[0].objects if isinstance(obj, Pointed)]


def width(size: Any, **options: Any) -> int:
    hmi = screens(size, lambda: numeric_display("N", tag="Float", decimals=1), **options)
    return objects(hmi)[0].rect.width


def test_the_numbers_need_no_room_for_an_exponent() -> None:
    assert [width(PANEL_4IN), width(PANEL_4IN, exponents=False)] == [139, 110]
    # A C-more Micro never shows one.
    assert width(PANEL_EA3_4IN) == width(PANEL_EA3_4IN, exponents=False)


def test_a_grown_font_uses_the_room_of_the_exponent() -> None:
    def size(**options: Any) -> int:
        def add() -> None:
            numeric_display("", tag="Float", decimals=1, font="grow", at=(8, 8, 200, 96))

        return objects(screens(CM5, add, **options))[0].value.font.size

    assert [size(), size(exponents=False)] == [26, 32]


@pytest.mark.parametrize("size", [CM5, EA9], ids=["CM5", "EA9"])
def test_a_narrow_number_gives_no_warning_about_an_exponent(size: Any) -> None:
    def said(**options: Any) -> list[str]:
        def build() -> None:
            with Panel(size, PLANT_LIGHT, tags=[FLOAT], **options), Screen(1, "A", title_bar=False):
                numeric_display("", tag="Float", decimals=2, at=(8, 8, 130, 60))

        return list(report(build).warnings)

    assert any("with an exponent" in text for text in said())
    assert said(exponents=False) == []


def warned(size: Any, **options: Any) -> list[str]:
    """Return the warnings about a display with *options* on a panel without exponents."""

    def build() -> None:
        with Panel(size, PLANT_LIGHT, tags=[FLOAT], exponents=False), Screen(1, "A"):
            numeric_display("N", tag="Float", **options)

    return [text for text in report(build).warnings if "an exponent" in text or "digits" in text]


def test_the_warnings_about_too_few_digits_say_what_the_panel_shows() -> None:
    (cm5,) = warned(CM5, digits=4, decimals=1)
    assert "the operator sees ####" in cm5
    (ea9,) = warned(EA9, digits=4, decimals=1)
    assert "the operator sees only the last 4 digits. The first ones are missing." in ea9
    assert "an exponent" not in cm5 + ea9


@pytest.mark.parametrize(
    ("size", "exponents", "says"),
    [
        (CM5, True, "with an exponent. For example, 1234567.000 shows as 1.235e+06."),
        (
            CM5,
            False,
            "A longer number shows as ####. For example, 1234567.000 shows as #######.",
        ),
        (EA9, True, "with an exponent. For example, 1234567.000 shows as 1.235e+06."),
        (
            EA9,
            False,
            "A longer number shows without its first digits. For example, 1234567.000 shows as 4567.000.",
        ),
    ],
)
def test_a_script_says_which_digits_the_panel_loses(size: Any, exponents: bool, says: str) -> None:
    (obj,) = objects(screens(size, lambda: numeric_display("N", tag="Float", decimals=3)))
    panel = replace(size, exponents=exponents)
    contents = ProjectContents({"Float": FLOAT}, None, panel=panel)
    assert lost_digits(replace(obj, total_digits=11), obj, contents).endswith(says)


@writes_tags
@pytest.mark.parametrize(
    ("size", "says"),
    [
        # An EA9 panel and a CM5 have this size, and the file does not say which one it is for.
        (
            EA9,
            "A longer number shows without its first digits on an EA9 panel, and as #### on a CM5 panel. For example, "
            "1234567.0 shows as 234567.0 on an EA9 panel, and as ####### on a CM5 panel.",
        ),
        (PANEL_12IN, "A longer number shows as ####. For example, 1234567.0 shows as #######."),
    ],
)
def test_a_script_names_both_results_if_it_cannot_know_the_panel(
    tmp_path: Path, size: Any, says: str
) -> None:
    def entry() -> None:
        numeric_entry("N", tag="Float", decimals=1)

    write_ea9(tmp_path / "old.eap9", screens(size, entry, exponents=False).screens, [FLOAT])
    old = read_ea9(tmp_path / "old.eap9")
    (page,) = old.screens
    more = tuple(replace(obj, total_digits=11) for obj in objects(old))
    old = replace(old, screens=(replace(page, objects=more),))
    script = made_script(old, target=tmp_path / "made.py").text
    assert says in " ".join(script.replace("#  ", "#").replace(" # ", " ").split())


def test_an_ea9_panel_warns_as_a_micro_does() -> None:
    for places in range(3):
        assert warned(EA9, decimals=places) == []
        assert warned(PANEL_EA3_4IN, decimals=places) == []
    for size in (EA9, PANEL_EA3_4IN):
        (text,) = warned(size, decimals=3)
        assert (
            "Above 9999.999 or below -9999.999, the operator does not see the first digits." in text
        )
    # A CM5 shows ####, so the operator sees that the number is wrong.
    assert warned(CM5, decimals=3) == []


def preview(size: Any, add: Callable[[], object], value: float, **options: Any) -> list[str]:
    """Return the texts of the digits that a preview with *value* has."""
    hmi = screens(size, add, **options)
    (obj,) = objects(hmi)
    given = replace(obj, seen={"Float": value})
    if hasattr(given, "_digits_text"):
        return [given._digits_text().strip()]
    tag = given.known_tags["Float"]
    return [given.value_text(tag, given.total_digits, given.fractional_digits or 0, None).strip()]


@pytest.mark.parametrize("add", [numeric_display, numeric_entry])
def test_the_preview_shows_what_the_panel_shows(add: Any) -> None:
    def digits() -> None:
        add("N", tag="Float", decimals=1)

    assert preview(CM5, digits, 0.02) == ["2.0e-02"]
    assert preview(CM5, digits, 0.02, exponents=False) == ["0.0"]
    assert preview(CM5, digits, 9999999, exponents=False) == ["#######"]
    assert preview(EA9, digits, 9999999, exponents=False) == ["999999.0"]


@pytest.mark.parametrize(
    ("size", "places", "digits"),
    [(CM5, 0, "0 0 0"), (CM5, 1, "-0.0 0.0 -0.0"), (EA9, 0, "-0 -0 0"), (EA9, 1, "-0.0 -0.0 -0.0")],
)
def test_the_minus_sign_of_a_zero_differs(size: PanelSize, places: int, digits: str) -> None:
    """The digits are those of a bar, a slider and a gauge for -0.004 in the simulators."""

    def shown(add: Any) -> str:
        def scale() -> None:
            add("N", tag="Float", limits=(-50, 50), decimals=places)

        return preview(size, scale, -0.004, exponents=False)[0]

    assert [shown(add) for add in (bar, slider, gauge)] == digits.split()


@pytest.mark.parametrize("cls", [BarMeter, AnalogMeter, Slider])
def test_the_numbers_of_a_scale(cls: Any) -> None:
    def said(size: PanelSize, *, exponents: bool = True) -> list[str]:
        panel = replace(size, exponents=exponents)
        contents = ProjectContents({"Float": FLOAT}, None, panel=panel)
        display = DigitalDisplay(shown=False)
        scale = Range(minimum=0, maximum=1000.0625)
        rect = Rect(8, 8, 400, 400)
        obj = cls("S", rect, tag="Float", range=scale, display=display)
        return [*obj.problems(contents)]

    (text,) = said(CM5)
    assert "need 8 digits, and C-more shows a number with an exponent" in text
    (text,) = said(CM5, exponents=False)
    assert "need 8 digits, and C-more shows ####### for a longer number" in text
    # The simulator of the EA9 editor showed each of these numbers in full.
    assert said(EA9, exponents=False) == []


def test_the_preview_of_a_scale() -> None:
    def numbers(size: PanelSize, *, exponents: bool) -> list[str | None]:
        display = DigitalDisplay(shown=False, total_digits=3)
        divisions = Divisions(shown=True, major=2, minor=1, decimals=0)
        obj = BarMeter(
            "S",
            Rect(8, 8, 400, 200),
            tag="Float",
            range=Range(minimum=0, maximum=1000),
            divisions=divisions,
            display=display,
            known_tags={"Float": FLOAT},
        )
        contents = ProjectContents({"Float": FLOAT}, None, panel=replace(size, exponents=exponents))
        return [number for _, number in obj.on_panel(contents).ticks()]

    assert numbers(CM5, exponents=True) == ["0", "500", "1000"]
    assert numbers(CM5, exponents=False) == ["0", "500", "###"]
    assert numbers(EA9, exponents=False) == ["0", "500", "1000"]


# The file.


def box(path: Path) -> bool:
    """Return whether Disable Exponent Notation is checked in the file *path*."""
    section = parse_container(path.read_bytes()).sections[1]
    assert section is not None and section.startswith(b"EA-ATR")
    return bool(section[67] & 0x20)


def number() -> None:
    numeric_display("N", tag="Float", decimals=1)


IMPORT = (
    "a.eap9: If you import these screens, check Disable Exponent Notation in the Panel Manager of your project. An "
    "import does not bring it.\n"
)


def write(path: Path, *args: Any, **options: Any) -> Path:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        write_ea9(path, *args, **options)
    return path


@writes_tags
def test_the_file_has_the_box(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    plain = write(tmp_path / "plain.eap9", screens(CM5, number))
    assert capsys.readouterr() == ("", "")
    on = write(tmp_path / "a.eap9", screens(CM5, number, exponents=False))
    assert capsys.readouterr() == ("", IMPORT)
    assert [box(plain), box(on)] == [False, True]
    # The project differs only in the box, and in the width of the number.
    old, new = (parse_container(p.read_bytes()).sections for p in (plain, on))
    assert old[1] == _base().sections[1]
    first, second = old[1], new[1]
    assert first is not None and second is not None
    assert [n for n, pair in enumerate(zip(first, second, strict=True)) if pair[0] != pair[1]] == [
        67
    ]


@writes_tags
def test_reading_keeps_the_box(tmp_path: Path) -> None:
    path = write(tmp_path / "a.eap9", screens(CM5, number, exponents=False))
    old = read_ea9(path)
    assert not old.panel.exponents and not any(s.panel.exponents for s in old.screens if s.panel)
    assert not [loss for loss in old.losses if loss.kind == "Section"]
    assert box(write(tmp_path / "b.eap9", old.screens, old.tags))
    plain = read_ea9(write(tmp_path / "c.eap9", screens(CM5, number)))
    assert plain.panel.exponents


@writes_tags
@pytest.mark.parametrize("length", [None, 0, 50, 67, 68])
def test_a_file_without_the_box_has_a_loss(tmp_path: Path, length: int | None) -> None:
    path = write(tmp_path / "a.eap9", screens(CM5, number, exponents=False))
    file = parse_container(path.read_bytes())
    first, manager, *others = file.sections
    assert manager is not None
    cut = None if length is None else manager[:length]
    path.write_bytes(format_container(replace(file, sections=(first, cut, *others))))
    old = read_ea9(path)
    said = [loss for loss in old.losses if loss.name == "EA-ATR" and "missing or" in loss.reason]
    assert len(said) == (length != 68)
    assert old.panel.exponents == (length != 68)


def test_two_panels_must_agree(tmp_path: Path) -> None:
    pages = [
        *screens(CM5, lambda: None, exponents=False).screens,
        *screens(CM5, lambda: None, number=2).screens,
    ]
    with pytest.raises(
        ValueError,
        match="The Panel of screen 1 has exponents=False, and the Panel of screen 2 does",
    ):
        write_ea9(tmp_path / "a.eap9", pages)


def test_the_advice_about_two_panels_helps_if_one_has_the_size_of_an_old_project(
    tmp_path: Path,
) -> None:
    def pages(**options: Any) -> list[Any]:
        old = screens(replace(CM5, exponents=False), lambda: None, **options)
        return [*old.screens, *screens(CM5, lambda: None, number=2, **options).screens]

    with pytest.raises(ValueError, match="Pass the same exponents= to both, or write a file for"):
        write_ea9(tmp_path / "a.eap9", pages())
    for exponents in (True, False):
        write_ea9(tmp_path / f"{exponents}.eap9", pages(exponents=exponents))


@writes_tags
@pytest.mark.parametrize("was", [False, True])
def test_an_old_screen_in_a_file_with_the_other_setting(tmp_path: Path, was: bool) -> None:
    old = read_ea9(write(tmp_path / "old.eap9", screens(CM5, number, exponents=was)))
    own = screens(CM5, number, number=2, exponents=not was).screens
    with pytest.warns(UserWarning) as caught:
        write_ea9(tmp_path / "a.eap9", [*own, *old.screens], old.tags)
    text = str(caught[0].message)
    assert "old project of screen 1 does" in text
    assert f"Pass exponents={was} to Panel to keep the numbers of the old screens." in text
    assert box(tmp_path / "a.eap9") is was


@writes_tags
def test_the_note_compares_the_project_of_workspace(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = {
        shows: write(tmp_path / f"{shows}.eap9", screens(CM5, number, exponents=shows))
        for shows in (True, False)
    }
    capsys.readouterr()

    def said(shows: bool, there: bool) -> str:
        hmi = screens(CM5, number, exponents=shows)
        write(tmp_path / "a.eap9", hmi, workspace=project[there])
        return capsys.readouterr().err

    assert said(True, True) == said(False, False) == ""
    assert said(False, True) == (
        "a.eap9: Check Disable Exponent Notation in the Panel Manager of True.eap9. An import does not bring it.\n"
    )
    assert said(True, False) == (
        "a.eap9: Disable Exponent Notation is checked in False.eap9, so your screens show no exponents there. Pass "
        "exponents=False to Panel.\n"
    )
    assert ProjectDevices("a folder of pull", False, {}).exponents is None


@writes_tags
def test_write_script_keeps_the_box(tmp_path: Path) -> None:
    def script(exponents: bool) -> str:
        path = tmp_path / f"{exponents}.eap9"
        write(path, screens(CM5, number, exponents=exponents))
        return made_script(read_ea9(path), target=tmp_path / "made.py").text

    assert "exponents" not in script(True)
    assert ", tags=tags, exponents=False) as hmi:" in script(False)


@writes_tags
def test_a_micro_never_shows_an_exponent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found = []
    for exponents in (True, False):
        path = tmp_path / f"{exponents}.mgp"
        write_micro(path, screens(PANEL_EA3_4IN, number, exponents=exponents))
        sections = parse_container(path.read_bytes(), MICRO).sections
        found.append([each for n, each in enumerate(sections) if n != 6])
    assert found[0] == found[1]
    assert capsys.readouterr() == ("", "")
    moved = move_screens(read_micro(path), PANEL_7IN)
    assert [loss.note for loss in moved.losses if loss.kind == "Numbers"] == [True]


COURIER, ARIAL = Font("Courier New", 10, bold=True), Font("Arial", 12)
LARGE = Font("Courier New", 14, bold=True)


def bar_warnings(size: Any = CM5, *, exponents: bool = True, **kw: Any) -> str:
    """Return what `Panel` says about the exponent in a bar with 7 digits."""
    settings: dict[str, Any] = {"display.total_digits": 7, "display.font": kw.pop("font", COURIER)}
    settings["divisions.shown"] = False

    def build() -> None:
        with Panel(size, PLANT_LIGHT, tags=[FLOAT], exponents=exponents), Screen(1, "A"):
            bar("", tag="Float", limits=(0, 100), decimals=0, settings=settings, **kw)

    said = report(build)
    assert not said.errors
    return " ".join(each for each in said.warnings if "an exponent" in each)


@pytest.mark.parametrize("look", ["right", "up", "down"])
@pytest.mark.parametrize(("font", "least"), [(COURIER, 101), (LARGE, 140)])
def test_a_narrow_bar_of_a_cm5_cuts_an_exponent(look: Any, font: Font, least: int) -> None:
    """In the simulator of C-more 9.03, a bar of the *least* width showed the exponent whole."""
    at: Any = {"height": 110, "look": look, "font": font}
    assert f"Make it at least {least} pixels wide" in bar_warnings(width=least - 1, **at)
    assert bar_warnings(width=least, **at) == ""


def test_other_bars_give_no_warning_about_an_exponent() -> None:
    narrow: Any = {"height": 110, "width": 80}
    assert bar_warnings(**narrow, look="right")
    # In the simulator, a bar that grows to the left showed the exponent whole.
    assert bar_warnings(**narrow, look="left") == ""
    assert bar_warnings(**narrow, look="right", exponents=False) == ""
    assert bar_warnings(**narrow, look="right", font=ARIAL) == ""
    assert bar_warnings(look="right") == ""
    assert bar_warnings(EA9, height=110, width=110, look="right") == ""


@pytest.mark.parametrize(
    ("add", "options", "frame", "beside"),
    [
        (bar, {"look": "up"}, "none", 8),
        (bar, {"look": "up"}, "simple", 2),
        (bar, {"look": "up"}, "raised", 37),
        (bar, {"look": "right"}, "raised", 37),
        (bar, {"look": "up"}, "double", 27),
        (bar, {"look": "up"}, "3d4", 18),
        (bar, {"look": "up"}, "classic2", 23),
        (bar, {"look": "up"}, "gray2", 17),
        (slider, {}, "none", 8),
        (slider, {}, "simple", 8),
        (slider, {}, "raised", 40),
    ],
)
def test_the_frame_decides_how_wide_an_exponent_needs_a_bar(
    add: Any, options: dict[str, Any], frame: Any, beside: int
) -> None:
    """*beside* is how many pixels wider than the text an object with a label was when C-more 9.03 showed its digits.

    One pixel less, it showed none. The screen opened with -44444444 in the tag, in the simulator for a CM5-T7W.
    `spike/exponent/frames.py` measured this. The text has a space for each digit in front of the number.
    """
    # This limit of the slider is -10.00000 with 5 decimals, which is a digit too many.
    limits, digits = ((0, 1), 7) if add is bar else ((-9.999996, 1), 6)
    least = {7: 148, 6: 140}[digits] + beside

    def said(width: int) -> list[str]:
        def build() -> None:
            settings: Any = {"display.font": COURIER, "divisions.shown": False}
            more: Any = {"style": Style(frame=frame), "at": (8, 80, width, 138), **options}
            with Panel(CM5, PLANT_LIGHT, tags=[FLOAT]), Screen(1, "A"):
                add(
                    "N",
                    tag="Float",
                    limits=limits,
                    digits=digits,
                    decimals=5,
                    settings=settings,
                    **more,
                )

        found = report(build)
        assert not found.errors
        return [text for text in found.warnings if "an exponent" in text]

    assert said(least) == []
    (text,) = said(least - 1)
    assert "If the screen opens with such a number, the digits stay empty." in text
    # With fewer decimals, pycmore refuses the limit of the slider.
    fewer = " or fewer decimals=" if add is bar else ""
    assert f"Make it at least {least} pixels wide, or use a smaller font{fewer}." in text


CM5_PANELS = (PANEL_4IN, PANEL_7IN, PANEL_10IN, PANEL_12IN, PANEL_15IN, PANEL_22IN, PANEL_RHMI)
THEMES = (
    CLASSIC,
    PLANT_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT_PLAIN_BUTTONS,
    MATERIAL_LIGHT,
    MATERIAL_DARK,
)


@pytest.mark.parametrize("size", [*CM5_PANELS, PANEL_7IN.portrait])
@pytest.mark.parametrize("theme", THEMES)
def test_an_exponent_fits_at_each_standard_size(size: Any, theme: Any) -> None:
    sides = ("up", "down", "right", "left")
    kinds: list[tuple[Any, dict[str, Any]]] = [(gauge, {})]
    kinds += [(add, {"look": look}) for add in (bar, slider) for look in sides]

    def build() -> None:
        with Panel(size, theme, tags=[FLOAT]):
            number = 0
            for add, options in kinds:
                for places in range(4):
                    for label in ("", "N"):
                        number += 1
                        with Screen(number, f"S{number}", title_bar=False):
                            add(label, tag="Float", limits=(0, 100), decimals=places, **options)

    found = report(build)
    assert not found.errors
    assert [text for text in found.warnings if "an exponent" in text] == []


def screens_with(texts: tuple[str, ...]) -> set[str]:
    """Return the title of each screen that *texts* name."""
    return {found[1] for text in texts if (found := re.search(r'Screen \d+ "(.*?)"', text))}


@pytest.mark.parametrize("theme", [CLASSIC, PLANT_LIGHT])
@pytest.mark.parametrize(
    ("size", "by", "known"),
    [
        (PANEL_4IN.portrait, "theme", True),
        (PANEL_4IN.portrait, "style", True),
        (PANEL_4IN.portrait, "style", False),
        (PANEL_4IN, "style", True),
    ],
)
def test_what_builds_without_exponents_builds_with_them(
    size: Any, theme: Any, by: str, known: bool
) -> None:
    """With a large font, an exponent can need more than the panel has."""
    fonts = [Font("Arial", 28), Font("Arial", 36), Font("Courier New", 16, bold=True)]
    kinds: list[tuple[Any, dict[str, Any]]] = [(numeric_display, {})]
    kinds += [(gauge, {"limits": (0, 100)}), (slider, {"limits": (0, 100)})]
    kinds += [(bar, {"limits": (0, 100), "look": look}) for look in ("up", "right")]

    def refused(font: Font, exponents: bool) -> set[str]:
        """Return the screens with an error."""
        drawn = replace(theme, button_font=font, value_font=font) if by == "theme" else theme
        more: dict[str, Any] = {"style": Style(font=font)} if by == "style" else {}

        def build() -> None:
            with Panel(size, drawn, tags=[FLOAT] if known else None, exponents=exponents):
                number = 0
                for add, options in kinds:
                    for places in (1, 3, 5):
                        number += 1
                        with Screen(number, f"{add.__name__} {options} {places}", title_bar=False):
                            add("N", tag="Float", decimals=places, **options, **more)

        errors = report(build).errors
        found = screens_with(tuple(line for text in errors for line in text.splitlines()))
        assert bool(found) == bool(errors)
        return found

    for font in fonts:
        assert refused(font, True) <= refused(font, False), font


def test_a_bar_keeps_the_width_of_its_digits_if_an_exponent_needs_more_than_the_panel() -> None:
    size = PANEL_4IN.portrait
    style = Style(font=Font("Arial", 28))

    def build(**options: Any) -> Any:
        with Panel(size, CLASSIC, tags=[FLOAT], **options) as hmi, Screen(1, "A", title_bar=False):
            bar("N", tag="Float", limits=(0, 100), decimals=3, look="up", style=style)
        return hmi

    with pytest.warns(UserWarning, match="an exponent") as caught:
        (obj,) = objects(build())
    (text,) = (" ".join(str(each.message).split()) for each in caught)
    assert obj.rect.width == objects(build(exponents=False))[0].rect.width == 212
    # No width that the panel has is enough, so the warning names none.
    assert "stay empty. Use a smaller font or fewer decimals=." in text


@pytest.mark.parametrize(
    ("size", "theme", "count", "places", "fewer"),
    [
        (PANEL_4IN, MATERIAL_LIGHT, 4, 3, 2),
        (PANEL_15IN, CLASSIC, 7, 3, 2),
        (PANEL_4IN.portrait, CLASSIC, 2, 2, 0),
    ],
)
def test_the_advice_for_a_full_row_of_bars_names_fewer_decimals(
    size: Any, theme: Any, count: int, places: int, fewer: int
) -> None:
    def warned(places: int, **options: Any) -> str:
        def build() -> None:
            with Panel(size, theme, tags=[FLOAT]), Screen(1, "A", title_bar=False), row():
                for n in range(count):
                    bar(f"{n}", tag="Float", limits=(0, 100), decimals=places, look="up", **options)

        found = report(build)
        assert not found.errors
        return " ".join(found.warnings)

    assert f"narrower, pass decimals={fewer}, or set display.shown" in warned(places)
    assert warned(fewer) == ""
    assert "or use a smaller font or fewer decimals=." in warned(places, grow=1)
    assert warned(fewer, grow=1) == ""


@pytest.mark.parametrize("cls", [BarMeter, AnalogMeter, Slider])
@pytest.mark.parametrize(
    ("digits", "scale", "numbered", "cm5", "ea9"),
    # Read from pictures of the simulators with 1234 in the tag.
    [
        (0, 5, True, "1.23400e+03", "1234"),
        (5, 0, True, "1234", "1.23400e+03"),
        (0, 5, False, "1234", "1234"),
        (0, 2, True, "1234.00", "1234"),
    ],
)
def test_an_old_scale_shows_its_number_with_the_decimals_of_its_panel(
    cls: Any, digits: int, scale: int, numbered: bool, cm5: str, ea9: str
) -> None:
    old = cls(
        "Old",
        Rect(10, 10, 390, 300),
        tag="Float",
        range=Range(minimum=0, maximum=9999),
        divisions=Divisions(shown=True, major=1, tick_numbers=numbered, decimals=scale),
        display=DigitalDisplay(shown=True, total_digits=7, fractional_digits=digits),
        project=ProjectDevices("an old project", False, {}),
        seen={"Float": 1234},
        known_tags={"Float": FLOAT},
    )
    for size, text in ((CM5, cm5), (EA9, ea9)):
        assert f">{text}<" in to_svg(PlainScreen(1, "A", (old,)), size).replace(" ", "")
        contents = ProjectContents({"Float": FLOAT}, None, panel=size)
        said = [each for each in old.old_warnings(contents) if "and an EA9 panel with" in each]
        assert len(said) == (cm5 != ea9 and size is CM5)


def old_scale(cls: Any, digits: int, scale: int, width: int, height: int) -> Any:
    """Return an old scale whose digits and whose numbers next to the divisions have these decimals."""
    upright = {} if cls is AnalogMeter else {"object_style": 1}
    return cls(
        "Old",
        Rect(10, 10, width, height),
        tag="Float",
        range=Range(minimum=0, maximum=100),
        divisions=Divisions(shown=True, major=1, tick_numbers=True, decimals=scale),
        display=DigitalDisplay(
            shown=True, total_digits=5, fractional_digits=digits, font=Font("Arial", 16)
        ),
        **upright,
    )


@pytest.mark.parametrize("cls", [BarMeter, AnalogMeter, Slider])
def test_each_method_of_a_scale_knows_the_panel(cls: type[Scale]) -> None:
    """Without the panel, an old scale does not know which of its two numbers of decimals the digits have."""
    # These return the object for the user, and only call the others.
    free = {"on_panel", "as_read", "in_file", "__init__"}
    found = {
        name: method
        for each in cls.__mro__
        if issubclass(each, Scale)
        for name, method in vars(each).items()
        if inspect.isfunction(method) and "project" in inspect.signature(method).parameters
    }
    assert {"empty_flaw", "number_warnings", "problems", "standard_width"} <= found.keys()
    assert {name for name, method in found.items() if not hasattr(method, "__wrapped__")} <= free


@pytest.mark.parametrize("size", [CM5, EA9])
@pytest.mark.parametrize("cls", [BarMeter, AnalogMeter, Slider])
def test_the_notes_about_an_old_scale_use_the_decimals_of_its_panel(
    cls: Any, size: PanelSize
) -> None:
    contents = ProjectContents({"Float": FLOAT}, None, panel=size)
    differ = 0
    sizes = [(width, 200) for width in range(60, 130)] + [(200, high) for high in range(40, 130, 3)]
    for width, height in sizes:
        said = {
            (digits, scale): [
                *replace(
                    old_scale(cls, digits, scale, width, height), project=contents
                ).wrong_shows(contents)
            ]
            for digits in (0, 2)
            for scale in (0, 2)
        }
        for (digits, scale), notes in said.items():
            # An object whose two numbers are equal needs no panel to know its decimals.
            shown = digits if size is EA9 else scale
            assert notes == said[shown, shown], (width, height, digits, scale)
        differ += said[0, 2] != said[2, 0]
    # A CM5 always shows the digits, and so does the gauge of an EA9 panel.
    assert bool(differ) == (size is EA9 and cls is not AnalogMeter)


@writes_tags
@pytest.mark.parametrize("model", ["EA9-T7CL", None])
@pytest.mark.parametrize(
    ("cls", "width", "needed"), [(BarMeter, 92, 101), (Slider, 80, 83), (AnalogMeter, 150, None)]
)
def test_the_losses_of_an_old_scale_use_the_decimals_of_its_panel(
    cls: Any,
    width: int,
    needed: int | None,
    model: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """*model* is that of the panel in the file. Without one, pycmore takes the file for one of a CM5."""
    # A file of `write_ea9` names no model.
    monkeypatch.setattr("pycmore.ea9.read._size_and_model", lambda *_: ((800, 480), model))
    path, project = tmp_path / "old.eap9", ProjectDevices("an old project", False, {})
    said = {}
    for digits, scale in ((0, 2), (2, 0)):
        old = replace(old_scale(cls, digits, scale, width, 300), project=project)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            write_ea9(path, [PlainScreen(1, "A", (old,))], [FLOAT])
        read = read_ea9(path)
        assert read.panel.ea9 == (model is not None)
        said[digits, scale] = [loss.reason for loss in read.losses if loss.name == "Old"]
    assert said[0, 2] == []
    if needed and model:
        (reason,) = said[2, 0]
        assert f"Make it at least {needed} pixels wide" in reason
    else:
        assert said[2, 0] == []


def _in_row(add: Callable[[int], None]) -> None:
    with row():
        for n in range(5):
            add(n)


def _in_columns(add: Callable[[int], None]) -> None:
    with row():
        for n in range(5):
            with column():
                add(n)


def _in_grid(add: Callable[[int], None]) -> None:
    with grid(5):
        for n in range(5):
            add(n)


@pytest.mark.parametrize("place", [_in_row, _in_columns, _in_grid])
def test_the_advice_for_a_row_of_narrow_bars_is_enough(place: Callable[..., None]) -> None:
    def warned(**options: Any) -> str:
        def add(n: int) -> None:
            fill: Any = {"limits": (0, 0.5), "decimals": 4, "look": "up", **options}
            bar(f"{n}", tag="Float", **fill)

        def build() -> None:
            with Panel(PANEL_7IN, CLASSIC, tags=[FLOAT]), Screen(1, "A", title_bar=False):
                place(add)

        found = report(build)
        assert not found.errors
        return " ".join(found.warnings)

    assert "set display.shown to False and pass grow=1" in warned()
    hidden = {"settings": {"display.shown": False}}
    # The bars have a standard width that five of them do not fit into.
    assert "pixels" in warned(**hidden)
    assert warned(**hidden, grow=1) == ""


def test_the_advice_about_an_exponent_names_decimals_only_if_there_are_some() -> None:
    at: Any = {"height": 110, "width": 80, "look": "right"}
    assert "Make it at least 101 pixels wide, or use a smaller font." in bar_warnings(**at)


@pytest.mark.parametrize("add", [bar, numeric_display, numeric_entry])
def test_the_advice_about_an_exponent_names_decimals_only_if_fewer_help(add: Any) -> None:
    style = Style(font=Font("Arial", 14))
    options: Any = {"look": "up"} if add is bar else {}

    def warned(size: Any, limits: Any, places: int, width: int) -> tuple[Any, list[str]]:
        def build() -> None:
            with Panel(size, PLANT_LIGHT, tags=[FLOAT]), Screen(1, "A"):
                more = {"at": (8, 80, width, 138)} if add is bar else {"width": width}
                add(
                    "N", tag="Float", limits=limits, decimals=places, style=style, **options, **more
                )

        found = report(build)
        return found.errors, [text for text in found.warnings if "an exponent" in text]

    named = missing = 0
    for limits in ((0, 0.5), (0, 100)):
        for places in (1, 2, 3):
            for width in range(90, 170, 8):
                errors, found = warned(PANEL_4IN, limits, places, width)
                if errors or not found:
                    continue
                fewer = [warned(PANEL_4IN, limits, n, width) for n in range(places)]
                says = "fewer decimals=" in found[0]
                helps = any(not errors and not found for errors, found in fewer)
                assert says == helps, (limits, places, width)
                named, missing = named + says, missing + (not says)
    assert named
    assert missing


def test_the_advice_for_a_full_row_names_no_decimals_if_the_row_stays_full() -> None:
    """With 2 decimals, each bar would still have its usual width of 168 pixels."""

    def build() -> None:
        with Panel(PANEL_7IN, CLASSIC, tags=[FLOAT]), Screen(1, "A", title_bar=False), row():
            for n in range(5):
                bar(f"{n}", tag="Float", limits=(0, 0.5), decimals=4, look="up")

    found = report(build)
    assert not found.errors
    assert found.warnings
    assert all("decimals=" not in text for text in found.warnings)


@pytest.mark.parametrize("cls", [BarMeter, AnalogMeter, Slider])
@pytest.mark.parametrize("setting", [0x2684, 0x2685, 0x26F7, 0x3691])
def test_an_old_scale_can_have_a_setting_that_no_field_holds(cls: Any, setting: int) -> None:
    """These are the digits, the decimals and the divisions. No field holds 200 of them."""
    odd = (Property(setting, 200),)
    limits = Range(minimum=0, maximum=100)
    old = cls("Old", Rect(0, 0, 60, 150), tag="Float", range=limits, extra=odd)
    found = [*old.number_warnings(ProjectContents({"Float": FLOAT}, None, panel=CM5))]
    exponent = [text for text in found if "an exponent" in text]
    assert len(exponent) == (cls is not Slider)
    assert all("fewer decimals=" not in text for text in exponent)


def test_an_upright_bar_grows_only_for_an_exponent() -> None:
    """In C-more's simulator, a bar with 1 to 3 decimals showed -44444444 whole at each of these widths.

    Where the width grows, a bar one pixel narrower showed none. `spike/exponent/standard.py` measured this.
    """

    def wide(size: Any, theme: Any, places: int, **options: Any) -> int:
        with Panel(size, theme, tags=[FLOAT], **options) as hmi, Screen(1, "A", title_bar=False):
            bar("N", tag="Float", limits=(0, 100), decimals=places, look="up")
        return objects(hmi)[0].rect.width

    def both(size: Any, theme: Any) -> list[tuple[int, int]]:
        """Return the widths without and with exponents, for 0 to 3 decimals."""
        return [(wide(size, theme, n, exponents=False), wide(size, theme, n)) for n in range(4)]

    assert both(PANEL_4IN, CLASSIC) == [(113, 113), (117, 126), (117, 134), (120, 142)]
    assert both(PANEL_7IN, CLASSIC)[2:] == [(168, 168), (168, 177)]
    assert both(PANEL_4IN, MATERIAL_LIGHT)[2:] == [(110, 110), (110, 113)]
    assert all(before == after for before, after in both(PANEL_4IN, PLANT_LIGHT))


@pytest.mark.parametrize("add", [bar, slider, gauge])
def test_an_ea9_panel_shows_a_long_scale_next_to_hidden_digits(add: Any) -> None:
    """0.4.0 refused this `bar` and this `slider` too."""

    def build(size: Any) -> Any:
        hidden: Any = {"display.shown": False}
        options: Any = {"limits": (0, 9_999_999), "decimals": 1, "settings": hidden}
        return screens(size, lambda: add("N", tag="Float", at=(8, 60, 500, 300), **options))

    for size in (CM5, EA9) if add is gauge else (CM5,):
        with pytest.raises(LayoutError, match="need 8 digits, and C-more shows a number with an"):
            build(size)
    if add is not gauge:
        assert "9999999.0" in to_svg(build(EA9).screens[0], EA9)


@pytest.mark.parametrize("add", [numeric_display, numeric_entry])
def test_a_cm5_gives_no_warning_about_three_decimals(add: Any) -> None:
    """`docs/limits.md` says so."""

    def said(**options: Any) -> list[str]:
        def build() -> None:
            with Panel(CM5, PLANT_LIGHT, tags=[FLOAT], exponents=False), Screen(1, "A"):
                add("N", tag="Float", **options)

        return list(report(build).warnings)

    assert said(decimals=3) == []
    assert any("digits" in text for text in said(decimals=1, digits=4))


@pytest.mark.parametrize("size", [EA9, PANEL_EA3_4IN])
def test_which_numbers_give_a_warning_about_their_first_digits(size: Any) -> None:
    """`docs/limits.md` names these calls. In the simulators, the panels leave out the first digits without a sign."""

    def said(add: Any = numeric_display, **options: Any) -> bool:
        def build() -> None:
            with Panel(size, PLANT_LIGHT, tags=[FLOAT], exponents=False), Screen(1, "A"):
                add("N", tag="Float", **options)

        found = report(build)
        assert not found.errors
        return any("first" in text or "digits" in text for text in found.warnings)

    for add in (numeric_display, numeric_entry):
        assert said(add, decimals=3) and said(add, decimals=1, digits=4)
        assert not said(add, decimals=2)
        assert not said(add, decimals=3, limits=(0, 100))
        assert not said(add, decimals=1, digits=4, limits=(0, 100))
        point = {
            "use_decimal_point_tag": True,
            "decimal_point_tag": Tag("P", TagDataType.UNSIGNED_INT_16),
        }
        assert not said(add, settings=point)
    if size.ea9:
        scaling = {f"scaling.{name}": value for name, value in SCALED.items()}
        for add in (numeric_display, numeric_entry):
            assert not said(add, decimals=3, settings=scaling)
        for add in (bar, gauge, slider):
            assert not said(add, limits=(0, 99), digits=7, decimals=3)


SCALED = {"enabled": True, "plc1": 0, "plc2": 1, "display1": 0, "display2": 1}


@pytest.mark.parametrize(
    ("value", "places", "cm5", "ea9"),
    [
        (0.02, 0, "0", "2e-02"),
        (0.02, 1, "0.0", "2.0e-02"),
        (-0.004, 2, "0.00", "-4.00e-03"),
        (-0.4, 0, "0", "-4e-01"),
        (-0.4, 1, "-0.4", "-0.4"),
        (12_345_678, 1, "1.2e+07", "1.2e+07"),
    ],
)
def test_a_slider_of_a_cm5_rounds_a_small_number(
    value: Any, places: int, cm5: str, ea9: str
) -> None:
    """The simulator of C-more 9.03 did so with the box clear. Only a large number has an exponent there."""

    def add() -> None:
        slider("N", tag="Float", limits=(-50, 50), decimals=places)

    assert [preview(size, add, value) for size in (CM5, EA9)] == [[cm5], [ea9]]


@pytest.mark.parametrize("kind", [BarMeter, Slider, AnalogMeter])
def test_which_scales_of_an_ea9_panel_have_an_exponent(kind: Any) -> None:
    """With the box clear, the simulator of 6.80 showed 1000 in full next to a bar and a slider, also with 3 digits."""
    hidden, scale = (
        DigitalDisplay(shown=False, total_digits=3),
        Divisions(shown=True, major=2, decimals=0),
    )
    obj = kind(
        "S",
        Rect(8, 8, 400, 200),
        tag="Float",
        range=Range(minimum=0, maximum=1000),
        divisions=scale,
    )
    obj = replace(obj, display=hidden)

    def problems(size: PanelSize) -> str:
        return " ".join(obj.problems(ProjectContents({"Float": FLOAT}, None, panel=size)))

    assert "C-more shows a number with an exponent" in problems(CM5)
    assert ("C-more shows a number with an exponent" in problems(EA9)) is (kind is AnalogMeter)


def test_a_grown_number_leaves_room_for_an_exponent() -> None:
    """The sizes are points. 0.4.0 gave 48 to the bar and to the slider."""

    def font(size: Any, add: Any = bar, **options: Any) -> Any:
        def scale() -> None:
            add("N", tag="Float", limits=(0, 100), font="grow", at=(8, 8, 290, 200))

        (obj,) = objects(screens(size, scale, **options))
        return obj.display.font.size

    assert [font(CM5), font(CM5, exponents=False)] == [40, 48]
    assert font(EA9) == font(EA9, exponents=False)
    # An exponent always fits in a gauge, and no number within the limits of this slider has one.
    assert font(CM5, gauge) == font(CM5, gauge, exponents=False)
    assert font(CM5, slider) == font(CM5, slider, exponents=False) == 48


@pytest.mark.parametrize("exponents", [True, False])
def test_a_slider_of_a_cm5_warns_only_about_an_exponent_within_its_limits(exponents: bool) -> None:
    """999.96 has 4 digits and 1 decimal here. C-more rounds it to 1000.0, which needs 5 digits."""

    def warned(high: float) -> list[str]:
        def build() -> None:
            with Panel(CM5, PLANT_LIGHT, tags=[FLOAT], exponents=exponents), Screen(1, "A"):
                settings: Any = {"display.font": Font("Courier New", 24), "divisions.shown": False}
                options: Any = {"digits": 4, "decimals": 1, "settings": settings}
                slider("", tag="Float", limits=(0, high), at=(8, 80, 160, 110), **options)

        found = report(build)
        assert not found.errors
        return [text for text in found.warnings if "an exponent" in text]

    assert warned(999.9) == []
    said = warned(999.96)
    assert len(said) == exponents
    assert all("very large number with an exponent, such as 999.96 as 1.0e+03" in s for s in said)


def test_the_size_keeps_the_setting_of_an_old_project() -> None:
    old = replace(CM5, exponents=False)

    def shows(size: PanelSize, **options: Any) -> bool:
        with Panel(size, PLANT_LIGHT, **options) as hmi:
            pass
        return hmi.size.exponents

    assert [shows(CM5), shows(old), shows(old, exponents=True)] == [True, False, True]
    assert [shows(CM5, exponents=False), shows(CM5)] == [False, True]


@writes_tags
def test_the_note_needs_no_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    hmi, closed = screens(CM5, number, exponents=False), io.StringIO()
    closed.close()
    for n, stream in enumerate((None, closed)):
        with monkeypatch.context() as patch:
            patch.setattr(sys, "stderr", stream)
            assert box(write(tmp_path / f"{n}.eap9", hmi))
    assert capsys.readouterr().out == ""


@writes_tags
def test_the_note_names_panel_only_if_there_is_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old = read_ea9(write(tmp_path / "old.eap9", screens(CM5, number)))
    checked = write(tmp_path / "checked.eap9", screens(CM5, number, exponents=False))
    capsys.readouterr()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        write_ea9(tmp_path / "a.eap9", old.screens, old.tags, workspace=checked)
    assert capsys.readouterr().err == (
        "a.eap9: Disable Exponent Notation is checked in checked.eap9, so your screens show no exponents there.\n"
    )


@writes_tags
def test_the_warning_about_an_old_screen_names_the_missing_digits(tmp_path: Path) -> None:
    old = read_ea9(write(tmp_path / "old.eap9", screens(EA9, number)))
    for size, missing in ((EA9, True), (CM5, False)):
        own = screens(size, number, number=2, exponents=False).screens
        with pytest.warns(UserWarning) as caught:
            write_ea9(tmp_path / "a.eap9", [*own, *old.screens], old.tags)
        assert ("leaves out the first digits" in str(caught[0].message)) is missing


def test_exponents_is_true_or_false() -> None:
    with pytest.raises((LayoutError, ValueError), match="exponents=0. Pass True or False."):
        Panel(CM5, exponents=0)  # ty: ignore[invalid-argument-type]
