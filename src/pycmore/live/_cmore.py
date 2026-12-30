"""Find the EA-PGM that has a project open, tell whether it is busy, and drive its one dialog.

EA-PGM here also means EA1-PGM, the program of C-more Micro. `_editors.py` has the differences between
the programs.

Every function takes a `System`, so the tests can pass a fake. Nothing here writes to the
project's database. The commands that this module sends open the Tag Name Database and, in C-more
Micro, Project Option. The only button that it presses is the OK of those dialogs. It sends a command
only to a program in which `push` works. `_screens.py` switches between the project's screens.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path

from ._editors import CM5, EDITORS, Dialog, Editor, closest_editor, program_name
from ._screenshot import crop, is_blank, png, screen_area
from ._win32 import (
    ROLE_PUSHBUTTON,
    Accessible,
    Capture,
    Control,
    NoAnswer,
    System,
    Window,
    WindowGone,
)

TAG_NAME_DATABASE_TITLE = "Tag Name Database"
#: Windows of these classes belong to Windows' input indicator, not to EA-PGM.
IGNORED_CLASSES = frozenset({"UAC_InputIndicatorOverlayWnd", "UAC Input Indicator"})

#: The first of the reasons in `reasons_in` if C-more does not answer.
NO_ANSWER = "C-more does not answer. Wait until it does."

#: The main frame's title with a project open, in each program:
#: ``C-more HMI (Ver9.03) - [probe.cmpv - #1 Screen 1]``.
TITLE = re.compile(
    rf"^(?:{'|'.join(re.escape(e.title_start) for e in EDITORS.values())})[^)]*\) - "
    r"\[(?P<project>.+?) - (?P<screen>#.*)\]\Z"
)


class TargetError(RuntimeError):
    """Raised when no single EA-PGM with an open project can be the target.

    *found* lists what the search found, one line for each EA-PGM.
    """

    def __init__(self, message: str, found: list[str] | None = None) -> None:
        super().__init__(message)
        self.found = found or []


class StepError(RuntimeError):
    """Raised when an OK step, in the Tag Name Database or in Project Option, does not go as expected.

    *windows* lists the windows of EA-PGM when the step stopped.
    """

    def __init__(self, message: str, windows: list[str] | None = None) -> None:
        super().__init__(message)
        self.windows = windows or []


@dataclass(frozen=True)
class Target:
    """An EA-PGM and its main frame. `project` is None if no project is open."""

    editor: Editor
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
        return f"{self.editor.product} pid {self.pid}, window {self.main.hwnd:#x}: {project}"


def _editor_shown(window: Window) -> Editor | None:
    """Return the program whose main frame (an MFC ``Afx:`` window) is *window*, or None."""
    if not window.cls.startswith("Afx:") or window.title is None:
        return None
    return next((e for e in EDITORS.values() if e.shows(window.title)), None)


def is_main(window: Window) -> bool:
    """Return whether *window* is the main frame of an EA-PGM."""
    return _editor_shown(window) is not None


def version_text(version: tuple[int, ...] | None) -> str:
    return ".".join(map(str, version)) if version else "unknown"


def _target(system: System, pid: int, main: Window, editor: Editor) -> Target:
    exe = system.exe_path(pid)
    match = TITLE.match(main.title or "")
    return Target(
        editor=editor,
        pid=pid,
        main=main,
        exe=exe,
        version=system.file_version(exe) if exe is not None else None,
        folder=system.temp_root() / f"{editor.folder} ({main.hwnd:08X})",
        project=match["project"] if match else None,
        screen=match["screen"] if match else None,
    )


def find_targets(system: System) -> tuple[list[Target], list[int], dict[int, list[int]]]:
    """Return each EA-PGM main frame on this desktop, the pids of EA-PGMs that show none, and the
    EA-PGMs that do not answer. The last is a dict from the pid to the handles of the windows that
    can be the main frame.

    An EA-PGM on another desktop, such as the runner's hidden one, shows no main frame here. If an
    EA-PGM does not answer, pycmore cannot tell whether one of its windows is the main frame.
    """
    targets: list[Target] = []
    hidden: list[int] = []
    silent: dict[int, list[int]] = {}
    for pid in system.ea_pgm_processes():
        windows = system.windows(pid)
        mains = [(w, editor) for w in windows if (editor := _editor_shown(w))]
        unread = [w.hwnd for w in windows if w.cls.startswith("Afx:") and w.title is None]
        if not mains and unread:
            silent[pid] = unread
        elif not mains:
            hidden.append(pid)
        targets += [_target(system, pid, main, editor) for main, editor in mains]
    return targets, hidden, silent


def _editor_of(system: System, pid: int) -> Editor:
    """Return the program that *pid* runs, from its file. It asks no window."""
    exe = system.exe_path(pid)
    return closest_editor(exe, system.file_version(exe) if exe is not None else None)


def _candidates(
    system: System,
    targets: list[Target],
    silent: dict[int, list[int]],
    editors: Collection[Editor],
) -> tuple[list[Target], dict[int, list[int]]]:
    """Return those of *targets* and *silent* that run a program of *editors*.

    If there is none, return the first of *targets*, so that a command can name the program that is
    open. If *targets* is empty too, return *silent*.
    """
    wanted = [t for t in targets if t.editor in editors]
    unread = {pid: hwnds for pid, hwnds in silent.items() if _editor_of(system, pid) in editors}
    if wanted or unread:
        return wanted, unread
    return targets[:1], {} if targets else silent


def pids_with_project(system: System, name: str) -> list[int]:
    """Return the pid of each C-more for CM5 that shows a project with the file name *name*.

    It reads the titles of the main windows on this desktop and sends no message. The title has
    the file name and not the folder. Upper and lower case count as the same.
    """
    title = re.compile(
        rf"{re.escape(CM5.title_start)}[^)]*\) - \[?{re.escape(name)}(?: - |\]|\Z)", re.IGNORECASE
    )
    return [
        pid
        for pid in system.ea_pgm_processes()
        if any(cls.startswith("Afx:") and title.match(text) for cls, text in system.titles(pid))
    ]


def pids_shown(system: System, editor: Editor) -> list[int]:
    """Return the pid of each *editor* that a person can have open, with or without a project.

    That is one that shows a window on this desktop, and each one of another Windows session, such as that of another
    user. pycmore sees no window of another session. This function sends no message, so it also finds a program that
    does not answer.

    A program of this session without a visible window does not count, because that of the runner is on a hidden
    desktop. pycmore cannot tell it from a program that has just started and shows no window yet.

    Raises:
        OSError: Windows does not say which programs run, in which session one is, or which windows there are.
    """
    return [
        pid
        for pid, name in system.programs().items()
        if name == program_name(editor.exe)
        and (not system.in_this_session(pid) or system.titles(pid))
    ]


def select_target(
    system: System,
    *,
    hwnd: int | None = None,
    pid: int | None = None,
    need_project: bool = True,
    editors: Collection[Editor] = tuple(EDITORS.values()),
) -> Target:
    """Return the one EA-PGM to work on.

    With *hwnd* or *pid*, return the main frame that matches, in any program. Without them, exactly
    one EA-PGM of *editors* must show its main frame on this desktop. One that shows none does not
    count. One that does not answer counts, because pycmore cannot tell whether it shows a main
    frame. If only other programs are open, return the first of them. The caller refuses it.

    Raises:
        TargetError: No EA-PGM matches, more than one could be meant, one that could be meant does
            not answer, pycmore does not support its file version, its working folder holds no
            `EA_.mdb`, or (with *need_project*) it has no project open. `found` lists every EA-PGM.
    """
    targets, hidden, silent = find_targets(system)
    found = [t.describe() for t in targets]
    found += [
        f"{_editor_of(system, p).product} pid {p}: no main window on this desktop" for p in hidden
    ]
    found += [
        f"{_editor_of(system, p).product} pid {p}, window {h:#x}: does not answer"
        for p, hwnds in silent.items()
        for h in hwnds
    ]
    if hwnd is None and pid is None:
        targets, silent = _candidates(system, targets, silent, editors)
    unread = [
        p
        for p, hwnds in silent.items()
        if (pid is None or p == pid) and (hwnd is None or hwnd in hwnds)
    ]
    if unread:
        others = " Or pick another C-more with --hwnd or --pid." if targets and not hwnd else ""
        raise TargetError(
            f"{_editor_of(system, unread[0]).product} pid {unread[0]} does not answer. Wait until it does, then "
            f"run the command again.{others if pid is None else ''}",
            found,
        )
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
    if target.version is None or target.version[:2] != target.editor.version:
        raise TargetError(
            f"{target.describe()} has the file version {version_text(target.version)}. "
            f"pycmore works only with {target.editor.full_name}.",
            found,
        )
    if need_project and target.project is None:
        editor = target.editor if target.editor in editors else next(iter(editors))
        raise TargetError(
            f"{target.describe()}. Open a project in {editor.full_name} first.", found
        )
    if need_project and not target.database.is_file():
        raise TargetError(
            f"{target.describe()}, but {target.database} does not exist. pycmore cannot find "
            "the project's working database.",
            found,
        )
    return target


# ---------------------------------------------------------------------------- busy


def _others(windows: list[Window], target: Target) -> list[Window]:
    ignored = IGNORED_CLASSES | target.editor.ignored_classes
    return [w for w in windows if w.hwnd != target.main.hwnd and w.cls not in ignored]


def _title(window: Window) -> str:
    """Return the title of *window* in quotes, or words that say that pycmore could not read it."""
    return (
        "with a title that pycmore could not read" if window.title is None else repr(window.title)
    )


def is_tooltip(window: Window) -> bool:
    """Return whether *window* is a tooltip. WinForms puts its own text around the class name
    of the Windows tooltip. `THintWindow` is the tooltip of C-more Micro."""
    return window.cls in ("MicrosoftWindowsTooltip", "THintWindow") or (
        "tooltips_class32" in window.cls
    )


def window_reasons(system: System, target: Target, *, tooltips: bool = True) -> list[str]:
    """Return each reason why C-more is busy that its windows show.

    C-more is busy while it shows a window other than its main window, and while its main
    window is disabled. A C-more that does not answer counts as busy too, because pycmore cannot
    tell what it does. With *tooltips* False, a tooltip does not count.
    """
    return reasons_in(system.windows(target.pid), target, tooltips=tooltips)


def reasons_in(windows: list[Window], target: Target, *, tooltips: bool = True) -> list[str]:
    """Return what `window_reasons` returns, for the top-level windows *windows* of C-more."""
    reasons = []
    mains = [w for w in windows if w.hwnd == target.main.hwnd]
    if not mains:
        return [f"C-more does not show its main window {target.main.hwnd:#x}."]
    if any(w.title is None for w in [*mains, *_others(windows, target)]):
        reasons.append(NO_ANSWER)
    if not mains[0].enabled:
        reasons.append("C-more's main window is disabled, so a dialog is probably open.")
    for window in _others(windows, target):
        if not tooltips and is_tooltip(window):
            continue
        reasons.append(f"C-more shows the window {_title(window)} ({window.cls}).")
    return reasons


def busy_reasons(system: System, target: Target, *, tooltips: bool = True) -> list[str]:
    """Return each reason why C-more is busy, or an empty list if it is not.

    C-more is busy for the reasons that `window_reasons` returns, while `EA_.ldb` exists, and
    while any program holds `EA_.mdb` open.
    """
    return window_reasons(system, target, tooltips=tooltips) + database_reasons(system, target)


def database_reasons(system: System, target: Target) -> list[str]:
    """Return each reason why C-more is busy that its database shows. It asks no window."""
    reasons = []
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


def tag_database_dialog(editor: Editor) -> Dialog:
    """Return the Tag Name Database of *editor*."""
    title = TAG_NAME_DATABASE_TITLE
    return Dialog(editor.tag_name_database, title, f"the {title}", "tag_name_database")


@dataclass
class StepTimes:
    """How long an OK step waits, in seconds."""

    open_timeout: float = 30.0
    close_timeout: float = 30.0
    grace: float = 3.0
    press_timeout: float = 10.0
    poll: float = 0.2


@dataclass
class StepRecord:
    """What an OK step did."""

    command: str = ""
    dialog: str = ""
    button: str = ""
    msaa_name: str | None = None
    seconds: float = 0.0
    events: list[str] = field(default_factory=list)


def send_command(system: System, target: Target, command_id: int) -> str:
    """Post the WM_COMMAND *command_id* to the target's main window and return its name.

    Raises:
        ValueError: *command_id* opens neither the Tag Name Database nor the `save_dialog` of the
            program. Nothing is sent.
    """
    editor = target.editor
    dialogs = [tag_database_dialog(editor), editor.save_dialog]
    titles = {d.command: d.title for d in dialogs if d is not None}
    if command_id not in titles:
        raise ValueError(f"pycmore never sends the command {command_id} to {editor.product}.")
    system.post_command(target.main.hwnd, command_id)
    return titles[command_id]


def _capital(name: str) -> str:
    """Return *name* for the start of a sentence."""
    return name[0].upper() + name[1:]


def _describe(windows: list[Window]) -> list[str]:
    return [f"{_title(w)} ({w.cls}, {w.hwnd:#x})" for w in windows]


def _ok_button(
    system: System, dialog: Window, editor: Editor, name: str
) -> tuple[Control, Accessible | None]:
    """Return the OK button of *dialog*, a window of *editor*, and what MSAA reports for it.

    Raises:
        StepError: *dialog*, which a message calls *name*, does not show exactly one OK button.
        NoAnswer: C-more does not answer.
        WindowGone: *dialog* or one of its buttons is gone.
    """
    buttons = [
        c
        for c in system.controls(dialog.hwnd)
        if c.visible
        and c.enabled
        and (c.cls.casefold() == "button" or c.cls.casefold().startswith(editor.button_class))
        and system.text(c.hwnd) == "OK"
    ]
    if len(buttons) != 1:
        raise StepError(
            f"{_capital(name)} shows {len(buttons)} OK buttons, not one. pycmore pressed nothing. "
            f"Close {name} in C-more.",
            _describe([dialog]),
        )
    return buttons[0], system.accessible(buttons[0].hwnd)


#: What `_settings` returns: the handle, the state, the text and the check of each control.
Settings = list[tuple[int, bool, bool, str, int]]


class _Unreadable(Exception):
    """Raised if MSAA does not report a control of a dialog whose settings pycmore reads."""


def _settings(system: System, dialog: Window) -> Settings:
    """Return what the controls of *dialog* show, to tell whether a user changed a setting.

    Raises:
        NoAnswer: C-more does not answer.
        WindowGone: *dialog* or one of its controls is gone.
        _Unreadable: MSAA does not report a control. It could be a check box that is checked.
    """
    found = []
    for c in system.controls(dialog.hwnd):
        state = system.accessible(c.hwnd)
        if state is None:
            raise _Unreadable
        found.append((c.hwnd, c.visible, c.enabled, system.text(c.hwnd), state.check))
    return found


def mark_changed(
    system: System,
    target: Target,
    times: StepTimes | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    dialog: Dialog | None = None,
) -> StepRecord:
    """Open *dialog* on the target and close it with OK. Without *dialog*, open the Tag Name Database.

    A write to `EA_.mdb` alone does not make C-more ask to save the project. Closing the Tag
    Name Database with OK does, but not in C-more Micro. There, the OK of `Editor.save_dialog`
    does. The Tag Name Database also reads the tags again when it opens. When it closes with OK,
    C-more counts the uses of each tag again and writes the count to `Tag.Ref`.

    The step posts the command only while C-more is not busy. It accepts only a dialog
    window that appeared after the post. It presses only the OK button of that dialog, and
    only if MSAA reports it as an available, visible push button. It presses through MSAA's
    default action, and does not set the foreground window.

    If the dialog has `settings`, a user could change one while it is open, and OK would store it. So
    the step reads the settings when the dialog appears, and again just before the press. If they
    differ, or if another window appears in between, it presses nothing. In the step with such a dialog,
    a tooltip does not count as a window, because the mouse can rest where the dialog opens.

    Raises:
        StepError: C-more was busy, did not show the dialog, showed another window, has no
            OK button that pycmore may press, or did not close the dialog. A user may have changed
            a setting in the dialog. pycmore leaves any window that it did not expect to you.
    """
    times = times or StepTimes()
    opened = dialog or tag_database_dialog(target.editor)
    name = opened.name
    record = StepRecord()
    start = clock()

    def others_in(every: list[Window]) -> list[Window]:
        """Return the windows in *every* that count, besides the main window."""
        shown = _others(every, target)
        return [w for w in shown if not (opened.settings and is_tooltip(w))]

    def windows() -> list[Window]:
        return others_in(system.windows(target.pid))

    # C-more can stop answering for a moment, also right after pycmore wrote to its database.
    while (reasons := busy_reasons(system, target, tooltips=not opened.settings)) == [NO_ANSWER]:
        if clock() >= start + times.open_timeout:
            raise StepError(
                f"C-more did not answer within {times.open_timeout} s, so pycmore did not open "
                f"{name}.",
                reasons,
            )
        sleep(times.poll)
    if reasons:
        raise StepError(
            f"C-more was busy, so pycmore did not open {name}.",
            reasons,
        )
    before = {w.hwnd for w in system.windows(target.pid)}
    record.command = send_command(system, target, opened.command)

    end = clock() + times.open_timeout
    unknown_since: dict[int, float] = {}
    seen: Window | None = None  # The dialog, if it has settings.
    settings: Settings | None = None

    def in_use(what: str) -> StepError:
        return StepError(
            f"{what} while {name} was open. Somebody may be using it, so pycmore pressed nothing. "
            f"Finish {name} in C-more yourself. OK stores what it shows, and Cancel stores nothing.",
            _describe(windows()),
        )

    def closed() -> StepError:
        return StepError(
            f"{_capital(name)} closed before pycmore pressed OK.", _describe(windows())
        )

    def check_alone(shown: list[Window], hwnd: int) -> None:
        """Raise StepError unless the dialog *hwnd* is the only window in *shown*."""
        if all(w.hwnd != hwnd for w in shown):
            raise closed()
        if len(shown) > 1:
            raise in_use("C-more showed another window")

    while True:
        now = clock()
        every = system.windows(target.pid)
        shown = others_in(every)
        found = [w for w in shown if w.title == opened.title and w.hwnd not in before]
        others = [w for w in shown if w not in found]
        if opened.settings and found and seen is None:
            seen = found[0]
        if seen:
            check_alone(shown, seen.hwnd)
        # A window without a title did not answer yet. It can be the dialog.
        unknown = [w for w in others if w.title is not None]
        unknown_since = {w.hwnd: unknown_since.get(w.hwnd, now) for w in unknown}
        late = [w for w in unknown if now - unknown_since[w.hwnd] >= times.grace]
        if late:
            raise StepError(
                f"C-more showed a window that pycmore did not expect while {name} "
                "opened. pycmore pressed nothing. Close the window in C-more.",
                _describe(shown),
            )
        silent = any(w.title is None for w in every)
        unreadable = False
        if found and not others:
            window = found[0]
            try:
                if seen and settings is None:
                    settings = _settings(system, window)
                button, state = _ok_button(system, window, target.editor, name)
                if seen:
                    last = _settings(system, window)
                    check_alone(windows(), seen.hwnd)
                    if last != settings:
                        raise in_use("A setting changed")
                break
            except NoAnswer:
                silent = True
            except _Unreadable:
                unreadable = True
            except WindowGone as err:
                # The dialog can still be there if only a button is gone. Then look again.
                if not system.exists(window.hwnd):
                    raise closed() from err
        if now >= end and unreadable:
            raise StepError(
                f"pycmore could not read every setting in {name}, so it pressed nothing. Look at "
                f"{name} in C-more, and close it with OK yourself.",
                _describe(shown),
            )
        if now >= end:
            did = "finish opening" if found else "show"
            did = "answer" if silent else f"{did} {name}"
            raise StepError(
                f"C-more did not {did} within {times.open_timeout} s. pycmore pressed nothing. If "
                f"{name} opens, press OK in it yourself.",
                _describe(shown),
            )
        sleep(times.poll)
    record.dialog = window.title or ""
    if state is None or state.unavailable or state.invisible or state.role != ROLE_PUSHBUTTON:
        raise StepError(
            f"MSAA does not report the OK button of {name} as an available, "
            "visible push button. pycmore pressed nothing. Press OK in C-more yourself.",
            _describe(windows()),
        )
    record.button = "OK"
    record.msaa_name = state.name
    if not system.default_action(button.hwnd, times.press_timeout):
        raise StepError(
            f"MSAA refused to press the OK button of {name}, or the press did not "
            "return in time and C-more may still be working on it. Look at C-more, and press "
            f"OK yourself if {name} is still open.",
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
        others = [w for w in shown if w.hwnd != window.hwnd]
        unknown_since = {w.hwnd: unknown_since.get(w.hwnd, now) for w in others}
        if any(now - unknown_since[w.hwnd] >= times.grace for w in others):
            raise StepError(
                f"C-more showed a window after pycmore pressed OK in {name}. Read it in C-more.",
                _describe(shown),
            )
        if now >= end:
            raise StepError(
                f"{_capital(name)} did not close within {times.close_timeout} s after "
                f"pycmore pressed OK. Look at C-more, and close {name} if it is still open.",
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
        NoAnswer: EA-PGM does not answer.
        WindowGone: EA-PGM closed the window of the screen during the read.
    """
    controls = system.controls(target.main.hwnd)
    _, frames = mdi_windows(controls)
    if not frames:
        raise TargetError(f"{target.describe()} shows no screen.")
    found = canvas_in(controls, frames[0]) or frames[0]
    return found.hwnd, system.text(frames[0].hwnd)


def screenshot(system: System, target: Target, path: Path, *, full: bool = False) -> Shot:
    """Save a PNG of the screen that EA-PGM shows to *path* and return what was saved.

    The picture leaves out the grey area around the screen if `screen_area` finds the
    screen. With *full*, or if it does not, the picture holds the whole canvas.

    The capture uses PrintWindow, so it works while EA-PGM is behind other windows.

    Raises:
        TargetError: EA-PGM shows no screen or does not answer, or Windows could not capture the
            screen.
    """
    try:
        hwnd, title = canvas(system, target)
        capture = system.capture(hwnd)
    except NoAnswer as err:
        raise TargetError(
            "C-more does not answer. Wait until it does, then run the command again."
        ) from err
    except WindowGone as err:
        raise TargetError(
            "C-more closed the window of the screen before pycmore had the picture. Run the "
            "command again."
        ) from err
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
