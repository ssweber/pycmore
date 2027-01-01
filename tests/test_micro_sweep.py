"""Give `read_micro` each setting and each cell of the tables with a value that a file should not have.

Whatever stands there, the reader returns, and `losses` has what is not in the objects or the tags.
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _micro, micro
from pycmore.ea9._convert import _all_names, _object_record, screen_pictures
from pycmore.ea9._devices import FilePlan, plan_file
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import ProjectContents, StyledObject, get_field
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import LABEL, ButtonAction, Maps
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.micro import Loss, ScreenProject, read_micro, write_micro
from pycmore.ea9.objects import LineTrendGraph, NumericEntry, PushButton, RawObject
from pycmore.ea9.project import _extra_problems, _fitted
from pycmore.live._jet import JetDatabase, Statement, Table
from pycmore.tags import CLICK_PROTOCOL, Device, Tag, TagDataType

from . import micro_fields as fields
from .jet_memory import changed_cell
from .micro_candidates import micro_screen

NAME = 0x61F6
TARGETS = {0x26A4, 0x66A6}  # GOTOSCREEN and SCREENNAME.
LABEL_IDS = {prop.id for prop in LABEL}
TAGS = {tag.tag_name: tag for _, tags in fields.PROJECTS.values() for tag in tags}
# `read_micro` gives a text from a tag KOYO6x8LO if its record has no font.
FONTS = (
    *fields.FONTS,
    *fields.KOYO_FONTS,
    fields.LARGE_KOYO,
    Font("Arial", 9),
    Font("KOYO6x8LO", 6),
)
PICTURES = dict.fromkeys(
    picture
    for screens, _ in fields.PROJECTS.values()
    for screen in screens
    for picture in screen_pictures(screen)
)
MAPS = Maps(
    {name: number for number, name in enumerate(TAGS, 1)},
    {font: number for number, font in enumerate(FONTS, 1)},
    # `EA-IMG` has no picture 1.
    {picture: number for number, picture in enumerate(PICTURES, 2)},
)
CONTENTS = ProjectContents(TAGS, {screen.number for screen in fields.SCREENS}, micro=True)
# The type of a value depends on the ID of its setting, and `Property` refuses the others.
ODD: tuple[Any, ...] = (True, False, -1, 0, 1, 2, 3, 9, 255, 32767, 30001, 2**31 - 1)
ODD += (-1.0, 0.0, 1.5, float("inf"), float("nan"), "", "x", "a\x00b", "y" * 300)


def _full(name: str) -> ObjectRecord:
    """Return the record that `write_micro` writes for an object of the type *name* with each field set."""
    obj = next(obj for obj in fields.objects() if type(obj).__name__ == name)
    (obj,) = _fitted(micro_screen(1, "Main", (obj,)), CONTENTS).objects
    assert isinstance(obj, StyledObject)
    return _micro.micro_record(obj, _object_record(obj, MAPS, _all_names(MAPS)), TAGS, 1)


def _values(key: int) -> Iterator[Property]:
    for value in ODD:
        try:
            yield Property(key, value)
        except (TypeError, ValueError):
            continue


def _changed(name: str) -> Iterator[tuple[ObjectRecord, int]]:
    """Yield the full object without each setting, with an odd value in it, and with the setting twice."""
    record = _full(name)
    for key in sorted(_micro.TYPES[name].settings):
        others = tuple(item for item in record.properties if item.id != key)
        own = tuple(item for item in record.properties if item.id == key)
        odd = list(_values(key))
        for items in (
            (),
            (*own, *own),
            *((item,) for item in odd),
            *((item, item) for item in odd[:4]),
            *((*own, item) for item in odd[:4]),
        ):
            yield replace(record, properties=(*others, *items)), key


def _read(record: ObjectRecord) -> tuple[Any, list[Loss]]:
    return micro._read_object(
        record, names=_all_names(MAPS), contents=CONTENTS, unread_fonts={99: "a font"}
    )


@cache
def readings(name: str) -> tuple[tuple[ObjectRecord, int, Any, tuple[Loss, ...]], ...]:
    """Return each record of `_changed` with its setting, and what `_read` makes of it.

    Several tests need them, and the object and the losses are frozen.
    """
    found = []
    for record, key in _changed(name):
        obj, losses = _read(record)
        found.append((record, key, obj, tuple(losses)))
    return tuple(found)


@cache
def _plan() -> FilePlan:
    return plan_file(TAGS, {}, micro=True)


def _is_accepted(obj: StyledObject) -> bool:
    """Return True if `write_micro` accepts a project with *obj*. This does not need the database."""
    # `read_micro` gives each object its project, so the checks know an old object.
    obj = replace(obj, project=CONTENTS)
    others = [micro_screen(screen.number, screen.title) for screen in fields.SCREENS[1:]]
    try:
        micro._check((micro_screen(1, "Main", (obj,)), *others), _plan(), {})
    except ValueError:
        return False
    return True


def _silent(record: ObjectRecord, obj: StyledObject, losses: Sequence[Loss]) -> list[Property]:
    """Return the settings of *record* that are neither in *obj* nor in *losses*."""
    kind = _micro.TYPES[type(obj).__name__]
    dropped = {*_micro._EDGES, _micro._ORDER, *kind.calculated}
    if "label" not in obj.groups() and Property(0x1259, True) not in record.properties:
        dropped |= LABEL_IDS
    paths = {prop.id: prop.path for prop in obj.SETTINGS}
    paths |= {own: paths[key] for key, own in kind.renamed.items()}
    flags = {prop.id for prop in obj.SETTINGS if prop.rule.unset is False}
    named = {loss.setting for loss in losses}
    counts = Counter(item.id for item in dict.fromkeys(record.properties))
    # The fields that `write_micro` accepts must come back with the value of the file.
    plain = micro._without_refusals(replace(obj, extra=()), fitted=False)
    assert plain is not None
    rebuilt = _object_record(plain, MAPS, _all_names(MAPS))
    back = {i.id: i.value for i in _micro.micro_record(plain, rebuilt, TAGS, 1).properties}
    if not {item.id for item in obj.MICRO_FIXED} & {item.id for item in obj.extra}:
        back |= {item.id: item.value for item in obj.MICRO_FIXED}
    found = []
    for item in record.properties:
        setting = paths.get(item.id) or obj.setting_name(item.id) or f"{item.id:#06x}"
        off = item.id in flags and item.value is False and counts[item.id] == 1
        by_number = item == Property(0x26A4, 3) and counts[item.id] == 1
        # Another value does the same, and `write_micro` writes that one.
        same = item.value == 0 and back.get(item.id) == kind.replaced.get(item.id, 0)
        if item.id in dropped or off or by_number or setting in named:
            continue
        if item.id in kind.replaced and same:
            continue
        # The reader adds the text of each button that has none in the file.
        if item.id in _micro._BUTTON_TEXTS.get(type(obj).__name__, {}) and counts[item.id] == 1:
            own, written = item.value, back.get(item.id)
            if isinstance(own, tuple) and isinstance(written, tuple) and {*own} <= {*written}:
                continue
        if isinstance(obj, LineTrendGraph) and counts[item.id] == 1:
            # Whole numbers with a sign. `read_micro` says so with `decimals`.
            signed = item == Property(0x267D, 0) and obj.decimals == 0
            # Dynamic Range is off, as in a file without this setting.
            if signed or item == Property(0x1353, False):
                continue
        if counts[item.id] == 1 and item in obj.extra:
            alone = replace(obj, extra=(item,))
            refused = any(r.path in (None, "extra") for r in _micro.refusals(alone))
            if not refused and not list(_extra_problems("", alone, micro=True)):
                continue  # `write_micro` writes it again as it is.
        value: Any = item.value
        if item.id in kind.zeros:
            # `read_micro` adds the 0 of each tag without a number, and EA1-PGM leaves it out.
            own: Any = back.get(item.id, ())
            back[item.id] = tuple(pair for pair in own if pair in value or pair[1])
        # EA1-PGM reads a missing setting as its default, so a default that `write_micro` leaves out is not lost.
        if counts[item.id] == 1 and back.get(item.id, kind.defaults.get(item.id)) == value:
            continue
        found.append(item)
    return found


@pytest.mark.parametrize("name", _micro.TYPES)
def test_each_fixed_setting_has_a_value_for_c_more_micro(name: str) -> None:
    cls = CLASSES[name]
    assert {item.id for item in cls.FIXED} <= {item.id for item in cls.MICRO_FIXED}
    # So the tests below change them.
    assert {*cls.MICRO_FIXED} <= {*_full(name).properties}


@pytest.mark.parametrize("name", _micro.TYPES)
def test_no_loss_of_a_full_object(name: str) -> None:
    # Otherwise the losses of this object could hide those that the next test looks for.
    obj, losses = _read(_full(name))
    assert (type(obj), losses) == (CLASSES[name], [])
    assert _is_accepted(obj)


@pytest.mark.parametrize("name", _micro.TYPES)
def test_each_setting_is_in_the_object_or_a_loss(name: str) -> None:
    for record, key, obj, losses in readings(name):
        what = f"{key:#06x} {[item.value for item in record.properties if item.id == key]}"
        if isinstance(obj, RawObject):
            assert obj.record.properties == record.properties, what
            assert [loss.setting for loss in losses] == [None], what
            continue
        if any(refusal.path is None for refusal in _micro.refusals(replace(obj, extra=()))):
            # Such as a list that is always open. A loss without a setting stands for the whole object.
            needs = _micro.TYPES[name].needs
            assert needs is not None and key == needs[0], what
            assert [loss.note for loss in losses if loss.setting is None] == [False], what
            assert not _is_accepted(obj), what
            continue
        assert _silent(record, obj, losses) == [], what
        # What `write_micro` refuses of the object is a loss.
        assert losses or _is_accepted(obj), what
        # It refuses an object with two values for a setting, unless pycmore calculates the setting or C-more
        # Micro does not use it. The object does not keep a setting that is not used.
        twice = [*dict.fromkeys(item for item in record.properties if item.id == key)][1:]
        ignored = {*_micro._EDGES, _micro._ORDER, *_micro.TYPES[name].calculated}
        ignored |= _micro.TYPES[name].same_as.keys()
        if "label" not in obj.groups():
            ignored |= LABEL_IDS
        assert not twice or key in ignored or not _is_accepted(obj), what


@pytest.mark.parametrize("name", _micro.TYPES)
def test_each_lost_setting_is_in_the_object_itself(name: str) -> None:
    # `move_screens` looks only at the object, because the user can copy it or put it on another screen.
    for _, key, obj, losses in readings(name):
        if isinstance(obj, RawObject):
            continue
        paths = {prop.id: prop.path for prop in obj.SETTINGS}
        named = {item.setting for item in obj.unread}
        named |= {paths.get(i.id) or obj.setting_name(i.id) or f"{i.id:#06x}" for i in obj.extra}
        for loss in losses:
            if loss.setting is None or loss.setting in named:
                continue
            assert get_field(obj, loss.setting) == loss.value, f"{key:#06x} {loss}"


def test_a_button_with_another_target_has_no_screen() -> None:
    for record, key in _changed("ChangeScreen"):
        own = [item for item in record.properties if item.id in TARGETS]
        if all(item == Property(0x26A4, 3) for item in own):
            continue
        obj, losses = _read(record)
        what = f"{key:#06x} {own}"
        assert obj.screen is None, what
        assert any("Remove it." in loss.reason for loss in losses), what
        # Advice to remove a setting would leave a button for screen 1.
        assert not any("Remove it from extra" in loss.reason for loss in losses), what
        with pytest.raises(ValueError, match=r"Remove it\."):
            micro._check((micro_screen(1, "Main", (obj,)),), plan_file(TAGS, {}, micro=True), {})


def test_a_target_of_another_kind_gives_no_screen_either() -> None:
    first, _ = next(_changed("ChangeScreen"))
    others = tuple(item for item in first.properties if item.id not in {*TARGETS, 0x36A5})
    for key in (0x36A4, 0xA6A4, 0x26A5, 0xB6A5, 0x26A6):  # No file is known to have one of these.
        item = Property(key, ((0, 2),) if key & 0x8000 else 2)
        record = replace(first, properties=(*others, item))
        obj, losses = _read(record)
        assert obj.screen is None, f"{key:#06x}"
        assert not any("Remove it from extra" in loss.reason for loss in losses), f"{key:#06x}"
        with pytest.raises(ValueError, match=r"Remove it\."):
            micro._check((micro_screen(1, "Main", (obj,)),), plan_file(TAGS, {}, micro=True), {})


# The tables

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
WORD = Tag("WORD", TagDataType.SIGNED_INT_16, "DS1", Device("click serial"))
FLAG = Tag("FLAG", TagDataType.DISCRETE)


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("sweep") / "p.mgp"
    entry = NumericEntry("NE", Rect(10, 20, 100, 60), tag="WORD")
    button = PushButton("PB", Rect(10, 100, 100, 60), tag="FLAG", action=ButtonAction.TOGGLE)
    write_micro(path, [micro_screen(1, "Main", (entry, button))], [WORD, FLAG])
    return path


def _nulls(table: Table, rows: range) -> Iterator[tuple[Table, dict[str, Any], str]]:
    """Yield *table* with NULL in each cell of *rows* in turn, with the row as it was and the column."""
    for n in rows:
        for at, column in enumerate(table.columns):
            row = list(table.rows[n])
            row[at] = None
            changed = replace(table, rows=(*table.rows[:n], tuple(row), *table.rows[n + 1 :]))
            yield changed, table.dicts()[n], column


@WINDOWS
def test_a_null_in_each_cell(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    whole = read_micro(project)
    assert whole.losses == ()
    parsed = parse_project(project.read_bytes(), micro.MICRO)
    with micro.tag_database(parsed.sections[6]) as db:
        devices, tags, texts = db.query_many(
            [micro._DEVICES, micro._QUERIES["Tag"], micro._QUERIES["Message"]]
        )
    result = [devices, tags, texts]
    monkeypatch.setattr(JetDatabase, "table_names", lambda self: ["Device", "Tag", "Message"])
    monkeypatch.setattr(JetDatabase, "query_many", lambda self, sqls: list(result))
    # Only the tables change, so read the rest of the files once.
    base = micro._base(CLICK_PROTOCOL)
    monkeypatch.setattr(micro, "parse_project", lambda data, form: parsed)
    monkeypatch.setattr(micro, "_base", lambda protocol: base)

    def lost(found: ScreenProject) -> set[tuple[str, str | None]]:
        return {(loss.kind, loss.name) for loss in found.losses}

    for result[0], row, column in _nulls(devices, range(len(devices.rows))):
        found = read_micro(project)
        if column in micro._DEVICE_COLUMNS:
            name = None if column == "DeviceName" else row["DeviceName"]
            assert ("Device", name) in lost(found), column
            # The tags of a device without a row are lost too, and the objects that use them say so.
            tag, kind, obj = ("FLAG", "PushButton", "PB")
            if row["DeviceName"] == "DEV001":
                tag, kind, obj = ("WORD", "NumericEntry", "NE")
            assert tag not in found.tags
            assert {("Tag", tag), (kind, obj)} <= lost(found), column
        else:  # `write_micro` copies the other columns as they are.
            assert found == whole, column
    result[0] = devices
    # The tags of the user, and one system tag.
    users = [n for n, row in enumerate(tags.dicts()) if row["TagID"] < micro._FIRST_SYSTEM_TAG]
    system = next(n for n in range(len(tags.rows)) if n not in users)
    for n in (*users, system):
        for result[1], row, column in _nulls(tags, range(n, n + 1)):
            found = read_micro(project)
            unused = {"Ref"} | ({"MemoryType", "Address"} if row["TagName"] == "FLAG" else set())
            if n == system:
                assert replace(found, losses=()) == whole, column
                continue
            if column in unused:
                assert found == whole, column
                continue
            name = row["TagName"]
            assert name not in found.tags, column
            assert ("Tag", None if column == "TagName" else name) in lost(found), column
            assert {kind for kind, _ in lost(found)} & {"NumericEntry", "PushButton"}, column


@WINDOWS
def test_a_null_in_the_database_itself(project: Path, tmp_path: Path) -> None:
    parsed = parse_project(project.read_bytes(), micro.MICRO)
    section = parsed.sections[6]
    assert section is not None
    mdb = tmp_path / "tags.mdb"
    mdb.write_bytes(section[48:])
    null = Statement("UPDATE [Tag] SET [Address] = NULL WHERE [TagName] = 'WORD'")
    JetDatabase(mdb).write([null])
    sections = (*parsed.sections[:6], section[:48] + mdb.read_bytes(), *parsed.sections[7:])
    path = tmp_path / "p.mgp"
    path.write_bytes(format_project(replace(parsed, sections=sections), micro.MICRO))
    tag, entry = read_micro(path).losses
    assert "has no value for its Address" in tag.reason
    assert (entry.name, "'WORD'" in entry.reason) == ("NE", True)


@WINDOWS
def test_the_second_tag_with_a_name_is_a_loss(project: Path) -> None:
    # The database lists the internal tag first.
    with changed_cell("Tag", {"TagName": "FLAG"}, "TagName", "word"):
        found = read_micro(project)
    assert found.tags == {"word": replace(FLAG, tag_name="word")}
    # The entry used the second one. It must not get the address of the first.
    ((entry, button),) = [screen.objects for screen in found.screens]
    assert (getattr(entry, "tag", ""), getattr(button, "tag", "")) == (None, "word")
    assert {(loss.kind, loss.name) for loss in found.losses} == {
        ("Tag", "WORD"),
        ("NumericEntry", "NE"),
    }
