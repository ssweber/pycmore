"""Keep a workspace folder of an open project's tags, messages and events.

A workspace holds these files:

- `tags.csv`: the tags in C-more's Tag Name Database CSV format, as its export writes them.
- `messages.json` and `events.json`: the messages and events as JSON, one object per record,
  in the order of the database.
- `.pycmore/base.json`: what the project held at the pull. It keeps a hash of each kind's
  tables, the hash of each file as pulled, and the records that pycmore did not pull. It
  also lists the project's devices with their settings, and its tags with their cells, for
  `add-nicknames` and `write_ea9`. It names the program that has the project (`Editor.key`).
- `.pycmore/last_push.json`: the rows that the last push wrote, for `undo`. `_undo.py`
  describes it.

`push` compares the project's hashes with the snapshot, so it can refuse to write over a
change that someone made in C-more after the pull.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, fields, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from .._common import BYTE_ORDER_MARKS
from ..colors import Color
from ..events import AlarmAction, Event, TagTrigger
from ..messages import Message
from ..tags import Tag, csv_fields, device_name, project_csv, read_tags_csv
from ._editors import CM5, EDITORS, Editor
from ._project import KINDS, ROW_COLUMNS, Project, as_stored, color_text

TAGS_FILE = "tags.csv"
MESSAGES_FILE = "messages.json"
EVENTS_FILE = "events.json"
FILES = {"tags": TAGS_FILE, "messages": MESSAGES_FILE, "events": EVENTS_FILE}
#: The alarms of a saved C-more Micro project. `_alarms.py` describes the file.
ALARMS_FILE = "alarms.json"
BASE_FILE = Path(".pycmore") / "base.json"
FORMAT_VERSION = 1

_COLOR = re.compile(r"#([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})")


class WorkspaceError(ValueError):
    """Raised when a workspace file is missing or does not hold valid records.

    *problems* lists every reason, one per line.
    """

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


# ---------------------------------------------------------------------------- JSON


def _texts(texts: Iterable[str]) -> list[str]:
    result = list(texts)
    while result and result[-1] == "":
        result.pop()
    return result


def _plain(value: Any) -> Any:
    if isinstance(value, Color):
        return color_text(value)
    if isinstance(value, str):
        return str(value)  # A StrEnum becomes its text.
    if isinstance(value, tuple):
        return _texts(value)
    return value


def tag_json(tag: Tag) -> dict[str, Any]:
    """Return *tag* as a JSON object with the columns of the tag CSV."""
    return {name: _plain(value) for name, value in csv_fields(tag).items()}


def message_json(message: Message) -> dict[str, Any]:
    """Return *message* as a JSON object. Empty texts at the end are left out."""
    return {f.name: _plain(getattr(message, f.name)) for f in fields(message)}


def event_json(event: Event) -> dict[str, Any]:
    """Return *event*, which has a tag trigger and Alarm actions, as a JSON object."""
    trigger = event.trigger
    assert isinstance(trigger, TagTrigger)
    actions = []
    for action in event.actions:
        assert isinstance(action, AlarmAction)
        actions.append(
            {"type": "alarm", **{f.name: _plain(getattr(action, f.name)) for f in fields(action)}}
        )
    return {
        "number": event.number,
        "name": event.name,
        "trigger": {
            "type": "tag",
            **{f.name: _plain(getattr(trigger, f.name)) for f in fields(trigger)},
        },
        "actions": actions,
    }


def _color(owner: str, name: str, value: Any) -> Color:
    if not isinstance(value, str) or not _COLOR.fullmatch(value):
        raise ValueError(f"{owner}: {name} is {value!r}. Write a color as #RRGGBB or #AARRGGBB.")
    digits = value[1:]
    alpha = int(digits[:2], 16) if len(digits) == 8 else 255
    rgb = digits[-6:]
    return Color(int(rgb[0:2], 16), int(rgb[2:4], 16), int(rgb[4:6], 16), alpha)


def _record(owner: str, cls: Any, data: Any, extra: Iterable[str] = ()) -> Any:
    if not isinstance(data, dict):
        raise ValueError(f"{owner} is {type(data).__name__}, not a JSON object.")
    known = {f.name: f for f in fields(cls)}
    unknown = sorted(set(data) - set(known) - set(extra))
    if unknown:
        raise ValueError(f"{owner} has the keys {unknown}, which {cls.__name__} does not have.")
    values: dict[str, Any] = {}
    for name in known:
        if name not in data:
            continue
        value = data[name]
        if name.endswith("color"):
            value = _color(owner, name, value)
        elif isinstance(value, list):
            value = tuple(value)
        values[name] = value
    return cls(**values)


def message_from_json(data: Any, index: int, editor: Editor = CM5) -> Message:
    """Return the message that the JSON object *data* holds. A key left out takes the
    default of `Message`, or of *editor* for the size."""
    owner = f"messages.json, record {index}"
    if isinstance(data, dict):
        if "number" in data:
            owner = f"Message {data['number']!r}"
        data = {"text_size": editor.message_size, **data}
    return _record(owner, Message, data)


def event_from_json(data: Any, index: int) -> Event:
    """Return the event that the JSON object *data* holds. A key left out takes the default
    of `Event`, `TagTrigger` or `AlarmAction`."""
    owner = f"events.json, record {index}"
    if not isinstance(data, dict):
        raise ValueError(f"{owner} is {type(data).__name__}, not a JSON object.")
    if "number" in data:
        owner = f"Event {data['number']!r}"
    unknown = sorted(set(data) - {"number", "name", "trigger", "actions"})
    if unknown:
        raise ValueError(f"{owner} has the keys {unknown}, which an event does not have.")
    trigger_data = data.get("trigger")
    if not isinstance(trigger_data, dict) or trigger_data.get("type") != "tag":
        raise ValueError(f'{owner}: pycmore writes only events whose trigger has "type": "tag".')
    trigger = _record(f"{owner}, trigger", TagTrigger, trigger_data, ("type",))
    actions_data = data.get("actions", [{"type": "alarm"}])
    if not isinstance(actions_data, list):
        raise ValueError(f"{owner}: actions is not a list.")
    actions = []
    for number, action in enumerate(actions_data, 1):
        if not isinstance(action, dict) or action.get("type") != "alarm":
            raise ValueError(
                f'{owner}, action {number}: pycmore writes only actions with "type": "alarm".'
            )
        actions.append(_record(f"{owner}, action {number}", AlarmAction, action, ("type",)))
    if "number" not in data or "name" not in data:
        raise ValueError(f"{owner} needs a number and a name.")
    return Event(data["number"], data["name"], trigger, tuple(actions))


def _dump(kind: str, records: list[dict[str, Any]]) -> bytes:
    document = {"format": f"pycmore.{kind}", "version": FORMAT_VERSION, kind: records}
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def format_messages_json(messages: Iterable[Message]) -> bytes:
    """Return the bytes of a `messages.json` that holds *messages*."""
    return _dump("messages", [message_json(m) for m in messages])


def format_events_json(events: Iterable[Event]) -> bytes:
    """Return the bytes of an `events.json` that holds *events*."""
    return _dump("events", [event_json(e) for e in events])


def load_records(
    path: Path,
    kind: str,
    parse: Callable[[Any, int], Any],
    parse_float: Callable[[str], Any] | None = None,
) -> list:
    """Return what *parse* makes of each record in the list *kind* of the JSON file *path*.

    *parse_float* makes the numbers with a point, as in `json.loads`.

    Raises:
        WorkspaceError: The file is not valid. The error lists every problem.
        OSError: The file cannot be read.
    """
    content = path.read_bytes()
    if content.startswith(BYTE_ORDER_MARKS):
        raise WorkspaceError(
            [f"{path.name} starts with a byte-order mark. Save it in UTF-8 without one."]
        )
    try:
        document = json.loads(content.decode("utf-8"), parse_float=parse_float)
    except UnicodeDecodeError as err:
        raise WorkspaceError([f"{path.name} is not UTF-8 text: {err}. Save it in UTF-8."]) from err
    except json.JSONDecodeError as err:
        raise WorkspaceError([f"{path.name} is not valid JSON: {err}."]) from err
    if not isinstance(document, dict) or not isinstance(document.get(kind), list):
        raise WorkspaceError([f'{path.name} holds no list "{kind}".'])
    if document.get("version") != FORMAT_VERSION:
        raise WorkspaceError(
            [f"{path.name} has the version {document.get('version')!r}, not {FORMAT_VERSION}."]
        )
    records, problems = [], []
    for index, data in enumerate(document[kind], 1):
        try:
            records.append(parse(data, index))
        except (TypeError, ValueError) as err:
            problems.append(str(err))
    if problems:
        raise WorkspaceError(problems)
    return records


# ---------------------------------------------------------------------------- workspace


@dataclass
class Records:
    """The records of a workspace."""

    tags: list[Tag] = field(default_factory=list)
    messages: list[Message] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)


@dataclass
class Base:
    """What `.pycmore/base.json` holds.

    `devices` maps each device of the project to its protocol id. `project_tags` maps the name
    of every tag of the project to its device and address. It includes the system tags and the
    tags that pycmore did not pull. The device and address are "" for a tag that pycmore cannot
    show. `device_ids` maps each device to its `DeviceID`. `device_rows` maps each device to its row
    in the `Device` table, with settings such as the IP address. `tag_rows` maps each tag of the user
    to its row in the `Tag` table, without the columns of the number and the uses. These five are None
    if the file does not list them. `used_tags` lists the tags whose data type `push` refuses to change. `editor`
    is the program that has the project. It is C-more 9.03 if the file does not name one.
    """

    project: str
    hashes: dict[str, str]
    files: dict[str, str]
    skipped: dict[str, dict[str, str]]
    disabled_events: list[int]
    pulled_at: str
    devices: dict[str, int] | None = None
    project_tags: dict[str, tuple[str, str]] | None = None
    used_tags: frozenset[str] = frozenset()
    device_ids: dict[str, int] | None = None
    device_rows: dict[str, dict[str, Any]] | None = None
    tag_rows: dict[str, dict[str, Any]] | None = None
    editor: Editor = CM5


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_hashes(folder: Path, names: Iterable[str] = tuple(FILES.values())) -> dict[str, str]:
    """Return the hash of each file of *names* in *folder* that exists."""
    return {name: _sha((folder / name).read_bytes()) for name in names if (folder / name).is_file()}


def _check_base(data: Any) -> None:
    """Raise TypeError if a value in the snapshot *data* does not have the type that pycmore
    writes."""
    if not isinstance(data, dict):
        raise TypeError("it holds no JSON object")
    for types, names in (
        (str, ("project", "pulled_at", "program")),
        (dict, ("hashes", "files", "skipped", "devices", "project_tags", "device_ids")),
        (dict, ("device_rows", "tag_rows")),
        (list, ("disabled_events", "used_tags")),
    ):
        for name in names:
            if name in data and not isinstance(data[name], types):
                raise TypeError(f"{name!r} is {type(data[name]).__name__}, not {types.__name__}")
    if data.get("program", CM5.key) not in EDITORS:
        raise ValueError(f"pycmore does not know the program {data['program']!r}")


def read_base(folder: Path) -> Base:
    """Read the snapshot of the workspace *folder*.

    Raises:
        WorkspaceError: The folder has no snapshot, or the snapshot is not valid.
    """
    path = folder / BASE_FILE
    if not path.is_file():
        raise WorkspaceError(
            [
                f"{folder.resolve()} is not a workspace, because it has no {BASE_FILE.as_posix()}. Name the folder "
                f"of your workspace, or run pycmore pull {folder} first."
            ]
        )
    try:
        content = path.read_bytes()
    except OSError as err:
        raise WorkspaceError(
            [f"pycmore cannot read {path}: {err}. Check that no program has it open."]
        ) from err
    try:
        data = json.loads(content.decode("utf-8"))
        _check_base(data)
        return Base(
            project=data["project"],
            hashes=data["hashes"],
            files=data["files"],
            skipped=data["skipped"],
            disabled_events=data["disabled_events"],
            pulled_at=data["pulled_at"],
            devices=data.get("devices"),
            project_tags=(
                {
                    name: (device, address)
                    for name, (device, address) in data["project_tags"].items()
                }
                if "project_tags" in data
                else None
            ),
            used_tags=frozenset(data.get("used_tags", ())),
            device_ids=data.get("device_ids"),
            device_rows=data.get("device_rows"),
            tag_rows=(
                {name: dict(zip(ROW_COLUMNS, row, strict=True)) for name, row in rows.items()}
                if (rows := data.get("tag_rows")) is not None
                else None
            ),
            editor=EDITORS[data.get("program", CM5.key)],
        )
    except (AttributeError, KeyError, RecursionError, TypeError, ValueError) as err:
        raise WorkspaceError(
            [f"{path} is not valid ({err}). Run pycmore pull {folder} --force."]
        ) from err


def write_base(folder: Path, project_name: str, project: Project, files: dict[str, str]) -> None:
    """Write the snapshot of *project* to the workspace *folder*."""
    path = folder / BASE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    triggers = {
        e.trigger.tag_name for e in project.events.values() if isinstance(e.trigger, TagTrigger)
    }
    data = {
        "version": FORMAT_VERSION,
        "program": project.editor.key,
        "project": project_name,
        "pulled_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "hashes": project.hashes,
        "files": files,
        "skipped": project.skipped,
        "disabled_events": project.disabled_events,
        "devices": {d.name: d.protocol for d in project.devices.values()},
        "device_ids": {d.name: d.device_id for d in project.devices.values()},
        "device_rows": {d.name: dict(d.settings) for d in project.devices.values()},
        "tag_rows": {
            name: [row.columns[c] for c in ROW_COLUMNS]
            for name, row in project.tag_rows.items()
            if row.tag and not row.system
        },
        "project_tags": {
            name: [device_name(row.tag), row.tag.address] if row.tag else ["", ""]
            for name, row in project.tag_rows.items()
        },
        "used_tags": [n for n, row in project.tag_rows.items() if row.ref or n in triggers],
    }
    replace_file(path, json_bytes(data))


def json_bytes(data: object) -> bytes:
    """Return *data* as JSON for a file in `.pycmore`. A character that UTF-8 cannot hold, half of a surrogate pair,
    becomes its number, such as `\\ud800`."""
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    return re.sub("[\ud800-\udfff]", lambda m: f"\\u{ord(m[0]):04x}", text).encode("utf-8")


def replace_file(path: Path, data: bytes) -> None:
    """Write *data* to *path*, so that a crash leaves either the old file or the new one."""
    partial = path.with_name(f"{path.name}.writing-{os.getpid()}")
    try:
        partial.write_bytes(data)
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def is_base(folder: Path, base: Base) -> bool:
    """Return whether the snapshot of the workspace *folder* is still *base*.

    Raises:
        WorkspaceError: The snapshot is there, but Windows does not let pycmore read it.
    """
    try:
        return read_base(folder) == base
    except WorkspaceError as err:
        if isinstance(err.__cause__, OSError):
            raise
        return False


def edited_files(folder: Path) -> list[str]:
    """Return the workspace files in *folder* that differ from the pull, or that exist with
    no snapshot.

    `tags.csv` does not differ if it has the same tags in the same order, as `diff` compares them. So `V10/3` is
    no edit of `V10/03`.
    """
    try:
        base = read_base(folder)
    except WorkspaceError:
        return [name for name in FILES.values() if (folder / name).exists()]
    now = file_hashes(folder)
    edited = [name for name in FILES.values() if now.get(name) != base.files.get(name)]
    if TAGS_FILE in edited and _is_as_pulled(folder, base):
        edited.remove(TAGS_FILE)
    return edited


def _is_as_pulled(folder: Path, base: Base) -> bool:
    """Return whether `tags.csv` in *folder* has the tags of the pull, if each address has the spelling of the project."""
    pulled = base.project_tags or {}
    try:
        tags = []
        for name, tag in read_tags_csv(folder / TAGS_FILE).items():
            device, address = pulled.get(name, ("", ""))
            old = replace(tag, address=address) if device == device_name(tag) else None
            tags.append(as_stored(old, tag))
        return _sha(project_csv(tags).encode("cp1252")) == base.files.get(TAGS_FILE)
    except (OSError, ValueError):
        return False


class FileChanged(Exception):
    """Raised when a file changed after pycmore read it. Its text is the name of the file."""


def replace_files(
    folder: Path, contents: dict[str, bytes], read: dict[str, str] | None = None
) -> None:
    """Write *contents*, the bytes of each file by name, to the workspace *folder*.

    If one file cannot be replaced, put back the ones that were, unless another program has written them
    since. *read* holds the hash of each file when the caller read it, as `file_hashes` returns it. Files
    that are not in *read* are not compared.

    Raises:
        FileChanged: A file is not as the caller read it. Nothing was replaced.
        OSError: A file could not be written or replaced. The message names each file that
            could not be put back.
    """
    staging = folder / ".pycmore" / f".replacing-{os.getpid()}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    clean = True
    try:
        for name, data in contents.items():
            (staging / name).write_bytes(data)
            if (folder / name).is_file():
                shutil.copyfile(folder / name, staging / f"{name}.old")
        # Compare as late as possible, so that an edit in another program is not lost.
        now = file_hashes(folder) if read else {}
        for name, before in (read or {}).items():
            if name in contents and now.get(name) != before:
                raise FileChanged(name)
        replaced: list[str] = []
        try:
            for name in contents:
                os.replace(staging / name, folder / name)
                replaced.append(name)
        except OSError as err:
            stuck = []
            for name in replaced:
                old = staging / f"{name}.old"
                try:
                    if (folder / name).read_bytes() != contents[name]:
                        continue  # Another program has written the file since.
                    if old.exists():
                        os.replace(old, folder / name)
                    else:
                        (folder / name).unlink()
                except OSError:
                    stuck.append(name)
            if stuck:
                clean = False
                raise OSError(
                    f"{err}. pycmore could not put back {', '.join(stuck)}. The files from "
                    f"before are in {staging}"
                ) from err
            raise
    finally:
        if clean:
            shutil.rmtree(staging, ignore_errors=True)


def _pulled_files(project: Project) -> dict[str, bytes]:
    """Return the bytes of each workspace file that a pull of *project* writes, by name."""
    # The tags are in the project, so C-more takes them. `format_tags_csv` has the limits of C-more 9.03.
    tags = project_csv(project.tags.values())
    return {
        TAGS_FILE: tags.encode("cp1252"),
        MESSAGES_FILE: format_messages_json(project.messages.values()),
        EVENTS_FILE: format_events_json(project.events.values()),
    }


def pulled_hashes(project: Project) -> dict[str, str]:
    """Return the hash of each workspace file that a pull of *project* writes."""
    return {name: _sha(data) for name, data in _pulled_files(project).items()}


def pull(folder: Path, project_name: str, project: Project) -> dict[str, str]:
    """Write the records of *project* and its snapshot to *folder*, and return the paths.

    The caller checks `edited_files` and calls `keep_edits` first. This function replaces every
    file, or none if one cannot be replaced.
    """
    folder.mkdir(parents=True, exist_ok=True)
    contents = _pulled_files(project)
    replace_files(folder, contents)
    write_base(folder, project_name, project, {n: _sha(d) for n, d in contents.items()})
    return {name: str(folder / name) for name in contents}


def read_file(folder: Path, kind: str, editor: Editor) -> list[Any]:
    """Return the records of the file of *kind* in *folder*, which has the files of a workspace.

    The files do not name their program, and a message without a `text_size` has the default of
    *editor*. So a caller that cannot tell the program must not guess it.

    Raises:
        ValueError: The file does not hold valid records.
        TypeError: A record holds a value of a type that its field does not take.
    """
    if kind == "alarms":
        from ._alarms import read_alarms_json

        return read_alarms_json(folder)
    path = folder / FILES[kind]
    if kind == "tags":
        return list(read_tags_csv(path).values())
    if kind == "events":
        return load_records(path, kind, event_from_json)
    return load_records(path, kind, partial(message_from_json, editor=editor))


def read_workspace(folder: Path) -> Records:
    """Read the records of the workspace *folder*.

    Raises:
        WorkspaceError: A file or the snapshot is missing, or one of them is not valid. The error
            lists every problem.
    """
    missing = [name for name in FILES.values() if not (folder / name).is_file()]
    if missing:
        raise WorkspaceError(
            [f"{folder} has no {', '.join(missing)}. Run pycmore pull {folder} first."]
        )
    editor = read_base(folder).editor
    problems: list[str] = []
    records = Records()
    for kind in KINDS:
        try:
            setattr(records, kind, read_file(folder, kind, editor))
        except WorkspaceError as err:
            problems += err.problems
        except (OSError, TypeError, ValueError) as err:
            problems.append(f"{FILES[kind]}: {err}")
    if problems:
        raise WorkspaceError(problems)
    return records


def changed_kinds(base: Base, project: Project) -> list[str]:
    """Return the kinds whose tables changed in the project since the pull."""
    return [kind for kind in KINDS if base.hashes.get(kind) != project.hashes.get(kind)]


def base_matches(folder: Path, project_name: str | None, project: Project) -> bool:
    """Return whether the snapshot of *folder* names *project_name* and the tables of *project*.

    If it does not, or pycmore cannot read it, `push` refuses to write to the project.
    """
    try:
        base = read_base(folder)
    except WorkspaceError:
        return False
    same = (base.project, base.editor) == (project_name, project.editor)
    return same and not changed_kinds(base, project)
