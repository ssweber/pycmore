"""Compare the tags and the size of generated screens with the project that is open in C-more.

C-more 9.03 imports a screen together with its tags. It uses a tag of the project only if the name,
the data type, the address, the data count and the retentive setting are the same as in the import.
The case of the name and the zeros of an address such as `X001` count too. If the project has the
name with another value, C-more adds a second tag, such as `Pump1_Cmd(1)`, and the imported screens
use that one. C-more shows no message. It compares the device by its `DeviceID`, not by its name, and
the CLICK of a file that pycmore wrote has the `DeviceID` 2. docs/research/screen-import-tags.md has
the runs that showed this.

`check_tags` finds these tags before the import. Neither function here changes a file or C-more.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from ..events import TagTrigger
from ..tags import Tag, TagDataType
from ._cmore import Target, TargetError, canvas
from ._nicknames import _key as address_key
from ._project import CLICK_PROTOCOL, Project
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
    `fixes` names what the user can do. `other` is the name in the project that differs in case, and
    `usable` the CLICK whose tags the import can use. `device` is the device that is not a CLICK and
    has the name of the file's CLICK.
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
    found = [words[name] for name in fields]
    return " and ".join([", ".join(found[:-1]), found[-1]] if len(found) > 1 else found)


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
    clicks = {d.name: d.device_id for d in project.devices.values() if d.protocol == CLICK_PROTOCOL}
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
        own_way = "rename_code" if yours.is_internal or usable else "internal"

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
        other_plc = _other_plc(project, yours.device_name)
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
            fix = "no_array" if _is_array(yours) else own_way
            conflict("array", "the tag is an array", fix, tested=False)
        elif not yours.is_internal and other_plc:
            reason = (
                f"the project's device {other_plc} is not a CLICK, and nobody has tested an "
                "import into such a project"
            )
            fixes = ("rename_device", "internal") if usable else ("internal",)
            conflict("device", reason, *fixes, device=other_plc)
        elif planned is not None:
            if fields := differences(planned):
                reason = _reason(yours, planned, fields)
                fixes = []
                if planned.is_internal or planned.device_name == usable:
                    fixes.append("match_project")
                if own_way == "rename_code":
                    in_project = old is not None and not differences(old)
                    fixes.append("drop_edit" if in_project else "edit_tag")
                if "device_name" in fields and usable and not planned.is_internal:
                    reason += f". An import can use only the tags of {usable}"
                known = planned.is_internal or planned.device_name in clicks
                conflict("different", reason, *fixes, own_way, fields=fields, tested=known)
            elif old is None or differences(old):
                result.waiting.append(name)
            else:
                result.unchanged += 1
        elif others:
            fixes = ("match_name", "rename_project") if own_way == "rename_code" else ()
            reason = f"the project has the name as {found}"
            conflict("case", reason, *fixes, own_way, other=found)
        elif yours.is_internal:
            result.add.append(yours)
        elif not clicks:
            free = all(d.device_id != number for d in project.devices.values())
            fixes = ("add_click", "internal") if free else ("internal",)
            conflict("device", "the project has no CLICK device", *fixes)
        elif not usable:
            conflict("device", f"the project has the CLICK {_list(clicks)}", "internal")
        # An import can leave a CLICK without tags behind. Such a one is not a second choice.
        elif usable != yours.device_name and with_tags & clicks.keys() - {usable}:
            reason = (
                f"your file has it on {yours.device_name}, and the project has the CLICKs "
                f"{_list(clicks)}"
            )
            conflict("device", reason, "add_on", "internal")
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


def _other_plc(project: Project, name: str) -> str:
    """Return the device of *project* that has the name *name* and is not a CLICK, or "".

    Case does not count, because nobody has tested whether it counts for C-more."""
    for device in project.devices.values():
        if device.name.casefold() == name.casefold() and device.protocol != CLICK_PROTOCOL:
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
        notes += [
            f"The project has no device {device}, so the import adds a CLICK with that name. Your "
            f"screens do not use it.{theirs}"
            for device in devices
            if device.casefold() not in known
        ]
    for device in sorted({tag.device_name for tag in added} & clicks.keys() - with_tags):
        if others := sorted(with_tags & clicks.keys()):
            notes.append(
                f"The added tags are on {device}, which has no other tags. An import cannot use "
                f"the tags of {_list(others)}. If your screens are for {' or '.join(others)}, do "
                "not push, and take the added tags out of tags.csv."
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
