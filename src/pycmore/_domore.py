"""The tags of a Do-more, and the tag file that Do-more Designer exports for C-more.

`do_more_tag` and `exported_tags` do the work of `Device.tag` and `Device.read_tags`. `_plcs` has the rules for the
addresses. The format note is in `docs/formats/tags.md`.
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Iterator
from pathlib import Path

from ._common import first_five, too_long
from ._plcs import NONE, PLCS, address_text, check_address, do_more_cells
from .tags import DO_MORE_PROTOCOL, Device, Tag, TagDataType, length_problem

_EXPORT = 'In Do-more Designer, choose File > Export > C-more Tags with "Built-ins Only"'
#: The version of the export for the driver of `Device("do-more")`, and of the one for symbolic addresses.
_BUILT_IN, _SYMBOLIC = "2", "3"
_VERSION = re.compile(r"#DM_EXPORT_VERSION\s+([^\s,;]+)([,;]*)")
_COLUMNS = 5


def do_more_tag(
    device: Device,
    name: str,
    address: str,
    data_type: TagDataType | str | None = None,
    data_count: int | None = None,
) -> Tag:
    """Return what ``device.tag(name, address, data_type, data_count=data_count)`` returns."""
    if not isinstance(address, str):
        raise TypeError(f"Tag {name!r}: address is {address!r}. Pass a string, such as 'V10'.")
    if why := too_long(address):
        raise ValueError(f"Tag {name!r}: {why}.")
    try:
        cells = do_more_cells(address)
    except ValueError as err:
        why = str(err)
        try:
            do_more_cells(str(name))
        except ValueError:
            pass
        else:
            why = (
                f'the address is {address!r}. The name comes first: plc.tag("{address}", "{name}")'
            )
        raise ValueError(f"Tag {name!r}: {why}.") from None
    text = address_text(DO_MORE_PROTOCOL, cells)
    memory = PLCS[DO_MORE_PROTOCOL].memories[cells.memory]
    if data_count is None:
        data_count = memory.characters or 1
    elif not memory.characters:
        raise ValueError(f"Tag {name!r}: data_count is only for a string, and {text} is none.")
    if data_type is None:
        data_type = memory.types[0] if cells.bit == NONE else TagDataType.DISCRETE
    tag = Tag(name, data_type, text, device, data_count)
    if why := check_address(tag) or length_problem(tag):
        raise ValueError(f"Tag {name!r}: {why}.")
    return tag


def exported_tags(
    device: Device, path: str | Path, prefix: str = "", system_tags: bool = False
) -> list[Tag]:
    """Return what ``device.read_tags(path, prefix, system_tags=system_tags)`` returns."""
    if not isinstance(prefix, str):
        raise TypeError(f"prefix is {prefix!r}. Pass a string, such as 'LINE1_'.")
    file = Path(path)
    tags, unknown = [], []
    for line, name, kind, element in _tag_rows(file):
        if not name or (name.startswith("$") and not system_tags):
            continue
        try:
            # The other types have the names of `TagDataType`. The import of C-more takes the length of a string
            # from the memory type too, and not from the block list of the file.
            data_type = TagDataType["ASCII_STRING" if kind == "STRING" else kind]
            tags.append(do_more_tag(device, prefix + name, element, data_type))
        except (KeyError, ValueError):
            unknown.append(f"line {line} {name!r} ({element}, {kind})")
    if unknown:
        driver = "the C-more driver for the built-in memory"
        what = f"1 tag, because {driver} does not have its address with this data type"
        if len(unknown) > 1:
            what = f"{len(unknown)} tags, because {driver} does not have their addresses with these data types"
        warnings.warn(
            f"{file.name}: read_tags left out {what}: {first_five(unknown)}.", stacklevel=3
        )
    elif not tags:
        warnings.warn(
            f'{file.name} has no nickname of yours, so read_tags returns no tag. Export it again with "All Nicknames" '
            'checked. If you have exported before in the same session of Do-more Designer, press "UN-Ignore" first.',
            stacklevel=3,
        )
    return tags


def _tag_rows(file: Path) -> Iterator[tuple[int, str, str, str]]:
    """Yield the number of the line, the nickname, the data type and the element of each tag in *file*.

    Raises:
        ValueError: The file is not an export for the driver, its end is missing, or a row lacks a column.
    """
    data = file.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", "replace")
    if (version := _VERSION.match(text)) is None:
        raise ValueError(
            f"{file.name} is not a tag file of Do-more Designer, because it does not start with "
            f"#DM_EXPORT_VERSION. {_EXPORT}."
        )
    if version[1] == _SYMBOLIC:
        raise ValueError(
            f'{file.name} was exported with "Symbolic (All)", and pycmore writes the driver for the built-in memory. '
            f"{_EXPORT}."
        )
    if version[1] != _BUILT_IN:
        raise ValueError(
            f"{file.name} has the export version {version[1]}, and pycmore knows only version {_BUILT_IN}. {_EXPORT}. "
            "If the version stays the same, import the file in C-more, and take the tags from that project."
        )
    if version[2]:
        raise ValueError(
            f"{file.name} was saved by a spreadsheet, which changed its lines. Use the file as Do-more Designer wrote "
            "it, or export it again."
        )
    lines = enumerate(text.splitlines(), 1)
    for _, line in lines:
        if line.startswith("#BEGIN DM_NICKNAMES"):
            break
    for number, line in lines:
        if line.startswith("#END"):
            return
        if not line.strip() or line.startswith("//"):
            continue
        row = [cell.strip() for cell in line.rsplit(",", _COLUMNS - 1)]
        if len(row) != _COLUMNS:
            raise ValueError(
                f"{file.name} line {number}: the row has {len(row)} cells, and a tag has {_COLUMNS}. Export the file "
                "again."
            )
        yield number, row[0], row[1], row[2]
    raise ValueError(
        f"{file.name} is not complete, because its list of tags has no end. Export the file again."
    )
