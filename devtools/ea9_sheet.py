"""Check what pycmore believes about the settings of an EA9 object type in C-more 9.03.

    uv run python devtools/ea9_sheet.py SHEET.csv --out DIR [--dry-run] [--full]
    uv run python devtools/ea9_sheet.py --type TYPE [--type TYPE ...] --out DIR [--values N] [--gap N]
    uv run python devtools/ea9_sheet.py --type TYPE --rows > SHEET.csv

The script writes one `.eap9` project with many objects. Each object differs from the first one
of its type in one setting. A C-more on a hidden desktop converts the project, as `convert_ea9`
does. Then the script opens the converted project and says what became of each object. The type
needs no dataclass, because the names, IDs and kinds of the settings come from
`ea9_settings.json`.

SHEET.csv has these columns. Without a SHEET.csv, `--type` makes rows for each setting of a type.
`--rows` prints them, so that you can edit them.

- `type`: an EA9 type, such as `Switch`.
- `setting`: a name or an ID of the table, such as `OBJECTSTYLE` or `0x2674`. `WIDTH` and `HEIGHT`
  set the size of the object in pixels. They are 120 and 80 if no row sets them.
- `value`: `true` or `false`, a number or a text. A font is a text such as `Arial 24 bold`, or the
  number of a font of the base project. For a tag, pass a data type such as `Discrete`, or nothing.
  Each tag setting of each object gets a tag of its own. A setting with several values accepts
  JSON, such as `["Off", "On"]` or `{"3": "On"}`.
- `objects`: `all` if each object of the type has the value, or nothing if one object has it. You
  can leave out this column.

A row with a type and no setting adds the type without a change. The script adds two copies of the
first object. They show whether C-more draws equal objects equally. The second copy has another
Left and another Top, so the script knows which rows of the Property List depend on the position.

The script reads the converted project only through C-more's window and its tag table:

- The Property List has the name and the C-more type of each object. The script reads its rows,
  and the rectangle, from pictures.
- The table `Tag` has the number of uses of each tag, after OK in the Tag Name Database.
- The picture of a screen shows each object. The script compares the pixels of its cell with those
  of the first object. The last screen of the sheet is empty and shows what a cell looks like
  without an object.

For each object, the result is one of these:

- `lost`: C-more does not list the object.
- `picture changed`: The object looks different from the first one.
- `only the Property List changed`: The object looks the same, and C-more lists other values.
- `nothing visible changed`: C-more shows no effect of the setting. This is not a pass.
- `cannot tell`: The script does not know whether the setting caused what C-more shows. The line
  below the result says why. For example, there is paint at the edge of the object's cell, so the
  picture can show a part of another object. Pass a larger `--gap` then. With the default gap of
  40 pixels, an object can paint 10 pixels past its rectangle.

A line below the result also says if the rectangle differs from the sheet, if C-more made another
type of the object, or if C-more does not count one use of a tag. A rectangle and a tag say
nothing about the other settings. The row of a tag in the Property List has the name of the tag.
Each object has its own tags, so the script does not compare that row.

`--dry-run` writes `sheet.eap9`, lists the objects and starts no C-more. A sheet with tags needs
Windows. `--full` reads the whole Property List of every object. Without it, the script reads only
the first page of the list if the picture of the object changed.

DIR gets these files:

- `sheet.eap9` and `sheet.cmpv`: the project before and after the conversion.
- `screen1.png` and so on: each screen in C-more.
- `changes1.png` and so on: for each object, its name and the first 6 rows of the Property List that
  differ from those of the first object. The number at the end of the name is the number in the
  table. `changed_rows` in `result.json` has the number of each row that the script read and that
  differs, from 0.
- `properties/1.png` and so on: what the script read of the Property List of each object.
- `result.json`: the results, the versions and what the runner pressed. `scrolled_again` has an
  entry for each scroll that the script sent again because the Property List did not move.
- `record`: the windows of C-more if the run stopped, or if C-more showed one of the two windows
  below.

The exit code is 0 if the script compared every object. It is 1 in these cases:

- The run stopped.
- The result of an object is `cannot tell`.
- C-more showed "Conversion Results" or "Panel Resolution Difference". `convert_ea9` refuses such a
  project.

The exit code is 2 if the sheet is not valid or C-more is in use.

The run takes the runner's lock and keeps the rules of the runner in `AGENTS.md` and `devtools/AGENTS.md`. Besides what the
runner sends, it switches screens as `pycmore screenshot --all` does. It selects each object in the
Property List and scrolls that list with messages of the mouse wheel. Before each of these
messages, it checks that C-more shows only its main window. Edit Mode of the list stays off.
"""

from __future__ import annotations

import argparse
import csv
import io
import itertools
import json
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, cast

import cmore_desktop as cd
import cmore_runner as cr

from pycmore.ea9._container import Container, format_container
from pycmore.ea9._devices import plan_file
from pycmore.ea9._fonts import Font, add_fonts
from pycmore.ea9._records import (
    ObjectRecord,
    Property,
    Value,
    format_screen,
    parse_screen,
)
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import PANEL_HEIGHT, PANEL_WIDTH, _base, _build
from pycmore.live._cmore import Target, mark_changed, select_target, window_reasons
from pycmore.live._jet import JetDatabase, JetError
from pycmore.live._project import read_tag_rows
from pycmore.live._screens import Screen as ListedScreen
from pycmore.live._screens import ScreenTimes, _Camera, _ScreenList
from pycmore.live._screenshot import crop, png
from pycmore.live._session import CONVERSION_RESULTS, PANEL_RESOLUTION, RunnerError
from pycmore.live._win32 import Capture, NoAnswer, System, Win32System, WindowGone
from pycmore.tags import Tag, TagDataType

TABLE = Path(__file__).with_name("ea9_settings.json")
NAME = 0x61F6
WIDTH, HEIGHT = "WIDTH", "HEIGHT"
"""The names of the two settings of a sheet that are not in the table: the size of the object."""
SIZE = {WIDTH: 120, HEIGHT: 80}
GAP = 40  # The least pixels between two objects. A frame or a label can go past the rectangle.
SMALLEST_GAP = 20
EDGE = 5  # The pixels at each edge of a cell that must look as on an empty screen.
GRID = 20  # C-more draws a grid on each screen. Each cell starts at the same place of it.
LANGUAGES = 9  # A text that C-more can translate has one part for each language, with tabs.
MAX_OBJECTS = 1000
ADVANCED = "Misc/Advanced"  # The editor's path of the option EXTENSION.

T = TagDataType
# The data type of the tag that a setting gets, by the group of tags that the editor offers.
TAG_TYPES = {
    "BT_DISCRETE": T.DISCRETE,
    "BT_VISIBLE": T.DISCRETE,
    "BT_INT": T.SIGNED_INT_16,
    "BT_NUM": T.SIGNED_INT_16,
    "BT_SIGN_UNSIGN": T.SIGNED_INT_16,
    "BT_BCD16_UINT16": T.UNSIGNED_INT_16,
    "BT_BCD_UNSIGN": T.UNSIGNED_INT_16,
    "BT_STRING": T.ASCII_STRING,
}
_BITS = {"byte": 8, "int16": 16, "int32": 32}


class SheetError(ValueError):
    """Raised when a sheet is not valid. Each line of the message names one row."""


@dataclass(frozen=True)
class Row:
    """One row of a sheet. If `everywhere`, each object of the type has the value."""

    type_name: str
    setting: str
    value: str
    everywhere: bool = False


@dataclass(frozen=True)
class Setting:
    """A setting of an object type, as `ea9_settings.json` lists it."""

    name: str
    id: int
    kind: str
    array: bool
    nodes: tuple[dict[str, Any], ...] = field(compare=False)

    def find(self, value: str) -> bool:
        """Return whether a node of the setting has the *value*, such as "tag"."""
        return any(node.get("value") == value for node in self.nodes)

    @property
    def is_tag(self) -> bool:
        """Whether the value is a tag. The table has no node for some settings, such as
        INTERLOCKTAGID. The name says that such a setting has a tag."""
        named = "TAGID" in self.name or self.name.endswith("TAG")
        return self.find("tag") or (not self.nodes and self.kind == "int16" and named)


@dataclass(frozen=True)
class Item:
    """One object of a sheet. `setting` is "" for the first object of a type and for a copy."""

    number: int
    type_name: str
    name: str
    setting: str
    value: str
    screen: int
    rect: tuple[int, int, int, int]
    cell: tuple[int, int, int, int]
    tags: tuple[tuple[str, str], ...]
    record: ObjectRecord


@dataclass(frozen=True)
class Sheet:
    """The objects of a sheet, their tags and the fonts that they use."""

    items: tuple[Item, ...]
    tags: tuple[Tag, ...]
    fonts: dict[Font, int]
    screens: int

    @property
    def empty(self) -> int:
        """The number of the screen without objects, which comes after the others."""
        return self.screens + 1


def read_table(text: str) -> dict[str, dict[str, Setting]]:
    """Return the settings of each type of `ea9_settings.json`, by name and by ID as `0x2674`."""
    result: dict[str, dict[str, Setting]] = {}
    for kind, table in json.loads(text)["kinds"].items():
        settings = result[kind] = {}
        for row in table["settings"]:
            names = (*row["names"], f"{row['id']:#06x}")
            setting = Setting(names[0], row["id"], row["type"], row["array"], tuple(row["nodes"]))
            settings.update(dict.fromkeys(names, setting))
    return result


def parse_font(text: str) -> Font:
    """Return the font of a text such as "Arial 24" or "Arial 24 bold italic"."""
    words = text.split()
    styles = set()
    while words and words[-1].lower() in ("bold", "italic"):
        styles.add(words.pop().lower())
    if len(words) < 2 or not words[-1].isdigit():
        raise ValueError("Pass a font such as 'Arial 24 bold'.")
    return Font(" ".join(words[:-1]), int(words[-1]), "bold" in styles, "italic" in styles)


def parse_value(setting: Setting, value: object) -> Value | Font | TagDataType:
    """Return what the property of *setting* holds for *value* of a sheet.

    The result is a `Font` or the data type of a tag if the setting has a font or a tag. The file
    has a number for each of them.
    """
    text = str(value)
    if setting.is_tag:
        group = next((n["tag_group"] for n in setting.nodes if "tag_group" in n), "BT_DISCRETE")
        try:
            return TagDataType(text) if text else TAG_TYPES[group]
        except ValueError:
            raise ValueError(f"Pass a data type such as {T.DISCRETE}, or nothing.") from None
    if setting.find("font") and not text.isdigit():
        return parse_font(text)
    if setting.kind == "bool":
        if text.lower() not in ("true", "false"):
            raise ValueError("Pass true or false.")
        return text.lower() == "true"
    if setting.kind == "double":
        return float(text)
    if setting.kind == "string":
        translated = any(node.get("element") == "LanguageText" for node in setting.nodes)
        return "\t".join([text] * LANGUAGES) if translated and "\t" not in text else text
    bits = _BITS[setting.kind]
    number = int(text, 0)
    if not -(1 << bits - 1) <= number < 1 << bits:
        raise ValueError(f"The number does not fit in {bits} bits.")
    return number % (1 << bits)  # The file has a negative number as its two's complement.


def _parse_array(setting: Setting, value: str) -> dict[int, Value | Font | TagDataType]:
    try:
        entries = json.loads(value)
    except ValueError:
        entries = None
    if isinstance(entries, list):
        entries = dict(enumerate(entries))
    if not isinstance(entries, dict) or not entries:
        raise ValueError('The setting has several values. Pass JSON such as ["Off", "On"].')
    return {int(index): parse_value(setting, entry) for index, entry in entries.items()}


def _parse_size(value: str) -> int:
    size = int(value)
    if not 1 <= size <= PANEL_WIDTH:
        raise ValueError(f"Pass 1 to {PANEL_WIDTH}.")
    return size


def _places(columns: int, lines: int) -> Iterator[int]:
    """Yield the cell of each object of a type, first those of the first object and its copy.

    The copy is in another column and another line, if there are more than one. So the rows of
    the Property List that depend on the position differ between the two.
    """
    copy = min(1, lines - 1) * columns + min(1, columns - 1)
    yield 0
    if copy:
        yield copy
    yield from (place for place in itertools.count(1) if place != copy)


class _Builder:
    """Collects the tags, the fonts and the objects of a sheet."""

    def __init__(self, gap: int) -> None:
        self.gap = gap
        self.tags: list[Tag] = []
        self.fonts = add_fonts(_first_section(), [])[1]
        self.next_font = max(self.fonts.values(), default=-1) + 1
        self.items: list[Item] = []
        self.screens = 0

    def _stored(self, value: Any, tag_name: str, used: list[str]) -> Value:
        if isinstance(value, TagDataType):
            count = 10 if value == T.ASCII_STRING else 1
            self.tags.append(Tag(tag_name, value, data_count=count))
            used.append(tag_name)
            return len(self.tags)
        if isinstance(value, Font):
            if value not in self.fonts:
                self.fonts[value] = self.next_font
                self.next_font += 1
            return self.fonts[value]
        return value

    def _record(
        self, name: str, type_name: str, rect: tuple[int, int, int, int], values: dict[Setting, Any]
    ) -> tuple[ObjectRecord, tuple[tuple[str, str], ...]]:
        tags = []
        properties = [Property(NAME, name)]
        for setting, value in values.items():
            used: list[str] = []
            tag_name = f"{name} {setting.name}"
            if isinstance(value, dict):
                stored = tuple(
                    (index, self._stored(entry, f"{tag_name} {index}", used))
                    for index, entry in value.items()
                )
                properties.append(Property(setting.id, stored))
            else:
                properties.append(Property(setting.id, self._stored(value, tag_name, used)))
            tags += [(setting.name, tag) for tag in used]
        return ObjectRecord(type_name, rect, tuple(properties)), tuple(tags)

    def add_type(
        self,
        type_name: str,
        shared: dict[Setting | str, Any],
        changes: list[tuple[Setting | str, str, Any]],
    ) -> None:
        """Add the objects of *type_name*, which start on a new screen."""
        sizes: list[dict[Any, Any]] = [
            {**SIZE, **{k: v for k, v in shared.items() if isinstance(k, str)}, key: value}
            for key, _, value in [("", "", None), *changes]
        ]
        width, height = (
            -(-(max(size[side] for size in sizes) + self.gap) // GRID) * GRID for side in SIZE
        )
        columns, lines = PANEL_WIDTH // width, PANEL_HEIGHT // height
        if not columns or not lines:
            raise SheetError(
                f"{type_name}: with a gap of {self.gap}, {WIDTH} is at most "
                f"{PANEL_WIDTH - self.gap} and {HEIGHT} is at most {PANEL_HEIGHT - self.gap}."
            )
        # The two copies show whether two equal objects look equal in C-more.
        copy = ("", "", None)
        places = _places(columns, lines)
        for key, text, value in [copy, copy, *changes, copy]:
            page, cell = divmod(next(places), columns * lines)
            line, column = divmod(cell, columns)
            left, top = column * width, line * height
            values = {**shared, key: value} if key else shared
            size = {**SIZE, **{k: v for k, v in values.items() if isinstance(k, str)}}
            x, y = left + self.gap // 2, top + self.gap // 2
            rect = (x, y, x + size[WIDTH], y + size[HEIGHT])
            number = len(self.items) + 1
            name = object_name(number)
            settings = {k: v for k, v in values.items() if isinstance(k, Setting)}
            record, tags = self._record(name, type_name, rect, settings)
            self.items.append(
                Item(
                    number,
                    type_name,
                    name,
                    key.name if isinstance(key, Setting) else key,
                    text,
                    self.screens + page + 1,
                    rect,
                    # C-more draws no line of its grid at the left and top edge of the screen.
                    (left + 1, top + 1, left + width, top + height),
                    tags,
                    record,
                )
            )
        self.screens = max(item.screen for item in self.items)


def object_name(number: int) -> str:
    """Return the name of an object. `read_digits` needs the ten digits at its start."""
    return f"0123456789 {number}"


def screen_title(number: int) -> str:
    return f"Sheet {number}"


def _first_section() -> bytes:
    section = _base().sections[0]
    assert section is not None  # The base has it.
    return section


def build_sheet(
    rows: Iterable[Row], table: Mapping[str, Mapping[str, Setting]], gap: int = GAP
) -> Sheet:
    """Return the objects of the sheet *rows*, with at least *gap* pixels between two objects.

    Raise SheetError with a line for each row that is not valid.
    """
    shared: dict[str, dict[Setting | str, Any]] = {}
    changes: dict[str, list[tuple[Setting | str, str, Any]]] = {}
    problems = []
    seen = set()
    for number, row in enumerate(rows, 1):
        where = f"Row {number}, {row.type_name} {row.setting}"
        if row.type_name not in table:
            problems.append(f"{where}: ea9_settings.json has no type with that name.")
            continue
        base = shared.setdefault(row.type_name, {})
        others = changes.setdefault(row.type_name, [])
        if (key := (row.type_name, row.setting, row.value, row.everywhere)) in seen:
            problems.append(f"{where}: the sheet has this row twice.")
            continue
        seen.add(key)
        if not row.setting:
            continue  # A row with only a type makes the objects without a change.
        setting: Setting | str
        try:
            if row.setting in SIZE:
                setting, value = row.setting, _parse_size(row.value)
            else:
                found = table[row.type_name].get(row.setting)
                if found is None:
                    problems.append(f"{where}: the type has no setting with that name.")
                    continue
                if found.id == NAME:
                    problems.append(f"{where}: the script gives each object its name.")
                    continue
                setting = found
                value = (_parse_array if found.array else parse_value)(found, row.value)
        except (TypeError, ValueError) as error:
            problems.append(f"{where}: {row.value!r} is not valid. {error}")
            continue
        if row.everywhere:
            if setting in base:
                problems.append(f"{where}: the sheet sets it twice for all objects.")
            base[setting] = value
        else:
            others.append((setting, row.value, value))
    for type_name, base in shared.items():
        problems += [
            f"{type_name} {setting if isinstance(setting, str) else setting.name} {text}: "
            "all objects have this value, so the row changes nothing."
            for setting, text, value in changes[type_name]
            if setting in base and base[setting] == value and not isinstance(value, TagDataType)
        ]
    if not shared:
        problems.append("The sheet has no rows.")
    if problems:
        raise SheetError("\n".join(problems))
    builder = _Builder(gap)
    for type_name, base in shared.items():
        builder.add_type(type_name, base, changes[type_name])
    if len(builder.items) > MAX_OBJECTS:
        raise SheetError(f"The sheet has {len(builder.items)} objects. Pass at most {MAX_OBJECTS}.")
    return Sheet(tuple(builder.items), tuple(builder.tags), builder.fonts, builder.screens)


def format_sheet(sheet: Sheet) -> bytes:
    """Return the `.eap9` file of *sheet*. A sheet with tags needs Windows."""
    base = _base()
    numbers = sorted(sheet.fonts, key=lambda font: sheet.fonts[font])
    section, fonts = add_fonts(_first_section(), numbers)
    if fonts != sheet.fonts:
        raise AssertionError("The fonts of the project have other numbers than those of the sheet.")
    base = replace(base, sections=(section, *base.sections[1:]))
    blank = tuple(Screen(n, screen_title(n)) for n in range(1, sheet.empty + 1))
    built = _build(base, blank, plan_file({tag.tag_name: tag for tag in sheet.tags}, {}))
    screens = []
    for number, record in enumerate(built.screens, 1):
        objects = tuple(item.record for item in sheet.items if item.screen == number)
        screens.append(format_screen(replace(parse_screen(record), objects=objects)))
    return format_container(Container(built.sections, tuple(screens)))


# ---------------------------------------------------------------------------
# Rows from the table


def _spread(values: Sequence[int], most: int) -> list[int]:
    """Return at most *most* of *values*, with the same distance between them."""
    if len(values) <= most:
        return list(values)
    return [values[round(n * (len(values) - 1) / max(most - 1, 1))] for n in range(most)]


def _samples(setting: Setting, lists: Mapping[str, Mapping[str, str]], most: int) -> list[str]:
    """Return some values of *setting*, or nothing if the table does not say what it accepts."""
    if setting.kind == "bool":
        return ["true"]
    for node in setting.nodes:
        kind = node.get("value")
        if kind == "choice":
            return [str(v) for v in _spread(sorted(map(int, node["values"])), most)]
        if kind == "fill effect":
            return [str(v) for v in _spread(sorted(map(int, lists[node["list"]])), most)]
        if kind == "color" or kind == "number" and "max" in node:
            return [str(v) for v in _spread(range(int(node["min"]), int(node["max"]) + 1), most)]
        if kind == "number":
            return ["7"]
        if kind == "RGB color":
            return [str(0x3264C8)]
        if kind == "font":
            return ["Arial 24 bold"]
        if kind == "text":
            return ["Abc"]
    if setting.kind == "string" or any("value" in node for node in setting.nodes):
        return []
    return [str(v) for v in _spread([0, 1], most)]


def propose(type_name: str, text: str, most: int = 4) -> tuple[list[Row], list[str]]:
    """Return rows that try each setting of *type_name*, and the settings without a row.

    *text* is that of `ea9_settings.json`. A setting gets at most *most* values. Each tag has a
    row for all objects. So has each option that shows other settings below it in the editor,
    because those settings have an effect only with the option on. The option also gets a row
    that turns it off. The option Misc/Advanced counts as one of them, because C-more turns off
    the animations, the visibility option and the fill tag of a Rectangle when it is off.
    """
    table = read_table(text)
    if type_name not in table:
        raise SheetError(f"ea9_settings.json has no type {type_name!r}.")
    lists = json.loads(text)["lists"]
    settings = list(dict.fromkeys(table[type_name].values()))
    paths = [node["path"] for setting in settings for node in setting.nodes]
    shared, single, skipped = [], [], []
    for setting in settings:
        if setting.id == NAME:
            continue
        name = setting.name
        if setting.find("tag"):
            shared.append(Row(type_name, name, '[""]' if setting.array else "", True))
            continue
        if setting.is_tag:
            single.append(Row(type_name, name, '[""]' if setting.array else ""))
            continue
        is_option = setting.kind == "bool" and any(
            node.get("value") == "on/off"
            and (node["path"] == ADVANCED or path.startswith(f"{node['path']}/"))
            for node in setting.nodes
            for path in paths
        )
        if is_option:
            shared.append(Row(type_name, name, "[true]" if setting.array else "true", True))
            single.append(Row(type_name, name, "[false]" if setting.array else "false"))
            continue
        values = _samples(setting, lists, most)
        if not values:
            skipped.append(name)
        single += [
            Row(type_name, name, json.dumps([value]) if setting.array else value)
            for value in values
        ]
    single += [Row(type_name, WIDTH, "137"), Row(type_name, HEIGHT, "97")]
    return [*shared, *single], skipped


COLUMNS = ["type", "setting", "value", "objects"]


def read_rows(text: str) -> list[Row]:
    """Return the rows of a CSV file with the columns type, setting, value and objects."""
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if reader.fieldnames not in (COLUMNS, COLUMNS[:3]):
        raise SheetError(f"The first line of the CSV file must be {','.join(COLUMNS)}.")
    rows = []
    for number, line in enumerate(reader, 1):
        objects = line.get("objects") or ""
        if None in line or None in (line["setting"], line["value"]) or objects not in ("", "all"):
            raise SheetError(f"Row {number}: pass a type, a setting, a value, and all or nothing.")
        rows.append(Row(line["type"], line["setting"], line["value"], objects == "all"))
    return rows


def format_rows(rows: Iterable[Row]) -> str:
    """Return the CSV file that `read_rows` reads."""
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in rows:
        everywhere = "all" if row.everywhere else ""
        writer.writerow([row.type_name, row.setting, row.value, everywhere])
    return out.getvalue()


# ---------------------------------------------------------------------------
# Pictures of the Property List

# C-more paints the values of the Property List, and neither MSAA nor UI Automation reads them. So
# the script reads the numbers from a picture. The name of each object starts with the ten
# digits. Its row in the same picture shows how C-more paints each digit. These sizes are those of
# C-more 9.03 at a display scale of 100%.
ROW = 19  # The pixels of a row.
HEAD = 4  # The rows at the top that do not scroll.
NAME_ROW = 1
RECT_ROWS = (5, 6, 7, 8)  # Left, Top, Width and Height.
VALUE_LEFT = 107  # Where the first character of a value starts.
LABEL_RIGHT = 100  # Where the names of the properties end.
DIGIT, SPACE = 6, 3  # The width of a digit and of a space.
SCROLL_BAR = 10  # The pixels at the right that show the scroll bar.
BAR_END = 17  # The pixels between the mark in the scroll bar and the end of the list's picture.
WHEEL_ROWS = 3  # The rows that a step of the mouse wheel scrolls.
OVERLAP = 3  # The least rows that two pages have in common.
MAX_PAGES = 25
MAX_STRIPS = 6  # The most changed rows of one object in the picture of the changes.

Glyph = tuple[bytes, ...]


def _part(capture: Capture, left: int, top: int, right: int, bottom: int) -> Glyph:
    """Return the lines of a part of *capture*. A part outside of it is empty."""
    stride = capture.width * 4
    lines = range(top, min(bottom, capture.height))
    return tuple(capture.bgra[y * stride + left * 4 : y * stride + right * 4] for y in lines)


def _glyph(capture: Capture, row: int, left: int) -> Glyph:
    # The first and the last column of a digit have pixels of the digit next to it.
    top = row * ROW
    return _part(capture, left + 1, top + 2, left + DIGIT - 1, top + ROW - 1)


def _is_blank(glyph: Glyph) -> bool:
    return len({line[n : n + 4] for line in glyph for n in range(0, len(line), 4)}) <= 1


def read_digits(capture: Capture) -> dict[Glyph, str]:
    """Return the picture of each digit in the name of the object that *capture* shows.

    Return an empty dict if the ten pictures are not ten different ones.
    """
    found = {_glyph(capture, NAME_ROW, VALUE_LEFT + n * DIGIT): str(n) for n in range(10)}
    return found if len(found) == 10 and not any(map(_is_blank, found)) else {}


def read_number(
    capture: Capture, row: int, digits: Mapping[Glyph, str], left: int = VALUE_LEFT
) -> int | None:
    """Return the number in *row*, or None if it has something other than digits."""
    text = ""
    while left + DIGIT <= capture.width - SCROLL_BAR:
        glyph = _glyph(capture, row, left)
        if _is_blank(glyph):
            break
        if glyph not in digits:
            return None
        text += digits[glyph]
        left += DIGIT
    return int(text) if text else None


def read_object_number(capture: Capture) -> int | None:
    """Return the number at the end of the name of the object that *capture* shows."""
    left = VALUE_LEFT + 10 * DIGIT + SPACE
    return read_number(capture, NAME_ROW, read_digits(capture), left)


def read_rect(capture: Capture) -> tuple[int, int, int, int] | None:
    """Return (left, top, right, bottom) of the object that *capture* shows, or None."""
    digits = read_digits(capture)
    values = [read_number(capture, row, digits) for row in RECT_ROWS]
    left, top, width, height = values
    if left is None or top is None or width is None or height is None:
        return None
    return left, top, left + width, top + height


def read_bar(capture: Capture) -> tuple[int, int] | None:
    """Return the first and the last line of the mark in the scroll bar.

    Return None if there is no mark. Then *capture* shows the whole list, and C-more can paint
    its rows up to the right edge.
    """
    lines = _part(capture, capture.width - SCROLL_BAR, 0, capture.width, capture.height)

    def is_marked(line: bytes) -> bool:
        # The mark is two pixels wide, with empty pixels on both sides.
        pixels = [line[n : n + 4] for n in range(0, len(line), 4)]
        empty = pixels.pop(0)
        return empty not in pixels[:2] and set(pixels[2:]) == {empty}

    marked = [y for y, line in enumerate(lines) if is_marked(line)]
    if not marked or len(marked) != marked[-1] - marked[0] + 1:
        return None
    return marked[0], marked[-1]


def is_top(capture: Capture) -> bool:
    """Return whether *capture* shows the first rows of the Property List."""
    bar = read_bar(capture)
    return bar is None or bar[0] == BAR_END


def is_end(capture: Capture, tolerance: int = 0) -> bool:
    """Return whether *capture* shows the last rows of the Property List."""
    bar = read_bar(capture)
    return bar is None or bar[1] >= capture.height - 1 - BAR_END - tolerance


def _rows(page: Capture) -> list[Glyph]:
    """Return the picture of each row of *page*, without a row that is cut off at the bottom."""
    width = page.width - SCROLL_BAR
    return [_part(page, 0, row * ROW, width, (row + 1) * ROW) for row in range(page.height // ROW)]


def join_pages(pages: Sequence[Capture]) -> list[Glyph]:
    """Return the picture of each row of the Property List that *pages* show, from the top.

    Raise RunnerError if a page does not start with rows of the page before it. Then nobody knows
    how many rows are between the two.
    """

    def middle(rows: Iterable[Glyph]) -> list[Glyph]:
        # C-more draws a line above the first row that scrolls.
        return [row[3:-1] for row in rows]

    result = _rows(pages[0])
    last = result[HEAD:]
    for page in pages[1:]:
        rows = _rows(page)[HEAD:]
        old, new = middle(last), middle(rows)
        for moved in range(1, len(rows) - OVERLAP + 1):
            if old[moved:] == new[: len(rows) - moved]:
                break
        else:
            raise RunnerError(
                "The script cannot read every row of the Property List, because two pages have "
                f"fewer than {OVERLAP} rows in common. Set Windows to scroll 3 lines for each "
                "step of the mouse wheel."
            )
        result += rows[len(rows) - moved :]
        last = rows
    return result


def is_painted(canvas: Capture, empty: Capture, cell: tuple[int, int, int, int]) -> bool:
    """Return whether an edge of *cell* differs between *canvas* and the *empty* screen."""
    left, top, right, bottom = cell
    edges = (
        (left, top, right, top + EDGE),
        (left, bottom - EDGE, right, bottom),
        (left, top, left + EDGE, bottom),
        (right - EDGE, top, right, bottom),
    )
    return any(_part(canvas, *edge) != _part(empty, *edge) for edge in edges)


def changed_rows(
    first: Sequence[Glyph], other: Sequence[Glyph], ignored: Collection[int] = ()
) -> list[int]:
    """Return the number of each row of *other* that differs from the one of *first*."""
    return [
        number
        for number, row in enumerate(other)
        if number not in ignored and (number >= len(first) or first[number] != row)
    ]


# ---------------------------------------------------------------------------
# What C-more made of the sheet


@dataclass
class Seen:
    """What C-more shows of one object.

    `listed` is the C-more type in the Property List, or None if the object is not there.
    `pages` has the pictures of the Property List from the top, and `full` says whether they go
    down to the end. `picture` has the pixels of the object's cell of the screen. `painted` says
    whether there is paint at an edge of the cell.
    """

    listed: str | None = None
    picture: Glyph = ()
    pages: list[Capture] = field(default_factory=list)
    full: bool = False
    painted: bool = False


@dataclass(frozen=True)
class Result:
    """What the run says about one object of a sheet.

    `drawn` and `properties` say whether the picture on the screen and the Property List differ
    from those of the first object of the type. `properties` is None if the script read only the
    top of the list and found nothing there. `rows` has the numbers of the rows that differ.
    `uses` has how often C-more counts each tag. `usual_type` is the C-more type of the first
    object. `doubt` says why the script cannot tell what the setting did, or is "".
    """

    item: Item
    cmore_type: str | None
    rect: tuple[int, int, int, int] | None
    uses: dict[str, int]
    drawn: bool | None
    properties: bool | None
    rows: tuple[int, ...] = ()
    usual_type: str | None = None
    doubt: str = ""

    @property
    def finding(self) -> str:
        if self.cmore_type is None:
            return "lost"
        if self.doubt:
            return "cannot tell"
        if self.drawn:
            return "picture changed"
        if self.properties:
            return "only the Property List changed"
        return "nothing visible changed"

    @property
    def problems(self) -> list[str]:
        """What C-more made differently: the type, the rectangle and each tag that is not used."""
        if self.cmore_type is None:
            return ["C-more does not list the object"]
        problems = []
        if self.usual_type not in (None, self.cmore_type):
            problems.append(f"C-more made it a {self.cmore_type}, not a {self.usual_type}")
        if self.rect is None:
            problems.append("the script cannot read the rectangle")
        elif self.rect != self.item.rect:
            shown, wanted = size_text(self.rect), size_text(self.item.rect)
            problems.append(f"the rectangle is {shown}, not {wanted}")
        for setting, tag in self.item.tags:
            if self.uses.get(tag, 0) != 1:
                problems.append(f"{setting}: C-more counts {self.uses.get(tag, 0)} uses of its tag")
        return problems


def size_text(rect: tuple[int, int, int, int]) -> str:
    left, top, right, bottom = rect
    return f"{right - left}x{bottom - top} at {left},{top}"


def _copies(items: Iterable[Item]) -> dict[str, list[Item]]:
    """Return the objects of each type that no row changes. The first one is the reference."""
    result: dict[str, list[Item]] = {}
    for item in items:
        if not item.setting:
            result.setdefault(item.type_name, []).append(item)
    return result


PAINTED = "there is paint at the edge of its cell, so the picture can show a part of another object"
COPIES_PAINTED = (
    "there is paint at the edge of the cells of the first object's copies, so the script has no "
    "picture to compare with"
)
COPIES_UNEQUAL = "the copies of the first object do not look equal"


def _read_rects(
    items: Iterable[Item], seen: Mapping[int, Seen]
) -> dict[int, tuple[int, int, int, int] | None]:
    """Return the rectangle that C-more shows for each object, or None if nobody can read it.

    The rows of the rectangle have the same names for each object. An object whose four numbers
    are those of the sheet shows what these names look like. Other numbers count only if they
    have the same names next to them.
    """

    def names(page: Capture) -> tuple[Glyph, ...]:
        return tuple(_part(page, 0, r * ROW, LABEL_RIGHT, (r + 1) * ROW) for r in RECT_ROWS)

    tops = {item.number: seen[item.number].pages[:1] for item in items}
    read = {number: read_rect(pages[0]) if pages else None for number, pages in tops.items()}
    known = {names(tops[i.number][0]) for i in items if read[i.number] == i.rect}
    return {
        i.number: read[i.number]
        if read[i.number] == i.rect or (tops[i.number] and names(tops[i.number][0]) in known)
        else None
        for i in items
    }


def _doubts(
    items: Sequence[Item],
    seen: Mapping[int, Seen],
    rects: Mapping[int, tuple[int, int, int, int] | None],
) -> dict[int, str]:
    """Return why the picture of an object can show something of another one, by its number."""
    doubts = {}
    for item in items:
        if seen[item.number].painted:
            doubts[item.number] = PAINTED
    for item in items:
        rect = rects[item.number]
        if rect is None or rect == item.rect:
            continue
        for other in items:
            left, top, right, bottom = other.cell
            if (
                other is not item
                and other.screen == item.screen
                and rect[0] < right
                and left < rect[2]
                and rect[1] < bottom
                and top < rect[3]
            ):
                doubts.setdefault(other.number, f"C-more put object {item.number} into its cell")
    return doubts


def judge(
    items: Sequence[Item], seen: Mapping[int, Seen], uses: Mapping[str, int]
) -> tuple[list[Result], list[str]]:
    """Return the result of each object, and the types whose copies do not look the same.

    A row of the Property List that differs between the copies, such as the name or the
    position, says nothing about a setting. So the comparison leaves it out.
    """
    rects = _read_rects(items, seen)
    doubts = _doubts(items, seen, rects)
    lists = {n: join_pages(shown.pages) if shown.pages else [] for n, shown in seen.items()}
    references: dict[str, int] = {}
    ignored: dict[str, set[int]] = {}
    unequal: dict[str, str] = {}
    for type_name, copies in _copies(items).items():
        numbers = [item.number for item in copies]
        # A copy whose picture can show another object is no reference for a picture.
        clean = [n for n in numbers if n not in doubts]
        first = references[type_name] = (clean or numbers)[0]
        ignored[type_name] = {row for n in numbers for row in changed_rows(lists[first], lists[n])}
        if (
            any(seen[n].picture != seen[first].picture for n in clean)
            or len({(seen[n].listed, len(lists[n])) for n in numbers}) != 1
            or not all(seen[n].full for n in numbers)
        ):
            unequal[type_name] = COPIES_UNEQUAL
        elif len(clean) < 2:
            painted = any(seen[n].painted for n in numbers)
            unequal[type_name] = COPIES_PAINTED if painted else COPIES_UNEQUAL
    results = []
    for item in items:
        first, number = references[item.type_name], item.number
        reference, shown = seen[first], seen[number]
        rows = changed_rows(lists[first], lists[number], ignored[item.type_name])
        found = shown.listed is not None
        shorter = shown.full and len(lists[number]) < len(lists[first])
        doubt = doubts.get(number) or unequal.get(item.type_name, "")
        results.append(
            Result(
                item,
                shown.listed,
                rects[number],
                {tag: uses.get(tag, 0) for _, tag in item.tags},
                shown.picture != reference.picture if found and not doubt else None,
                (True if rows or shorter else False if shown.full else None) if found else None,
                tuple(rows),
                reference.listed,
                doubt,
            )
        )
    return results, list(unequal)


CHANGED = {
    CONVERSION_RESULTS.name: 'C-more showed "Conversion Results", a list of objects that it '
    "changed or left out.",
    PANEL_RESOLUTION.name: 'C-more showed "Panel Resolution Difference" and changed the panel.',
}
"""What it means that the runner answered a window that `convert_ea9` does not answer."""


def find_warnings(results: Iterable[Result], answered: Iterable[Mapping[str, Any]]) -> list[str]:
    """Return each reason why a run that did not stop is not a full answer.

    *answered* lists the windows that the session answered.
    """
    prompts = dict.fromkeys(entry.get("prompt") for entry in answered)
    warnings = [
        f"{text} `convert_ea9` refuses this project. The windows are in the folder record."
        for name, text in CHANGED.items()
        if name in prompts
    ]
    doubts = {str(r.item.number): r.doubt for r in results if r.finding == "cannot tell"}
    if doubts:
        warnings.append(
            f"The script cannot tell the effect for these objects: {', '.join(doubts)}."
        )
    if {PAINTED, COPIES_PAINTED} & set(doubts.values()):
        warnings.append("Pass a larger --gap, so that no object paints at the edge of its cell.")
    return warnings


def format_results(
    results: Sequence[Result], unequal: Collection[str], warnings: Iterable[str] = ()
) -> str:
    """Return the table that the script prints."""
    lines = []
    by_type: dict[str, list[Result]] = {}
    for result in results:
        by_type.setdefault(result.item.type_name, []).append(result)
    for type_name, group in by_type.items():
        kept = Counter(r.cmore_type for r in group if r.cmore_type is not None)
        became = ", ".join(f"{count} {kind}" for kind, count in kept.items()) or "nothing"
        exact = sum(not r.problems for r in group)
        lines += [
            f"{type_name}: {len(group)} objects became {became}. {exact} have the rectangle and "
            "the tags of the sheet."
        ]
        if type_name in unequal:
            lines.append(
                "  Objects that are equal in the sheet do not look equal in C-more, or fewer than "
                "two of them can be compared. So the script cannot tell the effect of a setting."
            )
        lines.append(f"  {'no.':>4}  {'setting':22}{'value':22}result")
        for r in group:
            value = r.item.value if len(r.item.value) <= 20 else r.item.value[:17] + "..."
            equal = not r.item.setting and r.finding == "nothing visible changed"
            result = "equal" if equal else r.finding
            lines.append(f"  {r.item.number:4}  {r.item.setting or '-':22}{value:22}{result}")
            if r.finding == "cannot tell":
                listed = {True: "changed", False: "did not change", None: "is not read"}
                lines.append(f"{'':8}{r.doubt}. The Property List {listed[r.properties]}.")
            lines += [f"{'':8}{problem}" for problem in r.problems]
        lines.append("")
    counts = Counter(r.finding for r in results if r.item.setting)
    lines.append("Settings: " + ", ".join(f"{n} {what}" for what, n in counts.items()) + ".")
    lines += warnings
    return "\n".join(lines)


def result_json(result: Result) -> dict[str, Any]:
    item = result.item
    return {
        "number": item.number,
        "type": item.type_name,
        "setting": item.setting,
        "value": item.value,
        "name": item.name,
        "screen": item.screen,
        "rect": item.rect,
        "cmore_type": result.cmore_type,
        "cmore_rect": result.rect,
        "tag_uses": result.uses,
        "drawn": result.drawn,
        "properties": result.properties,
        "changed_rows": result.rows,
        "finding": result.finding,
        "doubt": result.doubt,
        "problems": result.problems,
    }


def strips(results: Sequence[Result], seen: Mapping[int, Seen]) -> list[Capture]:
    """Return pictures of the Property List rows that differ from the first object's.

    Each object with such a row has the row of its name first, and then at most MAX_STRIPS rows. A
    picture has at most 60 rows.
    """
    pictures: list[list[Glyph]] = [[]]
    for result in results:
        pages = seen[result.item.number].pages
        if not result.rows or not result.item.setting:
            continue
        rows = join_pages(pages)
        found = [rows[NAME_ROW], *(rows[number] for number in result.rows[:MAX_STRIPS])]
        if len(pictures[-1]) + len(found) > 60:
            pictures.append([])
        pictures[-1] += found
    return [
        Capture(len(rows[0][0]) // 4, sum(map(len, rows)), b"".join(b"".join(row) for row in rows))
        for rows in pictures
        if rows
    ]


def stack(pages: Sequence[Capture]) -> Capture:
    """Return one picture with *pages* below each other."""
    height = sum(page.height for page in pages)
    return Capture(pages[0].width, height, b"".join(page.bgra for page in pages))


# ---------------------------------------------------------------------------
# The run in C-more

WM_MOUSEWHEEL = 0x020A
WHEEL_DELTA = 120
PATIENCE = 60  # The seconds that C-more may take to show something.
GRACE = 10  # The seconds that a window may stay up that the script does not expect.
# C-more sometimes answers a scroll and does not move the list. The cause is unknown. After this
# many seconds without a change, the script sends the scroll again.
SCROLL_AGAIN = 5


class SheetDesktop(cd.Win32Desktop):
    """The runner's desktop, which can also scroll the Property List."""

    @cd._on_desktop_thread
    def scroll(self, hwnd: int, notches: int) -> bool:
        """Send *hwnd* the message of a mouse wheel, down if *notches* is more than 0.

        Return whether the window answered. The message goes only to a window of a process that
        this desktop started.
        """
        self._check_owner(hwnd, RunnerError, "scroll")
        left, top, right, bottom = self._window_rect(hwnd)
        point = ((top + bottom) // 2 & 0xFFFF) << 16 | (left + right) // 2 & 0xFFFF
        delta = (-WHEEL_DELTA * notches & 0xFFFF) << 16
        return self._send(hwnd, WM_MOUSEWHEEL, delta, point) is not None

    @cd._on_desktop_thread
    def call(self, work: Callable[[], Any]) -> Any:
        """Run *work* on the thread of this desktop, and return its result.

        If *work* takes too long, this desktop ends its C-more and raises DesktopError.
        """
        return work()


class _Session(cr.Session):
    """A session that also dumps each window that `convert_ea9` refuses, before it answers."""

    def answer(self, step: str, window: cd.Window, prompt: Any) -> None:
        if prompt.name in CHANGED:
            self.dump(prompt.name.lower().replace(" ", "_"))
        super().answer(step, window, prompt)


class _SessionSystem(Win32System):
    """A `Win32System` that finds the working folder of the session's C-more."""

    def __init__(self, temp: Path) -> None:
        super().__init__()
        self._temp = temp

    def temp_root(self) -> Path:
        return self._temp


class _OnDesktop:
    """Runs each method of *system* on the thread of *desktop*.

    `pycmore.live` looks for windows on the desktop of the thread that calls it. Some of its
    calls, such as PrintWindow, have no time limit of their own, and `SheetDesktop.call` has one.
    """

    def __init__(self, desktop: SheetDesktop, system: System) -> None:
        self._desktop = desktop
        self._system = system

    def __getattr__(self, name: str) -> Callable[..., Any]:
        method = getattr(self._system, name)
        return lambda *args, **options: self._desktop.call(partial(method, *args, **options))


class _Reader:
    """Reads the objects of the project that is open in *target*."""

    def __init__(self, desktop: SheetDesktop, system: System, target: Target, out: Path) -> None:
        self.desktop = desktop
        self.system = system
        self.target = target
        self.out = out
        self.grid = 0
        self.number = 0  # The object that the script selected last.
        self.scrolled_again: list[dict[str, int]] = []

    def _check(self) -> None:
        """Raise RunnerError if C-more shows a window besides its main window for GRACE seconds,
        or if its main window is disabled for as long."""
        end = time.monotonic() + GRACE
        while reasons := window_reasons(self.system, self.target, tooltips=False):
            if time.monotonic() >= end:
                raise RunnerError(f"The script stopped. {' '.join(reasons)}")
            time.sleep(0.1)

    def _wait(self, find: Callable[[], Any], problem: str) -> Any:
        end = time.monotonic() + PATIENCE
        while True:
            self._check()
            if (found := find()) is not None:
                return found
            if time.monotonic() >= end:
                raise RunnerError(problem)
            time.sleep(0.1)

    def _property_list(self, title: str) -> tuple[int, list[str]] | None:
        """Return the box with the objects of the screen *title*, and its items."""
        controls = self.desktop.controls(self.target.main.hwnd)
        for box in controls:
            if not box.visible or not cd.is_class(box.cls, "combobox"):
                continue
            items, _ = self.desktop.combo_box(box.hwnd) or ([], 0)
            if not items or items[0] != f"{title}|Screen":
                continue
            # The grid is the one visible window in the one other visible window of the form.
            forms = {c.hwnd for c in controls if c.parent == box.parent and c.visible}
            grids = [c.hwnd for c in controls if c.parent in forms - {box.hwnd} and c.visible]
            if len(grids) == 1:
                self.grid = grids[0]
                return box.hwnd, items[1:]
        return None

    def _page(self) -> Capture | None:
        """Return the picture of the Property List, or None if there is none yet."""
        try:
            return self.system.capture(self.grid)
        except (NoAnswer, WindowGone):
            return None

    def _select(self, box: int, entry: str, number: int) -> Capture:
        """Select *entry* and return the Property List once it shows the object *number*."""
        self._check()
        self.desktop.select(box, entry)
        self.number = number

        def shown() -> Capture | None:
            page = self._page()
            if page is None or read_object_number(page) != number or not is_top(page):
                return None
            return page

        return self._wait(shown, f"The Property List does not show the top of object {number}.")

    def _scroll(self, notches: int) -> None:
        self._check()
        if not self.desktop.scroll(self.grid, notches):
            raise RunnerError("The Property List did not answer.")

    def _scroll_until(
        self, notches: int, find: Callable[[Capture], Capture | None], problem: str
    ) -> Capture:
        """Scroll, and wait until *find* returns a picture of the Property List.

        After each SCROLL_AGAIN seconds without one, scroll again and add an entry to
        `scrolled_again`. After PATIENCE seconds, raise RunnerError with *problem*.
        """
        self._scroll(notches)
        due = time.monotonic() + SCROLL_AGAIN

        def found() -> Capture | None:
            nonlocal due
            page = self._page()
            if page is None:
                return None
            wanted = find(page)
            if wanted is None and time.monotonic() >= due:
                self.scrolled_again.append({"object": self.number, "notches": notches})
                self._scroll(notches)
                due = time.monotonic() + SCROLL_AGAIN
            return wanted

        return self._wait(found, problem)

    def _more_pages(self, first: Capture) -> list[Capture]:
        """Return the pictures below *first*, and scroll back to the top.

        Raise RunnerError if the pictures do not show every row.
        """
        pages = [first]
        # Two pages must have rows in common, or `join_pages` stops the run.
        notches = max((first.height // ROW - HEAD - OVERLAP) // WHEEL_ROWS, 1)

        def after(last: Capture, page: Capture) -> Capture | None:
            # The end of the mark can be some pixels off. Then the last page does not scroll.
            return page if page != last or is_end(page, 2) else None

        def back(page: Capture) -> Capture | None:
            return page if is_top(page) else None

        while not is_end(pages[-1]):
            if len(pages) == MAX_PAGES:
                raise RunnerError(f"The Property List has more than {MAX_PAGES} pages.")
            page = self._scroll_until(
                notches, partial(after, pages[-1]), "The Property List did not scroll."
            )
            if page == pages[-1]:
                break
            pages.append(page)
        join_pages(pages)
        if len(pages) > 1:
            self._scroll_until(
                -notches * MAX_PAGES, back, "The Property List did not scroll back to the top."
            )
        return pages[1:]

    def _show(self, camera: _Camera, screen: ListedScreen, listed: _ScreenList) -> Capture:
        """Switch to *screen* and return its picture."""
        self._check()
        camera.show(screen, listed)
        canvas = camera.picture(screen).capture
        if canvas.width < PANEL_WIDTH or canvas.height < PANEL_HEIGHT:
            raise RunnerError("C-more does not show the whole screen.")
        return canvas

    def _close(self, camera: _Camera, screen: ListedScreen) -> None:
        self._check()
        if screen in camera.opened:
            camera.close(screen)

    def read(self, sheet: Sheet, full: bool) -> dict[int, Seen]:
        """Return what C-more shows of each object, and save a picture of each screen."""
        camera = _Camera(self.system, self.target, ScreenTimes(), time.monotonic, time.sleep)
        listed = camera.screen_list()
        if listed is None:
            raise RunnerError("C-more does not show the Screen List.")
        wanted = [ListedScreen(n, screen_title(n)) for n in range(1, sheet.empty + 1)]
        if set(listed.index) != set(wanted):
            raise RunnerError("The Screen List does not have the screens of the sheet.")
        seen: dict[int, Seen] = {}
        firsts = {name: items[0].number for name, items in _copies(sheet.items).items()}
        empty = self._show(camera, wanted[-1], listed)
        self._close(camera, wanted[-1])
        for screen in wanted[:-1]:
            canvas = self._show(camera, screen, listed)
            path = self.out / f"screen{screen.number}.png"
            path.write_bytes(png(crop(canvas, PANEL_WIDTH, PANEL_HEIGHT)))
            box, entries = self._wait(
                partial(self._property_list, screen.name),
                f"The Property List does not show the objects of screen {screen.number}.",
            )
            names = {entry.rpartition("|")[0]: entry for entry in entries}
            for item in sheet.items:
                if item.screen != screen.number:
                    continue
                shown = seen[item.number] = Seen()
                shown.picture = _part(canvas, *item.cell)
                shown.painted = is_painted(canvas, empty, item.cell)
                if (entry := names.get(item.name)) is None:
                    continue
                shown.listed = entry.rpartition("|")[2]
                shown.pages.append(self._select(box, entry, item.number))
                # The rest of the Property List takes time. The script needs it unless the
                # picture shows a change that no other object can cause.
                first = seen[firsts[item.type_name]]
                differs = shown.picture != first.picture and not (shown.painted or first.painted)
                if full or not item.setting or not differs:
                    shown.pages += self._more_pages(shown.pages[0])
                    shown.full = True
            self._close(camera, screen)
        return seen


def _dump(session: _Session, error: Exception) -> None:
    """Write the windows of C-more to the folder `record`, unless the session did for *error*."""
    if getattr(error, "dump", None) is not None:
        return
    try:
        path = session.dump("stopped")
    except Exception as exc:  # The dump is a help. The error is what matters.
        error.add_note(f"The script could not dump the windows: {exc}")
    else:
        name = path.relative_to(session.out).as_posix()
        error.add_note(f"The windows are in {name} in --out.")


def run_sheet(
    sheet: Sheet, out: Path, *, full: bool = False, lock_path: Path | None = None
) -> dict[str, Any]:
    """Convert *sheet* in a hidden C-more 9.03 and return what `result.json` holds.

    *out* is an empty folder. The function writes `sheet.eap9`, `sheet.cmpv`, a picture of each
    screen and `result.json` there. If no slot of the lock is free, it raises
    LockHeldError and writes nothing, so that you can pass the same folder again.
    """
    owner = f"ea9_sheet {len(sheet.items)} objects"
    with cd.CmoreLock(lock_path or cd.default_lock_path(), owner) as lock:
        return _run_sheet(sheet, out, full, lock)


def _convert(
    session: _Session,
    desktop: SheetDesktop,
    sheet: Sheet,
    full: bool,
    scrolled_again: list[dict[str, int]],
) -> tuple[dict[int, Seen], dict[str, int]]:
    """Convert the `sheet.eap9` of *session*, and return what C-more shows of each object and how
    often it counts each tag.

    Add an entry to *scrolled_again* for each scroll that the script sent again. The caller has
    them also if the run stops.
    """
    source, saved = session.out / "sheet.eap9", session.out / "sheet.cmpv"
    session.start()
    session.open(source)
    session.save_as(saved)
    session.close()
    # From here on, C-more shows what the converted file has.
    session.open(saved)
    assert desktop.temp_folder is not None
    system = cast(System, _OnDesktop(desktop, _SessionSystem(desktop.temp_folder)))
    target = select_target(system, pid=session.pid)
    # OK in the Tag Name Database makes C-more count the uses of each tag.
    mark_changed(system, target)
    rows = read_tag_rows(JetDatabase(target.database)).values()
    uses = {row.tag.tag_name: row.ref for row in rows if row.tag is not None}
    reader = _Reader(desktop, system, target, session.out)
    reader.scrolled_again = scrolled_again
    seen = reader.read(sheet, full)
    session.close()
    return seen, uses


def _run_sheet(sheet: Sheet, out: Path, full: bool, lock: cd.CmoreLock) -> dict[str, Any]:
    source = out / "sheet.eap9"
    started, since = time.monotonic(), datetime.now(UTC)
    result: dict[str, Any] = {
        "status": "failed",
        "error": None,
        "crashes": [],
        "git": cr.git_state(),
        "ea_pgm": None,
        "other_ea_pgm": None,
        "scrolled_again": [],
        "objects": [],
    }
    session: _Session | None = None
    desktops: list[cd.Desktop] = []
    source.write_bytes(format_sheet(sheet))
    result["sheet"] = {"sha256": cr.sha256(source), "screens": sheet.screens}
    try:
        with cd.cmore_session(
            lock.line,
            held=lock,
            desktop_factory=cr.recording_factory(SheetDesktop, desktops),
        ) as (desktop, pid):
            assert isinstance(desktop, SheetDesktop)
            version = desktop.file_version(cd.CM5.exe)
            result["ea_pgm"] = ".".join(map(str, version)) if version else None
            session = _Session(desktop, pid, out)
            try:
                seen, uses = _convert(session, desktop, sheet, full, result["scrolled_again"])
            except Exception as exc:
                # C-more ends with the block, so this is the last time to see its windows.
                _dump(session, exc)
                raise
        results, unequal = judge(sheet.items, seen, uses)
        (out / "properties").mkdir()
        for number, shown in seen.items():
            if shown.pages:
                path = out / "properties" / f"{number}.png"
                path.write_bytes(png(stack(shown.pages)))
        for number, picture in enumerate(strips(results, seen), 1):
            (out / f"changes{number}.png").write_bytes(png(picture))
        result["objects"] = [result_json(r) for r in results]
        result["unequal_copies"] = unequal
        result["warnings"] = find_warnings(results, session.answered)
        result["report"] = format_results(results, unequal, result["warnings"])
        result["status"] = "incomplete" if result["warnings"] else "ok"
    except (RuntimeError, OSError, AssertionError) as exc:
        result["error"] = cr.scrub(cr.error_text(exc), out)
        result["traceback"] = cr.scrub(traceback.format_exc(), out)
    finally:
        result["other_ea_pgm"] = cr.other_ea_pgm(desktops)
        if session is not None:
            result["answered"] = session.answered
            result["dumps"] = session.dumps
            failed = result["error"] is not None
            settings = session.settings
            result["crashes"] = cr.find_crashes([session], since, failed=failed, settings=settings)
        result["seconds"] = round(time.monotonic() - started, 1)
        text = json.dumps(result, indent=1, ensure_ascii=False)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")
    return result


def describe(sheet: Sheet) -> str:
    """Return the list of the objects that a dry run prints."""
    lines = [
        f"{len(sheet.items)} objects on {sheet.screens} screens, with {len(sheet.tags)} tags.",
        f"{'no.':>4}  {'screen':>6}  {'rectangle':18}{'type':20}{'setting':22}value",
    ]
    lines += [
        f"{i.number:4}  {i.screen:6}  {size_text(i.rect):18}{i.type_name:20}"
        f"{i.setting or '-':22}{i.value}".rstrip()
        for i in sheet.items
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check EA9 settings with a sheet in C-more 9.03.")
    parser.add_argument("sheet", nargs="?", type=Path, help="a CSV file with the rows")
    parser.add_argument(
        "--type",
        action="append",
        default=[],
        dest="types",
        metavar="TYPE",
        help="try each setting of this EA9 type that ea9_settings.json lists",
    )
    parser.add_argument(
        "--values", type=int, default=4, metavar="N", help="--type: values per setting (default 4)"
    )
    parser.add_argument(
        "--gap",
        type=int,
        default=GAP,
        metavar="N",
        help=f"the least pixels between two objects (default {GAP})",
    )
    parser.add_argument("--rows", action="store_true", help="print the rows and stop")
    parser.add_argument("--out", type=Path, help="a new or empty folder for the files of the run")
    parser.add_argument(
        "--dry-run", action="store_true", help="write sheet.eap9, list the objects and stop"
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="read the whole Property List of each object, not only where the picture is equal",
    )
    args = parser.parse_args(argv)
    if bool(args.sheet) == bool(args.types):
        parser.error("Pass a CSV file, or --type.")
    if args.values < 1:
        parser.error("--values must be 1 or more.")
    if args.gap < SMALLEST_GAP:
        parser.error(f"--gap must be {SMALLEST_GAP} or more.")
    try:
        text = TABLE.read_text(encoding="utf-8")
        if args.sheet:
            rows = read_rows(args.sheet.read_text(encoding="utf-8-sig"))
        else:
            rows = []
            for type_name in dict.fromkeys(args.types):
                more, skipped = propose(type_name, text, args.values)
                rows += more
                if skipped:
                    print(f"{type_name}: no rows for {', '.join(skipped)}.", file=sys.stderr)
        if args.rows:
            print(format_rows(rows), end="")
            return 0
        if args.out is None:
            parser.error("Pass --out.")
        sheet = build_sheet(rows, read_table(text), args.gap)
        out = args.out.resolve()
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise SheetError(f"{args.out} is not an empty folder. Pass a new or empty one.")
        out.mkdir(parents=True, exist_ok=True)
        if args.dry_run:
            print(describe(sheet))
            (out / "sheet.eap9").write_bytes(format_sheet(sheet))
            return 0
        if sys.platform != "win32":
            raise SheetError("C-more runs only on Windows. Pass --dry-run or --rows.")
        result = run_sheet(sheet, out, full=args.full)
    except (SheetError, JetError, OSError, cd.LockHeldError) as error:
        print(error, file=sys.stderr)
        return 2
    print(result.get("report") or result["error"])
    print(f"{result['status']} after {result['seconds']} s. The files are in {args.out}.")
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
