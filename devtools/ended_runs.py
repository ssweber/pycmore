"""Find out whether a run of the runner has ended, and delete the temp folders that it left.

A run that is killed cannot delete its files in the C-more lock or the temp folder of its EA-PGM.
``CmoreLock`` and ``cmore_session`` in ``cmore_desktop`` use this module to tidy up after it.

The EA-PGM of a run normally ends with the run. It runs in a job that Windows ends when the last
handle of the job closes, and only the Python of the run has a handle. An EA-PGM can still outlive
the process that the lock names. For example, a test takes the lock and starts the ``pycmore``
command, and the command starts EA-PGM. If only the test is killed, the command goes on. So
``left_by`` looks for the processes that a run left. Nothing in this module ends a process.
"""

from __future__ import annotations

import ctypes
import os
import re
import secrets
import stat
import tempfile
from ctypes import wintypes
from pathlib import Path

from pycmore.live import _hidden

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
STILL_ACTIVE = 259

_MARKER = "pycmore-run.txt"
_MARKER_TEXT = (
    "The C-more runner of pycmore made this folder (pid {pid}).\n"
    "After that run has ended, a later run deletes the folder.\n"
)
_MARKER_PATTERN = re.compile(re.escape(_MARKER_TEXT).replace(r"\{pid\}", r"(\d{1,10})"))
_PREFIX = _hidden._TEMP_PREFIX
_NAME = re.compile(rf"{re.escape(_PREFIX)}[0-9a-f]{{16}}")


def pid_runs(pid: int) -> bool:
    """Return whether a process with the id *pid* runs on this machine.

    Return True also if Windows does not say. The process can be another program that got the
    number after a run ended.
    """
    if os.name == "nt":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            # Another error, such as access denied, does not mean that there is no process.
            return ctypes.get_last_error() != _hidden.ERROR_INVALID_PARAMETER
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # Signal 0 only checks whether the process exists
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _processes() -> dict[int, int]:
    """Return the pid of every process, with the pid of its parent.

    Windows keeps the pid of a parent that has ended. On other systems, return an empty dict.
    """
    if os.name != "nt":
        return {}
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    for name in ("Process32FirstW", "Process32NextW"):
        function = getattr(kernel32, name)
        function.argtypes = [wintypes.HANDLE, ctypes.POINTER(_hidden._ProcessEntry)]
        function.restype = wintypes.BOOL
    snapshot = kernel32.CreateToolhelp32Snapshot(_hidden.TH32CS_SNAPPROCESS, 0)
    if snapshot in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    found: dict[int, int] = {}
    try:
        entry = _hidden._ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found[entry.th32ProcessID] = entry.th32ParentProcessID
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    return found


def left_by(run: int) -> list[int]:
    """Return the pid of each running process that the process *run* started, also indirectly.

    *run* itself may have ended. Such a process can be an EA-PGM or a command that will start one.
    Raise OSError if Windows does not list the processes.

    Windows knows only the pid of a parent. So the function misses a process if one between it and
    *run* has ended. It returns a process of another program if that program's parent had the pid
    of *run* before. Then a slot or a folder stays longer than it must.
    """
    processes = _processes()

    def comes_from_run(pid: int) -> bool:
        seen = set()  # A pid that Windows used again can make a circle of parents.
        while pid in processes and pid not in seen:
            seen.add(pid)
            pid = processes[pid]
            if pid == run:
                return True
        return False

    return sorted(pid for pid in processes if comes_from_run(pid))


def is_plain(path: Path, kind: int) -> bool:
    """Return whether *path* is of the *kind* `stat.S_IFDIR` or `stat.S_IFREG`, and no link or junction."""
    try:
        info = path.lstat()
    except OSError:
        return False
    link = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return stat.S_IFMT(info.st_mode) == kind and not link


def mark_temp_folder(folder: Path) -> None:
    """Write into *folder*, the temp folder of a new session, that this process made it."""
    text = _MARKER_TEXT.format(pid=os.getpid())
    (folder / _MARKER).write_text(text, encoding="ascii", newline="\n")


def _maker(folder: Path) -> int | None:
    """Return the pid of the run that made *folder*, or None if no session of the runner made it.

    The name of the folder and its marker file say so.
    """
    marker = folder / _MARKER
    if not (_NAME.fullmatch(folder.name) and is_plain(folder, stat.S_IFDIR)):
        return None
    if not is_plain(marker, stat.S_IFREG):
        return None
    found = _MARKER_PATTERN.fullmatch(marker.read_bytes().decode("ascii", "replace"))
    return None if found is None else int(found.group(1))


def _delete(folder: Path) -> None:
    """Delete *folder*, and its marker file last. If this fails, a later run can go on with it."""
    for item in folder.iterdir():
        if item.name == _MARKER:
            continue
        if is_plain(item, stat.S_IFDIR):
            _hidden._delete_tree(item)
        else:
            if is_plain(item, stat.S_IFREG):
                item.chmod(stat.S_IWRITE)  # Windows does not delete a read-only file.
            item.unlink()
    (folder / _MARKER).unlink()
    folder.rmdir()


def remove_temp_folders() -> None:
    """Delete the temp folders of sessions of the runner whose run has ended.

    A folder stays if its marker file does not name the run that made it, if a process with the
    pid of that run runs, if a process that the run started runs, or if any process uses something in the
    folder. The function changes nothing else in the user's temp folder. It raises no OSError.
    """
    if os.name != "nt":  # Only Windows has the check below for a folder in use.
        return
    root = Path(tempfile.gettempdir()).resolve()
    try:
        folders = list(root.glob(f"{_PREFIX}*"))
    except OSError:
        return
    for folder in folders:
        try:
            run = _maker(folder)
            if run is None or pid_runs(run) or left_by(run):
                continue
            # Windows refuses to rename a folder while a process has a file in it open, or uses the
            # folder as its current folder.
            _delete(folder.rename(root / f"{_PREFIX}{secrets.token_hex(8)}"))
        except OSError:
            continue
