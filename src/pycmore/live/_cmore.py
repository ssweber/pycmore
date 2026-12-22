"""Find the EA-PGM that has a project open, tell whether it is busy, and drive its one dialog.

Every function takes a `System`, so the tests can pass a fake. Nothing here writes to the
project's database. The one command that this module sends to EA-PGM is the Tag Name
Database (40396), and the one button that it presses is that dialog's OK. `_screens.py`
switches between the project's screens.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ._screenshot import crop, is_blank, png, screen_area
from ._win32 import ROLE_PUSHBUTTON, Capture, Control, System, Window

#: The start of the main frame's title. With a project open, the title goes on with the
#: project and the screen: ``C-more HMI (Ver9.03) - [probe.cmpv - #1 Screen 1]``.
MAIN_TITLE = "C-more HMI (Ver"
#: The file version that pycmore accepts: any build of 9.3.
SUPPORTED_VERSION = (9, 3)
TAG_NAME_DATABASE = 40396
TAG_NAME_DATABASE_TITLE = "Tag Name Database"
#: The only WM_COMMAND ids that the live commands send to EA-PGM, with their names.
ALLOWED_COMMANDS = {TAG_NAME_DATABASE: "Tag Name Database"}
#: Windows of these classes belong to Windows' input indicator, not to EA-PGM.
IGNORED_CLASSES = frozenset({"UAC_InputIndicatorOverlayWnd", "UAC Input Indicator"})

TITLE = re.compile(r"^C-more HMI \(Ver[^)]*\) - \[(?P<project>.+?) - (?P<screen>#.*)\]\Z")


class TargetError(RuntimeError):
    """Raised when no single EA-PGM 9.03 with an open project can be the target.

    *found* lists what the search found, one line for each EA-PGM.
    """

    def __init__(self, message: str, found: list[str] | None = None) -> None:
        super().__init__(message)
        self.found = found or []


class StepError(RuntimeError):
    """Raised when the Tag Name Database step does not go as expected.

    *windows* lists the windows of EA-PGM when the step stopped.
    """

    def __init__(self, message: str, windows: list[str] | None = None) -> None:
        super().__init__(message)
        self.windows = windows or []


@dataclass(frozen=True)
class Target:
    """An EA-PGM and its main frame. `project` is None if no project is open."""

    pid: int
    main: Window
    exe: Path | None
    version: tuple[int, int, int, int] | None
    folder: Path
    project: str | None
    screen: str | None

    @property
    def database(self) -> Path:
        """The working `EA_.mdb` of the open project."""
        return self.folder / "EA_.mdb"

    @property
    def lock_file(self) -> Path:
        """The lock file that Jet keeps beside `EA_.mdb` while a program has it open."""
        return self.folder / "EA_.ldb"

    def describe(self) -> str:
        project = self.project or "no project open"
        return f"C-more pid {self.pid}, window {self.main.hwnd:#x}: {project}"


def is_main(window: Window) -> bool:
    """Return whether *window* is EA-PGM's main frame (an MFC ``Afx:`` window)."""
    return window.cls.startswith("Afx:") and window.title.startswith(MAIN_TITLE)


def version_text(version: tuple[int, ...] | None) -> str:
    return ".".join(map(str, version)) if version else "unknown"


def _target(system: System, pid: int, main: Window) -> Target:
    exe = system.exe_path(pid)
    match = TITLE.match(main.title)
    return Target(
        pid=pid,
        main=main,
        exe=exe,
        version=system.file_version(exe) if exe is not None else None,
        folder=system.temp_root() / f"CMv9 ({main.hwnd:08X})",
        project=match["project"] if match else None,
        screen=match["screen"] if match else None,
    )


def find_targets(system: System) -> tuple[list[Target], list[int]]:
    """Return each EA-PGM main frame on this desktop, and the pids of EA-PGMs that show none.

    An EA-PGM on another desktop, such as the runner's hidden one, shows no main frame here.
    """
    targets: list[Target] = []
    hidden: list[int] = []
    for pid in system.ea_pgm_processes():
        mains = [w for w in system.windows(pid) if is_main(w)]
        if not mains:
            hidden.append(pid)
        targets += [_target(system, pid, main) for main in mains]
    return targets, hidden


def pids_with_project(system: System, name: str) -> list[int]:
    """Return the pid of each C-more that shows a project with the file name *name*.

    It reads the titles of the main windows on this desktop and sends no message. The title has
    the file name and not the folder. Upper and lower case count as the same.
    """
    title = re.compile(
        rf"{re.escape(MAIN_TITLE)}[^)]*\) - \[?{re.escape(name)}(?: - |\]|\Z)", re.IGNORECASE
    )
    return [
        pid
        for pid in system.ea_pgm_processes()
        if any(cls.startswith("Afx:") and title.match(text) for cls, text in system.titles(pid))
    ]


def select_target(
    system: System,
    *,
    hwnd: int | None = None,
    pid: int | None = None,
    need_project: bool = True,
) -> Target:
    """Return the one EA-PGM to work on.

    With *hwnd* or *pid*, return the main frame that matches. Without them, exactly one EA-PGM
    must show its main frame on this desktop. One that shows none does not count.

    Raises:
        TargetError: No EA-PGM matches, more than one could be meant, its file version is
            not 9.3, its working folder holds no `EA_.mdb`, or (with *need_project*) it has
            no project open. `found` lists every EA-PGM.
    """
    targets, hidden = find_targets(system)
    found = [t.describe() for t in targets] + [
        f"C-more pid {p}: no main window on this desktop" for p in hidden
    ]
    if hwnd is not None or pid is not None:
        chosen = [
            t
            for t in targets
            if (hwnd is None or t.main.hwnd == hwnd) and (pid is None or t.pid == pid)
        ]
        if len(chosen) != 1:
            wanted = " and ".join(
                part
                for part in (
                    f"window {hwnd:#x}" if hwnd is not None else "",
                    f"pid {pid}" if pid is not None else "",
                )
                if part
            )
            raise TargetError(
                f"Found {len(chosen)} C-more main windows with {wanted}. Pick one from the list.",
                found,
            )
        target = chosen[0]
    elif not targets and not hidden:
        raise TargetError("C-more is not running. Open your project in C-more first.")
    elif len(targets) > 1:
        raise TargetError(
            "More than one C-more runs. Pick one with --hwnd or --pid.",
            found,
        )
    elif not targets:
        raise TargetError(
            "C-more runs, but shows no main window on this desktop. Open your project in C-more "
            "on this desktop.",
            found,
        )
    else:
        target = targets[0]
    if target.version is None or target.version[:2] != SUPPORTED_VERSION:
        raise TargetError(
            f"{target.describe()} has the file version {version_text(target.version)}. "
            f"pycmore works only with C-more 9.03.",
            found,
        )
    if need_project and target.project is None:
        raise TargetError(f"{target.describe()}. Open a project in C-more first.", found)
    if need_project and not target.database.is_file():
        raise TargetError(
            f"{target.describe()}, but {target.database} does not exist. pycmore cannot find "
            "the project's working database.",
            found,
        )
    return target


# ---------------------------------------------------------------------------- busy


def _other_windows(system: System, target: Target) -> list[Window]:
    return [
        w
        for w in system.windows(target.pid)
        if w.hwnd != target.main.hwnd and w.cls not in IGNORED_CLASSES
    ]


def is_tooltip(window: Window) -> bool:
    """Return whether *window* is a tooltip. WinForms puts its own text around the class name
    of the Windows tooltip."""
    return window.cls == "MicrosoftWindowsTooltip" or "tooltips_class32" in window.cls


def window_reasons(system: System, target: Target, *, tooltips: bool = True) -> list[str]:
    """Return each reason why C-more is busy that its windows show.

    C-more is busy while it shows a window other than its main window, and while its main
    window is disabled. With *tooltips* False, a tooltip does not count.
    """
    reasons = []
    mains = [w for w in system.windows(target.pid) if w.hwnd == target.main.hwnd]
    if not mains:
        return [f"C-more's main window {target.main.hwnd:#x} is gone."]
    if not mains[0].enabled:
        reasons.append("C-more's main window is disabled, so a dialog is probably open.")
    for window in _other_windows(system, target):
        if not tooltips and is_tooltip(window):
            continue
        reasons.append(f"C-more shows the window {window.title!r} ({window.cls}).")
    return reasons


def busy_reasons(system: System, target: Target, *, tooltips: bool = True) -> list[str]:
    """Return each reason why C-more is busy, or an empty list if it is not.

    C-more is busy for the reasons that `window_reasons` returns, while `EA_.ldb` exists, and
    while any program holds `EA_.mdb` open.
    """
    reasons = window_reasons(system, target, tooltips=tooltips)
    if target.lock_file.exists():
        reasons.append(f"{target.lock_file.name} exists, so a program has the database open.")
    try:
        users = system.users_of(target.database)
    except OSError as exc:
        reasons.append(f"pycmore cannot tell which programs use the database: {exc}")
    else:
        for user in users:
            reasons.append(f"The process with pid {user} holds {target.database.name} open.")
    return reasons


# ---------------------------------------------------------------------------- the OK step


@dataclass
class StepTimes:
    """How long the Tag Name Database step waits, in seconds."""

    open_timeout: float = 30.0
    close_timeout: float = 30.0
    grace: float = 3.0
    press_timeout: float = 10.0
    poll: float = 0.2


@dataclass
class StepRecord:
    """What the Tag Name Database step did."""

    command: str = ""
    dialog: str = ""
    button: str = ""
    msaa_name: str | None = None
    seconds: float = 0.0
    events: list[str] = field(default_factory=list)


def send_command(system: System, target: Target, command_id: int) -> str:
    """Post the WM_COMMAND *command_id* to the target's main window and return its name.

    Raises:
        ValueError: *command_id* is not in `ALLOWED_COMMANDS`. Nothing is sent.
    """
    name = ALLOWED_COMMANDS.get(command_id)
    if name is None:
        raise ValueError(f"pycmore never sends the command {command_id} to C-more.")
    system.post_command(target.main.hwnd, command_id)
    return name


def _describe(windows: list[Window]) -> list[str]:
    return [f"{w.title!r} ({w.cls}, {w.hwnd:#x})" for w in windows]


def _ok_button(system: System, dialog: Window) -> Control:
    buttons = [
        c
        for c in system.controls(dialog.hwnd)
        if c.visible
        and c.enabled
        and c.text == "OK"
        and (c.cls.casefold() == "button" or c.cls.casefold().startswith("windowsforms10.button."))
    ]
    if len(buttons) != 1:
        raise StepError(f"The Tag Name Database shows {len(buttons)} OK buttons, not one.")
    return buttons[0]


def mark_changed(
    system: System,
    target: Target,
    times: StepTimes | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> StepRecord:
    """Open the Tag Name Database on the target and close it with OK.

    A write to `EA_.mdb` alone does not make C-more ask to save the project. Closing the Tag
    Name Database with OK does. The dialog also reads the tags again when it opens. When it
    closes with OK, C-more counts the uses of each tag again and writes the count to `Tag.Ref`.

    The step posts the command only while C-more is not busy. It accepts only a dialog
    window that appeared after the post. It presses only the OK button of that dialog, and
    only if MSAA reports it as an available, visible push button. It presses through MSAA's
    default action, and does not set the foreground window.

    Raises:
        StepError: C-more was busy, did not show the dialog, showed another window, has no
            OK button that pycmore may press, or did not close the dialog. pycmore leaves any
            window that it did not expect to you.
    """
    times = times or StepTimes()
    record = StepRecord()
    start = clock()

    def windows() -> list[Window]:
        return _other_windows(system, target)

    reasons = busy_reasons(system, target)
    if reasons:
        raise StepError(
            "C-more was busy, so pycmore did not open the Tag Name Database.",
            reasons,
        )
    before = {w.hwnd for w in system.windows(target.pid)}
    record.command = send_command(system, target, TAG_NAME_DATABASE)

    end = start + times.open_timeout
    unknown_since: dict[int, float] = {}
    dialog: Window | None = None
    while dialog is None:
        now = clock()
        shown = windows()
        found = [w for w in shown if w.title == TAG_NAME_DATABASE_TITLE and w.hwnd not in before]
        others = [w for w in shown if w not in found]
        unknown_since = {w.hwnd: unknown_since.get(w.hwnd, now) for w in others}
        late = [w for w in others if now - unknown_since[w.hwnd] >= times.grace]
        if late:
            raise StepError(
                "C-more showed a window that pycmore did not expect while the Tag Name "
                "Database opened. pycmore pressed nothing. Close the window in C-more.",
                _describe(shown),
            )
        if found and not others:
            dialog = found[0]
            break
        if now >= end:
            raise StepError(
                f"C-more did not show the Tag Name Database within {times.open_timeout} s.",
                _describe(shown),
            )
        sleep(times.poll)
    record.dialog = dialog.title
    button = _ok_button(system, dialog)
    state = system.accessible(button.hwnd)
    if state is None or state.unavailable or state.invisible or state.role != ROLE_PUSHBUTTON:
        raise StepError(
            "MSAA does not report the OK button of the Tag Name Database as an available, "
            "visible push button. pycmore pressed nothing. Press OK in C-more yourself.",
            _describe(windows()),
        )
    record.button = button.text or ""
    record.msaa_name = state.name
    if not system.default_action(button.hwnd, times.press_timeout):
        raise StepError(
            "MSAA refused to press the OK button of the Tag Name Database, or the press did not "
            "return in time and C-more may still be working on it. Look at C-more, and press "
            "OK yourself if the Tag Name Database is still open.",
            _describe(windows()),
        )
    end = clock() + times.close_timeout
    unknown_since = {}
    while True:
        now = clock()
        shown = windows()
        mains = [w for w in system.windows(target.pid) if w.hwnd == target.main.hwnd]
        if not shown and mains and mains[0].enabled:
            break
        others = [w for w in shown if w.hwnd != dialog.hwnd]
        unknown_since = {w.hwnd: unknown_since.get(w.hwnd, now) for w in others}
        if any(now - unknown_since[w.hwnd] >= times.grace for w in others):
            raise StepError(
                "C-more showed a window after pycmore pressed OK in the Tag Name Database. "
                "Read it in C-more.",
                _describe(shown),
            )
        if now >= end:
            raise StepError(
                f"The Tag Name Database did not close within {times.close_timeout} s after "
                "pycmore pressed OK.",
                _describe(shown),
            )
        sleep(times.poll)
    record.seconds = round(clock() - start, 2)
    return record


# ---------------------------------------------------------------------------- screenshot


@dataclass(frozen=True)
class Shot:
    """A screenshot that `screenshot` saved.

    `width` and `height` are the size of the saved picture. `cropped` tells whether it
    leaves out a part of the canvas. `blank` is True if every pixel of the canvas has the
    same color. `note` says why the picture may not hold exactly the screen, or is "".
    """

    path: Path
    width: int
    height: int
    cropped: bool
    blank: bool
    window: str
    note: str = ""


def mdi_windows(controls: list[Control]) -> tuple[int, list[Control]]:
    """Return the handle of EA-PGM's MDI client and the screen windows in it, the topmost
    first. *controls* are the child windows of the main frame. The handle is 0 if the main
    frame shows no MDI client."""
    clients = [c for c in controls if c.cls == "MDIClient" and c.visible]
    if not clients:
        return 0, []
    client = clients[0].hwnd
    # Enumeration lists the topmost child first.
    return client, [c for c in controls if c.parent == client and c.visible]


def below(controls: list[Control], hwnd: int) -> list[Control]:
    """Return the windows of *controls* that are inside the window *hwnd*, at any depth."""
    inside = {hwnd}
    found = []
    for control in controls:  # A parent is listed before its children.
        if control.parent in inside:
            inside.add(control.hwnd)
            found.append(control)
    return found


def canvas_in(controls: list[Control], frame: Control) -> Control | None:
    """Return the largest visible Qt window inside the screen window *frame*, or None."""

    def area(c: Control) -> int:
        return (c.rect[2] - c.rect[0]) * (c.rect[3] - c.rect[1])

    qt = [c for c in below(controls, frame.hwnd) if c.visible and c.cls.startswith("Qt")]
    return max(qt, key=area) if qt else None


def canvas(system: System, target: Target) -> tuple[int, str]:
    """Return the handle and title of the window that shows the open screen.

    The canvas is a Qt window inside the topmost window of EA-PGM's MDI client. If no Qt
    window is there, the topmost MDI child itself is returned.

    Raises:
        TargetError: EA-PGM shows no screen.
    """
    controls = system.controls(target.main.hwnd)
    _, frames = mdi_windows(controls)
    if not frames:
        raise TargetError(f"{target.describe()} shows no screen.")
    found = canvas_in(controls, frames[0]) or frames[0]
    return found.hwnd, frames[0].text or ""


def screenshot(system: System, target: Target, path: Path, *, full: bool = False) -> Shot:
    """Save a PNG of the screen that EA-PGM shows to *path* and return what was saved.

    The picture leaves out the grey area around the screen if `screen_area` finds the
    screen. With *full*, or if it does not, the picture holds the whole canvas.

    The capture uses PrintWindow, so it works while EA-PGM is behind other windows.

    Raises:
        TargetError: EA-PGM shows no screen, or Windows could not capture it.
    """
    hwnd, title = canvas(system, target)
    capture = system.capture(hwnd)
    if capture is None:
        raise TargetError(f"Windows could not capture the screen of {target.describe()}.")
    return save_capture(capture, title, path, full=full)


def save_capture(capture: Capture, title: str, path: Path, *, full: bool, note: str = "") -> Shot:
    """Save *capture*, a capture of the canvas, to *path* as `screenshot` does.

    *title* is the title of the screen window that the canvas belongs to. The note of the
    result starts with *note*.
    """
    blank = is_blank(capture)
    saved = capture
    if not full and not blank:
        area = screen_area(capture)
        note = f"{note} {area.note}".strip()
        saved = crop(capture, area.width, area.height)
    path.write_bytes(png(saved))
    cropped = (saved.width, saved.height) != (capture.width, capture.height)
    return Shot(path, saved.width, saved.height, cropped, blank, title, note)
