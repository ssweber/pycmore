"""Live test of `write_ea9` and `convert_ea9` against EA-PGM 9.03 on a hidden desktop.

`convert_ea9` converts the project of `tests/ea9_candidates.py` to a `.cmpv`. The runner opens
that file. The test compares its tags, screens and objects with the dataclasses.

While a project is open, C-more keeps its tags in `EA_.mdb` and each screen in a file in its
working folder. In a screen file, the numbers and flags of an object are plain. The texts are not,
so the test skips them. It compares the names of the objects of screen 1 with the Property List.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import json
import struct
import time
from collections.abc import Collection
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._object import ProjectContents
from pycmore.ea9._object import get_field as _get
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._schema import COLOR, Flag, FontRef, LanguageText, TagRef, Text
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.objects import (
    ChangeScreen,
    Line,
    NumericDisplay,
    NumericEntry,
    PushButton,
    RawObject,
    Screen,
    StaticText,
)
from pycmore.ea9.project import write_ea9
from pycmore.live._project import DATA_TYPES
from pycmore.tags import Tag, device_name
from tests.ea9_candidates import build_ea9_project
from tests.test_cli_live import cli, dump_tables
from tests.test_cmore_runner import cd, cr

pytestmark = pytest.mark.cmore

SCHEMA = {name: cls.SETTINGS for name, cls in CLASSES.items()}
TYPES = {
    "StaticText": 50305,
    "NumericEntry": 50321,
    "NumericDisplay": 50321,
    "PushButton": 50311,
    "IndicatorLight": 50311,
    "ChangeScreen": 50350,
    "Rectangle": 50304,
    "Circle": 50303,
    "Line": 50301,
    "ShowPopupWindow": 50351,
    "BitmapButton": 50311,
    "DynamicBitmap": 50311,
    "ValveIndicator": 50343,
    "AnalogClock": 50361,
    "QR": 50342,
    "ActiveScreenSaver": 50360,
    "IncDecHour": 50360,
    "AdjustContrast": 50360,
    "VolumeControl": 50360,
}
# The fill colors of a shape are an array. Its index is 0 while the bit is on.
FILL_COLORS = 0xD7
# C-more has other numbers for the forms of a rectangle and for the arrows of a line.
FORMS = {
    ("Rectangle", "object_style"): {0: None, 1: 3, 2: 4, 3: 5, 4: 6},
    ("Line", "ends"): {0: None, 1: 1, 2: 4, 3: 5},
}
# The flag that the fill color comes from a tag. In EA9 this is a part of EXTENSION.
FILL_BY_TAG = 0xA1A
# C-more turns a numeric entry and a numeric display into the same type. It has one property for the
# tag that the operator writes and one for the tag that it shows.
WRITTEN_TAG, SHOWN_TAG = 0x6C, 0x65
# The property that holds the tag of each type.
TAG_KEYS = {
    "PushButton": 0x67,
    "IndicatorLight": 0x66,
    "NumericEntry": WRITTEN_TAG,
    "NumericDisplay": SHOWN_TAG,
    "Rectangle": 0x76,
    "Circle": 0x76,
    "Line": 0x76,
    "ShowPopupWindow": 0x7D,
    "BitmapButton": 0x67,
    "DynamicBitmap": 0x66,
}
# The settings of a type that have another key in C-more than in EA9.
OTHER_KEYS = {
    ("ChangeScreen", "content.back_color"): 0xC9,
    ("ChangeScreen", "content.back_effect"): 0x686,
    ("ChangeScreen", "content.back_blink"): 0x687,
}
# C-more leaves out a setting that has one of these values. They are the defaults that the EA9
# editor leaves out too when it saves the project. ButtonAction.TOGGLE is 0. C-more writes the
# same for it as for a button with no action, so this test cannot show that a button toggles.
DEFAULTS = {
    "action": 0,
    "object_style": 0,
    "label.position": 0,
    "label.alignment": 4,
    "total_digits": 5,
    "screen": 1,
    "second_hand": False,
    "operation": 0,
    "line_width": 2,
    "window_type": 0,
    "sound": 0,
}
# C-more has one setting for a delay and its time, in half seconds. It has no flag.
DELAYS = {"press_delay_seconds": 0x3BA, "release_delay_seconds": 0x3BC}


# The property that holds the numbers of the screens in a screen list.
LISTED_SCREENS = 0x731
# The bytes of a number, by the low byte of its form.
SIZES = {0x20: 1, 0x30: 2, 0x40: 4}


def read_screen(data: bytes) -> tuple[int, list[dict[str, Any]]]:
    """Return the number and the objects of a screen file of C-more 9.03.

    An object has its type, its rectangle and the value of each number and flag, by the key of
    the property. The value of an array is a dictionary by the index. The keys are those of EA9.
    It also has the number of bytes of each text, by the key. C-more encrypts the texts, so this function
    cannot return them.
    """
    pos = 300

    def number(size: int = 2) -> int:
        nonlocal pos
        pos += size
        return int.from_bytes(data[pos - size : pos], "little")

    def skip_text() -> int:
        nonlocal pos
        size = number(1)
        size = number() if size == 255 else size
        pos += size
        return size

    def read(key: int, form: int) -> float | None:
        """Read a value, and return None for a text."""
        nonlocal pos
        if form in (0x60, 0x460):
            lengths[key] = skip_text()
            return None
        if form & 0xFF == 0x50:
            pos += 8
            return struct.unpack_from("<d", data, pos - 8)[0]
        return number(SIZES[form & 0xFF])

    screen = number()
    skip_text()
    skip_text()
    pos += 18
    objects = []
    for _ in range(number()):
        skip_text()
        lengths: dict[int, int] = {}
        kind = number()
        number()
        rect = struct.unpack_from("<4h", data, pos)
        pos += 8
        end = number(4)
        values: dict[int, Any] = {}
        # The values of the flags are after all properties. Each has its key and its index in an array.
        flags: list[tuple[int, int | None]] = []
        while word := number(4):
            key, form = word & 0xFFFF, word >> 16 & 0x7FFF
            if word < 0x80000000:
                if form & 0xFF == 0x10:
                    flags.append((key, None))
                elif (value := read(key, form)) is not None:
                    values[key] = value
                continue
            # An array has an index of one byte before each value. The index 255 ends it. In a list of
            # screens, the index has two bytes, and 1024 ends it.
            values[key] = {}
            size, last = (2, 0x400) if key == LISTED_SCREENS else (1, 0xFF)
            while (index := number(size)) != last:
                if form & 0xFF == 0x10:
                    flags.append((key, index))
                else:
                    values[key][index] = read(key, form)
        assert pos == end
        size = number()
        assert size == (len(flags) + 7) // 8
        bits = number(size)
        for n, (key, index) in enumerate(flags):
            if index is None:
                values[key] = bool(bits >> n & 1)
            else:
                values[key][index] = bool(bits >> n & 1)
        objects.append({"type": kind, "rect": rect, "values": values, "lengths": lengths})
    assert pos == len(data)
    return screen, objects


def object_problems(
    obj: Any, found: dict[str, Any], tags: dict[int, str], *, leave_out: Collection[str] = ()
) -> list[str]:
    """Return each setting of the converted object *found* that differs from *obj*.

    *leave_out* has the settings that the caller compares itself.
    """
    problems = []
    type_name = type(obj).__name__
    values = found["values"]

    def compare(what: str, got: object, expected: object) -> None:
        if got != expected:
            problems.append(f"{obj.name}: {what} is {got!r}, not {expected!r}.")

    rect = obj.rect
    compare("type", found["type"], TYPES[type_name])
    compare("rect", found["rect"], (rect.x, rect.y, rect.right, rect.bottom))
    if isinstance(obj, NumericDisplay):
        # The operator must not be able to change the number.
        compare("the tag that it writes", values.get(WRITTEN_TAG), None)
    for prop in SCHEMA[type_name]:
        path, value = prop.path, _get(obj, prop.path)
        key = OTHER_KEYS.get((type_name, path), prop.id & 0xFFF)
        if isinstance(prop.rule, Text | LanguageText | FontRef) or path in leave_out:
            continue
        if forms := FORMS.get((type_name, path)):
            compare(path, values.get(key), None if value is None else forms[value])
        elif path in ("on_color", "off_color") and value is not None:
            stored = values.get(FILL_COLORS, {}).get(0 if path == "on_color" else 1)
            shown = None if stored is None else f"{stored & 0xFFFFFF:06x}"
            compare(path, shown, PALETTE[value])
        elif path == "advanced" and isinstance(obj, StaticText):
            # C-more does not store the option for a text. It keeps the condition that needs it.
            continue
        elif path == "advanced":
            by_tag = value and not (isinstance(obj, Line) and obj.fill is False)
            compare(path, values.get(FILL_BY_TAG, False), by_tag)
        elif path == "fill":
            # C-more has no such setting for a line.
            expected = None if isinstance(obj, Line) or value is False else 1
            compare(path, values.get(key), expected)
        elif path in DELAYS:
            compare(path, values.get(DELAYS[path]), None if value is None else value * 2)
        elif path in ("press_delay", "release_delay"):
            continue
        elif isinstance(prop.rule, Flag):
            compare(path, values.get(key, False), value)
        elif not prop.rule.is_set(value):
            continue
        elif isinstance(prop.rule, TagRef):
            if path == "tag":
                key = TAG_KEYS[type_name]
            elif path == "display_tag":
                key = SHOWN_TAG
            compare(path, tags.get(values.get(key)), value)
        elif prop.rule is COLOR:
            default = 0 if path.endswith(("text_color", "digit_color", "hand_color")) else 12
            stored = values.get(key)
            shown = PALETTE[default] if stored is None else f"{stored & 0xFFFFFF:06x}"
            compare(path, shown, PALETTE[value])
        elif path == "frame" and value == 0:
            compare(path, values.get(key, 0), 0)
        else:
            compare(path, values.get(key, DEFAULTS.get(path)), value)
    return problems


def tag_row(tag: Tag, uses: int) -> tuple[Any, ...]:
    bank = tag.address.rstrip("0123456789")
    return (
        tag.tag_name,
        device_name(tag),
        DATA_TYPES.index(tag.data_type),
        tag.data_count,
        tag.retentive,
        bank,
        tag.address[len(bank) :],
        uses,
    )


def uses_of(screens: list[Screen], tag: str) -> int:
    return sum(
        _get(obj, prop.path) == tag
        for screen in screens
        for obj in screen.objects
        for prop in SCHEMA[type(obj).__name__]
        if isinstance(prop.rule, TagRef)
    )


def project_rows(desktop: cd.Desktop, pid: int, path: Path) -> tuple[list[tuple], dict[int, str]]:
    """Return the rows of the user tags in the open project, and the name of each tag."""
    tables = dump_tables(desktop, pid, path)
    devices = {}
    for line in tables["Device"]:
        row = json.loads(line)
        devices[row["DeviceID"]] = row["DeviceName"]
    tags = sorted((json.loads(line) for line in tables["Tag"]), key=lambda row: row["TagID"])
    rows = [
        (
            row["TagName"],
            devices[row["DeviceID"]],
            row["DataType"],
            row["DataCount"],
            row["Retentive"],
            row["MemoryType"],
            row["Address"],
            row["Ref"],
        )
        for row in tags
        if row["TagID"] >= 10001
    ]
    return rows, {row["TagID"]: row["TagName"] for row in tags}


def listed_objects(s: cr.Session, screen: Screen) -> list[str]:
    """Return the names in the Property List, which shows the objects of the active screen."""
    deadline = time.monotonic() + 10
    assert s.main is not None
    while time.monotonic() < deadline:
        for control in s.desktop.controls(s.main.hwnd):
            if control.visible and control.text == f"{screen.title}|Screen":
                items, _ = s.desktop.combo_box(control.hwnd) or ([], 0)
                if len(items) > 1:
                    return [item.rpartition("|")[0] for item in items[1:]]
        time.sleep(0.2)
    raise AssertionError("The Property List does not show the objects of the screen.")


def test_cmore_converts_the_project_and_keeps_its_tags_screens_and_objects(tmp_path: Path) -> None:
    screens, tags = build_ea9_project()
    source, converted = tmp_path / "project.eap9", tmp_path / "project.cmpv"
    write_ea9(source, screens, tags)
    out = tmp_path / "reopened"
    out.mkdir()
    # convert_ea9 takes no lock, so the test holds one for both sessions.
    owner = "live test of write_ea9"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            assert convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT).screens == tuple(
                s.number for s in screens
            )
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(converted)
            names = listed_objects(s, screens[0])
            rows, by_id = project_rows(desktop, pid, out / "tables.json")
            assert desktop.temp_folder is not None
            files = {p.name: p.read_bytes() for p in desktop.temp_folder.rglob("Scr*.kescr")}
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            s.close()

    assert rows == [tag_row(tag, uses_of(screens, tag.tag_name)) for tag in tags]
    # The list starts with the object in front.
    assert names == [obj.name for obj in reversed(screens[0].objects)]
    assert code == 0, shots
    assert [(e["screen"]["number"], e["screen"]["name"]) for e in shots["screens"]] == [
        (screen.number, screen.title) for screen in screens
    ]
    assert not any(e["blank"] for e in shots["screens"])
    assert sorted(files) == sorted(f"Scr{screen.number}.kescr" for screen in screens)
    problems = []
    contents = ProjectContents({tag.tag_name: tag for tag in tags}, {s.number for s in screens})
    for screen in screens:
        number, found = read_screen(files[f"Scr{screen.number}.kescr"])
        assert (number, len(found)) == (screen.number, len(screen.objects))
        for obj, item in zip(screen.objects, found, strict=True):
            assert not isinstance(obj, RawObject)
            problems += object_problems(obj.fitted(contents), item, by_id)
    assert problems == []
    kinds = {type(obj) for screen in screens for obj in screen.objects}
    assert {PushButton, NumericEntry, NumericDisplay, ChangeScreen, StaticText} < kinds
