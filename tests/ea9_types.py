"""Checks that compare the dataclass of an EA9 object type with `devtools/ea9_settings.json`.

The test file of a type has a table of its fields. Each row is the path of a field, a value for it
and the label that the editor's Property List shows for it. The checks look up the property that
the field wrote in the table of settings, so they do not rest on the IDs of `SETTINGS`::

    FIELDS = [*COMMON, *LABEL, ("tag", "tag2", "General/Indicator Tag")]

    def test_every_field_has_a_row():
        check_fields_are_complete(IndicatorLight, FIELDS)

    @pytest.mark.parametrize(("path", "value", "label"), FIELDS)
    def test_a_field_writes_the_property_of_its_label(path, value, label):
        check_field(IndicatorLight, path, value, label)

    def test_the_settings_agree_with_the_table():
        check_settings(IndicatorLight, without_a_field={"DISPLAYFRAME", "HIDE"})

    def test_an_object_reads_back_as_it_was_written():
        check_round_trip(IndicatorLight, FIELDS)
"""

from __future__ import annotations

import json
import struct
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import Any

from pycmore.ea9._convert import screen_from_record, screen_to_record
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import Picture
from pycmore.ea9._records import ScreenRecord, format_screen, parse_screen
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Choice, Each, Int, LanguageText, Text
from pycmore.ea9.objects import Label, Screen
from pycmore.ea9.themes import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Theme,
)

TABLE = json.loads(
    (Path(__file__).resolve().parents[1] / "devtools" / "ea9_settings.json").read_text("utf-8")
)
MATERIAL = [MATERIAL_LIGHT, MATERIAL_DARK]
THEMES = [PLANT_LIGHT, PLANT_DARK, CLASSIC, PLANT_LIGHT_PLAIN_BUTTONS, *MATERIAL]
TAGS = {f"tag{n}": n for n in range(1, 10)}
PICTURES = {Picture(2, 1, bytes((n, 0, 0, 0, n, 0))): n for n in range(2, 6)}
FONT = Font("Arial", 33, italic=True)
HEAD = b"EA-SCR  \0\0" + struct.pack("<H", 0x0634) + bytes(n % 256 for n in range(300 - 12))
SETTINGS = bytes(range(11))
RECT = Rect(10, 20, 200, 90)
# The fields that are not one setting of the Property List.
NOT_SETTINGS = {
    "rect", "extra", "given", "source", "visibility.bit", "visibility.from_when", "in_stack", "above", "seen",
    "longest_text", "added_by", "known_tags", "project", "micro", "ea9", "exponents", "recipes", "unread", "from_call", "moved",
    "promised_limits", "meant",
    "is_label", "whole",
}  # fmt: skip

Row = tuple[str, Any, str]


def _fonts() -> dict[Font, int]:
    themed = [
        getattr(theme.with_fonts(), item.name)
        for theme in THEMES
        for item in fields(Theme)
        if item.name.endswith("_font")
    ]
    return {font: number for number, font in enumerate(dict.fromkeys([FONT, *themed]))}


FONTS = _fonts()


def caption_rows(prefix: str, group: str) -> list[Row]:
    """Return the rows of a `Caption` in the field *prefix*, for the settings of *group*."""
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


COMMON: list[Row] = [
    ("name", "Other", "Name"),
    ("frame", 25, "Misc/Frame Type"),
    ("locked", True, "Lock"),
    ("description", "About", "Misc/Description"),
    ("visibility.enabled", True, "Visibility Option"),
    ("visibility.tag", "tag1", "Visibility Option/Tag Name"),
    ("visibility.condition", 2, "Visibility Option/Condition"),
    ("visibility.value", 7.5, "Visibility Option/Value"),
]
LABEL: list[Row] = [
    ("label.shown", True, "Label"),
    ("label.text", "Words", "Label/Text"),
    ("label.text_color", 103, "Label/Text Color"),
    ("label.back_color", 104, "Label/Back Color"),
    ("label.back_effect", 17, "Label/Back Color effect"),
    ("label.font", FONT, "Label/Font"),
    ("label.alignment", 5, "Label/Alignment"),
    ("label.position", 1, "Label/Position"),
]


def set_path(obj: Any, path: str, value: Any) -> Any:
    head, _, rest = path.partition(".")
    return replace(obj, **{head: set_path(getattr(obj, head), rest, value) if rest else value})


def screen_of(*objects: Any) -> Screen:
    return Screen(7, "Pumps", objects, head=HEAD, settings=SETTINGS, note="A note")


def write(screen: Screen, template: ScreenRecord | None = None) -> ScreenRecord:
    """Return the record of *screen* after it went through its bytes."""
    record = screen_to_record(screen, tags=TAGS, fonts=FONTS, pictures=PICTURES, template=template)
    return parse_screen(format_screen(record))


def read(record: ScreenRecord) -> Screen:
    return screen_from_record(record, tags=TAGS, fonts=FONTS, pictures=PICTURES)


def properties(obj: Any) -> dict[int, Any]:
    """Return the value of each property that the file has for *obj*, by its ID."""
    (record,) = write(screen_of(obj)).objects
    result = {item.id: item.value for item in record.properties}
    assert len(result) == len(record.properties), "A property is there twice."
    return result


def full(cls: type, rows: Sequence[Row]) -> Any:
    """Return an object of *cls* with the field of each row set."""
    obj = cls("Object", RECT)
    for path, value, _ in rows:
        obj = set_path(obj, path, value)
    return obj


def _label_of(node: dict[str, Any]) -> str:
    return node["path"] + (" effect" if node.get("role") == "effect" else "")


def _leaves(obj: Any, prefix: str = "") -> Iterator[str]:
    for item in fields(obj):
        value = getattr(obj, item.name)
        if is_dataclass(value) and not isinstance(value, Font | Rect):
            yield from _leaves(value, f"{item.name}.")
        else:
            yield prefix + item.name


def check_fields_are_complete(cls: Any, rows: Sequence[Row]) -> None:
    """Check that *rows* has each field of *cls* one time.

    A field of `StyledObject` or of a group, such as a frame or `on.back_color`, has no row if the
    type does not have it. The dataclass refuses such a field. A setting that only a C-more Micro has needs no row.
    """
    settings = {prop.path for prop in vars(cls)["SETTINGS"] if prop.id not in cls.MICRO_ONLY}
    shared = {path for path, _, _ in COMMON} - settings
    leaves = {path for path in _leaves(cls("Object", RECT)) if "." not in path or path in settings}
    leaves -= NOT_SETTINGS | shared
    assert sorted(leaves) == sorted(path for path, _, _ in rows)


def check_field(
    cls: type, path: str, value: Any, label: str, bare: Mapping[str, Any] | None = None
) -> None:
    """Check that the field at *path* writes the property with *label* and no other.

    *bare* has arguments that unset the defaults of *cls*.
    """
    base = cls("Object", RECT, **(bare or {}))
    before = properties(base)
    changed = set_path(base, path, value)
    after = properties(changed)
    ids = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    assert len(ids) == 1
    rows = {row["id"]: row for row in TABLE["kinds"][cls.__name__]["settings"]}
    row = rows[ids.pop()]
    assert label in ([_label_of(node) for node in row["nodes"]] or row["names"])
    assert read(write(screen_of(changed))).objects == (changed,)


def check_settings(
    cls: Any, without_a_field: set[str], limits: Mapping[str, int] | None = None
) -> None:
    """Check the IDs, limits and choices of `SETTINGS`.

    *without_a_field* has the editor's names of the settings that *cls* has no field for. They
    survive in `extra`. A setting without a name has its ID, such as ``0x4719``. *limits* has the most
    characters of each text for which C-more accepts more than the editor.
    """
    rows = {row["id"]: row for row in TABLE["kinds"][cls.__name__]["settings"]}
    settings = [prop for prop in vars(cls)["SETTINGS"] if prop.id not in cls.MICRO_ONLY]
    ids = [prop.id for prop in settings]
    assert len(ids) == len(set(ids))
    left = [row for row in rows.values() if row["id"] not in ids]
    assert {(row["names"] or [f"{row['id']:#06x}"])[0] for row in left} == without_a_field
    for prop in settings:
        row = rows[prop.id]
        assert isinstance(prop.rule, Each) == row["array"], prop.path
        rule = prop.rule.rule if isinstance(prop.rule, Each) else prop.rule
        for node in row["nodes"]:
            if isinstance(rule, Text | LanguageText):
                limit = (limits or {}).get(prop.path, node.get("max_length", rule.limit))
                assert rule.limit == limit, prop.path
            if isinstance(rule, Int) and "max" in node:
                assert (rule.low, rule.high) == (node["min"], node["max"]), prop.path
            if isinstance(rule, Choice):
                values = TABLE["lists"][node["list"]] if "list" in node else node.get("values")
                if values:
                    assert rule.values == {int(key) for key in values}, prop.path


def choices(kind: str, label: str) -> dict[int, str]:
    """Return the text of each choice of the setting with *label*, by its number."""
    (found,) = [
        node["values"]
        for row in TABLE["kinds"][kind]["settings"]
        for node in row["nodes"]
        if node["path"] == label and "values" in node
    ]
    return {int(number): text for number, text in found.items()}


def check_round_trip(cls: Any, rows: Sequence[Row]) -> None:
    """Check that objects of *cls* read back as they were written, in each role of each theme."""
    plain = cls("Object", RECT)
    shown = replace(plain, label=Label(shown=True)) if hasattr(plain, "label") else plain
    objects = [plain, full(cls, rows)]
    objects += [
        theme.style(obj, role) for theme in THEMES for role in cls.ROLES for obj in (plain, shown)
    ]
    for obj in objects:
        screen = screen_of(obj)
        assert read(write(screen)) == screen
