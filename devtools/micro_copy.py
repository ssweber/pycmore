"""Run EA1-PGM or EA-PGM 6.80, and its simulator, from a temporary copy of its program folder.

The simulator of C-more Micro writes files next to itself. For the installed program, Windows puts them into
the user's ``VirtualStore`` folder, next to the backups of the user's projects. From a copy, they land in the
copy. Windows would do the same with what the simulator of EA-PGM 6.80 writes into its program folder. No run
has shown whether it writes there.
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

from cmore_desktop import EA9, MICRO, CmoreLock, Editor
from ended_runs import is_plain

from pycmore.live._hidden import DesktopError, _remove_temp_folder

# The only folder where EA1-PGM suggests to save a project. In EA-PGM 6.80, it has the samples.
LEFT_OUT = "Project"
_MARKER = "pycmore-copy.txt"
# The start of the name of a copy, and the text of its marker file.
_COPIES = {
    editor.key: (
        f"pycmore-{editor.key}-",
        f"pycmore made this folder for one run of {editor.product}, and deletes it.\n",
    )
    for editor in (MICRO, EA9)
}
_REMOVE_TIMEOUT = 30.0
_CREATE_NEW = 1


def _is_copy(folder: Path) -> bool:
    """Return whether `copied_program` made *folder*. Its name and its marker file say so."""
    marker = folder / _MARKER
    texts = [
        text
        for prefix, text in _COPIES.values()
        if re.fullmatch(rf"{prefix}[0-9a-f]{{16}}", folder.name)
    ]
    if not (texts and is_plain(folder, stat.S_IFDIR)):
        return False
    try:
        return is_plain(marker, stat.S_IFREG) and marker.read_bytes() == texts[0].encode()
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
    programs = ("*/EA1-PGM.exe", "*/Simulator/*.exe", "*/EA-PGM.exe", "*/EA-Run.exe")
    for program in [path for pattern in programs for path in folder.glob(pattern)]:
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
                "later run that makes such a copy deletes it after that program has ended."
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
    root = Path(tempfile.gettempdir()).resolve()
    for folder in [path for prefix, _ in _COPIES.values() for path in root.glob(f"{prefix}*")]:
        if _is_copy(folder) and not _runs(folder):
            _remove(folder)


@contextmanager
def copied_program(
    held: CmoreLock, program: Path | None = None, editor: Editor = MICRO
) -> Generator[Path]:
    """Copy the program folder of *editor*, `MICRO` or `EA9`, and return the path of its program in the copy.

    *held* is the C-more lock of this run, for `MICRO` one that is taken for EA1-PGM. *program* is the folder to
    copy, if it is not the installed one. The copies of earlier runs are deleted first.
    The folder ``Project`` of the new copy is empty.

    The copy is deleted after the ``with`` block. If a program of the copy still runs then, the copy stays
    and DesktopError says so. If the block raised an exception, that one comes out, with a note.
    """
    if not held.held or (editor == MICRO and not held.allows_micro):
        kind = " with micro=True" if editor == MICRO else ""
        raise ValueError(f"copied_program: it needs a CmoreLock{kind} that is acquired.")
    program = editor.exe.parent if program is None else program
    prefix, marker = _COPIES[editor.key]
    remove_old_copies()
    folder = Path(tempfile.gettempdir()).resolve() / f"{prefix}{secrets.token_hex(8)}"
    folder.mkdir(mode=0o700)
    try:
        # Without the marker file, no other run takes the folder for a copy.
        with _in_use(folder):
            (folder / _MARKER).write_bytes(marker.encode())
            copy = folder / program.name

            def left_out(source: str, names: list[str]) -> list[str]:
                return names if Path(source) == program / LEFT_OUT else []

            shutil.copytree(program, copy, ignore=left_out)
            yield copy / editor.exe_name
    except BaseException as error:
        try:
            _remove(folder)
        except DesktopError as kept:
            error.add_note(str(kept))
        raise
    _remove(folder)
