"""Tests of the dataclasses of `pycmore.ea9`, its themes and the conversion to records.

`FIELDS` names, for each field, the label that the editor's Property List shows for it. The test
of the field mapping looks up the property that a field wrote in `devtools/ea9_settings.json`,
so it does not rest on the IDs of `pycmore.ea9._schema`.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Iterator
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._convert import screen_fonts, screen_from_record, screen_to_record
from pycmore.ea9._fonts import Font, add_fonts
from pycmore.ea9._palette import PALETTE, contrast
from pycmore.ea9._records import (
    ObjectRecord,
    Property,
    ScreenRecord,
    format_screen,
    parse_screen,
)
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import SCHEMA, Alignment, ButtonAction, Choice, Int, LanguageText, Text
from pycmore.ea9.objects import (
    Caption,
    Focus,
    IndicatorLight,
    Label,
    Notification,
    NumericEntry,
    PushButton,
    Range,
    RawObject,
    Scaling,
    Screen,
    StaticText,
    ValueStyle,
    Visibility,
)
from pycmore.ea9.themes import (
    CLASSIC,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Colors,
    Theme,
)

TABLE = json.loads(
    (Path(__file__).resolve().parents[1] / "devtools" / "ea9_settings.json").read_text("utf-8")
)
THEMES = [PLANT_LIGHT, PLANT_DARK, CLASSIC, PLANT_LIGHT_PLAIN_BUTTONS]
CLASSES = {cls.__name__: cls for cls in (PushButton, IndicatorLight, NumericEntry, StaticText)}
ROLES = [(cls, role) for cls in CLASSES.values() for role in (None, *cls.ROLES)]
TAGS = {f"tag{n}": n for n in range(1, 10)}
FONT = Font("Arial", 33, italic=True)
HEAD = b"EA-SCR  \0\0" + struct.pack("<H", 0x0634) + bytes(n % 256 for n in range(300 - 12))
SETTINGS = bytes(range(11))
RECT = Rect(10, 20, 200, 90)
# The settings of a new numeric entry. A test of one field starts without them.
BARE: dict[str, dict[str, Any]] = {
    "NumericEntry": {"keypad": None, "total_digits": None, "scaling": Scaling()}
}
# The fields that are not one setting of the Property List.
NOT_SETTINGS = {"rect", "role", "tail", "extra"}


def _fonts() -> dict[Font, int]:
    themed = [
        getattr(theme, item.name)
        for theme in THEMES
        for item in fields(Theme)
        if item.name.endswith("_font")
    ]
    return {font: number for number, font in enumerate(dict.fromkeys([FONT, *themed]))}


FONTS = _fonts()


def _caption(prefix: str, group: str) -> list[tuple[str, Any, str]]:
    return [
        (f"{prefix}.text", "Words", f"{group}/Text"),
        (f"{prefix}.text_color", 101, f"{group}/Text Color"),
        (f"{prefix}.back_color", 102, f"{group}/Back Color"),
        (f"{prefix}.back_effect", 16, f"{group}/Back Color effect"),
        (f"{prefix}.font", FONT, f"{group}/Font"),
        (f"{prefix}.alignment", Alignment.RIGHT, f"{group}/Alignment"),
        (f"{prefix}.text_blink", True, f"{group}/Text Blink"),
        (f"{prefix}.back_blink", True, f"{group}/Back Blink"),
    ]


_COMMON = [
    ("name", "Other", "Name"),
    ("frame", 25, "Misc/Frame Type"),
    ("locked", True, "Lock"),
    ("description", "About", "Misc/Description"),
    ("visibility.enabled", True, "Visibility Option"),
    ("visibility.tag", "tag1", "Visibility Option/Tag Name"),
    ("visibility.condition", 2, "Visibility Option/Condition"),
    ("visibility.value", 7.5, "Visibility Option/Value"),
]
_STYLE = [("object_style", 1, "General/Object Style")]
_LABEL = [
    ("label.shown", True, "Label"),
    ("label.text", "Words", "Label/Text"),
    ("label.text_color", 103, "Label/Text Color"),
    ("label.back_color", 104, "Label/Back Color"),
    ("label.back_effect", 17, "Label/Back Color effect"),
    ("label.font", FONT, "Label/Font"),
    ("label.alignment", 5, "Label/Alignment"),
    ("label.position", 1, "Label/Position"),
]
_LAMP = [*_caption("on", "On Text"), *_caption("off", "Off Text"), *_LABEL, *_STYLE]
FIELDS: dict[str, list[tuple[str, Any, str]]] = {
    "PushButton": [
        *_COMMON,
        *_LAMP,
        ("tag", "tag2", "General/Button Tag"),
        ("action", ButtonAction.SET_ON, "General/Object Type"),
        ("press_delay", True, "Option/Press Delay"),
        ("press_delay_time", 4, "Option/Press Delay/Value"),
        ("release_delay", True, "Option/Release Delay"),
        ("release_delay_time", 5, "Option/Release Delay/Value"),
        ("sound", 1, "Option/Sound/Sound Type"),
        ("password", True, "Password"),
    ],
    "IndicatorLight": [*_COMMON, *_LAMP, ("tag", "tag2", "General/Indicator Tag")],
    "NumericEntry": [
        *_COMMON,
        *_STYLE,
        *_LABEL,
        ("tag", "tag2", "General/Data Entry Tag"),
        ("keypad", 11402, "General/Keypad"),
        ("value.text_color", 105, "Font & Color/Text Color"),
        ("value.back_color", 106, "Font & Color/Back Color"),
        ("value.back_effect", 18, "Font & Color/Back Color effect"),
        ("value.font", FONT, "Font & Color/Font"),
        ("value.text_blink", True, "Font & Color/Text Blink"),
        ("value.back_blink", True, "Font & Color/Back Blink"),
        ("justify", 2, "Display Format/Justify"),
        ("total_digits", 6, "Display Format/Total Digits"),
        ("fractional_digits", 3, "Display Format/Fractional Digits"),
        ("comma_separator", True, "Display Format/Comma Separator"),
        ("prefix", "pre", "Display Format/Prefix"),
        ("suffix", "suf", "Display Format/Suffix"),
        ("use_display_tag", True, "General/Use Display Tag"),
        ("display_tag", "tag3", "General/Use Display Tag/Data Display Tag"),
        ("use_decimal_point_tag", True, "General/Use Tag for Decimal Point"),
        ("decimal_point_tag", "tag4", "General/Use Tag for Decimal Point/Decimal Point Tag"),
        ("range.enabled", True, "Range"),
        ("range.minimum", -5.0, "Range/Min"),
        ("range.maximum", 1800.0, "Range/Max"),
        ("scaling.enabled", True, "Scaling"),
        ("scaling.plc1", 1.0, "Scaling/Scale PLC1"),
        ("scaling.plc2", 2.0, "Scaling/Scale PLC2"),
        ("scaling.display1", 3.0, "Scaling/Scale Display1"),
        ("scaling.display2", 4.0, "Scaling/Scale Display2"),
        ("focus.enabled", True, "Object Focus Option"),
        ("focus.tag", "tag5", "Object Focus Option/Tag Name"),
        ("focus.condition", 3, "Object Focus Option/Condition"),
        ("focus.value", 8.0, "Object Focus Option/Value"),
        ("notification.enabled", True, "Notification & Handshake Option"),
        ("notification.tag", "tag6", "Notification & Handshake Option/Notification Tag"),
        ("notification.handshake_tag", "tag7", "Notification & Handshake Option/Handshake Tag"),
        ("notification.timeout", 600, "Notification & Handshake Option/Handshake Time out"),
        ("password", True, "Password"),
    ],
    "StaticText": [
        *_COMMON,
        *_caption("content", "Object Text"),
        ("advanced", True, "Misc/Advanced"),
    ],
}
CASES = [(name, *case) for name, cases in FIELDS.items() for case in cases]


def _set(obj: Any, path: str, value: Any) -> Any:
    head, _, rest = path.partition(".")
    return replace(obj, **{head: _set(getattr(obj, head), rest, value) if rest else value})


def _screen(*objects: Any) -> Screen:
    return Screen(7, "Pumps", objects, head=HEAD, settings=SETTINGS, note="A note")


def _write(screen: Screen, theme: Theme = PLANT_LIGHT) -> ScreenRecord:
    """Return the record of *screen* after it went through its bytes."""
    record = screen_to_record(screen, tags=TAGS, fonts=FONTS, theme=theme)
    return parse_screen(format_screen(record))


def _read(record: ScreenRecord, theme: Theme = PLANT_LIGHT) -> Screen:
    return screen_from_record(record, tags=TAGS, fonts=FONTS, theme=theme)


def _properties(obj: Any, theme: Theme = PLANT_LIGHT) -> dict[int, Any]:
    (record,) = _write(_screen(obj), theme).objects
    result = {item.id: item.value for item in record.properties}
    assert len(result) == len(record.properties), "A property is there twice."
    return result


def _full(cls: type, role: str | None) -> Any:
    """Return an object of *cls* with every field set."""
    obj = cls("Object", RECT, role=role, tail=b"\x02")
    for path, value, _ in FIELDS[cls.__name__]:
        obj = _set(obj, path, value)
    return obj


def _label_of(row: dict[str, Any], node: dict[str, Any]) -> str:
    return node["path"] + (" effect" if node.get("role") == "effect" else "")


def _leaves(obj: Any, prefix: str = "") -> Iterator[str]:
    for item in fields(obj):
        value = getattr(obj, item.name)
        if is_dataclass(value) and not isinstance(value, Font | Rect):
            yield from _leaves(value, f"{item.name}.")
        else:
            yield prefix + item.name


@pytest.mark.parametrize("name", FIELDS)
def test_every_field_has_a_case_in_the_field_mapping(name: str) -> None:
    obj = CLASSES[name]("Object", RECT)
    assert sorted(set(_leaves(obj)) - NOT_SETTINGS) == sorted(path for path, _, _ in FIELDS[name])


@pytest.mark.parametrize(("name", "path", "value", "label"), CASES)
def test_a_field_writes_the_property_of_its_label_and_no_other(
    name: str, path: str, value: Any, label: str
) -> None:
    base = CLASSES[name]("Object", RECT, role=None, **BARE.get(name, {}))
    before = _properties(base)
    changed = _set(base, path, value)
    after = _properties(changed)
    ids = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    assert len(ids) == 1
    rows = {row["id"]: row for row in TABLE["kinds"][name]["settings"]}
    row = rows[ids.pop()]
    assert label in [_label_of(row, node) for node in row["nodes"]]
    assert _read(_write(_screen(changed))).objects == (changed,)


# The settings of the table that have no field. They survive in `extra`.
WITHOUT_A_FIELD = {
    "PushButton": {
        "DISPLAYFRAME", "HIDE", "INTERLOCK", "PASSWORDMASTER", "INTERLOCKCONDITION",
        "PASSWORDGROUP", "INTERLOCKTAGID", "INTERLOCKVALUE", "SOUNDNAME",
    },
    "IndicatorLight": {"DISPLAYFRAME", "HIDE"},
    "NumericEntry": {
        "DISPLAYFRAME", "HIDE", "ONDELAY", "OFFDELAY", "INTERLOCK", "PASSWORDMASTER",
        "AUTO_DECIMAL", "ONDELAYTIME", "OFFDELAYTIME", "SOUNDLIBRARY", "INTERLOCKCONDITION",
        "PASSWORDGROUP", "DATATYPE", "KEYPADPOSITION", "INTERLOCKTAGID", "SOUNDTAGID",
        "TABINDEX", "INTERLOCKVALUE",
    },
    "StaticText": {
        "DISPLAYFRAME", "HIDE", "TRANSPARENT", "SCROLL", "HORIZONTAL", "UPDATEINTERVAL",
        "UPDATETIME",
    },
}  # fmt: skip


@pytest.mark.parametrize("name", SCHEMA)
def test_the_schema_agrees_with_the_table(name: str) -> None:
    rows = {row["id"]: row for row in TABLE["kinds"][name]["settings"]}
    ids = [prop.id for prop in SCHEMA[name]]
    assert len(ids) == len(set(ids))
    assert {row["names"][0] for row in rows.values() if row["id"] not in ids} == (
        WITHOUT_A_FIELD[name]
    )
    for prop in SCHEMA[name]:
        row = rows[prop.id]
        rule = prop.rule
        for node in row["nodes"]:
            if isinstance(rule, Text | LanguageText):
                assert node.get("max_length", rule.limit) == rule.limit, prop.path
            if isinstance(rule, Int) and "max" in node:
                assert (rule.low, rule.high) == (node["min"], node["max"]), prop.path
            if isinstance(rule, Choice):
                values = TABLE["lists"][node["list"]] if "list" in node else node.get("values")
                if values:
                    assert rule.values == {int(key) for key in values}, prop.path


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(("cls", "role"), ROLES)
def test_a_screen_reads_back_as_it_was_written(cls: type, role: str | None, theme: Theme) -> None:
    for obj in (cls("Object", RECT, role=role), _full(cls, role)):
        screen = _screen(obj)
        assert _read(_write(screen, theme), theme) == screen


def test_a_screen_with_every_object_type_reads_back() -> None:
    group = ObjectRecord(
        "Group", (0, 0, 9, 9), (), b"", (ObjectRecord("Line", (1, 2, 3, 4), (), b""),)
    )
    screen = _screen(
        RawObject(group), *(cls(cls.__name__, RECT, tag="tag1") if cls is not StaticText
        else cls(cls.__name__, RECT) for cls in CLASSES.values())
    )  # fmt: skip
    assert _read(_write(screen)) == screen


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("cls", CLASSES.values())
def test_an_override_that_equals_the_theme_stays_an_override(cls: type, theme: Theme) -> None:
    obj = cls("Object", RECT)
    written = _properties(obj, theme)
    for prop in SCHEMA[cls.__name__]:
        if prop.id in written and prop.path not in (
            "name",
            "description",
            "keypad",
            "total_digits",
        ):
            if prop.path.startswith("scaling."):
                continue
            value = written[prop.id]
            if prop.path.endswith("font"):
                value = next(font for font, number in FONTS.items() if number == value)
            changed = _set(obj, prop.path, value)
            screen = _screen(changed)
            assert _read(_write(screen, theme), theme) == screen, prop.path


def test_a_property_without_a_field_stays_in_extra() -> None:
    unknown = (Property(0x2FFF, 9), Property(0x13ED, True), Property(0xB085, ((0, 3),)))
    for cls in CLASSES.values():
        screen = _screen(cls("Object", RECT, extra=unknown))
        assert _read(_write(screen)) == screen


@pytest.mark.parametrize(
    "item",
    [
        Property(0x21FB, 99),  # A frame type that the editor does not have.
        Property(0x3065, 500),  # A tag number that the tags do not have.
        Property(0x312E, 500),  # A font number that the fonts do not have.
        Property(0x6290, "one language"),
        Property(0x30DC, 999),
    ],
)
def test_a_value_that_no_field_can_hold_stays_as_it_is(item: Property) -> None:
    properties = (Property(0x61F6, "Old"), item)
    record = ObjectRecord("IndicatorLight", (0, 0, 9, 9), properties, b"")
    screen = _read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    (obj,) = screen.objects
    assert isinstance(obj, IndicatorLight)
    assert obj.extra == (item,)
    assert obj.role is None
    assert _write(screen).objects == (record,)


def test_a_theme_leaves_a_value_of_extra_alone() -> None:
    kept = Property(0x30DC, 999)
    written = _properties(IndicatorLight("Lamp", RECT, extra=(kept,)))
    assert written[0x30DC] == 999


def test_an_object_without_a_role_keeps_the_look_of_its_file() -> None:
    record = ObjectRecord("PushButton", (0, 0, 9, 9), (Property(0x61F6, "Old"),), b"")
    screen = _read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    assert screen.objects == (PushButton("Old", Rect(0, 0, 9, 9), role=None, tail=b""),)
    assert _write(screen).objects == (record,)


def test_another_theme_keeps_the_colors_of_the_file() -> None:
    written = _write(_screen(PushButton("PB", RECT, role="start")), CLASSIC)
    other = _read(written, PLANT_DARK)
    (before,), (after,) = written.objects, _write(other, PLANT_DARK).objects
    # Only the list of the object's own fields in the description changes.
    assert [p for p in after.properties if p.id != 0x61F7] == [
        p for p in before.properties if p.id != 0x61F7
    ]


@pytest.mark.parametrize(
    "record",
    [
        ObjectRecord("Line", (0, 0, 9, 9), (Property(0x61F6, "Line1"),), b""),
        ObjectRecord("PushButton", (5, 0, 5, 9), (Property(0x61F6, "Flat"),), b""),
        ObjectRecord("PushButton", (0, 0, 9, 9), (), b""),
        ObjectRecord(
            "NumericEntry",
            (0, 0, 9, 9),
            (Property(0x61F6, "N"), Property(0x2684, 2), Property(0x2685, 3)),
            b"",
        ),
    ],
)
def test_an_object_that_no_dataclass_holds_is_a_raw_object(record: ObjectRecord) -> None:
    screen = _read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    assert screen.objects == (RawObject(record),)
    assert _write(screen).objects == (record,)


def test_a_raw_object_cannot_hide_a_button() -> None:
    record = ObjectRecord("PushButton", (0, 0, 9, 9), (Property(0x61F6, "PB"),), b"")
    with pytest.raises(ValueError, match="PushButton"):
        RawObject(record)


def test_a_text_for_each_language_reads_back() -> None:
    words = tuple("abcdefghi")
    screen = _screen(StaticText("T", RECT, content=Caption(words)))
    assert _read(_write(screen)) == screen
    assert _properties(screen.objects[0])[0x628B] == "\t".join(words)


def test_the_classic_start_button_writes_the_values_that_c_more_converted() -> None:
    button = PushButton(
        "PB_Start", RECT, role="start", tag="tag1", on=Caption("Start"), off=Caption("Start")
    )
    number = FONTS[Font("Arial", 16, bold=True)]
    written = _properties(button, CLASSIC)
    written.pop(0x61F7)
    assert written == {
        0x61F6: "PB_Start",
        0x21FB: 25,
        0x3065: 1,
        0x6290: "\t".join(["Start"] * 9),
        0x30DB: 0,
        0x30DC: 33,
        0x312E: number,
        0x6295: "\t".join(["Start"] * 9),
        0x30DD: 0,
        0x30DE: 33,
        0x312F: number,
    }


def test_a_lamp_that_is_off_is_gray_and_on_has_the_role() -> None:
    written = _properties(IndicatorLight("Lamp", RECT, role="fault"))
    assert (written[0x30DB], written[0x30DC]) == (15, 17)
    assert (written[0x30DD], written[0x30DE]) == (4, 12)


def test_a_new_numeric_entry_has_the_values_that_c_more_converted() -> None:
    written = _properties(NumericEntry("NE", RECT, role=None))
    assert written == {
        0x61F6: "NE",
        0x36C9: 11401,
        0x2684: 4,
        0x5387: 9999.0,
        0x5389: 9999.0,
    }


@pytest.mark.parametrize(
    ("make", "words"),
    [
        (lambda: PushButton("PB", RECT, frame=13), ("PushButton 'PB'", "frame")),
        (lambda: PushButton("PB", RECT, on=Caption(back_color=128)), ("PB", "on.back_color")),
        (lambda: PushButton("PB", RECT, action=5), ("PB", "action")),  # ty: ignore
        (lambda: PushButton("PB", RECT, label=Label(text="x" * 41)), ("PB", "label.text")),
        (lambda: PushButton("PB", RECT, off=Caption("a\tb")), ("PB", "off.text")),
        (lambda: PushButton("PB", RECT, off=Caption(("a",) * 9)), ("PB", "off.text")),
        (lambda: PushButton("PB", RECT, role="run it"), ("PB", "role")),
        (lambda: PushButton("x" * 41, RECT), ("name",)),
        (lambda: PushButton("PB", Rect(32000, 0, 1000, 9)), ("PB", "rect")),
        (lambda: PushButton("PB", RECT, tag=""), ("PB", "tag")),
        (lambda: PushButton("PB", RECT, locked=1), ("PB", "locked")),  # ty: ignore
        (lambda: PushButton("PB", RECT, description=""), ("PB", "description")),
        (lambda: PushButton("PB", RECT, description="[pycmore role=run]"), ("PB", "description")),
        (lambda: PushButton("PB", RECT, extra=(Property(0x21FB, 1),)), ("PB", "frame")),
        (lambda: IndicatorLight("L", RECT, role="start"), ("IndicatorLight 'L'", "role")),
        (lambda: NumericEntry("N", RECT, range=Range(maximum=float("nan"))), ("range.maximum",)),
        (lambda: NumericEntry("N", RECT, fractional_digits=5), ("N", "fractional_digits")),
        (lambda: NumericEntry("N", RECT, prefix="123456789"), ("N", "prefix")),
        (lambda: StaticText("T", RECT, visibility=Visibility(condition=6)), ("T", "visibility")),  # ty: ignore
    ],
)
def test_a_value_that_is_not_allowed_names_the_object_and_the_field(
    make: Any, words: tuple[str, ...]
) -> None:
    with pytest.raises(ValueError) as error:
        make()
    assert all(word in str(error.value) for word in words), error.value


def test_a_group_of_the_wrong_class_is_refused() -> None:
    with pytest.raises(TypeError, match="PushButton 'PB': on"):
        PushButton("PB", RECT, on=ValueStyle())  # ty: ignore


@pytest.mark.parametrize(
    ("obj", "field"),
    [
        (PushButton("PB", RECT, tag="missing"), "PushButton 'PB': tag"),
        (
            NumericEntry("N", RECT, focus=Focus(tag="missing")),
            "NumericEntry 'N': focus.tag",
        ),
        (
            NumericEntry("N", RECT, notification=Notification(tag="missing")),
            "NumericEntry 'N': notification.tag",
        ),
        (StaticText("T", RECT, content=Caption(font=Font("Other", 9))), "T': content.font"),
        (PushButton("PB", RECT, extra=(Property(0x3065, 1),)), "Set the field tag"),
        (PushButton("PB", RECT, description="d" * 390), "PB': description"),
    ],
)
def test_the_writer_names_what_it_cannot_write(obj: Any, field: str) -> None:
    with pytest.raises(ValueError, match=field):
        _write(_screen(obj))


def test_two_tags_cannot_have_the_same_number() -> None:
    with pytest.raises(ValueError, match="same tag number 1"):
        screen_to_record(_screen(), tags={"a": 1, "b": 1})


def test_the_screen_fonts_are_the_ones_that_the_writer_needs() -> None:
    screen = _screen(
        PushButton("PB", RECT, label=Label(shown=True)),
        NumericEntry("N", RECT),
        StaticText("T", RECT, role="title", content=Caption(font=FONT)),
    )
    needed = screen_fonts(screen)
    assert needed == (
        Font("Arial", 16, bold=True),
        Font("Arial", 11),
        Font("Arial", 22, bold=True),
        FONT,
    )
    screen_to_record(screen, fonts={font: n for n, font in enumerate(needed)})


def test_the_label_is_styled_only_while_it_is_shown() -> None:
    hidden = _properties(IndicatorLight("L", RECT))
    shown = _properties(IndicatorLight("L", RECT, label=Label(shown=True)))
    assert 0x30EE not in hidden and 0x3132 not in hidden
    assert (shown[0x30EE], shown[0x30EF]) == (2, 13)


def _section(*entries: tuple[int, str, int, int, int], rest: bytes = b"after") -> bytes:
    data = bytearray(b"EA-PRJ  " + bytes(62) + struct.pack("<H", len(entries)))
    for number, name, charset, size, flags in entries:
        raw = name.encode("utf-16-le") + b"\0"
        data += struct.pack("<HB", number, len(raw)) + raw
        data += struct.pack("<BHB", charset, size, flags)
    return bytes(data) + rest


def test_add_fonts_appends_only_the_fonts_that_the_list_does_not_have() -> None:
    section = _section((0, "Arial", 0, 9, 0x10), (4, "Arial", 0, 16, 0), (7, "Ms", 128, 9, 0))
    wanted = [Font("Arial", 16), Font("Arial", 20, bold=True), Font("Arial", 11)]
    result, numbers = add_fonts(section, [*wanted, *wanted])
    assert numbers == {
        Font("Arial", 9): 0,
        Font("Arial", 16): 4,
        Font("Arial", 20, bold=True): 8,
        Font("Arial", 11): 9,
    }
    assert result == _section(
        (0, "Arial", 0, 9, 0x10),
        (4, "Arial", 0, 16, 0),
        (7, "Ms", 128, 9, 0),
        (8, "Arial", 0, 20, 1),
        (9, "Arial", 0, 11, 0x10),
    )
    assert add_fonts(result, wanted) == (result, numbers)


def test_add_fonts_refuses_another_section() -> None:
    with pytest.raises(ValueError, match="EA-PRJ"):
        add_fonts(b"EA-SCR  " + bytes(80), [])


@pytest.mark.parametrize("theme", THEMES)
def test_each_pair_of_a_theme_has_contrast_to_read(theme: Theme) -> None:
    pairs = {
        item.name: getattr(theme, item.name)
        for item in fields(theme)
        if isinstance(getattr(theme, item.name), Colors)
    }
    assert len(pairs) == 13
    low = {name: contrast(p.text, p.back) for name, p in pairs.items()}
    assert {name: value for name, value in low.items() if value < 4.5} == {}


def _rgb(number: int) -> tuple[int, int, int]:
    red, green, blue = bytes.fromhex(PALETTE[number])
    return red, green, blue


def test_the_default_theme_has_a_green_start_a_red_stop_and_a_soft_green_run() -> None:
    red, green, blue = _rgb(PLANT_LIGHT.start.back)
    assert green > red and green > blue
    red, green, blue = _rgb(PLANT_LIGHT.stop.back)
    assert red > green and red > blue
    for theme in (PLANT_LIGHT, PLANT_DARK):
        red, green, blue = _rgb(theme.run.back)
        assert green > red and green > blue and red > 100 and blue > 100


def test_the_palette_has_128_colors() -> None:
    assert len(PALETTE) == 128
    assert contrast(0, 15) == pytest.approx(21)


def test_the_plain_buttons_are_a_white_start_and_a_black_stop() -> None:
    changed = replace(PLANT_LIGHT, start=Colors(0, 15), stop=Colors(15, 2))
    assert changed == PLANT_LIGHT_PLAIN_BUTTONS
