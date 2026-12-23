"""Tests of the SVG preview of `pycmore.ea9.svg`."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import build, themes
from pycmore.ea9._draw import Lines
from pycmore.ea9._draw import clean as _clean
from pycmore.ea9._fonts import Font, stored_font
from pycmore.ea9._layout import PANEL_7IN, PANEL_EA3_4IN, PanelSize
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Alignment,
    ButtonAction,
    Condition,
    Frame,
    FrameName,
    Justify,
    ObjectStyle,
)
from pycmore.ea9._values import character_problem
from pycmore.ea9.kinds.clocks import DigitalClock
from pycmore.ea9.kinds.messages import LookupText
from pycmore.ea9.kinds.strings import DynamicText, TextEntry
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    Label,
    LabelPosition,
    NumericDisplay,
    NumericEntry,
    PushButton,
    RawObject,
    Scaling,
    Screen,
    ScreenObject,
    StaticText,
    ValueStyle,
    Visibility,
)
from pycmore.ea9.svg import to_svg

NS = "{http://www.w3.org/2000/svg}"
RECT = Rect(16, 68, 186, 104)
LABEL_FONT = Font("Arial", 11)  # The label font of the themes.
THEMES = [themes.PLANT_LIGHT, themes.PLANT_DARK, themes.CLASSIC]
CLASSES = {
    cls.__name__: cls
    for cls in (PushButton, IndicatorLight, NumericEntry, NumericDisplay, ChangeScreen, StaticText)
}
SCHEMA = {name: cls.SETTINGS for name, cls in CLASSES.items()}
TABLE = json.loads(
    (Path(__file__).resolve().parents[1] / "devtools" / "ea9_settings.json").read_text("utf-8")
)


def draw(*objects: ScreenObject, state: str = "off") -> ET.Element:
    svg = to_svg(Screen(1, "s", objects), PANEL_7IN, state=state)
    return ET.fromstring(svg.encode("utf-8"))


def groups(root: ET.Element) -> list[ET.Element]:
    """Return the element of each object, in the order of the picture."""
    return root.findall(f"{NS}g")


def title(group: ET.Element) -> str:
    return group.findtext(f"{NS}title") or ""


def texts(element: ET.Element) -> list[str]:
    return [item.text or "" for item in element.iter(f"{NS}text")]


def fills(element: ET.Element) -> set[str]:
    return {item.get("fill", "") for item in element.iter() if item.tag != f"{NS}title"}


def boxes(element: ET.Element) -> list[tuple[int, int, int, int, str]]:
    """Return x, y, width, height and fill of each filled rectangle."""
    return [
        (
            int(item.get("x", "0")),
            int(item.get("y", "0")),
            int(item.get("width", "0")),
            int(item.get("height", "0")),
            item.get("fill", ""),
        )
        for item in element.iter(f"{NS}rect")
        if item.get("fill") != "none"
    ]


def outlines(root: ET.Element) -> list[ET.Element]:
    """Return the magenta outlines, which are on top of all objects."""
    return [item for item in root.findall(f"{NS}rect") if item.get("stroke") == "#ff00ff"]


def names(root: ET.Element) -> list[str]:
    """Return the texts of the magenta marks."""
    return [item.text or "" for item in root.findall(f"{NS}text")]


def marks(root: ET.Element) -> list[ET.Element]:
    """Return the marks of the texts that are too wide or too tall."""
    return [item for item in root.findall(f"{NS}rect") if item.get("stroke") == "#ff0000"]


def lamp(**settings: Any) -> IndicatorLight:
    settings = {"frame": 16, **settings}
    return IndicatorLight("Lamp", RECT, **settings)


def number(cls: type[NumericEntry | NumericDisplay], **settings: Any) -> str:
    """Return the text that a numeric entry or display with *settings* shows."""
    return "".join(texts(draw(cls("N", RECT, **settings))))


def test_svg_has_the_size_of_the_panel():
    root = ET.fromstring(to_svg(Screen(1, "s"), PanelSize(1024, 600)))
    assert (root.get("width"), root.get("height")) == ("1024", "600")
    assert root.get("viewBox") == "0 0 1024 600"


def test_objects_are_drawn_in_the_order_of_the_screen():
    group = RawObject(ObjectRecord("Group", (1, 2, 30, 40), (), ()))
    root = draw(
        StaticText("T", RECT),
        PushButton("B", RECT),
        group,
        IndicatorLight("L", RECT),
        NumericEntry("N", RECT),
    )
    assert [title(item) for item in groups(root)] == [
        "StaticText T",
        "PushButton B",
        "Group with 0 children",
        "IndicatorLight L",
        "NumericEntry N",
    ]


@pytest.mark.parametrize("frame", [None, *Frame])
@pytest.mark.parametrize("cls", CLASSES.values())
def test_each_type_with_each_frame_is_drawn_at_its_rectangle(cls: type[Any], frame: int | None):
    obj = cls("X", RECT, frame=frame)
    if cls is StaticText:
        obj = replace(obj, content=Caption(back_color=33))
    root = draw(obj)
    [group] = groups(root)
    if frame in (None, 0, 16, 18, 25):
        assert not outlines(root)
    else:
        assert len(outlines(root)) == 1
        assert f"frame {frame!r}" in title(group)
    points = [p.split(",") for e in group.iter(f"{NS}polygon") for p in e.get("points", "").split()]
    xs, ys = [int(x) for x, _ in points], [int(y) for _, y in points]
    bevel = bool(points) and (min(xs), min(ys), max(xs), max(ys)) == (16, 68, 202, 172)
    assert bevel or (16, 68, 186, 104) in [box[:4] for box in boxes(group)]


# The pixels of the rectangles that C-more 9.03 draws for a lamp of 186 x 104 at 16, 68 with a
# label and the Simple frame: the strip, the black line, the white line and the face.
def test_simple_frame_with_a_label():
    label = Label(shown=True, text="Running", font=LABEL_FONT)
    obj = lamp(label=label, off=Caption(back_color=90))
    drawn = boxes(draw(obj))
    assert (18, 85, 182, 1, "#000000") in drawn
    assert (17, 86, 184, 1, "#ffffff") in drawn
    assert (17, 87, 184, 84, "#" + PALETTE[90]) in drawn


def test_3d_frame_with_a_label():
    label = Label(shown=True, text="Running", font=LABEL_FONT)
    obj = lamp(frame=25, label=label, off=Caption(back_color=32))
    drawn = boxes(draw(obj))
    assert (25, 93, 168, 1, "#000000") in drawn
    assert (25, 94, 168, 1, "#ffffff") in drawn
    assert (25, 95, 168, 68, "#" + PALETTE[32]) in drawn


def test_the_double_frame_with_a_label():
    label = Label(shown=True, text="Running", font=LABEL_FONT)
    obj = lamp(frame="double", label=label, off=Caption(back_color=32))
    drawn = boxes(draw(obj))
    assert (21, 89, 176, 1, "#000000") in drawn
    assert (21, 90, 176, 1, "#ffffff") in drawn
    assert (21, 91, 176, 76, "#" + PALETTE[32]) in drawn


# C-more 9.03 draws a groove around the face of an object that an operator cannot press.
@pytest.mark.parametrize("frame", ["raised", "double"])
def test_only_an_object_that_shows_something_has_a_groove(frame: FrameName):
    plain: dict[str, Any] = {"frame": frame}
    shows = [IndicatorLight, NumericDisplay, DigitalClock, LookupText, DynamicText]
    presses = [PushButton, NumericEntry, TextEntry]
    counts = [
        len(list(draw(cls("X", RECT, **plain)).iter(f"{NS}polygon"))) for cls in (*shows, *presses)
    ]
    assert len(set(counts[:5])) == len(set(counts[5:])) == 1
    assert counts[0] > counts[5]


@pytest.mark.parametrize("frame", ["none", "default", "simple", "raised", "double"])
def test_a_frame_that_the_preview_of_a_micro_does_not_draw_is_marked(frame: FrameName):
    svg = to_svg(Screen(1, "s", (lamp(frame=frame),)), PANEL_EA3_4IN)
    assert (f"Not shown: frame {frame!r}." in svg) == (frame not in ("none", "simple"))


def test_label_at_the_bottom_is_below_the_face():
    label = Label(shown=True, text="Under", position=LabelPosition.BOTTOM)
    root = draw(lamp(label=label, off=Caption(text="Face")))
    ys = {item.text: float(item.get("y", "0")) for item in root.iter(f"{NS}text")}
    assert ys["Under"] > ys["Face"]


def test_label_that_is_not_shown_is_not_drawn():
    assert texts(draw(lamp(label=Label(text="Hidden")))) == []


@pytest.mark.parametrize("cls", [PushButton, IndicatorLight])
def test_state_chooses_the_text_and_the_colors(cls: type[Any]):
    obj = cls(
        "X",
        RECT,
        on=Caption(text="RUN", text_color=16, back_color=33),
        off=Caption(text="HALT", text_color=24, back_color=18),
    )
    off, on = draw(obj), draw(obj, state="on")
    assert (texts(off), texts(on)) == (["HALT"], ["RUN"])
    assert {"#" + PALETTE[24], "#" + PALETTE[18]} <= fills(off)
    assert {"#" + PALETTE[16], "#" + PALETTE[33]} <= fills(on)
    assert "#" + PALETTE[33] not in fills(off)


@pytest.mark.parametrize("state", ["off", "on"])
def test_a_screen_button_has_one_text_in_both_states(state: str):
    content = Caption(text="Pump 2", text_color=16, back_color=33)
    root = draw(ChangeScreen("SB", RECT, screen=2, frame=16, content=content), state=state)
    assert texts(root) == ["Pump 2"]
    assert {"#" + PALETTE[16], "#" + PALETTE[33]} <= fills(root)
    assert title(groups(root)[0]) == "ChangeScreen SB"


def test_the_default_state_is_off():
    screen = Screen(1, "s", (lamp(on=Caption(text="ON"), off=Caption(text="OFF")),))
    assert to_svg(screen, PANEL_7IN) == to_svg(screen, PANEL_7IN, state="off")


def test_colors_of_a_static_text_and_a_number():
    root = draw(
        StaticText("T", RECT, content=Caption(text="t", text_color=16, back_color=33)),
        NumericEntry("N", RECT, value=ValueStyle(text_color=24, back_color=18)),
        NumericDisplay("D", RECT, value=ValueStyle(text_color=25, back_color=19)),
    )
    first, second, third = groups(root)
    assert {"#" + PALETTE[16], "#" + PALETTE[33]} <= fills(first)
    assert {"#" + PALETTE[24], "#" + PALETTE[18]} <= fills(second)
    assert {"#" + PALETTE[25], "#" + PALETTE[19]} <= fills(third)


@pytest.mark.parametrize("theme", THEMES)
def test_the_fonts_of_a_theme_have_the_sizes_that_cmore_draws(theme: themes.Theme):
    label = Label(shown=True, text="label")
    root = draw(
        theme.style(StaticText("T", RECT, content=Caption(text="title")), "title"),
        theme.style(PushButton("B", RECT, off=Caption(text="button"), label=label), "start"),
        theme.style(NumericEntry("N", RECT), "setpoint"),
    )
    sizes = {item.text: item.get("font-size") for item in root.iter(f"{NS}text")}
    assert sizes == {"title": "25", "label": "13", "button": "20", "1234": "28"}


# The size of a font in points. Then, in a picture of C-more 9.03, the size of the letters and the
# distance between two lines, both in pixels.
FONT_SIZES = [
    (7, 8, 9), (8, 9, 10), (9, 11, 13), (10, 12, 14), (11, 13, 15), (12, 15, 17), (13, 16, 18),
    (14, 17, 20), (15, 19, 22), (16, 20, 23), (18, 23, 26), (20, 25, 29), (22, 28, 32),
    (24, 31, 36), (26, 33, 38), (28, 36, 41), (30, 39, 45), (32, 41, 47), (36, 47, 54),
    (40, 52, 60), (48, 63, 72),
]  # fmt: skip


@pytest.mark.parametrize(("points", "pixels", "line_height"), FONT_SIZES)
def test_a_font_has_the_size_that_cmore_draws(points: int, pixels: int, line_height: int):
    lines = Lines(("",), Font("Arial", points))
    assert (lines.size, lines.line_height) == (pixels, line_height)


def test_font_name_and_style():
    font = Font("Courier New", 12, bold=True, italic=True)
    item = next(draw(lamp(off=Caption(text="x", font=font))).iter(f"{NS}text"))
    assert item.get("font-family", "").startswith("'Courier New', ")
    assert (item.get("font-weight"), item.get("font-style")) == ("bold", "italic")


@pytest.mark.parametrize(
    ("font", "length"),
    [
        (Font("Arial", 12), "7.5"),
        (Font("Courier New", 12), "9.6"),
        (Font("KOYO32x16LO", 12), "32"),
        (Font("Georgia", 12), None),
        # pycmore does not know the widths of these.
        (stored_font("Calibri", 12), None),
        (stored_font("Webdings", 12), None),
    ],
)
def test_a_line_has_a_length_if_each_width_is_known(font: Font, length: str | None):
    item = next(draw(lamp(off=Caption(text="x", font=font))).iter(f"{NS}text"))
    assert item.get("textLength") == length


@pytest.mark.parametrize(
    ("settings", "shown"),
    [
        ({}, "1234"),
        ({"total_digits": None}, "1234"),
        ({"total_digits": 6}, "123456"),
        ({"total_digits": 11}, "12345678901"),
        ({"fractional_digits": 2}, "12.34"),
        ({"fractional_digits": 4}, ".1234"),
        ({"total_digits": None, "fractional_digits": 6}, ".123456"),
        ({"total_digits": 7, "fractional_digits": 2, "comma_separator": True}, "12,345.67"),
        ({"total_digits": 6, "comma_separator": True}, "123,456"),
        ({"prefix": "$", "suffix": " psi"}, "$1234 psi"),
    ],
)
def test_a_number_shows_digits(settings: dict, shown: str):
    assert number(NumericEntry, **settings) == number(NumericDisplay, **settings) == shown


@pytest.mark.parametrize("text", ["two\nlines", "two\r\nlines", "two\rlines"])
def test_line_break_starts_a_new_line(text: str):
    items = list(draw(lamp(off=Caption(text=text))).iter(f"{NS}text"))
    assert [item.text for item in items] == ["two", "lines"]
    assert float(items[0].get("y", "0")) < float(items[1].get("y", "0"))


def test_text_in_nine_languages_shows_the_first():
    text = tuple(f"language {n}" for n in range(9))
    assert texts(draw(lamp(off=Caption(text=text)))) == ["language 0"]


def test_spaces_are_kept():
    item = next(draw(lamp(off=Caption(text="a  -  b"))).iter(f"{NS}text"))
    assert item.text == "a  -  b"
    assert item.get("style") == "white-space:pre"


def test_text_that_is_too_wide_is_marked_and_not_cut():
    long = "W" * 40
    root = draw(lamp(off=Caption(text=long)))
    lines = texts(groups(root)[0])
    # C-more breaks a word that is too wide, and so does the picture. It shows every letter.
    assert "".join(lines) == long and len(lines) == 4
    assert len(marks(root)) == 1
    assert "clip" not in to_svg(Screen(1, "s", (lamp(off=Caption(text=long)),)), PANEL_7IN)
    assert not marks(draw(lamp(off=Caption(text="fits"))))
    [mark] = marks(draw(lamp(label=Label(shown=True, text=long))))
    assert float(mark.get("width", "0")) > RECT.width


def test_too_wide_label_is_marked():
    assert marks(draw(lamp(label=Label(shown=True, text="W" * 40))))


@pytest.mark.parametrize("alignment", [Alignment.MIDDLE, Alignment.LEFT])
def test_text_that_is_wider_than_its_space_is_marked(alignment: Alignment):
    # "WWWW" in Arial 12 is 4 * 944 * 15 / 1000 = 56.64 pixels wide. The estimate can be 3 too large.
    narrowest = 54

    def marked(width: int) -> bool:
        content = Caption(text="WWWW", back_color=1, alignment=alignment)
        return bool(marks(draw(StaticText("T", Rect(0, 0, width, 40), content=content))))

    assert (marked(narrowest - 1), marked(narrowest)) == (True, False)


def test_text_that_is_too_tall_is_marked():
    obj = StaticText("T", Rect(0, 0, 100, 40), content=Caption(text="a\nb\nc"))
    assert marks(draw(obj))
    assert not marks(draw(replace(obj, rect=Rect(0, 0, 100, 60))))


def test_small_3d_object_with_a_label_is_marked():
    obj = IndicatorLight(
        "L",
        Rect(16, 68, 60, 30),
        frame=25,
        label=Label(shown=True, text="Label"),
        off=Caption(text="OFF"),
    )
    assert marks(draw(obj))


def _setting(kind: str, **settings: Any) -> Any:
    """Return an object of type *kind* with a Simple frame, and a label if it has one."""
    if kind == "StaticText":
        settings.setdefault("content", Caption(back_color=1))
    elif kind != "ChangeScreen":
        settings.setdefault("label", Label(shown=True, text="L"))
    settings.setdefault("frame", 16)
    return CLASSES[kind]("X", RECT, **settings)


# A value of each kind of property, for bits 12 to 14 of its ID.
_VALUES: dict[int, Any] = {1: True, 2: 1, 3: 1, 4: 1, 5: 1.0, 6: "x"}


def _twice(kind: str, key: int, path: str) -> Any:
    """Return an object that holds property *key* two times in `extra`, so no field reads it.

    *path* is the path of the field that has the property, or "".
    """
    settings: dict[str, Any] = {"extra": (Property(key, _VALUES[key >> 12 & 7]),) * 2}
    if path in ("frame", "total_digits", "keypad"):
        settings[path] = None
    if path.startswith("scaling."):
        settings["scaling"] = Scaling()
    if kind == "StaticText":
        # No frame, and a text or a back color so that there is something to show.
        shown = Caption(back_color=1) if path == "content.text" else Caption(text="x")
        settings["content"] = shown
        settings.setdefault("frame", 0)
    if kind == "ChangeScreen":
        settings["screen"] = None
    if path == "label.shown":
        settings["label"] = Label()
    if path == "label.text":
        settings["label"] = Label(shown=True)
    return _setting(kind, **settings)


# The settings that do not change the look, by the editor's names. Each other setting that the
# editor has for a type must be drawn or marked.
NO_LOOK = set(
    """
    NAME DESCRIPTION LOCK TAGID ENTRYTAGID SINGLETAG DECIMALPOINTTAGID ACTUATORTYPE
    ONDELAY ONDELAYTIME OFFDELAY OFFDELAYTIME SOUNDLIBRARY SOUNDNAME SOUNDTAGID
    PASSWORD PASSWORDMASTER PASSWORDGROUP KEYPAD RANGE RANGEMIN RANGEMAX
    SCALE SCALEPLC1 SCALEPLC2 SCALEDISPLAY1 SCALEDISPLAY2 FOCUS FOCUSTAGID FOCUSCONDITION
    FOCUSVALUE NOTIFY NOTIFYTAGID HANDSHAKETAGID HANDSHAKETIMEOUT
    VISIBLETAGID VISIBLECONDITION VISIBLEVALUE SCREENNUMBER SCREENNAME GOTOSCREEN
""".split()
)

# The settings that do not change the look of one type.
NO_LOOK_OF_TYPE = {("NumericEntry", "OBJECTSTYLE"), ("StaticText", "EXTENSION")}


def _every_setting() -> list[Any]:
    """Return each setting that the editor has for each type, except the name."""
    return [
        pytest.param(kind, item["id"], item["names"][0], id=f"{kind}-{item['names'][0]}")
        for kind in CLASSES
        for item in TABLE["kinds"][kind]["settings"]
        if item["names"][0] != "NAME"
    ]


@pytest.mark.parametrize(("kind", "key", "editor"), _every_setting())
def test_every_setting_of_the_editor_is_drawn_marked_or_proven(kind: str, key: int, editor: str):
    path = next((prop.path for prop in SCHEMA[kind] if prop.id == key), "")
    state = "on" if path.startswith("on.") else "off"
    root = draw(_twice(kind, key, path), state=state)
    no_look = editor in NO_LOOK or (kind, editor) in NO_LOOK_OF_TYPE
    if not no_look and not path:
        assert editor in title(groups(root)[0]) or editor == "DISPLAYFRAME"
    # DISPLAYFRAME has no mark here, because the object has a frame type.
    quiet = no_look or editor == "DISPLAYFRAME"
    assert len(outlines(root)) == (0 if quiet else 1)


@pytest.mark.parametrize(
    "obj",
    [
        NumericEntry("X", RECT, justify=Justify.LEADING_ZEROS),
        PushButton("X", RECT, object_style=ObjectStyle.STYLE_1),
        IndicatorLight("X", RECT, object_style=ObjectStyle.STYLE_2),
        NumericEntry("X", RECT, use_decimal_point_tag=True),
        StaticText("X", RECT, visibility=Visibility(enabled=True)),
        lamp(off=Caption(back_effect=16)),
        lamp(off=Caption(text_blink=True)),
        NumericEntry("X", RECT, value=ValueStyle(back_blink=True)),
        NumericEntry("X", RECT, extra=(Property(0x267D, 0),)),
        PushButton("X", RECT, extra=(Property(0x13ED, True),)),
        StaticText("X", RECT, extra=(Property(0x17E3, True),)),
    ],
)
def test_setting_that_may_change_the_look_is_marked(obj: Any):
    root = draw(obj)
    assert len(outlines(root)) == 1
    assert "Not shown: " in title(groups(root)[0])


def test_the_option_that_a_condition_needs_is_not_marked():
    # C-more drew two texts equally that differ only in this option.
    assert not outlines(draw(StaticText("X", RECT, advanced=True)))


def test_solid_fill_effect_is_not_marked():
    assert not outlines(draw(lamp(off=Caption(back_effect=0))))


def test_displayframe_is_marked_only_without_a_frame_type():
    extra = (Property(0x11F9, True),)
    assert not outlines(
        draw(StaticText("T", RECT, content=Caption(text="x"), frame=0, extra=extra))
    )
    root = draw(StaticText("T", RECT, content=Caption(text="x"), extra=extra))
    assert title(groups(root)[0]) == "StaticText T. Not shown: DISPLAYFRAME."


@pytest.mark.parametrize("frame", ["simple", "raised", "double"])
def test_frame_of_a_static_text_without_a_back_color_is_marked(frame: FrameName):
    root = draw(StaticText("T", RECT, frame=frame, content=Caption(text="x")))
    assert title(groups(root)[0]) == f"StaticText T. Not shown: frame {frame!r}."
    assert len(outlines(root)) == 1
    assert not outlines(draw(StaticText("T", RECT, frame=frame, content=Caption(back_color=1))))


def test_unknown_property_is_marked():
    root = draw(lamp(extra=(Property(0x3AAA, 1),)))
    assert title(groups(root)[0]).endswith("Not shown: property 0x3aaa.")


def test_setting_of_another_type_is_marked():
    # A button and a numeric entry have a press delay. A lamp and a text do not.
    delay = (Property(0x13B9, True),)
    assert title(groups(draw(lamp(extra=delay)))[0]).endswith("Not shown: ONDELAY.")
    text = StaticText("T", RECT, frame=0, content=Caption(text="x"), extra=delay)
    assert title(groups(draw(text))[0]) == "StaticText T. Not shown: ONDELAY."


def test_values_that_the_fields_cannot_hold_are_named():
    extra = (Property(0x30DE, 200), Property(0x312F, 7), Property(0x6295, "no tabs"))
    root = draw(lamp(frame=0, extra=extra))
    assert title(groups(root)[0]) == (
        "IndicatorLight Lamp. Not shown: off.back_color (not read), off.font (not read), "
        "off.text (not read)."
    )
    assert len(outlines(root)) == 1


def test_setting_of_the_other_state_is_not_marked():
    obj = lamp(on=Caption(back_effect=16, text_blink=True), off=Caption(text="OFF"))
    assert not outlines(draw(obj))
    assert outlines(draw(obj, state="on"))


def test_settings_of_a_label_that_is_not_shown_are_not_marked():
    assert not outlines(draw(lamp(label=Label(back_effect=16, text=("a",) * 8 + ("b",)))))


def test_language_with_a_text_of_its_own_is_noted_without_a_mark():
    root = draw(lamp(off=Caption(text=("a",) * 8 + ("b",))))
    assert title(groups(root)[0]).endswith("Lamp. The other languages differ from the first.")
    assert not outlines(root)


@pytest.mark.parametrize("rest", ["STATIC TEXT", "On", "PUSH BUTTON", ""])
def test_placeholder_of_the_editor_in_another_language_is_not_noted(rest: str):
    root = draw(lamp(off=Caption(text=("a",) + (rest,) * 8)))
    assert title(groups(root)[0]) == "IndicatorLight Lamp"


@pytest.mark.parametrize("word", ["On", "Screen"])
def test_a_word_that_the_editor_puts_in_another_type_is_noted(word: str):
    content = Caption(text=("Pantalla", word) + ("Pantalla",) * 7)
    root = draw(StaticText("T", RECT, content=content))
    assert title(groups(root)[0]) == "StaticText T. The other languages differ from the first."


def test_placeholder_of_a_screen_button_is_not_noted():
    button = ChangeScreen("Go", RECT, screen=2, content=Caption(text=("a",) + ("Screen",) * 8))
    assert title(groups(draw(button))[0]) == "ChangeScreen Go"


@pytest.mark.parametrize(
    ("visibility", "extra"),
    [
        # The condition has no tag, or a part of it is in `extra`, because no field can hold it.
        (Visibility(enabled=True, value=2), ()),
        (Visibility(True, "N"), (Property(0x23EB, 9),)),
        (Visibility(True), (Property(0x307D, 7),)),
    ],
)
def test_a_condition_that_the_title_cannot_name_is_marked(visibility: Visibility, extra: Any):
    root = draw(
        StaticText("T", RECT, content=Caption(text="x"), visibility=visibility, extra=extra)
    )
    assert title(groups(root)[0]) == "StaticText T. Not shown: visibility.enabled."
    assert len(outlines(root)) == 1


def test_a_condition_that_is_off_is_not_marked():
    visibility = Visibility(tag="N", condition=Condition.LESS, value=2)
    root = draw(StaticText("T", RECT, content=Caption(text="x"), visibility=visibility))
    assert title(groups(root)[0]) == "StaticText T"
    assert not outlines(root)


@pytest.mark.parametrize(
    ("visibility", "condition"),
    [
        (Visibility(True, "N"), "N == 1"),
        (Visibility(True, "N", Condition.EQUAL, 1), "N == 1"),
        (Visibility(True, "A & B", Condition.GREATER_OR_EQUAL, 3.0), "A & B >= 3"),
        (Visibility(True, "N", Condition.NOT_EQUAL, -2.5), "N != -2.5"),
        (Visibility(True, "N", Condition.LESS, 1e300), "N < 1e+300"),
    ],
)
def test_the_title_has_the_condition_of_an_object(visibility: Visibility, condition: str):
    plain = StaticText("T", RECT, content=Caption(text="x"))
    root = draw(replace(plain, visibility=visibility))
    assert title(groups(root)[0]) == f"StaticText T. Shown while {condition}."
    assert not outlines(root)
    texts = [item.text for item in root.iter(f"{NS}text")]
    assert texts == [item.text for item in draw(plain).iter(f"{NS}text")]


def test_an_object_with_a_condition_keeps_its_other_marks():
    content = Caption(text="x", text_blink=True)
    root = draw(StaticText("T", RECT, content=content, visibility=Visibility(True, "N")))
    expected = "StaticText T. Shown while N == 1. Not shown: content.text_blink."
    assert title(groups(root)[0]) == expected
    assert len(outlines(root)) == 1


def test_transparent_text_has_no_background():
    content = Caption(text="x", back_color=17)
    opaque = StaticText("T", RECT, frame=0, content=content)
    clear = replace(opaque, transparent=True)
    assert "#" + PALETTE[17] in fills(groups(draw(opaque))[0])
    root = draw(clear)
    assert "#" + PALETTE[17] not in fills(groups(root)[0])
    assert texts(groups(root)[0]) == ["x"]
    assert not outlines(root)
    assert outlines(draw(replace(clear, frame=16)))


@pytest.mark.parametrize(
    "obj",
    [
        StaticText("T", RECT, frame=0),
        StaticText("T", RECT, frame=0, content=Caption(text=" ")),
        StaticText("T", RECT, frame=0, content=Caption(back_color=1), transparent=True),
    ],
)
def test_static_text_with_nothing_to_show_is_outlined(obj: StaticText):
    root = draw(obj)
    assert title(groups(root)[0]) == "StaticText T. Nothing to show."
    assert len(outlines(root)) == 1


@pytest.mark.parametrize(
    ("rect", "corner"),
    [
        (Rect(-100, -100, 50, 50), (0.5, 0.5)),
        (Rect(-50, 30, 50, 50), (0.5, 30.5)),
        (Rect(700, -50, 50, 50), (700.5, 0.5)),
    ],
)
def test_object_outside_the_panel_is_marked_at_the_nearest_edge(rect: Rect, corner: tuple):
    raw = ObjectRecord("Meter", (rect.x, rect.y, rect.right, rect.bottom), ())
    root = draw(PushButton("B", rect, frame=16), RawObject(raw))
    assert [(float(o.get("x", "0")), float(o.get("y", "0"))) for o in outlines(root)] == [
        corner
    ] * 2
    assert names(root) == ["PushButton B", "Meter"]
    for item in root.findall(f"{NS}text"):
        assert 0 <= float(item.get("x", "0")) <= 800 - 30
        assert 11 <= float(item.get("y", "0")) <= 477


def test_names_of_marks_past_the_same_corner_do_not_cover_each_other():
    far = [
        PushButton(name, Rect(-90, -60, 50, 50), off=Caption(text="W" * 40))
        for name in ("A", "B", "C")
    ]
    root = draw(*far)
    ys = sorted(float(item.get("y", "0")) for item in root.findall(f"{NS}text"))
    assert [b - a for a, b in pairwise(ys)] == [12, 12]
    assert not marks(root)


def test_name_on_an_outline_at_the_right_edge_stays_in_the_panel():
    raw = ObjectRecord("Meter", (790, 10, 800, 40), (Property(0x61F6, "a long name"),))
    [item] = draw(RawObject(raw)).findall(f"{NS}text")
    assert float(item.get("x", "0")) < 800 - 80


@pytest.mark.parametrize(
    ("rect", "size"),
    [
        (Rect(750, 10, 100, 50), ("866", "496")),
        (Rect(10, 460, 50, 50), ("816", "526")),
        (Rect(900, 600, 50, 50), ("966", "666")),
    ],
)
@pytest.mark.parametrize("raw", [False, True])
def test_object_past_the_right_or_the_lower_edge_is_drawn_in_full(
    rect: Rect, size: tuple[str, str], raw: bool
):
    inside = PushButton("B", Rect(0, 0, 60, 60), frame=16)
    record = ObjectRecord("Meter", (rect.x, rect.y, rect.right, rect.bottom), ())
    past = RawObject(record) if raw else PushButton("P", rect, frame=16)
    root = draw(inside, past)

    assert (root.get("width"), root.get("height")) == size
    assert root.get("viewBox") == f"0 0 {size[0]} {size[1]}"
    gray, page, *_, light, dark = root
    assert (gray.get("fill"), gray.get("width"), gray.get("height")) == ("#c0c0c0", *size)
    assert (page.get("fill"), page.get("width"), page.get("height")) == ("#ffffff", "800", "480")
    # The edge of the panel is on top of all objects. Its dashes show on light and dark objects.
    for item in (light, dark):
        assert item.tag == f"{NS}rect" and item.get("fill") == "none"
        assert float(item.get("width", "0")) + float(item.get("x", "0")) * 2 == 800
    assert (light.get("stroke"), light.get("stroke-dasharray")) == ("#ffffff", None)
    assert (dark.get("stroke"), dark.get("stroke-dasharray")) == ("#000000", "6 6")
    found = outlines(root) if raw else groups(root)[1].findall(f"{NS}rect")
    assert any(float(item.get("x", "0")) >= rect.x for item in found)


def test_a_screen_that_fits_has_no_edge_and_no_gray_area():
    root = draw(PushButton("B", Rect(740, 420, 60, 60), frame=16))

    assert (root.get("width"), root.get("height")) == ("800", "480")
    assert not [item for item in root.iter() if item.get("stroke-dasharray")]
    assert not [item for item in root if item.get("fill") == "#c0c0c0"]


def test_name_of_an_outline_is_on_top_of_later_objects():
    root = draw(
        RawObject(ObjectRecord("Meter", (0, 0, 90, 90), ())),
        StaticText("T", Rect(0, 0, 800, 480), content=Caption(back_color=1)),
    )
    assert [child.tag for child in root][-1] == f"{NS}text"
    assert names(root) == ["Meter"]


@pytest.mark.parametrize(
    ("record", "what"),
    [
        (ObjectRecord("Group", (10, 20, 30, 40), (Property(0x61F6, "G"),), ()),
         "Group G with 0 children"),
        (ObjectRecord("Group", (10, 20, 30, 40), (),
                      (ObjectRecord("Meter", (10, 20, 30, 40), ()),)),
         "Group with 1 child"),
        (ObjectRecord("Meter", (10, 20, 30, 40), ()), "Meter"),
        (ObjectRecord("PushButton", (30, 40, 30, 40), ()), "PushButton"),
        (ObjectRecord("PushButton", (30, 40, 10, 20), ()), "PushButton"),
    ],
)  # fmt: skip
def test_raw_object_is_an_outline_with_its_type_and_name(record: ObjectRecord, what: str):
    root = draw(RawObject(record))
    [outline] = outlines(root)
    assert names(root) == [what]
    assert title(groups(root)[0]) == what
    assert int(outline.get("width", "0")) > 0
    assert int(outline.get("height", "0")) > 0


def _built(theme: themes.Theme, state: str) -> list[str]:
    """Return the pictures of screens that use every function of `pycmore.ea9.build`."""
    with build.panel(PANEL_7IN, theme) as hmi:
        with build.screen(1, "Pump 1"):
            with build.grid(5):
                for role in PushButton.ROLES:
                    build.button(role, tag="T", role=role, width=120)
            with build.row():
                for role in IndicatorLight.ROLES:
                    build.lamp(role, tag="T", role=role)
                build.spacer()
            with build.row():
                build.numeric_entry(
                    "Speed, rpm", tag="T", limits=(0, 1800), digits=4, suffix=" rpm"
                )
                build.numeric_display("Flow", tag="T", digits=4, decimals=1, suffix=" l")
                for number in (1, 2):
                    build.screen_button(f"Pump {number}", to=number)
        with build.screen(2, title_bar=False):
            with build.grid(3, rows=4):
                for role in StaticText.ROLES:
                    build.text(f"A {role}", role=role)
                build.button("Go\nnow", tag="T", on="Going", action=ButtonAction.TOGGLE)
                build.numeric_entry("Level", tag="T", digits=6, decimals=2)
    return [to_svg(screen, PANEL_7IN, state=state) for screen in hmi.screens]


@pytest.mark.parametrize("state", ["off", "on"])
@pytest.mark.parametrize("theme", [*THEMES, themes.PLANT_LIGHT_PLAIN_BUTTONS])
def test_screen_of_build_has_no_mark(theme: themes.Theme, state: str):
    pictures = _built(theme, state)
    assert len(pictures) == 2
    for svg in pictures:
        assert "#ff00ff" not in svg
        assert 'stroke="#ff0000"' not in svg
        assert "Not shown" not in svg


def test_tiny_objects_have_no_negative_size():
    rect = Rect(0, 0, 1, 1)
    label = Label(shown=True, text="label")
    objects: list[ScreenObject] = []
    for frame in (0, 16, 25, 3):
        objects += [
            IndicatorLight("X", rect, frame=frame, label=label),
            PushButton("X", rect, frame=frame),
            NumericEntry("X", rect, frame=frame),
            NumericDisplay("X", rect, frame=frame, label=label),
            ChangeScreen("X", rect, frame=frame),
            StaticText("X", rect, frame=frame),
        ]
    for item in draw(*objects).iter(f"{NS}rect"):
        assert float(item.get("width", "0")) >= 0
        assert float(item.get("height", "0")) >= 0


def test_xml_holds_every_code_point():
    text = _clean("".join(map(chr, range(sys.maxunicode + 1))))
    root = ET.fromstring(f'<a b="{text}">{text}</a>'.encode())
    assert len(root.text or "") > 1_100_000


def test_texts_and_names_with_many_characters_give_well_formed_xml():
    codes = [*range(0, 0x250), *range(0xD7F0, 0xE010), *range(0xFDC0, 0x10010), sys.maxunicode]
    objects: list[ScreenObject] = []
    for start in range(0, len(codes), 30):
        text = "".join(map(chr, codes[start : start + 30])).replace("\t", "")
        # A record refuses two surrogates that would be read back as one character.
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
        # A dataclass refuses half of a surrogate pair and most control characters. A record
        # can have them.
        whole = "".join(c for c in text if not character_problem(c)) or "x"
        objects.append(lamp(off=Caption(text=whole[:40]), description=whole))
        content = Caption(text=whole, font=stored_font(whole, 9))
        objects.append(StaticText(whole[:40], RECT, content=content))
        record = ObjectRecord("Meter", (0, 0, 9, 9), (Property(0x61F6, text),))
        objects.append(RawObject(record))
    assert len(groups(draw(*objects))) == len(objects)


def test_text_cannot_become_markup():
    text = "</text><script>\"x\" & 'y'</script>]]>"
    root = draw(
        IndicatorLight(text[:40], RECT, off=Caption(text=text, font=stored_font(text, 9))),
        NumericEntry("N", RECT, prefix="<a>&", suffix='"/>'),
    )
    assert {item.tag for item in root.iter()} <= {
        NS + tag for tag in ("svg", "g", "title", "rect", "polygon", "text")
    }
    assert texts(root) == [text, '<a>&1234"/>']
    assert title(groups(root)[0]) == f"IndicatorLight {text[:40]}"


@pytest.mark.parametrize("theme", THEMES)
def test_same_screen_gives_the_same_bytes_without_anything_external(theme: themes.Theme):
    def screen() -> Screen:
        label = Label(shown=True, text="Label")
        button = PushButton("B", RECT, off=Caption(text="Start"), label=label)
        return Screen(1, "s", (theme.style(button, "start"),))

    svg = to_svg(screen(), PANEL_7IN)
    assert svg == to_svg(screen(), PANEL_7IN)
    for word in ("<script", "href", "url(", "@import", "<style", "<image"):
        assert word not in svg


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"state": "both"}, ValueError),
        ({"size": PanelSize(0, 480)}, ValueError),
        ({"size": (800, 480)}, TypeError),
        ({"screen": "s"}, TypeError),
    ],
)
def test_bad_arguments(arguments: dict, error: type[Exception]):
    call: dict[str, Any] = {"screen": Screen(1, "s"), "size": PANEL_7IN, **arguments}
    with pytest.raises(error):
        to_svg(**call)


def test_replaced_frame_changes_the_picture():
    obj = lamp(off=Caption(text="x"))
    screen = Screen(1, "s", (obj,))
    other = Screen(1, "s", (replace(obj, frame=0),))
    assert to_svg(screen, PANEL_7IN) != to_svg(other, PANEL_7IN)
