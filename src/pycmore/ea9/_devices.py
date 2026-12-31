"""Decide which PLCs an `.eap9` or `.mgp` file has, and how it stores the address of each tag.

An import of C-more finds a tag of the project by the `DeviceID` of its PLC and by the cells of its address. It
finds a PLC by its name. So `plan_file` takes all three from the project that the tags came from, if there is one.
docs/research/screen-import-tags.md and docs/formats/tags.md have what C-more did in the runs.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zlib import crc32

from .._addresses import place as place_in
from .._addresses import spelled
from .._clicks import CLICK_ADDRESS, CLICK_BANKS
from .._common import first_five
from ..live._editors import MICRO
from ..live._jet import Param, Statement
from ..live._project import (
    IP_ADDRESS,
    SERIAL_STATION,
    TCP_PORT,
    DeviceRow,
    cells_from_row,
    new_address,
    row_problems,
    tag_from_row,
    tag_problems,
)
from ..live._workspace import (
    BASE_FILE,
    MESSAGES_FILE,
    TAGS_FILE,
    WorkspaceError,
    edited_files,
    read_base,
    read_file,
)
from ..tags import (
    CLICK_KINDS,
    DO_MORE_PROTOCOL,
    FIRST_DEVICE,
    INTERNAL_DEVICE,
    KINDS,
    PRODUCTIVITY_PROTOCOL,
    SERIAL_CLICK_PROTOCOL,
    SERIAL_PRODUCTIVITY_PROTOCOL,
    Cells,
    Device,
    Tag,
    another,
    as_stored,
    compare_plcs,
    device_name,
    origin_of,
    place,
    plc_name_problem,
    read_tags_csv,
    same_row,
    usual_values,
)
from ._micro_messages import MESSAGE_FONTS, MicroMessage
from ._warned import Flaw

if TYPE_CHECKING:
    from .objects import Screen

FIRST_NUMBER = 2  # The `DeviceID` of the PLC in a new project. The internal device has 1.
_MOST_PLCS = 64
_LAST_NUMBER = 255  # `DeviceID` has one byte.
# The numbers above those that C-more gives the PLCs of a project.
_OWN_NUMBERS = range(FIRST_NUMBER + _MOST_PLCS, _LAST_NUMBER + 1)
_NUMBERED = re.compile("(.*?)([1-9][0-9]*)?")  # A name, and the number at its end.
# The limits that the help of C-more Micro gives. Its import accepts more, without a message.
_MOST_MICRO_PROTOCOLS = 4
_MOST_MICRO_PLCS = 8
# The columns in which a CLICK on the serial port differs from the CLICK of the base project for EA9. The
# values are those of the CLICK in `Managing Logging Devices.eap9`, a sample of the EA9 editor.
SERIAL_SETTINGS: Mapping[str, int | str] = {
    "Port": 1,
    "Addr": 1,
    "Baudrate": 38400,
    "DataBit": 8,
    "Parity": 2,
    "StopBit": 1,
    "PLCPort": "",
    "DataTimeout": 30,
    "PLCProtocol": 0,
    "PollTime": 3,
    "LinkSelector": 2,
    "AddressMode": 0,
    "Retries": 0,
}
# The columns in which a new Productivity differs from a new CLICK with the same connection. The three programs wrote
# these values, except that C-more Micro has the timeout of its CLICK on Ethernet, 10.
PRODUCTIVITY_SETTINGS: Mapping[str, int | str] = {"Maker": "M2", "AddressMode": 1}
_LONGER_TIMEOUT: Mapping[str, int | str] = {"DataTimeout": 3}
SERIAL_PRODUCTIVITY_SETTINGS: Mapping[str, int | str] = {
    "Maker": "M2",
    "Baudrate": 19200,
    "PollTime": 3,
}
# The same for a new Do-more on Ethernet. `OptionValue1` is 10 in C-more Micro.
DO_MORE_SETTINGS: Mapping[str, int | str] = {
    "Maker": "M25",
    "Baudrate": 38400,
    "DataBit": 8,
    "StopBit": 1,
    "DataTimeout": 10,
    "RegistersPerMessage": 0,
    "CoilsPerMessage": 0,
    "WordOrder": 1,
    "ChecksumType": 1,
    "AddressMode": 0,
    "LocalPortNo": 9600,
    "OptionValue1": 2,
    "OptionValue6": 1,
}
_INTERNAL_ROW = DeviceRow(1, INTERNAL_DEVICE, 0)


@dataclass(frozen=True)
class ProjectDevices:
    """What pycmore knows about the project that tags came from.

    `where` names the project in a message. `devices` has its devices by name, and the internal one too. If it is the
    project of ``workspace=``, `tags` has its tags by name, each with its cells.
    """

    where: str
    micro: bool
    devices: Mapping[str, DeviceRow]
    tags: Mapping[str, tuple[Tag, Cells]] = field(default_factory=dict)
    #: The whole path of the project file, if it is one.
    file: Path | None = None
    #: The tags to which the user gave another `data_count` or `retentive` in tags.csv after the last pull.
    edited: frozenset[str] = frozenset()
    #: What the user should know about the project if it is that of ``workspace=``.
    notes: tuple[str, ...] = ()
    #: The messages by number, if it is the project of ``workspace=`` and for C-more Micro.
    messages: Mapping[int, MicroMessage] = field(default_factory=dict)
    #: The screens, if it is the project file of ``workspace=``. They have no pictures.
    screens: tuple[Screen, ...] = field(default=(), compare=False, repr=False)
    #: `OldAlarms.fingerprint` of the alarms, if `read_micro` read the project.
    alarms: str = field(default="", compare=False, repr=False)
    #: Whether the project shows exponents, if it is the `.eap9` file of ``workspace=``. Otherwise nobody knows.
    exponents: bool | None = field(default=None, compare=False, repr=False)

    @property
    def key(self) -> object:
        """What makes it another project than one with the same devices: the file on this computer."""
        return self.file or self.where

    @property
    def plcs(self) -> list[DeviceRow]:
        """The PLCs in the order of their numbers."""
        rows = (row for row in self.devices.values() if not row.is_internal)
        return sorted(rows, key=lambda row: row.device_id)


@dataclass(frozen=True)
class FilePlan:
    """What a file gets: its PLCs in the order of their numbers, its tags, and the cells of the tags whose address the
    project has already. For any other tag, pycmore works out the cells from the address.

    The `settings` of a PLC are those that differ from the standard ones. `problems` says why there can be no such
    file, and `notes` what the user should know.
    """

    plcs: tuple[DeviceRow, ...]
    tags: dict[str, Tag]
    cells: dict[str, Cells]
    problems: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def devices(self) -> dict[str, DeviceRow]:
        """The devices of the file by name."""
        return {row.name: row for row in (_INTERNAL_ROW, *self.plcs)}

    @property
    def protocols(self) -> list[int]:
        """The drivers of the PLCs, each once and in the order of their numbers, as the editors save them."""
        return sorted({row.protocol for row in self.plcs})

    def statements(
        self, base: DeviceRow, standard: Mapping[int, Mapping[str, Any]]
    ) -> list[Statement]:
        """Return what puts these PLCs in the place of *base*, the only PLC of a blank project.

        *standard* has the row of a new PLC by its driver, and at 0 that of the internal device.
        """
        columns = standard[0].keys()
        result = [
            Statement(
                "DELETE FROM [Device] WHERE [DeviceID] = ?", [Param("Integer", base.device_id)]
            )
        ]
        for plc in self.plcs:
            own = {"DeviceID": plc.device_id, "DeviceName": plc.name, "Protocol": plc.protocol}
            row = {**standard.get(plc.protocol, standard[0]), **plc.settings, **own}
            row = {
                name: value for name, value in row.items() if name in columns and value is not None
            }
            names, marks = ", ".join(f"[{name}]" for name in row), ", ".join("?" * len(row))
            result.append(
                Statement(
                    f"INSERT INTO [Device] ({names}) VALUES ({marks})",
                    [_param(value) for value in row.values()],
                )
            )
        return result


def _param(value: object) -> Param:
    kinds = ((bool, "Boolean"), (int, "Integer"), (float, "Double"), (str, "VarWChar"))
    return Param(next(name for kind, name in kinds if isinstance(value, kind)), value)


def first_plc(protocol: int) -> DeviceRow:
    """Return the PLC of a blank project with the driver *protocol*."""
    return DeviceRow(FIRST_NUMBER, FIRST_DEVICE, protocol)


def target_project(workspace: str | Path, new: Path, *, micro: bool) -> ProjectDevices:
    """Return the devices and the tags of the project that the user imports the screens into.

    *workspace* is the argument of `write_ea9`, or of `write_micro` with *micro*: a project file, or the folder that
    `pycmore pull` wrote. *new* is the file that the writer makes.

    Raises:
        ValueError: There is no such file or folder, pycmore cannot read it, its project is for the other
            program, or it is *new*. `WorkspaceError` is one too.
        JetError: This is not Windows, and *workspace* is a file.
        OSError: The file cannot be read.
    """
    path, writer = Path(workspace), "write_micro" if micro else "write_ea9"
    suffix = ".mgp" if micro else ".eap9"
    needed = (
        f"Pass the {suffix} file of the project that you import the screens into, or the folder that pycmore pull "
        "wrote for it"
    )
    if path.suffix.lower() == ".cmpv":
        raise ValueError(
            f"workspace is {str(path)!r}, and pycmore cannot read a .cmpv file. Open the project in C-more, run "
            "pycmore pull, and pass the folder that it wrote."
        )
    if path.is_file():
        if new.exists() and new.samefile(path):
            raise ValueError(
                f"workspace is {str(path)!r}, the file that {writer} would replace. Give the new file another name."
            )
        # It imports this module.
        from .read import read_target

        project = read_target(path)
        what = "is a project"
    elif path.suffix.lower() in (".mgp", ".eap9") and not path.exists():
        raise ValueError(
            f"workspace is {str(path)!r}, and there is no such file. {needed}. For a new project, leave out workspace."
        )
    else:
        project = workspace_devices(path)
        what = "is"
    if project.micro == micro:
        return project
    product, other = "C-more Micro", "write_micro"
    if micro:
        product, other = "a CM5 or an EA9 panel", "write_ea9"
    raise ValueError(
        f"{project.where} {what} for {product}, which cannot import the {suffix} file of {writer}. Use {other} for "
        f"that project. For another project, use this: {needed}."
    )


def workspace_devices(folder: str | Path) -> ProjectDevices:
    """Return the devices and the tags of the project of the workspace *folder*, as they were at the last pull.

    Raises:
        WorkspaceError: *folder* is not a workspace, or it is from an older pycmore.
    """
    folder = Path(folder)
    base = read_base(folder)
    if None in (base.devices, base.device_ids, base.device_rows, base.tag_rows):
        raise WorkspaceError(
            [
                f"{folder / BASE_FILE} does not have the settings of the PLCs, because an older "
                f"pycmore wrote it. Push your edits or discard them, then run pycmore pull {folder}."
            ]
        )
    assert base.devices and base.device_ids and base.device_rows is not None
    assert base.tag_rows is not None
    devices = {
        name: DeviceRow(base.device_ids[name], name, protocol, base.device_rows.get(name, {}))
        for name, protocol in base.devices.items()
    }
    by_id = {row.device_id: row for row in devices.values()}
    tags = {}
    for name, row in base.tag_rows.items():
        tag, _ = tag_from_row({**row, "TagName": name}, by_id)
        if tag is not None:
            tags[name] = tag, cells_from_row(row)
    there: Mapping[str, Tag] = {}
    notes = []
    if TAGS_FILE in edited_files(folder):
        try:
            there = read_tags_csv(folder / TAGS_FILE)
        except (OSError, ValueError) as err:
            why = err.strerror if isinstance(err, OSError) else err
            short = f"pycmore could not read {folder / TAGS_FILE}: {str(why).rstrip('.')}"
            text = (
                f"{short}. So it uses the tags of the last pull, and does not see what you changed in the file. "
                f"Correct the file, or run pycmore pull {folder} --force. That replaces all your edits, and keeps a "
                "copy of them."
            )
            advice = "Correct the file. Until then, pycmore uses the tags of the last pull."
            notes.append(Flaw(text, kind="file", short=short, advice=advice))
    edited = frozenset(
        name
        for name, (tag, _) in tags.items()
        if (new := there.get(name))
        and (new.data_count, new.retentive) != (tag.data_count, tag.retentive)
    )
    messages: dict[int, MicroMessage] = {}
    if base.editor == MICRO:
        try:
            messages = {
                each.number: MicroMessage(
                    each.number, each.texts[0], font=MESSAGE_FONTS[each.text_size]
                )
                for each in read_file(folder, "messages", MICRO)
                if each.text_size in range(len(MESSAGE_FONTS))
            }
        except (OSError, TypeError, ValueError) as err:
            short = (
                "pycmore does not check whether a text_lookup shows its messages whole, because it could not read "
                f"{folder / MESSAGES_FILE}"
            )
            notes.append(Flaw(f"{short}. {err}", kind="file", short=short))
    return ProjectDevices(
        f"The project of {folder}",
        base.editor == MICRO,
        devices,
        tags,
        edited=edited,
        notes=tuple(notes),
        messages=messages,
    )


def _project_of(tags: Collection[Tag], micro: bool) -> ProjectDevices | None:
    """Return the old project that *tags* are from, or None.

    A project for the other kind of panel does not count, because the file cannot go into it. The project of an
    internal tag counts only if there is no tag of a PLC. If the user typed the `Device` of every tag, their project
    still has the numbers of its PLCs. But if these tags are from two projects, nobody knows which one it is.
    """
    plcs = [tag for tag in tags if tag.device]
    untouched = [origin for tag in plcs or tags if (origin := origin_of(tag))]
    typed = [tag._origin for tag in plcs or tags if tag._origin]
    for origins in (untouched, typed):
        found = {each.project.key: each.project for each in origins if each.project.micro == micro}
        if len(found) == 1:
            return next(iter(found.values()))
    return None


def _own_name(row: DeviceRow) -> str:
    """Return the code for the PLC of *row*, without its address, because the project has that."""
    try:
        return repr(Device(row.protocol, row.name))
    except ValueError:
        return repr(row.name)


def _missing(device: Device, project: ProjectDevices) -> str | None:
    """Return why *device*, whose name *project* lacks, is a mistake and not a PLC to add, or None."""
    plcs = project.plcs
    for row in plcs:
        if row.name.casefold() == device.name.casefold():
            return f"{project.where} has the PLC as {row.name!r}. Write {_own_name(row)}."
    if device.name != FIRST_DEVICE or not plcs:
        return None
    listed = " or ".join(map(_own_name, plcs))
    other = another(device)
    return (
        f"{project.where} has no PLC {device.name}. Write {listed}. If it is another PLC, give it its own name, "
        f"such as {other}."
    )


class _Planner:
    def __init__(
        self,
        tags: Mapping[str, Tag],
        uses: Mapping[str, int],
        project: ProjectDevices | None,
        micro: bool,
    ) -> None:
        self.tags, self.uses, self.micro = tags, uses, micro
        self.project = project or _project_of(tags.values(), micro)
        self.problems, others = compare_plcs(tags.values(), self.project)
        self.notes: list[str] = [
            Flaw(note, kind="tags", short=note.short, advice=note.advice) for note in others
        ]
        self.notes += self.project.notes if self.project else ()
        self.addresses = _own_addresses(tags.values())
        self.plcs: dict[str, DeviceRow] = {}
        self.added: dict[str, Device] = {}  # The PLCs that the project does not have.
        # Why no tag of a PLC can be in the file, by the name of the PLC.
        self.refused: dict[str, str] = {}

    def plan(self) -> FilePlan:
        kept: dict[str, Tag] = {}
        cells: dict[str, Cells] = {}
        left_out: list[str] = []
        said: set[str] = set()
        for device in dict.fromkeys(tag.device for tag in self.tags.values() if tag.device):
            self._find(device)
        for name, tag in self.tags.items():
            tag = self._stored(tag)
            found, own = self._tag(tag)
            if found and self.project is not None and not self.uses.get(name):
                left_out.append(name)
                continue
            self.problems += [each for each in found if each not in said]
            said.update(found)
            kept[name] = tag
            if own is not None:
                cells[name] = own
        used = {device_name(tag) for tag in kept.values()}
        self.plcs = {name: row for name, row in self.plcs.items() if name in used}
        self.added = {name: plc for name, plc in self.added.items() if name in used}
        self._add_new()
        if left_out:
            some = first_five(left_out)
            what = f"{len(left_out)} tag{'s' if len(left_out) > 1 else ''} ({some})"
            self.notes.append(
                f"The file does not have {what}, because pycmore cannot write them and no object or alarm uses them."
            )
        plcs = sorted(self.plcs.values(), key=lambda row: row.device_id)
        if not plcs:
            plcs = self.project.plcs[:1] if self.project else []
        if not plcs:
            plcs = [first_plc(KINDS["click"])]
        # Every PLC that the project has after the import, which keeps the addresses that are there.
        after = {row.name: row for row in (self.project.plcs if self.project else ())}
        for row in plcs:
            after.setdefault(row.name, row)
        self._shared_addresses(list(after.values()), {row.name for row in plcs})
        return FilePlan(tuple(plcs), kept, cells, tuple(self.problems), tuple(self.notes))

    def _find(self, device: Device) -> None:
        """Find *device* in the project, or note that the file adds it."""
        name = device.name
        if name in self.refused:
            return
        row = self.project.devices.get(name) if self.project else None
        if row is not None and self.project is not None:
            # `add-screens` compares the address in the file with that of the open project.
            self.plcs[name] = replace(row, settings={**row.settings, **self.addresses[name]})
            if row.protocol != device.protocol:
                self.refused[name] = (
                    f"{self.project.where} has {name} as another kind of PLC. Write {_own_name(row)} instead of "
                    f"{device}."
                )
        elif self.project is not None and (why := _missing(device, self.project)):
            self.refused[name] = why
        elif device.kind not in KINDS:
            # `_tag` says why, because pycmore has no cells for its tags.
            return
        elif why := plc_name_problem(device):
            self.refused[name] = why
        elif name not in self.added or _address(device):
            self.added[name] = device

    def _stored(self, tag: Tag) -> Tag:
        """Return *tag* with the values of the project if they differ only in values without an effect.

        An import would add a second tag, `NAME(1)`, for one that differs in such a value. But a value that is not the
        one of `Device.tag` stays, because the user typed it or it is from another project.
        """
        name, project = tag.tag_name, self.project
        if project is None or name not in project.tags or name in project.edited:
            return tag
        stored = project.tags[name][0]
        if not _same_tag(as_stored(tag, stored), stored):
            return tag
        usual = {n: v for n, v in usual_values(tag).items() if getattr(tag, n) == v}
        return replace(tag, **{name: getattr(stored, name) for name in usual})

    def _tag(self, tag: Tag) -> tuple[list[str], Cells | None]:
        """Return why the file cannot have *tag*, and the cells that it has in the project."""
        project, device = self.project, tag.device
        owner = f"Tag {tag.tag_name!r}"
        if device is None:
            return tag_problems(tag, {INTERNAL_DEVICE: _INTERNAL_ROW}), None
        if why := self.refused.get(device.name):
            return [why], None
        cells = None
        if project is not None:
            stored, own = project.tags.get(tag.tag_name), tag._origin
            if stored and _same_tag(tag, stored[0]):
                cells = stored[1]
            # The project must have a PLC that pycmore cannot write, also if the tag is from another project.
            elif (
                own
                and (device.kind in KINDS or device.name in self.plcs)
                and own.project.micro == self.micro
                and same_row(tag, own.tag)
            ):
                cells = own.cells
        if cells is not None:
            return row_problems(tag), cells
        if device.kind in KINDS:
            row = DeviceRow(FIRST_NUMBER, device.name, device.protocol)
            found = tag_problems(tag, {device.name: row}, tuple(KINDS.values()))
            address = CLICK_ADDRESS.match(tag.address)
            unknown = address is None or address[1] not in CLICK_BANKS
            if device.kind in CLICK_KINDS and unknown and project is None and not self.micro:
                found[-1] += (
                    " If the tag is in your project, pass the folder of pycmore pull as workspace."
                )
            return found, None
        reason = (
            f"{owner} is of {device}, a PLC that is not a CLICK, a Productivity or a Do-more. pycmore can only copy "
            "such a tag"
        )
        if project is None:
            source = (
                'Use read_micro("old.mgp").tags.'
                if self.micro
                else "Pass the folder that pycmore pull wrote for the project, or its .eap9 file, as workspace."
            )
            return [f"{reason} from your project. {source}"], None
        lacks = "has it with other values" if tag.tag_name in project.tags else "does not have it"
        where = project.where.replace("The project", "the project", 1)
        advice = (
            "Add or change the tag in C-more. Then save the project if workspace is its file, or pull again if it is "
            "a folder."
        )
        return [f"{reason}, and {where} {lacks}. {advice}"], None

    def _add_new(self) -> None:
        """Give each PLC that the project does not have a number, unless there are too many PLCs."""
        there = self.project.plcs if self.project else []
        taken = {1, *(row.device_id for row in there)}
        rows = [
            DeviceRow(0, name, plc.protocol, {**self._tcp_port(name), **_address(plc)})
            for name, plc in self.added.items()
        ]
        if rows and not self._too_many([*there, *rows]):
            for row in rows:
                self.plcs[row.name] = replace(row, device_id=_number_of(row.name, taken))
                taken.add(self.plcs[row.name].device_id)
                if there and self.project:
                    self.notes.append(
                        f"{self.project.where} has no PLC {row.name}, so the import adds {self.added[row.name]}."
                    )

    def _tcp_port(self, name: str) -> dict[str, Any]:
        """Return the PLC port of *name* in the old project of its tags. A `Device` cannot have one.

        The serial port is one of the old panel, so it says nothing about the new one.
        """
        return {c: value for c, value in self.addresses[name].items() if c == TCP_PORT}

    def _too_many(self, rows: list[DeviceRow]) -> bool:
        """Return whether a project cannot have all PLCs of *rows*, and add the problems."""
        ethernet = [row.protocol for row in rows if row.is_ethernet] if self.micro else []
        limits = (
            (
                len(set(ethernet)),
                "kinds of PLC on Ethernet",
                "in C-more Micro",
                _MOST_MICRO_PROTOCOLS,
            ),
            (len(ethernet), "PLCs on Ethernet", "in C-more Micro", _MOST_MICRO_PLCS),
            # The help of C-more Micro gives no limit for all PLCs. pycmore has numbers for this many.
            (len(rows), "PLCs", "that pycmore writes" if self.micro else "in C-more", _MOST_PLCS),
        )
        found = [
            f"There are {count} {what}. The most {where} is {most}."
            for count, what, where, most in limits
            if count > most
        ]
        self.problems += found
        return bool(found)

    def _shared_addresses(self, rows: list[DeviceRow], in_file: set[str]) -> None:
        """Note each address that is missing, or that a PLC of the file shares with another one of *rows*."""
        for row in rows if len(rows) > 1 else ():
            if row.name in self.added and row.is_ethernet and not row.address[0]:
                advice = "Pass ip= to Device, or set the address in C-more after the import."
                short = f"{row.name} has no address in the file"
                text = f"{short}. Pass ip= to Device, or set it in C-more after the import."
                self.notes.append(Flaw(text, kind="tags", short=short, advice=advice))
        for one, two in combinations(rows, 2):
            if in_file.isdisjoint((one.name, two.name)) or one.is_ethernet != two.is_ethernet:
                continue
            (address, station), (other, other_station) = one.address, two.address
            stations = station, other_station
            if not address or address != other or (None not in stations and len(set(stations)) > 1):
                continue
            where = "in C-more"
            if not self.added.keys().isdisjoint((one.name, two.name)):
                where = "with ip=" if one.is_ethernet else "with station="
            text = (
                f"{one.name} and {two.name} have the same address, {place(one.address)}. Every button for one works on "
                f"the other machine too. Correct one address {where}, unless that is what you want."
            )
            short = (
                f"{one.name} and {two.name} have the same address, {place(one.address)}, so every button for one works "
                "on the other machine too"
            )
            advice = f"Correct one address {where}, unless that is what you want."
            self.notes.append(Flaw(text, kind="tags", short=short, advice=advice))


def _same_tag(tag: Tag, stored: Tag) -> bool:
    """Return whether *tag* is *stored*, a tag of the project. The spelling of a valid address does not count.

    An import compares the text of the address. So a tag gets the cells of the project, also if that has `C7` and
    *tag* has `C000007`.
    """
    one = place_in(tag)
    if (one and one == place_in(stored)) or spelled(tag) == spelled(stored):
        tag = replace(tag, address=stored.address)
    return same_row(tag, stored)


def _number_of(name: str, taken: Collection[int]) -> int:
    """Return the number of the PLC *name*, which the project does not have or which is for no known project.

    An import finds a tag by the number of its PLC, and shows no message if the project has another PLC with that
    number. So the number follows from the name, and it is above those that C-more gives. LINE1, LINE2 and
    so on get numbers in a row, because machines with the same program often have such names. Then DEV001 is the
    only PLC with the number that the first PLC of every project has. A file for a known project uses the same
    rule, so that a PLC has one number in the files with and without the project.
    """
    if name == FIRST_DEVICE:
        return FIRST_NUMBER
    found = _NUMBERED.fullmatch(name.casefold())
    assert found is not None
    start = crc32(found[1].encode()) + int(found[2] or 0)
    size = len(_OWN_NUMBERS)
    numbers = (_OWN_NUMBERS[(start + more) % size] for more in range(size))
    return next(number for number in numbers if number not in taken)


def _address(device: Device) -> dict[str, Any]:
    """Return the settings that the user gave *device*, by their columns."""
    given = {IP_ADDRESS: device.ip, SERIAL_STATION: device.station}
    return {name: value for name, value in given.items() if value is not None}


def _own_addresses(tags: Iterable[Tag]) -> dict[str, dict[str, Any]]:
    """Return what the code of the user says about the address of each PLC, by the name of the PLC and by the columns.

    That is what the `Device` of a tag says, or for a tag of an old project, what that project says.
    """
    found: dict[str, dict[str, Any]] = {}
    for tag in tags:
        if tag.device is None:
            continue
        own = found.setdefault(tag.device.name, {})
        if origin := origin_of(tag):
            row = origin.project.devices[tag.device.name]
            columns = ("Port", *row.address_columns)
            own.update((c, v) for c in columns if (v := row.settings.get(c)) not in (None, ""))
        else:
            own.update(_address(tag.device))
    return found


def plan_file(
    tags: Mapping[str, Tag],
    uses: Mapping[str, int],
    project: ProjectDevices | None = None,
    *,
    micro: bool = False,
) -> FilePlan:
    """Return the PLCs and the tags of a file with *tags*. *uses* counts the uses of each tag.

    No other function decides which PLC a tag means. The caller has refused the parts of two old projects with
    `one_project`.

    *project* is that of ``workspace=``, or the old project of the screens. Without it, the project is the one that
    *tags* are from, if `read_micro` or `read_ea9` read it for the same kind of panel. A tag that pycmore cannot
    write is left out if nothing uses it and there is a project, because the project has its own tags.
    """
    return _Planner(tags, uses, project, micro).plan()


def unused_plcs(devices: Mapping[str, DeviceRow], tags: Iterable[Tag]) -> Iterator[DeviceRow]:
    """Yield each PLC of *devices* that no tag of *tags* has.

    Leave out a CLICK with the name DEV001, because every blank project has one.
    """
    used = {device_name(tag) for tag in tags}
    for row in devices.values():
        blank = row.name == FIRST_DEVICE and row.protocol in map(KINDS.get, CLICK_KINDS)
        if not row.is_internal and row.name not in used and not blank:
            yield row


def standard_rows(rows: Iterable[Mapping[str, Any]], *, micro: bool) -> dict[int, dict[str, Any]]:
    """Return the row of a new PLC by its driver. *rows* are those of the table Device in the blank projects.

    *micro* says that the projects are for C-more Micro.
    """
    found = {int(row["Protocol"]): dict(row) for row in rows}
    click = found[KINDS["click"]]
    serial = found.setdefault(SERIAL_CLICK_PROTOCOL, {**click, **SERIAL_SETTINGS})
    timeout = {} if micro else _LONGER_TIMEOUT
    found[PRODUCTIVITY_PROTOCOL] = {**click, **PRODUCTIVITY_SETTINGS, **timeout}
    found[SERIAL_PRODUCTIVITY_PROTOCOL] = {**serial, **SERIAL_PRODUCTIVITY_SETTINGS}
    address = {c: new_address(DO_MORE_PROTOCOL)[c] for c in (TCP_PORT, SERIAL_STATION)}
    option = {"OptionValue1": 10} if micro else {}
    found[DO_MORE_PROTOCOL] = {**click, **DO_MORE_SETTINGS, **address, **option}
    return found
