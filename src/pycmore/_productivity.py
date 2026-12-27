"""The addresses of a Productivity PLC, and the tag file that the Productivity Suite writes.

`productivity_tag` and `suite_tags` do the work of `Device.tag` and `Device.read_tags`. The format note is in
`docs/formats/tags.md`.

An address has a type and a number, a place in an array, or a place in a module. The Suite writes `S16-000001`, and
C-more writes `S16000001`. C-more reads the digits as text, so an import adds a second tag for `S161`. That is why
`productivity_tag` always writes 6 digits.
"""

from __future__ import annotations

import csv
import io
import re
import warnings
from collections.abc import Mapping
from dataclasses import dataclass, replace
from difflib import get_close_matches
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple

from ._common import first_five, shown, too_long
from .tags import PRODUCTIVITY_KINDS, Cells, Device, Place, Tag, TagDataType

T = TagDataType


@dataclass(frozen=True)
class Memory:
    """What C-more knows about an address type."""

    #: The data type that C-more gives a tag when it reads the file of the Productivity Suite.
    data: TagDataType
    #: The other data type that the dialog "Tag Name - Add" offers for the whole address.
    also: tuple[TagDataType, ...] = ()
    #: How many bits the address has, if a tag can be one of them.
    bits: int = 0
    #: The most characters of a string.
    characters: int = 0
    #: Whether a panel cannot write the address. This is what the help of C-more says.
    read_only: bool = False
    #: How many indexes an element has.
    indexes: int = 0
    #: Whether the address is a point of a module, such as `0.1.1.5`.
    module: bool = False
    #: Whether the Productivity Suite makes the tags of this type itself.
    system: bool = False


_SIGNED_16 = Memory(T.SIGNED_INT_16, (T.UNSIGNED_INT_16,), bits=16)
_UNSIGNED_16 = Memory(T.UNSIGNED_INT_16, (T.SIGNED_INT_16,), bits=16)
_SIGNED_32 = Memory(T.SIGNED_INT_32, (T.UNSIGNED_INT_32,), bits=32)
_MODULE_32 = replace(_SIGNED_32, bits=0, module=True)
_ELEMENTS = {
    "C": Memory(T.DISCRETE),
    "US8": replace(_UNSIGNED_16, bits=8),
    "S16": _SIGNED_16,
    "US16": _UNSIGNED_16,
    "BCD16": Memory(T.BCD_INT_16, bits=16),
    "S32": _SIGNED_32,
    "BCD32": Memory(T.BCD_INT_32, bits=32),
    "F32": Memory(T.FLOATING_PT_32),
    "STR": Memory(T.ASCII_STRING, characters=128),
}

#: The 38 address types that C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51 accepted. `AR1C` is an array with
#: one index, and `AR2C` one with two.
MEMORY: Mapping[str, Memory] = MappingProxyType(
    {
        **_ELEMENTS,
        "SBR": Memory(T.DISCRETE, read_only=True, system=True),
        "SBRW": Memory(T.DISCRETE, system=True),
        "SWR": replace(_SIGNED_16, read_only=True, system=True),
        "SWRW": replace(_SIGNED_16, system=True),
        "SSTR": Memory(T.ASCII_STRING, characters=50, read_only=True, system=True),
        **{
            f"AR{n}{name}": replace(element, indexes=n)
            for name, element in _ELEMENTS.items()
            for n in (1, 2)
        },
        "DI": Memory(T.DISCRETE, read_only=True, module=True),
        "DO": Memory(T.DISCRETE, module=True),
        "MST": Memory(T.DISCRETE, read_only=True, module=True),
        "AIS32": replace(_MODULE_32, read_only=True),
        "AOS32": _MODULE_32,
        "AIF32": Memory(T.FLOATING_PT_32, read_only=True, module=True),
    }
)

_MOST_NUMBER = 999_999
_MOST_INDEX = 65_535
# The parts of a place in a module, with the lowest and the highest number that the programs accepted. The help of
# C-more gives slot 16 and point 256 too, but the programs refused both.
_MODULE_PARTS = (("group", 0, 99), ("base", 0, 5), ("slot", 0, 15), ("point", 1, 255))

# No type is the start of another one followed by a digit, so `S161` can only be the address 1 of S16.
_TYPE = "|".join(sorted(MEMORY, key=len, reverse=True))
_START = re.compile(rf"({_TYPE})(?![A-Z])-?(.*)")
_NUMBER = re.compile(r"([0-9]+)(.*)")
_INDEXES = re.compile(r"((?:\([0-9]+\))*)(.*)")
_BIT = re.compile("/([0-9]+)")
_PLACE = re.compile(r"[0-9]+(?:\.[0-9]+){3}")
# An address as the programs store it. C-more 9.03 writes a tab after AR1US8 if a user picks a bit of it in the dialog.
_STORED = re.compile(rf"((?:{_TYPE})\t?)([0-9][0-9.]*(?:\([0-9]+\))*)(?:/([0-9]+))?")


class Address(NamedTuple):
    """An address in numbers, so that two spellings of it are equal."""

    memory: str
    #: The number, or the four numbers of the place in a module.
    numbers: tuple[int, ...]
    indexes: tuple[int, ...] = ()
    bit: int | None = None

    @property
    def whole(self) -> str:
        """The address without the bit, as C-more writes it."""
        if len(self.numbers) > 1:
            return self.memory + ".".join(map(str, self.numbers))
        return f"{self.memory}{self.numbers[0]:06}" + "".join(f"({i})" for i in self.indexes)

    def __str__(self) -> str:
        """Return the address as C-more exports it."""
        return self.whole if self.bit is None else f"{self.whole}/{self.bit:02}"


def parse_address(text: str) -> Address:
    """Return the address *text*, as the Productivity Suite or C-more writes it.

    Raises:
        ValueError: C-more does not accept the address, or it is a bit that the address does not have. The message
            says why and does not end in a period.
    """
    if why := too_long(text):
        raise ValueError(why)
    spelled = text.strip().upper()
    if (match := _START.fullmatch(spelled)) is None:
        raise ValueError(f"{text!r} is not an address of a Productivity. {_type_advice(spelled)}")
    name, rest = match.groups()
    return (_module_place if MEMORY[name].module else _numbered)(name, rest)


def _type_advice(spelled: str) -> str:
    """Return what to write instead of *spelled*, which has no address type."""
    match = re.match(r"([A-Z]+[0-9]*)-|([A-Z]+)", spelled)
    if match and (close := get_close_matches(match[1] or match[2], MEMORY, 1, 0.7)):
        return f"Did you mean {_example(close[0])}?"
    simple = [name for name, memory in MEMORY.items() if not memory.indexes]
    return (
        f"Write its type first, as in S16-000001. The types are {', '.join(simple)}, and AR1 or AR2 before a type "
        "for an array"
    )


def _example(name: str) -> str:
    """Return an address of the type *name* as the Productivity Suite writes it."""
    if MEMORY[name].module:
        return f"{name}-0.1.1.1"
    return f"{name}-000001" + "(1)" * MEMORY[name].indexes


def _module_place(name: str, rest: str) -> Address:
    if not _PLACE.fullmatch(rest):
        why = f"{name} needs the group, the base, the slot and the point of a module, as in {_example(name)}"
        if "/" in rest:
            why = f"C-more offers no bit of an {name} value"
        raise ValueError(why)
    numbers = tuple(map(int, rest.split(".")))
    for number, (part, low, high) in zip(numbers, _MODULE_PARTS, strict=True):
        if not low <= number <= high:
            raise ValueError(
                f"{name}-{rest} has the {part} {shown(number)}. C-more accepts {low} to {high}"
            )
    return Address(name, numbers)


def _numbered(name: str, rest: str) -> Address:
    memory = MEMORY[name]
    if (match := _NUMBER.fullmatch(rest)) is None:
        raise ValueError(f"{name} needs a number, as in {_example(name)}")
    number, rest = int(match[1]), match[2]
    if not 1 <= number <= _MOST_NUMBER:
        raise ValueError(
            f"the number of {name}-{match[1]} is out of range. It must be 1 to {_MOST_NUMBER}"
        )
    start = f"{name}-{number:06}"
    match = _INDEXES.fullmatch(rest)
    assert match is not None  # Both parts can be empty.
    indexes, rest = tuple(map(int, re.findall("[0-9]+", match[1]))), match[2]
    if len(indexes) != memory.indexes or rest[:1] in ("(", "["):
        raise ValueError(_index_advice(name, start))
    for index in indexes:
        if not 1 <= index <= _MOST_INDEX:
            raise ValueError(f"{start} has the index {shown(index)}. It must be 1 to {_MOST_INDEX}")
    start += "".join(f"({index})" for index in indexes)
    if not rest:
        return Address(name, (number,), indexes)
    if (match := _BIT.fullmatch(rest)) is None:
        advice = f"Write a bit as {start}/3" if memory.bits else f"Write {start}"
        raise ValueError(f"C-more does not know {rest!r} after {start}. {advice}")
    bit = int(match[1])
    if not memory.bits:
        why = "is a bit already" if memory.data is T.DISCRETE else "has no bits that C-more offers"
        raise ValueError(f"{start} {why}. Write {start}")
    if bit >= memory.bits:
        raise ValueError(f"{start} has the bits 0 to {memory.bits - 1}, not {shown(bit)}")
    return Address(name, (number,), indexes, bit)


def _index_advice(name: str, start: str) -> str:
    """Return why the indexes after *start*, an address of the type *name*, are wrong."""
    count = MEMORY[name].indexes
    if not count:
        advice = f" An element of an array is AR1{start}(1)" if name in _ELEMENTS else ""
        return f"{name} is not an array, so {start} has no index.{advice}".removesuffix(".")
    many = "one index" if count == 1 else "two indexes"
    return f"a tag has one element of an array. For {name}, write {many}: {start}{'(1)(2)'[: 3 * count]}"


def _stored(tag: Tag) -> Address | None:
    """Return the address of *tag*, or None if C-more would not accept the text."""
    if not _STORED.fullmatch(tag.address):
        return None
    try:
        return parse_address(tag.address.replace("\t", ""))
    except ValueError:
        return None


def check_address(tag: Tag) -> str | None:
    """Return why the driver for a Productivity would not take the address of *tag*, or None."""
    try:
        found = parse_address(tag.address.replace("\t", ""))
    except ValueError as err:
        # The messages have the dash of the Productivity Suite, and an import of C-more refuses it. A text in quotes
        # is the user's.
        return re.sub("('.*')|(?<=[A-Z0-9])-(?=[0-9])", lambda match: match[1] or "", str(err))
    if not _STORED.fullmatch(tag.address):
        return f"C-more does not read the address {tag.address!r}. Write {found}"
    memory = MEMORY[found.memory]
    types = (memory.data, *memory.also) if found.bit is None else (T.DISCRETE,)
    if tag.data_type not in types:
        what = (
            f"a bit of {found.memory}"
            if found.bit is not None
            else f"an address of the type {found.memory}"
        )
        return f"{what} is {' or '.join(types)}, not {TagDataType(tag.data_type).value}"
    return None


def spelled(tag: Tag) -> str:
    """Return the address of *tag* with two digits for the bit, as C-more exports it.

    The other digits stay as they are, because C-more compares them as text.
    """
    if _stored(tag) is None or not (match := _STORED.fullmatch(tag.address)):
        return tag.address
    memory, address, bit = match.groups()
    return f"{memory}{address}" + ("" if bit is None else f"/{int(bit):02}")


def address_cells(tag: Tag) -> Cells:
    """Return how a project stores the address of *tag*, which `check_address` accepts.

    The digits stay as they are, because the project that the tag is from can have fewer than 6.
    """
    match = _STORED.fullmatch(tag.address)
    assert match is not None
    memory, address, bit = match.groups()
    return Cells(memory, address) if bit is None else Cells(memory, address, int(bit))


def place(tag: Tag) -> Place | None:
    """Return where *tag* is in the PLC, or None if its address is not valid. A bit is in the place of its word."""
    if tag.device is None or (found := _stored(tag)) is None:
        return None
    count = 1 if found.bit is not None else max(1, MEMORY[found.memory].bits)
    return Place(tag.device.name, found.whole, found.bit or 0, found.bit is None, count, str(found))


def is_read_only(tag: Tag) -> bool:
    """Return whether the help of C-more says that a panel cannot write the address of *tag*."""
    found = _stored(tag)
    return found is not None and MEMORY[found.memory].read_only


def characters_problem(tag: Tag) -> str | None:
    """Return why C-more 9.03 and the EA9 editor would refuse the length of *tag*, a string, or None."""
    found = _stored(tag)
    most = (MEMORY[found.memory].characters if found else 0) or MEMORY["STR"].characters
    if 1 <= tag.data_count <= most:
        return None
    what = found.memory if found else "a string"
    return (
        f"data_count is {shown(tag.data_count)}. C-more accepts 1 to {most} characters for {what}"
    )


def _need_productivity(device: Device) -> None:
    if device.kind not in PRODUCTIVITY_KINDS:
        raise ValueError(
            f"read_tags reads the tag file of the Productivity Suite, and {device} is not a Productivity. For a "
            'CLICK, use read_nicknames("nicknames.csv"). For another PLC, take the tags from your project, with '
            'read_tags_csv("plant/tags.csv").'
        )


def productivity_tag(
    device: Device,
    name: str,
    address: str,
    data_type: TagDataType | str | None = None,
    data_count: int | None = None,
) -> Tag:
    """Return what ``device.tag(name, address, data_type, data_count=data_count)`` returns."""
    if not isinstance(address, str):
        raise TypeError(
            f"Tag {name!r}: address is {address!r}. Pass a string, such as 'S16-000001'."
        )
    try:
        found = parse_address(address)
    except ValueError as err:
        why = str(err)
        try:
            parse_address(str(name))
        except ValueError:
            pass
        else:
            why = (
                f'the address is {address!r}. The name comes first: plc.tag("{address}", "{name}")'
            )
        raise ValueError(f"Tag {name!r}: {_sentence(why)}") from None
    memory = MEMORY[found.memory]
    is_text = memory.data is T.ASCII_STRING
    if is_text and data_count is None:
        raise ValueError(
            f"Tag {name!r}: {found} is a string, and its address does not say how long it is. Pass data_count= with "
            "the Number of Characters that it has in the Productivity Suite."
        )
    if data_count is not None and not is_text:
        raise ValueError(f"Tag {name!r}: data_count is only for a string, and {found} is none.")
    if data_type is None:
        data_type = memory.data if found.bit is None else T.DISCRETE
    tag = Tag(name, data_type, str(found), device, 1 if data_count is None else data_count)
    if why := check_address(tag) or (characters_problem(tag) if is_text else None):
        raise ValueError(f"Tag {name!r}: {_sentence(why)}")
    return tag


def _sentence(text: str) -> str:
    return text if text.endswith("?") else f"{text}."


_ID, _NAME, _CHARACTERS = "System ID", "Tag Name", "Number of Characters"
# No one has shown us how the Suite writes an element with two indexes. If it writes a comma without quotes, the
# address is in two cells.
_FIRST_HALF, _SECOND_HALF = re.compile(r"AR2[A-Z0-9]+-?[0-9]+\([0-9]+"), re.compile(r"\s*[0-9]+\)")
_TWO_INDEXES = re.compile(r"\(([0-9]+)\s*,\s*([0-9]+)\)")


class _UnknownAddress(Exception):
    """The address of a row is not one that C-more has. The arguments are the name and the address."""


def suite_tags(
    device: Device, path: str | Path, prefix: str = "", system_tags: bool = False
) -> list[Tag]:
    """Return what ``device.read_tags(path, prefix, system_tags=system_tags)`` returns."""
    _need_productivity(device)
    if not isinstance(prefix, str):
        raise TypeError(f"prefix is {prefix!r}. Pass a string, such as 'LINE1_'.")
    file = Path(path)
    data = file.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    # A comment can have a line break, so the number of a row is not that of its line.
    rows = csv.reader(io.StringIO(text, newline=""), strict=True)
    tags, unknown = [], []
    start = 1
    try:
        header = [cell.strip().removeprefix("##").strip() for cell in next(rows, [])]
        if not {_ID, _NAME, _CHARACTERS} <= set(header):
            raise ValueError(
                f"{file.name} is not a tag file of the Productivity Suite. Its first line must have the columns "
                f"{_ID}, {_NAME} and {_CHARACTERS}. The Suite writes the file next to the project when you save, "
                "with a name such as line_Basic.csv."
            )
        start = rows.line_num + 1
        for row in rows:
            if row and not row[0].startswith("##"):
                try:
                    tag = _suite_tag(device, header, row, prefix, system_tags)
                except _UnknownAddress as err:
                    name, address = err.args
                    unknown.append(f"line {start} {name!r} ({address})")
                    tag = None
                except ValueError as err:
                    raise ValueError(f"{file.name} line {start}: {err}") from None
                if tag is not None:
                    tags.append(tag)
            start = rows.line_num + 1
    except csv.Error as err:
        raise ValueError(f"{file.name} line {start}: {err}.") from None
    if unknown:
        what = "1 tag, because C-more does not have its address"
        if len(unknown) > 1:
            what = f"{len(unknown)} tags, because C-more does not have their addresses"
        warnings.warn(
            f"{file.name}: read_tags left out {what}: {first_five(unknown)}.", stacklevel=3
        )
    return tags


def _suite_tag(
    device: Device, header: list[str], row: list[str], prefix: str, system_tags: bool
) -> Tag | None:
    """Return the tag of *row*, or None if it has no System ID or is a system tag that the user did not ask for.

    Raises:
        _UnknownAddress: C-more does not have the address.
        ValueError: The row is not one of the Suite.
    """
    at = header.index(_ID)
    if len(row) == len(header) + 1 and (
        _FIRST_HALF.fullmatch(row[at]) and _SECOND_HALF.fullmatch(row[at + 1])
    ):
        row = [*row[:at], f"{row[at]},{row[at + 1]}", *row[at + 2 :]]
    if len(row) != len(header):
        raise ValueError(f"the row has {len(row)} cells, and the header has {len(header)}.")
    cells = dict(zip(header, row, strict=True))
    address, name = _TWO_INDEXES.sub(r"(\1)(\2)", cells[_ID].strip()), cells[_NAME].strip()
    if not address:
        return None  # The import of C-more makes no tag of such a row either.
    match = _START.fullmatch(address.upper())
    memory = MEMORY[match[1]] if match else None
    if memory and memory.system and not system_tags:
        return None
    try:
        parse_address(address)
    except ValueError:
        raise _UnknownAddress(name, cells[_ID].strip()) from None
    if not name:
        raise ValueError(f"{address} has no {_NAME}.")
    count = None
    if memory and memory.characters:
        said = cells[_CHARACTERS].strip()
        if not said.isdecimal() or not int(said):
            raise ValueError(f"Tag {name!r}: {_CHARACTERS} is {said!r}. A string needs a number.")
        # The import of C-more shortens a longer string too.
        count = min(int(said), memory.characters)
    return productivity_tag(device, prefix + name, address, data_count=count)
