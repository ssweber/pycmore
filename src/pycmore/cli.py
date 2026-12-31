"""The `pycmore` command: read, and change, the C-more project that is open on this computer.

The commands that read or change the tags, messages and events work on a project in C-more 9.03, the EA9
editor or C-more Micro. The commands that use its screens work only in C-more 9.03.

Run `pycmore --help` for the commands. Every command takes `--json`, which prints one JSON
object instead of text. The exit codes are:

- 0: The command did what it says.
- 1: pycmore refused the input or the request, and wrote nothing to the project. For
  `convert-screens`, also: C-more did not convert every object, or pycmore could not write the
  `.cmpv` file. For `check-languages`, also: the file has a problem. For `write-script`, pycmore
  wrote no script.
- 2: The command line is not valid.
- 3: `push --alarms` found an open C-more Micro. Or pycmore found no single C-more with a project open,
  the command does not work in the program that has the project open, C-more is busy, or
  `screenshot` could not show a screen or could not put C-more back as it was. `screenshot` also
  exits with 3 if you stop it with Ctrl+C. `push` and `undo` exit with 3 if C-more could not count the uses
  of the tags, or if they stopped for another reason before they wrote anything. They also exit
  with 3 if you stop them with Ctrl+C before the write. `convert-screens` exits with 3 if there is
  no C-more 9.03, if a C-more has a project with the name of the `.cmpv` file open, if you stop it
  with Ctrl+C, or if the conversion failed for another reason.
- 4: pycmore wrote to the project, or cannot tell whether it did, and a step failed. The
  output says which step, and names the backup or the copy.
- 5: pycmore could not read the database, or the database refused the write and rolled it
  back. pycmore wrote nothing to the project.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import shutil
import sys
import time
from collections.abc import Callable, Generator, Iterable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

if TYPE_CHECKING:
    from .ea9._alarm_file import AlarmFile
    from .ea9._micro_alarms import MicroAlarm
    from .ea9.cmpv import Conversion
    from .live._add_screens import Conflict, MessageConflict
    from .live._alarms import AlarmBase
    from .live._cmore import Shot, StepTimes, Target
    from .live._editors import Editor
    from .live._edits import Backup
    from .live._jet import JetDatabase
    from .live._project import Change, Plan, Project
    from .live._screens import ScreenTimes
    from .live._undo import State, Undo, UndoError
    from .live._win32 import System
    from .live._workspace import Base, Records
    from .messages import Message
    from .tags import Tag

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2
EXIT_CMORE = 3
EXIT_PARTIAL = 4
EXIT_DATABASE = 5

KIND_NAMES = {"tags": "tag", "messages": "message", "events": "event"}
RECORD_NAMES = {**KIND_NAMES, "alarms": "alarm"}
SAVE_REMINDER = "Save the project in C-more to keep the changes."
ASK_TO_SAVE = (
    "C-more may not ask you to save this change when you close the project. To make it ask, open "
    "the Tag Name Database and close it with OK."
)
# After the last OK of `push`, or if the user changed something, Auto Save of the EA9 editor and of
# C-more Micro can write the project file at any time. So none of these texts may say that closing
# without saving takes a write back.
# `_save_text` fills in the next two texts. SAVE_NOW is for the case that an OK step failed.
SAVE_NOW = (
    "Save in C-more now. It may not ask when you close the project. If Auto Save is on in {place}, "
    "{product} may also save the change by itself, without asking."
)
SAVE_ASKS = (
    "{product} asks to save when you close the project. If Auto Save is on in {place}, it saves "
    "the change by itself, without asking. With Backup Save on too, it first copies the old project "
    "to {backup} in the folder that {place} names. The next save can replace that copy."
)
COUNTS_FIRST = (
    "Before it writes, push has C-more count again how often the project uses the tags. It still "
    "refuses if the project uses a tag whose data type changes."
)
# The texts after a write that pycmore could not check. `_first_steps` fills in COPY_FIRST.
DO_NOT_SAVE = "Do not save in C-more yet. "
COPY_FIRST = (
    "First copy {project} to another folder in File Explorer, because Auto Save of {product} may "
    "write that file without asking."
)
# The codes of ConversionError that end `convert-screens` with EXIT_REFUSED. The others end it
# with EXIT_CMORE.
CONVERT_REFUSED = {
    "settings",
    "source",
    "target",
    "target_exists",
    "target_not_written",
    "objects_changed",
    "panel",
    "cmore_error",
    "not_reported",
    "screens_missing",
}
# The advice of `convert_ea9` that names a Python argument, as advice that names an option.
CONVERT_ADVICE = {
    "target_exists": "Use --force to replace it, or name another file.",
    "no_cmore": "Install C-more 9.03, or name its EA-PGM.exe with --exe.",
    "version": "Name the EA-PGM.exe of C-more 9.03 with --exe.",
    "timeout": "Try again with a higher --timeout.",
}
UNDO_GUIDE = "https://pyrung.com/pycmore/guides/recovery/"
BACKUP_GUIDE = "https://pyrung.com/pycmore/guides/recovery/#put-back-the-backup-of-the-database"
PUT_BACK = f"put back the backup of EA_.mdb. {BACKUP_GUIDE} has the steps."


class Failure(Exception):
    """Ends a command with *exit_code*. *details* lists more lines for the user."""

    def __init__(
        self,
        exit_code: int,
        code: str,
        message: str,
        details: Sequence[str] = (),
        data: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.code = code
        self.message = message
        self.details = list(details)
        self.data = data or {}
        #: Lines to print before the message.
        self.first: list[str] = []


@dataclass
class Env:
    """What the commands use to reach Windows and the database. Tests pass fakes."""

    system: Callable[[], System] | None = None
    database: Callable[[Path], JetDatabase] | None = None
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    now: Callable[[], datetime] = datetime.now
    step_times: StepTimes | None = None
    screen_times: ScreenTimes | None = None
    convert: Callable[..., Conversion] | None = None
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep

    def get_system(self) -> System:
        if self.system is not None:
            return self.system()
        from .live._win32 import Win32System

        try:
            return Win32System()
        except OSError as err:
            raise Failure(EXIT_CMORE, "not_windows", str(err)) from err

    def open_database(self, path: Path) -> JetDatabase:
        if self.database is not None:
            return self.database(path)
        from .live._jet import JetDatabase

        return JetDatabase(path)


# ---------------------------------------------------------------------------- helpers


def _target(env: Env, args: argparse.Namespace, *, need_project: bool = True) -> Target:
    """Return the C-more to work on. Refuse if the command does not work in that program."""
    from .live._cmore import TargetError, select_target

    try:
        target = select_target(
            env.get_system(),
            hwnd=args.hwnd,
            pid=args.pid,
            need_project=need_project,
            editors=_editors(args),
        )
    except TargetError as err:
        raise Failure(EXIT_CMORE, "no_target", str(err), err.found) from err
    if args.command not in target.editor.commands:
        raise Failure(
            EXIT_CMORE,
            "program",
            f"{target.project} is open in {target.editor.full_name}, and pycmore {args.command} "
            f"works only in {_supporting(args.command)}. {_what_works(target.editor)}",
            data={"target": _target_json(target)},
        )
    return target


def _editors(args: argparse.Namespace) -> list[Editor]:
    """Return the programs among whose windows the command chooses.

    With a workspace, it is only the program of that workspace. Without one, they are the programs
    in which the command works.
    """
    from .live._editors import EDITORS

    base = _base(Path(args.dir)) if "dir" in args else None
    if base:
        return [base.editor]
    return [e for e in EDITORS.values() if args.command in e.commands]


def _base(folder: Path) -> Base | None:
    """Return the snapshot of the workspace *folder*, or None if there is none that is valid."""
    from .live._workspace import WorkspaceError, read_base

    try:
        return read_base(folder)
    except WorkspaceError:
        return None


def _what_works(editor: Editor) -> str:
    return f"In {editor.product}, these commands work: {', '.join(editor.commands)}."


def _supporting(command: str) -> str:
    """Return the names of the programs in which *command* works."""
    from .live._editors import EDITORS

    return " and ".join(e.full_name for e in EDITORS.values() if command in e.commands)


def _count(number: int, kind: str) -> str:
    """Return *number* with the singular or the plural of *kind*, such as "1 tag"."""
    return f"{number} {KIND_NAMES[kind] if number == 1 else kind}"


def _target_json(target: Target) -> dict[str, Any]:
    from .live._cmore import version_text

    return {
        "program": target.editor.key,
        "pid": target.pid,
        "hwnd": target.main.hwnd,
        "version": version_text(target.version),
        "project": target.project,
        "screen": target.screen,
        "folder": str(target.folder),
    }


def _require_idle(env: Env, target: Target) -> None:
    from .live._cmore import NO_ANSWER, busy_reasons

    reasons = busy_reasons(env.get_system(), target)
    if NO_ANSWER in reasons:
        raise Failure(
            EXIT_CMORE,
            "busy",
            "C-more does not answer, so pycmore wrote nothing. Wait until it does, then run the "
            "command again.",
            reasons,
        )
    if reasons:
        raise Failure(
            EXIT_CMORE,
            "busy",
            "C-more is busy, so pycmore wrote nothing. Finish or close what is open in "
            "C-more, then run the command again.",
            reasons,
        )


def _read(env: Env, target: Target) -> Project:
    from .live._jet import JetError
    from .live._project import read_project

    try:
        return read_project(env.open_database(target.database), target.editor)
    except JetError as err:
        raise Failure(
            EXIT_DATABASE, "database", f"pycmore could not read {target.database}: {err}"
        ) from err


def _record_json(kind: str, record: Any) -> dict[str, Any]:
    from .live._workspace import event_json, message_json, tag_json

    return {"tags": tag_json, "messages": message_json, "events": event_json}[kind](record)


def _records(project: Project, kind: str) -> dict[Any, Any]:
    return {"tags": project.tags, "messages": project.messages, "events": project.events}[kind]


def _changes_json(changes: Sequence[Change]) -> list[dict[str, Any]]:
    return [
        {
            "kind": RECORD_NAMES[c.kind],
            "key": c.key,
            "action": c.action,
            "fields": [{"field": f, "old": old, "new": new} for f, old, new in c.fields],
            "notes": list(c.notes),
        }
        for c in changes
    ]


def _plan_json(plan: Plan) -> dict[str, Any]:
    return {
        "counts": _counts(plan),
        "changes": _changes_json(plan.changes),
        "not_deleted": plan.not_deleted,
    }


def _counts(plan: Plan) -> dict[str, dict[str, int]]:
    counts = {}
    for kind in KIND_NAMES:
        changes = [c for c in plan.changes if c.kind == kind]
        counts[kind] = {
            "add": sum(c.action == "add" for c in changes),
            "update": sum(c.action == "update" for c in changes),
            "unchanged": plan.unchanged.get(kind, 0),
            "not_deleted": len(plan.not_deleted.get(kind, [])),
        }
    return counts


def _change_lines(changes: Sequence[Change], editor: Editor) -> list[str]:
    from .live._project import listed_fields

    lines = []
    for change in changes:
        mark = {"add": "+", "remove": "-"}.get(change.action, "~")
        lines.append(f"  {mark} {KIND_NAMES[change.kind]} {change.key}")
        for name, old, new in listed_fields(change, editor):
            lines.append(
                f"      {name}: {new}"
                if change.action == "add"
                else f"      {name}: {old} -> {new}"
            )
        for note in change.notes:
            lines.append(f"      note: {note}")
    return lines


def _plan_text(plan: Plan) -> list[str]:
    lines = []
    for kind, count in _counts(plan).items():
        lines.append(
            f"{kind}: {count['add']} to add, {count['update']} to update, "
            f"{count['unchanged']} unchanged"
        )
    lines += _change_lines(plan.changes, plan.editor)
    for kind, keys in plan.not_deleted.items():
        if keys:
            lines.append(
                f"  not deleted: {_count(len(keys), kind)} in C-more "
                f"{'is' if len(keys) == 1 else 'are'} not in the workspace: " + ", ".join(keys)
            )
    return lines


def _written_text(target: Target, project: Project, plan: Plan) -> list[str]:
    """Return what a push wrote: the number of records of each kind, and the disabled events
    that it enabled. *project* is the project as it was before the write."""
    parts = []
    for kind, count in _counts(plan).items():
        for action, verb in (("add", "added"), ("update", "updated")):
            if number := count[action]:
                parts.append(f"{_count(number, kind)} {verb}")
    lines = [f"Wrote to {target.project}: {', '.join(parts)}."]
    enabled = [
        c.key
        for c in plan.changes
        if c.kind == "events"
        and c.action == "update"
        and not project.event_rows[int(c.key)].enabled
    ]
    if enabled:
        lines.append(f"Enabled events that were disabled in C-more: {', '.join(enabled)}.")
    return lines


# ---------------------------------------------------------------------------- commands


def cmd_status(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._cmore import busy_reasons, find_targets

    system = env.get_system()
    targets, hidden, silent = find_targets(system)
    found = [_target_json(t) for t in targets]
    target = _target(env, args, need_project=False)
    busy = busy_reasons(system, target) if target.project else []
    data = {
        "target": _target_json(target),
        "found": found,
        "hidden": hidden,
        "silent": list(silent),
        "busy": busy,
    }
    lines = [
        f"{target.editor.product} {_target_json(target)['version']}, pid {target.pid}, "
        f"window {target.main.hwnd:#x}",
        f"project: {target.project or 'none open'}",
    ]
    if target.project:
        lines += [f"screen: {target.screen}", f"working folder: {target.folder}"]
        if busy:
            lines += ["busy:"] + [f"  {r}" for r in busy]
        else:
            lines.append("idle: pycmore may push.")
    if "screenshot" not in target.editor.commands:
        lines.append(_what_works(target.editor))
    return data, lines


def cmd_list(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    target = _target(env, args)
    project = _read(env, target)
    records = _records(project, args.kind)
    data = {
        "kind": args.kind,
        args.kind: [_record_json(args.kind, r) for r in records.values()],
        "left_out": project.skipped[args.kind],
        "note": project.editor.missing_kinds.get(args.kind),
    }
    from .tags import device_name

    lines = []
    for key, record in records.items():
        if args.kind == "tags":
            where = record.address or device_name(record)
            lines.append(f"{key}\t{record.data_type}\t{where}")
        elif args.kind == "messages":
            lines.append(f"{key}\t{record.texts[0]}")
        else:
            trigger = record.trigger
            lines.append(f"{key}\t{record.name}\t{trigger.tag_name} {trigger.state}")
    for key, reason in project.skipped[args.kind].items():
        lines.append(f"not shown: {KIND_NAMES[args.kind]} {key}, because {reason}")
    lines.append(_count(len(records), args.kind))
    if data["note"]:
        lines.append(data["note"])
    return data, lines


def cmd_get(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    kind = {"tag": "tags", "message": "messages", "event": "events"}[args.kind]
    target = _target(env, args)
    project = _read(env, target)
    key: Any = args.key
    if kind != "tags":
        try:
            key = int(args.key)
        except ValueError as err:
            raise Failure(EXIT_USAGE, "usage", f"A {args.kind} number is an integer.") from err
    record = _records(project, kind).get(key)
    if record is None:
        reason = project.skipped[kind].get(str(key))
        if reason:
            message = f"pycmore does not show {args.kind} {key}, because {reason}."
        else:
            message = f"The project has no {args.kind} {key!s}."
            if note := project.editor.missing_kinds.get(kind):
                message = note
        raise Failure(EXIT_REFUSED, "not_found", message)
    data = {"kind": args.kind, "record": _record_json(kind, record)}
    return data, json.dumps(data["record"], ensure_ascii=False, indent=2).splitlines()


def _shot_json(shot: Shot) -> dict[str, Any]:
    return {
        "path": str(shot.path),
        "width": shot.width,
        "height": shot.height,
        "cropped": shot.cropped,
        "note": shot.note,
        "blank": shot.blank,
        "window": shot.window,
    }


def _shot_text(shot: Shot) -> list[str]:
    lines = [f"Saved {shot.width}x{shot.height} of {shot.window or 'the screen'} to {shot.path}."]
    if shot.blank:
        lines.append(
            "The capture is blank: every pixel has the same color. C-more may be minimized, "
            "or the screen may be empty."
        )
    if shot.note:
        lines.append(shot.note)
    return lines


def cmd_screenshot(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    try:
        return _screenshot(env, args)
    except KeyboardInterrupt as err:
        # `save_screen` and `save_all` handle Ctrl+C while they switch screens.
        message = "You stopped pycmore with Ctrl+C. Check which screen C-more shows."
        raise Failure(EXIT_CMORE, "interrupted", message) from err


def _screenshot(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._cmore import TargetError, screenshot

    if (args.out is None) == (args.all is None):
        raise Failure(EXIT_USAGE, "usage", "Name one PNG file to write, or a folder with --all.")
    if args.all is not None and args.screen is not None:
        raise Failure(EXIT_USAGE, "usage", "Use --screen or --all, not both.")
    target = _target(env, args)
    if args.all is not None or args.screen is not None:
        return _other_screens(env, args, target)
    try:
        shot = screenshot(env.get_system(), target, Path(args.out), full=args.full)
    except TargetError as err:
        raise Failure(EXIT_CMORE, "no_screen", str(err)) from err
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not write {args.out}: {err.strerror or err}. Check that the folder "
            "exists and that the file is not open in another program.",
        ) from err
    return _shot_json(shot), _shot_text(shot)


def _other_screens(
    env: Env, args: argparse.Namespace, target: Target
) -> tuple[dict[str, Any], list[str]]:
    """Run `screenshot --screen` or `screenshot --all`."""
    from .live._screens import ScreensError, ScreenShot, save_all, save_screen

    def as_json(taken: ScreenShot) -> dict[str, Any]:
        screen = {"number": taken.screen.number, "name": taken.screen.name}
        same_as = taken.same_as.number if taken.same_as else None
        return {"screen": screen, **_shot_json(taken.shot), "same_as": same_as}

    system = env.get_system()
    how: dict[str, Any] = {
        "full": args.full,
        "times": env.screen_times,
        "clock": env.clock,
        "sleep": env.sleep,
    }
    try:
        if args.all is None:
            one = save_screen(system, target, args.screen, Path(args.out), **how)
            return as_json(one), _shot_text(one.shot)
        every = save_all(system, target, Path(args.all), **how)
    except ScreensError as err:
        saved = [f"saved: screen {s.screen} to {s.shot.path}" for s in err.saved]
        refused = err.code in ("unknown_screen", "file") and err.restored
        raise Failure(
            EXIT_REFUSED if refused else EXIT_CMORE,
            err.code,
            str(err),
            err.details + saved,
            {"saved": [as_json(s) for s in err.saved]},
        ) from err
    data = {"folder": args.all, "screens": [as_json(s) for s in every]}
    lines = [line for s in every for line in _shot_text(s.shot)]
    return data, [*lines, f"{len(every)} {'screen' if len(every) == 1 else 'screens'}"]


def cmd_pull(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._alarms import ALARM_BASE_FILE
    from .live._edits import keep_edits, prune
    from .live._workspace import BASE_FILE, edited_files, pull

    if args.dir is None:
        if not BASE_FILE.is_file() and not (args.alarms is not None and ALARM_BASE_FILE.is_file()):
            raise Failure(
                EXIT_USAGE,
                "usage",
                "The current folder is not a workspace yet. Name the folder that pull writes to, such as "
                "pycmore pull plant. For the current folder, run pycmore pull .",
            )
        args.dir = "."
    if args.alarms is not None:
        return _pull_alarms(env, args)
    folder = Path(args.dir)
    target = _target(env, args)
    _refuse_other_program(folder, target)
    base = _base(folder)
    old = base.project if base and base.project != target.project else None
    if old and not args.force:
        raise Failure(
            EXIT_REFUSED,
            "other_project",
            f"The workspace {folder.resolve()} was pulled from {old}, but C-more has {target.project} open. Pull this project into "
            "another folder. If it is the same project under a new name, run pull with --force.",
        )
    try:
        edited = edited_files(folder) if folder.exists() else []
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not read the files of {folder}, so it replaced nothing: {err}. Check "
            "that you may read them and that no program has them open, then pull again.",
        ) from err
    if edited and not args.force:
        raise Failure(
            EXIT_REFUSED,
            "edited",
            f"{folder} holds edits that pycmore has not pushed: {', '.join(edited)}. "
            f"Push them, or run pull with --force to replace them. {_backup_note(folder)}",
        )
    project = _read(env, target)
    try:
        kept = keep_edits(folder, project, env.now())
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "edits_backup",
            f"pycmore could not back up the files of {folder} before the pull, so it replaced "
            f"nothing: {err}. Check that its files can be read and that the folder can be "
            "written, then pull again.",
        ) from err
    try:
        files = pull(folder, target.project or "", project)
    except OSError as err:
        where = f" The backup of your files is {kept.folder}." if kept else ""
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not write the workspace {folder}: {err}. Check that the folder can "
            f"be written and that no program has its files open, then pull again.{where}",
            data={"edits_backup": _edits_json(kept)},
        ) from err
    if kept:
        prune(folder)
    data = {
        "target": _target_json(target),
        "replaced_project": old,
        "files": files,
        "counts": {k: len(_records(project, k)) for k in KIND_NAMES},
        "left_out": project.skipped,
        "notes": dict(project.editor.missing_kinds),
        "edits_backup": _edits_json(kept),
    }
    guide = _write_guide(folder, target.editor, args, data, seeds=True)
    lines = [f"The workspace {folder.resolve()} was from {old}."] if old else []
    lines += [f"Pulled {target.project} into {folder}:"]
    lines += [f"  {_count(len(_records(project, k)), k)}" for k in KIND_NAMES]
    for kind, skipped in project.skipped.items():
        for key, reason in skipped.items():
            lines.append(f"  not pulled: {KIND_NAMES[kind]} {key}, because {reason}")
    lines += data["notes"].values()
    lines += _old_alarms_note(folder, target.project or "")
    return data, lines + _edits_text(folder, kept) + guide


def _old_alarms_note(folder: Path, project: str) -> list[str]:
    """Return a line if `alarms.json` in *folder* is from another project than *project*, the one of a `pull`."""
    from .live._workspace import ALARMS_FILE

    base = None
    with contextlib.suppress(Failure):
        base = _alarm_base(folder)
    if base is None or not (folder / ALARMS_FILE).is_file():
        return []
    name = Path(base.file).name
    return [] if name.casefold() == project.casefold() else [f"{ALARMS_FILE} is still from {name}."]


def _write_guide(
    folder: Path,
    editor: Editor | None,
    args: argparse.Namespace,
    data: dict[str, Any],
    *,
    seeds: bool,
) -> list[str]:
    """Write the guide for AI agents, unless the user passed --no-agents. Return the lines about it.

    *data*, the JSON output, gets the same facts. A failure here does not fail the command.
    """
    from ._agents import GUIDE_FILE, MARKER, write_guide
    from ._common import word_list

    data["agents"] = None
    if args.no_agents:
        return []
    done = write_guide(folder, editor, seeds=seeds)
    data["agents"] = asdict(done)
    lines = []
    if done.files:
        lines.append(f"Wrote {word_list(done.files)} for AI agents.")
    if done.unlinked:
        lines.append(
            f"{word_list(done.unlinked)} {'does' if len(done.unlinked) == 1 else 'do'} not name "
            f"{GUIDE_FILE}, the guide for AI agents. If you add a line with only {MARKER} there, "
            "pycmore writes a link into that line the next time."
        )
    if done.not_utf8:
        one = len(done.not_utf8) == 1
        lines.append(
            f"{word_list(done.not_utf8)} {'is' if one else 'are'} not UTF-8 text, so pycmore cannot "
            f"tell whether {'it names' if one else 'they name'} {GUIDE_FILE}, the guide for AI "
            f"agents. Save {'it' if one else 'them'} in UTF-8."
        )
    for name in done.kept:
        lines.append(
            f"pycmore did not write its cheat sheet, because {folder / name} is a file of yours. "
            "Rename it to get the sheet."
        )
    if done.error:
        lines.append(f"pycmore could not write the guide for AI agents: {done.error}.")
    return lines


def _refuse_other_program(folder: Path, target: Target) -> None:
    """Refuse if the workspace *folder* is from a project of another program than *target*."""
    base = _base(folder)
    if base and base.editor != target.editor:
        raise Failure(
            EXIT_REFUSED,
            "other_program",
            f"The workspace {folder.resolve()} was pulled from {base.project} in {base.editor.product}, but "
            f"{target.project} is open in {target.editor.product}. A workspace is for one "
            "program. Pull this project into another folder.",
        )


def _edits_json(kept: Backup | None) -> dict[str, Any] | None:
    if kept is None:
        return None
    return {
        "name": kept.name,
        "folder": str(kept.folder),
        "records": kept.records,
        "unreadable": kept.unreadable,
    }


def _edits_text(folder: Path, kept: Backup | None) -> list[str]:
    """Return the lines about *kept*, the backup of the workspace files that a command made."""
    if kept is None:
        return []
    lines = [f"Backup of the files that pycmore replaced: {kept.folder}"]
    if kept.records:
        lines.append("The workspace no longer holds these records as they are in the backup:")
    for kind, keys in kept.records.items():
        lines += [f"  {RECORD_NAMES[kind]} {key}" for key in keys]
    for name in kept.unreadable:
        lines.append(f"pycmore could not read {name}, so check it in the backup.")
    return [*lines, f"To put the files back, run pycmore restore {folder} {kept.name}."]


def _backup_note(folder: Path) -> str:
    """Return the sentences that say what `pull --force` keeps of the workspace *folder*."""
    from .live._edits import EDITS_FOLDER

    return (
        "If the files hold a record that the project does not, pull first copies them to "
        f"{folder / EDITS_FOLDER}. pycmore restore puts them back."
    )


def cmd_restore(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._edits import NoBackupError, RestoreError, backups, restore
    from .live._workspace import ALARMS_FILE

    folder = Path(args.dir)
    try:
        if args.time == "list":
            found = backups(folder)
            listed = [
                {
                    "name": b.name,
                    "time": b.time.isoformat(),
                    "folder": str(b.folder),
                    "files": b.files,
                }
                for b in found
            ]
            lines = [
                f"{b.name}  (taken {b.time:%Y-%m-%d %H:%M:%S})  {', '.join(b.files)}" for b in found
            ]
            return {"backups": listed}, lines or [f"{folder} has no backup of its files yet."]
        result = restore(folder, args.time, env.now())
    except NoBackupError as err:
        raise Failure(EXIT_REFUSED, "no_backup", str(err)) from err
    except RestoreError as err:
        first = (
            f" Before that, it backed up the files of {folder} to {err.kept.folder}."
            if err.kept
            else ""
        )
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not restore the files of {folder}: {err}.{first} Check that the "
            "folder can be written and that no program has its files open, then run pycmore "
            f"restore {folder} {err.chosen.name}.",
            data={"edits_backup": _edits_json(err.kept)},
        ) from err
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not read the backups of {folder}: {err}. Check that you may read the "
            "folder, then run restore again.",
        ) from err
    data = {
        "restored": result.backup.name,
        "folder": str(result.backup.folder),
        "files": result.files,
        "edits_backup": _edits_json(result.kept),
    }
    if not result.files:
        return data, [f"{folder} holds the files of the backup {result.backup.name} already."]
    return data, [
        f"Restored {', '.join(result.files)} in {folder} from the backup {result.backup.name}.",
        *_edits_text(folder, result.kept),
        f"Run pycmore diff {folder}{' --alarms' if result.files == [ALARMS_FILE] else ''} before you push. "
        "The files hold old values, so a push would "
        "also undo what somebody has changed in C-more since then.",
    ]


def _read_workspace(folder: Path) -> tuple[Base, Records, dict[str, str]]:
    """Return the snapshot and the records of the workspace *folder*, and the hash of each file
    from before the read."""
    from .live._workspace import WorkspaceError, file_hashes, read_base, read_workspace

    try:
        hashes = file_hashes(folder)
        return read_base(folder), read_workspace(folder), hashes
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not read a file of {folder}: {_os_reason(err)}",
            [str(err.filename)] if err.filename else [],
        ) from err
    except WorkspaceError as err:
        raise Failure(
            EXIT_REFUSED, "workspace", "The workspace is not valid.", err.problems
        ) from err


def _os_reason(err: Exception) -> str:
    """Return why a file could not be used, and what the user can do if a program holds it."""
    reason = str(getattr(err, "strerror", None) or err).rstrip(".") + "."
    if isinstance(err, PermissionError):
        reason += " Close the program that has the file open, then run the command again."
    return reason


def _file_changed(path: Path, command: str) -> Failure:
    return Failure(
        EXIT_REFUSED,
        "file_changed",
        f"{path} changed while pycmore ran, so pycmore wrote nothing. Run {command} again.",
    )


def _write_tags(
    folder: Path, tags: Iterable[Tag], read: dict[str, str], command: str, data: Any = None
) -> None:
    """Replace the `tags.csv` of the workspace *folder*, if it is still as in *read*."""
    from .live._workspace import TAGS_FILE
    from .tags import project_csv

    _write_files(folder, {TAGS_FILE: project_csv(tags)}, read, command, data)


def _write_files(
    folder: Path, texts: dict[str, str], read: dict[str, str], command: str, data: Any = None
) -> None:
    """Replace the files of the workspace *folder* with *texts*, by name, if they are still as in *read*.

    It replaces every file or none."""
    from .live._workspace import TAGS_FILE, FileChanged, replace_files
    from .tags import CSV_ENCODING

    try:
        contents = {
            name: text.encode(CSV_ENCODING if name == TAGS_FILE else "utf-8")
            for name, text in texts.items()
        }
        replace_files(folder, contents, {name: read.get(name, "") for name in contents})
    except FileChanged as err:
        raise _file_changed(folder / str(err), command) from err
    except (OSError, ValueError) as err:
        paths = " and ".join(str(folder / name) for name in texts)
        what = "the file is as it was" if len(texts) == 1 else "the files are as they were"
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not write {paths}, and {what}: {_os_reason(err)}",
            data=data,
        ) from err


@dataclass(frozen=True)
class Prepared:
    """What `_prepare` read, and the write that it planned.

    `changed` lists the kinds that changed in the project since the pull. `base` is the snapshot of the workspace,
    and `files` has the hash of each of its files.
    """

    target: Target
    project: Project
    plan: Plan
    changed: list[str]
    base: Base
    files: dict[str, str]


def _prepare(env: Env, args: argparse.Namespace, *, idle: bool = False) -> Prepared:
    """Read the workspace and the project, and plan the write. With *idle*, refuse if C-more is
    busy before the read, so that the plan rests on rows that no open dialog of C-more is changing."""
    from .live._project import PlanError, compare, plan
    from .live._workspace import changed_kinds

    folder = Path(args.dir)
    base, records, files = _read_workspace(folder)
    target = _target(env, args)
    _refuse_other_program(folder, target)
    if target.project != base.project:
        raise Failure(
            EXIT_REFUSED,
            "other_project",
            f"The workspace {folder.resolve()} was pulled from {base.project}, but C-more has {target.project} open. "
            "Pull this project into another folder.",
        )
    if idle:
        _require_idle(env, target)
    project = _read(env, target)
    try:
        result = plan(project, records.tags, records.messages, records.events)
    except PlanError as err:
        failure = Failure(
            EXIT_REFUSED,
            "invalid",
            "The workspace holds records that pycmore cannot write, so pycmore wrote nothing. "
            "Fix the records below.",
            err.problems,
        )
        if args.command == "diff":
            # One record that is not valid must not hide the other changes.
            with contextlib.suppress(PlanError):
                found = compare(project, records.tags, records.messages, records.events)
                changed = changed_kinds(base, project)
                failure.data, failure.first = _diff_report(env, args, target, found, changed)
        raise failure from err
    return Prepared(target, project, result, changed_kinds(base, project), base, files)


def cmd_diff(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    if args.alarms is not None:
        return _diff_alarms(env, args)
    ready = _prepare(env, args)
    return _diff_report(env, args, ready.target, ready.plan, ready.changed)


def _diff_report(
    env: Env, args: argparse.Namespace, target: Target, result: Plan, changed: list[str]
) -> tuple[dict[str, Any], list[str]]:
    """Return what `diff` says about *result*. *changed* lists the kinds that changed in C-more since the pull."""
    data = {
        "target": _target_json(target),
        **_plan_json(result),
        "changed_in_cmore": changed,
        "push_refusal": None,
        "push_counts_uses": _changes_a_type(result),
    }
    lines = _plan_text(result)
    refusal = None
    if changed:
        refusal = (
            "changed_since_pull",
            f"C-more's {', '.join(changed)} changed since the pull, so push will refuse. Run "
            f"pycmore pull {args.dir} --force to start again from the project, then make the edits "
            f"again. {_backup_note(Path(args.dir))}",
        )
    elif result.changes:
        try:
            _check_backup_path(_backup_path(env, args, target))
        except OSError as err:
            refusal = (
                "backup",
                f"push will refuse, because it cannot back up {target.database}: {err}. Check "
                "the backup folder.",
            )
    if refusal:
        data["push_refusal"] = {"code": refusal[0], "message": refusal[1]}
        lines.append(refusal[1])
    elif data["push_counts_uses"]:
        lines.append(COUNTS_FIRST)
    return data, lines


def _backup_folder(args: argparse.Namespace) -> Path:
    """Return the folder for the backup: `--backup-dir`, or the workspace's
    `.pycmore/backups`.

    The backup does not go beside `EA_.mdb`. That folder belongs to C-more, and no run has
    checked which of its files C-more's Save Project packs into the project.
    """
    chosen = getattr(args, "backup_dir", None)
    return Path(chosen) if chosen else Path(args.dir) / ".pycmore" / "backups"


def _backup_path(env: Env, args: argparse.Namespace, target: Target) -> Path:
    stamp = env.now().strftime("%Y%m%d-%H%M%S")
    stem = Path(target.project or "project").stem
    suffix = "-before-undo" if args.command == "undo" else ""
    return _backup_folder(args) / f"{stem}-EA_-{stamp}{suffix}.mdb"


def _long_paths() -> bool:
    """Return whether this process may use paths of 260 characters and more."""
    if sys.platform != "win32":
        return True
    import ctypes

    enabled = ctypes.WinDLL("ntdll").RtlAreLongPathsEnabled
    enabled.restype = ctypes.c_ubyte
    return bool(enabled())


def _check_backup_path(path: Path) -> None:
    """Raise OSError if pycmore can tell that the file *path* cannot be written. Create
    nothing."""
    full = Path(os.path.abspath(path))
    if len(str(full)) > 259 and not str(full).startswith("\\\\?\\") and not _long_paths():
        raise OSError(f"the path {full} has {len(str(full))} characters, and Windows allows 259")
    missing = []
    for folder in full.parents:
        if folder.is_dir():
            break
        if os.path.lexists(folder):
            raise NotADirectoryError(f"{folder} is not a folder")
        missing.append(folder.name)
    else:
        raise FileNotFoundError(f"{full.anchor} does not exist")
    for name in missing:
        # A lookup in a folder that exists makes the file system check the name.
        try:
            (folder / name).lstat()
        except FileNotFoundError as err:
            if getattr(err, "winerror", None) not in (None, 2):
                raise OSError(f"Windows does not allow the folder name {name!r}") from err


def _backup(env: Env, args: argparse.Namespace, target: Target) -> Path:
    """Copy `EA_.mdb` to the backup folder and return the copy's path. With `--dry-run`, only
    check that the copy is possible, as far as pycmore can tell without writing."""
    path = _backup_path(env, args, target)
    _check_backup_path(path)
    if path.exists():
        raise Failure(
            EXIT_REFUSED,
            "backup_exists",
            f"The backup {path} exists already, so pycmore wrote nothing. Wait a second, then "
            f"run {args.command} again.",
        )
    if args.dry_run:
        with target.database.open("rb"):
            return path
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target.database, path)
    return path


def _backup_or_refuse(
    env: Env, args: argparse.Namespace, target: Target, data: dict[str, Any]
) -> Path:
    """Make the backup, and refuse if that fails."""
    try:
        return _backup(env, args, target)
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "backup",
            f"pycmore could not back up {target.database}: {err}. It wrote nothing. Check "
            f"the backup folder, then run {args.command} again.",
            data=data,
        ) from err


def _finish(
    args: argparse.Namespace,
    done: str,
    backup: Path,
    data: dict[str, Any],
    steps: Callable[[], list[str]],
) -> list[str]:
    """Run the *steps* after a committed write, and turn any error of them into exit 4.

    *done* says what the write did, for the message. The message also says how to make C-more
    ask to save, or that the user has to save.
    """
    try:
        return steps()
    except Failure as failure:
        if failure.exit_code == EXIT_PARTIAL:
            raise
        raise Failure(
            EXIT_PARTIAL,
            failure.code,
            f"{_first_hint(data)}{done}, but a later step failed: {failure.message} The "
            f"backup of EA_.mdb from before the write is {backup}. {_save_hint(args, data)}",
            failure.details,
            data,
        ) from failure
    except Exception as err:
        raise Failure(
            EXIT_PARTIAL,
            "after_write",
            f"{_first_hint(data)}{done}, but a later step failed: {type(err).__name__}: {err}. The "
            f"backup of EA_.mdb from before the write is {backup}. {_save_hint(args, data)}",
            data=data,
        ) from err


def _editor(data: dict[str, Any]) -> Editor:
    """Return the program of the output *data*."""
    from .live._editors import EDITORS

    return EDITORS[data["target"]["program"]]


def _checked(args: argparse.Namespace, data: dict[str, Any]) -> None:
    """Note in *data* that the project is as the write should leave it, so that `_save_hint` tells a
    user of a program with an `auto_save` to save."""
    if _editor(data).auto_save:
        data["reminder"] = _save_text(args, data, SAVE_NOW)


def _first_hint(data: dict[str, Any]) -> str:
    """Return the start of a message about a step that failed after a write. Only in a program with an
    `auto_save`, before `_checked`, it says not to save."""
    return DO_NOT_SAVE if _editor(data).auto_save and "reminder" not in data else ""


def _save_hint(args: argparse.Namespace, data: dict[str, Any]) -> str:
    """Return what the user must do to keep a write, or to decide whether to keep it.

    `_mark_changed` sets "tag_name_database" after the OK step in the Tag Name Database, and the key
    of the `save_dialog` after the OK step there.
    """
    if _first_hint(data):
        return (
            f"{_first_steps(data)} Then run pycmore diff {args.dir} to see what the project holds. If "
            f"that is what you want, save it in C-more. If not, {PUT_BACK}"
        )
    editor = _editor(data)
    asks = (editor.save_dialog.key if editor.save_dialog else "tag_name_database") in data
    if editor.auto_save:
        return _save_text(args, data, SAVE_ASKS if asks else SAVE_NOW)
    return SAVE_REMINDER if asks else ASK_TO_SAVE


def _backup_name(data: dict[str, Any]) -> str:
    """Return the name of the file that Backup Save of the program writes for the project of *data*."""
    auto_save = _editor(data).auto_save
    assert auto_save is not None
    return Path(data["target"]["project"] or "project").stem + auto_save.suffix


def _first_steps(data: dict[str, Any]) -> str:
    """Return what the user of a program with an `auto_save` has to do first after a write that
    pycmore could not check."""
    return COPY_FIRST.format(product=_editor(data).product, project=data["target"]["project"])


def _save_text(args: argparse.Namespace, data: dict[str, Any], text: str) -> str:
    """Fill in *text*, which is SAVE_NOW or SAVE_ASKS, for a program with an `auto_save`."""
    editor = _editor(data)
    assert editor.auto_save is not None
    text = text.format(
        product=editor.product, place=editor.auto_save.place, backup=_backup_name(data)
    )
    if args.command == "push":
        text += f" pycmore undo {args.dir} takes the push back."
    return text


def _interrupted(args: argparse.Namespace, data: dict[str, Any], err: KeyboardInterrupt) -> Failure:
    """Return the result of a `push` or an `undo` that the user stopped with Ctrl+C.

    `written` in *data* says how far it got, as in the JSON output. The notes of *err* become
    the details.
    """
    if data["written"] is False:
        text = f"You stopped pycmore {args.command} with Ctrl+C. It wrote nothing to the project."
        # `push` opens it before the write if a data type changes.
        if args.command == "undo" or "target" in data:
            text += " If C-more shows its Tag Name Database, close it."
        return Failure(EXIT_CMORE, "interrupted", text, data=data)
    if data["written"]:
        state = "after it wrote to the project"
    else:
        state = "during the write, so it cannot tell whether the write reached the project"
    look = (
        "" if _first_hint(data) else f" Run pycmore diff {args.dir} to see what the project holds."
    )
    return Failure(
        EXIT_PARTIAL,
        "interrupted",
        f"{_first_hint(data)}You stopped pycmore {args.command} with Ctrl+C {state}. "
        f"{_save_hint(args, data)}{look} The backup of EA_.mdb from before the write is "
        f"{data['backup']}.",
        getattr(err, "__notes__", []),
        data,
    )


def _run_write(
    env: Env,
    args: argparse.Namespace,
    steps: Callable[[Env, argparse.Namespace, dict[str, Any]], list[str]],
) -> tuple[dict[str, Any], list[str]]:
    """Run the *steps* of `push` or `undo`, and give a result also after Ctrl+C and after an error
    that no step expects."""
    data: dict[str, Any] = {"written": False}
    try:
        return data, steps(env, args, data)
    except KeyboardInterrupt as err:
        raise _interrupted(args, data, err) from err
    except Failure:
        raise
    except Exception as err:
        if data["written"] is not False:
            raise
        raise Failure(
            EXIT_CMORE,
            "failed",
            f"pycmore {args.command} stopped before the write, so it wrote nothing to the project: "
            f"{type(err).__name__}: {err}. Check that C-more is still open and shows no dialog, then run "
            f"{args.command} again.",
            data=data,
        ) from err


@contextlib.contextmanager
def _nothing_written(data: dict[str, Any], put_back: Callable[[], None]) -> Generator[None]:
    """Run *put_back* if the block ends with any error, or with Ctrl+C, before something was written."""
    try:
        yield
    except BaseException:
        if data["written"] is False:
            with contextlib.suppress(OSError):
                put_back()
        raise


def cmd_push(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    if args.alarms is not None:
        if args.backup_dir:
            raise Failure(
                EXIT_USAGE,
                "usage",
                "--backup-dir is for the backup of EA_.mdb. push --alarms puts the copy of the .mgp file beside it.",
            )
        return _push_alarms(env, args)
    return _run_write(env, args, _push)


def _push(env: Env, args: argparse.Namespace, data: dict[str, Any]) -> list[str]:
    """Run `push`, put the JSON output into *data* and return the lines of text.

    `data["written"]` is None from just before the write until its result is known.
    """
    from .live._jet import JetError
    from .live._undo import RECORD_FILE, save_record
    from .live._workspace import WorkspaceError, is_base

    ready = _prepare(env, args, idle=True)
    target, result = ready.target, ready.plan
    data.update(
        target=_target_json(target),
        counts=_counts(result),
        changes=_changes_json(result.changes),
        not_deleted=result.not_deleted,
        warnings=[],
    )
    if ready.changed:
        raise _changed_since_pull(args, ready.changed, data)
    if not result.changes:
        lines = ["Nothing to push: the project holds every record of the workspace."]
        if target.editor.auto_save and _was_pushed(Path(args.dir), target):
            data["reminder"] = "Save in C-more, if you have not saved since the last push."
            lines.append(data["reminder"])
        return lines
    count_first = _changes_a_type(result)
    if count_first and not args.dry_run:
        # An import of a screen does not change the `Tag.Ref` of a tag that the project has. So a
        # tag with Ref 0 can be in use until C-more counts again.
        _count_uses(env, target, data, "pycmore wrote nothing to the project", "push")
        # The plan refuses if the new count shows a use of a tag whose data type changes.
        try:
            ready = _prepare(env, args, idle=True)
        except Failure as err:
            err.message += " pycmore closed the Tag Name Database with OK, so C-more can ask you to save the project."
            raise
        if ready.changed:
            raise _changed_since_pull(args, ready.changed, data)
        # The second plan reads the files of the workspace again, so it can differ from the first.
        target, result = ready.target, ready.plan
        data.update(
            counts=_counts(result),
            changes=_changes_json(result.changes),
            not_deleted=result.not_deleted,
        )
    backup = _backup_or_refuse(env, args, target, data)
    # C-more may have opened a dialog during the read and the backup.
    _require_idle(env, target)
    if args.dry_run:
        lines = _plan_text(result)
        if count_first:
            lines.append(COUNTS_FIRST)
        return [*lines, "This was a dry run, so pycmore wrote nothing."]
    data["backup"] = str(backup)
    folder = Path(args.dir)
    try:
        same = is_base(folder, ready.base)
    except WorkspaceError as err:
        raise Failure(
            EXIT_REFUSED,
            "workspace",
            "pycmore could not read the workspace again before the write, so it wrote nothing.",
            err.problems,
            data,
        ) from err
    if not same:
        raise Failure(
            EXIT_REFUSED,
            "file_changed",
            f"Another command, such as pull, replaced the files of {folder} while push ran, so push wrote "
            f"nothing. Run pycmore diff {folder}. If it does not list your edits, run pycmore restore {folder} "
            "to put them back. Then push again.",
            data=data,
        )
    try:
        forget = save_record(
            folder,
            target.project or "",
            env.now().isoformat(sep=" ", timespec="seconds"),
            backup,
            result.rows,
        )
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "record",
            f"pycmore could not write {folder / RECORD_FILE}, which undo needs: {err}. It wrote "
            "nothing to the project. Check that the folder can be written, then push again.",
            data=data,
        ) from err
    # If the record stays, undo finds that the project holds nothing of this push.
    with _nothing_written(data, forget):
        database = env.open_database(target.database)
        statements = result.statements
        # The guards run the queries of the read in the write's transaction. The write
        # rolls back if any rows changed since the read. If a data type changes, a new use
        # of a tag counts as a change too.
        guards = list(ready.project.guards)
        if _changes_a_type(result):
            guards.append(ready.project.uses)
        data["written"] = None
        try:
            database.write(statements, guards)
        except Exception as err:
            if isinstance(err, JetError) and err.nothing_written:
                data["written"] = False
                if err.code == "guard":
                    raise _changed_since_pull(args, [], data) from err
                raise Failure(
                    EXIT_DATABASE,
                    "write_failed",
                    f"The database refused the write and rolled it back, so pycmore wrote "
                    f"nothing: {err}",
                    data=data,
                ) from err
            advice = _save_hint(args, data)
            if not _first_hint(data):
                advice = (
                    f"Run pycmore diff {args.dir} to see what the project holds. If it holds the "
                    f"records: {advice}"
                )
            raise Failure(
                EXIT_PARTIAL,
                "write_unknown",
                f"{_first_hint(data)}pycmore cannot tell whether the write reached the database: "
                f"{err} {advice} The backup of EA_.mdb from before the write is {backup}.",
                data=data,
            ) from err
    data["written"] = True
    return _finish(
        args,
        "pycmore wrote the records",
        backup,
        data,
        lambda: [
            *_written_text(target, ready.project, result),
            *_after_write(env, args, ready, data, backup),
        ],
    )


def _was_pushed(folder: Path, target: Target) -> bool:
    """Return whether the last push from the workspace *folder* went to the project of *target*."""
    from .live._undo import UndoError, read_record

    try:
        return read_record(folder).project == target.project
    except UndoError:
        return False


def _changes_a_type(result: Plan) -> bool:
    """Return whether *result* changes the data type of a tag that the project has."""
    return any(
        change.action == "update" and any(name == "data_type" for name, _, _ in change.fields)
        for change in result.changes
    )


def _count_uses(env: Env, target: Target, data: dict[str, Any], state: str, command: str) -> None:
    """Have C-more count again how often the project uses each tag, before *command* writes.

    C-more counts when its Tag Name Database closes with OK. *state* says that nothing was written,
    for the message of a failure.
    """
    from .live._cmore import StepError, mark_changed

    try:
        mark_changed(env.get_system(), target, env.step_times)
    except Exception as err:
        raise Failure(
            EXIT_CMORE,
            "tag_name_database",
            f"{state}. C-more has to count first how often the project uses the tags. {err} Close "
            f"what is open in C-more, then run {command} again.",
            err.windows if isinstance(err, StepError) else [],
            data,
        ) from err


def _changed_since_pull(
    args: argparse.Namespace, changed: list[str], data: dict[str, Any] | None = None
) -> Failure:
    what = f"C-more's {', '.join(changed)}" if changed else "The project"
    return Failure(
        EXIT_REFUSED,
        "changed_since_pull",
        f"{what} changed since the pull, so pycmore wrote nothing. Run pycmore pull "
        f"{args.dir} --force to start again from the project, then make the edits again. "
        f"{_backup_note(Path(args.dir))}",
        data={**(data or {}), "changed_in_cmore": changed},
    )


def _after_write(
    env: Env,
    args: argparse.Namespace,
    ready: Prepared,
    data: dict[str, Any],
    backup: Path,
) -> list[str]:
    """Check the write, make C-more see the change and refresh the snapshot.

    Any error here comes after a committed write. `_finish` turns it into exit 4.
    """
    from .live._project import read_back
    from .live._workspace import is_base, read_base, write_base

    target, base = ready.target, ready.base
    after = _read(env, target)
    problems = read_back(after, ready.plan)
    if problems:
        raise Failure(
            EXIT_PARTIAL,
            "read_back",
            f"{_first_hint(data)}pycmore wrote the records, but the database does not hold all of "
            f"them. The backup of EA_.mdb from before the write is {backup}. "
            f"{_save_hint(args, data)}",
            problems,
            data,
        )
    _checked(args, data)
    folder = Path(args.dir)

    def refresh(project: Project) -> None:
        """Write the snapshot, unless another command has replaced the one that this push knows."""
        nonlocal base
        if is_base(folder, base):
            # An edit that the user made since the push read the files is not in the project.
            write_base(folder, target.project or "", project, ready.files)
            base = read_base(folder)
        elif not data["warnings"]:
            data["warnings"].append(
                f"Another command replaced the files of {folder} during the push, so they may lack what the "
                f"push wrote. Run pycmore diff {folder} before you push again."
            )

    _mark_changed(env, args, target, data, "pycmore wrote the records", lambda: refresh(after))
    final = _read(env, target)
    if final.hashes == after.hashes:
        # C-more's new counts change which tags the snapshot lists as used. Any other change is
        # not pycmore's: the snapshot leaves it out, so `diff` shows it and `push` refuses.
        refresh(final)
    data["reminder"] = _save_hint(args, data)
    lines = [f"Backup of EA_.mdb: {backup}", *_steps_text(data), *data["warnings"]]
    return [*lines, data["reminder"]]


def _steps_text(data: dict[str, Any]) -> list[str]:
    """Return a line for each OK step after the write."""
    lines = ["C-more's Tag Name Database opened and closed with OK."]
    if (dialog := _editor(data).save_dialog) and dialog.key in data:
        lines.append(f"C-more's {dialog.title} opened and closed with OK.")
    return lines


def _mark_changed(
    env: Env,
    args: argparse.Namespace,
    target: Target,
    data: dict[str, Any],
    done: str,
    files: Callable[[], None],
) -> None:
    """Open C-more's Tag Name Database after a write and close it with OK. In a program with a
    `save_dialog`, do the same with that dialog. Then run *files*.

    *files* writes files of the workspace. It runs also if a step in C-more fails or the user
    presses Ctrl+C, so that the next command knows of the write. It runs last, so that its own
    failure cannot keep C-more from asking to save.
    """
    from .live._cmore import StepError, mark_changed, tag_database_dialog

    def files_failed() -> list[str]:
        """Run *files* and return a line about its error, if it fails."""
        try:
            files()
        except Exception as err:
            return [f"Another step failed too: {type(err).__name__}: {err}"]
        return []

    for dialog in (tag_database_dialog(target.editor), target.editor.save_dialog):
        if dialog is None:
            continue
        try:
            step = mark_changed(env.get_system(), target, env.step_times, dialog=dialog)
        except KeyboardInterrupt as err:
            for line in files_failed():
                err.add_note(line)
            if dialog == target.editor.save_dialog:
                err.add_note(f"If C-more shows its {dialog.title}, close it with OK.")
            raise
        except Exception as err:
            details = [*(err.windows if isinstance(err, StepError) else []), *files_failed()]
            raise Failure(
                EXIT_PARTIAL,
                dialog.key,
                f"{done}, but the last step in C-more failed: {err} {_save_hint(args, data)} The "
                f"backup of EA_.mdb from before the write is {data['backup']}.",
                details,
                data,
            ) from err
        data[dialog.key] = {"dialog": step.dialog, "seconds": step.seconds}
    if target.editor.auto_save:
        data["save"] = {
            "asks_on_close": True,
            "auto_save_can_save": True,
            "auto_save_backup": _backup_name(data),
        }
        if args.command == "push":
            data["save"]["undo"] = f"pycmore undo {args.dir}"
    files()


def _undo_refusal(err: UndoError, data: dict[str, Any] | None = None) -> Failure:
    return Failure(
        EXIT_REFUSED,
        err.code,
        f"pycmore did not undo the push, and changed no record. {err} To go back by hand, see "
        f"{UNDO_GUIDE}.",
        err.details,
        data,
    )


def _undo_counts(changes: Sequence[Change]) -> dict[str, dict[str, int]]:
    return {
        kind: {
            action: sum((c.kind, c.action) == (kind, action) for c in changes)
            for action in ("remove", "revert")
        }
        for kind in KIND_NAMES
    }


def _undo_text(pushed_at: str, target: Target, undo: Undo, *, dry_run: bool) -> list[str]:
    """Return what an undo does, or with *dry_run* what it would do."""
    parts = [
        f"{_count(number, kind)} {verb}"
        for kind, count in _undo_counts(undo.changes).items()
        for verb, number in (("removed", count["remove"]), ("put back", count["revert"]))
        if number
    ]
    first = "Would undo" if dry_run else "Undid"
    return [
        f"{first} the push of {pushed_at} to {target.project}: {', '.join(parts)}.",
        *_change_lines(undo.changes, target.editor),
        *undo.warnings,
    ]


# ---------------------------------------------------------------------------- alarms of C-more Micro


@dataclass(frozen=True)
class AlarmsRead:
    """What `diff --alarms` and `push --alarms` read: the files of the workspace, and the `.mgp` file.

    `written` is the hash of `alarms.json`. `notes` has the text of `open_note`, if there is one.
    """

    folder: Path
    base: AlarmBase
    file: AlarmFile
    alarms: list[MicroAlarm]
    written: str | None
    notes: list[str]


def _alarm_base(folder: Path) -> AlarmBase | None:
    from .live._alarms import read_alarm_base
    from .live._workspace import WorkspaceError

    try:
        return read_alarm_base(folder)
    except WorkspaceError as err:
        raise Failure(
            EXIT_REFUSED, "workspace", "The workspace is not valid.", err.problems
        ) from err
    except OSError as err:
        raise _alarm_file_failure(folder, err) from err


def _alarm_file_failure(path: Path, err: Exception) -> Failure:
    return Failure(EXIT_REFUSED, "file", f"pycmore could not read {path}: {_os_reason(err)}")


def _alarm_path(args: argparse.Namespace, base: AlarmBase | None) -> Path:
    """Return the whole path of the `.mgp` file that `--alarms` names, or that the workspace has from before."""
    again = f"pycmore {args.command} {args.dir} --alarms"
    if args.alarms:
        if Path(args.alarms).suffix.lower() != ".mgp":
            raise Failure(
                EXIT_USAGE,
                "usage",
                f"{args.alarms} is not the name of an .mgp file. Write the folder of the workspace before --alarms, "
                f"as in pycmore {args.command} plant --alarms, and the file after it.",
            )
        path = Path(os.path.abspath(args.alarms))
    elif base is None:
        raise Failure(
            EXIT_USAGE if args.command == "pull" else EXIT_REFUSED,
            "no_alarms",
            f"{Path(args.dir).resolve()} has no alarms yet. Name the file of your project, as in "
            f"pycmore pull {args.dir} --alarms line3.mgp.",
        )
    else:
        path = Path(base.file)
    if not path.is_file():
        moved = f" If you moved or renamed it, name it again: {again} NEW.mgp"
        raise Failure(
            EXIT_REFUSED, "no_file", f"There is no file {path}.{'' if args.alarms else moved}"
        )
    return path


def _read_alarm_file(env: Env, path: Path, *, writes: bool = False) -> tuple[AlarmFile, list[str]]:
    """Read the `.mgp` file at *path*. Refuse if pycmore cannot read all alarms.

    If C-more Micro is open, a command that *writes* refuses. Another one gets a note with the time of the last save.
    """
    from .ea9._alarm_file import AlarmFileError, open_note, read_alarm_file, refuse_open
    from .live._jet import JetError

    note = None
    try:
        if writes:
            refuse_open(env.get_system(), "the command")
        else:
            note = open_note(env.get_system(), path)
        file = read_alarm_file(path)
    except AlarmFileError as err:
        raise Failure(EXIT_CMORE, err.code, str(err)) from err
    except JetError as err:
        raise Failure(EXIT_DATABASE, "database", str(err)) from err
    except OSError as err:
        raise _alarm_file_failure(path, err) from err
    except ValueError as err:
        saving = (
            " If C-more Micro is saving the file just now, run the command again." if note else ""
        )
        raise Failure(EXIT_REFUSED, "file", f"{err}{saving}") from err
    if file.old.problems:
        raise Failure(
            EXIT_REFUSED,
            "alarms",
            f"pycmore cannot read all alarms of {path}, so it wrote nothing.",
            file.old.problems,
        )
    return file, [note] if note else []


def _pull_alarms(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._alarms import AlarmBase, alarms_hash, format_alarms_json, write_alarm_base
    from .live._editors import MICRO
    from .live._edits import keep_alarms, prune
    from .live._workspace import ALARMS_FILE, replace_files

    folder = Path(args.dir)
    try:
        base = _alarm_base(folder)
    except Failure:
        if not (args.force and args.alarms):
            raise
        base = None
    path = _alarm_path(args, base)
    project = _base(folder)
    if project and project.editor != MICRO:
        raise Failure(
            EXIT_REFUSED,
            "other_program",
            f"The workspace {folder.resolve()} was pulled from {project.project} in {project.editor.product}, and "
            f"{path.name} is a project of {MICRO.product}. Pull these alarms into another folder.",
        )
    known = base is not None and Path(base.file) == path
    if not args.force:
        _refuse_other_alarms(folder, base, path)
        # After a rename, `base.json` still has the old name. If the user has pulled these alarms, they know.
        if project and not known and project.project.casefold() != path.name.casefold():
            raise _other_file(folder, project.project, path)
    file, notes = _read_alarm_file(env, path)
    contents = format_alarms_json(file.alarms)
    try:
        written = alarms_hash(folder)
        if written and written != (base and base.written) and not args.force:
            raise Failure(
                EXIT_REFUSED,
                "edited",
                f"{folder / ALARMS_FILE} holds edits that pycmore has not pushed. Push them, or run pull with "
                f"--force to replace them. {_backup_note(folder)}",
            )
        kept = keep_alarms(folder, file.alarms, env.now())
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "edits_backup",
            f"pycmore could not back up {folder / ALARMS_FILE} before the pull, so it replaced nothing: "
            f"{_os_reason(err)}",
        ) from err
    warnings = [*notes, *_tags_of_backup(kept, base, file)]
    data = {
        "file": str(path),
        "files": {"alarms": str(folder / ALARMS_FILE)},
        "warnings": warnings,
        "counts": {"alarms": len(file.alarms)},
        "edits_backup": _edits_json(kept),
    }
    try:
        folder.mkdir(parents=True, exist_ok=True)
        replace_files(folder, {ALARMS_FILE: contents})
        time = env.now().astimezone().isoformat(timespec="seconds")
        written = alarms_hash(folder) or ""
        write_alarm_base(
            folder, AlarmBase(str(path), file.fingerprint, written, time, file.tag_texts)
        )
    except OSError as err:
        where = f" The backup of your file is {kept.folder}." if kept else ""
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not write the workspace {folder}: {_os_reason(err)}{where}",
            data=data,
        ) from err
    if kept:
        prune(folder)
    lines = [f"Pulled the alarms of {path.name} into {folder}:"]
    return data, [
        *lines,
        f"  {_number(len(file.alarms), 'alarm')}",
        *_edits_text(folder, kept),
        *warnings,
    ]


def _tags_of_backup(kept: Backup | None, base: AlarmBase | None, file: AlarmFile) -> list[str]:
    """Return a warning about the tags of the alarms in the backup *kept* that are other tags in *file*.

    After a `restore`, `push` compares the tags with those of this pull. So it cannot see the change.
    """
    from .live._alarms import read_alarms_json
    from .live._workspace import WorkspaceError

    if kept is None or base is None:
        return []
    try:
        tags = [*file.changed_tags(base.tags, read_alarms_json(kept.folder))]
    except (OSError, WorkspaceError):
        return []
    if not tags:
        return []
    return [f"If you restore the backup, its alarms use other tags than before: {'; '.join(tags)}."]


def _refuse_other_alarms(folder: Path, base: AlarmBase | None, path: Path) -> None:
    """Refuse *path* if the workspace has the alarms of another file that is still there.

    If that file is gone, the user moved or renamed it.
    """
    if base and Path(base.file) != path and Path(base.file).is_file():
        raise _other_file(folder, base.file, path)


def _other_file(folder: Path, other: str, path: Path) -> Failure:
    return Failure(
        EXIT_REFUSED,
        "other_project",
        f"The workspace {folder.resolve()} is for {other}, and you named {path}. Pull that project into another "
        "folder. If it is the same project under a new name, run "
        f'pycmore pull {folder} --alarms "{path}" --force. {_backup_note(folder)}',
    )


def _read_alarms(env: Env, args: argparse.Namespace, *, writes: bool = False) -> AlarmsRead:
    from .live._alarms import alarms_hash, read_alarms_json
    from .live._workspace import ALARMS_FILE, WorkspaceError

    folder = Path(args.dir)
    base = _alarm_base(folder)
    path = _alarm_path(args, base)
    if base is None:
        args.alarms = ""
        _alarm_path(args, base)
    assert base is not None
    _refuse_other_alarms(folder, base, path)
    try:
        written = alarms_hash(folder)
        alarms = read_alarms_json(folder)
    except WorkspaceError as err:
        raise Failure(
            EXIT_REFUSED, "workspace", "The workspace is not valid.", err.problems
        ) from err
    except OSError as err:
        raise _alarm_file_failure(folder / ALARMS_FILE, err) from err
    file, notes = _read_alarm_file(env, path, writes=writes)
    return AlarmsRead(folder, base, file, alarms, written, notes)


def _alarm_counts(changes: Sequence[Change], same: int) -> dict[str, dict[str, int]]:
    found = {action: sum(c.action == action for c in changes) for action in _ALARM_WORDS}
    return {"alarms": {**found, "unchanged": same}}


_ALARM_WORDS = {"add": "added", "update": "updated", "remove": "removed"}


def _alarms_changed(read: AlarmsRead) -> str | None:
    """Return why `push --alarms` refuses if the file has other alarms than at the pull, or None.

    It also refuses if a tag of an alarm is another one, because an alarm must not go onto another tag.
    """
    name = read.file.path.name
    if read.file.fingerprint != read.base.fingerprint:
        why = f"The alarms in {name} changed since the pull, so push refuses."
    elif tags := [*read.file.changed_tags(read.base.tags, read.alarms)]:
        why = (
            f"These tags in {name} changed since the pull, or it is another project, so push refuses: "
            f"{'; '.join(tags)}."
        )
    else:
        return None
    return (
        f"{why} Run pycmore pull {read.folder} --alarms --force to start again from the file, then make the edits "
        f"again. {_backup_note(read.folder)}"
    )


def _alarm_report(read: AlarmsRead) -> tuple[dict[str, Any], list[str]]:
    """Return what `diff --alarms` and `push --alarms` say about the changes."""
    from .live._alarms import alarm_changes

    changes, same = alarm_changes(read.file, read.alarms)
    refusal = _alarms_changed(read)
    data = {
        "file": str(read.file.path),
        "counts": _alarm_counts(changes, same),
        "changes": _changes_json(changes),
        "changed_in_cmore": ["alarms"] if refusal else [],
        "warnings": [*read.notes],
    }
    counts = data["counts"]["alarms"]
    lines = [
        f"alarms: {counts['add']} to add, {counts['update']} to update, {counts['remove']} to remove, "
        f"{counts['unchanged']} unchanged"
    ]
    for change in changes:
        mark = {"add": "+", "remove": "-"}.get(change.action, "~")
        lines.append(f"  {mark} alarm {change.key}")
        for name, old, new in change.fields:
            values = {"add": new, "remove": old}.get(change.action, f"{old} -> {new}")
            lines.append(f"      {name}: {values}")
    return data, lines


def _new_alarms(read: AlarmsRead, data: dict[str, Any]) -> bytes:
    """Return the bytes of the file with the alarms of the workspace, and put the notes about them into *data*."""
    try:
        new, notes = read.file.with_alarms(read.alarms)
    except ValueError as err:
        raise Failure(
            EXIT_REFUSED,
            "invalid",
            "alarms.json holds alarms that pycmore cannot write, so pycmore wrote nothing. Fix the alarms below.",
            str(err).splitlines(),
            data,
        ) from err
    data["warnings"] += [str(note) for note in notes]
    return new


def _diff_alarms(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    read = _read_alarms(env, args)
    data, lines = _alarm_report(read)
    refusal = _alarms_changed(read)
    data["push_refusal"] = {"code": "changed_since_pull", "message": refusal} if refusal else None
    if refusal:
        return data, [*lines, refusal, *read.notes]
    try:
        _new_alarms(read, data)
    except Failure as failure:
        failure.first = [*lines, *read.notes]
        raise
    return data, [*lines, *data["warnings"]]


def _push_alarms(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    data: dict[str, Any] = {"written": False}
    try:
        return data, _write_alarms(env, args, data)
    except KeyboardInterrupt as err:
        if data["written"] is False:
            text = "You stopped pycmore push with Ctrl+C. It did not change the project."
            raise Failure(EXIT_CMORE, "interrupted", _with_notes(text, err), data=data) from err
        when = (
            "after it wrote the alarms."
            if data["written"]
            else "and it cannot read the file to see whether it wrote the alarms."
        )
        raise Failure(
            EXIT_PARTIAL,
            "interrupted",
            f"You stopped pycmore push with Ctrl+C {when} {_alarm_way_back(data)}",
            data=data,
        ) from err


def _alarm_way_back(data: dict[str, Any]) -> str:
    return _put_alarms_back(data["backup"], data["file"])


def _put_alarms_back(copy: str, file: str) -> str:
    """Return how the user takes a `push --alarms` back. Nobody can tell what else the file holds by then."""
    return (
        f"To take the push back, close C-more Micro, rename {file} to another name, then rename {copy} to "
        f"{Path(file).name}. You then lose what you saved in the project after the push."
    )


def _with_notes(text: str, err: BaseException) -> str:
    """Return *text* with the notes of *err*. `replace_file` names a copy that it made in one."""
    return " ".join([text, *getattr(err, "__notes__", ())])


def _write_alarms(env: Env, args: argparse.Namespace, data: dict[str, Any]) -> list[str]:
    """Run `push --alarms`, put the JSON output into *data* and return the lines of text."""
    from .ea9._alarm_file import AlarmFileError, copy_path, read_alarm_file, replace_file
    from .live._alarms import alarms_hash, write_alarm_base
    from .live._workspace import ALARMS_FILE

    read = _read_alarms(env, args, writes=True)
    file, path = read.file, read.file.path
    report, lines = _alarm_report(read)
    data.update(report)
    if refusal := _alarms_changed(read):
        raise Failure(EXIT_REFUSED, "changed_since_pull", refusal, data=data)
    new = _new_alarms(read, data)
    if args.dry_run:
        lines += data["warnings"]
        return [*lines, "This was a dry run, so pycmore wrote nothing."]
    if alarms_hash(read.folder) != read.written or _alarm_base(read.folder) != read.base:
        raise _file_changed(read.folder / ALARMS_FILE, "push")
    if new == file.data:
        # The user can have named the file again, or changed only the spaces in alarms.json.
        write_alarm_base(
            read.folder, replace(read.base, file=str(path), written=read.written or "")
        )
        return [f"Nothing to push: {path.name} holds every alarm of the workspace."]
    copy = copy_path(path)
    try:
        replace_file(file, new, copy, env.get_system(), "the command")
    except BaseException as err:
        if getattr(err, "__notes__", ()):  # `replace_file` made the copy.
            data["backup"] = str(copy)
        if isinstance(err, AlarmFileError):
            code = EXIT_REFUSED if err.code == "file_changed" else EXIT_CMORE
            raise Failure(code, err.code, _with_notes(str(err), err), data=data) from err
        if isinstance(err, OSError):
            text = f"pycmore could not write {path}, and the file is as it was: {_os_reason(err)}"
            raise Failure(EXIT_REFUSED, "file", _with_notes(text, err), data=data) from err
        if not isinstance(err, KeyboardInterrupt):
            raise
        data["written"] = None
        with contextlib.suppress(OSError):
            data["written"] = path.read_bytes() == new
        if data["written"] is not False:  # The write comes after the copy.
            data["backup"] = str(copy)
        raise
    data |= {"written": True, "backup": str(copy)}
    try:
        after = read_alarm_file(path)
        if after.data != new or after.meanings(after.alarms) != file.meanings(read.alarms):
            raise ValueError("the file does not hold the alarms of the workspace")
        time = env.now().astimezone().isoformat(timespec="seconds")
        base = replace(
            read.base, file=str(path), fingerprint=after.fingerprint, time=time, copy=str(copy)
        )
        write_alarm_base(read.folder, replace(base, written=read.written or ""))
    except (OSError, RuntimeError, ValueError) as err:
        raise Failure(
            EXIT_PARTIAL,
            "after_write",
            f"pycmore wrote the alarms to {path}, but a later step failed: {err}. {_alarm_way_back(data)}",
            data=data,
        ) from err
    counts = data["counts"]["alarms"]
    done = [
        f"{_number(n, 'alarm')} {word}" for key, word in _ALARM_WORDS.items() if (n := counts[key])
    ]
    return [
        f"Wrote to {path.name}: {', '.join(done)}.",
        *data["warnings"],
        f"Copy of the file from before: {copy}",
        _alarm_way_back(data),
        "Open the project in C-more Micro and check the alarms under Setup > Alarm Control Setup.",
    ]


def _undo_alarms_note(folder: Path) -> list[str]:
    """Return a line that says that `undo` leaves the alarms alone, if the copy of the last `push --alarms` is there.

    It does not say how to go back, because the user can have saved other work in the project since then.
    """
    try:
        base = _alarm_base(folder)
    except Failure:
        return []
    if base is None or base.copy is None or not Path(base.copy).is_file():
        return []
    return [f"undo does not cover push --alarms. The copy from before that push is {base.copy}."]


def cmd_undo(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    note = _undo_alarms_note(Path(args.dir))
    try:
        data, lines = _run_write(env, args, _undo)
    except Failure as failure:
        failure.details += note
        raise
    return data, [*lines, *note]


def _undo(env: Env, args: argparse.Namespace, data: dict[str, Any]) -> list[str]:
    """Run `undo`, put the JSON output into *data* and return the lines of text.

    `data["written"]` is None from just before the write until its result is known.
    """
    from .live._jet import JetError
    from .live._undo import (
        UndoError,
        check_uses,
        count_files_as_edited,
        delete_record,
        differences,
        prove,
        read_backup,
        read_record,
        read_state,
    )
    from .live._workspace import base_matches, pulled_hashes, write_base

    folder = Path(args.dir)
    try:
        record = read_record(folder)
    except UndoError as err:
        raise _undo_refusal(err) from err
    target = _target(env, args)
    data["target"] = _target_json(target)
    if target.project != record.project:
        raise _undo_refusal(
            UndoError(
                "other_project",
                f"The last push from {folder.resolve()} went to {record.project}, but C-more has "
                f"{target.project} open. If that is another project, open {record.project} and "
                "run undo again. If you saved the project under a new name, save it as "
                f"{record.project} in another folder and run undo again.",
            ),
            data,
        )
    _require_idle(env, target)
    database = env.open_database(target.database)

    def proved(*, counted: bool) -> tuple[State, Undo]:
        """Read the open project, and prove that the undo takes back exactly the push."""
        now = read_state(database, target.editor)
        undo = prove(record, before, now)
        data["counts"] = _undo_counts(undo.changes)
        data["changes"] = _changes_json(undo.changes)
        data["warnings"] = undo.warnings
        check_uses(undo.tags, counted=counted)
        return now, undo

    try:
        before = read_backup(record, env.open_database, target.editor)
        now, undo = proved(counted=False)
        backup = _backup_or_refuse(env, args, target, data)
        # C-more may have opened a dialog during the read and the backup.
        _require_idle(env, target)
        if args.dry_run:
            lines = _undo_text(record.pushed_at, target, undo, dry_run=True)
            if undo.tags:
                lines.append(
                    "Before it writes, undo has C-more count again how often the project uses "
                    "the tags. It still refuses if the count is too high."
                )
            return [*lines, "This was a dry run, so pycmore wrote nothing."]
        data["backup"] = str(backup)
        if undo.tags:
            state = "pycmore did not undo the push, and changed no record"
            _count_uses(env, target, data, state, "undo")
            now, undo = proved(counted=True)
    except UndoError as err:
        raise _undo_refusal(err, data) from err
    except (JetError, OSError) as err:
        raise Failure(
            EXIT_DATABASE,
            "database",
            f"pycmore could not read {target.database} or the backup {record.backup}: {err}. It "
            "changed no record.",
            data=data,
        ) from err
    try:
        # A snapshot of another project or another state stays as it is, so that push still
        # refuses. Else the snapshot never takes the edits in the workspace files for pushed
        # ones from here on, also if pycmore is stopped after the write.
        known = base_matches(folder, target.project, now.project)
        put_back = count_files_as_edited(folder, before.project) if known else lambda: None
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not write to the workspace {folder}: {err}. It did not undo the push. "
            "Check that the folder can be written, then run undo again.",
            data=data,
        ) from err
    with _nothing_written(data, put_back):
        _require_idle(env, target)
        data["written"] = None
        try:
            # The guards read every table again in the write's transaction, with `Tag.Ref`.
            database.write(undo.statements, now.guards)
        except Exception as err:
            if isinstance(err, JetError) and err.nothing_written:
                data["written"] = False
                if err.code == "guard":
                    raise _undo_refusal(
                        UndoError(
                            "changed_since_push", "The project changed while pycmore read it."
                        ),
                        data,
                    ) from err
                raise Failure(
                    EXIT_DATABASE,
                    "write_failed",
                    "The database refused the write and rolled it back, so the push is still in "
                    f"the project: {err}",
                    data=data,
                ) from err
            first, advice = "Run", _save_hint(args, data)
            if _first_hint(data):
                first = f"{_first_steps(data)} Then run"
                advice = f"Save in C-more. To take the undo back instead, {PUT_BACK}"
            raise Failure(
                EXIT_PARTIAL,
                "write_unknown",
                f"{_first_hint(data)}pycmore cannot tell whether the undo reached the database: "
                f"{err} {first} pycmore undo {args.dir} again. It undoes the push if the project "
                f"still holds it, and refuses if the push is gone. If it is gone: {advice} The "
                f"backup of EA_.mdb from before the write is {backup}.",
                data=data,
            ) from err
    data["written"] = True

    def steps() -> list[str]:
        after = read_state(database, target.editor)
        if wrong := differences(before.rows, after.rows):
            raise Failure(
                EXIT_PARTIAL,
                "read_back",
                f"{_first_hint(data)}pycmore undid the push, but the project is not as it was before "
                f"the push. The backup of EA_.mdb from before the undo is {backup}. "
                f"{_save_hint(args, data)} The list below names the records that differ.",
                wrong,
                data,
            )
        _checked(args, data)

        def files(old: Project, new: Project) -> None:
            """Change the snapshot from *old* to *new*, if it matched before the undo and
            matches *old* now."""
            if known and base_matches(folder, target.project, old):
                write_base(folder, target.project or "", new, pulled_hashes(new))

        def first_files() -> None:
            files(now.project, after.project)
            delete_record(folder, record)

        _mark_changed(env, args, target, data, "pycmore undid the push", first_files)
        final = _read(env, target)
        if final.hashes == after.project.hashes:
            # C-more's new counts change which tags the snapshot lists as used.
            files(after.project, final)
        data["reminder"] = _save_hint(args, data)
        if known:
            about_files = (
                f"The files in {folder} keep your edits. Run pycmore diff {folder} to see what a "
                "push would write again."
            )
        else:
            about_files = (
                f"pycmore has no record that the files in {folder} belong to the project as it "
                f"was before the undo, so run pycmore diff {folder} before you push."
            )
        return [
            *_undo_text(record.pushed_at, target, undo, dry_run=False),
            f"Backup of EA_.mdb from before the undo: {backup}",
            *_steps_text(data),
            about_files,
            data["reminder"],
        ]

    return _finish(args, "pycmore undid the push", backup, data, steps)


def cmd_add_nicknames(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._nicknames import NicknamesError, merge, read_nicknames
    from .live._workspace import TAGS_FILE

    folder = Path(args.dir)
    base, records, read = _read_workspace(folder)
    try:
        nicknames = read_nicknames(Path(args.csv))
        result = merge(records, base, nicknames.records, args.device)
    except NicknamesError as err:
        raise Failure(EXIT_REFUSED, err.code, str(err), err.details) from err
    path = folder / TAGS_FILE
    written = bool(result.changes) and not args.dry_run
    if written:
        # `merge` checked the limits of each tag that it changed. The other tags stay as they
        # are, and `push` checks them if they differ from the project.
        _write_tags(folder, result.tags, read, "add-nicknames")
    counts = {
        "add": sum(c.action == "add" for c in result.changes),
        "update": sum(c.action == "update" for c in result.changes),
        "unchanged": result.unchanged,
        "skipped": len(result.skipped),
        "system": nicknames.system,
    }
    data = {
        "device": result.device,
        "counts": {"tags": counts},
        "changes": _changes_json(result.changes),
        "skipped": [asdict(s) for s in result.skipped],
        "written": written,
    }
    lines = [
        f"tags: {counts['add']} to add, {counts['update']} to update, "
        f"{counts['unchanged']} unchanged, {counts['skipped']} skipped (device {result.device})"
    ]
    if nicknames.system:
        names = "nickname" if nicknames.system == 1 else "nicknames"
        lines.append(f"left out: {nicknames.system} system {names} of CLICK")
    lines += _change_lines(result.changes, base.editor)
    for s in result.skipped:
        # Quotes show the spaces at the ends of a name.
        name = s.nickname if s.nickname == s.nickname.strip() else repr(s.nickname)
        lines.append(f"  skipped {name} ({s.address}): {s.reason}")
    if written:
        lines.append(f"Wrote {path}. Run pycmore diff {folder} to see what push would change.")
    elif result.changes:
        lines.append("This was a dry run, so pycmore wrote nothing.")
    else:
        lines.append(f"There is nothing to write, so {path} stays as it is.")
    return data, lines


def _tag_or_none(tag: Tag | None) -> dict[str, Any] | None:
    return None if tag is None else _record_json("tags", tag)


def _message_or_none(message: Message | None) -> dict[str, Any] | None:
    return None if message is None else _record_json("messages", message)


def _conflict_lines(conflict: Conflict, source: str) -> list[str]:
    """Return the lines about one tag that C-more would not use as the file *source* expects."""
    from .live._add_screens import describe

    lines = [f"{conflict.name}: {conflict.reason}."]
    lines.append(f"    {source}: {describe(conflict.yours)}")
    if conflict.project is not None:
        uses = f"{conflict.uses} {'use' if conflict.uses == 1 else 'uses'}"
        if conflict.events:
            events = "event" if len(conflict.events) == 1 else "events"
            uses += f", {events} {', '.join(map(str, conflict.events))}"
        lines.append(f"    the project: {describe(conflict.project)} ({uses})")
    if conflict.edited is not None:
        lines.append(f"    tags.csv, not pushed: {describe(conflict.edited)}")
    if not conflict.tested:
        lines.append("    Nobody has tested what C-more does with such a tag in an import.")
    if conflict.second:
        lines.append(f"    C-more would add the tag {conflict.second} and use that one.")
    return lines


def _choices(conflicts: list[Conflict], folder: Path, unpushed: bool, editor: Editor) -> list[str]:
    """Return what the user can do about *conflicts*. Tags with the same choices share them."""
    from .live._add_screens import choice, choice_values

    groups: dict[tuple[str, ...], list[Conflict]] = {}
    for conflict in conflicts:
        texts = tuple(
            choice(f, conflict, folder, unpushed, below=True, editor=editor) for f in conflict.fixes
        )
        groups.setdefault(texts, []).append(conflict)
    lines = ["Choose what is right for each tag. Then run add-screens again."]
    for texts, group in groups.items():
        names = ", ".join(c.name for c in group)
        if len(group) > 1:
            names = f"each of {f'the {len(group)} tags' if len(groups) == 1 else names}"
        lines.append(f"For {names}:")
        for fix, text in zip(group[0].fixes, texts, strict=True):
            values = [choice_values(fix, c) for c in group]
            if len(set(values)) == 1:
                lines.append(f"  - {choice(fix, group[0], folder, unpushed, editor=editor)}")
            else:
                lines.append(f"  - {text}")
                lines += [f"      {c.name}: {v}" for c, v in zip(group, values, strict=True)]
    return lines


def _refuse_other_file(path: Path, folder: Path, base: Base) -> None:
    """Refuse the file *path* if the program of the workspace *folder* cannot import its screens."""
    from .live._editors import EDITORS

    editor, suffix = base.editor, path.suffix.lower()
    files = {each.suffix for each in EDITORS.values()} | {
        each.screens_suffix for each in EDITORS.values()
    }
    if suffix == editor.screens_suffix or suffix not in files:
        return
    project = f"{base.project}, the project of {folder}, is for {editor.product}"
    right = path.with_suffix(editor.screens_suffix)
    if suffix == ".cmpv":
        advice = (
            f"add-screens reads the {editor.screens_suffix} file that {editor.writer} wrote. Run pycmore add-screens "
            f"{right} {folder}."
        )
        if editor.suffix != suffix:
            advice = f"{project}, which cannot import a .cmpv file. {advice}"
    else:
        advice = (
            f"{project}, which cannot import the screens of {'an' if suffix == '.eap9' else 'a'} {suffix} file. In your "
            f"code, write them with {editor.writer}({right.name!r}, ...) for a panel of that program."
        )
        if suffix == ".mgp":
            advice += (
                f" If you have no code for them, run pycmore write-script {path} NEW.py. In the script, name the panel "
                "of your project, and write the file with write_ea9, which has no messages= and no alarms=."
            )
    raise Failure(EXIT_REFUSED, "file_kind", f"pycmore cannot check {path}. {advice}")


def _message_lines(
    conflicts: list[MessageConflict], source: str, folder: Path, editor: Editor
) -> list[str]:
    """Return the lines about the messages of the file *source* that would show another text."""
    lines = []
    for conflict in conflicts:
        lines.append(f"Message {conflict.number}: {conflict.reason}.")
        lines.append(f"    {source}: {conflict.yours.texts[0]!r}")
        if conflict.project is not None:
            lines.append(f"    the project: {conflict.project.texts[0]!r}")
        if conflict.edited is not None:
            lines.append(f"    messages.json, not pushed: {conflict.edited.texts[0]!r}")
    again = f"write the {editor.screens_suffix} file again"
    return [
        *lines,
        "Your screens would show the text of the project. Choose what is right for each message. Then run "
        "add-screens again.",
        f"  - Keep the project's text: use it in the messages of {editor.writer}, and {again}.",
        f"  - Change the project's text: in {folder / 'messages.json'}, give the message your text. Then run "
        f"pycmore push {folder}. If pycmore cannot read the message, change it in C-more, then pull.",
        "  - Keep both: give your message a number that the project does not have, in your code and in the PLC "
        f"program that sends it. Then {again}.",
    ]


def _import_steps(path: Path, editor: Editor) -> list[str]:
    """Return how the user imports the screens of *path* into a project that is open in *editor*."""
    if editor.suffix == path.suffix.lower():
        steps = [f"In {editor.product}, choose File > Import > Project Data and open {path}."]
    else:
        steps = [
            f"Run pycmore convert-screens {path}. It writes {path.with_suffix(editor.suffix)}.",
            f"In C-more, choose File > Import > Project Data and open that {editor.suffix} file.",
        ]
    return [
        *steps,
        "Tick Screen Data and Tag Name Database, and nothing else. Select all screens and press OK.",
    ]


def _numbered(steps: list[str]) -> list[str]:
    return [f"  {number}. {step}" for number, step in enumerate(steps, 1)]


def cmd_add_screens(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .ea9._source import SourceError, read_source
    from .live._add_screens import (
        check_messages,
        check_tags,
        choice,
        compare_sheets,
        fits_a_panel,
        panel_size,
        taken_screens,
    )
    from .live._jet import JetError
    from .live._project import Change, field_changes
    from .live._workspace import MESSAGES_FILE, TAGS_FILE, format_messages_json
    from .tags import project_csv

    path, folder = Path(args.file), Path(args.dir)
    system = env.get_system()
    base, records, read = _read_workspace(folder)
    _refuse_other_file(path, folder, base)
    try:
        source = read_source(path, env.open_database)
    except SourceError as err:
        raise Failure(EXIT_REFUSED, "source", str(err)) from err
    except JetError as err:
        raise Failure(
            EXIT_DATABASE, "database", f"pycmore could not read the tags of {path}: {err}"
        ) from err
    # This refuses a workspace that push would refuse.
    ready = _prepare(env, args)
    if ready.changed:
        raise _changed_since_pull(args, ready.changed)
    target, project = ready.target, ready.project
    editor = target.editor
    check = check_tags(source.tags, source.devices, project, records.tags, source.cells)
    messages = check_messages(source.messages, project, records.messages)
    sheets, sheet_notes = compare_sheets(source.sheets, target.folder, editor)
    notes = [*check.notes, *messages.notes, *sheet_notes]
    if source.alarms != 0:
        what = "has alarms that pycmore cannot read"
        if source.alarms:
            what = f"has {_number(source.alarms, 'alarm')}"
        notes.append(
            f"{path.name} {what}. The import leaves them out. Write them into the saved project with pycmore push "
            f"--alarms, or type them in {editor.product}, in Setup > Alarm Control Setup."
        )
    # What the user does before anything else.
    first = []
    numbers = [screen.number for screen in source.screens]
    if not editor.keeps_links and (taken := taken_screens(numbers, target.folder)):
        listed = ", ".join(map(str, taken))
        first = [
            f"The project seems to use these screen numbers of your file: {listed}. The import then gives your screens "
            "other numbers, and your buttons go to the old screens. Give your screens free numbers and write the "
            f"{editor.screens_suffix} file again, or delete the old screens. If you deleted them already, go on."
        ]
    unpushed = read != base.files
    right = max(screen.right for screen in source.screens)
    bottom = max(screen.bottom for screen in source.screens)
    if source.panel:
        right, bottom = source.panel
    panel = panel_size(system, target)
    now = _read_workspace(folder)[2]
    for name in (TAGS_FILE, MESSAGES_FILE):
        if now.get(name) != read.get(name):
            raise _file_changed(folder / name, "add-screens")
    too_large = panel is not None and (right > panel[0] or bottom > panel[1])

    changes = [Change("tags", tag.tag_name, "add", field_changes(None, tag)) for tag in check.add]
    changes += [
        Change("messages", str(each.number), "add", field_changes(None, each))
        for each in messages.add
    ]
    data: dict[str, Any] = {
        "target": _target_json(target),
        "screens": [{"number": s.number, "title": s.title} for s in source.screens],
        "area": {"width": right, "height": bottom},
        "panel": {"width": panel[0], "height": panel[1]} if panel else None,
        "counts": {
            kind: {
                "add": len(found.add),
                "waiting": len(found.waiting),
                "unchanged": found.unchanged,
                "conflicts": len(found.conflicts),
            }
            for kind, found in (("tags", check), ("messages", messages))
        },
        "changes": _changes_json(changes),
        "waiting": check.waiting,
        "waiting_messages": messages.waiting,
        "sheets": list(source.sheets),
        "sheet_conflicts": [{"sheet": name, "reason": why} for name, why in sheets.items()],
        "message_conflicts": [
            {
                "number": c.number,
                "reason": c.reason,
                "file": _message_or_none(c.yours),
                "project": _message_or_none(c.project),
                "workspace": _message_or_none(c.edited),
            }
            for c in messages.conflicts
        ],
        "notes": [*notes, *first],
        "conflicts": [
            {
                "code": c.code,
                "tag": c.name,
                "reason": c.reason,
                "fields": list(c.fields),
                "file": _tag_or_none(c.yours),
                "project": _tag_or_none(c.project),
                "workspace": _tag_or_none(c.edited),
                "uses": c.uses,
                "events": list(c.events),
                "second_name": c.second or None,
                "choices": [choice(fix, c, folder, unpushed, editor=editor) for fix in c.fixes],
            }
            for c in check.conflicts
        ],
        "written": False,
        "ready": False,
    }
    size = ""
    if source.panel and panel is None:
        size = (
            f"pycmore cannot tell the size of the project's panel. {path.name} is for a panel of {right} x {bottom} "
            f"pixels. Check the panel, because {editor.product} does not warn you if it is another one."
        )
    elif panel is None and right and bottom:
        size = (
            f"pycmore could not tell the size of the project's panel. Your screens need {right} x "
            f"{bottom} pixels. Check the panel, because C-more does not warn you if it is smaller."
        )
    elif too_large:
        size = (
            f"Your screens need {right} x {bottom} pixels, but the panel of {target.project} has "
            f"{panel[0]} x {panel[1]}. C-more imports them all the same, and a part of them is "
            "outside the panel."
        )
    elif (
        panel is not None
        and (right, bottom) != panel
        and fits_a_panel(right, bottom, editor.panel_sizes)
    ):
        size = (
            f"Your screens are for a panel of {right} x {bottom} pixels, but the panel of {target.project} "
            f"has {panel[0]} x {panel[1]}. C-more does not scale them, so a part of the panel stays empty."
        )
    conflicts = check.conflicts or messages.conflicts or sheets
    if conflicts or (too_large and not args.force):
        what = []
        details = []
        steps = first
        if check.conflicts:
            missing = sum(conflict.code == "missing" for conflict in check.conflicts)
            if number := len(check.conflicts) - missing:
                what.append(f"{_count(number, 'tags')} of {path.name} would go wrong in an import")
            if missing:
                what.append(f"pycmore cannot add {_count(missing, 'tags')} of {path.name}")
            for conflict in check.conflicts:
                details += _conflict_lines(conflict, path.name)
            details += _choices(check.conflicts, folder, unpushed, editor)
        if number := len(messages.conflicts):
            what.append(f"{_count(number, 'messages')} of {path.name} would show another text")
            details += _message_lines(messages.conflicts, path.name, folder, editor)
        if sheets:
            details += [f"{name}: {why}." for name, why in sheets.items()]
            if editor.renames_sheets:
                what.append(f"recipe sheets of {path.name} do not match those of the project")
                details.append(
                    "In your code, give your sheet the name as the project has it, or another name. Then write the "
                    f"{editor.screens_suffix} file and run add-screens again."
                )
            else:
                what.append(f"an import would leave out recipe sheets of {path.name}")
                details.append(
                    "C-more keeps the sheet of the project and shows no message. In your code, give your "
                    "sheet another name, or the values of the project. Or delete the sheet of the project "
                    "in C-more, in the Recipe Database. Then run add-screens again."
                )
        if too_large:
            what.append("the screens do not fit on the panel")
            details.append(size)
            if not args.force:
                details.append(
                    f"Write the {editor.screens_suffix} file for that panel. To import the screens as they are, run "
                    "add-screens with --force."
                )
        details += notes
        others = messages.conflicts or messages.add or messages.waiting or sheets or too_large
        if check.can_import and not others:
            details += [size] if size else []
            details.append(
                "Or import the screens without add-screens. The import adds these tags on the PLC that your file names:"
            )
            steps = _numbered([*first, "Save the project in C-more.", *_import_steps(path, editor)])
        details += steps
        message = " and ".join(what)
        if not message.startswith("pycmore"):
            message = f"{message[0].upper()}{message[1:]}"
        raise Failure(
            EXIT_REFUSED,
            "conflicts" if conflicts else "panel",
            f"{message}, so pycmore wrote nothing.",
            details,
            data,
        )

    # The checks above and the writer of the file checked the added records. The others stay as they are.
    texts = {}
    if check.add:
        texts[TAGS_FILE] = project_csv([*records.tags, *check.add])
    if messages.add:
        content = format_messages_json([*records.messages, *messages.add])
        texts[MESSAGES_FILE] = content.decode("utf-8")
    if texts and not args.dry_run:
        _write_files(folder, texts, read, "add-screens", data)
        data["written"] = True
    data["ready"] = not (check.add or check.waiting or messages.add or messages.waiting)

    lines = [
        f"tags: {len(check.add)} to add, {len(check.waiting)} in tags.csv and not pushed, "
        f"{check.unchanged} unchanged"
    ]
    if source.messages:
        lines.append(
            f"messages: {len(messages.add)} to add, {len(messages.waiting)} in messages.json and not pushed, "
            f"{messages.unchanged} unchanged"
        )
    lines += [
        *_change_lines(changes, editor),
        f"screens: {len(source.screens)} to import",
        *(f"  #{s.number} {s.title}" for s in source.screens),
        *(f"recipe sheet: {name}" for name in source.sheets),
        *notes,
    ]
    if size:
        lines.append(size)
    if data["written"]:
        lines.append(f"Wrote {' and '.join(str(folder / name) for name in texts)}.")
    elif texts:
        return data, [*lines, *first, "This was a dry run, so pycmore wrote nothing."]
    steps = [*first, "Save the project in C-more.", *_import_steps(path, editor)]
    if data["ready"]:
        when = "after you have checked the panel" if size and not panel else "now"
        what = "tag and every message" if source.messages else "tag"
        has = f"{target.project} has every {what} of {path.name}"
        lines.append(f"{has}. Next:" if first else f"{has}, so you can import {when}:")
    else:
        lines.append("Next:")
        steps.insert(len(first), f"Run pycmore push {folder}. Until then, do not import.")
    return data, [*lines, *_numbered(steps)]


def cmd_check_languages(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .ea9._source import SourceError, read_screens
    from .ea9.translations import MICRO, NOTES, language_report

    source, path = Path(args.eap9), Path(args.xls)
    if source.suffix.lower() in (".mgp",):
        raise Failure(EXIT_REFUSED, "micro", MICRO)
    try:
        report = language_report(read_screens(source), path)
    except SourceError as err:
        raise Failure(EXIT_REFUSED, "source", str(err)) from err
    except OSError as err:
        reason = err.strerror or err
        do = "Check the path."
        if isinstance(err, PermissionError) and path.is_file():
            do = "If it is open in Excel, close it there."
        raise Failure(
            EXIT_REFUSED, "texts", f"pycmore could not read {path}: {reason}. {do}"
        ) from err
    except ValueError as err:
        raise Failure(EXIT_REFUSED, "texts", str(err)) from err
    data = {
        "languages": list(report.languages),
        "texts": report.texts,
        "not_checked": {"messages": report.messages, "screens": dict(report.other_screens)},
        "problems": [asdict(problem) for problem in report.problems],
    }
    wrong = [str(problem) for problem in report.problems if problem.kind not in NOTES]
    lines = [str(problem) for problem in report.problems if problem.kind in NOTES]
    if report.messages:
        lines.append(f"Not checked: {_number(report.messages, 'row')} of messages and alarms.")
    if wrong:
        raise Failure(
            EXIT_REFUSED,
            "problems",
            f"{path.name} has {_number(len(wrong), 'problem')}. Correct {'it' if len(wrong) == 1 else 'them'} "
            "before you import the file into C-more.",
            wrong + lines,
            data,
        )
    if not report.texts:
        raise Failure(
            EXIT_REFUSED,
            "texts",
            f"{path.name} has no text of the screens in {source.name}. Check that both files are from the same "
            "project.",
            lines,
            data,
        )
    texts = f"{_number(report.texts, 'text')} of {source.name}"
    if report.languages:
        numbers = ", ".join(map(str, report.languages))
        first = f"Checked {texts}. All translations fit (language {numbers})."
        lines.append(
            "Export Language Edit in C-more just before you import the file. C-more can stop the import "
            "without that."
        )
    else:
        first = f"Checked {texts}. {path.name} has no translation yet."
    return data, [first, *lines]


def cmd_write_script(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .ea9._program import PROGRAMS
    from .ea9._script import made_script
    from .ea9.read import read_project

    source, target = Path(args.project), Path(args.python)
    if target.suffix.lower() != ".py":
        raise Failure(EXIT_REFUSED, "target", f"{target} does not end in .py.")
    exists = Failure(
        EXIT_REFUSED,
        "exists",
        f"{target} exists already, and it can have your changes. Pass another name, or --force to replace it.",
    )
    if target.exists() and not args.force:
        raise exists
    try:
        project = read_project(source)
        script = made_script(project, exact=args.exact, target=target)
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "source",
            f"pycmore could not read {source}: {err.strerror or err}. Check the path.",
        ) from err
    except (ValueError, RuntimeError) as err:
        raise Failure(EXIT_REFUSED, "source", str(err)) from err
    try:
        script.save_pictures()
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "target",
            f"pycmore could not write the pictures beside {target}: {err.strerror or err}.",
        ) from err
    try:
        # Mode x never replaces a file, also not one that somebody saved just now.
        with target.open("w" if args.force else "x", encoding="utf-8", newline="\n") as file:
            file.write(script.text)
    except FileExistsError as err:
        raise exists from err
    except OSError as err:
        raise Failure(
            EXIT_REFUSED, "target", f"pycmore could not write {target}: {err.strerror or err}."
        ) from err
    missing, problems = script.missing, script.problems
    if problems and not args.json:
        more = f" There are {len(problems) - 1} more reasons." if len(problems) > 1 else ""
        program = PROGRAMS[project.panel.micro]
        env.err.write(
            f"{program.writer} refuses this project, so {target} cannot write a new "
            f"{program.form.suffix} file yet. "
            f"{problems[0]}{more} The top of the script says what you can do.\n"
        )
    data = {
        "screens": len(project.screens),
        "missing": missing,
        "problems": list(problems),
        "path": str(target),
        "pictures": [str(path) for path in script.pictures],
    }
    lines = [f"Wrote {target} with {_number(len(project.screens), 'screen')} of {source.name}."]
    if script.pictures:
        lines.append(f"Saved {_number(len(script.pictures), 'picture')} beside it.")
    if missing:
        lines.append(
            f"{_number(missing, 'object')} of the project {'is' if missing == 1 else 'are'} missing. "
            'Search the script for "Missing:".'
        )
    lines.append("Read the comment at the top of the script. It says what is different.")
    # A script can go into any folder, also one above other projects. Claude Code reads the CLAUDE.md of
    # each folder above the current one. So only a workspace gets an AGENTS.md and a CLAUDE.md.
    base = _base(target.parent)
    editor = base.editor if base else None
    return data, lines + _write_guide(target.parent, editor, args, data, seeds=False)


def _number(count: int, name: str) -> str:
    """Return *count* with the singular or the plural of *name*, such as "1 row"."""
    return f"{count} {name}{'' if count == 1 else 's'}"


def cmd_convert_screens(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    # What `convert_ea9` is about to write, and the file at the target just before that.
    ready: list[tuple[Conversion, tuple[int, ...] | None]] = []
    try:
        return _convert_screens(env, args, ready)
    except KeyboardInterrupt as err:
        target = _convert_target(args)
        if ready:
            result, before = ready[0]
            if _file_id(target) not in (None, before):
                # The Ctrl+C came after the last step, so the file is complete.
                return _converted(args, target, result)
        errors = _earlier_errors(err)
        pictures = [str(p) for e in errors if (p := getattr(e, "picture", None))]
        details: list[str] = list(getattr(err, "__notes__", ()))
        for text in map(_conversion_text, errors):
            # `hidden_session` can have put the same error into a note already.
            if not any(text in detail for detail in details):
                details.append(text)
        raise Failure(
            EXIT_CMORE,
            "interrupted",
            f"You stopped pycmore convert-screens with Ctrl+C. It did not write {target}. Run it "
            "again to convert the file.",
            details,
            {"picture": pictures[0] if pictures else None},
        ) from err


def _convert_target(args: argparse.Namespace) -> Path:
    """Return the path of the `.cmpv` file, as the user gave it."""
    return Path(args.eap9).with_suffix(".cmpv") if args.out is None else Path(args.out)


def _file_id(path: Path) -> tuple[int, ...] | None:
    """Return numbers that change when another file replaces *path*, or None without a file."""
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_dev, found.st_ino, found.st_mtime_ns, found.st_size


def _earlier_errors(err: BaseException) -> list[RuntimeError]:
    """Return the errors that pycmore was handling when *err* came. One of them can name the pid
    of a C-more that still runs."""
    errors = []
    earlier = err.__context__
    while earlier is not None:
        if isinstance(earlier, RuntimeError):
            errors.append(earlier)
        earlier = earlier.__context__
    return errors


def _conversion_text(err: Exception) -> str:
    """Return the text of *err* with the options of the command, not the arguments of
    `convert_ea9`."""
    from .ea9.cmpv import ConversionError

    if isinstance(err, ConversionError) and err.code in CONVERT_ADVICE:
        return err.message(CONVERT_ADVICE[err.code])
    return str(err)


def _convert_screens(
    env: Env,
    args: argparse.Namespace,
    ready: list[tuple[Conversion, tuple[int, ...] | None]],
) -> tuple[dict[str, Any], list[str]]:
    """Run `convert-screens`. Put the result into *ready* just before the `.cmpv` is written."""
    source = Path(args.eap9)
    if source.suffix.lower() != ".eap9":
        # The path of the result comes from this name. Without this check, a wrong first
        # argument could name the user's own .cmpv file as the target.
        raise Failure(
            EXIT_REFUSED,
            "source",
            f"{args.eap9!r} is not the name of an .eap9 file. Pass the .eap9 file that "
            "pycmore wrote.",
            data={"picture": None},
        )
    target = _convert_target(args)
    from .ea9.cmpv import ConversionError, convert_ea9

    try:
        result = (env.convert or convert_ea9)(
            source,
            target,
            overwrite=args.force,
            exe=args.exe,
            timeout=args.timeout,
            before_write=lambda result: ready.append((result, _file_id(target))),
        )
    except ConversionError as err:
        raise Failure(
            EXIT_REFUSED if err.code in CONVERT_REFUSED else EXIT_CMORE,
            err.code,
            _conversion_text(err),
            data={"picture": str(err.picture) if err.picture else None},
        ) from err
    except Exception as err:
        raise Failure(
            EXIT_CMORE,
            "failed",
            f"The conversion failed ({type(err).__name__}: {err}). pycmore did not write "
            f"{target}. Check the paths, then try again.",
            getattr(err, "__notes__", ()),
            {"picture": None},
        ) from err
    return _converted(args, target, result)


def _converted(
    args: argparse.Namespace, target: Path, result: Conversion
) -> tuple[dict[str, Any], list[str]]:
    """Return the output for a conversion that is done."""
    data = {
        "path": str(result.path),
        "screens": list(result.screens),
        "version": result.version,
        "seconds": result.seconds,
    }
    return data, [
        f"Converted {args.eap9} with C-more {result.version}.",
        f"screens: {', '.join(map(str, result.screens))}",
        f"Wrote {target}.",
        "To import the screens into your project:",
        "  1. Open your project in C-more 9.03.",
        "  2. Choose File > Import > Project Data.",
        f"  3. Import {target.name} with Tag Name Database ticked. Without the tick, C-more makes "
        "internal tags without an address instead.",
        "If your project has a tag with the same name but another address, C-more adds a second "
        "tag, such as Pump1_Cmd(1). The imported screens use the second one. pycmore add-screens "
        "finds such tags before the import.",
        "If the number of a screen is taken, C-more gives the screen another free number. It also "
        "changes the buttons that go to that screen.",
        "The screens and tags that your project has already stay as they are.",
    ]


# ---------------------------------------------------------------------------- main


def _seconds(text: str) -> float:
    """Return the number of seconds in *text*, an argument of the command line."""
    try:
        seconds = float(text)
    except ValueError:
        seconds = 0.0
    if not 0 < seconds < math.inf:
        raise argparse.ArgumentTypeError(f"{text!r} is not a number of seconds above 0")
    return seconds


def _common_options(**kwargs: Any) -> _Parser:
    common = _Parser(add_help=False, **kwargs)
    common.add_argument("--json", action="store_true", help="print one JSON object")
    common.add_argument(
        "--hwnd", type=lambda s: int(s, 0), help="the handle of C-more's main window"
    )
    common.add_argument(
        "--pid", type=int, help="the process id of C-more (EA-PGM.exe or EA1-PGM.exe)"
    )
    return common


class _Parser(argparse.ArgumentParser):
    """A parser that finds an optional name also after an option, as in `add-screens FILE --dry-run DIR`."""

    if sys.version_info < (3, 12, 7) or sys.version_info[:3] == (3, 13, 0):

        def _match_arguments_partial(self, actions: Any, arg_strings_pattern: str) -> list[int]:
            """Return how many arguments each of the next names gets.

            In these versions of Python, argparse gives an optional name its default at the first option and then
            refuses the name that follows. So leave out the names without an argument while there are options to come.
            """
            counts = super()._match_arguments_partial(actions, arg_strings_pattern)
            while "O" in arg_strings_pattern and counts and counts[-1] == 0:
                counts.pop()
            return counts


class _Exact(argparse.Action):
    """Store the screens of ``--exact``, or True without one."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: Any,
        option_string: str | None = None,
    ) -> None:
        if values and not (namespace.project and namespace.python):
            # The option has taken the names of the files.
            parser.error(
                "Put --exact after the two files, such as: pycmore write-script old.mgp new.py --exact Main 5"
            )
        setattr(namespace, self.dest, values or True)


def _alarms_option(parser: argparse.ArgumentParser, text: str) -> None:
    parser.add_argument(
        "--alarms",
        nargs="?",
        const="",
        metavar="FILE",
        help=f"{text} (default: the FILE of the last pull --alarms)",
    )


_WORKSPACE_HELP = "the folder of the workspace (default: the current folder)"


def _parser() -> argparse.ArgumentParser:
    # argparse copies a command's defaults over the options given before the command.
    # The commands' copies of these options have no defaults, so `pycmore --pid 5 push DIR`
    # keeps its pid.
    common = _common_options(argument_default=argparse.SUPPRESS)
    parser = _Parser(
        prog="pycmore",
        description="Read, and change, the C-more project that is open on this computer.",
        parents=[_common_options()],
    )
    parser.add_argument("--version", action="version", version=f"pycmore {version('pycmore')}")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", parents=[common], help="show which C-more and project")
    p = commands.add_parser("list", parents=[common], help="list tags, messages or events")
    p.add_argument("kind", choices=list(KIND_NAMES))
    p = commands.add_parser("get", parents=[common], help="show one tag, message or event")
    p.add_argument("kind", choices=list(KIND_NAMES.values()))
    p.add_argument("key", help="a tag name, or a message or event number")
    p = commands.add_parser("screenshot", parents=[common], help="save screens as PNG files")
    p.add_argument("out", nargs="?", help="the PNG file to write")
    p.add_argument(
        "--screen", type=int, metavar="N", help="save screen N, not the one that C-more shows"
    )
    p.add_argument("--all", metavar="DIR", help="save every screen of the project to DIR")
    p.add_argument(
        "--full", action="store_true", help="save the whole canvas, with the grey around the screen"
    )
    p = commands.add_parser("pull", parents=[common], help="write the project to a workspace")
    p.add_argument(
        "dir",
        nargs="?",
        help="the folder of the workspace (default: the current folder, if it is a workspace)",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="replace files that hold edits, which restore can put back, or that are from another project",
    )
    p.add_argument(
        "--no-agents",
        action="store_true",
        help="do not write AGENTS.pycmore.md and cmore-cheatsheet.md for AI agents, or change AGENTS.md and CLAUDE.md",
    )
    _alarms_option(
        p,
        "write the alarms of FILE, a saved .mgp file of C-more Micro, to the workspace, and nothing else",
    )
    p = commands.add_parser(
        "restore",
        parents=[common],
        help="put back workspace files that pull or restore replaced, not the project",
    )
    p.add_argument("dir")
    p.add_argument(
        "time",
        nargs="?",
        help="the name of a backup, or list to show the names (default: the newest backup)",
    )
    p = commands.add_parser("diff", parents=[common], help="show what push would change")
    p.add_argument("dir", nargs="?", default=".", help=_WORKSPACE_HELP)
    _alarms_option(
        p, "compare the alarms with the saved .mgp file of C-more Micro. Save the project first"
    )
    p = commands.add_parser("push", parents=[common], help="write the workspace to the project")
    p.add_argument("dir", nargs="?", default=".", help=_WORKSPACE_HELP)
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="check the push and show the changes, but write nothing",
    )
    p.add_argument(
        "--backup-dir", help="folder for the backup of EA_.mdb (default: DIR/.pycmore/backups)"
    )
    _alarms_option(
        p,
        "copy the saved .mgp file of C-more Micro, then write the alarms into it. Close C-more Micro first",
    )
    p = commands.add_parser(
        "undo",
        parents=[common],
        help="take the last push back out of the project, not out of the workspace files",
    )
    p.add_argument("dir", nargs="?", default=".", help=_WORKSPACE_HELP)
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="check the undo and show the changes, but write nothing",
    )
    p.add_argument(
        "--backup-dir", help="folder for the backup of EA_.mdb (default: DIR/.pycmore/backups)"
    )
    p = commands.add_parser(
        "add-nicknames",
        parents=[common],
        help="add the tags of a CLICK nickname CSV to a workspace",
    )
    p.add_argument("csv", help="the nickname CSV that CLICK, ClickNick or pyclickplc wrote")
    p.add_argument("dir")
    p.add_argument("--device", metavar="NAME", help="the CLICK device that the nicknames belong to")
    p.add_argument("--dry-run", action="store_true", help="show the changes and write nothing")
    p = commands.add_parser(
        "add-screens",
        parents=[common],
        help="check the tags of an .eap9 or .mgp file before you import its screens",
    )
    p.add_argument(
        "file",
        metavar="FILE",
        help="the .eap9 file that pycmore wrote, or the .mgp file for a project in C-more Micro",
    )
    p.add_argument("dir", nargs="?", default=".", help=_WORKSPACE_HELP)
    p.add_argument(
        "--force", action="store_true", help="go on if the screens do not fit on the panel"
    )
    p.add_argument("--dry-run", action="store_true", help="check the file and write nothing")
    p = commands.add_parser(
        "check-languages",
        parents=[common],
        help="check the translations in a Language Edit file before you import it",
    )
    p.add_argument("eap9", metavar="EAP9", help="the .eap9 file that pycmore wrote")
    p.add_argument("xls", metavar="XLS", help="the .xls file that C-more exported")
    p = commands.add_parser(
        "write-script",
        parents=[common],
        help="write a Python script that makes the screens of an EA9 or C-more Micro project",
    )
    p.add_argument("project", metavar="OLD", help="the .eap9 or .mgp file of the old project")
    p.add_argument("python", metavar="NEW.py", help="the .py file to write")
    p.add_argument(
        "--exact",
        action=_Exact,
        nargs="*",
        default=False,
        metavar="SCREEN",
        help="keep the old places, sizes, colors, fonts and frames, on all screens or only on each SCREEN, a "
        "title or an old number (default: rows, columns and the standard theme of pycmore)",
    )
    p.add_argument("--force", action="store_true", help="replace the .py file if it exists")
    p.add_argument(
        "--no-agents",
        action="store_true",
        help="do not write AGENTS.pycmore.md and cmore-cheatsheet.md for AI agents, or change AGENTS.md and CLAUDE.md",
    )
    p = commands.add_parser(
        "convert-screens",
        parents=[common],
        help="convert an .eap9 file to a .cmpv file, which C-more can import",
    )
    p.add_argument("eap9", metavar="EAP9", help="the .eap9 file that pycmore wrote")
    p.add_argument(
        "out", metavar="OUT", nargs="?", help="the .cmpv file to write (default: next to EAP9)"
    )
    p.add_argument("--force", action="store_true", help="replace the .cmpv file if it exists")
    p.add_argument(
        "--exe",
        metavar="PATH",
        help="the EA-PGM.exe of C-more 9.03, if pycmore does not find it",
    )
    p.add_argument(
        "--timeout",
        type=_seconds,
        default=300.0,
        metavar="SECONDS",
        help="the longest that one step in C-more may take (default: 300)",
    )
    return parser


COMMANDS = {
    "status": cmd_status,
    "list": cmd_list,
    "get": cmd_get,
    "screenshot": cmd_screenshot,
    "pull": cmd_pull,
    "restore": cmd_restore,
    "diff": cmd_diff,
    "push": cmd_push,
    "undo": cmd_undo,
    "add-nicknames": cmd_add_nicknames,
    "add-screens": cmd_add_screens,
    "check-languages": cmd_check_languages,
    "write-script": cmd_write_script,
    "convert-screens": cmd_convert_screens,
}


def main(argv: Sequence[str] | None = None, env: Env | None = None) -> int:
    """Run the `pycmore` command with *argv* and return its exit code."""
    env = env or Env()
    parser = _parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return EXIT_OK if exit_.code == 0 else EXIT_USAGE
    try:
        data, lines = COMMANDS[args.command](env, args)
        code = EXIT_OK
        result = {"ok": True, "command": args.command, **data}
    except Failure as failure:
        code = failure.exit_code
        result = {
            "ok": False,
            "command": args.command,
            "error": {"code": failure.code, "message": failure.message, "details": failure.details},
            **failure.data,
        }
        lines = [*failure.first, failure.message, *(f"  {d}" for d in failure.details)]
        if code == EXIT_PARTIAL:  # A success has them in its own text.
            lines += failure.data.get("warnings", [])
    if args.command in ("push", "undo"):
        # A refusal before the write sets no value.
        result.setdefault("written", False)
    result["exit_code"] = code
    if args.json:
        env.out.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    else:
        env.out.write("\n".join(lines) + "\n")
    return code


def run() -> None:
    """Run `pycmore` from the command line and exit with its code."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    sys.exit(main())


if __name__ == "__main__":
    run()
