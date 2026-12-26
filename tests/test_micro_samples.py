"""Check the `.mgp` format against the sample projects that the installed C-more Micro came with.

The samples belong to AutomationDirect, so they are not in the repository. The tests read them
from the program's folder. They skip if it is missing, and fail instead if `PYCMORE_MICRO=1`.
They run no program.
"""

from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _micro
from pycmore.ea9._container import MICRO, format_container, parse_container, version_text
from pycmore.ea9._convert import _all_names, _object_record
from pycmore.ea9._fonts import _entry_font, _read_list, add_fonts
from pycmore.ea9._images import parse_images
from pycmore.ea9._micro import micro_record
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9._schema import LABEL, Maps
from pycmore.ea9.micro import read_micro
from pycmore.ea9.objects import RawObject
from pycmore.screens import MicroAlarm, when

from .micro_candidates import tag_rows

SAMPLES = Path(r"C:\Program Files (x86)\AutomationDirect\C-more micro\Project")
HASHES: dict[str, str] = {
    "EA3-T4CL Example 3.mgp": "f5128ddaa25aaefcf00663ace1ca489339d508a69c7cd8e2849aeadd6c7de32a",
    "Example1.mgp": "d313ba9145ca900177575a5e6f9fb40cb8b399030648f4746f88bb1432b3cfb1",
    "Example2.mgp": "c1e9b8b2820603f974019446887c294685877f3ab133442f5df7573eb49a2565",
    "Screen examples.mgp": "24f08072babbf61ccd641b071a4cf404c9847317d26a2eea5c18232675dd67dd",
    "Tutorial CMM318.mgp": "668e9cdcfd057b02e02c3bca4d40be4e8644042adae017bacdf1d25d166638c6",
}


@pytest.fixture(scope="module")
def folder() -> Path:
    if not SAMPLES.is_dir():
        message = f"The samples of C-more Micro are not at {SAMPLES}."
        if os.environ.get("PYCMORE_MICRO") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return SAMPLES


def _sample(folder: Path, name: str) -> bytes:
    data = (folder / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == HASHES[name], f"{name} is not the known sample."
    return data


def _flat(objects: tuple[ObjectRecord, ...]) -> Iterator[ObjectRecord]:
    for obj in objects:
        yield obj
        yield from _flat(obj.children or ())


@pytest.mark.parametrize("name", sorted(HASHES))
def test_a_sample_rebuilds(folder: Path, name: str) -> None:
    data = _sample(folder, name)
    assert format_container(parse_container(data, MICRO), MICRO) == data
    assert format_project(parse_project(data, MICRO), MICRO) == data


def test_a_font_that_c_more_does_not_ship_is_read_and_stays(folder: Path) -> None:
    section = parse_container(_sample(folder, "EA3-T4CL Example 3.mgp"), MICRO).sections[0]
    assert section is not None
    written, fonts = add_fonts(section, [])
    assert written == section
    assert [(f.size, f.bold) for f in fonts if f.name == "Calibri"] == [(10, False), (9, True)]


def _leaves(objects: tuple[ObjectRecord, ...]) -> Iterator[ObjectRecord]:
    return (obj for obj in _flat(objects) if obj.children is None)


def _without_zeros(kind: _micro.MicroType, item: Property) -> Any:
    """Return the value of *item*, without the numbers that EA1-PGM leaves out."""
    if item.id in kind.zeros and isinstance(item.value, tuple):
        return tuple(pair for pair in item.value if pair[1])
    return item.value


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
@pytest.mark.parametrize("name", sorted(HASHES))
def test_no_setting_of_a_sample_is_lost_in_silence(folder: Path, name: str) -> None:
    """Each property comes back from the object with its value, or `losses` names it."""
    project = parse_project(_sample(folder, name), MICRO)
    found = read_micro(folder / name)
    section = project.sections[0]
    assert section is not None
    fonts: dict[Any, Any] = {e.number: _entry_font(e) for e in _read_list(section)[0]}
    tags = {str(row["TagName"]): number for number, row in tag_rows(project).items()}
    known = {font: number for number, font in fonts.items() if font is not None}
    # `read_micro` gives each scale this font, and the record of an object for EA9 has it.
    stored = parse_images(project.sections[3], MICRO).pictures if project.sections[3] else ()
    pictures = {item.picture(): item.number for item in stored}
    maps = Maps(tags, {_micro.SCALE_FONT: max(fonts, default=0) + 1, **known}, pictures)
    names = _all_names(maps)
    font_ids = {0x312D, 0x312E, 0x312F, 0x3132}
    checked = 0

    screens = sorted(project.screens, key=lambda screen: screen.number)
    for record, screen in zip(screens, found.screens, strict=True):
        for old, obj in zip(_leaves(record.objects), screen.objects, strict=True):
            lost = {
                loss.setting
                for loss in found.losses
                if (loss.screen, loss.name) == (screen.number, old.name)
            }
            if isinstance(obj, RawObject):
                # The record is the one of the file. Only its name has the prefix.
                assert replace(obj.record, type_name=old.type_name) == old
                assert lost == {None}
                continue
            kind = _micro.TYPES[type(obj).__name__]
            fields = {prop.id: prop.path for prop in obj.SETTINGS}
            new = micro_record(obj, _object_record(obj, maps, names), found.tags, 1)
            # EA1-PGM leaves out a 0 of these arrays.
            written = {item.id: _without_zeros(kind, item) for item in new.properties}
            before = {item.id: _without_zeros(kind, item) for item in old.properties}
            hidden = set()
            if "label" not in obj.groups() and not before.get(0x1259):
                hidden = {prop.id for prop in LABEL}
            dropped = _micro._EDGES | {_micro._ORDER} | kind.calculated | hidden
            assert new.rect == old.rect
            for key, value in before.items():
                checked += 1
                if key in dropped or written.get(key) == value:
                    continue
                same = key in font_ids and fonts[value] is not None
                if same and fonts.get(written.get(key)) == fonts[value]:
                    continue  # The file has this font twice.
                setting = fields.get(key) or obj.setting_name(key) or f"{key:#06x}"
                assert setting in lost, f"{name}, screen {screen.number}, {key:#06x}"
            added = written.keys() - before.keys() - {_micro._ORDER}
            for key in added:
                named = key == _micro._DATATYPE and "DATATYPE" in lost
                # EA1-PGM leaves out the 0 of the first arc of a gauge.
                arc = kind.joined is not None and key == kind.joined.setting
                zero = (arc or key in kind.zeros) and not written[key]
                assert named or zero or written[key] == kind.defaults.get(key), (
                    f"{name}, {key:#06x}"
                )
    assert checked


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
def test_the_alarms_of_the_samples_are_read(folder: Path) -> None:
    projects = {name: read_micro(folder / name) for name in HASHES}
    found = {name: project.alarms for name, project in projects.items() if project.alarms}
    # The text is that of AutomationDirect, so only its length is here.
    (alarm,) = found.pop("Example1.mgp")
    assert not found
    assert len(alarm.text) == 21
    assert replace(alarm, text="") == MicroAlarm(
        "", when("ALARMWORD", "!=", 0), backlight=("cyan", "purple")
    )
    kinds = {loss.kind for project in projects.values() for loss in project.losses}
    assert not kinds & {"Alarm", "Alarms"}


def test_the_limits_of_the_samples_are_off(folder: Path) -> None:
    # Topic 318 of the help tells how to make the entry of the tutorial, and its picture shows the box Range
    # without a check mark. No other entry of the samples has the flag either.
    entries = [
        {item.id: item.value for item in obj.properties}
        for name in HASHES
        for screen in parse_project(_sample(folder, name), MICRO).screens
        for obj in _flat(screen.objects)
        if obj.type_name == "NumericEntry"
    ]
    assert len(entries) == 9
    for entry in entries:
        assert 0x1353 not in entry and 0x5354 not in entry
        assert entry[0x5355] == 9999.0


def test_the_totals_of_the_five_samples(folder: Path) -> None:
    objects: list[ObjectRecord] = []
    versions = set()
    for name in HASHES:
        data = _sample(folder, name)
        versions.add(version_text(parse_container(data, MICRO).version))
        for screen in parse_project(data, MICRO).screens:
            objects.extend(_flat(screen.objects))
    assert versions == {"4.31", "4.40"}
    assert len(objects) == 396
    assert len({obj.type_name for obj in objects}) == 23
    assert len({item.id for obj in objects for item in obj.properties}) == 98
    assert [len(obj.children or ()) for obj in objects if obj.type_name == "Group"] == [3]
