"""Keep backups of the files of a workspace, and put them back.

`pull` and `restore` replace `tags.csv`, `messages.json` and `events.json`. Before they destroy
a record that only those files hold, they copy the files to `.pycmore/edits/<time>`. The name is
the UTC time of the copy. The SHA-256 of each file identifies a backup, so pycmore keeps one
backup of the same files. The backups of `EA_.mdb` that `push` makes are in another folder.

`pull --alarms` replaces `alarms.json` in the same way. A backup has either that file or the other three.

A message without a `text_size` has another size in C-more Micro than in the other programs. Only the
workspace's snapshot names the program. If pycmore cannot read the snapshot, a record counts as held
elsewhere only if that is true in every program.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ._editors import EDITORS, Editor
from ._project import KINDS, Project, as_stored
from ._workspace import (
    ALARMS_FILE,
    FILES,
    WorkspaceError,
    file_hashes,
    read_base,
    read_file,
    replace_files,
)

if TYPE_CHECKING:
    from ..ea9._micro_alarms import MicroAlarm

EDITS_FOLDER = Path(".pycmore") / "edits"
#: pycmore deletes the oldest backups above this number. Those of `alarms.json` count apart from the others.
KEPT_BACKUPS = 20

_FILES = {**FILES, "alarms": ALARMS_FILE}
#: The records of each kind by their keys.
Held = dict[str, dict[Any, Any]]

_TIME_FORMAT = "%Y%m%dT%H%M%SZ"
_NAME = re.compile(r"([0-9]{8}T[0-9]{6}Z)(?:-([0-9]+))?")
_PRUNING = ".pruning-"


class NoBackupError(ValueError):
    """Raised when a workspace does not hold the backup that the user asked for."""


class RestoreError(OSError):
    """Raised when pycmore cannot put back the backup *chosen*. *kept* is the backup that it made
    of the workspace files before that, or None."""

    def __init__(self, message: str, chosen: Backup, kept: Backup | None) -> None:
        super().__init__(message)
        self.chosen = chosen
        self.kept = kept


@dataclass(frozen=True)
class Backup:
    """A copy of the workspace files. `records` holds, for each kind, the keys of the records
    that were only in the workspace. `unreadable` lists the files that pycmore could not read
    as records. Both are empty in the list that `backups` returns."""

    folder: Path
    records: dict[str, list[str]] = field(default_factory=dict)
    unreadable: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.folder.name

    @property
    def time(self) -> datetime:
        """The local time of the backup."""
        return _local_time(_order(self.name)[0])

    @property
    def files(self) -> list[str]:
        """The names of the workspace files in the backup."""
        return [name for name in _FILES.values() if (self.folder / name).is_file()]


@dataclass(frozen=True)
class Restored:
    """What `restore` did. `kept` is the backup that it made of the files that it replaced."""

    backup: Backup
    files: list[str]
    kept: Backup | None


def _local_time(stamp: str) -> datetime:
    return datetime.strptime(stamp, _TIME_FORMAT).replace(tzinfo=UTC).astimezone()


def _is_name(name: str) -> bool:
    """Return whether *name* is a name that pycmore gives to a backup. Its time must exist."""
    match = _NAME.fullmatch(name)
    if not match:
        return False
    try:
        _local_time(match[1])
    except (OSError, OverflowError, ValueError):
        return False
    return True


def _order(name: str) -> tuple[str, int]:
    """Return the time and the number in the *name* of a backup. Backups sort by it."""
    match = _NAME.fullmatch(name)
    assert match, name
    return match[1], int(match[2] or 1)


def backups(folder: Path) -> list[Backup]:
    """Return the backups of the workspace *folder*, the newest first."""
    root = folder / EDITS_FOLDER
    if not root.is_dir():
        return []
    found = [p for p in root.iterdir() if _is_name(p.name) and p.is_dir()]
    return [Backup(p) for p in sorted(found, key=lambda p: _order(p.name), reverse=True)]


def _new_name(kept: list[Backup], now: datetime) -> str:
    """Return a name for a backup taken at *now* that sorts after the backups *kept*."""
    stamp = now.astimezone(UTC).strftime(_TIME_FORMAT)
    if kept:
        newest, number = _order(kept[0].name)
        if newest >= stamp:  # The same second, or somebody set the clock back.
            return f"{newest}-{number + 1}"
    return stamp


def _back_up(folder: Path, now: datetime, kinds: Iterable[str]) -> Path:
    """Copy the files of *kinds* in *folder* to a backup that is the newest, and return it.

    If a backup holds the same files, rename it instead, so that it is the newest.
    """
    root = folder / EDITS_FOLDER
    root.mkdir(parents=True, exist_ok=True)
    names = [_FILES[kind] for kind in kinds]
    hashes = file_hashes(folder, names)
    kept = backups(folder)
    same = next((b.folder for b in kept if _hashes(b.folder) == hashes), None)
    if same is not None and same == kept[0].folder:
        return same
    new = root / _new_name(kept, now)
    if same is not None:
        return same.rename(new)
    # The name of a backup appears only when every file is in it.
    partial = root / f".writing-{os.getpid()}"
    shutil.rmtree(partial, ignore_errors=True)
    try:
        partial.mkdir()
        for name in hashes:
            shutil.copyfile(folder / name, partial / name)
        if _hashes(partial) != hashes:
            raise OSError(f"a file in {folder} changed during the copy")
        return partial.rename(new)
    except OSError:
        shutil.rmtree(partial, ignore_errors=True)
        raise


def _hashes(backup: Path) -> dict[str, str]:
    """Return the hash of each file in the folder of a backup."""
    return file_hashes(backup, _FILES.values())


def _programs(folder: Path) -> list[Editor]:
    """Return the program of the workspace *folder*, or every program if no snapshot names it."""
    try:
        return [read_base(folder).editor]
    except WorkspaceError:
        return list(EDITORS.values())


def _read(
    folder: Path, editor: Editor, kinds: Iterable[str]
) -> tuple[dict[str, list[Any]], list[str]]:
    """Return the records of *kinds* that the files in *folder* hold for *editor*, and the files
    that pycmore cannot read as records."""
    records: dict[str, list[Any]] = {kind: [] for kind in kinds}
    unreadable = []
    for kind in records:
        name = _FILES[kind]
        if (folder / name).is_file():
            try:
                records[kind] = read_file(folder, kind, editor)
            except (RecursionError, TypeError, ValueError):
                unreadable.append(name)
    return records, unreadable


def _with_keys(kind: str, records: Iterable[Any]) -> list[tuple[Any, Any]]:
    """Return each of *records* with its key. That of an alarm is its place in the list, which is its priority."""
    if kind == "alarms":
        return [*enumerate(records, 1)]
    return [(each.tag_name if kind == "tags" else each.number, each) for each in records]


def _keep(
    folder: Path, held_for: Callable[[Editor], Held], now: datetime, kinds: Sequence[str] = KINDS
) -> Backup | None:
    """Back up the files of *kinds* if they hold a record that will be gone, or if pycmore cannot
    read one of them. Return None if there is no need.

    *held_for* returns the records that will be there afterwards, as a program reads them.
    """
    lost: dict[str, dict[str, None]] = {kind: {} for kind in kinds}
    unreadable: list[str] = []
    for editor in _programs(folder):
        held = held_for(editor)
        records, unreadable = _read(folder, editor, kinds)
        for kind, found in records.items():
            for key, record in _with_keys(kind, found):
                there = held[kind].get(key)
                # Another spelling of an address is no change, as in `diff`.
                if there != (as_stored(there, record) if kind == "tags" else record):
                    lost[kind][str(key)] = None
    only_here = {kind: list(keys) for kind, keys in lost.items() if keys}
    if not only_here and not unreadable:
        return None
    return Backup(_back_up(folder, now, kinds), only_here, unreadable)


def keep_edits(folder: Path, project: Project, now: datetime) -> Backup | None:
    """Back up the files of the workspace *folder* if a pull of *project* would destroy a
    record that only they hold.

    A file that pycmore cannot read as records counts as one that holds such a record.

    Raises:
        OSError: A file could not be read or copied.
    """
    held: Held = {
        "tags": project.tags,
        "messages": project.messages,
        "events": project.events,
    }
    return _keep(folder, lambda editor: held, now)


def keep_alarms(folder: Path, alarms: Iterable[MicroAlarm], now: datetime) -> Backup | None:
    """Back up `alarms.json` of the workspace *folder* if a pull of *alarms* would destroy an alarm
    that only that file holds, or change its place in the list.

    Raises:
        OSError: The file could not be read or copied.
    """
    held: Held = {"alarms": dict(_with_keys("alarms", alarms))}
    return _keep(folder, lambda editor: held, now, ["alarms"])


def prune(folder: Path, keep: str | None = None) -> None:
    """Delete the oldest backups of the workspace *folder*, so that `KEPT_BACKUPS` of `alarms.json` stay, and as many
    of the other files.

    The backup named *keep* stays. So does a folder that holds anything but workspace files. A
    backup that cannot be deleted is left for the next time.
    """
    kinds: tuple[list[Backup], list[Backup]] = ([], [])
    for backup in backups(folder):
        kinds[ALARMS_FILE in backup.files].append(backup)
    for backup in (*kinds[0][KEPT_BACKUPS:], *kinds[1][KEPT_BACKUPS:]):
        try:
            names = {p.name for p in backup.folder.iterdir()}
            if backup.name != keep and names <= set(_FILES.values()):
                # A half deleted folder must not look like a backup.
                backup.folder.rename(backup.folder.with_name(_PRUNING + backup.name))
        except OSError:
            continue
    root = folder / EDITS_FOLDER
    for path in root.glob(f"{_PRUNING}*") if root.is_dir() else ():
        if _is_name(path.name.removeprefix(_PRUNING)):
            shutil.rmtree(path, ignore_errors=True)


def restore(folder: Path, name: str | None, now: datetime) -> Restored:
    """Put the files of the backup *name*, or of the newest one, back into the workspace.

    If the workspace holds a record that the backup does not, its files become the newest
    backup first. Either every file of the backup is put back, or none is. A workspace file
    that the backup does not have stays.

    Raises:
        NoBackupError: The workspace has no such backup.
        RestoreError: A file could not be read, copied or replaced.
    """
    kept = backups(folder)
    if not kept:
        raise NoBackupError(f"{folder} has no backup of its files yet.")
    chosen = kept[0] if name is None else next((b for b in kept if b.name == name), None)
    if chosen is None:
        raise NoBackupError(
            f"{folder} has no backup {name!r}. The backups are: {', '.join(b.name for b in kept)}."
        )
    edits = None
    try:
        hashes = _hashes(chosen.folder)
        kinds = ["alarms"] if ALARMS_FILE in hashes else KINDS
        contents = {n: (chosen.folder / n).read_bytes() for n in hashes}
        current = _hashes(folder)
        if all(current.get(n) == sha for n, sha in hashes.items()):
            return Restored(chosen, [], None)

        def held_for(editor: Editor) -> Held:
            records, _ = _read(chosen.folder, editor, kinds)
            return {kind: dict(_with_keys(kind, found)) for kind, found in records.items()}

        edits = _keep(folder, held_for, now, kinds)
        replace_files(folder, contents)
    except OSError as err:
        raise RestoreError(str(err), chosen, edits) from err
    prune(folder, keep=chosen.name)
    return Restored(chosen, list(contents), edits)
