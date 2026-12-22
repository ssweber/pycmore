"""Tests of the SVG preview of `pycmore.ea9.svg`."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from dataclasses import replace
from typing import Any

import pytest

from pycmore.ea9 import themes
from pycmore.ea9._fonts import Font
from pycmore.ea9._layout import PANEL_7IN, PanelSize
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import FRAMES, SCHEMA
from pycmore.ea9.objects import (
    Caption,
    IndicatorLight,
    Label,
    LabelPosition,
    NumericEntry,
    PushButton,
    RawObject,
    Screen,
    ScreenObject,
    StaticText,
    ValueStyle,
)
from pycmore.ea9.svg import to_svg

NS = "{http://www.w3.org/2000/svg}"
RECT = Rect(16, 68, 186, 104)
LABEL_FONT = Font("Arial", 11)  # The label font of the themes.
THEMES = [themes.PLANT_LIGHT, themes.PLANT_DARK, themes.CLASSIC]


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


def outlines(element: ET.Element) -> list[ET.Element]:
    return [item for item in element.iter(f"{NS}rect") if item.get("stroke") == "#ff00ff"]


def marks(root: ET.Element) -> list[ET.Element]:
    """Return the marks of the lines that are too wide."""
    return [item for item in root.findall(f"{NS}rect") if item.get("stroke") == "#ff0000"]


def lamp(**settings: Any) -> IndicatorLight:
    settings = {"frame": 16, **settings}
    return IndicatorLight("Lamp", RECT, **settings)


def number(**settings: Any) -> str:
    """Return the text that a numeric entry with *settings* shows."""
    entry = NumericEntry("N", RECT, **settings)
    return "".join(texts(draw(entry)))


def test_svg_has_the_size_of_the_panel():
    root = ET.fromstring(to_svg(Screen(1, "s"), PanelSize(1024, 600)))
    assert (root.get("width"), root.get("height")) == ("1024", "600")
    assert root.get("viewBox") == "0 0 1024 600"


def test_objects_are_drawn_in_the_order_of_the_screen():
    group = RawObject(ObjectRecord("Group", (1, 2, 30, 40), (), b"", ()))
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
        "Group",
        "IndicatorLight L",
        "NumericEntry N",
    ]


@pytest.mark.parametrize("frame", [None, *sorted(FRAMES)])
@pytest.mark.parametrize("cls", [PushButton, IndicatorLight, NumericEntry, StaticText])
def test_each_type_with_each_frame_is_drawn_at_its_rectangle(cls: type[Any], frame: int | None):
    obj = cls("X", RECT, frame=frame)
    if cls is StaticText:
        obj = replace(obj, content=Caption(back_color=33))
    [group] = groups(draw(obj))
    assert not outlines(group)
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


def test_the_default_state_is_off():
    screen = Screen(1, "s", (lamp(on=Caption(text="ON"), off=Caption(text="OFF")),))
    assert to_svg(screen, PANEL_7IN) == to_svg(screen, PANEL_7IN, state="off")


def test_colors_of_a_static_text_and_a_numeric_entry():
    root = draw(
        StaticText("T", RECT, content=Caption(text="t", text_color=16, back_color=33)),
        NumericEntry("N", RECT, value=ValueStyle(text_color=24, back_color=18)),
    )
    first, second = groups(root)
    assert {"#" + PALETTE[16], "#" + PALETTE[33]} <= fills(first)
    assert {"#" + PALETTE[24], "#" + PALETTE[18]} <= fills(second)


@pytest.mark.parametrize("theme", THEMES)
def test_font_sizes_are_points_times_one_and_a_quarter(theme: themes.Theme):
    label = Label(shown=True, text="label")
    root = draw(
        theme.style(StaticText("T", RECT, content=Caption(text="title")), "title"),
        theme.style(PushButton("B", RECT, off=Caption(text="button"), label=label), "start"),
        theme.style(NumericEntry("N", RECT), "setpoint"),
    )
    sizes = {item.text: item.get("font-size") for item in root.iter(f"{NS}text")}
    assert sizes == {"title": "25", "label": "13", "button": "20", "1234": "27"}


def test_font_name_and_style():
    font = Font("Courier New", 12, bold=True, italic=True)
    item = next(draw(lamp(off=Caption(text="x", font=font))).iter(f"{NS}text"))
    assert item.get("font-family", "").startswith("'Courier New', ")
    assert (item.get("font-weight"), item.get("font-style")) == ("bold", "italic")
    assert item.get("textLength") is None


@pytest.mark.parametrize(
    ("settings", "shown"),
    [
        ({}, "1234"),
        ({"total_digits": None}, "1234"),
        ({"total_digits": 6}, "123456"),
        ({"total_digits": 12}, "123456789012"),
        ({"fractional_digits": 2}, "12.34"),
        ({"fractional_digits": 4}, ".1234"),
        ({"total_digits": 7, "fractional_digits": 2, "comma_separator": True}, "12,345.67"),
        ({"total_digits": 6, "comma_separator": True}, "123,456"),
        ({"prefix": "$", "suffix": " psi"}, "$1234 psi"),
    ],
)
def test_numeric_entry_shows_digits(settings: dict, shown: str):
    assert number(**settings) == shown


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
    assert texts(root) == [long]
    [mark] = marks(root)
    assert float(mark.get("width", "0")) > RECT.width
    assert "clip" not in to_svg(Screen(1, "s", (lamp(off=Caption(text=long)),)), PANEL_7IN)
    assert not marks(draw(lamp(off=Caption(text="fits"))))


def test_too_wide_label_is_marked():
    assert marks(draw(lamp(label=Label(shown=True, text="W" * 40))))


@pytest.mark.parametrize(
    "obj",
    [
        PushButton("X", RECT, off=Caption(text="t", back_effect=16)),
        IndicatorLight("X", RECT, off=Caption(back_effect=3937)),
        NumericEntry("X", RECT, value=ValueStyle(back_effect=32)),
        StaticText("X", RECT, content=Caption(back_effect=48)),
        lamp(label=Label(shown=True, back_effect=16)),
        lamp(extra=(Property(0x3297, 9999),)),
        PushButton("X", RECT, extra=(Property(0x21FB, 200),)),
    ],
    ids=["button", "lamp", "number", "text", "label", "unknown effect", "unknown frame"],
)
def test_object_that_cannot_be_drawn_is_an_outline(obj: Any):
    [group] = groups(draw(obj))
    [outline] = outlines(group)
    assert (outline.get("x"), outline.get("y")) == ("16.5", "68.5")
    assert texts(group) == [f"{type(obj).__name__} {obj.name}"]


def test_frame_property_ids_of_the_outline_test_are_those_of_the_schema():
    ids = {prop.path: prop.id for prop in SCHEMA["PushButton"]}
    assert (ids["frame"], ids["off.back_effect"]) == (0x21FB, 0x3297)


def test_fill_effect_of_the_other_state_does_not_matter():
    obj = lamp(on=Caption(back_effect=16), off=Caption(text="OFF"))
    assert not outlines(draw(obj))
    assert outlines(draw(obj, state="on"))


@pytest.mark.parametrize(
    ("record", "what"),
    [
        (ObjectRecord("Group", (10, 20, 30, 40), (Property(0x61F6, "G"),), b"", ()), "Group G"),
        (ObjectRecord("Meter", (10, 20, 30, 40), (), b""), "Meter"),
        (ObjectRecord("PushButton", (30, 40, 30, 40), (), b""), "PushButton"),
        (ObjectRecord("PushButton", (30, 40, 10, 20), (), b""), "PushButton"),
    ],
)
def test_raw_object_is_an_outline_with_its_type_and_name(record: ObjectRecord, what: str):
    [group] = groups(draw(RawObject(record)))
    [outline] = outlines(group)
    assert texts(group) == [what]
    assert int(outline.get("width", "0")) > 0
    assert int(outline.get("height", "0")) > 0


def test_tiny_objects_have_no_negative_size():
    label = Label(shown=True, text="label")
    rect = Rect(0, 0, 1, 1)
    objects: list[ScreenObject] = []
    for frame in (0, 16, 25, 3):
        objects += [
            IndicatorLight("X", rect, frame=frame, label=label),
            PushButton("X", rect, frame=frame),
            NumericEntry("X", rect, frame=frame),
            StaticText("X", rect, frame=frame),
        ]
    for item in draw(*objects).iter(f"{NS}rect"):
        assert float(item.get("width", "0")) >= 0
        assert float(item.get("height", "0")) >= 0


def _every_character() -> list[str]:
    """Return texts that together hold every code point, also the surrogates."""
    codes = [*range(0, 0x250), *range(0xD7F0, 0xE010), *range(0xFDC0, 0x10010), sys.maxunicode]
    chunks = [codes[i : i + 30] for i in range(0, len(codes), 30)]
    return ["".join(map(chr, chunk)) for chunk in chunks]


def test_every_character_gives_well_formed_xml():
    objects: list[ScreenObject] = []
    for text in _every_character():
        if "\t" in text:
            text = text.replace("\t", "")
        # A record refuses two surrogates that would be read back as one character.
        text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")
        objects.append(lamp(off=Caption(text=text[:40]), description=text))
        objects.append(StaticText(text[:40], RECT, content=Caption(text=text, font=Font(text, 9))))
        record = ObjectRecord("Meter", (0, 0, 9, 9), (Property(0x61F6, text),), b"")
        objects.append(RawObject(record))
    assert len(groups(draw(*objects))) == len(objects)


def test_text_cannot_become_markup():
    text = "</text><script>\"x\" & 'y'</script>]]>"
    root = draw(
        IndicatorLight(text[:40], RECT, off=Caption(text=text, font=Font(text, 9))),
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
