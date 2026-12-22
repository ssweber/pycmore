"""Tests of the SVG preview of `pycmore.ea9.svg`."""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import build, themes
from pycmore.ea9._fonts import Font
from pycmore.ea9._layout import PANEL_7IN, PanelSize
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    FRAMES,
    SCHEMA,
    ButtonAction,
    ObjectStyle,
)
from pycmore.ea9.objects import (
    Caption,
    IndicatorLight,
    Label,
    LabelPosition,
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
from pycmore.ea9.svg import _SETTINGS, _clean, _Shows, to_svg

NS = "{http://www.w3.org/2000/svg}"
RECT = Rect(16, 68, 186, 104)
LABEL_FONT = Font("Arial", 11)  # The label font of the themes.
THEMES = [themes.PLANT_LIGHT, themes.PLANT_DARK, themes.CLASSIC]
CLASSES = {cls.__name__: cls for cls in (PushButton, IndicatorLight, NumericEntry, StaticText)}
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
        "Group with 0 children",
        "IndicatorLight L",
        "NumericEntry N",
    ]


@pytest.mark.parametrize("frame", [None, *sorted(FRAMES)])
@pytest.mark.parametrize("cls", [PushButton, IndicatorLight, NumericEntry, StaticText])
def test_each_type_with_each_frame_is_drawn_at_its_rectangle(cls: type[Any], frame: int | None):
    obj = cls("X", RECT, frame=frame)
    if cls is StaticText:
        obj = replace(obj, content=Caption(back_color=33))
    root = draw(obj)
    [group] = groups(root)
    if frame in (None, 0, 16, 25):
        assert not outlines(root)
    else:
        assert len(outlines(root)) == 1
        assert f"frame type {frame}" in title(group)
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
        ({"total_digits": None, "fractional_digits": 6}, ".123456"),
        ({"total_digits": 0}, ""),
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
    assert texts(groups(root)[0]) == [long]
    [mark] = marks(root)
    assert float(mark.get("width", "0")) > RECT.width
    assert "clip" not in to_svg(Screen(1, "s", (lamp(off=Caption(text=long)),)), PANEL_7IN)
    assert not marks(draw(lamp(off=Caption(text="fits"))))


def test_too_wide_label_is_marked():
    assert marks(draw(lamp(label=Label(shown=True, text="W" * 40))))


def test_text_that_reaches_into_the_padding_is_marked():
    # "WWWW" in Arial 12 is 4 * 944 * 15 / 1000 = 56.64 pixels wide.
    def marked(width: int) -> bool:
        obj = StaticText("T", Rect(0, 0, width, 40), content=Caption(text="WWWW", back_color=1))
        return bool(marks(draw(obj)))

    assert (marked(62), marked(63)) == (True, False)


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
    if kind != "StaticText":
        settings.setdefault("label", Label(shown=True, text="L"))
    settings.setdefault("frame", 16)
    return CLASSES[kind]("X", RECT, **settings)


@pytest.mark.parametrize("kind", CLASSES)
def test_table_has_every_setting_of_the_editor(kind: str):
    editor = {item["id"] for item in TABLE["kinds"][kind]["settings"]}
    assert set(_SETTINGS[kind]) == editor
    schema = {prop.id: prop.path for prop in SCHEMA[kind]}
    assert all(_SETTINGS[kind][key][0] == path for key, path in schema.items())


def _entries(shows: _Shows) -> list[Any]:
    return [
        pytest.param(kind, key, name, id=f"{kind}-{name}")
        for kind, table in _SETTINGS.items()
        for key, (name, how) in table.items()
        if how is shows
    ]


@pytest.mark.parametrize(("kind", "key", "name"), _entries(_Shows.NOT_DRAWN))
def test_setting_that_is_not_drawn_is_marked(kind: str, key: int, name: str):
    state = "on" if name.startswith("on.") else "off"
    base = _setting(kind)
    if name not in {prop.path for prop in SCHEMA[kind]}:
        obj = replace(base, extra=(Property(key, True),))
    else:
        group, _, field = name.rpartition(".")
        value: Any = True
        if name.endswith("back_effect"):
            value = 16
        elif name == "object_style":
            value = ObjectStyle.STYLE_2
        if group:
            obj = replace(base, **{group: replace(getattr(base, group), **{field: value})})
        else:
            obj = replace(base, **{field: value})
    root = draw(obj, state=state)
    assert len(outlines(root)) == 1
    assert title(groups(root)[0]) == f"{kind} X. Not shown: {name}."
    assert not outlines(draw(base, state=state))


# A value of each kind of property, for bits 12 to 14 of its ID.
_VALUES: dict[int, Any] = {1: True, 2: 1, 3: 1, 4: 1, 5: 1.0, 6: "x"}


def _twice(kind: str, key: int, name: str) -> Any:
    """Return an object that holds property *key* two times in `extra`, so no field reads it."""
    settings: dict[str, Any] = {"extra": (Property(key, _VALUES[key >> 12 & 7]),) * 2}
    if name in ("frame", "total_digits", "keypad"):
        settings[name] = None
    if name.startswith("scaling."):
        settings["scaling"] = Scaling()
    if name == "label.shown":
        settings["label"] = Label()
    if name == "label.text":
        settings["label"] = Label(shown=True)
    return _setting(kind, **settings)


@pytest.mark.parametrize(
    ("kind", "key", "name"),
    [p for p in _entries(_Shows.DRAWN) if p.values[2] not in ("name", "TRANSPARENT")],
)
def test_drawn_setting_that_could_not_be_read_is_marked(kind: str, key: int, name: str):
    state = "on" if name.startswith("on.") else "off"
    root = draw(_twice(kind, key, name), state=state)
    assert len(outlines(root)) == 1
    assert f"{name} (not read)" in title(groups(root)[0])


@pytest.mark.parametrize(("kind", "key", "name"), _entries(_Shows.NO_LOOK))
def test_setting_that_does_not_change_the_look_is_not_marked(kind: str, key: int, name: str):
    assert not outlines(draw(_twice(kind, key, name)))


def test_unknown_property_is_marked():
    root = draw(lamp(extra=(Property(0x3AAA, 1),)))
    assert title(groups(root)[0]).endswith("Not shown: property 0x3aaa.")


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


def test_text_that_differs_between_languages_is_marked():
    root = draw(lamp(off=Caption(text=("a",) * 8 + ("b",))))
    assert title(groups(root)[0]).endswith("Not shown: off.text differs between languages.")
    assert outlines(root)


def test_visibility_is_marked():
    root = draw(StaticText("T", RECT, visibility=Visibility(enabled=True)))
    assert title(groups(root)[0]) == "StaticText T. Not shown: visibility.enabled."


def test_transparent_text_has_no_background():
    content = Caption(text="x", back_color=17)
    opaque = StaticText("T", RECT, frame=0, content=content)
    clear = replace(opaque, extra=(Property(0x16A9, True),))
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
        StaticText(
            "T", RECT, frame=0, content=Caption(back_color=1), extra=(Property(0x16A9, True),)
        ),
    ],
)
def test_static_text_with_nothing_to_show_is_outlined(obj: StaticText):
    root = draw(obj)
    assert title(groups(root)[0]) == "StaticText T. Nothing to show."
    assert len(outlines(root)) == 1


@pytest.mark.parametrize(
    ("rect", "corner"),
    [
        (Rect(900, 10, 50, 50), (792.5, 10.5)),
        (Rect(-100, -100, 50, 50), (0.5, 0.5)),
        (Rect(30, 480, 50, 50), (30.5, 472.5)),
    ],
)
def test_object_outside_the_panel_is_marked_at_the_nearest_edge(rect: Rect, corner: tuple):
    raw = ObjectRecord("Meter", (rect.x, rect.y, rect.right, rect.bottom), (), b"")
    root = draw(PushButton("B", rect, frame=16), RawObject(raw))
    assert [(float(o.get("x", "0")), float(o.get("y", "0"))) for o in outlines(root)] == [
        corner
    ] * 2
    assert names(root) == ["PushButton B", "Meter"]
    for item in root.findall(f"{NS}text"):
        assert 0 <= float(item.get("x", "0")) <= 800 - 30
        assert 11 <= float(item.get("y", "0")) <= 477


def test_name_on_an_outline_at_the_right_edge_stays_in_the_panel():
    raw = ObjectRecord("Meter", (790, 10, 840, 40), (Property(0x61F6, "a long name"),), b"")
    [item] = draw(RawObject(raw)).findall(f"{NS}text")
    assert float(item.get("x", "0")) < 800 - 80


def test_name_of_an_outline_is_on_top_of_later_objects():
    root = draw(
        RawObject(ObjectRecord("Meter", (0, 0, 90, 90), (), b"")),
        StaticText("T", Rect(0, 0, 800, 480), content=Caption(back_color=1)),
    )
    assert [child.tag for child in root][-1] == f"{NS}text"
    assert names(root) == ["Meter"]


@pytest.mark.parametrize(
    ("record", "what"),
    [
        (ObjectRecord("Group", (10, 20, 30, 40), (Property(0x61F6, "G"),), b"", ()),
         "Group G with 0 children"),
        (ObjectRecord("Group", (10, 20, 30, 40), (), b"",
                      (ObjectRecord("Meter", (10, 20, 30, 40), (), b""),)),
         "Group with 1 child"),
        (ObjectRecord("Meter", (10, 20, 30, 40), (), b""), "Meter"),
        (ObjectRecord("PushButton", (30, 40, 30, 40), (), b""), "PushButton"),
        (ObjectRecord("PushButton", (30, 40, 10, 20), (), b""), "PushButton"),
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
            with build.row(), build.column():
                build.numeric_entry("Speed, rpm", tag="T", limits=(0, 1800), suffix=" rpm")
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
    assert title(groups(root)[0]).startswith(f"IndicatorLight {text[:40]}")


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
