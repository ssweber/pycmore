"""Check the width of a text, and the width that each object leaves for it, against C-more 9.03.

The numbers are from pictures of C-more 9.03. `tests/test_ea9_text_width_live.py` takes such pictures again.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._draw import Lines
from pycmore.ea9._font_widths import font_widths
from pycmore.ea9._fonts import EA9_FONTS, Font
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN
from pycmore.ea9.build import (
    button,
    clock,
    lamp,
    language_button,
    numeric_display,
    panel,
    recipe_button,
    screen,
    screen_button,
    selector,
    switch,
    system_button,
    text,
    text_display,
    up_down,
    valve,
)
from pycmore.ea9.kinds.buttons import SwitchStyle
from pycmore.ea9.kinds.up_downs import UpDownStyle
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.ea9_reports import report

# The font, its size, bold, italic, whether the text is on a button, the text, and the least room in which C-more
# showed it on one line. With one pixel less, C-more broke it. A text that is not on a button is a static text.
MEASURED = [
    ("Arial", 26, False, False, False, "Größe 5 µm", 177),
    ("Arial", 22, False, False, True, "Vacuum On", 146),
    ("Arial", 48, True, False, False, "Temperature", 382),
    ("Arial", 20, True, False, True, "Drive Ready", 144),
    ("Arial", 48, False, True, False, "Type Y Key", 329),
    ("Arial", 26, False, True, True, "Boiler Feed", 170),
    ("Arial", 48, True, True, False, "Yield", 150),
    ("Arial", 40, True, True, True, "Guard open", 291),
    ("Arial Black", 9, False, False, False, "Yesterday Total", 105),
    ("Arial Black", 40, False, False, True, "Wash cycle", 326),
    ("Arial Black", 24, True, False, False, "12m³/h²", 131),
    ("Arial Black", 48, True, False, True, "Work Offset", 415),
    ("Arial Black", 40, False, True, False, "Type Y Key", 330),
    ("Arial Black", 32, False, True, True, "Overview", 216),
    ("Arial Black", 22, True, True, False, "Motor overload", 238),
    ("Arial Black", 40, True, True, True, "Fill Drain", 260),
    ("Comic Sans MS", 12, False, False, False, "Light curtain clear", 138),
    ("Comic Sans MS", 15, False, False, True, "Safety Gate", 115),
    ("Comic Sans MS", 9, True, False, False, "TOTAL FLOW", 83),
    ("Comic Sans MS", 40, True, False, True, "Acknowledge", 319),
    ("Comic Sans MS", 15, False, True, False, "Set Time", 86),
    ("Comic Sans MS", 36, False, True, True, "Press Start", 262),
    ("Comic Sans MS", 22, True, True, False, "Température élevée", 279),
    ("Comic Sans MS", 28, True, True, True, "Water Temp.", 242),
    ("Courier New", 28, False, False, False, "12m³/h²", 153),
    ("Courier New", 15, False, False, True, "Total Water Volume", 208),
    ("Courier New", 48, True, False, False, "Set ΔT 5", 307),
    ("Courier New", 24, True, False, True, "Filter Dirty", 230),
    ("Courier New", 48, False, True, False, "Low Voltage", 422),
    ("Courier New", 12, False, True, True, "Température élevée", 173),
    ("Courier New", 40, True, True, False, "Press Start", 350),
    ("Courier New", 48, True, True, True, "Tank level", 384),
    ("Georgia", 22, False, False, False, "Previous Screen", 205),
    ("Georgia", 10, False, False, True, "Vorwärts Tür", 76),
    ("Georgia", 16, True, False, False, "Fault: Pump V11", 175),
    ("Georgia", 32, True, False, True, "AV Test", 165),
    ("Georgia", 15, False, True, False, "Lubrication OK", 139),
    ("Georgia", 36, False, True, True, "Low Voltage", 272),
    ("Georgia", 26, True, True, False, "Łódź–Žižkov", 227),
    ("Georgia", 36, True, True, True, "Пуск насос", 291),
    ("Impact", 28, False, False, False, "Temperature", 197),
    ("Impact", 10, False, False, True, "AUTO / MANUAL", 78),
    ("Impact", 40, True, False, False, "Set ΔT 5", 169),
    ("Impact", 9, True, False, True, "Vorwärts Tür", 63),
    ("Impact", 10, False, True, False, "Guard closed", 70),
    ("Impact", 12, False, True, True, "Año Nº 7", 50),
    ("Impact", 28, True, True, False, "12m³/h²", 119),
    ("Impact", 32, True, True, True, "Tare Weight", 206),
    ("Kino MT", 40, False, False, False, "Año Nº 7", 157),
    ("Kino MT", 12, False, False, True, "Setpoint 11.5 bar", 88),
    ("Kino MT", 16, True, False, False, "Año Nº 7", 62),
    ("Kino MT", 40, True, False, True, "Low Voltage", 219),
    ("Kino MT", 36, False, True, False, "Water Temp.", 200),
    ("Kino MT", 32, False, True, True, "Press Start", 149),
    ("Kino MT", 15, True, True, False, "Air pressure low", 109),
    ("Kino MT", 32, True, True, True, "Press Start", 149),
    ("Tahoma", 22, False, False, False, "Überlast", 105),
    ("Tahoma", 40, False, False, True, "Acknowledge", 307),
    ("Tahoma", 28, True, False, False, "Work Offset", 221),
    ("Tahoma", 22, True, False, True, "Vorwärts Tür", 188),
    ("Tahoma", 40, False, True, False, "Press Start", 252),
    ("Tahoma", 18, False, True, True, "Año Nº 7", 97),
    ("Tahoma", 48, True, True, False, "Größe 5 µm", 375),
    ("Tahoma", 40, True, True, True, "Fill Drain", 239),
    ("Times New Roman", 48, False, False, False, "TOTAL FLOW", 399),
    ("Times New Roman", 36, False, False, True, "To Tank 7", 189),
    ("Times New Roman", 48, True, False, False, "AV Test", 227),
    ("Times New Roman", 28, True, False, True, "Yard Pump", 180),
    ("Times New Roman", 40, False, True, False, "Acknowledge", 280),
    ("Times New Roman", 32, False, True, True, "Work Offset", 196),
    ("Times New Roman", 24, True, True, False, "Set ΔT 5", 111),
    ("Times New Roman", 48, True, True, True, "Wash cycle", 289),
    ("Trebuchet MS", 40, False, False, False, "Set ΔT 5", 197),
    ("Trebuchet MS", 32, False, False, True, "Tare Weight", 222),
    ("Trebuchet MS", 22, True, False, False, "12m³/h²", 114),
    ("Trebuchet MS", 48, True, False, True, "Vacuum On", 335),
    ("Trebuchet MS", 32, False, True, False, "Guard open", 219),
    ("Trebuchet MS", 48, False, True, True, "Yard Pump", 304),
    ("Trebuchet MS", 48, True, True, False, "Drive Ready", 367),
    ("Trebuchet MS", 40, True, True, True, "TOTAL FLOW", 322),
    ("Verdana", 20, False, False, False, "Łódź–Žižkov", 156),
    ("Verdana", 48, False, False, True, "Water Temp.", 401),
    ("Verdana", 36, True, False, False, "Drive Ready", 319),
    ("Verdana", 28, True, False, True, "Drive Ready", 244),
    ("Verdana", 48, False, True, False, "AV Test", 242),
    ("Verdana", 36, False, True, True, "Überlast", 196),
    ("Verdana", 32, True, True, False, "Overview", 217),
    ("Verdana", 48, True, True, True, "Water Temp.", 455),
    # From 80 points on, C-more draws these two one pixel larger.
    ("Times New Roman", 72, False, False, False, "Yard", 188),
    ("Times New Roman", 80, False, False, False, "Yard", 210),
    ("Times New Roman", 100, False, False, False, "Yard", 263),
    ("Times New Roman", 72, False, True, False, "Yard", 185),
    ("Times New Roman", 80, False, True, False, "Yard", 206),
    ("Times New Roman", 100, False, True, False, "Yard", 258),
    # The letters of a static text do not move closer together.
    ("Arial", 12, False, False, False, "Tank level", 68),
    ("Arial", 12, False, False, True, "Tank level", 67),
    ("Arial", 11, True, False, False, "Total Water Volume", 121),
    ("Arial", 11, True, False, True, "Total Water Volume", 119),
    # Words with other characters.
    ("Arial", 11, False, False, True, "Süßöläpfel", 62),
    ("Arial", 11, False, False, True, "≤40€≥20Ω", 60),
]
WORD, STOP = "Unconfirmed", "STOP"
BOLD, LARGE = Font("Arial", 11, bold=True), Font("Arial", 16, bold=True)
ON_OFF: Any = {"on.font": BOLD, "off.font": BOLD}
CONTENT: Any = {"content.font": BOLD}
SYSTEM: Any = {"content.font": LARGE}
ONE_BUTTON: Any = {"object_style": UpDownStyle.ONE_BUTTON, "content.text": WORD, **CONTENT}
SLIDE: Any = {"look": SwitchStyle.SLIDE_ACROSS, **ON_OFF}
LEVER: Any = {"look": SwitchStyle.LEVER_ACROSS, **ON_OFF}

Add = Callable[..., object]
# A call that adds an object, its settings, its height, and for each frame the least width at which C-more showed the
# word on one line. At one pixel less, C-more broke it. A height of None is the width.
ROOMS: dict[str, tuple[Add, dict[str, Any], int | None, dict[str, int]]] = {
    "text": (
        partial(text, WORD),
        {"content.font": BOLD},
        60,
        {"simple": 80, "aqua": 99, "double": 97, "raised": 99},
    ),
    "button": (
        partial(button, WORD, tag="Bit"),
        ON_OFF,
        60,
        {"simple": 80, "aqua": 88, "double": 88, "raised": 96},
    ),
    "button with a label": (
        partial(button, WORD, tag="Bit", label="P"),
        ON_OFF,
        110,
        {"simple": 82, "aqua": 98, "raised": 114},
    ),
    "screen_button": (
        partial(screen_button, WORD, to=1),
        CONTENT,
        60,
        {"simple": 80, "raised": 96},
    ),
    "recipe_button": (
        partial(recipe_button, WORD, values={"Int": 1}),
        CONTENT,
        60,
        {"simple": 80, "raised": 96},
    ),
    "system_button": (
        partial(system_button, WORD, action="screen_off"),
        SYSTEM,
        60,
        {"simple": 123, "aqua": 131, "double": 129, "raised": 137},
    ),
    "system_button with a label": (
        partial(system_button, WORD, action="screen_off", label="P"),
        SYSTEM,
        110,
        {"simple": 125, "aqua": 141, "raised": 155},
    ),
    "round system_button": (
        partial(system_button, WORD, action="screen_off", look="round"),
        SYSTEM,
        None,
        {"simple": 183, "aqua": 191, "raised": 197},
    ),
    "language_button": (
        partial(language_button, WORD, language=2),
        SYSTEM,
        60,
        {"simple": 123, "aqua": 131, "double": 129, "raised": 137},
    ),
    "lamp": (
        partial(lamp, "P", tag="Bit", on="1", off=WORD),
        ON_OFF,
        130,
        {"simple": 82, "aqua": 110, "double": 108, "raised": 118},
    ),
    "text_display": (
        partial(text_display, "P", tag="Bit", on="1", off=WORD),
        ON_OFF,
        110,
        {"simple": 82, "aqua": 110, "double": 108, "raised": 118},
    ),
    "first of a row": (
        partial(selector, "P", tag="Int", states={1: WORD, 2: "Off", 4: "On"}, look="row"),
        ON_OFF,
        110,
        {"simple": 240, "aqua": 280, "double": 274, "raised": 314},
    ),
    "last of a row": (
        partial(selector, "P", tag="Int", states={1: "On", 2: "Off", 4: WORD}, look="row"),
        ON_OFF,
        110,
        {"simple": 242, "aqua": 282, "raised": 316},
    ),
    "column": (
        partial(selector, "P", tag="Int", states={1: WORD, 2: "Off", 4: "On"}, look="column"),
        ON_OFF,
        220,
        {"simple": 82, "aqua": 106, "double": 104, "raised": 128},
    ),
    "up_down": (
        partial(up_down, "P", tag="Int", step=1),
        ONE_BUTTON,
        110,
        {"simple": 82, "aqua": 98, "raised": 114},
    ),
    "slide": (
        partial(switch, "P", tag="Bit", on=WORD, off=WORD),
        SLIDE,
        110,
        {"none": 415, "simple": 415, "double": 431, "raised": 447},
    ),
    "short slide": (
        partial(switch, "P", tag="Bit", on=STOP, off=STOP),
        SLIDE,
        110,
        {"none": 190, "simple": 190, "double": 206, "raised": 222},
    ),
    "short lever": (
        partial(switch, "P", tag="Bit", on=STOP, off=STOP),
        LEVER,
        110,
        {"none": 180, "simple": 180, "raised": 212},
    ),
    "valve": (
        partial(valve, "P", opened="Bit", closed="Bit2"),
        {"text_font": BOLD, "texts": (WORD,) * 3},
        130,
        {"simple": 82, "aqua": 109, "raised": 117},
    ),
}
CASES = [
    (name, frame, least) for name, (*_, found) in ROOMS.items() for frame, least in found.items()
]


def add(name: str, frame: str, width: int, at: tuple[int, int] = (0, 0)) -> None:
    """Add the object *name* of `ROOMS` with *width* pixels at *at*."""
    call, settings, height, _ = ROOMS[name]
    call(at=(*at, width, height or width), settings={**settings, "frame": frame})


@pytest.mark.parametrize(("name", "size", "bold", "italic", "kerned", "line", "width"), MEASURED)
def test_a_text_is_as_wide_as_c_more_showed(
    name: str, size: int, bold: bool, italic: bool, kerned: bool, line: str, width: int
) -> None:
    lines = Lines((line,), Font(name, size, bold, italic), kerned)
    assert lines.text_width(line, micro=False) == (width, width)


@pytest.mark.parametrize(("name", "frame", "least"), CASES)
def test_an_object_leaves_the_width_that_c_more_showed(name: str, frame: str, least: int) -> None:
    def breaks(width: int) -> bool:
        def fill() -> None:
            with panel(PANEL_7IN), screen(1, "Test", title_bar=False):
                add(name, frame, width)

        errors, found = report(fill)
        assert errors == ()
        return any("breaks the word" in line for line in found)

    assert not breaks(least)
    assert breaks(least - 1)


@pytest.mark.parametrize(
    ("size", "italic", "needed"),
    [(60, 0, 196), (72, 0, 235), (80, 0, 262), (96, 0, 316), (100, 0, 328)]
    + [(60, 1, 198), (72, 1, 238), (80, 1, 265), (96, 1, 319), (100, 1, 332)],
)
def test_a_number_in_times_new_roman_gets_enough_room(size: int, italic: int, needed: int) -> None:
    """C-more 9.03 broke 12345 into two lines at one pixel less than *needed*."""
    line = Lines(("0",), Font("Times New Roman", size, italic=bool(italic)))
    found = line.number_width("12345", micro=False)
    # C-more draws the digits 1 or 2 percent closer together. pycmore does not count on that.
    assert needed <= found <= 1.03 * needed


@pytest.mark.parametrize(
    ("frame", "number", "time"),
    [("simple", 44, 60), ("aqua", 71, 87), ("double", 69, 85), ("raised", 79, 95)],
)
def test_a_value_with_a_label_leaves_the_width_that_c_more_showed(
    frame: str, number: int, time: int
) -> None:
    """At these widths, C-more 9.03 showed 12345 and 23:13:00 whole. At a pixel less, it broke them."""

    def problems(call: Callable[..., Any], width: int, more: dict[str, Any]) -> int:
        def fill() -> None:
            settings = {"value.font": Font("Arial", 12), "frame": frame, **more}
            with panel(PANEL_7IN, tags=tags), screen(1, "Test", title_bar=False):
                call("P", at=(0, 0, width, 90), settings=settings)

        return sum("which needs" in line for found in report(fill) for line in found)

    tags = [Tag("Int", TagDataType.UNSIGNED_INT_16)]
    shown = partial(numeric_display, tag="Int", digits=5)
    for call, least, more in ((shown, number, {}), (clock, time, {"content": "time"})):
        assert (problems(call, least - 1, more), problems(call, least, more)) == (1, 0)


# Texts in Arial, and the least room in which EA1-PGM 4.51 showed them on one line.
MICRO = [
    ("Насос", 12, False, False, 45),
    ("Клапан", 12, False, False, 51),
    ("Щит", 9, True, False, 23),
    ("Щит", 10, False, False, 23),
    ("Уровень", 16, True, False, 90),
    ("Στάθμη", 12, False, False, 50),
    ("Ψύξη", 12, False, False, 34),
    ("Bơm", 24, False, False, 69),
    ("Nhiệt", 20, True, True, 67),
    ("Up", 100, False, False, 170),
    ("11", 80, False, False, 120),
    ("Run", 80, True, False, 207),
    ("Min", 100, True, False, 229),
]


@pytest.mark.parametrize(("line", "size", "bold", "italic", "needed"), MICRO)
def test_a_text_that_a_c_more_micro_shows_whole_gets_no_warning(
    line: str, size: int, bold: bool, italic: bool, needed: int
) -> None:
    lines = Lines((line,), Font("Arial", size, bold, italic))
    assert lines.wrapped(needed, micro=True) == (lines, None)
    assert lines.wrapped(needed * 3 // 4, micro=True)[1] == line


def test_the_preview_breaks_the_words_of_a_text_display_where_c_more_does() -> None:
    """The room is the whole width without a frame of one pixel, so 147 pixels need an object of 149."""
    font = Font("Arial", 18, bold=True)
    settings: Any = {"on.font": font, "off.font": font}

    def lines(width: int) -> list[str]:
        with panel(PANEL_4IN) as hmi, screen(1, "Test", title_bar=False):
            guard = partial(text_display, "Label", tag="G", on="Guard open", off="Guard closed")
            guard(width=width, height=90, settings=settings)
        return re.findall(
            r">([^<>]*(?:Guard|closed)[^<>]*)</text>", to_svg(hmi.screens[0], PANEL_4IN)
        )

    assert lines(149) == ["Guard closed"]
    assert lines(148) == lines(144) == ["Guard", "closed"]


def test_every_font_and_style_has_widths() -> None:
    for name in EA9_FONTS.text:
        for style in range(4):
            found = font_widths(name, style)
            assert found is not None and {"A", "0", " ", "~", "ü"} <= found.widths.keys(), (
                name,
                style,
            )


def test_the_widths_are_those_of_the_font_files() -> None:
    folder = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\Font")
    if not folder.is_dir():
        pytest.skip("C-more 9.03 is not installed.")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))
    import font_widths as tool

    assert tool.TABLE.read_text(encoding="utf-8") == tool.table(folder)
