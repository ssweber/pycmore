"""Compare the tags and the size of generated screens with the project that is open in C-more.

C-more 9.03 imports a screen together with its tags. It uses a tag of the project only if the name,
the data type, the address, the data count and the retentive setting are the same as in the import.
The case of the name and the zeros of an address such as `X001` count too. If the project has the
name with another value, C-more adds a second tag, such as `Pump1_Cmd(1)`, and the imported screens
use that one. C-more shows no message. It compares the device by its `DeviceID`, not by its name.
The CLICK of a file has the `DeviceID` 2, unless the caller of `write_ea9` passed the
workspace. docs/research/screen-import-tags.md has the runs that showed this.

`check_tags` finds these tags before the import, and `choice` says what the user can do. No function
here changes a file or C-more.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..events import TagTrigger
from ..tags import Tag, TagDataType
from ._cmore import Target, TargetError, canvas
from ._nicknames import _key as address_key
from ._project import CLICK_PROTOCOL, CLICK_PROTOCOLS, Project, tag_problems
from ._screenshot import is_blank, screen_area
from ._win32 import NoAnswer, System, WindowGone


@dataclass(frozen=True)
class Conflict:
    """A tag of the screens that would not end up on the right tag of the project, or for which
    pycmore cannot tell.

    `code` is one of these:

    - `system`: C-more has a system tag with this name. Case does not count.
    - `left_out`: The project has the name, and pycmore cannot read that tag. Case does not count.
    - `case`: The project has the name with other upper and lower case.
    - `different`: The project has the name, and `fields` lists what differs.
    - `array`: The tag is an array in the file or in the project.
    - `device`: The import cannot use the right CLICK, or pycmore cannot tell which one is right.

    `project` is the tag in C-more. `edited` is the tag in tags.csv, if that differs from C-more.
    `second` is the name of the tag that C-more would add. It is "" for `device`, and if no run
    showed what C-more does.
    `fixes` names what the user can do. Each is a key of `FIXES`. `other` is the name in the project
    that differs in case, and `usable` the CLICK whose tags the import can use. `device` is the
    device that has the name of the file's CLICK and another protocol. `clicks` has the name and the
    protocol of each CLICK of the project.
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
    usable: str = ""
    device: str = ""
    clicks: tuple[tuple[str, int], ...] = ()


@dataclass
class Check:
    """The result of `check_tags`.

    `add` holds the tags that go into tags.csv. `waiting` names the tags that tags.csv has already
    and C-more does not. `unchanged` counts the tags that C-more has.
    """

    add: list[Tag] = field(default_factory=list)
    waiting: list[str] = field(default_factory=list)
    unchanged: int = 0
    conflicts: list[Conflict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Fix:
    """What the user can do about a conflict.

    `text` is a template, and `choice` fills it in. `copies` lists the fields that get the value of
    the project's tag in the code. `chooses` lists the fields for which the user finds a value. The
    text names each of these fields. No other field of the tag in the code changes.
    """

    text: str
    copies: tuple[str, ...] = ()
    chooses: tuple[str, ...] = ()


_NEW_NAME = "a name that the project does not have. Upper and lower case do not count."
_CLICK = ("device_name", "protocol_id")
_ARRAY = ("array_start", "array_end")

FIXES: dict[str, Fix] = {
    # The user changes the code.
    "match_project": Fix(
        "Keep {kept}: in your code, set {values}. {write}",
        copies=("tag_name", *_CLICK, "address", "data_type", "data_count", "retentive"),
    ),
    "move": Fix(
        "Use a CLICK of the project: in your code, put the tag on {clicks}. {write_for_click}",
        chooses=_CLICK,
    ),
    "move_renamed": Fix(
        "Keep both tags: in your code, put your tag on {clicks}. Give it " + _NEW_NAME + " "
        "{write_for_click}",
        chooses=("tag_name", *_CLICK),
    ),
    "rename_code": Fix(
        "Keep both tags: in your code, give your tag " + _NEW_NAME + " {write}",
        chooses=("tag_name",),
    ),
    "no_array": Fix("In your code, use a tag that is not an array. {write}", chooses=_ARRAY),
    "no_array_renamed": Fix(
        "In your code, use a tag that is not an array. Give it " + _NEW_NAME + " {write}",
        chooses=("tag_name", *_ARRAY),
    ),
    "internal": Fix(
        "An import cannot use the tags of another PLC. To import the screens all the same, use an "
        "internal tag in your code. Give it " + _NEW_NAME + " {write} After the import, give the "
        "objects their tag in C-more.",
        chooses=("tag_name", *_CLICK, "address"),
    ),
    "add_click": Fix(
        "Add the CLICK in C-more. {pull} In your code, give the tag the device_name and the "
        "protocol_id of that CLICK. The protocol_id is 113 on Ethernet and 107 on the serial port. "
        "{write_for_click}",
        chooses=_CLICK,
    ),
    # The user changes tags.csv or the project.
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
    "rename_device": Fix("Rename the device {device} in C-more. {pull}"),
    "add_on": Fix(
        "The file can use only the tags of {usable}. If that is the right CLICK, add the tag to "
        "{tags_csv}{on}. Then run pycmore push {folder}."
    ),
    "add_in_cmore": Fix("Add the tag of your file in the Tag Name Database of C-more{on}. {pull}"),
}


def _settings(conflict: Conflict) -> dict[str, Any]:
    """Return the fields that the code must set so that its tag is the one that the project has."""
    yours, kept = conflict.yours, conflict.edited or conflict.project
    if kept is None:
        return {}
    if yours.is_internal or kept.is_internal:
        moves = yours.is_internal != kept.is_internal
    else:
        # A CLICK with the number of the file's CLICK needs no move, whatever its name is.
        moves = bool(conflict.device) or kept.device_name != conflict.usable
    return {
        name: getattr(kept, name)
        for name in FIXES["match_project"].copies
        if (moves if name in _CLICK else getattr(kept, name) != getattr(yours, name))
    }


def choice_values(fix: str, conflict: Conflict) -> str:
    """Return the part of the text of *fix* that differs from tag to tag, or ""."""
    if fix == "rename_project":
        return f"{conflict.other} to {conflict.name}"
    if fix != "match_project":
        return ""
    return _join(
        f"{name}={(str(value) if isinstance(value, str) else value)!r}"
        for name, value in _settings(conflict).items()
    )


def choice(
    fix: str, conflict: Conflict, folder: Path, unpushed: bool, *, below: bool = False
) -> str:
    """Return what *fix* of *conflict* means for the user of the workspace *folder*.

    *unpushed* says that the workspace has edits, so `pull` needs `--force`. With *below*, the text
    refers to a list of `choice_values` below it, and tags with other values can share it.
    """
    again = "write the .eap9 file again."
    for_click = (
        f"Pass workspace={str(folder)!r} to write_ea9 and {again} All PLC tags of a file must be "
        "on one CLICK."
    )
    pull = f"run pycmore pull {folder}"
    force = f"{pull} --force. That replaces all your edits, and keeps a copy of them."
    pull = f"Then {force}" if unpushed else f"Then {pull}."
    tags_csv = folder / "tags.csv"
    usable = conflict.usable
    values = choice_values(fix, conflict)
    if below and values:
        values = "the values below" if fix == "match_project" else "the tags below"
    moves = fix == "match_project" and _settings(conflict).get("protocol_id")
    return FIXES[fix].text.format(
        kept="the tag of tags.csv" if conflict.edited else "the project's tag",
        values=values,
        write=for_click if moves else f"Then {again}",
        write_for_click=for_click,
        clicks=" or ".join(
            f"the CLICK {name} (device_name={name!r}, protocol_id={protocol})"
            for name, protocol in conflict.clicks
        ),
        pull=pull,
        pull_force=force,
        where=f"in C-more. {pull}" if conflict.project else f"in {tags_csv}.",
        on=f", with the device {usable}" if usable and not conflict.yours.is_internal else "",
        tags_csv=tags_csv,
        folder=folder,
        usable=usable,
        device=conflict.device,
        name=conflict.name,
        other=conflict.other,
    )


def describe(tag: Tag) -> str:
    """Return the address, the device and the type of *tag* in a few words."""
    kind = TagDataType(tag.data_type).value
    if tag.data_type == TagDataType.ASCII_STRING:
        kind += f" of {tag.data_count} characters"
    elif tag.data_count != 1:
        kind += f", data count {tag.data_count}"
    if _is_array(tag):
        kind += f", array {tag.array_start} to {tag.array_end}"
    where = "internal" if tag.is_internal else f"{tag.address} on {tag.device_name}"
    return f"{where}, {kind}{', retentive' if tag.retentive else ''}"


def _is_array(tag: Tag) -> bool:
    return (tag.array_start, tag.array_end) != (0, 0)


def _differences(yours: Tag, theirs: Tag, same_device: bool) -> tuple[str, ...]:
    """Return the fields that C-more compares and that differ. `check_tags` refuses arrays."""
    if yours.is_internal != theirs.is_internal:
        return ("device_name",)
    names = ("address", "data_type", "data_count", "retentive")
    found = tuple(name for name in names if getattr(yours, name) != getattr(theirs, name))
    return found if same_device else ("device_name", *found)


def _reason(yours: Tag, theirs: Tag, fields: tuple[str, ...]) -> str:
    """Return in words what *fields* says about the two tags."""
    if yours.is_internal != theirs.is_internal:
        return "one is an internal tag and the other is a tag of a PLC"
    if fields == ("address",) and address_key(yours.address) == address_key(theirs.address):
        return "the same address, written in another way"
    words = {
        "device_name": "another device",
        "address": "another address",
        "data_type": "another data type",
        "data_count": "another data count",
        "retentive": "another retentive setting",
    }
    return _join(words[name] for name in fields)


def _sheet_rows(text: str) -> list[tuple[str | Decimal, ...]]:
    """Return the cells of each row of a recipe sheet. A number is a Decimal, so 4 equals 4.0."""
    number = re.compile(r"-?[0-9]+(\.[0-9]*)?")
    return [
        tuple(Decimal(cell) if number.fullmatch(cell) else cell for cell in line.split("\t"))
        for line in text.splitlines()
    ]


def sheet_conflicts(sheets: Mapping[str, str], folder: Path) -> dict[str, str]:
    """Return why an import would not bring each of *sheets*, by the name of the sheet.

    *sheets* maps the name of each recipe sheet to its text. *folder* is C-more's working folder,
    which has a file for each sheet of the project. If the project has a sheet with the same name,
    an import keeps that one, and C-more shows no message.
    """
    files = {file.stem.casefold(): file for file in (folder / "Recipe").glob("*.csv")}
    found = {}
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
        elif rows != others:
            changed = [row for row in (*rows, *others) if (row in rows) != (row in others)]
            names = {
                str(row[0]).removeprefix("'") or "the row of the tags": None for row in changed
            }
            what = ", ".join(names) or "the order of the recipes"
            found[name] = f"the project has another sheet with this name. They differ in: {what}"
    return found


def _join(parts: Iterable[str]) -> str:
    """Return *parts* as a list in a sentence, such as "a, b and c"."""
    *first, last = parts
    return f"{', '.join(first)} and {last}" if first else last


def _second_name(name: str, taken: Iterable[str]) -> str:
    """Return the name that C-more gives the tag that it adds: the first free `name(1)`."""
    folded = {other.casefold() for other in taken}
    number = 1
    while f"{name}({number})".casefold() in folded:
        number += 1
    return f"{name}({number})"


def check_tags(
    tags: dict[str, Tag], devices: dict[str, int], project: Project, edits: Iterable[Tag]
) -> Check:
    """Compare *tags*, every tag of the generated screens, with the open *project*.

    *devices* maps each device of the screens' file to its `DeviceID`. C-more imports also the tags
    that no screen uses. *edits* holds the tags of tags.csv. The next push writes them, so a tag of
    *edits* counts instead of the one that C-more has. The caller checks first that *project* did
    not change since the pull.
    """
    result = Check()
    edited = {tag.tag_name: tag for tag in edits}
    names = list(dict.fromkeys((*project.tag_rows, *edited)))
    folded: dict[str, list[str]] = {}
    for name in names:
        folded.setdefault(name.casefold(), []).append(name)
    # The file has one CLICK. Nobody has tested a CLICK on Ethernet against one on the serial
    # port, so only the CLICKs with the protocol of the file count.
    protocol = next((t.protocol_id for t in tags.values() if not t.is_internal), CLICK_PROTOCOL)
    clicks = {d.name: d.device_id for d in project.devices.values() if d.protocol == protocol}
    all_clicks = {
        d.name: d.protocol for d in project.devices.values() if d.protocol in CLICK_PROTOCOLS
    }
    with_tags: set[str] = set()
    at: dict[tuple[str, tuple[str, int]], list[str]] = {}
    for name in names:
        row = project.tag_rows.get(name)
        tag = edited.get(name) or (row.tag if row else None)
        if tag is not None:
            with_tags.add(tag.device_name)
        if tag is not None and tag.address:
            at.setdefault((tag.device_name, address_key(tag.address)), []).append(name)

    for name, yours in tags.items():
        row = project.tag_rows.get(name)
        old = row.tag if row else None
        planned = edited.get(name) or old
        number = devices[yours.device_name]
        # The CLICK of the project whose tags the import can use, or "".
        usable = next((n for n, other in clicks.items() if other == number), "")
        # What to do in the code if the project keeps its tag.
        own_way = "rename_code" if yours.is_internal or all_clicks else "internal"
        # What to do in the code if the tag must go to another device.
        move = "internal" if not all_clicks else "move_renamed" if planned else "move"

        def keep(theirs: Tag | None) -> tuple[str, ...]:
            """Return the fix that uses *theirs* in the code, if a file can have such a tag."""
            if theirs is None or _is_array(theirs):
                return ()
            refused = tag_problems(theirs, project.devices, CLICK_PROTOCOLS)
            return () if refused else ("match_project",)

        def conflict(
            code: str,
            reason: str,
            *fixes: str,
            fields: tuple[str, ...] = (),
            other: str = "",
            tested: bool = True,
            device: str = "",
            yours: Tag = yours,
            name: str = name,
            usable: str = usable,
        ) -> None:
            """Add a conflict with the tag *name* or *other* of the project or of tags.csv."""
            of = other or name
            there = project.tag_rows.get(of)
            theirs = there.tag if there else None
            change = edited.get(of)
            result.conflicts.append(
                Conflict(
                    code,
                    name,
                    yours,
                    reason,
                    fixes,
                    fields,
                    project=theirs,
                    edited=change if change != theirs else None,
                    uses=there.ref if there else 0,
                    events=tuple(
                        n
                        for n, event in project.events.items()
                        if isinstance(event.trigger, TagTrigger) and event.trigger.tag_name == of
                    ),
                    second=_second_name(name, names) if tested and code != "device" else "",
                    other=other,
                    usable=usable,
                    device=device,
                    clicks=tuple(all_clicks.items()),
                )
            )

        def differences(theirs: Tag, yours: Tag = yours, number: int = number) -> tuple[str, ...]:
            there = project.devices.get(theirs.device_name)
            same = there is not None and there.device_id == number
            if not theirs.is_internal and theirs.device_name not in clicks:
                same = False  # A PLC of another protocol can have the number too.
            return _differences(yours, theirs, same)

        same_name = folded.get(name.casefold(), [])
        others = [other for other in same_name if other != name]
        # The name in the project that pycmore compares with: the same one, or one in another case.
        found = name if name in same_name else (others or [""])[0]
        found_row = project.tag_rows.get(found)
        named = "" if found == name else f" {found}"
        other_plc = _other_plc(project, yours.device_name, protocol)
        if found_row is not None and found_row.system:
            reason = f"C-more has the system tag{named}" if named else "a system tag has this name"
            conflict("system", reason, own_way, other=found if named else "", tested=not named)
        elif found in project.skipped["tags"]:
            conflict(
                "left_out",
                f"pycmore cannot compare the project's tag{named}, because "
                f"{found_row and found_row.reason}",
                own_way,
                other=found if named else "",
                tested=False,
            )
        elif name in same_name and others:
            conflict(
                "case",
                f"the project has this tag and also {others[0]}",
                *(() if (o := project.tag_rows.get(others[0])) and o.system else ("rename_other",)),
                own_way,
                other=others[0],
                tested=False,
            )
        elif _is_array(yours) or (planned is not None and _is_array(planned)):
            fix = own_way
            if _is_array(yours):
                taken = planned is not None and _is_array(planned)
                fix = "no_array_renamed" if taken else "no_array"
            conflict("array", "the tag is an array", fix, tested=False)
        elif not yours.is_internal and other_plc:
            if other_plc in all_clicks:
                ports = ("Ethernet", "the serial port")
                in_file, in_project = ports if protocol == CLICK_PROTOCOL else ports[::-1]
                reason = (
                    f"the CLICK {other_plc} is on {in_file} in the file and on {in_project} in the "
                    "project, and nobody has tested such an import"
                )
                fixes = (*keep(planned), move)
            else:
                reason = (
                    f"the project's device {other_plc} is not a CLICK, and nobody has tested an "
                    "import into such a project"
                )
                fixes = (*(("rename_device",) if usable else ()), *keep(planned), move)
            conflict("device", reason, *fixes, device=other_plc)
        elif planned is not None:
            if fields := differences(planned):
                reason = _reason(yours, planned, fields)
                fixes = [*keep(planned)]
                if old is not None and not differences(old):
                    fixes.append("drop_edit")
                elif yours.is_internal or (usable and protocol == CLICK_PROTOCOL):
                    fixes.append("edit_tag")
                elif usable:  # `push` does not write a tag on the serial port.
                    fixes.append("edit_in_cmore" if old else "add_in_cmore")
                if "device_name" in fields and usable and not planned.is_internal:
                    reason += f". An import can use only the tags of {usable}"
                known = planned.is_internal or planned.device_name in clicks
                conflict("different", reason, *fixes, own_way, fields=fields, tested=known)
            elif old is None or differences(old):
                result.waiting.append(name)
            else:
                result.unchanged += 1
        elif others:
            theirs = edited.get(found) or (found_row.tag if found_row else None)
            fixes = keep(theirs)
            # An array would be refused under the name of the file too.
            if own_way == "rename_code" and theirs is not None and not _is_array(theirs):
                fixes += ("rename_project",)
            reason = f"the project has the name as {found}"
            conflict("case", reason, *fixes, own_way, other=found)
        elif yours.is_internal:
            result.add.append(yours)
        elif not clicks:
            if all_clicks:
                reason = (
                    f"the project has the CLICK {_list(sorted(all_clicks))} with another protocol"
                )
                conflict("device", reason, "move")
            else:
                conflict("device", "the project has no CLICK device", "add_click", "internal")
        elif not usable:
            conflict("device", f"the project has the CLICK {_list(clicks)}", "move")
        # An import can leave a CLICK without tags behind. Such a one is not a second choice.
        elif usable != yours.device_name and with_tags & clicks.keys() - {usable}:
            reason = (
                f"your file has it on {yours.device_name}, and the project has the CLICKs "
                f"{_list(clicks)}"
            )
            add = "add_on" if protocol == CLICK_PROTOCOL else "add_in_cmore"
            conflict("device", reason, add, "move")
        elif protocol != CLICK_PROTOCOL:
            reason = "the project lacks it, and pycmore push adds no tags on the serial port"
            conflict("device", reason, "add_in_cmore")
        else:
            result.add.append(replace(yours, device_name=usable))
        if (first := f"{name}(1)") in project.tag_rows and first not in tags:
            result.notes.append(
                f"The project has {first}. C-more may have added it in an earlier import. Check "
                f"which of the two tags your other screens use."
            )
    result.notes += _device_notes(tags, devices, result.add, project, clicks, with_tags)
    for tag in result.add:
        if same_address := at.get((tag.device_name, address_key(tag.address))):
            result.notes.append(
                f"{tag.address}, the address of {tag.tag_name}, is also the address of "
                f"{', '.join(same_address)}."
            )
    return result


def _list(names: Iterable[str]) -> str:
    return " and ".join(names)


def _other_plc(project: Project, name: str, protocol: int) -> str:
    """Return the device of *project* that has the name *name* and not *protocol*, or "".

    Case does not count, because nobody has tested whether it counts for C-more."""
    for device in project.devices.values():
        if device.name.casefold() == name.casefold() and device.protocol != protocol:
            return device.name
    return ""


def _device_notes(
    tags: dict[str, Tag],
    devices: dict[str, int],
    added: list[Tag],
    project: Project,
    clicks: dict[str, int],
    with_tags: set[str],
) -> list[str]:
    """Return what the user should know about the devices of *tags* and of the *added* ones."""
    notes = []
    known = {name.casefold() for name in project.devices}
    only_internal = all(tag.is_internal for tag in tags.values())
    if tags and (clicks or only_internal):
        theirs = "" if only_internal else " They use the tags of the project's own CLICK."
        again = "pass the workspace to write_ea9 and write the .eap9 file again."
        for device, number in devices.items():
            if device.casefold() in known:
                continue
            usable = next((name for name, other in clicks.items() if other == number), "")
            advice = ""
            if usable and not only_internal:
                advice = f" To import no device, give your tags device_name={usable!r}, {again}"
            elif only_internal and any(
                d.protocol in CLICK_PROTOCOLS for d in project.devices.values()
            ):
                advice = f" To import no device, {again}"
            notes.append(
                f"The project has no device {device}, so the import adds a CLICK with that name. "
                f"Your screens do not use it.{theirs}{advice}"
            )
    for device in sorted({tag.device_name for tag in added} & clicks.keys() - with_tags):
        if others := sorted(with_tags & clicks.keys()):
            notes.append(
                f"The added tags are on {device}, which has no other tags. The file cannot use "
                f"the tags of {_list(others)}. If your screens are for {' or '.join(others)}, do "
                "not push, and take the added tags out of tags.csv. Then give your tags that "
                "device_name, pass the workspace to write_ea9 and write the .eap9 file again."
            )
    return notes


def panel_size(system: System, target: Target) -> tuple[int, int] | None:
    """Return the width and the height of the screen that C-more shows, or None.

    No plain file in C-more's working folder has the panel type. So this function measures the
    picture of the screen, as `pycmore screenshot` does. It returns None if C-more shows no screen
    or does not answer, if there is no grey on the right of the screen and below it, or if the size
    is not that of a CM5 panel, such as at another zoom than 100%.
    """
    try:
        hwnd, _ = canvas(system, target)
        capture = system.capture(hwnd)
    except (TargetError, NoAnswer, WindowGone):
        return None
    if capture is None or is_blank(capture):
        return None
    area = screen_area(capture)
    if area.note or area.width == capture.width or area.height == capture.height:
        return None
    return area.width, area.height
