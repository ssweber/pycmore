"""Read and write the `.mgp` projects of C-more Micro.

`read_micro` returns the screens and the tags of a project, and lists what it could not read.
`write_micro` copies a blank project that EA1-PGM 4.51 made, and replaces its screens. The screens of both
are those that `pycmore.ea9.project.write_ea9` takes. `_micro.py` has the differences between the two
programs.
"""

from __future__ import annotations

import gzip
import struct
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, get_args

from .._common import unique_records
from ..live._jet import JetError, Param, Statement, Table
from ..live._project import _QUERIES, CLICK_PROTOCOL, devices_from_table, tag_from_row
from ..tags import INTERNAL_DEVICE, Tag, TagDataType, _unique_tags
from ._blocks import LayoutWarning
from ._click import PLC_DEVICE
from ._click import Click as Device
from ._container import MICRO, Container, format_container, parse_container
from ._convert import _object
from ._fonts import MICRO_FONTS, _entry_font, _read_list
from ._micro import (
    BEHIND,
    COLOR_PANELS,
    MAX_DYNAMIC,
    MAX_STATIC,
    MAX_STRING,
    MAX_TAG_NAME,
    MAX_USED_TAGS,
    MAY_NOT_WORK,
    NOT_USED,
    PANEL_TYPE_AT,
    PANELS,
    TYPES,
    WRITTEN_TYPES,
    data_type_property,
    ea9_record,
    micro_record,
    only_fill_hides,
    order_kept,
    overlaps,
    refusals,
    shared_places,
    title_problem,
    without_refused,
)
from ._micro_alarms import (
    MicroAlarm,
    alarm_problems,
    alarm_tags,
    all_alarms,
    comparisons,
    read_alarms,
    tags_with,
    with_alarms,
)
from ._micro_messages import (
    MicroMessage,
    add_messages,
    all_messages,
    message_problems,
    read_messages,
)
from ._object import ProjectContents, StyledObject, Unread, get_field, held, with_fields
from ._panels import PANEL_EA3_4IN, PANEL_EA3_6IN, PanelSize
from ._records import ObjectRecord, ScreenRecord, parse_project
from ._rect import Rect
from ._schema import FontRef, Names, TagRef
from ._source import tag_database
from ._values import character_problem, shown, some_of
from .kinds import CLASSES
from .objects import RawObject, Screen, ScreenObject
from .project import (
    _DATABASE,
    _FIRST_SYSTEM_TAG,
    _PICTURES,
    _build,
    _count_uses,
    _extra_problems,
    _fitted,
    _font_problems,
    _object_problems,
    _replace_file,
    _screen_problems,
    _tag_names,
    _tag_problems,
    _warn_about_tags,
    check_panels,
    panel_contents,
)

if TYPE_CHECKING:
    from .build import _Panel

__all__ = ["Loss", "MicroAlarm", "MicroMessage", "ScreenProject", "read_micro", "write_micro"]

Click = Literal["serial", "ethernet"]
_ALARMS = 1  # The section that ends with the alarms.

# The protocol of the CLICK, and the blank project with it. devtools/micro_base.py makes the files.
_CLICKS: dict[str, tuple[int, str]] = {
    "serial": (107, "base_ea3_t4cl.mgp.gz"),
    "ethernet": (CLICK_PROTOCOL, "base_ea3_t4cl_ethernet.mgp.gz"),
}
_PROTOCOLS = {protocol for protocol, _ in _CLICKS.values()}
_NAMED_PANELS = {
    "PANEL_EA3_4IN": PANEL_EA3_4IN,
    "PANEL_EA3_4IN.portrait": PANEL_EA3_4IN.portrait,
    "PANEL_EA3_6IN": PANEL_EA3_6IN,
    "PANEL_EA3_6IN.portrait": PANEL_EA3_6IN.portrait,
}
_PAGES = {Rect(0, 0, size.width, size.height): name for name, size in _NAMED_PANELS.items()}


@dataclass(frozen=True)
class Loss:
    """A part of a project file that `write_micro` would not write again, or that `move_screens` changes.

    `kind` is the type of the object, or what else the loss is about, such as ``Tag`` or ``Panel``. `name`
    is its name. `screen` is the number of its screen, or None. `setting` is the field, or the editor's
    name of a setting without a field. `value` is the value of the field, or the value in the file if no field
    can hold it. In the file, a delay is a place in a list and not a number of seconds. `setting` is None
    if the loss is about the whole thing, or if `reason` names the fields.

    `note` is True if `move_screens` moves the screens in spite of the loss. Only the look changes then, or
    there is something to set or check in C-more. In the result of `read_micro`, it is True for a setting that
    has no effect in C-more Micro, for a text display without a trigger, and for a tag whose text can be too
    long for its object.
    """

    screen: int | None
    kind: str
    name: str | None
    reason: str
    setting: str | None = None
    value: object = None
    note: bool = False

    def __str__(self) -> str:
        where = "" if self.screen is None else f"Screen {self.screen}, "
        named = "" if self.name is None else f" {self.name!r}"
        what = "" if self.setting is None else f"{self.setting} is {shown(self.value)}. "
        return f"{'Note: ' if self.note else ''}{where}{self.kind}{named}: {what}{self.reason}"


@dataclass(frozen=True)
class ScreenProject:
    """The screens and the tags of a project file.

    `panel` is the size of the panel. `click` says how the CLICK is connected, as `write_micro` accepts it.
    It is None if the PLC is not a CLICK. `screens` are in the order of their numbers. `tags` has the tags
    of the user by name, with the device and the protocol of the file. `losses` lists what `write_micro`
    would not write again. In the result of `move_screens`, it lists what differs from the old project.
    `model` is the name of the panel, such as ``EA3-T4CL``, if it is a color panel of the EA3 series. Otherwise
    it is None. `messages` has the messages of the project by number. It also has those that `write_micro`
    refuses, such as a text with a degree sign, and `losses` names them. `alarms` has the alarms in the order of
    their priority. It has those that `write_micro` refuses too.
    """

    panel: PanelSize
    click: Click | None
    screens: tuple[Screen, ...]
    tags: dict[str, Tag]
    losses: tuple[Loss, ...]
    model: str | None = None
    messages: dict[int, MicroMessage] = field(default_factory=dict)
    path: Path | None = field(default=None, compare=False)
    alarms: tuple[MicroAlarm, ...] = ()


def read_micro(path: str | Path) -> ScreenProject:
    """Return the screens and the tags of the `.mgp` project at *path*.

    `write_script` makes a Python script from the result. A script reads only the tags with this function.

    The screens have the same dataclasses that you write by hand::

        old = read_micro("line3.mgp")
        for loss in old.losses:
            print(loss)
        write_micro(
            "copy.mgp", old.screens, old.tags, click=old.click, messages=old.messages, alarms=old.alarms
        )

    Each setting of an object is in its field, in its `extra`, or in `losses`. EA1-PGM leaves out a setting
    that has its default. The field is then None, except in these fields, which get the default itself:

    - The `screen` of a `ChangeScreen` is 1.
    - `total_digits` is 3, and `keypad` is 11401.
    - `range.minimum` is 0 if the limits are on.
    - The `button_count` of a selector is 2.
    - The font of a text from a tag is KOYO6x8LO.
    - The `add_amount` and the `subtract_amount` of an `up_down` are 1, and its `data_type` is `"signed"`. Its
      `rollover` is always False, and its `write_tag` is always its `read_tag`.

    The limits of a `NumericEntry` are on only if `range.enabled` is True. EA1-PGM also saves a
    `range.maximum` for an entry whose limits are off.

    A field is also None, or False for a flag, if it cannot hold what the file has. The file can have a
    number outside the limits of the field, or the same setting with two values. `losses` then has each value,
    and `write_micro` refuses the object. If the file has a setting twice with one value, the field has it.

    A setting without an effect in C-more Micro is a `Loss` with `note`, and the object does not have it.
    `write_micro` writes the object without it. These objects can have one:

    - An `up_down`: the tag that it writes, and a text on an object with two buttons.
    - A bar: scaling, blinking, a start in the middle, and a second color of the bar or of its track.
    - A gauge: the tag of a band.

    The `screen` of a `ChangeScreen` is None if the button goes to the previous screen, for example.
    `losses` says what the button does. `write_micro` refuses the button until you remove it.

    The tag of a text can hold more characters than the object shows. The object then has the number that it shows
    in `longest_text`, because `write_micro` refuses the object without it. `losses` has a note.

    `write_micro` refuses a text display that shows its text only while a tag has a value. The loss names the
    condition that you can use instead.

    Each object also has in `unread` what its fields could not hold, so that `move_screens` knows it for a
    copy of the object too.

    An object is a `RawObject` if pycmore has no dataclass for its type in C-more Micro. The type then has
    the name from the file, such as ``TxScrollText``. The objects of a group are on the screen without the
    group.

    `losses` also names what the project has besides screens, tags, messages and alarms, such as pictures, and
    a tag that pycmore cannot hold. It does not name these, because they say nothing about the project:

    - The area inside the frame of an object, which EA1-PGM calculates.
    - The position of a control among the others, if the order is that of the screen. `write_micro`
      numbers them again.
    - The switch of the range of a bar, because the range always counts. The center and the radius of a gauge,
      because EA1-PGM calculates them.
    - The off color and the off effect of a rectangle or a circle. EA1-PGM has no bit for them.
    - The label of a screen button that does not show it.
    - A flag that is off. EA1-PGM leaves it out.
    - GOTOSCREEN with the value 3. The button then goes to the screen in `screen`, as it does without it.
    - The version, the dates and the folder of the file.

    `losses` also names what `write_micro` refuses of a single object. Examples are a font that C-more Micro
    does not ship, limits without a maximum, and an object that starts left of the panel or above it. It
    does not name what `write_micro` refuses of a tag or of a whole screen, such as two objects that
    overlap or have the same name. `write_micro` then raises an error with the names.

    Raises:
        ValueError: The file is not an `.mgp` project that pycmore can read. The message names the file.
        JetError: This is not Windows, or the Jet database of the tags cannot be read. The message names
            the file.
        OSError: The file cannot be read.
    """
    path = Path(path)
    try:
        project = parse_project(path.read_bytes(), MICRO)
        first = project.sections[0]
        assert first is not None  # parse_project checked it.
        fonts, _ = _read_list(first)
        panel_type = struct.unpack_from("<H", first, PANEL_TYPE_AT)[0]
        if panel_type not in PANELS:
            raise ValueError(f"pycmore does not know its panel, which has the type {panel_type}.")
        if sys.platform != "win32":
            raise JetError(
                "read_micro works only on Windows, because an .mgp file holds its tags in a Jet "
                "database."
            )
        with tag_database(project.sections[_DATABASE]) as database:
            known_tables = ("Device", "Tag", "Message")
            tables = [name for name in database.table_names() if name not in known_tables]
            counted = [f"SELECT COUNT(*) FROM [{name}]" for name in tables]
            devices, rows, texts, *counts = database.query_many(
                [_DEVICES, _QUERIES["Tag"], _QUERIES["Message"], *counted]
            )
        click, click_losses = _read_click(devices)
    except (ValueError, struct.error) as error:
        raise ValueError(f"pycmore cannot read {path}: {error}") from error
    except JetError as error:
        raise JetError(
            f"pycmore cannot read the tags of {path}: {error}", nothing_written=True
        ) from error
    width, height = PANELS[panel_type]
    losses = []
    if panel_type not in WRITTEN_TYPES.values():
        reason = "write_micro does not write for this panel."
        if written := COLOR_PANELS.get(WRITTEN_TYPES.get((width, height), -1)):
            reason = f"write_micro writes for an {written} instead."
        losses.append(Loss(None, "Panel", f"{width} x {height}", reason))
    losses += click_losses
    tags, tag_names, tag_losses = _read_tags(rows, devices)
    sections, blank = list(project.sections), list(_base(click or "serial").sections)
    alarms, found = _read_alarms(sections, blank, tag_names, tags)
    losses += found
    losses += _section_losses(sections, blank)
    for name, count in zip(tables, counts, strict=True):
        if count.rows[0][0]:
            reason = f"pycmore does not read this table. Its number of rows is {count.rows[0][0]}."
            losses.append(Loss(None, "Table", name, reason))

    messages, lost = read_messages(texts.dicts())
    losses += [
        Loss(None, "Message", name, reason, column, value) for name, column, value, reason in lost
    ]
    losses += tag_losses
    known = {entry.number: font for entry in fonts if (font := _entry_font(entry)) is not None}
    unread_fonts = {
        entry.number: f"{entry.name!r} with the character set {entry.charset}"
        for entry in fonts
        if entry.number not in known
    }

    names: Names = {"tags": tag_names, "fonts": known, "pictures": {}}
    contents = ProjectContents(tags, {screen.number for screen in project.screens}, micro=True)
    read = partial(_read_object, names=names, contents=contents, unread_fonts=unread_fonts)
    panel = next(
        (size for size in _NAMED_PANELS.values() if (size.width, size.height) == (width, height)),
        PanelSize(width, height, micro=True),
    )
    screens = []
    for record in sorted(project.screens, key=lambda screen: screen.number):
        screen, found = _read_screen(record, read)
        screens.append(replace(screen, panel=panel))
        losses += found
    model = COLOR_PANELS.get(panel_type)
    return ScreenProject(
        panel, click, tuple(screens), tags, tuple(losses), model, messages, path=path, alarms=alarms
    )


_DEVICES = "SELECT * FROM [Device] ORDER BY [DeviceID]"
_DEVICE_COLUMNS = ("DeviceID", "DeviceName", "Protocol")


def _empty(row: Mapping[str, Any], columns: Iterable[str]) -> str | None:
    """Return the first of *columns* that is NULL in *row*, or None."""
    return next((column for column in columns if row.get(column) is None), None)


def _whole(devices: Table) -> Table:
    """Return *devices* without the rows that have NULL in one of `_DEVICE_COLUMNS`."""
    pairs = zip(devices.rows, devices.dicts(), strict=True)
    return replace(
        devices, rows=tuple(row for row, cells in pairs if not _empty(cells, _DEVICE_COLUMNS))
    )


def _read_tags(rows: Table, devices: Table) -> tuple[dict[str, Tag], dict[int, str], list[Loss]]:
    """Return the tags of the user by name, the name of each tag by its number, and the losses.

    The names include the system tags, because an object can use one. A name that two tags have belongs to
    the first one. Otherwise an object with the second tag would use the address of the first.
    """
    by_id = devices_from_table(_whole(devices))
    tags: dict[str, Tag] = {}
    names: dict[int, str] = {}
    taken: set[str] = set()
    losses = []
    for row in rows.dicts():
        number, name, tag = row["TagID"], row["TagName"], None
        usable = bool(name) and character_problem(name) is None
        first = usable and name.casefold() not in taken
        if first and number is not None:
            taken.add(name.casefold())
            names[number] = name
        if number is not None and number >= _FIRST_SYSTEM_TAG:
            continue
        # EA1-PGM can save an internal tag without an address.
        device = by_id.get(row["DeviceID"])
        internal = device is not None and device.name == INTERNAL_DEVICE
        unused = {"Ref", "MemoryType", "Address"} if internal else {"Ref"}
        if column := _empty(row, (key for key in row if key not in unused)):
            reason = f"the database has no value for its {column}"
        elif not usable:
            reason = "its name is empty or has a character that pycmore cannot write"
        elif not first:
            reason = "another tag has the same name. Case does not count"
        else:
            tag, reason = tag_from_row(row, by_id)
        if tag is None:
            losses.append(Loss(None, "Tag", name, f"It is not in tags, because {reason}."))
        else:
            tags[name] = tag
    return tags, names, losses


def _read_click(devices: Table) -> tuple[Click | None, list[Loss]]:
    """Return how the CLICK of the project is connected, and what `write_micro` changes of it."""
    found = devices.dicts()
    losses = [
        Loss(None, "Device", row.get("DeviceName"), "The database has no value there.", column)
        for row in found
        if (column := _empty(row, _DEVICE_COLUMNS))
    ]
    plcs = [row for row in _whole(devices).dicts() if row["DeviceName"] != INTERNAL_DEVICE]
    click: Click | None = None
    for row in plcs:
        name, protocol = str(row["DeviceName"]), int(row["Protocol"])
        kinds = [kind for kind in get_args(Click) if _CLICKS[kind][0] == protocol]
        if len(plcs) > 1 or not kinds:
            reason = "write_micro writes one PLC, and it must be a CLICK."
            losses.append(Loss(None, "PLC", name, reason, "Protocol", protocol))
            continue
        click = kinds[0]
        for column, own in _base_plc(click).items():
            if column != "DeviceName" and row.get(column) != own:
                reason = f"write_micro writes {shown(own)}. Set it again in the Panel Manager of EA1-PGM."
                losses.append(Loss(None, "PLC", name, reason, column, row.get(column)))
    return click, losses


@lru_cache(maxsize=2)
def _base_plc(click: Click) -> dict[str, Any]:
    """Return the row of the PLC in the base for *click*."""
    with tag_database(_base(click).sections[_DATABASE]) as database:
        rows = database.query(_DEVICES).dicts()
    return next(row for row in rows if row["DeviceName"] == PLC_DEVICE)


def _read_alarms(
    sections: list[bytes | None],
    blank: list[bytes | None],
    names: Mapping[int, str],
    tags: Mapping[str, Tag],
) -> tuple[tuple[MicroAlarm, ...], list[Loss]]:
    """Return the alarms in *sections*, and the losses. Remove the alarms from *sections* and *blank*.

    *blank* are the sections of a blank project. If pycmore cannot read the alarms, both stay as they are.
    """
    own, base = sections[_ALARMS], blank[_ALARMS]
    assert base is not None  # The base has it.
    read = None if own is None else read_alarms(own, base, names, tags)
    empty = read_alarms(base, base, {}, {})
    if own is None or read is None or empty is None:
        reason = "pycmore cannot read the alarms of the project."
        return (), [Loss(None, "Alarms", None, reason)]
    sections[_ALARMS], blank[_ALARMS] = own[: read.start], base[: empty.start]
    losses = [
        Loss(None, "Alarm", str(lost.number), lost.reason, lost.setting, lost.value, lost.note)
        for lost in read.losses
    ]
    return read.alarms, losses


def _section_losses(
    sections: Sequence[bytes | None], base: Sequence[bytes | None]
) -> Iterator[Loss]:
    """Yield a loss for each section of a file that differs from that of the blank project *base*."""
    for number, (own, blank) in enumerate(zip(sections, base, strict=True)):
        if number == _DATABASE or _undecoded(number, own) == _undecoded(number, blank):
            continue
        name = (own or blank or b"")[:8].decode("latin-1").strip()
        reason = "pycmore cannot read the pictures of the project."
        if number != _PICTURES:
            reason = "It has bytes that pycmore does not decode, and they are not those of a blank project."
        yield Loss(None, "Section", name, reason)


def _undecoded(number: int, section: bytes | None) -> bytes:
    """Return the bytes of section *number* that nothing else in this module reads.

    It leaves out the version of the program and the date in the head of the section, and the folder at the
    end of the first one. In the first section, it also leaves out a number that depends on the KOYO fonts of the
    project. EA1-PGM writes it again when it saves.
    """
    section = section or b""
    if number:
        return section[:10] + section[12:52] + section[60:]
    _, at = _read_list(section)
    for _ in range(2):  # The numbers of the screens, and the protocols.
        at += 2 + 2 * int.from_bytes(section[at : at + 2], "little")
    # Byte 60 is the panel, 65 the protocol and 70 the font list. The folder follows after 96 bytes.
    return (
        section[:10] + section[12:52] + section[62:65] + section[66:70] + section[at + 4 : at + 96]
    )


def blank_head(head: bytes | None) -> bool:
    """Return True if *head*, that of a screen, has only what a blank screen or any project of EA1-PGM can have.

    It leaves out the version at byte 10 and the date at byte 293. Bytes 14 and 15 are 5 and 0 in the samples of
    EA1-PGM 4.0. From byte 55, each fourth byte is 0 or 1. Nobody knows what they mean, but the projects of EA1-PGM
    have other ones on almost every screen.
    """

    def rest(head: bytes) -> bytes:
        return (
            head[:10]
            + head[12:14]
            + bytes(b for n, b in enumerate(head[16:293], 16) if n < 55 or n % 4 != 3)
        )

    return head is None or rest(head) == rest(_base("serial").screens[0])


def _read_screen(
    record: ScreenRecord,
    read: Callable[[ObjectRecord], tuple[ScreenObject, list[Loss]]],
) -> tuple[Screen, list[Loss]]:
    """Return the screen of *record* and its losses. *read* does the same for an object."""
    objects: list[ScreenObject] = []
    losses: list[Loss] = []
    pressed = []

    def add(records: Iterable[ObjectRecord]) -> None:
        for item in records:
            if item.children is not None:
                losses.append(
                    Loss(
                        None, item.type_name, item.name, "Its objects are on the screen without it."
                    )
                )
                add(item.children)
                continue
            obj, found = read(item)
            objects.append(obj)
            losses.extend(found)
            if isinstance(obj, StyledObject) and obj.PRESSABLE:
                pressed.append(item)

    add(record.objects)
    if not order_kept(pressed):
        reason = (
            "Their Tab Index has another order than the screen. write_micro numbers them in the order "
            "of the screen."
        )
        losses.append(Loss(None, "Controls", None, reason))
    screen = Screen(
        record.number,
        record.title,
        tuple(objects),
        head=record.head,
        settings=record.settings,
        note=record.note,
    )
    return screen, [replace(loss, screen=record.number) for loss in losses]


def _read_object(
    record: ObjectRecord,
    *,
    names: Names,
    contents: ProjectContents,
    unread_fonts: Mapping[int, str],
) -> tuple[ScreenObject, list[Loss]]:
    """Return the object of *record* and its losses.

    *names* has the name of each tag and each font by its number. *contents* has the tags and the screens
    of the project. *unread_fonts* describes the fonts that a `Font` cannot hold.
    """
    names_in_ea9 = (name for name, kind in TYPES.items() if kind.name == record.type_name)
    cls = CLASSES.get(next(names_in_ea9, ""))
    obj, lost = None, ()
    if cls is not None:
        translated, lost = ea9_record(record, cls)
        obj = _object(translated, names)
    if not isinstance(obj, StyledObject):
        reason = "pycmore cannot read this type, so it is a RawObject."
        if cls is not None:
            reason = "It has no valid name, size or number of digits, so it is a RawObject."
        # With the name from the file, nobody takes it for the EA9 type of that name.
        raw = RawObject(replace(record, type_name=MICRO.prefix + record.type_name))
        return raw, [Loss(None, record.type_name, record.name, reason)]

    paths = {prop.id: prop.path for prop in obj.SETTINGS}

    unused = TYPES[type(obj).__name__].same_as
    tag_ids = {prop.id for prop in obj.SETTINGS if isinstance(prop.rule, TagRef)}

    def loss(key: int, value: object, reason: str) -> Loss:
        setting = paths.get(key) or obj.setting_name(key) or f"{key:#06x}"
        note = key in unused or reason == NOT_USED
        return Loss(None, type(obj).__name__, obj.name, reason, setting, value, note=note)

    def unread(key: int, value: object, reason: str) -> Unread:
        has = get_field(obj, paths[key]) if key in paths else None
        lacks = loss(key, value, reason)
        return Unread(lacks.setting or "", value, reason, has, lacks.note)

    # The tag that an object does not use has a name, and its number says nothing to the user.
    told = [
        (
            item.id,
            names["tags"].get(item.value, item.value) if item.id in tag_ids else item.value,
            why,
        )
        for item, why in lost
    ]
    losses = [loss(*each) for each in told]
    # What the fields lack. A setting without a field can be in `extra` instead.
    kept = [unread(*each) for each in told]
    obj, without_effect = _without_unused(replace(obj, micro=True))
    obj, notes = obj.as_read(contents)
    without_effect += notes
    for path, value, reason in without_effect:
        losses.append(Loss(None, type(obj).__name__, obj.name, reason, path, value, note=True))
        kept.append(Unread(path, value, reason, held(obj, path), no_effect=True))
    if (written := data_type_property(obj, contents.tags)) is not None:
        found = {item for item in record.properties if item.id == written.id}
        if found == {written}:
            obj = replace(obj, extra=tuple(item for item in obj.extra if item != written))
        elif not found:
            reason = f"write_micro writes {written.value}, the number for the data type of the tag."
            losses.append(loss(written.id, None, reason))
            kept.append(unread(written.id, None, reason))
    rules = {prop.id: prop.rule for prop in obj.SETTINGS}
    counts = Counter(item.id for item in obj.extra)
    for item in obj.extra:
        value: Any = item.value
        rule = rules.get(item.id)
        reason = "No field can hold it."
        if rule is None:
            alone = replace(obj, extra=(item,))
            refusal = next((r for r in refusals(alone) if r.value is item), None)
            if refusal is not None and refusal.path is None:
                losses.append(loss(item.id, value, refusal.reason))
                continue
            problems = _extra_problems("", alone, micro=True)
            if refusal is None and counts[item.id] == 1 and not list(problems):
                continue  # `write_micro` writes it as it is.
            if (told := obj.extra_reason(item, names["tags"], contents)) is not None:
                losses.append(loss(item.id, *told))
                kept.append(Unread(losses[-1].setting or "", *told, has=item))
                continue
        if counts[item.id] > 1:
            reason = "The file has more than one value for this setting."
        elif isinstance(rule, FontRef):
            reason = "The project has no font with this number."
            if value in unread_fonts:
                reason = f"The font is {unread_fonts[value]}, and pycmore cannot write it."
        elif isinstance(rule, TagRef):
            reason = "The project has no tag with this number, or pycmore cannot use its name."
        if rule is not None and value != get_field(obj, paths[item.id]):
            kept.append(unread(item.id, value, reason))
        losses.append(loss(item.id, value, f"{reason} It is in extra, and write_micro refuses it."))
    refused = {r.path: (r.value, r.reason) for r in refusals(replace(obj, extra=()))}
    for path, rule, font in obj.items():
        if isinstance(rule, FontRef) and MICRO_FONTS.missing(font):
            refused[path] = font, "C-more Micro does not ship this font."
    for path, (value, reason) in refused.items():
        reason = f"write_micro refuses it. {reason}"
        losses.append(Loss(None, type(obj).__name__, obj.name, reason, path, value))
    if (accepted := _without_refusals(obj, fitted=False)) is not None:
        losses += [
            Loss(None, type(obj).__name__, obj.name, f"write_micro refuses it: {problem}")
            for problem in _object_problems(accepted, contents)
        ]
    return replace(obj, unread=tuple(kept)) if kept else obj, losses


_OF_A_TEXT = {"text", "alignment", "text_blink"}


def _without_unused(obj: StyledObject) -> tuple[StyledObject, list[tuple[str, object, str]]]:
    """Return *obj* without a text that it does not show, and the path, the value and the reason of each.

    An old project can have such a text, such as on an `up_down` that got two buttons later. Any other
    setting that `StyledObject.ignored` names stays, because it can say what the author wanted, such as a
    password.
    """
    found, blank = [], type(obj)(obj.name, obj.rect)
    for path, reason in obj.ignored().items():
        value, usual = (
            get_field(each, path) if path.rpartition(".")[2] in _OF_A_TEXT else None
            for each in (obj, blank)
        )
        if value not in (None, usual):
            found.append((path, value, f"It has no effect, because {reason}"))
    fields = {path: get_field(blank, path) for path, _, _ in found}
    return with_fields(obj, fields), found


def write_micro(
    path: str | Path,
    screens: _Panel | Iterable[Screen],
    tags: Mapping[str, Tag] | Iterable[Tag] | None = None,
    *,
    click: Click,
    messages: Mapping[int, MicroMessage | str] | Iterable[MicroMessage] | None = None,
    alarms: Iterable[MicroAlarm] | None = None,
) -> None:
    """Write a project with *screens* to *path*, an `.mgp` file for an EA3-T4CL or an EA3-T6CL:

        write_micro("conveyor.mgp", hmi, click="ethernet")

    *screens* is the `hmi` of a `panel` block with `PANEL_EA3_4IN`, `PANEL_EA3_6IN` or the `portrait` of one
    of them, and the project gets its tags too. *tags* is that of `write_ea9`. You can also pass the screens
    without the `hmi`, and then *tags* needs all tags.

    The project is for the panel in the `panel` field of the screens, and all of them must have the same one.
    Screens from a `panel` block and from `read_micro` have it. If you make a `Screen` yourself, pass it.

    The project has one PLC, a CLICK. *click* says how it is connected: ``"serial"`` or ``"ethernet"``. A tag is
    an internal tag or a tag of that CLICK. The `device_name` of these tags is the name of the CLICK in the
    project, and all of them must have the same one. Without such a tag, the name is `DEV001`. The
    `protocol_id` of a tag of the CLICK can be 107 (serial) or 113 (Ethernet). The project gets the tag with
    the protocol of *click*.

    *messages* has the messages that a `text_lookup` shows, by number, such as ``{1: "Idle", 2: "Running"}``.
    `MicroMessage` also sets the font and the color of a message. For a number without a message, the
    simulator of an EA3-T4CL showed an empty object. `write_micro` refuses a message that a C-more Micro would
    not show in full.

    If you import the project into another one, tick Message Database only if that project has no message
    with the same number. EA1-PGM 4.51 gives such a message a number after the highest one, and says nothing.
    The operator then sees a wrong text. Delete the old message first, or choose another number.
    ``read_micro("old.mgp").messages`` has the numbers of that project.

    *alarms* is a list of up to 16 `MicroAlarm`, such as
    ``[MicroAlarm("Tank full", when("Tank_Level", ">=", 90), backlight="yellow")]``. The first one has the
    highest priority. If a condition has a `Tag` that is not in *tags*, the project gets that tag too. If you
    import the project into another one, EA1-PGM 4.51 leaves the alarms behind. Type them into its Alarm Control
    Setup.

    This function refuses what `write_ea9` refuses. It also refuses these:

    - An object type, a setting, a value or a font that C-more Micro does not have.
    - A press delay or a release delay. EA1-PGM does not show them, so nobody knows what a
      panel does with them.
    - An object that covers another one, unless it has a ``visible=`` that the other one does not have. EA1-PGM
      warns that overlapping objects may not work on the panel. So you get a warning if both can show at the
      same time. A shape without a fill or a condition, such as the frame of a `group`, may lie behind any
      object.
    - A screen without a title, or with a title of more than 32 characters.
    - A tag name of more than 40 characters, and a string tag for more than 40 characters.
    - More than 2046 tags that a screen or an alarm uses.
    - A screen with more than 255 texts and shapes, or more than 64 other objects.
    - A message with a number above 255, or with a text that is longer than 128 characters or has other
      characters than those of ASCII.
    - An alarm with a text of more than 21 characters, or with a tag that is not of the type Discrete,
      Unsigned_int_16 or BCD_int_16.

    An object can extend past the right or the lower edge of the panel, and EA1-PGM 4.51 does not draw that
    part.

    It does not check whether the tags fit in the 32 KB that C-more Micro has for them. The help of EA1-PGM counts
    18 bytes for an internal Discrete tag, so about 1820 of them fill it.

    The project has each tag name in capitals, as EA1-PGM requires. An import of its screens then finds the tags
    of your project. Your code can use small letters.

    The project has the IP address of a blank project. Set the address of your CLICK in the Panel Manager of
    EA1-PGM.

    pycmore calculates three settings that EA9 does not have or does not need. They are the order of the
    objects that an operator can press, the data type of a number, and the page color of a screen.

    As in `write_ea9`, a condition of `when` on a Discrete tag becomes equal to 1 or equal to 0.

    This function replaces a file that is already at *path* without asking. If it raises, it writes no
    file, and the old file stays as it was.

    Raises:
        TypeError: An item of *screens* is not a `Screen`, an item of *tags* is not a `Tag`, an item of
            *messages* is not a `MicroMessage`, or an item of *alarms* is not a `MicroAlarm`.
        ValueError: *click* is not valid, a screen has no panel, the screens are for different panels or
            for a panel that pycmore does not write for, or the project is not valid. Each line of the
            message names one problem, with its screen and object or its tag.
        RuntimeError: This is not Windows and there are tags or messages, or the Jet database refused them, or
            it does not hold them as they were passed.
        OSError: The file cannot be written.
    """
    path = Path(path)
    if path.suffix.lower() != ".mgp":
        raise ValueError(f"{path.name!r} does not end in .mgp. EA1-PGM opens no other name.")
    if not isinstance(click, str) or click not in _CLICKS:
        raise ValueError(f"click is {shown(click)}. Pass 'serial' or 'ethernet'.")
    screens, tags = panel_contents(screens, tags, micro=True)
    alarms = all_alarms(alarms)
    pages = unique_records(screens, Screen, lambda screen: screen.number, "number")
    check_panels(pages.values(), micro=True)
    records = {
        name: _with_protocol(tag, CLICK_PROTOCOL)
        for name, tag in tags_with(_unique_tags(tags), alarms).items()
    }
    written_messages = all_messages(messages).values()
    device = _Device(_click_name(records))
    if problems := device.problems():
        raise ValueError("\n".join(problems))
    if (records or written_messages) and sys.platform != "win32":
        raise JetError(
            "write_micro can write tags and messages only on Windows, because an .mgp file holds them in a Jet "
            "database.",
            nothing_written=True,
        )
    system = _system_tags(click) if records else {}
    whole = tuple(pages.values())
    _check(whole, records, system, written_messages, alarms)
    _warn_about_tags(
        whole, records, [(call, *compared) for call, compared in comparisons(alarms, records)]
    )
    _warn_about_places(whole)
    contents = ProjectContents(records, set(pages), micro=True)
    fitted = tuple(_fitted(screen, contents) for screen in whole)
    if fitted != whole:
        _check(fitted, records, system, fitted=True)
    size = whole[0].panel
    assert size is not None  # check_panels checked it.
    base = _for_panel(_base(click), WRITTEN_TYPES[size.width, size.height])
    protocol, _ = _CLICKS[click]
    written = {
        name: replace(_with_protocol(tag, protocol), tag_name=_capitals(name))
        for name, tag in records.items()
    }
    project = _build(
        base,
        fitted,
        written,
        click=replace(device, protocol=protocol),
        form=MICRO,
        convert=lambda screen, record: _converted(screen, record, records),
        also_used=alarm_tags(alarms),
    )
    sections = list(project.sections)
    database = sections[_DATABASE]
    assert database is not None  # The base has it.
    sections[_DATABASE] = add_messages(database, written_messages)
    attributes = sections[_ALARMS]
    assert attributes is not None  # The base has it.
    # `_build` gives the tags these numbers.
    numbers = {name: number for number, name in enumerate(written, 1)}
    sections[_ALARMS] = with_alarms(attributes, alarms, written, numbers)
    project = replace(project, sections=tuple(sections))
    _replace_file(path, format_container(project, MICRO))


def _base(click: str) -> Container:
    file = Path(__file__).with_name(_CLICKS[click][1])
    return parse_container(gzip.decompress(file.read_bytes()), MICRO)


def _for_panel(base: Container, panel_type: int) -> Container:
    """Return *base* for the panel *panel_type*. A project names its panel only in these two bytes."""
    first, *others = base.sections
    assert first is not None  # The base has it.
    first = first[:PANEL_TYPE_AT] + struct.pack("<H", panel_type) + first[PANEL_TYPE_AT + 2 :]
    return replace(base, sections=(first, *others))


@lru_cache(maxsize=2)
def _system_tags(click: str) -> dict[str, str]:
    """Return the names of the tags that the base for *click* has, keyed by the name without case."""
    return _tag_names(_base(click))


def _capitals(name: str) -> str:
    """Return *name* in the capitals that EA1-PGM gives a tag name, also an ``É`` for an ``é``.

    A letter whose capital is not one letter of cp1252, such as ``ß``, stays. Nobody has tried it in EA1-PGM.
    """
    return "".join(
        letter.upper() if len(letter.upper().encode("cp1252", "ignore")) == 1 else letter
        for letter in name
    )


class _Device(Device):
    """The CLICK of a project for C-more Micro. The base already has it, with the protocol of the project."""

    def statements(self) -> list[Statement]:
        """Return what gives the CLICK of the base the name of this one."""
        if self.name == PLC_DEVICE:
            return []
        sql = "UPDATE [Device] SET [DeviceName] = ? WHERE [DeviceName] = ?"
        return [Statement(sql, [Param("VarWChar", name) for name in (self.name, PLC_DEVICE)])]


def _click_name(tags: Mapping[str, Tag]) -> str:
    """Return the device name of the CLICK that *tags* belong to."""
    others = {
        f"{tag.device_name!r} with the protocol {tag.protocol_id}"
        for tag in tags.values()
        if not tag.is_internal and tag.protocol_id and not _on_click(tag)
    }
    if others:
        raise ValueError(
            f"There are tags of the PLC {' and '.join(sorted(others))}, which is not a CLICK. write_micro writes "
            "only tags of a CLICK, with the protocol 107 (serial) or 113 (Ethernet). Pass tags with the same names "
            "and the addresses of your CLICK."
        )
    found = sorted({tag.device_name for tag in tags.values() if _on_click(tag)})
    if len(found) > 1:
        raise ValueError(
            f"The tags belong to the CLICKs {', '.join(map(repr, found))}. write_micro writes a project with one "
            "CLICK. Give all tags the same device_name, or write a project for each CLICK."
        )
    return found[0] if found else PLC_DEVICE


def _on_click(tag: Tag) -> bool:
    return not tag.is_internal and tag.protocol_id in _PROTOCOLS


def _with_protocol(tag: Tag, protocol: int) -> Tag:
    """Return *tag* with *protocol* if it is a tag of a CLICK, on either connection."""
    return replace(tag, protocol_id=protocol) if _on_click(tag) else tag


def _check(
    screens: tuple[Screen, ...],
    tags: Mapping[str, Tag],
    system: Mapping[str, str],
    messages: Iterable[MicroMessage] = (),
    alarms: Sequence[MicroAlarm] = (),
    *,
    fitted: bool = False,
) -> None:
    """Raise `ValueError` with every problem of the project.

    *fitted* says that the objects of *screens* come from `StyledObject.fitted`.
    """
    kept = []
    for screen in screens:
        found = [
            obj
            if isinstance(obj, RawObject)
            else _without_refusals(replace(obj, micro=True), fitted)
            for obj in screen.objects
        ]
        kept.append(replace(screen, objects=tuple(obj for obj in found if obj is not None)))
    uses = _count_uses(kept)
    uses.update(alarm_tags(alarms))
    problems = [
        *_tag_problems(tags, uses, system, _Device(_click_name(tags))),
        *_limit_problems(tags, uses),
        *_screen_problems(kept, tags, micro=True),
        *_font_problems(kept, MICRO_FONTS),
        *_micro_problems(screens, fitted),
        *message_problems(messages),
        *alarm_problems(alarms, tags),
    ]
    if problems:
        raise ValueError("\n".join(problems))


def _without_refusals(obj: StyledObject, fitted: bool) -> StyledObject | None:
    """Return *obj* without the settings that `_micro_problems` refuses, or None if it refuses *obj*.

    The rules of `write_ea9` for them can give advice that is wrong for C-more Micro, such as to set a
    password after the import.
    """
    found = list(refusals(obj, fitted=fitted))
    if any(r.path is None for r in found):
        return None
    refused = [r.value for r in found if r.path == "extra"]
    left = tuple(prop for prop in obj.extra if prop not in refused)
    return replace(without_refused(obj, found), extra=left)


def _limit_problems(tags: Mapping[str, Tag], uses: Mapping[str, int]) -> Iterator[str]:
    """Yield a problem for each limit of the tags in C-more Micro."""
    for name, tag in tags.items():
        if len(name) > MAX_TAG_NAME:
            yield (
                f"Tag {name!r}: its name has {len(name)} characters. The most in C-more Micro is "
                f"{MAX_TAG_NAME}."
            )
        if tag.data_type == TagDataType.ASCII_STRING and tag.data_count > MAX_STRING:
            yield (
                f"Tag {name!r}: data_count is {tag.data_count}. A string has at most {MAX_STRING} "
                "characters in C-more Micro."
            )
    if len(uses) > MAX_USED_TAGS:
        yield (
            f"The screens and alarms use {len(uses)} tags. The most in a project for C-more Micro is "
            f"{MAX_USED_TAGS}."
        )


def _micro_problems(screens: Iterable[Screen], fitted: bool) -> Iterator[str]:
    """Yield a problem for each thing of *screens* that C-more Micro does not have."""
    for screen in screens:
        where = f"Screen {screen.number} {screen.title!r}"
        if reason := title_problem(screen.title):
            yield f"{where}: {reason}"
        counts: Counter[bool] = Counter()
        for obj in screen.objects:
            if isinstance(obj, RawObject):  # `_screen_problems` refuses it.
                continue
            name = type(obj).__name__
            for refusal in refusals(obj, fitted=fitted):
                yield f"{where}, {obj.described()}: {refusal}"
            if name in TYPES:
                counts[TYPES[name].static] += 1
        for static, most, what in (
            (True, MAX_STATIC, "texts and shapes"),
            (False, MAX_DYNAMIC, "objects that are not texts or shapes"),
        ):
            if counts[static] > most:
                yield f"{where}: it has {counts[static]} {what}. The most in C-more Micro is {most}."
        yield from _overlap_problems(where, screen)


def _overlap_problems(where: str, screen: Screen) -> Iterator[str]:
    """Yield a problem for each object of *screen* that lies behind others and may not.

    An object of a type that C-more Micro does not have does not count, because the caller has to remove
    it.
    """
    objects = [
        obj
        for obj in screen.objects
        if isinstance(obj, StyledObject) and type(obj).__name__ in TYPES
    ]
    for lower, above in overlaps(objects):
        listed = some_of([obj.described() for obj in above])
        advice = "Move one of them."
        if only_fill_hides(lower):
            advice = "Move one of them, or set its fill to False."
        if lower.rect in _PAGES:
            advice = f"To color the page, build the screen with panel({_PAGES[lower.rect]})."
        yield f"{where}, {lower.described()}: it lies behind {listed}. {BEHIND} {advice}"


def _warn_about_places(screens: Iterable[Screen]) -> None:
    """Warn about objects in one place, except those from a `panel` block, which has given the warning."""
    for screen in screens:
        objects = [obj for obj in screen.objects if isinstance(obj, StyledObject)]
        for *lower, top in shared_places(objects):
            if any(obj.added_by is None for obj in (*lower, top)):
                names = some_of([obj.described() for obj in reversed(lower)])
                text = f"Screen {screen.number} {screen.title!r}, {top.described()} lies above {names}. {MAY_NOT_WORK}"
                warnings.warn(text, LayoutWarning, stacklevel=3)


def _converted(screen: Screen, record: ScreenRecord, tags: Mapping[str, Tag]) -> ScreenRecord:
    """Return the record for C-more Micro of *screen*, whose record for EA9 is *record*."""
    objects, order = [], 0
    for obj, item in zip(screen.objects, record.objects, strict=True):
        assert isinstance(obj, StyledObject)  # `_check` refused every RawObject.
        order += obj.PRESSABLE
        objects.append(micro_record(obj, item, tags, order))
    return replace(record, objects=tuple(objects))
