"""Merge the tags of a CLICK nickname CSV into the tags of a workspace.

`read_nicknames` reads the CSV through pyclickplc. `merge` compares its nicknames with the
workspace and returns the tags to write. Neither function needs C-more or writes a file.

`merge` skips a nickname that it cannot add or update, and says why. It skips each one that
would make `push` refuse the workspace, as far as the snapshot of the last pull or push shows.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

from .._clicks import (
    CLICK_BANKS,
    PRESET_TYPES,
    check_address,
    is_system_nickname,
)
from ..events import TagTrigger
from ..tags import CLICK_PROTOCOL, Device, Tag, TagDataType, device_name, tag_text_problem
from ._project import CLICK_PROTOCOLS, Change, capitals, field_changes
from ._workspace import TAGS_FILE, Base, Records

if TYPE_CHECKING:
    from pyclickplc import AddressRecord

_ADDRESS = re.compile(r"([A-Z]+)([0-9]+)\Z")

# CLICK exports a Text initial value without quotes, even when the value is a comma, a double
# quote or a line break. The first alternative finds such a row by its header's columns. The
# second one is any other row, whose quoted cells may hold line breaks. pyclickplc's `read_csv`
# finds the rows in the same way.
_CSV_ROW = re.compile(
    r'(?P<head>[^,\r\n]+,(?:TEXT|TXT),"(?:[^"\r\n]|"")*",)'
    r'(?P<char>[,"\r\n])'
    r'(?P<tail>,(?:Yes|No),"(?:[^"]|"")*")(?=\r?\n|\Z)'
    r'|(?:"(?:[^"]|"")*+"|[^"\n])*+(?:\n|\Z)',
    re.IGNORECASE,
)
_CLICK_HEADER = "Address,Data Type,Nickname,Initial Value,Retentive,Address Comment"
_END = "end of the file"


class NicknamesError(ValueError):
    """Raised when no nickname can be merged. *code* names the reason for `--json`."""

    def __init__(self, code: str, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or []


@dataclass(frozen=True)
class Skipped:
    """A nickname that `merge` did not write.

    `tags` holds the names of the tags of the workspace or the project that are in the way.
    """

    nickname: str
    address: str
    code: str
    reason: str
    tags: tuple[str, ...] = ()


@dataclass
class Nicknames:
    """The nicknames of a CSV. `system` is the number of CLICK's own system nicknames, which
    `records` leaves out."""

    records: list[AddressRecord]
    system: int = 0


@dataclass
class Merge:
    """The result of `merge`. `tags` holds every tag of the workspace after the merge."""

    device: str
    tags: list[Tag] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    unchanged: int = 0
    skipped: list[Skipped] = field(default_factory=list)


def _quote_text_value(match: re.Match[str]) -> str:
    if match["char"] is None:
        return match[0]
    char = match["char"].replace('"', '""')
    return f'{match["head"]}"{char}"{match["tail"]}'


def _check_rows(path: Path) -> None:
    """Refuse a nickname CSV in which `read_csv` drops rows without an error.

    Call it for a file that pyclickplc's `read_csv` accepted. `read_csv` returns only the last
    row of an address that is on several rows. If a quote is never closed, it reads the rows
    after the quote as text of one cell. An address without a nickname on any of its rows may
    repeat.

    Raises:
        NicknamesError: An address is on more than one row, or a quote is never closed.
    """
    from pyclickplc import format_address_display, parse_address
    from pyclickplc.nicknames import CSV_ENCODING

    data = path.read_bytes()
    try:
        text = data.removeprefix(codecs.BOM_UTF8).decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode(CSV_ENCODING)
    if text.split("\n", 1)[0].rstrip("\r") == _CLICK_HEADER:
        text = _CSV_ROW.sub(_quote_text_value, text)
    # An open quote takes in this last row too.
    reader = csv.reader(io.StringIO(f"{text}\n{_END}", newline=""))
    header = next(reader, [])
    rows: dict[str, list[tuple[int, str]]] = {}
    start = line = reader.line_num
    closed = False
    for cells in reader:
        start, line = line + 1, reader.line_num
        if cells == [_END]:
            closed = True
            break
        # If two columns have the same name, the last one wins, as in `read_csv`.
        row = dict(zip(header, cells, strict=False))
        if address := (row.get("Address") or "").strip():
            display = format_address_display(*parse_address(address))
            rows.setdefault(display, []).append((line, row.get("Nickname") or ""))
    if not closed:
        raise NicknamesError(
            "csv",
            f"{path} has a quote that is never closed, in the row that starts on line {start}. "
            "Export the file again.",
        )
    repeated = [
        f"{address}: " + ", ".join(f"line {line} {name!r}" for line, name in found)
        for address, found in rows.items()
        if len(found) > 1 and any(name for _, name in found)
    ]
    if repeated:
        raise NicknamesError(
            "csv",
            f"{path} has the same address on more than one row. Keep one row for each address, "
            "then run the command again.",
            repeated,
        )


def read_nicknames(path: Path) -> Nicknames:
    """Return the records of the CLICK nickname CSV *path* that have a nickname.

    CLICK's own system nicknames are only counted. A nickname that holds only spaces stays in
    the records. `merge` skips it with a reason.

    Raises:
        NicknamesError: pyclickplc is not installed, the file cannot be read, it is not a
            nickname CSV, a nickname is on more than one address, or an address is on more
            than one row.
    """
    try:
        from pyclickplc import read_csv
    except ImportError as err:
        raise NicknamesError(
            "no_pyclickplc",
            "add-nicknames needs pyclickplc, which is not installed. Run "
            'uv tool install "pycmore[click]". If you installed pycmore with uv add or pip install, use that '
            'command with "pycmore[click]" instead.',
        ) from err
    try:
        named = [r for r in read_csv(path).values() if r.nickname]
        _check_rows(path)
    except OSError as err:
        raise NicknamesError(
            "file", f"pycmore could not read {path}: {err.strerror or err}."
        ) from err
    except NicknamesError:
        raise
    except ValueError as err:
        raise NicknamesError("csv", f"{path} is not a valid CLICK nickname CSV: {err}") from err
    records = [r for r in named if not is_system_nickname(r)]
    counts = Counter(r.nickname for r in records if r.nickname.strip())
    repeated = [
        f"{name!r}: " + ", ".join(r.display_address for r in records if r.nickname == name)
        for name, count in counts.items()
        if count > 1
    ]
    if repeated:
        raise NicknamesError(
            "csv",
            f"{path} has the same nickname on more than one address. Correct the nicknames "
            "in CLICK, then export the file again.",
            repeated,
        )
    return Nicknames(records, len(named) - len(records))


def choose_device(
    tags: list[Tag],
    devices: dict[str, int],
    name: str | None,
    protocols: Collection[int] = (CLICK_PROTOCOL,),
) -> str:
    """Return the CLICK device for the nicknames.

    *devices* maps each device of the project to its protocol id, and *protocols* has those of a
    CLICK whose tags `push` writes. With *name* None, the
    device is the one CLICK device that *tags* use. If they use none, it is the project's
    only CLICK device.

    Raises:
        NicknamesError: *name* is not a CLICK device of the project, or *name* is None and
            there is no single device to choose.
    """
    known = sorted(n for n, protocol in devices.items() if protocol in protocols)
    if not known:
        raise NicknamesError(
            "device",
            "The project had no CLICK device at the last pull or push. Push your edits, add a "
            "CLICK device in C-more, then pull again.",
        )
    if name is not None:
        if name not in known:
            raise NicknamesError(
                "device",
                f"The project had no CLICK device {name!r} at the last pull or push. Its "
                f"CLICK devices: {', '.join(known)}.",
            )
        return name
    used = {device_name(tag) for tag in tags}
    candidates = [n for n in known if n in used] or known
    if len(candidates) > 1:
        raise NicknamesError(
            "device",
            "The workspace has more than one CLICK device. Pick the one that the nicknames "
            f"belong to with --device NAME: {', '.join(candidates)}.",
        )
    return candidates[0]


def _key(address: str) -> tuple[str, int]:
    """Return *address* as bank and number, so that `X1` and `X001` are equal."""
    match = _ADDRESS.match(address.upper())
    return (match[1], int(match[2])) if match else (address.upper(), -1)


def _in_capitals(nicknames: list[AddressRecord], known: Collection[str]) -> list[AddressRecord]:
    """Return *nicknames* with the names in the capitals of C-more Micro. A name in *known* stays.

    Raises:
        NicknamesError: Two nicknames have the same capitals.
    """
    renamed = [
        r if r.nickname in known else replace(r, nickname=capitals(r.nickname)) for r in nicknames
    ]
    counts = Counter(r.nickname for r in renamed)
    twins = [
        f"{old.nickname!r} ({old.display_address}) becomes {new.nickname!r}"
        for old, new in zip(nicknames, renamed, strict=True)
        if counts[new.nickname] > 1 and new.nickname.strip()
    ]
    if twins:
        raise NicknamesError(
            "csv",
            "C-more Micro writes tag names in capitals, and these nicknames differ only in case. "
            "Rename one of them in CLICK, then export the file again.",
            twins,
        )
    return renamed


def _preset(record: AddressRecord, plc: Device) -> Tag:
    """Return the tag of *plc* that C-more's CLICK preset makes of *record*.

    Raises:
        ValueError: No file of C-more shows that tag. The message is the reason for the list of skipped names.
    """
    address, bank = record.display_address, record.memory_type
    if bank not in PRESET_TYPES:
        raise ValueError(
            f"{address} is in bank {bank}. No C-more file shows what the CLICK preset makes of that bank."
        )
    return plc.tag(record.nickname, address)


def _refusal(tag: Tag) -> str | None:
    """Return why `push` would refuse *tag* for its own fields, or None."""
    if problem := tag_text_problem(tag):
        return problem
    why = check_address(tag)
    return f"{why}." if why else None


def _update(old: Tag, record: AddressRecord, plc: Device, used: set[str]) -> Tag | Skipped:
    """Return *old* with the address of *record*, or why pycmore does not change it.

    The data type stays if the bank of the address can hold it. If it cannot, the tag gets
    the data type and the `data_count` that C-more's CLICK preset gives the bank.
    """
    address = record.display_address

    def skip(code: str, reason: str) -> Skipped:
        return Skipped(record.nickname, address, code, reason, (old.tag_name,))

    if device_name(old) != plc.name:
        return skip(
            "other_device",
            f"the workspace has this tag on the device {device_name(old)}, not on {plc.name}.",
        )
    bank = _key(address)[0]
    fits = bank in CLICK_BANKS and old.data_type in CLICK_BANKS[bank][0]
    if _key(old.address) == _key(address):
        if bank in CLICK_BANKS and not fits:
            return skip("invalid", f"{check_address(old)}. Correct the tag's data type.")
        return old
    new = replace(old, address=address)
    if not fits:
        try:
            preset = _preset(record, plc)
        except ValueError as err:
            return skip("invalid", str(err))
        new = replace(new, data_type=preset.data_type, data_count=preset.data_count)
        if old.tag_name in used:
            return skip(
                "type_in_use",
                f"the tag is at {old.address} in the workspace. The move changes its data type "
                f"from {TagDataType(old.data_type).value} to "
                f"{TagDataType(new.data_type).value}, and the project or an event uses the "
                "tag. Push your edits, change the tag in C-more, then pull again.",
            )
    why = _refusal(new)
    return skip("invalid", why) if why else new


def merge(
    records: Records, base: Base, nicknames: list[AddressRecord], device: str | None = None
) -> Merge:
    """Return the tags of the workspace *records* with *nicknames* added.

    *nicknames* holds the records that `read_nicknames` returned, and *base* is the
    workspace's snapshot.
    `choose_device` says how *device* None is resolved. A nickname that the workspace has at
    another address updates the tag's address. In a workspace of C-more Micro, a new tag gets its
    name in capitals. A nickname at the address of a tag with another
    name is skipped. It is probably a rename if *nicknames* does not hold the other name.

    Raises:
        NicknamesError: No CLICK device can be chosen, the snapshot does not list the project's
            devices and tags, or two nicknames differ only in case and the project is for C-more
            Micro.
    """
    if base.devices is None or base.project_tags is None:
        raise NicknamesError(
            "old_workspace",
            "The workspace's snapshot does not list the project's devices and tags, because an "
            "older pycmore wrote it. Push your edits or discard them, then pull the project "
            "again.",
        )
    device = choose_device(records.tags, base.devices, device, CLICK_PROTOCOLS)
    plc = Device(base.devices[device], device)
    result = Merge(device)
    tags = {tag.tag_name: tag for tag in records.tags}
    if base.editor.limits is not None:
        nicknames = _in_capitals(nicknames, tags.keys() | base.project_tags.keys())
    used = set(base.used_tags) | {
        e.trigger.tag_name for e in records.events if isinstance(e.trigger, TagTrigger)
    }

    # The tags that exist move first, so that an address that one of them leaves is free.
    moved: dict[str, Tag] = {}
    new_records = []
    for record in nicknames:
        if not record.nickname.strip():
            reason = "the nickname holds only spaces."
            result.skipped.append(
                Skipped(record.nickname, record.display_address, "invalid", reason)
            )
            continue
        old = tags.get(record.nickname)
        if old is None:
            new_records.append(record)
            continue
        new = _update(old, record, plc, used)
        if isinstance(new, Skipped):
            result.skipped.append(new)
        elif new is old:
            result.unchanged += 1
        else:
            moved[old.tag_name] = new
    before = dict(tags)
    tags.update(moved)

    at: dict[tuple[str, int], list[str]] = {}
    for tag in tags.values():
        if device_name(tag) == device:
            at.setdefault(_key(tag.address), []).append(tag.tag_name)
    # The tags that the project has and `tags.csv` does not.
    missing: dict[tuple[str, int], list[str]] = {}
    for name, (tag_device, address) in base.project_tags.items():
        if name not in tags and tag_device == device:
            missing.setdefault(_key(address), []).append(name)
    for name, tag in moved.items():
        key = _key(tag.address)
        others = [n for n in (*at[key], *missing.get(key, ())) if n != name]
        notes = _name_notes(name)
        if others:
            notes += (f"{tag.address} is also the address of {_names(others)}.",)
        result.changes.append(
            Change("tags", name, "update", field_changes(before[name], tag), notes)
        )

    folded: dict[str, str] = {}
    for name in (*tags, *base.project_tags):
        folded.setdefault(name.casefold(), name)
    csv_addresses = {r.nickname.casefold(): r.display_address for r in nicknames}
    same_name: dict[str, list[str]] = {}
    for record in new_records:
        same_name.setdefault(record.nickname.casefold(), []).append(record.nickname)

    added = []
    for record in new_records:
        name, address = record.nickname, record.display_address
        other = folded.get(name.casefold())
        twins = [n for n in same_name[name.casefold()] if n != name]
        there = at.get(_key(address), [])
        renamed = [n for n in there if n.casefold() not in csv_addresses]
        gone = missing.get(_key(address), [])
        if name in base.project_tags:
            why = base.skipped.get("tags", {}).get(name)
            reason = (
                f"pull left this tag out, because {why}."
                if why
                else f"the project has a tag with this name that is not in {TAGS_FILE}. It is "
                "a system tag of C-more, or someone removed it from the file."
            )
            result.skipped.append(Skipped(name, address, "not_in_workspace", reason, (name,)))
        elif other is not None:
            reason = f"the name differs from the tag {other!r} only in case."
            result.skipped.append(Skipped(name, address, "case", reason, (other,)))
        elif twins:
            reason = f"the name differs from the nickname {_names(twins)} only in case."
            result.skipped.append(Skipped(name, address, "case", reason))
        elif renamed:
            reason = (
                f"{address} is the address of {_names(renamed)}. Did you rename it to {name!r} "
                "in CLICK? If so, push your edits, rename the tag in C-more, then pull again."
            )
            result.skipped.append(Skipped(name, address, "renamed", reason, tuple(renamed)))
        elif there:
            where = ", ".join(f"{n!r} at {csv_addresses[n.casefold()]}" for n in there)
            reason = (
                f"{address} is still the address of {_names(there)} in the workspace. The CSV "
                f"has {where}, but pycmore skipped that move."
            )
            result.skipped.append(Skipped(name, address, "address_in_use", reason, tuple(there)))
        elif gone:
            reason = (
                f"{address} is the address of {_names(gone)}, which the project has and "
                f"{TAGS_FILE} does not."
            )
            result.skipped.append(Skipped(name, address, "not_in_workspace", reason, tuple(gone)))
        else:
            try:
                why = _refusal(_preset(record, plc))
            except ValueError as err:
                why = str(err)
            if why:
                result.skipped.append(Skipped(name, address, "invalid", why))
            else:
                added.append(record)
    for tag in plc.read_nicknames(added):
        tags[tag.tag_name] = tag
        notes = _name_notes(tag.tag_name)
        result.changes.append(Change("tags", tag.tag_name, "add", field_changes(None, tag), notes))
    result.tags = list(tags.values())
    return result


def _name_notes(name: str) -> tuple[str, ...]:
    if name == name.strip():
        return ()
    return (f"The name {name!r} starts or ends with a space.",)


def _names(names: list[str]) -> str:
    return ", ".join(repr(name) for name in names)
