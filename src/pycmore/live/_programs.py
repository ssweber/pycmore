"""Find the folder of an installed C-more program.

Call `program_folder` when a command needs the program. Nothing here runs at import. On a system
other than Windows, there is no list of installed programs.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Iterable
from pathlib import Path

from ..ea9._theme_file import read_programs
from ._editors import EDITORS, Editor

_UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
#: A file version, such as (9, 3, 0, 111), or None.
FileVersion = tuple[int, ...] | None


class ProgramError(RuntimeError):
    """Raised when pycmore finds no folder with the program that it needs.

    `code` is one of these:

    - "settings": `pycmore.toml` has a mistake, or a folder that it sets lacks the program.
    - "version": pycmore found the program only with another file version.
    - "no_cmore": pycmore did not find the program.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def installed_programs() -> list[tuple[str, str]]:
    """Return the DisplayName and the InstallLocation of each program in Windows' list.

    The list has the 64-bit and the 32-bit programs of this computer. It is empty on another system.
    """
    if sys.platform != "win32":
        return []
    import winreg

    found = []
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                try:
                    with winreg.OpenKey(root, winreg.EnumKey(root, index)) as key:
                        name = winreg.QueryValueEx(key, "DisplayName")[0]
                        location = winreg.QueryValueEx(key, "InstallLocation")[0]
                except OSError:  # Many entries lack one of the two values.
                    continue
                if isinstance(name, str) and isinstance(location, str):
                    found.append((name, location))
    return found


def _read_version(exe: Path) -> FileVersion:
    from ._hidden import read_file_version

    return read_file_version(exe)


def program_folder(
    key: str,
    *,
    script: str = "",
    installed: Callable[[], Iterable[tuple[str, str]]] | None = None,
    file_version: Callable[[Path], FileVersion] | None = None,
) -> Path:
    """Return the folder of the program *key*, which is "cm5", "ea9" or "micro".

    pycmore looks in this order: the folder that `[programs]` of `pycmore.toml` sets, the folders
    in Windows' list of installed programs, and the usual folder. It returns the first folder with
    the program in the file version that it supports. If `pycmore.toml` sets a folder, pycmore
    looks only there.

    Args:
        key: The `key` of an `Editor`.
        script: The Python file whose folder the search for `pycmore.toml` starts at. With "",
            it starts at the current folder.
        installed: Returns what `installed_programs` returns. For tests.
        file_version: Returns the file version of a file, or None. For tests.

    Raises:
        ProgramError: No folder has the program.
    """
    editor = EDITORS[key]
    read = file_version or _read_version
    name = editor.exe_name
    settings = read_programs(script)
    if settings.problems:
        raise ProgramError("settings", " ".join(settings.problems))
    if key in settings.folders:
        return _set_folder(editor, *settings.folders[key], read=read)

    listed = [
        Path(location.strip('" '))
        for title, location in (installed or installed_programs)()
        if re.match(editor.installed_name, title) and location.strip('" ')
    ]
    # Cut the file name off the text of `editor.exe`. `Path.parent` cannot split a Windows path on Linux.
    usual = Path(str(editor.exe)[: -len(name) - 1])
    others: dict[str, str] = {}
    for folder in (*listed, usual):
        exe = folder / name
        if not exe.is_file():
            continue
        version = read(exe)
        if _supported(editor, version):
            return folder
        others[os.path.normcase(folder)] = f"{folder} ({_version_text(version)})"
    if others:
        raise ProgramError(
            "version",
            f"pycmore needs {editor.full_name}, and found {name} only in other versions: "
            f"{', '.join(others.values())}. {_how_to_set(editor)}",
        )
    looked = f"in Windows' list of installed programs ({_listed_text(listed)}) and in {usual}"
    raise ProgramError(
        "no_cmore",
        f"pycmore did not find {editor.full_name}. It looked for {name} {looked}. "
        f"{_how_to_set(editor)}",
    )


def _set_folder(
    editor: Editor, folder: Path, place: str, *, read: Callable[[Path], FileVersion]
) -> Path:
    """Return *folder*, which the user set at *place*, if it has the program."""
    name = editor.exe_name
    setting = f"{editor.key} in [programs]{place} names {folder}"
    advice = f"Set the folder of {editor.full_name} there, or remove the line."
    exe = folder / name
    if not exe.is_file():
        raise ProgramError("settings", f"{setting}, and there is no {name} in it. {advice}")
    version = read(exe)
    if not _supported(editor, version):
        raise ProgramError(
            "settings", f"{setting}, and its {name} has {_version_text(version)}. {advice}"
        )
    return folder


def _supported(editor: Editor, version: FileVersion) -> bool:
    return version is not None and version[:2] == editor.version


def _version_text(version: FileVersion) -> str:
    return "no file version" if version is None else f"file version {'.'.join(map(str, version))}"


def _listed_text(folders: list[Path]) -> str:
    return ", ".join(map(str, dict.fromkeys(folders))) or "no entry for it"


def _how_to_set(editor: Editor) -> str:
    return (
        f"To set the folder, write [programs] in pycmore.toml and below it "
        f'{editor.key} = "the folder".'
    )
