"""Run EA1-PGM and its simulator from a temporary copy of the program folder of C-more Micro.

The simulator writes files next to itself. For the installed program, Windows puts them into the user's
``VirtualStore`` folder, next to the backups of the user's projects. From a copy, they land in the copy.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import stat
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from cmore_desktop import CmoreLock
from micro_state import PROGRAM

from pycmore.live._hidden import DesktopError, _remove_temp_folder

LEFT_OUT = "Project"  # The only folder where EA1-PGM suggests to save a project.
_PREFIX = "pycmore-micro-"
_NAME = re.compile(rf"{_PREFIX}[0-9a-f]{{16}}")
_MARKER = "pycmore-copy.txt"
_MARKER_TEXT = "pycmore made this folder for one run of C-more Micro, and deletes it.\n"
_REMOVE_TIMEOUT = 30.0
_CREATE_NEW = 1


def _is_plain(path: Path, kind: int) -> bool:
    """Return whether *path* is of the *kind* `stat.S_IFDIR` or `stat.S_IFREG`, and no link or junction."""
    try:
        info = path.lstat()
    except OSError:
        return False
    link = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return stat.S_IFMT(info.st_mode) == kind and not link


def _is_copy(folder: Path) -> bool:
    """Return whether `copied_program` made *folder*. Its name and its marker file say so."""
    marker = folder / _MARKER
    if not (_NAME.fullmatch(folder.name) and _is_plain(folder, stat.S_IFDIR)):
        return False
    try:
        return _is_plain(marker, stat.S_IFREG) and marker.read_bytes() == _MARKER_TEXT.encode()
    except OSError:  # Another run deletes the copy at this moment.
        return False


@contextmanager
def _in_use(folder: Path) -> Generator[None]:
    """Keep other runs from deleting the copy in *folder*, also while none of its programs runs.

    `_runs` tries to write to each ``EA1-PGM.exe`` in a folder of the copy. So this function makes an empty file
    with that name and keeps it open. Windows lets nobody else open it, and closes it if this process ends.
    """
    # The name starts with 0, so that `_runs` finds it before the program, and does not open that one.
    file = folder / "0 in use" / "EA1-PGM.exe"
    file.parent.mkdir()
    if sys.platform != "win32":
        yield
        return
    import _winapi

    # The zeros say that nobody else may open the file, and that it has no other options.
    handle = _winapi.CreateFile(str(file), _winapi.GENERIC_WRITE, 0, 0, _CREATE_NEW, 0, 0)
    try:
        yield
    finally:
        _winapi.CloseHandle(handle)


def _runs(folder: Path) -> bool:
    """Return whether a program of the copy in *folder* runs, or `_in_use` keeps the copy.

    Windows then lets nobody write to the file.
    """
    for program in [*folder.glob("*/EA1-PGM.exe"), *folder.glob("*/Simulator/*.exe")]:
        try:
            os.chmod(program, stat.S_IWRITE | stat.S_IREAD)
            with program.open("r+b"):
                pass
        except FileNotFoundError:
            continue
        except PermissionError:
            return True
    return False


def _remove(folder: Path) -> None:
    """Delete the copy in *folder*, and the marker file last.

    Raise DesktopError and delete nothing if one of its programs still runs after `_REMOVE_TIMEOUT` seconds.
    """
    end = time.monotonic() + _REMOVE_TIMEOUT
    while _runs(folder):
        if time.monotonic() >= end:
            raise DesktopError(
                f"A program of the temporary copy {folder} still runs, so the runner kept the copy. A "
                "later run of the simulator of C-more Micro deletes it after that program has ended."
            )
        time.sleep(0.2)
    try:
        items = list(folder.iterdir())
    except FileNotFoundError:  # Another run that starts at this moment has deleted it.
        return
    for item in items:
        if item.name != _MARKER:
            _remove_temp_folder(item, end)
    _remove_temp_folder(folder, end)


def remove_old_copies() -> None:
    """Delete the copies of earlier runs that could not do it, for example because Python was ended.

    The copy of a run that still goes on stays.
    """
    for folder in Path(tempfile.gettempdir()).resolve().glob(f"{_PREFIX}*"):
        if _is_copy(folder) and not _runs(folder):
            _remove(folder)


@contextmanager
def copied_program(held: CmoreLock, program: Path = PROGRAM) -> Generator[Path]:
    """Copy the folder *program* and return the path of ``EA1-PGM.exe`` in the copy.

    *held* is the C-more lock of this run, taken for EA1-PGM. The copies of earlier runs are deleted first.
    The folder ``Project`` of the new copy is empty.

    The copy is deleted after the ``with`` block. If a program of the copy still runs then, the copy stays
    and DesktopError says so. If the block raised an exception, that one comes out, with a note.
    """
    if not (held.held and held.allows_micro):
        raise ValueError("copied_program: it needs a CmoreLock with micro=True that is acquired.")
    remove_old_copies()
    folder = Path(tempfile.gettempdir()).resolve() / f"{_PREFIX}{secrets.token_hex(8)}"
    folder.mkdir(mode=0o700)
    try:
        # Without the marker file, no other run takes the folder for a copy.
        with _in_use(folder):
            (folder / _MARKER).write_bytes(_MARKER_TEXT.encode())
            copy = folder / program.name

            def left_out(source: str, names: list[str]) -> list[str]:
                return names if Path(source) == program / LEFT_OUT else []

            shutil.copytree(program, copy, ignore=left_out)
            yield copy / "EA1-PGM.exe"
    except BaseException as error:
        try:
            _remove(folder)
        except DesktopError as kept:
            error.add_note(str(kept))
        raise
    _remove(folder)
