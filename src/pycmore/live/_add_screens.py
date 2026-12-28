"""Compare the tags, the messages and the size of generated screens with the project that is open.

C-more 9.03, the EA9 editor and C-more Micro import a screen together with its tags. An import uses a
tag of the project only if it has the same name and the same values as the tag of the file. The case of
the name and the zeros of an address such as `X001` count too. If the project has the name with
another value, the import adds a second tag, such as `Pump1_Cmd(1)`, and the imported screens use that
one. No program shows a message. An import finds the PLC by its `DeviceID`, not by its name. It compares
an address by the cells of its row, `Cells`, not by its text. If the caller of `write_ea9` passed no
workspace, `DEV001` has the `DeviceID` 2 in the file, and a CLICK with another name has one that
follows from the name. docs/research/screen-import-tags.md has the runs that showed what counts in
each program, and `Editor` has the differences as data.

`check_tags` finds these tags before the import, and `choice` says what the user can do.
`check_messages` compares the messages of a C-more Micro. No function here changes a file or C-more.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any

from .._addresses import PROTOCOLS, address_cells, check_address, place
from .._common import word_list
from ..events import TagTrigger
from ..messages import Message
from ..tags import (
    CLICK_PROTOCOL,
    DO_MORE_PROTOCOL,
    KINDS,
    PRODUCTIVITY_PROTOCOL,
    Cells,
    Device,
    Tag,
    TagDataType,
    device_name,
    family,
    protocol_id,
    usual_values,
)
from ..tags import place as place_in_words
from ._cmore import Target, TargetError, below, canvas, mdi_windows
from ._editors import CM5, Editor
from ._project import (
    IP_ADDRESS,
    SERIAL_PORT,
    TCP_PORT,
    DeviceRow,
    Project,
    _check_tags,
    _limit_problems,
    cells_from_row,
    new_address,
    row_problems,
    tag_problems,
)
from ._screenshot import _content_size, is_blank
from ._win32 import Capture, NoAnswer, System, WindowGone


@dataclass(frozen=True)
class Conflict:
    """A tag of the screens that would not end up on the right tag of the project, or for which
    pycmore cannot tell.

    `code` is one of these:

    - `system`: C-more has a system tag with this name. Case does not count.
    - `left_out`: The project has the name, and pycmore cannot read that tag. Case does not count.
    - `case`: The project has the name with other upper and lower case.
    - `different`: The project has the name, and `fields` lists what differs.
    - `device`: `_find_plc` does not find the PLC of the tag in the project.
    - `missing`: The project lacks the tag, and `push` cannot add it.

    `project` is the tag in C-more. `edited` is the tag in tags.csv, if that differs from C-more.
    `second` is the name of the tag that C-more would add. It is "" for `device` and `missing`, and if no run
    showed what C-more does. `tested` is False then. `fixes` names what the user can do. Each is a key of
    `FIXES`. `other` is the name in the project that differs in case. `plc` is the PLC of the project for the tag.
    For `device` it is that of the file, `own` the one that has its name in the project, and `plcs` has the PLCs on
    which the user can put the tag. `address` is what the file has as another address, in words. `only_copied` says that
    the file can have the project's tag only with the argument `workspace`. `addable` says that the user can give the
    tag another name in the code, and `push` adds it then. For `device`, it says that the user need not add the tag in
    C-more first.
    """

    code: str
    name: str
    yours: Tag
    reason: str
    fixes: tuple[str, ...]
    fields: tuple[str, ...] = ()
    project: Tag | None = None
    edited: Tag | None = None
    uses: int = 0
    events: tuple[int, ...] = ()
    second: str = ""
    other: str = ""
    plc: DeviceRow | None = None
    plcs: tuple[DeviceRow, ...] = ()
    own: DeviceRow | None = None
    address: str = ""
    tested: bool = True
    only_copied: bool = False
    addable: bool = True


@dataclass
class Check:
    """The result of `check_tags`.

    `add` holds the tags that go into tags.csv. `waiting` names the tags that tags.csv has already
    and C-more does not. `unchanged` counts the tags that C-more has. `can_import` says that pycmore refuses only
    because `push` cannot add some tags. An import of the file adds them on the right PLC.
    """

    add: list[Tag] = field(default_factory=list)
    waiting: list[str] = field(default_factory=list)
    unchanged: int = 0
    conflicts: list[Conflict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    can_import: bool = False


@dataclass(frozen=True)
class Fix:
    """What the user can do about a conflict.

    `text` is a template, and `choice` fills it in. `copies` lists the fields that get the value of
    the project's tag in the code, and the text names each of them.
    """

    text: str
    copies: tuple[str, ...] = ()


_NEW_NAME = "a name that the project does not have. Upper and lower case do not count."

FIXES: dict[str, Fix] = {
    # The user changes the code.
    "match_project": Fix(
        "Keep {kept}: in your code, set {values}. {write}",
        copies=(
            "tag_name",
            "device",
            "address",
            "data_type",
            "data_count",
            "retentive",
            "array_start",
            "array_end",
        ),
    ),
    "move": Fix(
        "Use a {kind} of the project: in your code, put the tag on {plcs}.{first_add} {write_with_workspace}",
    ),
    "plc_name": Fix(
        "Write the name as the project has it: in your code, put the tag on {plcs}.{first_add} {write_with_workspace}",
    ),
    "rename_code": Fix(
        "Keep both tags: in your code, give your tag " + _NEW_NAME + " {write}",
    ),
    "add_renamed": Fix(
        "Keep both tags: add your tag on {plc} in C-more, under "
        + _NEW_NAME
        + " {pull} In your code, give the tag that name. {write}",
    ),
    "same_cells": Fix(
        "Keep {kept}, with the address as the project stores it. {write_with_workspace}"
    ),
    "pass_workspace": Fix("Use {plc} of the project. {write_with_workspace}"),
    "address_in_code": Fix(
        "Correct the address in your code: make the tag with {device}. {write_with_workspace}",
    ),
    "correct_code": Fix("Correct the tag in your code. {write}"),
    # The user changes tags.csv or the project.
    "add_plc": Fix(
        "Add {plc} in C-more, on {port}.{tag_too} {pull} {write_with_workspace}",
    ),
    "add_plc_renamed": Fix(
        "Add your {kind} in C-more, on {port}. Give the {kind} "
        + _NEW_NAME
        + "{tag_too} {pull} In your code, give its Device that name. {write_with_workspace}",
    ),
    "drop_edit": Fix(
        "Keep the project's tag: in {tags_csv}, give the tag the values that it has in the project."
    ),
    "edit_tag": Fix(
        "Change {kept}: in {tags_csv}, give the tag the values of your file{on}. Then run pycmore "
        "push {folder}. If push refuses, change the tag in C-more and {pull_force}"
    ),
    "edit_in_cmore": Fix(
        "Change the project's tag: in C-more, give the tag the values of your file{on}. {pull}"
    ),
    "rename_project": Fix("Keep your spelling: rename {values} {where}"),
    "rename_other": Fix("Keep {name}: give {other} another name {where}"),
    "address_in_cmore": Fix("Correct the address in C-more: give {own} the {address}. {pull}"),
    "add_in_cmore": Fix("Add the tag of your file in the Tag Name Database of C-more{on}. {pull}"),
}


def _kind(protocol: int) -> str:
    """Return what a message calls a PLC with the driver *protocol*."""
    names = {
        CLICK_PROTOCOL: "CLICK",
        PRODUCTIVITY_PROTOCOL: "Productivity",
        DO_MORE_PROTOCOL: "Do-more",
    }
    return names.get(family(protocol)[0], "PLC")


def _called(plc: DeviceRow) -> str:
    """Return what a message calls *plc*, such as "the CLICK DEV001"."""
    return f"the {_kind(plc.protocol)} {plc.name}"


def _port(plc: DeviceRow) -> str:
    return "Ethernet" if plc.is_ethernet else "the serial port"


def _on(tag: Tag, plc: DeviceRow) -> Tag:
    """Return *tag* on *plc*."""
    return replace(tag, device=Device(plc.protocol, plc.name))


def _differs_in_cells(yours: Tag, theirs: Tag, fields: tuple[str, ...]) -> bool:
    """Return whether both have the same address, and only store it in different cells."""
    return fields == ("address",) and yours.address == theirs.address


def _settings(conflict: Conflict) -> dict[str, Any]:
    """Return the fields that the code must set so that its tag is the one that the project has."""
    yours, kept = conflict.yours, conflict.edited or conflict.project
    if kept is None:
        return {}
    # The PLC of the project can have another name than that of the file. If the file must copy the tag from the
    # workspace, it gets the PLCs from there too, so the code must have the name there.
    copied = conflict.only_copied or _differs_in_cells(yours, kept, conflict.fields)
    names = {device_name(yours)}
    if conflict.plc and not copied:
        names.add(conflict.plc.name)
    return {
        name: getattr(kept, name)
        for name in FIXES["match_project"].copies
        if (
            device_name(kept) not in names
            if name == "device"
            else getattr(kept, name) != getattr(yours, name)
        )
    }


def choice_values(fix: str, conflict: Conflict) -> str:
    """Return the part of the text of *fix* that differs from tag to tag, or ""."""
    if fix == "rename_project":
        return f"{conflict.other} to {conflict.name}"
    if fix != "match_project":
        return ""
    return word_list(
        f"{name}={(str(value) if isinstance(value, str) else value)!r}"
        for name, value in _settings(conflict).items()
    )


def choice(
    fix: str,
    conflict: Conflict,
    folder: Path,
    unpushed: bool,
    *,
    below: bool = False,
    editor: Editor = CM5,
) -> str:
    """Return what *fix* of *conflict* means for the user of the workspace *folder*.

    *unpushed* says that the workspace has edits, so `pull` needs `--force`. With *below*, the text
    refers to a list of `choice_values` below it, and tags with other values can share it. *editor* is the
    program of the project.
    """
    again = f"write the {editor.screens_suffix} file again."
    with_workspace = f"Pass workspace={str(folder)!r} to {editor.writer} and {again}"
    pull = f"run pycmore pull {folder}"
    force = f"{pull} --force. That replaces all your edits, and keeps a copy of them."
    pull_now = force if unpushed else f"{pull}."
    if conflict.address:
        with_workspace += (
            f" If you changed an address in C-more after the last pull, first {pull_now}"
        )
    pull = f"Then {pull_now}"
    tags_csv = folder / "tags.csv"
    plc = conflict.plc
    values = choice_values(fix, conflict)
    if below and values:
        values = "the values below" if fix == "match_project" else "the tags below"
    # The file can have a tag of a PLC that `Device` cannot make only as a copy from the project.
    copied = plc is not None and plc.protocol not in KINDS.values()
    write = f"Then {again}"
    if fix == "match_project":
        settings, usual = _settings(conflict), usual_values(conflict.yours)
        copied = conflict.only_copied or settings.get("device") is not None
        # In place of a usual value in the code, a writer uses the value of the project of `workspace`.
        if any(name in usual and value == usual[name] for name, value in settings.items()):
            write = f"{with_workspace} Another workspace, such as an older project, can have another value."
    return FIXES[fix].text.format(
        kept="the tag of tags.csv" if conflict.edited else "the project's tag",
        values=values,
        write=with_workspace if copied else write,
        write_with_workspace=with_workspace,
        plcs=" or ".join(
            f"{_called(row)} (device={Device(row.protocol, row.name)})" for row in conflict.plcs
        ),
        first_add=""
        if conflict.addable
        else f" If the project does not have this tag on that PLC, first add it there in C-more and {pull_now}",
        tag_too="" if conflict.addable else " Also add the tag of your file on it.",
        device=conflict.own.device() if conflict.own else "",
        pull=pull,
        pull_force=force,
        plc=_called(plc) if plc else "",
        kind=_kind(plc.protocol) if plc else "",
        port=_port(plc) if plc else "",
        own=_called(conflict.own) if conflict.own else "",
        where=f"in C-more. {pull}" if conflict.project else f"in {tags_csv}.",
        on=f", with the device {plc.name}" if plc else "",
        tags_csv=tags_csv,
        folder=folder,
        name=conflict.name,
        other=conflict.other,
        address=conflict.address,
    )


def describe(tag: Tag) -> str:
    """Return the address, the device and the type of *tag* in a few words."""
    kind = TagDataType(tag.data_type).value
    if tag.data_type == TagDataType.ASCII_STRING:
        kind += f" of {tag.data_count} characters"
    elif tag.data_count != 1:
        kind += f", data count {tag.data_count}"
    if (tag.array_start, tag.array_end) != (0, 0):
        kind += f", array {tag.array_start} to {tag.array_end}"
    where = "internal" if tag.is_internal else f"{tag.address} on {device_name(tag)}"
    return f"{where}, {kind}{', retentive' if tag.retentive else ''}"


def _cells(tag: Tag, row: Mapping[str, Any] | None = None) -> Cells:
    """Return how the project stores the address of *tag*: as in *row*, its row, or as `push` writes it.

    For an address that `push` does not write, the cells have only its text."""
    if row:
        return cells_from_row(row)
    if tag.is_internal or protocol_id(tag) in PROTOCOLS and check_address(tag) is None:
        return address_cells(tag)
    return Cells("", tag.address)


def _spot(tag: Tag) -> tuple[object, ...]:
    """Return what two tags at one address have in common, also if they write it in different ways."""
    return (device_name(tag), tag.address) if (at := place(tag)) is None else at[:4]


def _differences(yours: Tag, theirs: Tag, same_cells: bool, editor: Editor) -> tuple[str, ...]:
    """Return the fields that an import into a project of *editor* compares and that differ.

    *yours* has the PLC of the project, and *same_cells* says whether both have the address in the same cells."""
    if yours.is_internal != theirs.is_internal:
        return ("device_name",)
    names = ["data_type", "retentive", "array_start", "array_end"]
    if editor.compares_counts or yours.data_type == TagDataType.ASCII_STRING:
        names.append("data_count")
    found = {name for name in names if getattr(yours, name) != getattr(theirs, name)}
    if not same_cells:
        found.add("address")
    if device_name(yours) != device_name(theirs):
        found.add("device_name")
    return tuple(name for name in _WORDS if name in found)


# What `_reason` calls each field that differs, in the order of the message.
_WORDS = {
    "device_name": "another device",
    "address": "another address",
    "data_type": "another data type",
    "data_count": "another data count",
    "retentive": "another retentive setting",
    "array_start": "another start of the array",
    "array_end": "another end of the array",
}


def _reason(yours: Tag, theirs: Tag, fields: tuple[str, ...]) -> str:
    """Return in words what *fields* says about the two tags. *yours* has the PLC of the project."""
    if yours.is_internal != theirs.is_internal:
        return "one is an internal tag and the other is a tag of a PLC"
    if fields == ("address",):
        if yours.address == theirs.address:
            return "the same address, stored in another way"
        if _spot(yours) == _spot(theirs):
            return "the same address, written in another way"
    return word_list(_WORDS[name] for name in fields)


def _sheet_rows(text: str) -> list[tuple[str | Decimal, ...]]:
    """Return the cells of each row of a recipe sheet. A number is a Decimal, so 4 equals 4.0."""
    number = re.compile(r"-?[0-9]+(\.[0-9]*)?")
    return [
        tuple(Decimal(cell) if number.fullmatch(cell) else cell for cell in line.split("\t"))
        for line in text.splitlines()
    ]


def compare_sheets(
    sheets: Mapping[str, str], folder: Path, editor: Editor
) -> tuple[dict[str, str], list[str]]:
    """Return why each of *sheets* would go wrong in an import, by the name of the sheet, and the notes.

    *sheets* maps the name of each recipe sheet to its text. *folder* is the working folder of *editor*,
    which has a file for each sheet of the project. If the project has another sheet with the same name,
    an import of C-more 9.03 keeps that one and shows no message. The EA9 editor adds the sheet under
    another name, such as `Drinks(1)`, and the imported button uses that one.
    """
    files = {file.stem.casefold(): file for file in (folder / "Recipe").glob("*.csv")}
    found, notes = {}, []
    for name, text in sheets.items():
        if (file := files.get(name.casefold())) is None:
            continue
        try:
            others = _sheet_rows(file.read_bytes().decode("utf-16", "replace"))
        except OSError as error:
            found[name] = f"pycmore could not read {file}: {error.strerror}"
            continue
        rows = _sheet_rows(text)
        if file.stem != name:
            found[name] = f"the project has it as {file.stem}, with other upper and lower case"
        elif rows != others and editor.renames_sheets:
            notes.append(
                f"The project has another recipe sheet {name}. The import adds yours as "
                f"{_second_name(name, (f.stem for f in files.values()))}, and your buttons use that one."
            )
        elif rows != others:
            changed = [row for row in (*rows, *others) if (row in rows) != (row in others)]
            names = {
                str(row[0]).removeprefix("'") or "the row of the tags": None for row in changed
            }
            what = ", ".join(names) or "the order of the recipes"
            found[name] = f"the project has another sheet with this name. They differ in: {what}"
    return found, notes


def _second_name(name: str, taken: Iterable[str]) -> str:
    """Return the name that C-more gives the tag that it adds: the first free `name(1)`."""
    folded = {other.casefold() for other in taken}
    number = 1
    while f"{name}({number})".casefold() in folded:
        number += 1
    return f"{name}({number})"


@dataclass(frozen=True)
class _Found:
    """What `_find_plc` says about a PLC of the file.

    `plc` is the PLC of the project for its tags, and `note` what the user should know. If `plc` is None, the other
    fields have the meaning of those of `Conflict`.
    """

    plc: DeviceRow | None = None
    note: str = ""
    reason: str = ""
    fixes: tuple[str, ...] = ()
    plcs: tuple[DeviceRow, ...] = ()
    own: DeviceRow | None = None
    address: str = ""


# What a message calls each column of an address.
_ADDRESS_WORDS = {
    IP_ADDRESS: "IP address",
    TCP_PORT: "PLC port",
    SERIAL_PORT: "serial port",
    "StationNumber": "station",
    "Addr": "station",
}


def _at_the_address(plc: DeviceRow, rows: Iterable[DeviceRow]) -> list[DeviceRow]:
    """Return those of *rows* that have the address of *plc*, a PLC of the file.

    If none has it, a value that the file can have only because nobody typed one does not count. Two such values are
    equal also if the drivers have different ones, such as the station 1 of a CLICK and the station 0 of a Do-more.
    """
    mine = plc.address_parts
    new = new_address(plc.protocol)
    typed = {column: value for column, value in mine.items() if value != new.get(column)}
    if plc.is_ethernet and IP_ADDRESS not in mine:
        return []
    others = [(row, row.address_parts) for row in rows if row.is_ethernet == plc.is_ethernet]
    others = [(row, parts) for row, parts in others if not row.is_ethernet or IP_ADDRESS in parts]

    def is_there(row: DeviceRow, parts: Mapping[str, str | int]) -> bool:
        theirs = new_address(row.protocol)
        return all(
            parts.get(column, value) == value
            or column not in typed
            and parts[column] == theirs.get(column)
            for column, value in mine.items()
        )

    exact = [row for row, parts in others if is_there(row, parts)]
    if exact or not typed:
        return exact
    return [row for row, parts in others if all(parts.get(c) == v for c, v in typed.items())]


def _find_plc(plc: DeviceRow, alone: bool, project: Project) -> _Found:
    """Return which PLC of *project* the PLC *plc* of the file is, or why none is. Nothing else decides this.

    An import finds a tag by the number of its PLC. The user knows the PLC by its name and by the address in
    `Device`. So the PLC of the project must have the same name, number and driver, and no other address.

    The name can differ if the user can mean no other PLC. That is so if the file has only this PLC (*alone*), the
    project has only one of its `family`, `Device` can make it, and no PLC of the project has the name in another case.

    Every part of the address that both sides have is compared. `new_address` returns the parts that the file has also if
    the user typed none, such as station 1. Another value there, or a part that only the file has, is a note. But if
    another PLC of the project has the address of the file, the user can mean that one, and no PLC is found.
    """
    rows = [row for row in project.devices.values() if not row.is_internal]
    related = [row for row in rows if row.protocol in family(plc.protocol)]
    named = project.devices.get(plc.name) or next(
        (row for row in rows if row.name.casefold() == plc.name.casefold()), None
    )
    number = plc.device_id, plc.protocol
    any_name = (
        named is None
        and alone
        and plc.protocol in KINDS.values()
        and [(row.device_id, row.protocol) for row in related] == [number]
    )
    own = related[0] if any_name else named
    mine = plc.address_parts
    new = new_address(plc.protocol)
    typed = {column for column, value in mine.items() if value != new.get(column)}
    there = _at_the_address(plc, rows)
    elsewhere = [] if own in there else there

    def refuse(
        reason: str, *fixes: str, plcs: Iterable[DeviceRow] = (), address: str = ""
    ) -> _Found:
        """Return the refusal. The user can also mean each PLC with the address of the file.

        An address that the file has also if nobody typed one says nothing if the name or the driver is wrong."""
        others = elsewhere if typed or address else []
        if others:
            reason += (
                f". The address in your file, {place_in_words(plc.address)}, is that of "
                f"{word_list(map(_called, others))}"
            )
        offers = dict.fromkeys(row.name for row in (*plcs, *others) if row in related)
        if not offers:
            fixes = tuple(fix for fix in fixes if fix != "move")
        found = tuple(project.devices[name] for name in offers)
        return _Found(reason=reason, fixes=fixes, plcs=found, own=own, address=address)

    if own is None:
        has = f". It has {word_list(map(_called, related))}" if related else ""
        reason = f"the project has no {_kind(plc.protocol)} {plc.name}{has}"
        return refuse(reason, "add_plc", "move", plcs=related)
    if (own.protocol, own.is_ethernet) != (plc.protocol, plc.is_ethernet):
        reason = f"{own.name} is another kind of PLC in the project"
        if own in related:
            reason = (
                f"{_called(own)} is on {_port(plc)} in the file and on {_port(own)} in the project"
            )
        return refuse(reason, "move", "add_plc_renamed", plcs=(own, *related))

    theirs = own.address_parts
    differs = [column for column in mine if column in theirs and mine[column] != theirs[column]]
    lacks = [column for column in mine if column in typed and column not in theirs]
    if elsewhere or typed.intersection(differs):
        wrong = [column for column in differs if elsewhere or column in typed]
        wrong += lacks if elsewhere else []
        words = {column: _ADDRESS_WORDS[column] for column in wrong}
        address = word_list(f"{word} {mine[column]}" for column, word in words.items())
        reason = f"{_called(plc)} has the {address} in the file, and "
        if known := {column: word for column, word in words.items() if column in theirs}:
            has = [f"{'' if len(words) == 1 else f'{w} '}{theirs[c]}" for c, w in known.items()]
            reason += (
                f"{_called(own)} of the project has {word_list(has)}. An import keeps the {word_list(known.values())} of the "
                "project, so your screens would run that machine"
            )
        else:
            reason += f"the project has no {word_list(words.values())} for {own.name}"
        # The code has no address for a PLC that `Device` cannot make.
        can_type = plc.protocol in KINDS.values()
        fixes = ["address_in_code"] if can_type else ["move", "add_plc_renamed"]
        if elsewhere:
            fixes = list(dict.fromkeys(("move", *fixes)))
        else:
            fixes.append("address_in_cmore")
        return refuse(reason, *fixes, plcs=() if can_type else (own,), address=address)
    if own.name != plc.name and not any_name:
        kind = _kind(plc.protocol)
        reason = f"your file has the {kind} as {plc.name}, and the project has it as {own.name}"
        return refuse(reason, "plc_name", plcs=(own,))
    if own.device_id != plc.device_id:
        reason = (
            f"{_called(plc)} has the number {plc.device_id} in the file and {own.device_id} in the project. "
            "C-more finds the tags by this number"
        )
        other = [row for row in rows if row.device_id == plc.device_id]
        if other:
            reason += f", and {other[0].name} has the number {plc.device_id}"
        # The user can mean the other PLC, unless the address in the file says which one it is.
        return refuse(reason, "move", "pass_workspace", plcs=() if there and typed else other)

    notes = [
        f"The project has no {_ADDRESS_WORDS[column]} for {own.name}, and your file has {mine[column]}. An import "
        "keeps the settings of the project. Set it in C-more."
        for column in lacks
    ]
    # It has another PLC port, or it would be in `elsewhere`.
    if IP_ADDRESS in lacks and (
        same := [row for row in rows if row.address_parts.get(IP_ADDRESS) == mine[IP_ADDRESS]]
    ):
        notes.append(
            f"{word_list(map(_called, same))} has this IP address in the project, with another PLC port. If you mean that "
            "PLC, use its name in your code."
        )
    notes += [
        f"{own.name} has the {_ADDRESS_WORDS[column]} {theirs[column]} in the project, and C-more keeps it. The file "
        f"has {_ADDRESS_WORDS[column]} {mine[column]}. It has that also if you typed no {_ADDRESS_WORDS[column]}."
        for column in differs
    ]
    return _Found(own, " ".join(notes))


def _push_problems(project: Project, tag: Tag) -> list[str]:
    """Return why `push` would not write *tag* into *project*. `push` asks the same function."""
    problems: list[str] = []
    _check_tags(project, {tag.tag_name: tag}, problems)
    return [problem.removeprefix(f"Tag {tag.tag_name!r}: ").rstrip(".") for problem in problems]


def check_tags(
    tags: dict[str, Tag],
    devices: Mapping[str, DeviceRow],
    project: Project,
    edits: Iterable[Tag],
    cells: Mapping[str, Cells] = MappingProxyType({}),
) -> Check:
    """Compare *tags*, every tag of the generated screens, with the open *project*.

    *devices* has each device of the screens' file by name, and *cells* says how the file stores the
    address of each tag. C-more imports also the tags that no screen uses. *edits* holds the tags of
    tags.csv. The next push writes them, so a tag of *edits* counts instead of the one that C-more has.
    The caller checks first that *project* did not change since the pull, and that `push` accepts *edits*.
    """
    result = Check()
    editor = project.editor
    edited = {tag.tag_name: tag for tag in edits}
    names = list(dict.fromkeys((*project.tag_rows, *edited)))
    folded: dict[str, list[str]] = {}
    for name in names:
        folded.setdefault(name.casefold(), []).append(name)
    with_tags: set[str] = set()
    at: dict[tuple[object, ...], list[str]] = {}
    for name in names:
        row = project.tag_rows.get(name)
        tag = edited.get(name) or (row.tag if row else None)
        if tag is not None:
            with_tags.add(device_name(tag))
            if tag.address:
                at.setdefault(_spot(tag), []).append(name)

    plcs = [row for row in devices.values() if not row.is_internal]
    used = {device_name(tag) for tag in tags.values()}
    found_plcs = {
        plc.name: _find_plc(plc, len(plcs) == 1, project) for plc in plcs if plc.name in used
    }
    result.notes += [each.note for each in found_plcs.values() if each.note]
    unused_name = _second_name("N", names)

    def addable(tag: Tag) -> bool:
        """Return whether the code can have *tag* under another name, and `push` then adds it."""
        tag, there = replace(tag, tag_name=unused_name), project
        if tag.device:
            plc = devices[device_name(tag)]
            if plc.protocol not in KINDS.values():  # `write_ea9` only copies such a tag.
                return False
            tag = _on(tag, plc)
            # This is about the address and the driver, so the project need not have the PLC.
            there = replace(project, devices={**project.devices, plc.name: plc})
        return not _push_problems(there, tag)

    def can_keep(theirs: Tag | None) -> tuple[str, ...]:
        """Return the fix that uses *theirs* in the code, if a file can have such a tag."""
        if theirs is None or _limits(theirs, editor):
            return ()
        row = project.tag_rows.get(theirs.tag_name)
        copied = row is not None and row.tag == theirs and not row_problems(theirs)
        return ("match_project",) if copied or not _needs_copy(theirs, project) else ()

    for name, yours in tags.items():
        if (first := f"{name}(1)") in project.tag_rows and first not in tags:
            result.notes.append(
                f"The project has {first}. C-more may have added it in an earlier import. Check "
                f"which of the two tags your other screens use."
            )
        found_plc = found_plcs.get(device_name(yours))
        if found_plc and not found_plc.plc:
            result.conflicts.append(
                Conflict(
                    "device",
                    name,
                    yours,
                    found_plc.reason,
                    found_plc.fixes,
                    plc=devices[device_name(yours)],
                    plcs=found_plc.plcs,
                    own=found_plc.own,
                    address=found_plc.address,
                    addable=name.casefold() in folded or addable(yours),
                )
            )
            continue
        plc = found_plc.plc if found_plc else None
        mine = _on(yours, plc) if plc else yours
        own_cells = cells.get(name) or _cells(yours)
        row = project.tag_rows.get(name)
        old = row.tag if row else None
        planned = edited.get(name) or old
        same_name = folded.get(name.casefold(), [])
        others = [other for other in same_name if other != name]
        # The name in the project that pycmore compares with: the same one, or one in another case.
        found = name if name in same_name else (others or [""])[0]
        found_row = project.tag_rows.get(found)

        def conflict(
            code: str,
            reason: str,
            *fixes: str,
            fields: tuple[str, ...] = (),
            other: str = "",
            tested: bool = True,
            name: str = name,
            yours: Tag = yours,
            plc: DeviceRow | None = plc,
        ) -> None:
            """Add a conflict with the tag *name* or *other* of the project or of tags.csv."""
            of = other or name
            there = project.tag_rows.get(of)
            theirs = there.tag if there else None
            change = edited.get(of) if edited.get(of) != theirs else None
            kept = change or theirs
            can_add = addable(yours)
            if code != "missing":
                fixes = (*fixes, "rename_code" if can_add else "add_renamed")
            result.conflicts.append(
                Conflict(
                    code,
                    name,
                    yours,
                    reason,
                    fixes,
                    fields,
                    project=theirs,
                    edited=change,
                    uses=there.ref if there else 0,
                    events=tuple(
                        n
                        for n, event in project.events.items()
                        if isinstance(event.trigger, TagTrigger) and event.trigger.tag_name == of
                    ),
                    second=_second_name(name, names) if tested and code != "missing" else "",
                    other=other,
                    plc=plc,
                    tested=tested,
                    only_copied=kept is not None and _needs_copy(kept, project),
                    addable=can_add,
                )
            )

        def differences(
            theirs: Tag, mine: Tag = mine, own_cells: Cells = own_cells
        ) -> tuple[str, ...]:
            """Return the fields in which *theirs*, a tag of the project or of tags.csv, differs."""
            stored = project.tag_rows.get(theirs.tag_name)
            before = stored.tag if stored else None
            # `push` writes the cells only if the address changes.
            moved = before is None or (before.address, before.device) != (
                theirs.address,
                theirs.device,
            )
            theirs_cells = _cells(theirs, None if moved or stored is None else stored.columns)
            return _differences(mine, theirs, own_cells == theirs_cells, editor)

        named = "" if found == name else f" {found}"
        if found_row is not None and found_row.system:
            reason = f"C-more has the system tag{named}" if named else "a system tag has this name"
            conflict("system", reason, other=found if named else "", tested=not named)
        elif found in project.skipped["tags"]:
            conflict(
                "left_out",
                f"pycmore cannot compare the project's tag{named}, because "
                f"{found_row and found_row.reason}",
                other=found if named else "",
                tested=False,
            )
        elif name in same_name and others:
            conflict(
                "case",
                f"the project has this tag and also {others[0]}",
                *(() if (o := project.tag_rows.get(others[0])) and o.system else ("rename_other",)),
                other=others[0],
                tested=False,
            )
        elif planned is not None:
            if fields := differences(planned):
                fixes = [*can_keep(planned)]
                if _differs_in_cells(yours, planned, fields):
                    # No text shows the cells, so the user can only let `write_ea9` copy them.
                    if yours.is_internal:
                        fixes = []
                    elif device_name(yours) == device_name(planned):
                        fixes = ["same_cells"]
                elif old is not None and not differences(old):
                    fixes.append("drop_edit")
                elif not _push_problems(project, mine):
                    fixes.append("edit_tag")
                else:
                    fixes.append("edit_in_cmore" if old else "add_in_cmore")
                conflict("different", _reason(mine, planned, fields), *fixes, fields=fields)
            elif old is not None and not differences(old):
                result.unchanged += 1
            else:
                result.waiting.append(name)
        elif others:
            theirs = edited.get(found) or (found_row.tag if found_row else None)
            reason = f"the project has the name as {found}"
            conflict("case", reason, *can_keep(theirs), "rename_project", other=found)
        elif problems := _push_problems(project, mine):
            # C-more itself has no such tag, whatever its PLC is.
            wrong = row_problems(mine) or _limits(mine, editor)
            # The choice says what to do.
            why = problems[0].removesuffix(". Change the tag in C-more, then pull")
            if not why.startswith("pycmore cannot add"):
                why = f"pycmore cannot add it: {why}"
            reason = f"the project lacks it, and {why}"
            conflict("missing", reason, "correct_code" if wrong else "add_in_cmore")
        elif not mine.is_internal and own_cells != _cells(mine):
            # `push` would add the tag in other cells, and the import would then add a second one.
            reason = "the project lacks it, and pycmore cannot store its address as your file does"
            conflict("missing", reason, "add_in_cmore")
        else:
            result.add.append(mine)
    # An import adds a tag on the PLC that has the name in the file. It does not see the edits of tags.csv.
    result.can_import = (
        bool(result.conflicts)
        and all(conflict.fixes == ("add_in_cmore",) for conflict in result.conflicts)
        and all(each.plc and each.plc.name == name for name, each in found_plcs.items())
        and not any(name in project.tag_rows for name in result.waiting)
    )
    result.notes += _device_notes(plcs, found_plcs, result.add, project, with_tags)
    for tag in result.add:
        if same_address := tag.address and at.get(_spot(tag)):
            result.notes.append(
                f"{tag.address}, the address of {tag.tag_name}, is also the address of "
                f"{', '.join(same_address)}."
            )
    return result


def _limits(tag: Tag, editor: Editor) -> list[str]:
    """Return why the function that writes a file for *editor* cannot write *tag* as it is."""
    if editor.limits is None:
        return []
    return _limit_problems(tag, editor.limits, editor.product, added=True)


def _needs_copy(tag: Tag, project: Project) -> bool:
    """Return whether a file can have *tag*, a tag of *project*, only with the argument ``workspace``."""
    return bool(tag_problems(tag, project.devices, tuple(KINDS.values())))


def _device_notes(
    plcs: list[DeviceRow],
    found: Mapping[str, _Found],
    added: list[Tag],
    project: Project,
    with_tags: set[str],
) -> list[str]:
    """Return what the user should know about *plcs*, the PLCs of the file, and about those of the *added* tags."""
    notes = []
    known = {name.casefold() for name in project.devices}
    editor = project.editor
    again = (
        f"pass the workspace to {editor.writer} and write the {editor.screens_suffix} file again."
    )
    for plc in plcs:
        own = found.get(plc.name, _Found())
        if plc.name.casefold() in known or own.reason:
            continue
        theirs = advice = ""
        if own.plc:
            theirs = f" They use the tags of {own.plc.name}."
            advice = f"make your tags with {Device(own.plc.protocol, own.plc.name)}, "
        if len(known) > 1:  # `write_ea9` finds a PLC in the workspace.
            theirs += f" To import no device, {advice}{again}"
        notes.append(
            f"The project has no device {plc.name}, so the import adds a {_kind(plc.protocol)} with that name. "
            f"Your screens do not use it.{theirs}"
        )
    for plc in {each.plc.name: each.plc for each in found.values() if each.plc}.values():
        others = sorted(
            row.name
            for row in project.devices.values()
            if row.name in with_tags and row.protocol in family(plc.protocol)
        )
        if others and plc.name not in with_tags and plc.name in map(device_name, added):
            notes.append(
                f"The added tags are on {plc.name}, which has no other tags. The file cannot use "
                f"the tags of {word_list(others)}. If your screens are for {' or '.join(others)}, do "
                "not push, and take the added tags out of tags.csv. Then make your tags with that "
                f"Device, {again}"
            )
    return notes


@dataclass(frozen=True)
class MessageConflict:
    """A message of the file whose number the project uses for another text.

    `project` is the message in C-more, or None if pycmore cannot read it. `edited` is the one in messages.json, if
    that differs from C-more."""

    number: int
    yours: Message
    reason: str
    project: Message | None = None
    edited: Message | None = None


@dataclass
class MessageCheck:
    """The result of `check_messages`. The fields have the meaning of those of `Check`."""

    add: list[Message] = field(default_factory=list)
    waiting: list[int] = field(default_factory=list)
    unchanged: int = 0
    conflicts: list[MessageConflict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def check_messages(
    messages: Mapping[int, Message], project: Project, edits: Iterable[Message]
) -> MessageCheck:
    """Compare *messages*, those of a file for C-more Micro, with the open *project*.

    An import without the tick at Message Database leaves the messages of the project as they are. With the tick, C-more
    Micro adds a message under another number if its own number is taken. The objects show the text of the project all
    the same. So the texts must be equal before the import, and the user leaves out the tick. *edits* holds the
    messages of messages.json. The next push writes them, so they count instead of those that C-more has.
    """
    result = MessageCheck()
    edited = {message.number: message for message in edits}
    look = ("text_color", "text_size", "sound", "sound_repeat")
    other_look = []
    for number, yours in messages.items():
        old = project.messages.get(number)
        planned = edited.get(number) or old
        if reason := project.skipped["messages"].get(str(number)):
            reason = f"pycmore cannot compare the project's message, because {reason}"
            result.conflicts.append(MessageConflict(number, yours, reason))
        elif planned is None:
            # The object has the background, and `push` writes only the default one.
            result.add.append(replace(yours, back_color=Message(number).back_color))
        elif planned.texts[0] != yours.texts[0]:
            reason = "the project has another text for this number"
            change = planned if planned != old else None
            result.conflicts.append(MessageConflict(number, yours, reason, old, change))
        else:
            if any(getattr(planned, name) != getattr(yours, name) for name in look):
                other_look.append(str(number))
            if old is None or old.texts[0] != yours.texts[0]:
                result.waiting.append(number)
            else:
                result.unchanged += 1
    if other_look:
        many = len(other_look) > 1
        result.notes.append(
            f"The message{'s' if many else ''} {word_list(other_look)} of the project {'have' if many else 'has'} the same "
            "text, but another color, size or sound. Your screens show the text as the project has it."
        )
    return result


def taken_screens(numbers: Iterable[int], folder: Path) -> list[int]:
    """Return those of *numbers* for which *folder*, the working folder, has the file of a screen.

    The EA9 editor and C-more Micro keep each screen of the open project in ``Scr<number>.tmp``. Nobody has tested
    whether they delete the file together with the screen, so the caller must not say that the screen is there."""
    return [number for number in numbers if (folder / f"Scr{number}.tmp").is_file()]


def panel_size(system: System, target: Target) -> tuple[int, int] | None:
    """Return the width and the height of the screen that C-more shows, or None.

    No plain file in C-more's working folder has the panel type. So this function measures the
    picture of the screen, as `pycmore screenshot` does. It returns None if C-more shows no screen
    or does not answer, if there is no grey on the right of the screen and below it, or if the size
    is not that of a panel of the program, such as at another zoom than 100%. For C-more Micro it
    always returns None.
    """
    sizes = target.editor.panel_sizes
    if not sizes:
        return None
    try:
        capture = _view(system, target)
    except (TargetError, NoAnswer, WindowGone):
        return None
    if capture is None or is_blank(capture):
        return None
    width, height = _content_size(capture)
    if width == capture.width or height == capture.height:
        return None
    return (width, height) if fits_a_panel(width, height, sizes) else None


def fits_a_panel(width: int, height: int, sizes: Collection[tuple[int, int]]) -> bool:
    """Return whether *sizes* has *width* x *height* pixels, in landscape or in portrait."""
    return (width, height) in sizes or (height, width) in sizes


def _view(system: System, target: Target) -> Capture | None:
    """Return the picture of the window that shows the open screen, or None if there is none.

    The window of the EA9 editor has a frame and scroll bars, and the picture leaves them out."""
    if not target.editor.view_class:
        return system.capture(canvas(system, target)[0])
    controls = system.controls(target.main.hwnd)
    _, frames = mdi_windows(controls)
    views = [
        c
        for c in below(controls, frames[0].hwnd if frames else 0)
        if c.visible and c.cls.startswith(target.editor.view_class)
    ]
    if not views:
        return None
    capture, inside = system.capture(views[0].hwnd), system.client_area(views[0].hwnd)
    if capture is None or inside is None:
        return None
    left, top = inside[0] - views[0].rect[0], inside[1] - views[0].rect[1]
    width, height = inside[2] - inside[0], inside[3] - inside[1]
    if min(left, top) < 0 or left + width > capture.width or top + height > capture.height:
        return None
    rows = (
        capture.bgra[(y * capture.width + left) * 4 : (y * capture.width + left + width) * 4]
        for y in range(top, top + height)
    )
    return Capture(width, height, b"".join(rows))
