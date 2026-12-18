"""The `pycmore` command: read, and change, the C-more project that is open on this computer.

Run `pycmore --help` for the commands. Every command takes `--json`, which prints one JSON
object instead of text. The exit codes are:

- 0: The command did what it says.
- 1: pycmore refused the input or the request, and wrote nothing to the project.
- 2: The command line is not valid.
- 3: pycmore found no single EA-PGM 9.03 with a project open, C-more is busy, or `screenshot`
  could not show a screen or could not put C-more back as it was. `screenshot` also exits with
  3 if you stop it with Ctrl+C.
- 4: pycmore wrote to the project, or cannot tell whether it did, and a step failed. The
  output says which step, and names the backup.
- 5: pycmore could not read the database, or the database refused the write and rolled it
  back. pycmore wrote nothing to the project.
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

if TYPE_CHECKING:
    from .live._cmore import Shot, StepTimes, Target
    from .live._jet import JetDatabase
    from .live._project import Change, Plan, Project
    from .live._screens import ScreenTimes
    from .live._win32 import System

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2
EXIT_CMORE = 3
EXIT_PARTIAL = 4
EXIT_DATABASE = 5

KIND_NAMES = {"tags": "tag", "messages": "message", "events": "event"}
SAVE_REMINDER = "Save the project in C-more to keep the changes."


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


@dataclass
class Env:
    """What the commands use to reach Windows and the database. Tests pass fakes."""

    system: Callable[[], System] | None = None
    database: Callable[[Path], JetDatabase] | None = None
    out: TextIO = field(default_factory=lambda: sys.stdout)
    now: Callable[[], datetime] = datetime.now
    step_times: StepTimes | None = None
    screen_times: ScreenTimes | None = None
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
    from .live._cmore import TargetError, select_target

    try:
        return select_target(
            env.get_system(), hwnd=args.hwnd, pid=args.pid, need_project=need_project
        )
    except TargetError as err:
        raise Failure(EXIT_CMORE, "no_target", str(err), err.found) from err


def _target_json(target: Target) -> dict[str, Any]:
    from .live._cmore import version_text

    return {
        "pid": target.pid,
        "hwnd": target.main.hwnd,
        "version": version_text(target.version),
        "project": target.project,
        "screen": target.screen,
        "folder": str(target.folder),
    }


def _require_idle(env: Env, target: Target) -> None:
    from .live._cmore import busy_reasons

    reasons = busy_reasons(env.get_system(), target)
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
        return read_project(env.open_database(target.database))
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
            "kind": KIND_NAMES[c.kind],
            "key": c.key,
            "action": c.action,
            "fields": [{"field": f, "old": old, "new": new} for f, old, new in c.fields],
            "notes": list(c.notes),
        }
        for c in changes
    ]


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


def _change_lines(changes: Sequence[Change]) -> list[str]:
    from .live._project import listed_fields

    lines = []
    for change in changes:
        mark = "+" if change.action == "add" else "~"
        lines.append(f"  {mark} {KIND_NAMES[change.kind]} {change.key}")
        for name, old, new in listed_fields(change):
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
    lines += _change_lines(plan.changes)
    for kind, keys in plan.not_deleted.items():
        if keys:
            lines.append(
                f"  not deleted (v1): {len(keys)} {kind} in C-more are not in the workspace: "
                + ", ".join(keys)
            )
    return lines


def _written_text(target: Target, project: Project, plan: Plan) -> list[str]:
    """Return what a push wrote: the number of records of each kind, and the disabled events
    that it enabled. *project* is the project as it was before the write."""
    parts = []
    for kind, count in _counts(plan).items():
        for action, verb in (("add", "added"), ("update", "updated")):
            if number := count[action]:
                noun = KIND_NAMES[kind] if number == 1 else kind
                parts.append(f"{number} {noun} {verb}")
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
    targets, hidden = find_targets(system)
    found = [_target_json(t) for t in targets]
    target = _target(env, args, need_project=False)
    busy = busy_reasons(system, target) if target.project else []
    data = {"target": _target_json(target), "found": found, "hidden": hidden, "busy": busy}
    lines = [
        f"EA-PGM {_target_json(target)['version']}, pid {target.pid}, window {target.main.hwnd:#x}",
        f"project: {target.project or 'none open'}",
    ]
    if target.project:
        lines += [f"screen: {target.screen}", f"working folder: {target.folder}"]
        lines += ["busy:"] + [f"  {r}" for r in busy] if busy else ["idle: pycmore may push."]
    return data, lines


def cmd_list(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    target = _target(env, args)
    project = _read(env, target)
    records = _records(project, args.kind)
    data = {
        "kind": args.kind,
        args.kind: [_record_json(args.kind, r) for r in records.values()],
        "not_shown": project.skipped[args.kind],
    }
    lines = []
    for key, record in records.items():
        if args.kind == "tags":
            where = record.address or record.device_name
            lines.append(f"{key}\t{record.data_type}\t{where}")
        elif args.kind == "messages":
            lines.append(f"{key}\t{record.texts[0]}")
        else:
            trigger = record.trigger
            lines.append(f"{key}\t{record.name}\t{trigger.tag_name} {trigger.state}")
    for key, reason in project.skipped[args.kind].items():
        lines.append(f"not shown: {KIND_NAMES[args.kind]} {key}, because {reason}")
    lines.append(f"{len(records)} {args.kind}")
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
    return data, [*lines, f"{len(every)} screens"]


def cmd_pull(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._workspace import edited_files, pull

    folder = Path(args.dir)
    edited = edited_files(folder) if folder.exists() else []
    if edited and not args.force:
        raise Failure(
            EXIT_REFUSED,
            "edited",
            f"{folder} holds edits that pycmore has not pushed: {', '.join(edited)}. Push "
            "them, or run pull with --force to discard them.",
        )
    target = _target(env, args)
    project = _read(env, target)
    try:
        files = pull(folder, target.project or "", project)
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "file",
            f"pycmore could not write the workspace {folder}: {err}. Check that the folder "
            "can be written, then pull again.",
        ) from err
    data = {
        "target": _target_json(target),
        "files": files,
        "counts": {k: len(_records(project, k)) for k in KIND_NAMES},
        "not_pulled": project.skipped,
    }
    lines = [f"Pulled {target.project} into {folder}:"]
    lines += [f"  {len(_records(project, k))} {k}" for k in KIND_NAMES]
    for kind, skipped in project.skipped.items():
        for key, reason in skipped.items():
            lines.append(f"  not pulled: {KIND_NAMES[kind]} {key}, because {reason}")
    return data, lines


def _prepare(
    env: Env, args: argparse.Namespace, *, idle: bool = False
) -> tuple[Target, Project, Plan, list[str]]:
    """Read the workspace and the project, and plan the write. Return the kinds that changed
    in the project since the pull, too. With *idle*, refuse if C-more is busy before the
    read, so that the plan rests on rows that no open dialog of C-more is changing."""
    from .live._project import PlanError, plan
    from .live._workspace import WorkspaceError, changed_kinds, read_base, read_workspace

    folder = Path(args.dir)
    try:
        base = read_base(folder)
        records = read_workspace(folder)
    except WorkspaceError as err:
        raise Failure(
            EXIT_REFUSED, "workspace", "The workspace is not valid.", err.problems
        ) from err
    target = _target(env, args)
    if target.project != base.project:
        raise Failure(
            EXIT_REFUSED,
            "other_project",
            f"{folder} was pulled from {base.project}, but C-more has {target.project} open. "
            "Pull this project into another folder.",
        )
    if idle:
        _require_idle(env, target)
    project = _read(env, target)
    try:
        result = plan(project, records.tags, records.messages, records.events)
    except PlanError as err:
        raise Failure(
            EXIT_REFUSED,
            "invalid",
            "The workspace holds records that pycmore cannot write, so pycmore wrote nothing. "
            "Fix the records below.",
            err.problems,
        ) from err
    return target, project, result, changed_kinds(base, project)


def cmd_diff(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    target, _, result, changed = _prepare(env, args)
    data = {
        "target": _target_json(target),
        "counts": _counts(result),
        "changes": _changes_json(result.changes),
        "not_deleted": result.not_deleted,
        "changed_in_cmore": changed,
    }
    lines = _plan_text(result)
    if changed:
        lines.append(
            f"C-more's {', '.join(changed)} changed since the pull, so push will refuse. Run "
            f"pycmore pull {args.dir} --force to start again from the project."
        )
    return data, lines


def _backup(env: Env, target: Target, workspace: Path, backup_dir: str | None) -> Path:
    """Copy `EA_.mdb` to *backup_dir*, or to the workspace's `.pycmore/backups`, and return
    the copy's path.

    The backup does not go beside `EA_.mdb`. That folder belongs to C-more, and no run has
    checked which of its files C-more's Save Project packs into the project.
    """
    stamp = env.now().strftime("%Y%m%d-%H%M%S")
    folder = Path(backup_dir) if backup_dir else workspace / ".pycmore" / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(target.project or "project").stem
    path = folder / f"{stem}-EA_-{stamp}.mdb"
    if path.exists():
        raise Failure(EXIT_REFUSED, "backup_exists", f"The backup {path} exists already.")
    shutil.copy2(target.database, path)
    return path


def cmd_push(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._jet import JetError

    if args.dry_run:
        return cmd_diff(env, args)
    target, project, result, changed = _prepare(env, args, idle=True)
    if changed:
        raise _changed_since_pull(args, changed)
    data: dict[str, Any] = {
        "target": _target_json(target),
        "counts": _counts(result),
        "changes": _changes_json(result.changes),
        "not_deleted": result.not_deleted,
        "written": False,
    }
    if not result.changes:
        return data, ["Nothing to push: the project holds every record of the workspace."]
    try:
        backup = _backup(env, target, Path(args.dir), args.backup_dir)
    except OSError as err:
        raise Failure(
            EXIT_REFUSED,
            "backup",
            f"pycmore could not back up {target.database}: {err}. It wrote nothing. Check "
            "the backup folder, then push again.",
            data=data,
        ) from err
    data["backup"] = str(backup)
    # C-more may have opened a dialog during the read and the backup.
    _require_idle(env, target)
    database = env.open_database(target.database)
    try:
        # The guards run the queries of the read in the write's transaction. The write
        # rolls back if any rows changed since the read.
        database.write(result.statements, project.guards)
    except JetError as err:
        if err.code == "guard":
            raise _changed_since_pull(args, [], data) from err
        if err.nothing_written:
            raise Failure(
                EXIT_DATABASE,
                "write_failed",
                f"The database refused the write and rolled it back, so pycmore wrote "
                f"nothing: {err}",
                data=data,
            ) from err
        data["written"] = None
        raise Failure(
            EXIT_PARTIAL,
            "write_unknown",
            f"pycmore cannot tell whether the write reached the database: {err} Run pycmore "
            f"diff {args.dir} to see what the project holds. The backup of EA_.mdb from "
            f"before the write is {backup}.",
            data=data,
        ) from err
    data["written"] = True
    try:
        lines = _written_text(target, project, result)
        lines += _after_write(env, args, target, result, data, backup)
    except Failure as failure:
        if failure.exit_code == EXIT_PARTIAL:
            raise
        raise Failure(
            EXIT_PARTIAL,
            failure.code,
            f"pycmore wrote the records, but a later step failed: {failure.message} The "
            f"backup of EA_.mdb from before the write is {backup}.",
            failure.details,
            data,
        ) from failure
    except Exception as err:
        raise Failure(
            EXIT_PARTIAL,
            "after_write",
            f"pycmore wrote the records, but a later step failed: {type(err).__name__}: "
            f"{err}. The backup of EA_.mdb from before the write is {backup}.",
            data=data,
        ) from err
    return data, lines


def _changed_since_pull(
    args: argparse.Namespace, changed: list[str], data: dict[str, Any] | None = None
) -> Failure:
    what = f"C-more's {', '.join(changed)}" if changed else "The project"
    return Failure(
        EXIT_REFUSED,
        "changed_since_pull",
        f"{what} changed since the pull, so pycmore wrote nothing. Run pycmore pull "
        f"{args.dir} --force to start again from the project, then make the edits again.",
        data={**(data or {}), "changed_in_cmore": changed},
    )


def _after_write(
    env: Env,
    args: argparse.Namespace,
    target: Target,
    result: Plan,
    data: dict[str, Any],
    backup: Path,
) -> list[str]:
    """Check the write, refresh the snapshot and make C-more see the change.

    Any error here comes after a committed write. `cmd_push` turns it into exit 4.
    """
    from .live._cmore import StepError, mark_changed
    from .live._project import read_back
    from .live._workspace import file_hashes, write_base

    after = _read(env, target)
    problems = read_back(after, result)
    if problems:
        raise Failure(
            EXIT_PARTIAL,
            "read_back",
            f"pycmore wrote the records, but the database does not hold all of them. The "
            f"backup of EA_.mdb from before the write is {backup}.",
            problems,
            data,
        )
    # The snapshot follows the write, so that a failed step below does not make the next
    # push refuse.
    write_base(Path(args.dir), target.project or "", after, file_hashes(Path(args.dir)))
    try:
        step = mark_changed(env.get_system(), target, env.step_times)
    except StepError as err:
        raise Failure(
            EXIT_PARTIAL,
            "tag_name_database",
            f"pycmore wrote the records, but {err} C-more will not ask to save the project "
            "until you open the Tag Name Database and close it with OK.",
            err.windows,
            data,
        ) from err
    data["tag_name_database"] = {"dialog": step.dialog, "seconds": step.seconds}
    final = _read(env, target)
    write_base(Path(args.dir), target.project or "", final, file_hashes(Path(args.dir)))
    data["reminder"] = SAVE_REMINDER
    return [
        f"Backup of EA_.mdb: {backup}",
        "C-more's Tag Name Database opened and closed with OK.",
        SAVE_REMINDER,
    ]


def cmd_add_nicknames(env: Env, args: argparse.Namespace) -> tuple[dict[str, Any], list[str]]:
    from .live._nicknames import NicknamesError, merge, read_nicknames
    from .live._workspace import TAGS_FILE, WorkspaceError, read_base, read_workspace
    from .tags import write_tags_csv

    folder = Path(args.dir)
    try:
        base = read_base(folder)
        records = read_workspace(folder)
    except WorkspaceError as err:
        raise Failure(
            EXIT_REFUSED, "workspace", "The workspace is not valid.", err.problems
        ) from err
    try:
        result = merge(records, base, read_nicknames(Path(args.csv)), args.device)
    except NicknamesError as err:
        raise Failure(EXIT_REFUSED, err.code, str(err), err.details) from err
    path = folder / TAGS_FILE
    written = bool(result.changes) and not args.dry_run
    if written:
        try:
            # `merge` checked the limits of each tag that it changed. The other tags stay as
            # they are, and `push` checks them if they differ from the project.
            write_tags_csv(path, result.tags, check_limits=False)
        except (OSError, ValueError) as err:
            raise Failure(EXIT_REFUSED, "file", f"pycmore could not write {path}: {err}") from err
    counts = {
        "add": sum(c.action == "add" for c in result.changes),
        "update": sum(c.action == "update" for c in result.changes),
        "unchanged": result.unchanged,
        "skipped": len(result.skipped),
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
    lines += _change_lines(result.changes)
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


# ---------------------------------------------------------------------------- main


def _common_options(**kwargs: Any) -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, **kwargs)
    common.add_argument("--json", action="store_true", help="print one JSON object")
    common.add_argument("--hwnd", type=lambda s: int(s, 0), help="EA-PGM's main window")
    common.add_argument("--pid", type=int, help="EA-PGM's process id")
    return common


def _parser() -> argparse.ArgumentParser:
    # argparse copies a command's defaults over the options given before the command.
    # The commands' copies of these options have no defaults, so `pycmore --pid 5 push DIR`
    # keeps its pid.
    common = _common_options(argument_default=argparse.SUPPRESS)
    parser = argparse.ArgumentParser(
        prog="pycmore",
        description="Read, and change, the C-more project that is open on this computer.",
        parents=[_common_options()],
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", parents=[common], help="show which EA-PGM and project")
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
    p.add_argument("dir")
    p.add_argument("--force", action="store_true", help="discard edits in the workspace")
    p = commands.add_parser("diff", parents=[common], help="show what push would change")
    p.add_argument("dir")
    p = commands.add_parser("push", parents=[common], help="write the workspace to the project")
    p.add_argument("dir")
    p.add_argument("--dry-run", action="store_true", help="show the changes, as diff does")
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
    return parser


COMMANDS = {
    "status": cmd_status,
    "list": cmd_list,
    "get": cmd_get,
    "screenshot": cmd_screenshot,
    "pull": cmd_pull,
    "diff": cmd_diff,
    "push": cmd_push,
    "add-nicknames": cmd_add_nicknames,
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
        lines = [failure.message] + [f"  {d}" for d in failure.details]
    result["exit_code"] = code
    if args.json:
        env.out.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    else:
        env.out.write("\n".join(lines) + "\n")
    return code


def run() -> None:
    """Run `pycmore` from the command line and exit with its code."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())


if __name__ == "__main__":
    run()
