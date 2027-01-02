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
from collections import Counter
from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache, partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .._common import first_five
from ..live._jet import JetError, Table
from ..live._project import (
    _QUERIES,
    cells_from_row,
    devices_from_table,
    row_problems,
    tag_from_row,
)
from ..tags import (
    CLICK_PROTOCOL,
    PRODUCTIVITY_KINDS,
    SERIAL_CLICK_PROTOCOL,
    Origin,
    Tag,
    TagDataType,
    _unique_tags,
)
from ._container import MICRO, Container, format_container, parse_container
from ._convert import _object, screen_pictures
from ._devices import (
    FilePlan,
    ProjectDevices,
    plan_file,
    standard_rows,
    target_project,
    unused_plcs,
)
from ._ea9_defaults import with_defaults, without_calculated
from ._fonts import MICRO_FONTS, _entry_font, _read_list
from ._images import Picture, parse_images, read_images
from ._micro import (
    COLOR_PANELS,
    MAX_DYNAMIC,
    MAX_STATIC,
    MAX_STRING,
    MAX_TAG_NAME,
    MAX_USED_TAGS,
    NOT_USED,
    PANEL_TYPE_AT,
    PANELS,
    TYPES,
    WRITTEN_TYPES,
    Refusal,
    data_type_property,
    ea9_record,
    function_keys,
    is_effect,
    micro_record,
    order_kept,
    refusals,
    title_problem,
    without_refused,
)
from ._micro_alarms import (
    MicroAlarm,
    alarm_problems,
    alarm_tags,
    all_alarms,
    comparisons,
    cut_texts,
    old_alarms,
    read_alarms,
    with_alarms,
)
from ._micro_messages import (
    MicroMessage,
    add_messages,
    all_messages,
    hidden_messages,
    message_problems,
    read_messages,
)
from ._number_formats import DATATYPE
from ._object import (
    ProjectContents,
    StyledObject,
    Unread,
    get_field,
    held,
    is_old,
    with_fields,
)
from ._overlaps import screen_warnings
from ._panel_manager import found_settings, without_settings
from ._panels import PANEL_EA3_4IN, PANEL_EA3_6IN, PanelSize
from ._program import PROGRAMS, Program
from ._protections import protection_warnings
from ._records import ObjectRecord, ProjectRecord, Property, ScreenRecord, parse_project
from ._schema import FontRef, Names, One, PictureRef, TagRef, single
from ._source import tag_database
from ._values import character_problem, shown, some_of
from ._warned import NAME, Flaw, site_of
from .kinds import CLASSES
from .kinds.messages import LookupText
from .kinds.recipe_table_buttons import CallRecipe, RecipeSheet
from .objects import RawObject, Screen, ScreenObject
from .project import (
    _DATABASE,
    _FIRST_SYSTEM_TAG,
    _PICTURES,
    PANEL_MANAGER,
    _build,
    _count_uses,
    _font_problems,
    _object_problems,
    _replace_file,
    _screen_problems,
    _tag_problems,
    checked,
    devices_and_tag_names,
    extra_refusals,
    file_path,
    panel_contents,
)
from .project import _base as ea9_base

if TYPE_CHECKING:
    from .build import Panel

__all__ = ["Loss", "MicroAlarm", "MicroMessage", "ScreenProject", "read_micro", "write_micro"]

_ALARMS = 1  # The section that ends with the alarms.

# The driver of the CLICK in each blank project. devtools/micro_base.py makes the files.
_BASES = {
    CLICK_PROTOCOL: "base_ea3_t4cl_ethernet.mgp.gz",
    SERIAL_CLICK_PROTOCOL: "base_ea3_t4cl.mgp.gz",
}
_NAMED_PANELS = {
    "PANEL_EA3_4IN": PANEL_EA3_4IN,
    "PANEL_EA3_4IN.portrait": PANEL_EA3_4IN.portrait,
    "PANEL_EA3_6IN": PANEL_EA3_6IN,
    "PANEL_EA3_6IN.portrait": PANEL_EA3_6IN.portrait,
}


# Why the reader makes a `RawObject` of a type that it knows.
NOT_VALID = "It has no valid name, size or number of digits, so it is a RawObject."


@dataclass(frozen=True)
class Loss:
    """A part of a project file that `write_micro` or `write_ea9` would not write again, or that `move_screens`
    changes.

    `kind` is the type of the object, or what else the loss is about, such as ``Tag`` or ``Panel``. `name`
    is its name. `screen` is the number of its screen, or None. `setting` is the field, or the editor's
    name of a setting without a field. `value` is the value of the field, or the value in the file if no field
    can hold it. In the file, a delay is a place in a list and not a number of seconds. `setting` is None
    if the loss is about the whole thing, or if `reason` names the fields.

    `note` is True if `move_screens` moves the screens in spite of the loss. Only the look changes then, or
    there is something to set or check in C-more. In the result of `read_micro` and `read_ea9`, it is True for a
    setting that has no effect, for a text display without a trigger, for a tag whose text can be too long for
    its object, for a number or a text that C-more shows wrong, for a setting of the Panel Manager, and for a
    Data Type that `write_ea9` adds.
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
    """The screens and the tags of a project file, from `read_micro` or `read_ea9`.

    A file has the screens and the tags of one such project at most, plus what you made yourself. The writers and
    `move_screens` refuse the parts of two. If you want screens of two projects in one, write a file for each and
    import both.

    `panel` is the size of the panel. `screens` are in the order of their numbers. `tags` has the tags of the user
    by name. If you pass them to the writer of the same file, it copies their PLCs from the project, also those
    of a kind that `Device` does not have. To use the screens with tags on another PLC, change the project first,
    and then pass its screens: ``old = dataclasses.replace(old, tags=tags)``. `losses` lists what `write_micro` or
    `write_ea9` would not write again. In the result of `move_screens`, it lists what differs from the old project.
    `model` is the name of the panel, such as ``EA3-T4CL`` or ``EA9-T7CL``. It is None for a C-more Micro that is
    not a color panel of the EA3 series, and if the file does not say which panel it is for.

    `messages` has the messages of the project by number. `read_micro` makes each a `MicroMessage`, also
    those that `write_micro` refuses, such as a text with a degree sign, and `losses` names them. `read_ea9` makes
    each a `pycmore.Message`. `alarms` has the alarms of a C-more Micro in the order of their priority. It has those
    that `write_micro` refuses too. An `.eap9` project has events instead, and `alarms` is empty.
    """

    panel: PanelSize
    screens: tuple[Screen, ...]
    tags: dict[str, Tag]
    losses: tuple[Loss, ...]
    model: str | None = None
    messages: dict[int, Any] = field(default_factory=dict)
    path: Path | None = field(default=None, compare=False)
    alarms: tuple[MicroAlarm, ...] = ()

    def __post_init__(self) -> None:
        """Give each object and each alarm of the old project the tags that the project has now.

        They have only the names, so a writer could not see that a name in the file means another PLC. An object of a
        `Panel` block keeps the tags of its panel. If there are objects of two projects, all of them keep theirs.
        """
        if not isinstance(self.tags, dict):
            object.__setattr__(self, "tags", _unique_tags(self.tags))
        parts: list[Any] = [
            *self.alarms,
            *(obj for screen in self.screens for obj in screen.objects),
        ]
        if len({part.project.key for part in parts if is_old(part)}) != 1:
            return

        def knowing(parts: Iterable[Any]) -> tuple[Any, ...]:
            # A part that has the tags stays the same object, because `made_script` goes by its ID.
            return tuple(
                replace(part, known_tags=self.tags)
                if is_old(part) and part.known_tags is not self.tags
                else part
                for part in parts
            )

        screens = (replace(screen, objects=knowing(screen.objects)) for screen in self.screens)
        object.__setattr__(self, "screens", tuple(screens))
        object.__setattr__(self, "alarms", knowing(self.alarms))


def of_project(screens: Iterable[Screen], project: ProjectDevices | None) -> tuple[Screen, ...]:
    """Return *screens* with *project* as the one that they and their objects are from."""
    return tuple(
        replace(
            screen,
            objects=tuple(
                replace(obj, project=project) if isinstance(obj, StyledObject) else obj
                for obj in screen.objects
            ),
            project=project,
        )
        for screen in screens
    )


def read_micro(path: str | Path) -> ScreenProject:
    """Return the screens and the tags of the `.mgp` project at *path*.

    `write_script` makes a Python script from the result. A script reads only the tags with this function.

    The screens have the same dataclasses that you write by hand::

        old = read_micro("line3.mgp")
        for loss in old.losses:
            print(loss)
        write_micro("copy.mgp", old.screens, old.tags, messages=old.messages, alarms=old.alarms)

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
    - A `numeric_display` and a `numeric_entry`: scaling. Both show the number in the tag.
    - A `numeric_entry`: a display tag. The entry shows the tag that it writes.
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

    `losses` has a note for each setting of the Panel Manager that differs from that of a new project, such as Start
    Screen Number. If pycmore does not know the setting, `losses` only names the section ``EA-ATR``.

    `losses` also names what the project has besides screens, tags, messages and alarms, a picture that no object
    shows, and a tag that pycmore cannot hold. It does not name these, because they say nothing about the
    project:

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
    have the same name. `write_micro` then raises an error with the names.

    Raises:
        ValueError: The file is not an `.mgp` project that pycmore can read. The message names the file.
        JetError: This is not Windows, or the Jet database of the tags cannot be read. The message names
            the file.
        OSError: The file cannot be read.
    """
    path = Path(path)
    with named_errors(path):
        project = parse_project(path.read_bytes(), MICRO)
        first = project.sections[0]
        assert first is not None  # parse_project checked it.
        panel_type = struct.unpack_from("<H", first, PANEL_TYPE_AT)[0]
        if panel_type not in PANELS:
            raise ValueError(f"pycmore does not know its panel, which has the type {panel_type}.")
        devices, rows, texts, counts = read_tables(project.sections[_DATABASE], PROGRAMS[True])
    found_devices, device_losses = read_devices_of(path, devices, micro=True)
    width, height = PANELS[panel_type]
    losses = []
    if panel_type not in WRITTEN_TYPES.values():
        reason = "write_micro does not write for this panel."
        if written := COLOR_PANELS.get(WRITTEN_TYPES.get((width, height), -1)):
            reason = f"write_micro writes for an {written} instead."
        losses.append(Loss(None, "Panel", f"{width} x {height}", reason))
    losses += device_losses
    tags, tag_names, tag_losses = read_tags(rows, found_devices)
    losses += plc_losses(found_devices, tags, PROGRAMS[True])
    sections, blank = list(project.sections), list(_base(CLICK_PROTOCOL).sections)
    known = old_alarms(sections[_ALARMS] or b"", blank[_ALARMS] or b"", tag_names)
    alarm_project = replace(found_devices, alarms=known.fingerprint)
    alarms, found = _read_alarms(sections, blank, tag_names, tags)
    losses += found
    pictures, found = _read_pictures(sections, blank)
    losses += found
    losses += setting_losses(sections[PANEL_MANAGER], micro=True)
    losses += _section_losses(sections, blank)
    losses += table_losses(counts)

    messages, lost = read_messages(texts.dicts())
    losses += [
        Loss(None, "Message", name, reason, column, value) for name, column, value, reason in lost
    ]
    losses += tag_losses
    panel = next(
        (size for size in _NAMED_PANELS.values() if (size.width, size.height) == (width, height)),
        PanelSize(width, height, micro=True),
    )
    screens, found = read_pages(project, tags, {"tags": tag_names, "pictures": pictures}, panel)
    losses += found
    shown = {picture for screen in screens for picture in screen_pictures(screen)}
    for number in (n for n, picture in pictures.items() if picture not in shown):
        reason = "No object that pycmore can read shows it, so it is not in the screens."
        losses.append(Loss(None, "Picture", f"<{number}>", reason, note=True))
    model = COLOR_PANELS.get(panel_type)
    return ScreenProject(
        panel,
        of_project(screens, found_devices),
        tags,
        tuple(losses),
        model,
        messages,
        path=path,
        alarms=tuple(replace(alarm, project=alarm_project) for alarm in alarms),
    )


# What `read_micro` and `pycmore.ea9.read.read_ea9` have in common.


@contextmanager
def named_errors(path: Path) -> Generator[None]:
    """Add *path* to the message of an error about the contents of that file."""
    try:
        yield
    except (ValueError, struct.error) as error:
        raise ValueError(f"pycmore cannot read {path}: {error}") from error
    except JetError as error:
        raise JetError(
            f"pycmore cannot read the tags of {path}: {error}", nothing_written=True
        ) from error


def read_tables(
    section: bytes | None, program: Program
) -> tuple[Table, Table, Table, dict[str, int]]:
    """Return the tables Device, Tag and Message in *section*, and the number of rows of each other table."""
    if sys.platform != "win32":
        raise JetError(
            f"{program.reader} works only on Windows, because an {program.form.suffix} file holds its tags in a "
            "Jet database."
        )
    with tag_database(section) as database:
        names = [
            name for name in database.table_names() if name not in ("Device", "Tag", "Message")
        ]
        counted = [f"SELECT COUNT(*) FROM [{name}]" for name in names]
        devices, tags, messages, *counts = database.query_many(
            [_DEVICES, _QUERIES["Tag"], _QUERIES["Message"], *counted]
        )
    found = {name: count.rows[0][0] for name, count in zip(names, counts, strict=True)}
    return devices, tags, messages, found


def table_losses(counts: Mapping[str, int]) -> Iterator[Loss]:
    """Yield a loss for each table that has rows. *counts* has the number of rows by the name of the table."""
    for name, count in counts.items():
        if count:
            reason = f"pycmore does not read this table. Its number of rows is {count}."
            yield Loss(None, "Table", name, reason)


def read_pages(
    project: ProjectRecord,
    tags: Mapping[str, Tag],
    names: Names,
    panel: PanelSize,
    sheets: Mapping[str, RecipeSheet] | None = None,
) -> tuple[tuple[Screen, ...], list[Loss]]:
    """Return the screens of *project* in the order of their numbers, and their losses.

    *names* has the names of the tags and the pictures by their numbers, and *sheets* the recipe sheets by name.
    """
    first = project.sections[0]
    assert first is not None  # parse_project checked it.
    fonts, _ = _read_list(first)
    known = {entry.number: font for entry in fonts if (font := _entry_font(entry)) is not None}
    unread_fonts = {
        entry.number: f"{entry.name!r} with the "
        + (f"character set {entry.charset}" if entry.size else "size 0")
        for entry in fonts
        if entry.number not in known
    }
    numbers = {screen.number for screen in project.screens}
    contents = ProjectContents(tags, numbers, panel.micro, panel)
    read = partial(
        _read_object,
        names={**names, "fonts": known},
        contents=contents,
        unread_fonts=unread_fonts,
        sheets=sheets,
    )
    screens, losses = [], []
    for record in sorted(project.screens, key=lambda screen: screen.number):
        screen, found = _read_screen(record, read, panel)
        screens.append(screen)
        losses += found
    return tuple(screens), losses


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


def read_devices_of(
    path: Path, devices: Table, *, micro: bool
) -> tuple[ProjectDevices, list[Loss]]:
    """Return the *devices* of the project at *path*, and a loss for each empty cell that names one."""
    losses = [
        Loss(None, "Device", row.get("DeviceName"), "The database has no value there.", column)
        for row in devices.dicts()
        if (column := _empty(row, _DEVICE_COLUMNS))
    ]
    rows = devices_from_table(_whole(devices)).values()
    found = ProjectDevices(str(path), micro, {row.name: row for row in rows}, file=path.resolve())
    return found, losses


def read_tags(
    rows: Table, project: ProjectDevices
) -> tuple[dict[str, Tag], dict[int, str], list[Loss]]:
    """Return the tags of the user by name, the name of each tag by its number, and the losses.

    The names include the system tags, because an object can use one. A name that two tags have belongs to
    the first one. Otherwise an object with the second tag would use the address of the first.
    """
    by_id = {device.device_id: device for device in project.devices.values()}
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
        # The programs can save an internal tag without an address.
        device = by_id.get(row["DeviceID"])
        internal = device is not None and device.is_internal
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
            tags[name] = replace(tag, _origin=Origin(tag, cells_from_row(row), project))
    return tags, names, losses


def plc_losses(
    project: ProjectDevices, tags: Mapping[str, Tag], program: Program
) -> Iterator[Loss]:
    """Yield a loss for each PLC of *project* that no tag of *tags* has."""
    for row in unused_plcs(project.devices, tags.values()):
        reason = f"No tag has this PLC, so {program.writer} does not write it."
        yield Loss(None, "PLC", row.name, reason, note=True)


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


def _read_pictures(
    sections: list[bytes | None], blank: list[bytes | None]
) -> tuple[dict[int, Picture], list[Loss]]:
    """Return the pictures in *sections* by number, and the losses. Remove them from *sections* and *blank*.

    *blank* are the sections of a blank project. If pycmore cannot read the section, both stay as they are.
    """
    own, base = sections[_PICTURES], blank[_PICTURES]
    assert own is not None and base is not None  # Every project has it.
    try:
        head, pictures, unread = read_images(own, MICRO)
    except ValueError:
        return {}, []  # `_section_losses` names the section.
    sections[_PICTURES], blank[_PICTURES] = head, parse_images(base, MICRO).head
    return pictures, picture_losses(unread)


def picture_losses(unread: Mapping[int, str]) -> list[Loss]:
    """Return a loss for each picture that `read_images` could not read."""
    return [
        Loss(None, "Picture", f"<{number}>", f"pycmore cannot read it. {reason}")
        for number, reason in unread.items()
    ]


def setting_losses(section: bytes | None, *, micro: bool) -> list[Loss]:
    """Return a note for each setting of the Panel Manager in *section* that differs from that of a new project."""
    return [
        Loss(
            None,
            "Panel Manager",
            None,
            f"A new project has {shown(standard)}. The screens do not have this setting, so set it in C-more.",
            name,
            value,
            note=True,
        )
        for name, value, standard in found_settings(section, micro=micro)
    ]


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

    In the result, each setting that pycmore can read has the value of a new project.

    It leaves out the version of the program and the date in the head of the section, and the folder at the
    end of the first one. In the first section, it also leaves out a number that depends on the KOYO fonts of the
    project. EA1-PGM writes it again when it saves.
    """
    section = section or b""
    if number == PANEL_MANAGER:
        section = without_settings(section, micro=True)
    if number:
        return section[:10] + section[12:52] + section[60:]
    _, at = _read_list(section)
    for _ in range(2):  # The numbers of the screens, and the protocols.
        at += 2 + 2 * int.from_bytes(section[at : at + 2], "little")
    # The word at byte 60 is the panel, the word at 65 the protocol, and byte 70 the font list. The folder follows
    # after 96 bytes.
    return (
        section[:10] + section[12:52] + section[62:65] + section[67:70] + section[at + 4 : at + 96]
    )


def blank_head(head: bytes | None, *, micro: bool) -> bool:
    """Return True if *head*, that of a screen, has only what a blank screen or any project of its program can have.

    It leaves out the version at byte 10 and the date at byte 293. Bytes 14 and 15 are 5 and 0 in the samples of
    EA1-PGM 4.0. From byte 55, each fourth byte is 0 or 1. Nobody knows what they mean, but the projects of both
    programs have other ones on almost every screen.
    """

    def rest(head: bytes) -> bytes:
        return (
            head[:10]
            + head[12:14]
            + bytes(b for n, b in enumerate(head[16:293], 16) if n < 55 or n % 4 != 3)
        )

    base = _base(CLICK_PROTOCOL) if micro else ea9_base()
    return head is None or rest(head) == rest(base.screens[0])


def _head_to_write(head: bytes, *, micro: bool) -> bytes | None:
    """Return *head*, or None if it is that of a newer version than pycmore writes and says nothing else.

    The writer then takes the head of a blank screen. If the *head* says more, it stays, and the writer refuses it.
    """
    base = _base(CLICK_PROTOCOL) if micro else ea9_base()
    ours, own = (int.from_bytes(each[10:12], "little") for each in (base.screens[0], head))
    return None if own > ours and blank_head(head, micro=micro) else head


def _read_screen(
    record: ScreenRecord,
    read: Callable[[ObjectRecord], tuple[ScreenObject, list[Loss]]],
    panel: PanelSize,
) -> tuple[Screen, list[Loss]]:
    """Return the screen of *record* for *panel*, and its losses. *read* does the same for an object."""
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
    if panel.micro and not order_kept(pressed):
        reason = (
            "Their Tab Index has another order than the screen. write_micro numbers them in the order "
            "of the screen."
        )
        losses.append(Loss(None, "Controls", None, reason))
    screen = Screen(
        record.number,
        record.title,
        tuple(objects),
        head=_head_to_write(record.head, micro=panel.micro),
        settings=record.settings,
        note=record.note,
        panel=panel,
    )
    return screen, [replace(loss, screen=record.number) for loss in losses]


def _read_object(
    record: ObjectRecord,
    *,
    names: Names,
    contents: ProjectContents,
    unread_fonts: Mapping[int, str],
    sheets: Mapping[str, RecipeSheet] | None = None,
) -> tuple[ScreenObject, list[Loss]]:
    """Return the object of *record* and its losses.

    *names* has the name of each tag and each font by its number. *contents* has the tags and the screens
    of the project. *unread_fonts* describes the fonts that a `Font` cannot hold. *sheets* has the recipe sheets.
    """
    micro, program = contents.micro, PROGRAMS[contents.micro]
    writer = program.writer
    names_in_ea9 = (name for name, kind in TYPES.items() if kind.name == record.type_name)
    cls = CLASSES.get(next(names_in_ea9, "") if micro else record.type_name)
    obj, lost = None, ()
    if cls is not None:
        translated, lost = (ea9_record if micro else without_calculated)(record, cls)
        obj = _object(translated, names)
    if not isinstance(obj, StyledObject):
        reason = "pycmore cannot read this type, so it is a RawObject."
        if cls is not None:
            reason = NOT_VALID
        if micro and (keys := function_keys(record)):
            reason += f" {keys}"
        # With the name from the file, nobody takes it for the EA9 type of that name.
        raw = RawObject(replace(record, type_name=program.form.prefix + record.type_name))
        return raw, [Loss(None, record.type_name, record.name, reason)]

    if isinstance(obj, CallRecipe):
        obj = replace(obj, recipes=(sheets or {}).get(obj.sheet or ""))
    paths = {prop.id: prop.path for prop in obj.SETTINGS}

    unused = TYPES[type(obj).__name__].same_as if micro else {}
    tag_ids = {prop.id for prop in obj.SETTINGS if isinstance(prop.rule, TagRef)}

    def loss(key: int, value: object, reason: str) -> Loss:
        setting = paths.get(key) or obj.setting_name(key) or f"{key:#06x}"
        note = key in unused or reason.startswith(NOT_USED)
        return Loss(None, type(obj).__name__, obj.name, reason, setting, value, note=note)

    def unread(key: int, value: object, reason: str) -> Unread:
        has = get_field(obj, paths[key]) if key in paths else None
        lacks = loss(key, value, reason)
        return Unread(lacks.setting or "", value, reason, has, lacks.note)

    def found_refusals(obj: StyledObject) -> Iterable[Refusal]:
        return refusals(obj) if micro else ()

    effects = {prop.id: prop.rule for prop in obj.SETTINGS if is_effect(prop.rule)}

    def told_value(item: Property) -> object:
        """Return the value of *item* as the user knows it."""
        if item.id in tag_ids:
            # The tag that an object does not use has a name, and its number says nothing to the user.
            return names["tags"].get(item.value, item.value)
        if item.id in effects and isinstance(item.value, tuple):
            values = tuple(each for _, each in item.value)
            return values[0] if isinstance(effects[item.id], One) else values
        return item.value

    told = [(item.id, told_value(item), why) for item, why in lost]
    losses = [loss(*each) for each in told]
    # What the fields lack. A setting without a field can be in `extra` instead.
    kept = [unread(*each) for each in told]
    obj, without_effect = _without_unused(replace(obj, micro=micro))
    obj, notes = obj.as_read(contents)
    without_effect += notes
    if not micro:
        obj, notes = with_defaults(obj, contents)
        without_effect += notes
    for path, value, reason in without_effect:
        losses.append(Loss(None, type(obj).__name__, obj.name, reason, path, value, note=True))
        kept.append(Unread(path, value, reason, held(obj, path), no_effect=True))
    # `move_screens` makes these notes for an object of a C-more Micro, with the tags of the new project.
    # Some checks only warn about an old object. `of_project` adds the real project later.
    for flaw in () if micro else replace(obj, project=contents).wrong_shows(contents):
        losses.append(Loss(None, type(obj).__name__, obj.name, f"It {flaw}", note=True))
    written = data_type_property(obj, contents.tags) if micro else None
    if micro and any(paths.get(item.id) == "display_tag" for item, _ in lost):
        # An older pycmore wrote the type of the display tag, which the object does not have here.
        reason = (
            f"{NOT_USED} It was for the display tag. write_micro writes the data type of the tag."
        )
        stale = [item for item in obj.extra if item.id == DATATYPE and item != written]
        losses += [loss(item.id, item.value, reason) for item in stale]
        obj = replace(obj, extra=tuple(item for item in obj.extra if item.id != DATATYPE))
    elif written is not None:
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
            refusal = next((r for r in found_refusals(alone) if r.value is item), None)
            if refusal is not None and refusal.path is None:
                losses.append(loss(item.id, value, refusal.reason))
                continue
            problem = next(extra_refusals(alone, micro=micro), None)
            if refusal is None and counts[item.id] == 1 and problem is None:
                continue  # The writer writes it as it is.
            if (told := obj.extra_reason(item, names["tags"], contents)) is not None:
                losses.append(loss(item.id, *told))
                kept.append(Unread(losses[-1].setting or "", *told, has=item))
                continue
            if problem is not None and not micro:
                reason = problem[1]
        if counts[item.id] > 1:
            reason = "The file has more than one value for this setting."
        elif isinstance(rule, FontRef):
            reason = "The project has no font with this number."
            if value in unread_fonts:
                reason = f"The font is {unread_fonts[value]}, and pycmore cannot write it."
        elif isinstance(rule, TagRef):
            reason = "The project has no tag with this number, or pycmore cannot use its name."
        elif rule is not None and isinstance(single(rule), PictureRef):
            reason = "The project has no picture with this number, or pycmore cannot read it."
        if rule is not None and value != get_field(obj, paths[item.id]):
            kept.append(unread(item.id, value, reason))
        losses.append(loss(item.id, value, f"{reason} It is in extra, and {writer} refuses it."))
    refused = {r.path: (r.value, r.reason) for r in found_refusals(replace(obj, extra=()))}
    for path, rule, font in obj.items():
        if isinstance(rule, FontRef) and program.fonts.missing(font):
            refused[path] = font, f"{program.name} does not ship this font."
    for path, (value, reason) in refused.items():
        reason = f"{writer} refuses it. {reason}"
        losses.append(Loss(None, type(obj).__name__, obj.name, reason, path, value))
    accepted = _without_refusals(obj, fitted=False) if micro else obj
    if accepted is not None:
        losses += [
            Loss(None, type(obj).__name__, obj.name, f"{writer} refuses it: {problem}")
            for problem in _object_problems(replace(accepted, project=contents), contents)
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
    screens: Panel | Iterable[Screen],
    tags: Mapping[str, Tag] | Iterable[Tag] | None = None,
    *,
    messages: Mapping[int, MicroMessage | str] | Iterable[MicroMessage] | None = None,
    alarms: Iterable[MicroAlarm] | None = None,
    workspace: str | Path | None = None,
) -> None:
    """Write a project with *screens* to *path*, an `.mgp` file for an EA3-T4CL or an EA3-T6CL:

        write_micro("conveyor.mgp", hmi, workspace="plant.mgp")

    *screens* is the `hmi` of a `Panel` block with `PANEL_EA3_4IN`, `PANEL_EA3_6IN` or the `portrait` of one
    of them, and the project gets its tags too. *tags* is that of `write_ea9`. You can also pass the screens
    without the `hmi`, and then *tags* needs all tags.

    The project is for the panel in the `panel` field of the screens, and all of them must have the same one.
    Screens from a `Panel` block and from `read_micro` have it.

    The project has each PLC that your tags have. Make the tags of a PLC with `Device.tag`,
    `Device.read_nicknames` or `Device.read_tags`. Without a tag of a PLC, the project has the CLICK `DEV001` on
    Ethernet.

    Pass *workspace* if you import the screens into a project of yours. It is the `.mgp` file of that project, or
    the folder that `pycmore pull` wrote for it. The PLCs of your tags then get their numbers and settings from the
    project, so the import adds no PLC and no tag that is there already. An import also compares some settings of a
    tag that have no effect. pycmore copies these from the project, unless your code has a value for them that is
    not the default of `Device.tag`. The import keeps the address that the project has for a PLC. If your code has
    another `ip` or `station`, that is in the file, and `pycmore add-screens` refuses it. If your tags have a PLC
    that the project lacks, the import adds it, and you get a warning.

    If *workspace* is an `.mgp` file, you get a warning if a screen of it has, or may have, a password that yours does
    not have. `write_ea9` says which of your screens takes the place of an old one. If none has the title or the
    number of the old one, a screen whose number is 100 higher counts, because `write_script` adds 100. It does not
    count if another old screen has its title or its number.

    The tags of ``read_micro("plant.mgp").tags`` work for every kind of PLC, because pycmore copies them from that
    project. If your tags have some of them, you can leave out *workspace*.

    Without a project, the PLCs get the numbers that `write_ea9` gives them without a workspace. An import then adds
    second tags, such as `RUN(1)`, or uses the tags of another PLC, as `write_ea9` says.

    *messages* has the messages that a `text_lookup` shows, by number, such as ``{1: "Idle", 2: "Running"}``.
    `MicroMessage` also sets the font and the color of a message. For a number without a message, the
    simulator of an EA3-T4CL showed an empty object. `write_micro` refuses a message with too many characters
    for a C-more Micro. You get a warning if a `text_lookup` is too low or too narrow for a message. The object
    would be empty or show only the first lines. This also counts for the messages of *workspace*.

    If you import the project into another one, do not tick Message Database. If that project has a message with
    the same number, EA1-PGM 4.51 gives yours the number after the highest one, and says nothing. The operator
    then sees a wrong text. ``pycmore add-screens`` and ``pycmore push`` bring the messages into the project.

    *alarms* is a list of up to 16 `MicroAlarm`, such as
    ``[MicroAlarm("Tank full", when("Tank_Level", ">=", 90), backlight="yellow")]``. The first one has the
    highest priority. If a condition has a `Tag` that is not in *tags*, the project gets that tag too. If you
    import the project into another one, EA1-PGM 4.51 leaves the alarms behind. `write_micro_alarms` writes them into
    the file of that project.

    This function refuses what `write_ea9` refuses. It also refuses these:

    - An object type, a setting, a value or a font that C-more Micro does not have.
    - A press delay or a release delay. EA1-PGM does not show them, so nobody knows what a
      panel does with them.
    - A screen without a title, or with a title of more than 32 characters.
    - A tag that something in the file uses, if its name has more than 40 characters, or if it is a string with
      more than 40 characters or an odd number of them. If nothing uses such a tag, the file does not have it, and
      you get a warning.
    - More than 2046 tags that a screen or an alarm uses.
    - More than 8 PLCs on Ethernet. The help of C-more Micro gives this limit.
    - A screen with more than 255 texts and shapes, or more than 64 other objects.
    - A message with a number above 255, or with a text that is longer than 128 characters or has other
      characters than those of ASCII.
    - An alarm with a text of more than 128 characters, or with a tag that is not of the type Discrete,
      Unsigned_int_16 or BCD_int_16. You get a warning for a text that the panel shows only in part.

    You get a warning if objects lie on each other and can show at the same time, because EA1-PGM warns that they
    may not work on the panel as expected. Nobody has tried it on a panel. In the simulator of EA1-PGM, the upper
    object stayed whole. There is no warning about a shape or a `picture` below other objects if it never changes, and
    none if two objects share only 1 or 2 pixels of their edges.

    An object can extend past the right or the lower edge of the panel, and EA1-PGM 4.51 does not draw that
    part.

    It does not check whether the tags fit in the 32 KB that C-more Micro has for them. The help of EA1-PGM counts
    18 bytes for an internal Discrete tag, so about 1820 of them fill it.

    The project has each tag name in capitals, as EA1-PGM requires. An import of its screens then finds the tags
    of your project. Your code can use small letters.

    A PLC that is not from a project has the settings of a blank project, with the `ip` or the `station` of your
    `Device`. Set the others in the Panel Manager of EA1-PGM.

    pycmore calculates three settings that EA9 does not have or does not need. They are the order of the
    objects that an operator can press, the data type of a number, and the page color of a screen.

    As in `write_ea9`, a condition of `when` on a Discrete tag becomes equal to 1 or equal to 0.

    This function replaces a file that is already at *path* without asking. If it raises, it writes no
    file, and the old file stays as it was.

    Raises:
        TypeError: *path* is not a path, *screens* is not a panel or a list of screens from `hmi.screens` or from a reader,
            or *tags*, *messages* or *alarms* is not a collection of `Tag`, `MicroMessage` or `MicroAlarm` objects.
        ValueError: A screen has no panel, the screens are for different panels or
            for a panel that pycmore does not write for, or the project is not valid. Each line of the
            message names one problem, with its screen and object, its tag or its PLC. Or *workspace* is no `.mgp`
            file and no folder that this version of `pycmore pull` wrote for a project of C-more Micro.
        RuntimeError: This is not Windows and there are tags, messages or *workspace*, or the Jet database refused them, or
            it does not hold them as they were passed.
        OSError: The file cannot be written.
    """
    path = file_path("write_micro", path, screens, ".mgp")
    if path.suffix.lower() != ".mgp":
        raise ValueError(f"{path.name!r} does not end in .mgp. EA1-PGM opens no other name.")
    alarms = all_alarms(alarms)
    target = None if workspace is None else target_project(workspace, path, micro=True)
    pages, found, source = panel_contents(screens, tags, micro=True, alarms=alarms, target=target)
    written_messages = all_messages(messages).values()
    known = {
        **(target.messages if target else {}),
        **{each.number: each for each in written_messages},
    }
    whole = tuple(pages.values())
    uses = _count_uses(whole)
    uses.update(alarm_tags(alarms))
    found, left_out = _without_misfits(found, uses)
    plan = plan_file(found, uses, source, micro=True)
    records = plan.tags
    if (records or written_messages) and sys.platform != "win32":
        raise JetError(
            "write_micro can write tags and messages only on Windows, because an .mgp file holds them in a Jet "
            "database.",
            nothing_written=True,
        )
    system = _system_tags() if records else {}
    fitted = checked(
        whole,
        records,
        lambda each, fitted: _check(each, plan, system, written_messages, alarms, fitted=fitted),
        [
            *left_out,
            *plan.notes,
            *cut_texts(alarms, whole[0].panel),
            *_message_warnings(whole, [*known.values()]),
        ],
        micro=True,
        alarms=((call, *each) for call, each in comparisons(alarms, records)),
        more=[*screen_warnings(whole, micro=True), *protection_warnings(whole, target, micro=True)],
    )
    size = whole[0].panel
    assert size is not None  # check_panels checked it.
    protocol = plan.protocols[0] if plan.protocols[0] in _BASES else CLICK_PROTOCOL
    base = _for_panel(_base(protocol), WRITTEN_TYPES[size.width, size.height])
    written = {name: replace(tag, tag_name=_capitals(name)) for name, tag in records.items()}
    project = _build(
        base,
        fitted,
        replace(plan, tags=written),
        form=MICRO,
        protocol=protocol,
        new_plcs=_new_plcs,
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


def _message_warnings(screens: Iterable[Screen], messages: Sequence[MicroMessage]) -> Iterator[str]:
    """Yield a warning for each `text_lookup` that does not show each of *messages* whole."""
    # `write_micro` refuses its own messages that are not valid. The project of the workspace can have some.
    messages = [each for each in messages if not any(message_problems([each]))]
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, LookupText) and screen.panel is not None:
                if text := hidden_messages(replace(obj, micro=True), messages, screen.panel.height):
                    yield Flaw(
                        f"Screen {screen.number} {screen.title!r}, {text}",
                        kind="text",
                        short=f"{NAME} does not show each of its messages whole",
                        advice=("Make it larger, or use a smaller font for the messages.",),
                        place=site_of(obj, screen.number),
                    )


@cache
def _base(protocol: int) -> Container:
    # Every caller gets the same object. A Container is frozen and has only tuples of bytes, so none can change it.
    file = Path(__file__).with_name(_BASES[protocol])
    return parse_container(gzip.decompress(file.read_bytes()), MICRO)


def _for_panel(base: Container, panel_type: int) -> Container:
    """Return *base* for the panel *panel_type*. A project names its panel only in these two bytes."""
    first, *others = base.sections
    assert first is not None  # The base has it.
    first = first[:PANEL_TYPE_AT] + struct.pack("<H", panel_type) + first[PANEL_TYPE_AT + 2 :]
    return replace(base, sections=(first, *others))


@cache
def _base_rows(protocol: int) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return what `devices_and_tag_names` does for the blank project with a CLICK with the driver *protocol*."""
    return devices_and_tag_names(_base(protocol))


def _system_tags() -> dict[str, str]:
    """Return the names of the tags that a blank project has, keyed by the name without case."""
    return _base_rows(CLICK_PROTOCOL)[1]


@lru_cache(maxsize=1)
def _new_plcs() -> dict[int, dict[str, Any]]:
    """Return the row of a new PLC by its driver, and at 0 that of the internal device."""
    return standard_rows((row for each in _BASES for row in _base_rows(each)[0]), micro=True)


def _capitals(name: str) -> str:
    """Return *name* in the capitals that EA1-PGM gives a tag name, also an ``É`` for an ``é``.

    A letter whose capital is not one letter of cp1252, such as ``ß``, stays. Nobody has tried it in EA1-PGM.
    """
    return "".join(
        letter.upper() if len(letter.upper().encode("cp1252", "ignore")) == 1 else letter
        for letter in name
    )


def _check(
    screens: tuple[Screen, ...],
    plan: FilePlan,
    system: Mapping[str, str],
    messages: Iterable[MicroMessage] = (),
    alarms: Sequence[MicroAlarm] = (),
    *,
    fitted: bool = False,
) -> None:
    """Raise `ValueError` with every problem of the project.

    *fitted* says that the objects of *screens* come from `StyledObject.fitted`.
    """
    kept, tags = [], plan.tags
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
        *plan.problems,
        *_tag_problems(tags, uses, system),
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


_LONG_NAME = f"a name with more than {MAX_TAG_NAME} characters"
_LONG_STRING = f"a string with more than {MAX_STRING} characters"
_ODD_STRING = "a string with an odd number of characters"


def _misfits(tag: Tag) -> Iterator[tuple[str, int]]:
    """Yield each reason why only C-more Micro cannot have *tag*, with the number of characters."""
    if len(tag.tag_name) > MAX_TAG_NAME:
        yield _LONG_NAME, len(tag.tag_name)
    if tag.data_type == TagDataType.ASCII_STRING:
        if tag.data_count > MAX_STRING:
            yield _LONG_STRING, tag.data_count
        elif tag.data_count % 2 and not row_problems(tag):
            yield _ODD_STRING, tag.data_count


def _without_misfits(
    tags: Mapping[str, Tag], uses: Mapping[str, int]
) -> tuple[dict[str, Tag], list[str]]:
    """Return *tags* without those that C-more Micro cannot have and nothing uses, and the warning about them.

    The file of a PLC program lists all of its tags. A long string that no screen shows must not stop the file.
    """
    kept: dict[str, Tag] = {}
    left_out: dict[str, list[str]] = {}
    count = 0
    for name, tag in tags.items():
        # A tag that no program can have is a mistake, also if nothing uses it.
        found = [] if uses.get(name) or row_problems(tag) else [*_misfits(tag)]
        if not found:
            kept[name] = tag
            continue
        count += 1
        reason, length = found[0]
        left_out.setdefault(reason, []).append(f"{name!r} ({length})")
    if not left_out:
        return kept, []
    why = ". ".join(
        f"{reason[0].upper()}{reason[1:]}: {first_five(names)}"
        for reason, names in left_out.items()
    )
    many = "1 tag, because C-more Micro cannot have it and nothing in the file uses it"
    if count > 1:
        many = (
            f"{count} tags, because C-more Micro cannot have them and nothing in the file uses them"
        )
    return kept, [Flaw(f"The file does not have {many}. {why}.", kind="file")]


def _limit_problems(tags: Mapping[str, Tag], uses: Mapping[str, int]) -> Iterator[str]:
    """Yield a problem for each limit of the tags in C-more Micro."""
    for name, tag in tags.items():
        from_suite = tag.device is not None and tag.device.kind in PRODUCTIVITY_KINDS
        for reason, count in _misfits(tag):
            if reason == _LONG_NAME:
                yield (
                    f"Tag {name!r}: its name has {count} characters. The most in C-more Micro is {MAX_TAG_NAME}. "
                    'Give it a shorter name: dataclasses.replace(tag, tag_name="...").'
                )
            elif reason == _LONG_STRING:
                shorter = (
                    "Make it shorter in the Productivity Suite. Or use" if from_suite else "Use"
                )
                yield (
                    f"Tag {name!r}: data_count is {count}. A string has at most {MAX_STRING} characters in C-more "
                    f"Micro. {shorter} only its first {MAX_STRING} characters: "
                    f"dataclasses.replace(tag, data_count={MAX_STRING})."
                )
            else:
                longer = (
                    f"Give it {count + 1} characters in the Productivity Suite, or in your script"
                )
                yield (
                    f"Tag {name!r}: data_count is {count}. C-more Micro has only strings with an even number of "
                    f"characters. {longer if from_suite else f'Give it {count + 1} characters'}: "
                    f"dataclasses.replace(tag, data_count={count + 1})."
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
        displays: Counter[str] = Counter()
        for obj in screen.objects:
            if isinstance(obj, RawObject):  # `_screen_problems` refuses it.
                continue
            name = type(obj).__name__
            for refusal in refusals(obj, fitted=fitted):
                yield f"{where}, {obj.described()}: {refusal}"
            if name in TYPES:
                counts[TYPES[name].static] += 1
            if obj.whole is not None and (placed := obj.whole.placed) is not None:
                displays[placed.added_by or placed.described()] += 1
        for static, most, what in (
            (True, MAX_STATIC, "texts and shapes"),
            (False, MAX_DYNAMIC, "objects that are not texts or shapes"),
        ):
            if counts[static] > most:
                reason = f"it has {counts[static]} {what}. The most in C-more Micro is {most}."
                if static and displays:
                    each = [f"{count} by {name}" for name, count in displays.most_common()]
                    reason += (
                        f" A text_display with states= adds one for each number and one for its label: {some_of(each)}. "
                        "Pass fewer numbers, or move objects to another screen."
                    )
                yield f"{where}: {reason}"


def _converted(screen: Screen, record: ScreenRecord, tags: Mapping[str, Tag]) -> ScreenRecord:
    """Return the record for C-more Micro of *screen*, whose record for EA9 is *record*."""
    objects, order = [], 0
    for obj, item in zip(screen.objects, record.objects, strict=True):
        assert isinstance(obj, StyledObject)  # `_check` refused every RawObject.
        order += obj.PRESSABLE
        objects.append(micro_record(obj, item, tags, order))
    return replace(record, objects=tuple(objects))
