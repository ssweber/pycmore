"""Check that a run of EA1-PGM, the program of C-more Micro, changed no file of the user's.

``guard`` compares the user's files and settings before and after a run. The run fails if a file
changed. ``guard`` only reports a changed setting. EA1-PGM stores some in the registry, such as the
folder of the last import, and the user allowed that on December 24, 2026.

``take`` records the size and the time of each file in the folders that EA1-PGM can write, and the
values of its registry key. It opens no file. ``changes`` compares two records.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROGRAM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more micro")
REGISTRY_KEY = r"Software\WinSystem\EA1-PGM 4.51.0.0"


@dataclass(frozen=True)
class State:
    """The files of the user's folders and the registry values, at one time.

    *files* maps a path to the size and the time of the last change. The size of a folder is
    None. *registry* maps a key and the name of a value to the value as text.
    """

    files: dict[str, tuple[int | None, int]]
    registry: dict[tuple[str, str], str]


class ChangedOutsideError(RuntimeError):
    """Raised when a file of the user changed during a run."""


def user_folders() -> list[Path]:
    """Return the folders that EA1-PGM can write and that hold something of the user's.

    They are the program folder, the program's folder in ``VirtualStore``, and the folders of
    C-more Micro in Documents.
    """
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    documents = Path.home() / "Documents"
    own = [
        folder
        for parent in (documents, documents / "AutomationDirect")
        for folder in sorted(parent.glob("C-more*micro*"))
    ]
    return [PROGRAM, local / "VirtualStore" / PROGRAM.relative_to(PROGRAM.anchor), *own]


def _raise(error: OSError) -> None:
    """Raise *error*, unless the folder does not exist. ``os.walk`` hides both."""
    if not isinstance(error, FileNotFoundError):
        raise error


def _files(folders: Iterable[Path]) -> dict[str, tuple[int | None, int]]:
    found: dict[str, tuple[int | None, int]] = {}
    for root in folders:
        if root.is_dir():
            found[str(root)] = (None, 0)
        for folder, folders_in, files_in in os.walk(root, onerror=_raise):
            for name in [*folders_in, *files_in]:
                path = os.path.join(folder, name)
                try:
                    info = os.stat(path)
                except OSError:  # Another program deleted it after the listing.
                    continue
                is_folder = os.path.isdir(path)
                # The time of a folder changes with its entries, and those are in the record.
                found[path] = (None, 0) if is_folder else (info.st_size, info.st_mtime_ns)
    return found


def _registry(key: str) -> dict[tuple[str, str], str]:
    found: dict[tuple[str, str], str] = {}
    if sys.platform != "win32":
        return found
    import winreg

    try:
        handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
    except FileNotFoundError:
        return found
    with handle:
        subkeys, values, _ = winreg.QueryInfoKey(handle)
        for index in range(values):
            name, value, _ = winreg.EnumValue(handle, index)
            found[key, name] = repr(value)
        names = [winreg.EnumKey(handle, index) for index in range(subkeys)]
    for name in names:
        found |= _registry(f"{key}\\{name}")
    return found


def take(folders: Iterable[Path] | None = None, key: str = REGISTRY_KEY) -> State:
    """Return the state of *folders* and of the registry *key*. *folders* is ``user_folders()``
    if you leave it out."""
    return State(_files(user_folders() if folders is None else folders), _registry(key))


def changes(before: State, after: State) -> dict[str, list[str]]:
    """Return the files and the registry values that differ between *before* and *after*.

    A registry value is named, and its text is left out, because it can hold a path of the user.
    """
    files = [
        path
        for path in sorted({*before.files, *after.files})
        if before.files.get(path) != after.files.get(path)
    ]
    values = [
        f"{key}\\{name}"
        for key, name in sorted({*before.registry, *after.registry})
        if before.registry.get((key, name)) != after.registry.get((key, name))
    ]
    return {"files": files, "registry": values}


@contextmanager
def guard(result: dict[str, Any], look: Callable[[], State] | None = None) -> Generator[None]:
    """Compare the user's files and settings before and after the ``with`` block.

    Put the differences into *result* as ``changed_outside``. If a registry value differs, print its
    name to stderr. If a file differs, raise ChangedOutsideError. If the block raised already, add
    the text to that exception as a note.
    Start and end EA1-PGM inside the block. For another program, pass *look*. It returns the state of
    the files and settings of that program.
    """
    look = look or take
    before = look()
    try:
        yield
    except BaseException as exc:
        if message := _changed(before, look(), result):
            exc.add_note(message)
        raise
    if message := _changed(before, look(), result):
        raise ChangedOutsideError(message)


def _changed(before: State, after: State, result: dict[str, Any]) -> str:
    """Put what differs between *before* and *after* into *result*, and return a text that names the files."""
    changed = changes(before, after)
    result["changed_outside"] = changed
    if changed["registry"]:
        names = ", ".join(changed["registry"])
        print(f"These settings of the user changed during the run: {names}.", file=sys.stderr)
    names = ", ".join(changed["files"])
    if not names:
        return ""
    return (
        f"These files of the user changed during the run: {names}. This run or "
        "another program changed them. Find out which before the next run."
    )
