"""Turn an `.eap9` project into a `.cmpv` project with C-more 9.03.

C-more encrypts the screens of a `.cmpv`, so pycmore cannot write one itself. `convert_ea9`
starts a C-more of its own on a hidden desktop. That C-more opens a copy of the `.eap9` file and
saves it as a `.cmpv`. `convert_ea9` sends messages only to the C-more that it started. Of
any other C-more, it reads only the titles of the windows.
"""

from __future__ import annotations

import io
import re
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from contextlib import closing, suppress
from dataclasses import dataclass
from pathlib import Path

from ..live._cmore import pids_with_project
from ..live._hidden import (
    CM5,
    Desktop,
    DesktopError,
    IsolationError,
    VersionError,
    Win32Desktop,
    hidden_session,
)
from ..live._programs import ProgramError, program_folder
from ..live._session import (
    ALL_CONVERTED,
    CONVERSION_RESULTS,
    OLDER_VERSION,
    PANEL_RESOLUTION,
    PROJECT_CONVERSION,
    PROJECT_READING,
    WHATS_NEW,
    Prompt,
    RunnerError,
    Session,
    Settings,
    StepTimeoutError,
    UnexpectedWindowError,
    Window,
)
from ..live._win32 import System, Win32System
from ._container import V6_52, parse_container, version_text
from ._records import parse_screen
from .project import _partial_path, _replace_file

# The entry of a screen in a .cmpv, which is a zip file. Only the names in it are plain.
_SCREEN_ENTRY = re.compile(r"Scr(\d+)\.kescr", re.IGNORECASE)
# The characters that Windows does not allow in a file name. A colon would write to an
# alternate data stream of the file whose name is before the colon.
_NOT_IN_A_NAME = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
# How the text of a C-more error box starts, such as "Error GUI-125 : This file is not in a
# recognizable format."
_ERROR_BOX = re.compile(r"Error [A-Z]+-\d+")
# The windows that the runner answers and `convert_ea9` does not. Each means that C-more
# changed something.
_REFUSED = (
    (
        CONVERSION_RESULTS,
        "objects_changed",
        'C-more showed "Conversion Results", a list of the objects that it changed or left out.',
    ),
    (
        PANEL_RESOLUTION,
        "panel",
        'C-more showed "Panel Resolution Difference". The panel that it selected has another '
        "resolution than the panel of the file.",
    ),
)
# What the user can do, by the code of the error.
_LOOK = "To see what C-more reports, open the .eap9 file in C-more yourself."
_ADVICE = {
    "objects_changed": _LOOK,
    "panel": "Write the .eap9 file again with pycmore.",
    "cmore_error": _LOOK,
    "unknown_window": _LOOK,
    "timeout": "Try again with a longer timeout.",
    "cmore_ended": f"Try again. {_LOOK}",
    "not_reported": _LOOK,
    "screens_missing": _LOOK,
    "version": "Pass the path of the EA-PGM.exe of C-more 9.03 as exe.",
    "failed": "Try again.",
}


@dataclass(frozen=True)
class Conversion:
    """The result of `convert_ea9`."""

    path: Path
    """The `.cmpv` file."""
    screens: tuple[int, ...]
    """The number of each screen, in the order of the `.eap9` file."""
    version: str
    """The file version of the C-more that converted the file, such as "9.3.0.111"."""
    seconds: float


class ConversionError(RuntimeError):
    """Raised when `convert_ea9` cannot convert a file.

    `picture` is the path of a PNG of the window that C-more showed, or None. It is in the temp
    folder of the user, and pycmore does not delete it.

    `message` returns the text with other advice, for a caller whose user does not pass Python
    arguments.

    `code` is one of these before a C-more starts:

    - `source`: The `.eap9` file cannot be read, or its layout is not one that `write_ea9` writes.
    - `target`: The path of the `.cmpv` file is not valid.
    - `target_exists`: There is a file at that path already, and *overwrite* is False.
    - `target_not_written`: pycmore cannot write or replace the file at that path.
    - `target_open`: A C-more shows an open project with the file name of the `.cmpv` file.
    - `platform`: This is not Windows.
    - `settings`: `pycmore.toml` is not valid TOML, has a mistake in its `[programs]`, or names a
      folder that lacks C-more 9.03. pycmore reads the file only if you pass no *exe*.
    - `no_cmore`: There is no EA-PGM.exe of C-more 9.03.
    - `version`: The program is not C-more 9.03.

    The three codes `target_exists`, `target_not_written` and `target_open` are also possible at
    the end. One of these is possible after a C-more has started:

    - `objects_changed`: C-more listed objects that it changed or left out.
    - `panel`: C-more reported another panel resolution.
    - `cmore_error`: C-more showed an error message.
    - `unknown_window`: C-more showed a window that pycmore does not know.
    - `timeout`: C-more did not finish a step in time.
    - `cmore_ended`: C-more ended by itself.
    - `not_reported`: C-more did not report that it converted all objects.
    - `screens_missing`: The saved file does not have every screen.
    - `failed`: Something else went wrong. The message says what.
    """

    def __init__(
        self,
        code: str,
        problem: str,
        picture: Path | None = None,
        *,
        advice: str = "",
        state: str = "",
    ) -> None:
        self._problem = problem
        self._state = state
        super().__init__(self.message(advice))
        self.code = code
        self.picture = picture

    def message(self, advice: str) -> str:
        """Return the text of the error with *advice* in place of its own advice.

        The advice names the arguments of `convert_ea9`, such as *overwrite*, only for the codes
        `target_exists`, `no_cmore`, `version` and `timeout`. No other part of the text names one.
        """
        return " ".join(part for part in (self._problem, advice, self._state) if part)


class _Stopped(RunnerError):
    """Raised when the conversion stops for a reason that has a code of its own."""

    def __init__(self, code: str, message: str, dump: Path | None = None) -> None:
        super().__init__(message, dump)
        self.code = code


class _Converter(Session[Desktop, Settings]):
    """A session that stops if C-more reports that it changed something."""

    def prompts(self) -> dict[str, tuple[Prompt, ...]]:
        return super().prompts() | {
            "open": (WHATS_NEW, OLDER_VERSION, PROJECT_CONVERSION, PROJECT_READING, ALL_CONVERTED)
        }

    def _unexpected(self, step: str, window: Window) -> RunnerError:
        failure = super()._unexpected(step, window)
        texts = self._texts(window.hwnd)
        for prompt, code, message in _REFUSED:
            if prompt.matches(window, texts):
                return _Stopped(code, message, failure.dump)
        errors = [text for text in texts() if _ERROR_BOX.match(text)]
        if errors:
            return _Stopped("cmore_error", f"C-more reported: {errors[0]}", failure.dump)
        return failure

    def stopped(self, error: Exception) -> _Stopped:
        """Return *error*, which stopped the session, with its code and a picture."""
        if isinstance(error, _Stopped):
            return error
        # A desktop call that hangs ends C-more and raises DesktopError. Its message says so.
        if not isinstance(error, DesktopError) and not self.desktop.alive(self.pid):
            return _Stopped("cmore_ended", "C-more ended before the conversion was finished.")
        if isinstance(error, RunnerError):
            picture = error.dump
        else:
            picture = None
            with suppress(Exception):
                picture = self.dump("failed")
        if isinstance(error, StepTimeoutError):
            return _Stopped("timeout", str(error), picture)
        if isinstance(error, UnexpectedWindowError):
            return _Stopped("unknown_window", str(error), picture)
        return _Stopped("failed", str(error), picture)


def convert_ea9(
    source: str | Path,
    target: str | Path,
    *,
    overwrite: bool = False,
    exe: str | Path | None = None,
    timeout: float = 120.0,
    before_write: Callable[[Conversion], object] | None = None,
) -> Conversion:
    """Convert *source*, an `.eap9` file from `write_ea9`, into the `.cmpv` file *target*.

    This function needs Windows and C-more 9.03. It starts a C-more on a hidden desktop and ends
    it before it returns or raises. If Windows cannot end it, the message of the exception has
    its pid.

    You can have C-more open at the same time. This function reads the titles of its windows and
    does nothing else to it. If you have *target* open in C-more and save there later, C-more
    writes your old project over the new file. So this function refuses if the title of a C-more
    window has the file name of *target*. It checks before it starts its C-more, and again just
    before it writes *target*. The title does not show the folder, so a project with the same
    name in another folder is refused too. The check does not find a project in these cases:

    - It is open in a C-more on another computer, or of another Windows user.
    - It is open under another file name, such as that of a link to *target*.
    - C-more does not show it in the title yet, or you open it after the last check.

    It returns only if C-more reported that it converted all objects, and if the saved file has
    every screen of *source*. Tags, positions and texts are not compared.

    If this function raises, a file that is already at *target* stays as it was, and no part of a
    new file is left. The last step gives the finished file its name. If you press Ctrl+C just
    after that step, KeyboardInterrupt is raised although the new file is at *target*.

    After Ctrl+C, this function first ends its C-more and deletes its folders in the temp folder
    of the user. That can take some seconds. `hidden_session` in `pycmore.live._hidden` says when
    a folder `pycmore-ea-...` stays. A folder `pycmore-convert-...` stays if a program uses a file
    in it, or if Ctrl+C comes while pycmore makes or deletes that folder.

    Args:
        source: The `.eap9` file. C-more opens a copy of it.
        target: The path of the `.cmpv` file. Its folder must exist.
        overwrite: Whether to replace a file that is already at *target*.
        exe: The EA-PGM.exe of C-more 9.03. Without it, this function looks for the folder of
            C-more 9.03 in this order. It takes the folder that `[programs]` of `pycmore.toml`
            sets, then a folder from Windows' list of installed programs, then the usual folder.
            It looks for `pycmore.toml` in the current folder and in the folders above it.
        timeout: The longest that one step in C-more may take, in seconds. The start is a step
            too.
        before_write: Called with the result just before the last step. After Ctrl+C, a caller
            that kept the result can look whether *target* changed since that call.

    Raises:
        ConversionError: The file was not converted. See its `code`.
        ValueError: *timeout* is not more than 0.
    """
    if not timeout > 0:
        raise ValueError(f"timeout is {timeout}. Pass a number of seconds that is more than 0.")
    if sys.platform != "win32":
        raise ConversionError(
            "platform",
            "The conversion needs C-more 9.03, and C-more runs only on Windows. Run it on a "
            "Windows computer with C-more 9.03.",
        )
    return _convert(
        _resolve(source, "source"),
        _resolve(target, "target"),
        overwrite=overwrite,
        exe=None if exe is None else _resolve(exe, "no_cmore"),
        settings=Settings(timeout=timeout),
        desktop_factory=Win32Desktop,
        system=Win32System(),
        before_write=before_write,
    )


def _installed_exe() -> Path:
    """Return the EA-PGM.exe of the installed C-more 9.03. Raise ConversionError if there is none."""
    try:
        folder = program_folder(CM5.key)
    except ProgramError as error:
        advice = ""  # The message about a setting names the file and says what to do.
        if error.code == "version":
            advice = _ADVICE["version"]
        elif error.code == "no_cmore":
            advice = "Install C-more 9.03, or pass the path of its EA-PGM.exe as exe."
        raise ConversionError(error.code, str(error), advice=advice) from error
    return folder / CM5.exe_name


def _resolve(path: str | Path, code: str) -> Path:
    """Return the absolute form of *path*. Raise ConversionError with *code* if it has none."""
    try:
        return Path(path).resolve()
    except (OSError, ValueError) as error:
        raise ConversionError(
            code, f"{str(path)!r} is not a valid path: {error}. Pass another path."
        ) from error


def _convert(
    source: Path,
    target: Path,
    *,
    overwrite: bool,
    exe: Path | None,
    settings: Settings,
    desktop_factory: Callable[[], Desktop],
    system: System,
    before_write: Callable[[Conversion], object] | None = None,
) -> Conversion:
    started = time.monotonic()
    data, screens = _read_source(source)
    if source == target:
        raise ConversionError(
            "target", f"{target} is the file to convert. Pass another path for the result."
        )
    _check_target(target, overwrite)
    if exe is None:
        exe = _installed_exe()
    if not exe.is_file():
        raise ConversionError(
            "no_cmore",
            f"There is no file {exe}.",
            advice="Install C-more 9.03, or pass the path of its EA-PGM.exe as exe.",
        )
    _check_not_open(target, system)
    try:
        with tempfile.TemporaryDirectory(
            prefix="pycmore-convert-", ignore_cleanup_errors=True
        ) as folder:
            try:
                version, project = _run(
                    data, Path(folder).resolve(), exe, settings, desktop_factory
                )
                _check_screens(project, screens)
            except (RuntimeError, OSError) as error:
                # The picture is in the folder that is about to go.
                raise _conversion_error(error, target) from error
    except OSError as error:
        raise ConversionError(
            "failed", f"Could not make a temp folder: {error}. {_as_it_was(target)}"
        ) from error
    # The user may have opened the target during the conversion.
    _check_not_open(target, system)
    result = Conversion(target, screens, version, round(time.monotonic() - started, 1))
    if before_write is not None:
        before_write(result)
    try:
        # Nothing can fail after this, so a file at target is replaced only by a good one.
        _replace_file(target, project, overwrite=overwrite)
    except FileExistsError:
        raise _target_exists(target) from None
    except OSError as error:
        raise _not_written(target, error) from error
    return result


def _read_source(source: Path) -> tuple[bytes, tuple[int, ...]]:
    """Return the bytes of *source* and the numbers of its screens."""
    try:
        data = source.read_bytes()
    except (OSError, ValueError) as error:  # ValueError: the path has a NUL.
        raise ConversionError(
            "source", f"Could not read {source}: {_reason(error)}. Check the path."
        ) from error
    try:
        container = parse_container(data)
        if container.version != V6_52:
            raise ValueError(f"it is a file of version {version_text(container.version)}.")
        screens = tuple(
            _screen_number(part, position, len(container.screens))
            for position, part in enumerate(container.screens, 1)
        )
        if not screens:
            raise ValueError("it has no screens.")
    except ValueError as error:
        raise ConversionError(
            "source",
            f"{source} is not an .eap9 file that pycmore wrote: {error} Write it again with "
            "pycmore.",
        ) from error
    return data, screens


def _screen_number(record: bytes, position: int, count: int) -> int:
    """Return the number of the screen in *record*. Its bytes count from the start of *record*,
    so an error names the screen, as `parse_project` does."""
    try:
        return parse_screen(record).number
    except ValueError as error:
        raise ValueError(f"screen {position} of {count}: {error}") from None


def _check_target(target: Path, overwrite: bool) -> None:
    """Raise ConversionError if it is already clear that *target* cannot be written.

    To find that out, make an empty file next to *target* and delete it.
    """
    if target.is_dir():
        raise ConversionError("target", f"{target} is a folder. Pass the path of a file.")
    if target.suffix.lower() != ".cmpv":
        raise ConversionError(
            "target",
            f"{target} is not the name of a .cmpv file. Pass a name such as station.cmpv.",
        )
    if match := _NOT_IN_A_NAME.search(target.name):
        raise ConversionError(
            "target",
            f"{target.name!r} contains {match[0]!r}. Windows does not allow that character in a "
            "file name. Pass another name.",
        )
    if not target.parent.is_dir():
        raise ConversionError("target", f"There is no folder {target.parent}. Make it first.")
    if target.exists():
        if not overwrite:
            raise _target_exists(target)
        try:
            # This changes nothing. It fails if the file is read-only or locked.
            with target.open("r+b"):
                pass
        except OSError as error:
            raise _not_written(target, error) from error
    partial = _partial_path(target)
    try:
        partial.write_bytes(b"")
        # On some versions of Windows, a name such as NUL.cmpv is a device.
        made = partial.is_file()
    except OSError as error:
        raise ConversionError(
            "target_not_written",
            f"Could not make a file in {target.parent}: {_reason(error)}. {_as_it_was(target)} "
            "Pass a path in a folder that you may write to. If the name is long, pass a shorter "
            "one.",
        ) from error
    finally:
        with suppress(OSError):
            partial.unlink()
    if not made:
        raise ConversionError(
            "target", f"Windows does not make a file named {target.name!r}. Pass another name."
        )


def _check_not_open(target: Path, system: System) -> None:
    """Raise ConversionError if a C-more shows a project with the file name of *target*."""
    try:
        pids = pids_with_project(system, target.name)
    except OSError as error:
        raise ConversionError(
            "failed",
            f"Could not check whether C-more has {target.name} open: {_reason(error)}. "
            f"{_as_it_was(target)} Try again.",
        ) from error
    if pids:
        raise ConversionError(
            "target_open",
            f"C-more (pid {', '.join(map(str, pids))}) has a project named {target.name} open. "
            "If you save it there later, C-more can write it over the converted project. "
            f"{_as_it_was(target)} Pass another file name, or open another project in that "
            "C-more first.",
        )


def _target_exists(target: Path) -> ConversionError:
    return ConversionError(
        "target_exists",
        f"{target} exists.",
        advice="Pass overwrite=True to replace it, or another path.",
    )


def _not_written(target: Path, error: OSError) -> ConversionError:
    return ConversionError(
        "target_not_written",
        f"Could not write {target}: {_reason(error)}. {_as_it_was(target)} If another program "
        "has the file open, close the file there and try again, or pass another path.",
    )


def _reason(error: OSError | ValueError) -> str:
    """Return the text of *error* without its number and its path."""
    return getattr(error, "strerror", None) or str(error)


def _as_it_was(target: Path) -> str:
    name = target.name
    return f"{name} is as it was." if target.exists() else f"pycmore wrote no {name}."


def _run(
    data: bytes,
    folder: Path,
    exe: Path,
    settings: Settings,
    desktop_factory: Callable[[], Desktop],
) -> tuple[str, bytes]:
    """Convert *data* in *folder*. Return the version of C-more and the bytes of the `.cmpv`."""
    # C-more gets the same two names in every conversion, whatever the user's files are called.
    source, saved = folder / "screens.eap9", folder / "screens.cmpv"
    source.write_bytes(data)
    hidden = hidden_session(desktop_factory, exe=exe, timeout=settings.timeout)
    with closing(hidden), hidden as (desktop, pid):
        session = _Converter(desktop, pid, folder, settings)
        try:
            version = desktop.file_version(exe) or ()
            session.start()
            session.open(source)
            if ALL_CONVERTED.name not in [answer["prompt"] for answer in session.answered]:
                raise _Stopped(
                    "not_reported",
                    "C-more opened the file and did not report that it converted all objects.",
                )
            session.save_as(saved)
            session.close()
        except (RuntimeError, OSError) as error:
            raise session.stopped(error) from error
    # C-more has ended, so nothing writes to the file any more.
    return ".".join(map(str, version)), saved.read_bytes()


def _check_screens(project: bytes, screens: tuple[int, ...]) -> None:
    """Raise _Stopped unless the `.cmpv` in *project* has an entry for each of *screens*."""
    try:
        with zipfile.ZipFile(io.BytesIO(project)) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile as error:
        raise _Stopped(
            "screens_missing", f"C-more saved a file that is not a .cmpv: {error}."
        ) from error
    found = {int(match[1]) for name in names if (match := _SCREEN_ENTRY.fullmatch(name))}
    missing = [number for number in screens if number not in found]
    if missing:
        listed = ", ".join(map(str, missing))
        raise _Stopped("screens_missing", f"C-more saved a file without these screens: {listed}.")


def _conversion_error(error: Exception, target: Path) -> ConversionError:
    """Return the ConversionError for *error*, which stopped the conversion."""
    if isinstance(error, _Stopped):
        code = error.code
    elif isinstance(error, VersionError):
        code = "version"
    elif isinstance(error, IsolationError):
        code = "timeout" if error.timed_out else "cmore_ended"
    else:
        code = "failed"
    picture = error.dump if isinstance(error, RunnerError) else None
    # hidden_session adds a note if its cleanup failed too.
    state = [_as_it_was(target), *getattr(error, "__notes__", ())]
    kept = None
    if picture is not None:
        with suppress(OSError):
            with tempfile.NamedTemporaryFile(
                prefix="pycmore-convert-", suffix=".png", delete=False
            ) as file:
                file.write(picture.read_bytes())
            kept = Path(file.name)
            state.append(f"The picture {kept} shows the window.")
    return ConversionError(code, str(error), kept, advice=_ADVICE[code], state=" ".join(state))
