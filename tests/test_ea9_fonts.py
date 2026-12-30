"""Check which fonts a caller can name on each kind of panel, and what pycmore writes for them."""

from __future__ import annotations

import copy
import re
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import build
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._calls import KINDS, _switch
from pycmore.ea9._container import MICRO, parse_container
from pycmore.ea9._convert import screen_from_record, screen_to_record
from pycmore.ea9._draw import Lines, between_sides
from pycmore.ea9._fonts import (
    EA9_FONTS,
    MICRO_FONTS,
    Font,
    FontName,
    PanelFonts,
    _Entry,
    _entry_font,
    _font_map,
    _read_list,
    add_fonts,
    cell,
    fonts_for,
    missing_characters,
    stored_font,
)
from pycmore.ea9._micro import TYPES
from pycmore.ea9._object import Caption, ProjectContents, StyledObject, get_field
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._records import parse_screen
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import FontRef
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    Screen,
    button,
    group,
    row,
    text,
)
from pycmore.ea9.kinds.selectors import RadioButton
from pycmore.ea9.kinds.strings import DynamicText
from pycmore.ea9.kinds.texts import StaticText
from pycmore.ea9.kinds.trends import LineTrendGraph
from pycmore.ea9.micro import write_micro
from pycmore.ea9.project import _base, _font_problems, write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.micro_candidates import KOYO_SIZES, micro_screen
from tests.test_ea9_feel import NEEDED_ON_MICRO, SHORTEST, _good

from .ea9_reports import whole_texts

PROGRAMS = Path(r"C:\Program Files (x86)\AutomationDirect")
EA9_NAMES = (
    "Arial, Arial Black, Comic Sans MS, Courier New, Georgia, Impact, Kino MT, Tahoma, "
    "Times New Roman, Trebuchet MS, Verdana"
)
MICRO_NAMES = (
    "Arial, KOYO4x6LO, KOYO6x6LO, KOYO6x6LOB, KOYO6x8LO, KOYO8x16LO, KOYO8x32LO, KOYO8x64LO, "
    "KOYO16x16LO, KOYO16x32LO, KOYO16x64LO, KOYO32x16LO, KOYO32x32LO, KOYO32x64LO, DSEG7 Classic, "
    "DSEG7 Classic Mini, DSEG7 Modern, DSEG7 Modern Mini, DSEG14 Classic, DSEG14 Classic Mini, "
    "DSEG14 Modern, DSEG14 Modern Mini"
)
ON_EA9 = f"is not a font of C-more EA9 or CM5. Use one of these: {EA9_NAMES}."
ON_MICRO = f"is not a font of C-more Micro. Use one of these: {MICRO_NAMES}."
CHOICE = (
    f"For C-more EA9 or CM5, use one of these: {EA9_NAMES}. "
    f"For C-more Micro, use one of these: {MICRO_NAMES}."
)
CALIBRI = stored_font("Calibri", 16)
SEGMENTS = Font(FontName.DSEG7_CLASSIC, 20)
VERDANA = Font(FontName.VERDANA, 11)


def _size(name: str) -> int:
    """Return a size that the font *name* can have."""
    pixels = cell(name)
    return 16 if pixels is None else KOYO_SIZES[pixels[1]]


def _first_section() -> bytes:
    section = _base().sections[0]
    assert section is not None
    return section


def _note(font: Font) -> StaticText:
    return StaticText("Note", Rect(10, 20, 200, 90), content=Caption(text="Hello", font=font))


# What a caller can name


@pytest.mark.parametrize("name", FontName)
def test_a_font_name_and_its_text_are_the_same_font(name: FontName) -> None:
    font = Font(name, _size(name))
    assert font == Font(name.value, _size(name))
    assert repr(font) == repr(Font(name.value, _size(name)))
    assert type(font.name) is str


@pytest.mark.parametrize("name", FontName)
@pytest.mark.parametrize("bold", [False, True])
@pytest.mark.parametrize("italic", [False, True])
def test_every_font_can_have_every_style(name: str, bold: bool, italic: bool) -> None:
    font = Font(name, _size(name), bold, italic)
    assert (font.bold, font.italic) == (bold, italic)


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: Font("Calibri", 16), f"'Calibri' is not a font of C-more. {CHOICE}"),
        (lambda: Font("Arial Narrow", 16), f"'Arial Narrow' is not a font of C-more. {CHOICE}"),
        (
            lambda: Font("Veranda", 16),
            f"'Veranda' is not a font of C-more. Did you mean 'Verdana'? {CHOICE}",
        ),
        (
            lambda: Font("courier new ", 16),
            f"'courier new ' is not a font of C-more. Did you mean 'Courier New'? {CHOICE}",
        ),
        (
            lambda: Font("KOYO6x8", 6),
            f"'KOYO6x8' is not a font of C-more. Did you mean 'KOYO6x8LO'? {CHOICE}",
        ),
        (
            lambda: Font("Arial Bold", 16),
            "'Arial Bold' is a style of Arial. Write Font(\"Arial\", 16, bold=True).",
        ),
        (
            lambda: Font("times new roman bold italic", 9),
            "'times new roman bold italic' is a style of Times New Roman. "
            'Write Font("Times New Roman", 9, bold=True, italic=True).',
        ),
        (
            lambda: Font("Tahoma Italic", 9, bold=True),
            "'Tahoma Italic' is a style of Tahoma. "
            'Write Font("Tahoma", 9, bold=True, italic=True).',
        ),
        (
            lambda: Font("Arial Regular", 16),
            "'Arial Regular' is a style of Arial. Write Font(\"Arial\", 16).",
        ),
        (lambda: replace(CALIBRI, size=9), f"'Calibri' is not a font of C-more. {CHOICE}"),
        *(
            (
                lambda name=name: Font(name, 16),
                f"pycmore cannot write the font {name!r}. {CHOICE}",
            )
            for name in EA9_FONTS.other
        ),
        (lambda: Font("Arial", 501), "The size of a font is 501. It must be 1 to 500."),
        (
            lambda: Font("KOYO8x16LO", 16),
            "The size of KOYO8x16LO is 16. Pass 12. This font has no other size, because each "
            "character has 8 x 16 pixels.",
        ),
    ],
)
def test_a_font_that_no_panel_has_is_refused(make: Any, message: str) -> None:
    with pytest.raises(ValueError) as caught:
        make()
    assert str(caught.value) == message


# What each panel has

PANELS = [
    pytest.param(PANEL_7IN, VERDANA, SEGMENTS, ON_EA9, id="EA9 or CM5"),
    pytest.param(PANEL_EA3_4IN, SEGMENTS, VERDANA, ON_MICRO, id="Micro"),
]


def _paths(function: str, cls: type[StyledObject]) -> dict[str, str]:
    """Return the path of each font of a *cls* that *function* adds, by the name of its setting."""
    known = KINDS[function].settings(cls)
    return {name: s.props[-1].path for name, s in known.items() if isinstance(s.rule, FontRef)}


def _add(size: PanelSize, function: str, form: int, settings: dict[str, object]) -> Any:
    """Return the objects of a screen that only *function* fills."""
    arguments = _good(function, form)
    first = [arguments.pop(name) for name in ("text", "label", "file") if name in arguments]
    if size.micro:
        settings = NEEDED_ON_MICRO.get(function, {}) | settings
    with Panel(size) as hmi, Screen(1, "Test", title_bar=False), row():
        KINDS[function].function(*first, **arguments, settings=settings)
    return hmi.screens[0].objects


@pytest.mark.parametrize(("size", "good", "bad", "problem"), PANELS)
@pytest.mark.parametrize(("function", "form"), SHORTEST)
@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_each_object_names_a_font_in_the_same_way(
    function: str, form: int, size: PanelSize, good: Font, bad: Font, problem: str
) -> None:
    cls = type(_add(PANEL_7IN, function, form, {})[-1])
    if size.micro and cls.__name__ not in TYPES:
        pytest.skip(f"C-more Micro has no {cls.__name__}.")
    if size.micro and cls is RadioButton and "tags" in _good(function, form):
        pytest.skip("On a C-more Micro, such a selector needs off=.")
    rules = {prop.path: prop.rule for prop in cls.SETTINGS}
    # C-more Micro shows the text of a tag only in a KOYO font.
    koyo = {
        prop.path for prop in cls.SETTINGS if size.micro and prop.id in TYPES[cls.__name__].koyo
    }
    # The numbers next to the scale of a bar or a gauge have no font of their own there.
    lacks = {
        prop.path
        for prop in cls.SETTINGS
        if size.micro and not TYPES[cls.__name__].accepts(prop.id)
    }
    apart = {
        prop.path for prop in cls.SETTINGS if size.micro and prop.id in TYPES[cls.__name__].apart
    }
    accepted = set()
    for name, path in _paths(function, cls).items():
        if path in lacks:
            with pytest.raises(LayoutError, match="does not have this setting in C-more Micro"):
                _add(size, function, form, {name: good})
            continue
        with pytest.raises(LayoutError) as caught:
            _add(size, function, form, {name: bad})
        (line,) = caught.value.problems
        assert f": {function} " in line and "test_ea9_fonts.py" in line
        assert line.endswith(f"settings['{name}'] is not valid. {bad.name!r} {problem}")
        if path == "number_font" and cls is LineTrendGraph and size.micro:
            # Nobody can change the font of the scale of a trend there.
            with pytest.raises(LayoutError, match="always have the font KOYO6x8LO there"):
                _add(size, function, form, {name: good})
            continue

        settings: dict[str, object] = {}
        switch = _switch(path, rules)
        if switch is not None and not (path == "label.font" and "label" in _good(function, form)):
            by_label = switch == "label.shown" and "label" in KINDS[function].settings()
            settings |= {"label": "Above"} if by_label else {switch: True}
        fonts = [good, Font("Arial", 11)]
        if path in koyo:
            for font in fonts:
                with pytest.raises(LayoutError, match="shows only in a KOYO font. Use Font"):
                    _add(size, function, form, settings | {name: font})
            fonts = [Font("KOYO8x16LO", 12)]
        for font in fonts:
            try:
                *others, obj = _add(size, function, form, settings | {name: font})
            except LayoutError as error:
                # Some objects show no text at first, such as an `up_down` with two buttons.
                assert all("has no effect" in line for line in error.problems)
            else:
                if path in apart:  # The label is a text of its own.
                    assert isinstance(obj, StaticText) and obj.content.font == font
                else:
                    # Its texts can be objects of their own, before or after it.
                    main = next(o for o in (*others, obj) if type(o) is cls) if apart else obj
                    assert get_field(main, path) == font
                accepted.add(path)
    assert accepted or not _paths(function, cls)


@pytest.mark.parametrize(("size", "good", "bad", "problem"), PANELS)
@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_a_theme_can_have_only_the_fonts_of_the_panel(
    size: PanelSize, good: Font, bad: Font, problem: str
) -> None:
    with Panel(size, replace(PLANT_LIGHT, title_font=good)) as hmi, Screen(1, "Test"):
        text("A")
    (bar,) = (obj for obj in hmi.screens[0].objects if obj.name == "ST_Title")
    assert isinstance(bar, StaticText)
    assert bar.content.font == good

    with pytest.raises(LayoutError) as caught:
        Panel(size, replace(PLANT_LIGHT, title_font=bad, note_font=bad))
    lines = caught.value.problems
    assert [re.sub(r"at \S+:\d+", "at HERE", line) for line in lines] == [
        f"Panel() at HERE: {name} of the theme is not valid. {bad.name!r} {problem}"
        for name in ("title_font", "note_font")
    ]


# What pycmore writes


def test_a_font_that_pycmore_adds_has_only_the_flags_of_its_styles() -> None:
    styles = [(False, False), (True, False), (False, True), (True, True)]
    section, _ = add_fonts(_first_section(), [Font("Verdana", 16, *style) for style in styles])
    assert [entry.flags for entry in _read_list(section)[0]] == [0, 1, 2, 3]


def test_a_font_that_no_panel_has_is_read_and_written_back() -> None:
    section, numbers = add_fonts(_first_section(), [CALIBRI])
    assert _font_map(_read_list(section)[0]) == {CALIBRI: 0}
    assert add_fonts(section, [CALIBRI]) == (section, numbers)

    template = parse_screen(_base().screens[0])
    record = screen_to_record(
        ea9_objects.Screen(1, "", (_note(CALIBRI),)), fonts=numbers, template=template
    )
    read = screen_from_record(record, fonts=numbers)
    (note,) = read.objects
    assert isinstance(note, StaticText)
    assert note.content.font == CALIBRI == copy.deepcopy(note).content.font
    assert screen_to_record(read, fonts=numbers) == record


@pytest.mark.parametrize("font", [CALIBRI, SEGMENTS])
def test_a_new_ea9_project_has_only_its_own_fonts(tmp_path: Path, font: Font) -> None:
    message = (
        f"Screen 1 'Pumps', StaticText 'Note': content.font is not valid. {font.name!r} {ON_EA9}"
    )
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        write_ea9(tmp_path / "p.eap9", [ea9_objects.Screen(1, "Pumps", (_note(font),))], [])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("font", [CALIBRI, VERDANA])
def test_a_new_micro_project_has_only_its_own_fonts(tmp_path: Path, font: Font) -> None:
    message = (
        f"Screen 1 'Pumps', StaticText 'Note': content.font is not valid. {font.name!r} {ON_MICRO}"
    )
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        write_micro(tmp_path / "p.mgp", [micro_screen(1, "Pumps", (_note(font),))], [])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("name", "charset", "known"),
    [
        *((name, charset, True) for name in ("Arial", "Verdana") for charset in (0, 1)),
        ("Verdana", 2, False),
        ("Verdana", 204, False),
        ("Wingdings", 1, False),
        ("Comic Neue", 0, True),
        ("Comic Neue", 1, False),
    ],
)
def test_only_a_font_of_c_more_can_have_the_character_set_1(
    name: str, charset: int, known: bool
) -> None:
    found = _entry_font(_Entry(3, name, charset, 12, 0))
    assert found == (stored_font(name, 12) if known else None)


def test_a_new_project_can_have_a_c_more_font_that_only_a_file_can_name(tmp_path: Path) -> None:
    classic = stored_font("Classic", 1)
    write_ea9(tmp_path / "p.eap9", [ea9_objects.Screen(1, "", (_note(classic),))], [])
    section = parse_container((tmp_path / "p.eap9").read_bytes()).sections[0]
    assert section is not None
    assert _font_map(_read_list(section)[0]) == {classic: 0}


@pytest.mark.parametrize("name", MICRO_FONTS.text)
@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_a_micro_project_has_the_font_that_the_caller_named(tmp_path: Path, name: str) -> None:
    font = Font(name, _size(name))
    with Panel(PANEL_EA3_4IN) as hmi, Screen(1, "Test", title_bar=False):
        text("12.5", height=80, font=font)
    write_micro(tmp_path / "p.mgp", hmi.screens, [])
    section = parse_container((tmp_path / "p.mgp").read_bytes(), MICRO).sections[0]
    assert section is not None
    (entry,) = _read_list(section)[0]
    assert (entry.name, entry.charset, entry.size, entry.flags) == (name, 0, _size(name), 0)


def test_a_problem_names_the_fonts_of_the_panel() -> None:
    fonts = PanelFonts("C-more Test", ("Arial", "DSEG7 Classic"))
    objects = (_note(Font("Arial", 9)), replace(_note(VERDANA), name="Other"))
    (problem,) = _font_problems([ea9_objects.Screen(1, "", objects)], fonts)
    assert problem == (
        "Screen 1 '', StaticText 'Other': content.font is not valid. "
        "'Verdana' is not a font of C-more Test. Use one of these: Arial, DSEG7 Classic."
    )
    assert fonts.missing(SEGMENTS) is None


# How wide a text is


@pytest.mark.parametrize(
    ("font", "line", "width"),
    [
        # The widths in the font files. At 15 points, Arial and Verdana have 19 pixels, and most others 20.
        (Font("Arial", 15), "8888", 4 * 0.556 * 19),
        (Font("Verdana", 15), "8888", 4 * 0.636 * 19),
        (Font("Verdana", 15, bold=True), "8888", 4 * 0.711 * 19),
        (Font("Verdana", 15), "MM", 2 * 0.843 * 19),
        (Font("Kino MT", 15), "MM", 2 * 0.656 * 20),
        # Fonts with characters of the same width. C-more spreads those of the regular Courier New by 7 percent.
        (Font("Courier New", 15), "iiMM", 4 * 0.6 * 18 * 1.07),
        (Font("DSEG7 Classic", 15), "12.5", 3 * 0.816 * 20),
        (Font("KOYO6x8LO", 6), "iiMM", 4 * 6),
        (Font("KOYO32x16LO", 12), "iiMM", 4 * 32),
        (Font("KOYO32x16LO", 12), "25 \xb0C", 5 * 32),
        (Font("KOYO8x64LO", 48), "\xb5\xb0\xe9", 3 * 8),
        # In the three smallest fonts, the space and the signs have 3 pixels, and the letters with
        # accents have 6.
        (Font("KOYO4x6LO", 5), "25 \xb0C", 3 * 4 + 2 * 3),
        (Font("KOYO6x6LOB", 5), "\xb5\xe9", 3 + 6),
        # A font that pycmore does not know counts as Arial.
        (CALIBRI, "8888", 4 * 0.556 * 20),
    ],
)
def test_the_width_of_a_text_depends_on_its_font(font: Font, line: str, width: float) -> None:
    # C-more rounds each character down to 1/64 of a pixel.
    assert Lines((line,), font).width(line)[0] == pytest.approx(width, abs=0.1)


# The width in pixels of the ink of each static text in pictures of C-more 9.03, at 12 points: regular and bold.
TEXTS = ("Pump 1 Running", "Tank Level", "EMERGENCY STOP", "12345.67")
DRAWN = {
    "Arial": ((110, 72, 140, 60), (118, 77, 140, 61)),
    "Arial Black": ((140, 95, 165, 78), (141, 96, 165, 79)),
    "Comic Sans MS": ((110, 78, 144, 68), (118, 81, 148, 74)),
    "Courier New": ((131, 93, 133, 73), (133, 94, 134, 74)),
    "Georgia": ((117, 77, 144, 62), (136, 89, 162, 71)),
    "Impact": ((102, 67, 108, 58), (103, 68, 109, 58)),
    "Kino MT": ((82, 57, 101, 46), (82, 58, 101, 47)),
    "Tahoma": ((114, 75, 131, 64), (130, 85, 146, 74)),
    "Times New Roman": ((105, 71, 138, 56), (110, 73, 144, 55)),
    "Trebuchet MS": ((113, 77, 126, 63), (120, 81, 132, 69)),
    "Verdana": ((122, 80, 138, 69), (136, 89, 151, 77)),
}


@pytest.mark.parametrize("name", EA9_FONTS.text)
@pytest.mark.parametrize("bold", [False, True])
def test_the_width_is_that_of_the_picture_and_some_free_pixels(name: str, bold: bool) -> None:
    font = Font(name, 12, bold)
    for text_, drawn in zip(TEXTS, DRAWN[name][bold], strict=True):
        # The ink does not fill the first and the last character. In Impact, it goes past them.
        assert -1 <= Lines((text_,), font, kerned=False).width(text_)[0] - drawn < 5, text_


# The same at 14 points. Each text is the name of the font, and in the second column also " bold".
DRAWN_14 = {
    "Arial": (32, 78),
    "Verdana": (69, 124),
    "Georgia": (62, 118),
    "Courier New": (111, 173),
    "Comic Sans MS": (126, 176),
    "Impact": (51, 88),
    "Tahoma": (63, 115),
}


@pytest.mark.parametrize("name", DRAWN_14)
def test_the_width_is_that_of_the_picture_at_another_size(name: str) -> None:
    for line, bold in ((name, False), (f"{name} bold", True)):
        width = Lines((line,), Font(name, 14, bold), kerned=False).width(line)[0]
        assert -1 <= width - DRAWN_14[name][bold] < 5, line


# The least room in which C-more 9.03 showed the 26 capitals on one line, in pixels, at 12 points: regular, bold,
# italic and bold italic.
CAPITALS = {
    "Arial": (264, 268, 266, 281),
    "Arial Black": (320, 320, 320, 320),
    "Comic Sans MS": (289, 291, 289, 291),
    "Courier New": (250, 249, 249, 249),
    "Georgia": (283, 320, 283, 320),
    "Impact": (212, 212, 212, 212),
    "Kino MT": (195, 195, 195, 195),
    "Tahoma": (253, 285, 253, 288),
    "Times New Roman": (272, 280, 260, 276),
    "Trebuchet MS": (244, 257, 245, 263),
    "Verdana": (268, 298, 268, 298),
}


@pytest.mark.parametrize("name", EA9_FONTS.text)
@pytest.mark.parametrize("bold", [False, True])
@pytest.mark.parametrize("italic", [False, True])
@pytest.mark.parametrize("width", [200, 360, 700])
def test_a_text_display_accepts_only_what_fits_in_its_font(
    name: str, bold: bool, italic: bool, width: int
) -> None:
    font = Font(name, 12, bold, italic)
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        settings = {"value.font": font}
        build.text_display("Recipe", tag="Name", width=width, height=50, settings=settings)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, DynamicText)
    accepted, _, lines = obj.room(ProjectContents({}, None))
    assert lines == 1
    for count in (accepted, accepted + 1):
        tags = {"Name": Tag("Name", TagDataType.ASCII_STRING, data_count=count)}
        assert len(list(obj.problems(ProjectContents(tags, {1})))) == count - accepted

    space = between_sides(obj.pressed_box(obj.rect), obj.shown_frame()).width
    fitting = space / (CAPITALS[name][bold + 2 * italic] / 26)
    # C-more rounds the width to whole pixels, so the numbers in CAPITALS can be 0.3 percent too large.
    assert int(0.997 * fitting) <= accepted <= 1.003 * fitting


@pytest.mark.parametrize(
    ("font", "height"),
    [
        (Font("Arial", 16), 23),
        (Font("Comic Sans MS", 16), 29),
        (Font("DSEG7 Classic", 16), 23),
        (Font("KOYO8x32LO", 24), 32),
    ],
)
def test_the_height_of_a_line_depends_on_its_font(font: Font, height: int) -> None:
    assert Lines(("A",), font).line_height == height


def test_a_group_has_room_for_a_label_in_a_wide_font() -> None:
    widths = []
    for name in ("Kino MT", "Arial", "Verdana"):
        theme = replace(PLANT_LIGHT, button_font=Font(name, 16, bold=True))
        with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test", title_bar=False), row():
            with group("Conveyor motor overload"):
                build.lamp("On", tag="A", width=40)
        title = hmi.screens[0].objects[2]
        assert isinstance(title, StaticText) and title.content.text == "Conveyor motor overload"
        widths.append(title.rect.width)
    assert widths == sorted(set(widths))


# The installed programs. These tests start none of them.


def _fonts_of(program: str, section: str) -> dict[str, str]:
    """Return the entries of *section* in the `EA_.ini` of *program*."""
    path = PROGRAMS / program / "EA_.ini"
    if not path.is_file():
        pytest.skip(f"There is no {path}.")
    entries: dict[str, str] = {}
    inside = False
    for line in path.read_text("latin-1").splitlines():
        if line.startswith("["):
            inside = line.strip() == f"[{section}]"
        elif inside and "=" in line and not line.startswith(";"):
            key, value = line.split("=", 1)
            entries[key.strip()] = value.strip()
    assert entries, f"{path} has no fonts in [{section}]."
    return entries


@pytest.mark.parametrize("program", ["C-more_EA9_V6", "C-more HMI Ver9.03"])
@pytest.mark.parametrize("name", EA9_FONTS.text)
def test_the_editor_offers_the_font_and_has_its_file(program: str, name: str) -> None:
    assert name in _fonts_of(program, "Font English").values()
    file = _fonts_of(program, "Panel Font")[name]
    assert (PROGRAMS / program / "Font" / file).is_file()


@pytest.mark.parametrize("program", ["C-more_EA9_V6", "C-more HMI Ver9.03"])
def test_pycmore_knows_every_font_of_the_editor(program: str) -> None:
    names = {re.sub("( Bold)?( Italic)?$", "", name) for name in _fonts_of(program, "Panel Font")}
    assert names == {*EA9_FONTS.text, *EA9_FONTS.other}


def test_pycmore_knows_every_font_of_c_more_micro() -> None:
    koyo = _fonts_of("C-more micro", "Panel Font")
    # The list has the names of the DSEG files, such as `DSEG7ClassicMini-Regular`.
    segments = {k: v for k, v in _fonts_of("C-more micro", "Tool Font").items() if "DSEG" in k}
    names = {name: f"{name.replace(' ', '')}-Regular" for name in MICRO_FONTS.text if " " in name}
    assert set(MICRO_FONTS.text) == {"Arial", *koyo, *names}
    assert set(names.values()) == set(segments)
    for file in (*koyo.values(), *segments.values()):
        assert (PROGRAMS / "C-more micro" / "Font" / file).is_file()


def test_the_characters_of_each_font_are_those_of_its_file() -> None:
    if not (PROGRAMS / "C-more HMI Ver9.03" / "Font").is_dir():
        pytest.skip("C-more 9.03 is not installed.")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))
    import font_characters

    assert font_characters.differences() == []


def test_which_characters_a_font_lacks() -> None:
    arial = Font("Arial", 12)
    assert missing_characters(arial, "Größe ÄÖÜ 5 µm² ≥ 3 €, Пуск, Έναρξη, Łódź") == []
    assert missing_characters(arial, "Stop → →✓") == ["→", "✓"]
    assert missing_characters(replace(arial, bold=True), "Stop → →✓") == ["✓"]
    assert missing_characters(Font("Kino MT", 12), "5 € Пуск")[:2] == ["€", "П"]
    # C-more shows a space of any width as a space, and draws a letter with its accent as one letter.
    assert missing_characters(arial, "1\u2009000\u202f000\u3000\u200be\u0301") == []
    # Only Trebuchet MS has a hyphen that C-more can draw for U+2011.
    assert missing_characters(arial, "a\u2011b") == ["\u2011"]
    assert missing_characters(Font("Trebuchet MS", 12), "a\u2011b") == []


def test_which_fonts_have_the_characters() -> None:
    arial = Font("Arial", 12)
    assert fonts_for(arial, "Bơm nước") == ["Verdana"]
    assert fonts_for(arial, "→") == ["Arial Black", "Impact"]
    # Only the bold Tahoma has Thai.
    assert fonts_for(arial, "เริ่ม") == ["Tahoma with bold=True"]
    assert fonts_for(Font("Arial", 12, bold=True), "เริ่ม") == ["Tahoma"]
    assert fonts_for(arial, "始動") == []


def test_a_panel_warns_about_characters_that_a_font_lacks() -> None:
    with pytest.warns(build.LayoutWarning) as warned, Panel(PANEL_7IN) as hmi:
        with Screen(1, "Test"):
            text("Next →", name="ST_Next", font=Font("Georgia", 14), height=40)
    (message,) = whole_texts(warned)
    assert message.endswith(
        "text \"Next →\" has characters that its font does not have. C-more shows an empty box in place of '→', "
        "because Georgia does not have this character. Use Arial Black or Impact, or other characters."
    )
    assert "#ff0000" in to_svg(hmi.screens[0], PANEL_7IN)


@pytest.mark.filterwarnings("error::pycmore.ea9.build.LayoutWarning")
def test_a_font_with_unknown_characters_gives_no_warning() -> None:
    with Panel(PANEL_EA3_4IN), Screen(1, "Test"):
        text("始", height=40)
    assert missing_characters(stored_font("Calibri", 12), "始") == []


@pytest.mark.filterwarnings("error::pycmore.ea9.build.LayoutWarning")
def test_the_standard_font_of_a_button_has_arrows() -> None:
    with Panel(PANEL_7IN, tags=[Tag("Run", TagDataType.DISCRETE)]), Screen(1, "Test"):
        button("→", tag="Run")
