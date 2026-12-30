"""Describe the PLCs and the tags of a project, and read and write the tag CSV of C-more.

    plc = Device("click", ip="192.0.2.10")
    tags = [plc.tag("Jog", "C1"), Tag("Batch_Count", "Signed_int_32")]

The CSV is that of the Tag Name Database. It is C-more's own CSV ("C-more (Default)" in the Import dialog), not a CLICK nickname
file. The format note is in `docs/formats/tags.md`. `read_tags_csv` also reads the CSV that
C-more Micro exports. The writers write the CSV of C-more 9.03, and C-more Micro imports it.

    tags = read_tags_csv("fixture_tags.CSV")
    text = format_tags_csv(tags)  # the text of the file that C-more wrote
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import KW_ONLY, InitVar, dataclass, field, replace
from difflib import get_close_matches
from enum import StrEnum
from ipaddress import IPv4Address
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Self

from ._common import (
    BYTE_ORDER_MARKS,
    OPT_OUT,
    check_bool,
    check_characters,
    check_int,
    check_length,
    check_str,
    collection,
    shown,
    to_enum,
    unique_records,
)

if TYPE_CHECKING:
    from pyclickplc import AddressRecord

__all__ = [
    "Device",
    "Tag",
    "TagDataType",
    "format_tags_csv",
    "read_tags_csv",
    "write_tags_csv",
]

CSV_ENCODING = "cp1252"

TAG_COLUMNS = (
    "ProtocolID",
    "DeviceName",
    "TagName",
    "DataType",
    "DataCount",
    "Retentive",
    "Address",
    "ArrayStart",
    "ArrayEnd",
)

#: The device name that C-more gives an internal tag.
INTERNAL_DEVICE = "<INTERNAL>"

#: The name that C-more gives the PLC of a new project.
FIRST_DEVICE = "DEV001"

#: The name that the messages suggest for another PLC.
OTHER_NAME = "OTHER"

#: The numbers of the drivers for a CLICK. The tag CSV has them in ProtocolID.
CLICK_PROTOCOL = 113
SERIAL_CLICK_PROTOCOL = 107

#: The numbers of the drivers for a Productivity.
PRODUCTIVITY_PROTOCOL = 212
SERIAL_PRODUCTIVITY_PROTOCOL = 201

#: The number of the driver for the built-in memory of a Do-more on Ethernet.
DO_MORE_PROTOCOL = 2510

DeviceKind = Literal["click", "click serial", "productivity", "productivity serial", "do-more"]

#: The number of the driver for each kind of `Device`.
KINDS: dict[str, int] = {
    "click": CLICK_PROTOCOL,
    "click serial": SERIAL_CLICK_PROTOCOL,
    "productivity": PRODUCTIVITY_PROTOCOL,
    "productivity serial": SERIAL_PRODUCTIVITY_PROTOCOL,
    "do-more": DO_MORE_PROTOCOL,
}
_KIND_OF = {protocol: kind for kind, protocol in KINDS.items()}
#: The kinds that a family of PLCs has, first the one on Ethernet, which has an `ip`. The other one has a `station`. A
#: Do-more has only the first.
CLICK_KINDS = ("click", "click serial")
PRODUCTIVITY_KINDS = ("productivity", "productivity serial")
DO_MORE_KINDS = ("do-more",)
_FAMILIES = (CLICK_KINDS, PRODUCTIVITY_KINDS, DO_MORE_KINDS)
ETHERNET_KINDS = tuple(kinds[0] for kinds in _FAMILIES)
SERIAL_KINDS = tuple(kind for kinds in _FAMILIES for kind in kinds[1:])
#: The station that C-more gives a new PLC on the serial port.
FIRST_STATION = 1
#: The help gives 1 to 247 for the node of a CLICK, and for that of a Productivity.
_LAST_STATION = 247


def family(protocol: int) -> tuple[int, ...]:
    """Return the drivers of the PLCs of one maker, *protocol* among them.

    A driver that no kind of `Device` has is the only one of its family.
    """
    kinds = next((kinds for kinds in _FAMILIES if _KIND_OF.get(protocol) in kinds), ())
    return tuple(KINDS[kind] for kind in kinds) or (protocol,)


class TagDataType(StrEnum):
    """A `DataType` name that C-more writes in the tag CSV.

    The members are the nine data types that the Tag Add dialog of C-more 9.03 offers. The
    fixture `fixture_tags.CSV` holds one tag of each.
    """

    DISCRETE = "Discrete"
    SIGNED_INT_16 = "Signed_int_16"
    SIGNED_INT_32 = "Signed_int_32"
    UNSIGNED_INT_16 = "Unsigned_int_16"
    UNSIGNED_INT_32 = "Unsigned_int_32"
    BCD_INT_16 = "BCD_int_16"
    BCD_INT_32 = "BCD_int_32"
    FLOATING_PT_32 = "Floating_PT_32"
    ASCII_STRING = "Ascii_String"


@dataclass(frozen=True, repr=False)
class Device:
    """A PLC that the panel talks to. It makes the tags with an address in that PLC:

        plc = Device("click", ip="192.0.2.10")
        tags = [plc.tag("Jog", "C1"), plc.tag("Speed", "DS1")]

    `kind` is ``"click"``, ``"productivity"`` or ``"do-more"`` for a PLC on Ethernet, and ``"click serial"`` or
    ``"productivity serial"`` for one on the serial port. `name` is the name of the PLC in C-more. With several PLCs,
    give each one its own name of up to 8 letters, digits and ``_``.

    `ip` is the address of a PLC on Ethernet, and `station` the number of a PLC on the serial port, from 1 to
    247. They count only for a PLC that your project does not have. If it has a PLC with this name, an import of
    the screens keeps the settings of the project. `pycmore add-screens` refuses the file if it has another address.

    If you leave `ip` out in a new project, set the address in C-more. The default station is 1. C-more gives the
    other settings, such as the baud rate, their defaults. Change them in C-more.

    A tag that pycmore read from a project can have a PLC of another kind. Its `kind` is then the number that
    C-more calls ProtocolID, such as 111. pycmore can copy the tags of such a PLC, but not make one.

    Raises:
        TypeError: An argument has the wrong type.
        ValueError: `kind` is not a PLC that pycmore knows, `name` is empty, or `ip` or `station` is not valid or
            does not fit the kind.
    """

    kind: DeviceKind | int
    name: str = FIRST_DEVICE
    _: KW_ONLY
    ip: str | None = None
    station: int | None = None

    def __post_init__(self) -> None:
        kind = self.kind
        if isinstance(kind, int) and not isinstance(kind, bool):
            if kind < 1:
                raise ValueError(
                    f"kind is {shown(kind)}. An internal tag needs no Device: Tag(name, data_type)."
                )
            object.__setattr__(self, "kind", _KIND_OF.get(kind, kind))
        elif not isinstance(kind, str):
            raise TypeError(f"kind is {kind!r}. Pass {_either(KINDS)}.")
        elif kind not in KINDS:
            raise ValueError(f"kind is {kind!r}. {self._kind_advice(kind)}")
        check_str("Device", "name", self.name)
        if not self.name.strip() or self.name.casefold() == INTERNAL_DEVICE.casefold():
            raise ValueError(f"name is {self.name!r}. Pass the name of the PLC in C-more.")
        if self.ip is not None:
            check_str("Device", "ip", self.ip)
            if self.kind not in ETHERNET_KINDS:
                advice = " Pass station." if self.kind in SERIAL_KINDS else ""
                raise ValueError(
                    f"ip is only for the kind {_either(ETHERNET_KINDS)}, not for {_code(self.kind)}.{advice}"
                )
            try:
                IPv4Address(self.ip)
            except ValueError:
                raise ValueError(
                    f'ip is {self.ip!r}. Write four numbers from 0 to 255, such as "192.0.2.10".'
                ) from None
        if self.station is not None:
            check_int("Device", "station", self.station)
            if self.kind not in SERIAL_KINDS:
                advice = " Pass ip." if self.kind in ETHERNET_KINDS else ""
                raise ValueError(
                    f"station is only for the kind {_either(SERIAL_KINDS)}, not for {_code(self.kind)}.{advice}"
                )
            if not FIRST_STATION <= self.station <= _LAST_STATION:
                raise ValueError(
                    f"station is {shown(self.station)}. It must be {FIRST_STATION} to {_LAST_STATION}."
                )

    def _kind_advice(self, kind: str) -> str:
        if self.name in KINDS:
            return f"The kind comes first: Device({_code(self.name)}, {_code(kind)})."
        folded = kind.casefold()
        close = get_close_matches(folded, KINDS, 1)
        for ethernet, *serial in _FAMILIES:
            if folded.startswith(ethernet):
                # "click ethernet" has more letters in common with "click serial" than with "click".
                rest = folded.removeprefix(ethernet).strip(" -_")
                close = serial if get_close_matches(rest, ["serial"], 1) else [ethernet]
                if not close:
                    return f"pycmore makes only the kind {_code(ethernet)} of this PLC, which is on Ethernet."
        if folded.startswith("brx"):
            return 'Do-more Designer programs a BRX too. Pass "do-more".'
        if close:
            return f"Did you mean {_code(close[0])}?"
        return (
            f"pycmore knows {_either(KINDS)}. For another PLC, use the tags of your project: "
            'read_tags_csv("plant/tags.csv").'
        )

    def __repr__(self) -> str:
        """Return the call that makes this device."""
        options = [
            f"{name}={_code(value)}"
            for name in ("ip", "station")
            if (value := getattr(self, name)) is not None
        ]
        return f"Device({', '.join([_code(self.kind), _code(self.name), *options])})"

    @property
    def protocol(self) -> int:
        """The number of its driver. The tag CSV has it in ProtocolID."""
        return self.kind if isinstance(self.kind, int) else KINDS[self.kind]

    def tag(
        self,
        name: str,
        address: str,
        data_type: TagDataType | str | None = None,
        *,
        data_count: int | None = None,
    ) -> Tag:
        """Return the tag *name* for *address* in this PLC, such as ``plc.tag("Pump_Run", "Y1")``.

        The tag belongs to a project only if you pass it on, for example in ``Panel(tags=...)``.

        **A CLICK.** *address* is a CLICK address, such as ``C1``, ``y1`` or ``DS100``. The tag gets it as CLICK
        displays it, such as ``Y001``. Without *data_type*, the tag gets the type that C-more gives a CLICK nickname
        in that memory type: Discrete, Signed_int_16, Signed_int_32, Floating_PT_32 or Ascii_String. No file of
        C-more shows it for CT, DH, TD and CTD, so pass *data_type* for these. *data_count* is the number of
        characters of a TXT tag, and 40 without it.

        **A Productivity.** *address* is a System ID of the Productivity Suite, such as ``S16-000001``,
        ``AR1F32-000004(3)`` or ``DI-0.1.1.5``. The spelling of C-more, ``S16000001``, works too, and the tag gets it.
        ``S16-000001/3`` is bit 3 of the number. The address decides the data type. Pass *data_type* only to change
        the sign, such as ``"Unsigned_int_16"`` for an S16. A string needs *data_count*, its Number of Characters in
        the Suite.

        **A Do-more or a BRX.** *address* is an address in its built-in memory, such as ``V10``, ``T10.Done`` or
        ``DLX17``. A bit is ``V11/3``, or ``V11:3`` as in Do-more Designer, and the tag gets ``V11/03``. Without
        *data_type*, the tag gets the type that Designer exports for this memory, such as Unsigned_int_16 for V and
        Signed_int_16 for N.
        *data_count* is the number of characters of a string. Without it, SS has 64, and SL, LastMSG and LastERR have
        128. The driver cannot reach a block that you added in Designer.

        Raises:
            ImportError: This PLC is a CLICK, and pyclickplc is not installed. Install `pycmore[click]`.
            ValueError: *address* is not one that a tag of C-more can have, *data_type* or *data_count* does not fit
                it, or this PLC is no CLICK, Productivity or Do-more.
        """
        if self.kind in PRODUCTIVITY_KINDS:
            from ._productivity import productivity_tag

            return productivity_tag(self, name, address, data_type, data_count)
        if self.kind in DO_MORE_KINDS:
            from ._domore import do_more_tag

            return do_more_tag(self, name, address, data_type, data_count)
        if self.kind not in CLICK_KINDS:
            raise ValueError(
                f"tag works only for a CLICK, a Productivity and a Do-more, and {self} is a PLC with another driver. "
                'Take its tags from your project, with read_tags_csv("plant/tags.csv") or read_micro("old.mgp").tags. '
                "To add a tag, write it into tags.csv and push it, or add it in C-more and pull again."
            )
        from ._clicks import click_tag

        return click_tag(self, name, address, data_type, data_count)

    def read_nicknames(
        self,
        nicknames: str | Path | Mapping[int, AddressRecord] | Iterable[AddressRecord],
        prefix: str = "",
    ) -> list[Tag]:
        """Return a tag of this PLC for each nickname of a CLICK program:

            tags = plc.read_nicknames("nicknames.csv")

        *nicknames* is the path of the nickname CSV that CLICK exports, or the records that
        `pyclickplc.read_csv` returned. *prefix* comes before each name, so that two CLICKs can run the same
        program: ``line1.read_nicknames("line.csv", prefix="LINE1_")``.

        C-more's own import of the file makes the same tags. The nicknames that CLICK itself gives, such as
        ``_Always_ON``, get no tag. The comments and the initial values are left out. The tags are in the order
        in which pyclickplc writes the rows: by memory type, then by address.

        Raises:
            ImportError: pyclickplc is not installed. Install `pycmore[click]`.
            OSError: The file cannot be read.
            ValueError: A nickname is in a memory type for which no file of C-more shows a tag: CT, SC, DH, XD,
                YD, TD, CTD or SD. The message names the address. Or this PLC is not a CLICK.
        """
        from ._clicks import nickname_tags

        return nickname_tags(self, nicknames, prefix)

    def read_tags(
        self, path: str | Path, prefix: str = "", *, system_tags: bool = False
    ) -> list[Tag]:
        """Return a tag of this PLC for each tag of a Productivity or Do-more project:

            tags = pack.read_tags("line_Basic.csv")

        *prefix* comes before each name, so that two PLCs can run the same project:
        ``line1.read_tags("line_Basic.csv", prefix="LINE1_")``.

        **A Productivity.** *path* is the file with the end ``_Basic.csv``. The Productivity Suite writes it next to
        the project each time that you save. An array has a tag for each element that the file lists. The Suite also
        lists more than 100 tags for the system of the PLC, with the types SBR, SBRW, SWR, SWRW and SSTR. They are
        left out.

        **A Do-more.** *path* is the file that Do-more Designer writes with File > Export > C-more Tags and the choice
        "Built-ins Only". Check "All Nicknames" there, because Designer otherwise exports only those that the program
        uses. A timer has a tag for each part, such as ``Mix_Time.Acc`` and ``Mix_Time.Done``. The names that Designer
        itself gives start with ``$``, such as ``$FirstScan``. They are left out, and so are the addresses without a
        nickname.

        Pass *system_tags* True to get the tags of the system too. The comments and the initial values are left out. A
        string of more than 128 characters gets 128, as in the import of C-more 9.03. Change the length with
        ``dataclasses.replace(tag, data_count=40)``. The tags are in the order of the file.

        A row with an address that C-more's driver does not have is left out. One warning lists these rows. Another
        warning says so if the file of a Do-more has no nickname of yours.

        Raises:
            OSError: The file cannot be read.
            ValueError: The file is not one that this PLC's software writes for C-more, or a row does not have its
                cells. The message names the file and the line. Or this PLC is no Productivity or Do-more.
        """
        if self.kind in DO_MORE_KINDS:
            from ._domore import exported_tags

            return exported_tags(self, path, prefix, system_tags)
        from ._productivity import suite_tags

        return suite_tags(self, path, prefix, system_tags)


def _code(value: object) -> str:
    """Return *value* as Python code with double quotes."""
    return json.dumps(value, ensure_ascii=False) if isinstance(value, str) else repr(value)


def _either(names: Iterable[str]) -> str:
    return " or ".join(map(_code, names))


@dataclass(frozen=True)
class Cells:
    """How a project stores the address of a tag. The driver of the PLC decides how it splits the text.

    255 in `bit` or `flag` means that the address has none.
    """

    memory: str
    address: str
    bit: int = 255
    flag: int = 255


class Place(NamedTuple):
    """Where a tag is in a PLC. Two spellings of one address have the same place."""

    #: The name of the PLC.
    device: str
    bank: str
    #: The number in the bank. For a Productivity, the bank is the whole address and this is the bit.
    number: int
    #: Whether the tag is the whole address and not a bit of it.
    whole: bool
    #: How many numbers it covers.
    count: int = 1
    #: The address for a message, if it is not the bank and the number.
    text: str = ""

    def at(self, number: int) -> str:
        """Return the address with *number* for a message."""
        return self.text or f"{self.bank}{number}"


@dataclass(frozen=True)
class Origin:
    """The project from which pycmore read a tag, with the `tag` as it was and its `cells` there.

    `dataclasses.replace` keeps it. So the cells count only while the tag has the row of `tag`, and `origin_of` says
    whether the project still counts.
    """

    tag: Tag
    cells: Cells
    project: Any  # A `ProjectDevices`. `pycmore.ea9` has the class.


@dataclass(frozen=True)
class Tag:
    """A tag of a project, with the columns of the tag CSV.

    Make a tag of a PLC with `Device.tag`. ``Tag("Batch_Count", "Signed_int_32")`` is an internal tag. It has no
    `device` and no `address`.

    `data_type` accepts a `TagDataType` or its text, and the tag stores the member. `data_count` is the number of
    characters of an `Ascii_String` tag and 1 for any other type in the fixtures. `array_start` and `array_end`
    are 0 in every fixture row.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `data_type` is not the text of a `TagDataType` member, or the tag has an address and no
            device.
    """

    tag_name: str
    data_type: TagDataType | str
    address: str = ""
    device: Device | None = None
    data_count: int = 1
    retentive: bool = False
    array_start: int = 0
    array_end: int = 0

    # A tag that pycmore read from a project file has it. `dataclasses.replace` keeps an `InitVar` that has a
    # default, and `dataclasses.asdict` leaves it out.
    _origin: InitVar[Origin | None] = field(default=None, kw_only=True)

    def __post_init__(self, _origin: Origin | None) -> None:
        object.__setattr__(self, "_origin", _origin)
        check_str("Tag", "tag_name", self.tag_name)
        owner = f"Tag {self.tag_name!r}"
        data_type = to_enum(owner, "data_type", self.data_type, TagDataType)
        object.__setattr__(self, "data_type", data_type)
        check_str(owner, "address", self.address)
        if self.device is not None and not isinstance(self.device, Device):
            raise TypeError(
                f'{owner}: device is {self.device!r}. Pass a Device, such as Device("click").'
            )
        for name in ("data_count", "array_start", "array_end"):
            check_int(owner, name, getattr(self, name))
        check_bool(owner, "retentive", self.retentive)
        if self.address and self.device is None:
            call = f"plc.tag({_code(self.tag_name)}, {_code(self.address)})"
            raise ValueError(
                f"{owner} has the address {self.address!r}, but no PLC. Make it with its PLC: "
                f'plc = Device("click") and {call}. An internal tag has no address.'
            )

    @property
    def is_internal(self) -> bool:
        """True if the tag is in the panel and not in a PLC."""
        return self.device is None


def device_name(tag: Tag) -> str:
    """Return what the tag CSV has in DeviceName for *tag*."""
    return INTERNAL_DEVICE if tag.device is None else tag.device.name


def protocol_id(tag: Tag) -> int:
    """Return what the tag CSV has in ProtocolID for *tag*."""
    return 0 if tag.device is None else tag.device.protocol


def csv_fields(tag: Tag) -> dict[str, Any]:
    """Return the values of the nine columns of the tag CSV by the names that the `pycmore` command prints."""
    return {
        "tag_name": tag.tag_name,
        "data_type": tag.data_type,
        "address": tag.address,
        "device_name": device_name(tag),
        "protocol_id": protocol_id(tag),
        "data_count": tag.data_count,
        "retentive": tag.retentive,
        "array_start": tag.array_start,
        "array_end": tag.array_end,
    }


def same_row(one: Tag | None, two: Tag | None) -> bool:
    """Return whether both tags are there and have the same row in the tag CSV.

    The CSV has the name and the driver of the PLC, but not its address.
    """
    return one is not None and two is not None and csv_fields(one) == csv_fields(two)


def usual_values(tag: Tag) -> dict[str, Any]:
    """Return the values of `Device.tag` for the fields of *tag* that have no effect.

    An import compares these fields all the same:

    - `data_count` of a tag that is no string. It is 1 in most projects, and 0 in some projects of C-more Micro.
    - `retentive` of a tag of a PLC. The help of C-more 9.03 says that this box is only for internal tags.
    """
    found: dict[str, Any] = {}
    if tag.data_type != TagDataType.ASCII_STRING:
        found["data_count"] = 1
    if not tag.is_internal:
        found["retentive"] = False
    return found


def as_stored(tag: Tag, stored: Tag) -> Tag:
    """Return *tag* with each of the `usual_values` from *stored*, the tag of a project with the same name."""
    return replace(tag, **{name: getattr(stored, name) for name in usual_values(tag)})


class Plc(NamedTuple):
    """What a `Device` of the user, or a project that pycmore read, says about a PLC."""

    device: Device
    #: The IP address or the number of the serial port, and the station. None stands for what is not known.
    address: tuple[str | int | None, int | None]
    #: The project in the words of a message. None for a `Device` of the user.
    where: str | None = None

    def __str__(self) -> str:
        """Return the call that makes it, and the project that has it."""
        return f"{self.device!r} from {self.where}" if self.where else repr(self.device)

    def is_same(self, other: Plc) -> bool:
        """Return whether both can be one PLC. All of pycmore decides it here.

        The name, the kind, the address and the station must be the same. An address or a station that only one
        of them says does not count.
        """
        pairs = zip(self.address, other.address, strict=True)
        return (self.device.name, self.device.kind) == (other.device.name, other.device.kind) and (
            all(None in pair or pair[0] == pair[1] for pair in pairs)
        )


def place(address: tuple[str | int | None, int | None]) -> str:
    """Return the address of a `Plc` in words."""
    if isinstance(address[0], int):
        return f"station {address[1]} of the serial port {address[0]}"
    # The `Device` of a user has no number for the serial port.
    station = f"station {address[1]}" if address[1] is not None else "no address"
    return address[0] or station


def origin_of(tag: Tag) -> Origin | None:
    """Return where *tag* is from, or None if the user made it or typed its `Device`."""
    origin = tag._origin
    # The Device that somebody types is another object, also if it has the same values.
    return origin if origin and tag.device is origin.tag.device else None


def projects_of(tags: Iterable[Tag]) -> Iterator[tuple[Any, Device]]:
    """Yield the old project and the PLC of each tag of a PLC that is from one. An internal tag is of no machine."""
    for tag in tags:
        if tag.device and (origin := origin_of(tag)):
            yield origin.project, tag.device


def another(device: Device, *, address: bool = False) -> Device:
    """Return the example of another PLC for advice to a user who has *device*. It has the kind of *device*.

    With *address*, it has an `ip` or a `station` too.
    """
    ip, station = device.ip, device.station
    if address and device.kind in ETHERNET_KINDS:
        ip = ip or "192.0.2.10"
    elif address and device.kind in SERIAL_KINDS:
        station = station or 3
    return replace(device, name=OTHER_NAME, ip=ip, station=station)


def two_projects(tags: Iterable[tuple[Any, Device]], screens: Iterable[Any] = ()) -> str | None:
    """Return why a file cannot have parts of two old projects, or None if there is at most one.

    *tags* has what `projects_of` yields. *screens* has the project of each part of the screens, or None for a part
    that the user made. The names and the addresses of the PLCs cannot tell whether two projects are for one machine.
    So pycmore compares none of them.
    """
    drawn = {project.key: project.where for project in screens if project}
    found, plcs = dict(drawn), {}
    for project, device in tags:
        found[project.key] = project.where
        plcs.setdefault(project.key, device)
    if len(found) < 2:
        return None
    (_, one), (key, two), *_ = found.items()
    text = (
        f"{'The screens and the tags' if drawn else 'The tags'} are from two old projects, {one} and {two}. A "
        "button for one machine could run the other one. Write a file for each project, and import both."
    )
    # A screen has only the names of its tags. With other tags for these names, it runs another machine. And
    # pycmore cannot write a tag of an unknown kind of PLC with a `Device` that the user typed.
    if drawn or plcs[key].kind not in KINDS:
        return text
    return (
        f"{text} Or type the PLC of each tag from {two} yourself: dataclasses.replace(tag, "
        f"device={another(plcs[key], address=True)}). If both projects have a tag with the same name, also "
        "pass tag_name= with another one."
    )


def plc_of(tag: Tag) -> Plc | None:
    """Return the PLC of *tag*, or None for an internal tag.

    If *tag* still has the PLC of the project that pycmore read it from, that project says the address.
    """
    if tag.device is None:
        return None
    if (origin := origin_of(tag)) is None:
        return Plc(tag.device, (tag.device.ip, tag.device.station))
    project = origin.project
    return Plc(tag.device, project.devices[tag.device.name].address, project.where)


def same_plc(one: Tag, two: Tag) -> bool:
    """Return whether the tags can be of one PLC, or are both internal."""
    first, second = plc_of(one), plc_of(two)
    return first is second if first is None or second is None else first.is_same(second)


def compare_plcs(tags: Iterable[Tag], project: Any = None) -> tuple[list[str], list[PlcNote]]:
    """Return the problems and the warnings about the PLCs of *tags* that have one name.

    An import sends the tags of two such PLCs to one of them, without a message. *project* is the `ProjectDevices`
    of the import, if pycmore knows it. An import keeps the address that it has, so another one in a `Device` of
    the user or in an old project is only a warning. The file has that other address, and `add-screens` compares it
    with the open project.
    """
    used = [*dict.fromkeys(plc for tag in tags if (plc := plc_of(tag)))]
    problems, notes = [], []
    for row in project.plcs if project else ():
        own = Plc(row.device(), row.address, project.where)
        for plc in used:
            if plc.device.protocol != row.protocol or plc.device.name != row.name:
                continue  # Another kind, or other capitals, is a problem of `plan_file`.
            if not plc.is_same(own):
                notes.append(_kept_text(own, plc))
    for one, two in combinations(used, 2):
        if one.device.name.casefold() != two.device.name.casefold() or one.is_same(two):
            continue
        problems.append(_two_plcs(one, two))
    return problems, notes


class PlcNote(str):
    """A warning about a PLC. *short* says it in one line, and *advice* says what helps."""

    short: str
    advice: str

    def __new__(cls, text: str, short: str, advice: str) -> Self:
        made = super().__new__(cls, text)
        made.short, made.advice = short, advice
        return made


def _kept_text(own: Plc, plc: Plc) -> PlcNote:
    """Return the note for *plc*, which has another address than *own*, that of the project."""
    has = f"{own.where} has {own.device.name} at {place(own.address)}"
    other = another(plc.device)
    if plc.where:
        advice = "pass its project as workspace"
        if plc.device.kind in KINDS:
            advice = f"give each tag of {plc.where} another PLC: dataclasses.replace(tag, device={other})"
        short = f"{has}, and {plc.where} has it at {place(plc.address)}"
        helps = (
            "The import keeps the first address, so the buttons work on the machine there. If you mean the other "
            f"machine, {advice}."
        )
        return PlcNote(f"{short}. {helps}", short, helps)
    helps = (
        "An import keeps that of the project, and pycmore add-screens refuses the file. If the PLC moved, change the "
        f"address in C-more too. If you mean another PLC, give it another name, such as {other}."
    )
    short = f"{has}, and the script has it at {place(plc.address)}"
    return PlcNote(f"{has}. The file has the address of {plc}. {helps}", short, helps)


def _two_plcs(one: Plc, two: Plc) -> str:
    """Return the message for two PLCs with one name."""
    if two.where:
        one, two = two, one  # The user can correct the own Device more easily.
    advice = "use the same Device for all its tags"
    if one.where and one.device.kind == two.device.kind:
        advice = (
            f"leave the address out of your Device. Or, if the PLC has a new address, give each tag of {one.where} your "
            "Device: dataclasses.replace(tag, device=plc)"
        )
    return (
        f"Two PLCs have the name {two.device.name!r}: {one} and {two}. C-more would send the tags of both to one "
        f"of them. If they are one PLC, {advice}. Otherwise give one of them another name, such as "
        f"{another(two.device)}."
    )


def _quote(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _format_row(tag: Tag) -> str:
    cells = (
        str(protocol_id(tag)),
        _quote(device_name(tag)),
        _quote(tag.tag_name),
        _quote(TagDataType(tag.data_type).value),
        str(tag.data_count),
        "1" if tag.retentive else "0",
        _quote(tag.address),
        str(tag.array_start),
        str(tag.array_end),
    )
    return ",".join(cells) + "\r\n"


def _by_name(tags: Mapping[str, Tag] | Iterable[Tag]) -> dict[str, Tag]:
    return unique_records(tags, Tag, lambda tag: tag.tag_name, "tag name")


def _unique_tags(tags: Mapping[str, Tag] | Iterable[Tag]) -> dict[str, Tag]:
    """Return *tags* by name.

    Raises:
        TypeError: *tags* is a single tag, a path or another value that is not a collection. Or an item is not a `Tag`.
        ValueError: Two tags have one name.
    """
    if not isinstance(tags, Mapping):
        tags = list(collection(tags, Tag))
        first: dict[str, Tag] = {}
        for tag in tags:
            if not isinstance(tag, Tag):
                continue  # `unique_records` refuses it.
            other = first.setdefault(tag.tag_name, tag)
            if device_name(other) != device_name(tag):
                device = tag.device or other.device
                assert device is not None  # Only one of them is internal.
                call = 'the nicknames of a CLICK, pass a prefix: read_nicknames("nicknames.csv"'
                if device.kind in PRODUCTIVITY_KINDS:
                    call = 'the tags of a Productivity, pass a prefix: read_tags("line_Basic.csv"'
                elif device.kind in DO_MORE_KINDS:
                    call = 'the tags of a Do-more, pass a prefix: read_tags("line.csv"'
                raise ValueError(
                    f"Two tags have the name {tag.tag_name!r}: one of {_where(other)} and one of "
                    f"{_where(tag)}. A project has each name only once. Give one of them another name. For "
                    f"{call}, prefix={_code(f'{device.name}_')})."
                )
    return _by_name(tags)


def _where(tag: Tag) -> str:
    return "the panel itself" if tag.device is None else tag.device.name


_PLC_NAME = re.compile(r"[A-Za-z0-9_]{1,8}")


def plc_name_problem(device: Device) -> str | None:
    """Return why C-more cannot have a new PLC with the name of *device*, or None."""
    if device.kind not in KINDS or _PLC_NAME.fullmatch(device.name):
        return None  # The tags of another kind come from a project, so C-more has the name.
    return (
        f"{device}: the name of a PLC in C-more has 1 to 8 letters, digits or _. Pass such a name, "
        f"as in {another(device)}."
    )


#: The longest tag name that C-more imports.
MAX_TAG_NAME = 128

#: The fewest and the most characters that C-more imports for an `Ascii_String` tag.
MIN_STRING_CHARS = 2
MAX_STRING_CHARS = 128


def length_problem(tag: Tag) -> str | None:
    """Return why C-more 9.03 and the EA9 editor would refuse the length of *tag*, if it is a string, or None."""
    count = tag.data_count
    if tag.data_type != TagDataType.ASCII_STRING:
        return None
    if tag.device is not None and tag.device.kind in PRODUCTIVITY_KINDS:
        from ._productivity import characters_problem

        return characters_problem(tag)
    if not count % 2 and MIN_STRING_CHARS <= count <= MAX_STRING_CHARS:
        return None
    return (
        f"data_count is {shown(count)}. C-more accepts an even number of characters from {MIN_STRING_CHARS} to "
        f"{MAX_STRING_CHARS} for an Ascii_String tag"
    )


def _check_limits(tag: Tag) -> None:
    owner = f"Tag {tag.tag_name!r}"
    check_length(owner, "tag_name", tag.tag_name, MAX_TAG_NAME)
    if why := length_problem(tag):
        raise ValueError(f"{owner}: {why}. {OPT_OUT}")


def _check_characters(tag: Tag) -> None:
    texts = {
        "its name": tag.tag_name,
        "its address": tag.address,
        "the name of its PLC": device_name(tag),
    }
    check_characters(f"Tag {tag.tag_name!r}", texts.items())


def _format(tags: dict[str, Tag], check_limits: bool) -> str:
    lines = ['"' + '","'.join(TAG_COLUMNS) + '"\r\n']
    for tag in tags.values():
        if check_limits:
            _check_limits(tag)
        for cell in (device_name(tag), tag.tag_name, tag.address):
            if "\r" in cell or "\n" in cell:
                raise ValueError(
                    f"Tag {tag.tag_name!r} has a line break in {cell!r}. No C-more file holds one."
                )
        line = _format_row(tag)
        try:
            line.encode(CSV_ENCODING)
        except UnicodeEncodeError as exc:
            raise ValueError(
                f"Tag {tag.tag_name!r} has the character {line[exc.start]!r}, "
                "which cp1252 does not have."
            ) from None
        lines.append(line)
    return "".join(lines)


def _checked(tags: Mapping[str, Tag] | Iterable[Tag], check_limits: bool) -> dict[str, Tag]:
    """Return *tags* by name, or refuse the PLCs that `write_ea9` refuses.

    Without *check_limits*, a PLC can have any name. But the tags of two machines never get into one file.
    """
    found = _unique_tags(tags) if check_limits else _by_name(tags)
    for tag in found.values():
        _check_characters(tag)
    if problem := two_projects(projects_of(found.values())):
        raise ValueError(problem)
    if problems := compare_plcs(found.values())[0]:
        raise ValueError(problems[0])
    for device in dict.fromkeys(tag.device for tag in found.values() if tag.device is not None):
        if check_limits and (problem := plc_name_problem(device)):
            raise ValueError(f"{problem} {OPT_OUT}")
    return found


def project_csv(tags: Iterable[Tag]) -> str:
    """Return the text of the tag CSV for all tags of one project, with the names that its PLCs have.

    A control character stays, because the project can have it. `tag_text_problem` refuses it in a tag that is
    added or changed.
    """
    return _format(_by_name(tags), False)


def tag_text_problem(tag: Tag) -> str | None:
    """Return why the tag CSV cannot have the texts or the length of *tag*, or None.

    This does not say whether C-more allows the name of its PLC, because the project can have that PLC.
    """
    try:
        _format({tag.tag_name: tag}, True)
        _check_characters(tag)
    except ValueError as err:
        return str(err)
    return None


def format_tags_csv(tags: Mapping[str, Tag] | Iterable[Tag], *, check_limits: bool = True) -> str:
    """Return the text of the tag CSV that C-more writes for *tags*.

    *tags* is the dict that `read_tags_csv` returns, or any iterable of `Tag` objects. The
    rows keep the order of *tags*. The header row is always written, so no tags give the
    file of an empty project. Text cells are quoted and number cells are not. Lines end in
    CRLF. To write the file yourself, encode the text as cp1252 and write the bytes
    unchanged. `write_tags_csv` does that.

    A tag that C-more refused to import in a round trip is refused: a tag name longer than
    128 characters, and an `Ascii_String` tag whose `data_count` is odd or outside 2 to 128. For a Productivity,
    C-more accepts 1 to 128 characters, also an odd number, and at most 50 for an SSTR. A PLC of a kind that `Device`
    names is refused if its name does not have 1 to 8 letters, digits or ``_``, the names that the help of C-more
    allows. Pass *check_limits* False to write such tags anyway.

    Two PLCs with one name are always refused, because the file has no other way to tell them apart. So are the
    tags of PLCs from two old projects. You can add tags that you made yourself to those of one project.

    Raises:
        TypeError: *tags* is a single tag, a path or another value that is not a collection. Or an item is not a `Tag`.
        ValueError: Two tags share a name, a tag has a control character or one that cp1252 does not
            have, a text cell holds a line break, or a tag is past a limit that *check_limits*
            checks. The message names the tag.
    """
    return _format(_checked(tags, check_limits), check_limits)


def write_tags_csv(
    path: str | Path, tags: Mapping[str, Tag] | Iterable[Tag], *, check_limits: bool = True
) -> int:
    """Write the tag CSV for *tags* to *path* and return the number of tags written.

    The file holds the text of `format_tags_csv`, encoded as cp1252. That function says what
    *check_limits* refuses. Nothing is written if that function raises.
    """
    unique = _checked(tags, check_limits)
    data = _format(unique, check_limits).encode(CSV_ENCODING)
    Path(path).write_bytes(data)
    return len(unique)


#: The start, the tag name and the end of a row that C-more Micro wrote. It quotes only the name,
#: and it does not double a quote inside it. Its Retentive is True or False.
_MICRO_ROW = re.compile(r'(\d+,[^",]*,")(.*)("(?:,[^",]*){2},(?:True|False)(?:,[^",]*){3})')
_MICRO_RETENTIVE = {"False": False, "True": True}
#: The driver for Modbus TCP. C-more Micro exports the character ' before its addresses. The project does not have it.
MODBUS_TCP = 211


def _csv_lines(text: str) -> tuple[list[str], set[int]]:
    """Return the lines of *text* for the `csv` module, and the numbers of C-more Micro's rows.

    In a row of C-more Micro, each quote inside the name is doubled, as the `csv` module needs it.
    """
    lines, micro = [], set()
    for number, line in enumerate(io.StringIO(text, newline=""), 1):
        row = line.rstrip("\r\n")
        if match := _MICRO_ROW.fullmatch(row):
            start, name, end = match.groups()
            line = start + name.replace('"', '""') + end + line[len(row) :]
            micro.add(number)
        lines.append(line)
    return lines, micro


def _to_int(value: str, column: str, where: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{where}: {column} {value!r} is not a whole number.") from None


def _csv_device(name: str, protocol: int) -> Device | None:
    """Return the PLC of a row, or None for an internal tag."""
    if (name == INTERNAL_DEVICE) != (protocol == 0):
        raise ValueError(
            f"DeviceName is {name!r} and ProtocolID is {protocol}. Only {INTERNAL_DEVICE} has the "
            "ProtocolID 0."
        )
    return Device(protocol, name) if protocol else None


def _parse_row(row: list[str], where: str, is_micro: bool) -> Tag:
    if not row:
        raise ValueError(f"{where}: the line is blank.")
    if len(row) != len(TAG_COLUMNS):
        raise ValueError(f"{where}: expected {len(TAG_COLUMNS)} cells, found {len(row)}.")
    if any("\r" in cell or "\n" in cell for cell in row):
        raise ValueError(f"{where}: a cell holds a line break. A quote may be missing.")
    if row[5] in _MICRO_RETENTIVE and not is_micro:
        raise ValueError(
            f"{where}: Retentive is {row[5]}, as in a file of C-more Micro, but the rest of the line "
            "is not as C-more Micro writes it."
        )
    numbers = {
        column: _to_int(row[index], column, where)
        for index, column in enumerate(TAG_COLUMNS)
        if column in ("ProtocolID", "DataCount", "ArrayStart", "ArrayEnd")
    }
    retentive = _MICRO_RETENTIVE.get(row[5])
    if retentive is None:
        number = _to_int(row[5], "Retentive", where)
        if number not in (0, 1):
            raise ValueError(f"{where}: Retentive {row[5]!r} is not 0 or 1.")
        retentive = bool(number)
    address = row[6]
    if is_micro and numbers["ProtocolID"] == MODBUS_TCP:
        address = address.removeprefix("'")
    try:
        return Tag(
            device=_csv_device(row[1], numbers["ProtocolID"]),
            tag_name=row[2],
            data_type=row[3],
            data_count=numbers["DataCount"],
            retentive=retentive,
            address=address,
            array_start=numbers["ArrayStart"],
            array_end=numbers["ArrayEnd"],
        )
    except ValueError as err:
        raise ValueError(f"{where}: {err}") from None


def read_tags_csv(path: str | Path) -> dict[str, Tag]:
    """Read a tag CSV that C-more or C-more Micro wrote and return its tags by name, in file order.

    The file is read as cp1252. A header-only file gives an empty dict. Retentive is 1 or 0 in a
    file of C-more 9.03, and True or False in a file of C-more Micro 4.51. C-more Micro does not
    double a quote inside a tag name. This function reads such a name as it is in the project, if
    no other program has saved the file.

    The CSV does not say which PLC a tag is from, only the name of the PLC. So do not merge the files of two machines
    whose PLCs have the same name. pycmore cannot refuse them, and a button for one machine can then run the other.

    Raises:
        ValueError: If the file starts with a byte-order mark, the file is not cp1252 text,
            the header is not C-more's, a row does not have nine cells, a number cell is not
            a whole number, a line is blank, a cell holds a line break, Retentive is not 0 or 1,
            a row with True or False is not as C-more Micro writes it, a DataType is not a
            `TagDataType`, only one of DeviceName and ProtocolID is that of an internal tag, an
            internal tag has an address, or two rows have the same TagName. The message names the
            file and, for a row, its line.
    """
    name = Path(path).name
    data = Path(path).read_bytes()
    if data.startswith(BYTE_ORDER_MARKS):
        raise ValueError(
            f"{name} starts with a byte-order mark, so it is in UTF-8 or UTF-16. C-more's tag CSV "
            "is in Windows-1252. Save the file in Windows-1252, which some editors call ANSI."
        )
    try:
        text = data.decode(CSV_ENCODING)
    except UnicodeDecodeError as exc:
        raise ValueError(f"{name} is not cp1252 text: {exc}") from None
    lines, micro = _csv_lines(text)
    reader = csv.reader(lines)
    tags: dict[str, Tag] = {}
    try:
        header = next(reader, None)
        if header is None or tuple(header) != TAG_COLUMNS:
            raise ValueError(f"{name} does not start with the header row of a tag CSV.")
        for row in reader:
            where = f"{name} line {reader.line_num}"
            tag = _parse_row(row, where, reader.line_num in micro)
            if tag.tag_name in tags:
                raise ValueError(f"{where}: the tag name {tag.tag_name!r} is on an earlier line.")
            tags[tag.tag_name] = tag
    except csv.Error as exc:
        raise ValueError(f"{name} line {reader.line_num}: {exc}") from None
    return tags
