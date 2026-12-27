"""Keep backups of a workspace's three files, and put them back.

`pull` and `restore` replace `tags.csv`, `messages.json` and `events.json`. Before they destroy
a record that only those files hold, they copy the files to `.pycmore/edits/<time>`. The name is
the UTC time of the copy. The SHA-256 of each file identifies a backup, so pycmore keeps one
backup of the same files. The backups of `EA_.mdb` that `push` makes are in another folder.

A message without a `text_size` has another size in C-more Micro than in the other programs. Only the
workspace's snapshot names the program. If pycmore cannot read the snapshot, a record counts as held
elsewhere only if that is true in every program.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ._editors import EDITORS, Editor
from ._project import KINDS, Project, as_stored
from ._workspace import FILES, WorkspaceError, file_hashes, read_base, read_file, replace_files

EDITS_FOLDER = Path(".pycmore") / "edits"
#: pycmore deletes the oldest backups above this number.
KEPT_BACKUPS = 20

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


def _back_up(folder: Path, now: datetime) -> Path:
    """Copy the workspace files of *folder* to a backup that is the newest, and return it.

    If a backup holds the same files, rename it instead, so that it is the newest.
    """
    root = folder / EDITS_FOLDER
    root.mkdir(parents=True, exist_ok=True)
    hashes = file_hashes(folder)
    kept = backups(folder)
    same = next((b.folder for b in kept if file_hashes(b.folder) == hashes), None)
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
        if file_hashes(partial) != hashes:
            raise OSError(f"a file in {folder} changed during the copy")
        return partial.rename(new)
    except OSError:
        shutil.rmtree(partial, ignore_errors=True)
        raise


def _programs(folder: Path) -> list[Editor]:
    """Return the program of the workspace *folder*, or every program if no snapshot names it."""
    try:
        return [read_base(folder).editor]
    except WorkspaceError:
        return list(EDITORS.values())


def _read(folder: Path, editor: Editor) -> tuple[dict[str, list[Any]], list[str]]:
    """Return the records that the workspace files in *folder* hold for *editor*, and the files
    that pycmore cannot read as records."""
    records: dict[str, list[Any]] = {kind: [] for kind in KINDS}
    unreadable = []
    for kind, name in FILES.items():
        if (folder / name).is_file():
            try:
                records[kind] = read_file(folder, kind, editor)
            except (RecursionError, TypeError, ValueError):
                unreadable.append(name)
    return records, unreadable


def _key(kind: str, record: Any) -> Any:
    return record.tag_name if kind == "tags" else record.number


def _keep(folder: Path, held_for: Callable[[Editor], Held], now: datetime) -> Backup | None:
    """Back up the workspace files if they hold a record that will be gone, or if pycmore cannot
    read one of them. Return None if there is no need.

    *held_for* returns the records that will be there afterwards, as a program reads them.
    """
    lost: dict[str, dict[str, None]] = {kind: {} for kind in KINDS}
    unreadable: list[str] = []
    for editor in _programs(folder):
        held = held_for(editor)
        records, unreadable = _read(folder, editor)
        for kind, found in records.items():
            for record in found:
                there = held[kind].get(_key(kind, record))
                # Another spelling of an address is no change, as in `diff`.
                if there != (as_stored(there, record) if kind == "tags" else record):
                    lost[kind][str(_key(kind, record))] = None
    only_here = {kind: list(keys) for kind, keys in lost.items() if keys}
    if not only_here and not unreadable:
        return None
    return Backup(_back_up(folder, now), only_here, unreadable)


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


def prune(folder: Path, keep: str | None = None) -> None:
    """Delete the oldest backups of the workspace *folder*, so that `KEPT_BACKUPS` stay.

    The backup named *keep* stays. So does a folder that holds anything but workspace files. A
    backup that cannot be deleted is left for the next time.
    """
    for backup in backups(folder)[KEPT_BACKUPS:]:
        try:
            names = {p.name for p in backup.folder.iterdir()}
            if backup.name != keep and names <= set(FILES.values()):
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
        hashes = file_hashes(chosen.folder)
        contents = {n: (chosen.folder / n).read_bytes() for n in hashes}
        current = file_hashes(folder)
        if all(current.get(n) == sha for n, sha in hashes.items()):
            return Restored(chosen, [], None)

        def held_for(editor: Editor) -> Held:
            records, _ = _read(chosen.folder, editor)
            return {kind: {_key(kind, r): r for r in found} for kind, found in records.items()}

        edits = _keep(folder, held_for, now)
        replace_files(folder, contents)
    except OSError as err:
        raise RestoreError(str(err), chosen, edits) from err
    prune(folder, keep=chosen.name)
    return Restored(chosen, list(contents), edits)
