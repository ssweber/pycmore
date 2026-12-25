"""Drive an EA-PGM on a hidden desktop: start, open, save as and close.

``_hidden`` starts EA-PGM and has the rules about what may be sent to it. ``Session`` decides
which window to wait for and which button to press. ``devtools/cmore_runner.py`` extends it
for the runner, which answers more dialogs and records more.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Generic, TypeVar

from ._hidden import (
    CLOSE_PROJECT,
    CM5,
    OPEN_PROJECT,
    SAVE_PROJECT_AS,
    Control,
    DesktopT,
    Editor,
    Window,
    is_class,
)

T = TypeVar("T")

# The main frame's title with no project open. The version prompt and the "Save changes"
# prompt have the same title, so pycmore tells them apart by class and by text.
MAIN_TITLE = CM5.title

# Live runs found windows of these two classes in EA-PGM's process in every step. The class
# names are those of Windows' input indicator, not of EA-PGM, so pycmore ignores them.
_IGNORED_CLASSES = frozenset({"UAC_InputIndicatorOverlayWnd", "UAC Input Indicator"})

# The file name box of the Open and Save As dialogs: an ``Edit`` inside the combo box 1148.
# The Open dialog gives the edit the id 1148, and the Save As dialog gives it 1001. The two dialogs
# of EA1-PGM have the older layout of Windows, where a plain ``Edit`` has the id 1152.
_FILE_NAME_IDS = (1148, 1001, 1152)


class RunnerError(RuntimeError):
    """Raised when a session cannot go on. The runner raises it for its own errors too.

    *dump* is the file that ``Session.dump`` wrote when the session stopped, or None.
    """

    def __init__(self, message: str, dump: Path | None = None) -> None:
        super().__init__(message)
        self.dump = dump


class UnexpectedWindowError(RunnerError):
    """Raised when EA-PGM shows a window that pycmore does not know."""


class StepTimeoutError(RunnerError):
    """Raised when a step does not finish within its timeout."""


@dataclass(frozen=True)
class Prompt:
    """A dialog that EA-PGM shows, and the button that pycmore presses in it.

    The dialog matches if its title starts with *title* (or equals it, if *exact*), its class
    is *cls* (any class if None), and, if *text* is set, one of its controls has a text that
    starts with *text*. *button* is the text of the button to press. If the dialog does not show
    that button, pycmore presses *other_button*. If *button* is None, the dialog is a progress
    window, and pycmore waits for it to close.
    """

    name: str
    title: str
    button: str | None
    cls: str | None = "#32770"
    exact: bool = False
    text: str | None = None
    other_button: str | None = None

    def matches(self, window: Window, texts: Callable[[], list[str]]) -> bool:
        if self.cls is not None and window.cls != self.cls:
            return False
        if self.exact and window.title != self.title:
            return False
        if not self.exact and not window.title.startswith(self.title):
            return False
        return self.text is None or any(t.startswith(self.text) for t in texts())


# Its title is "Start a Project : Version 9.03 ". If you open a project while it is up, the
# Property List stays empty for the whole session, so pycmore cancels it first. C-more shows the page
# that the user chose last. The page "Read From Panel" has the button "Close" instead of "Cancel".
START_A_PROJECT = Prompt("Start a Project", "Start a Project", "Cancel", other_button="Close")
# A WebView2 window. Live runs in December 2026 did not show it. The spike closed it with its
# "Close" button.
WHATS_NEW = Prompt("What's New", "What's New", "Close", cls=None)
# "This project was created with an older version (Ver6.52). Upgrade to ..."
OLDER_VERSION = Prompt(
    "Older version",
    MAIN_TITLE,
    "OK",
    exact=True,
    text="This project was created with an older version",
)
PROJECT_CONVERSION = Prompt("Project Conversion", "Project Conversion", "OK")
PANEL_RESOLUTION = Prompt("Panel Resolution Difference", "Panel Resolution Difference", "OK")
PROJECT_READING = Prompt("Project Reading", "Project Reading", None)
# Its title is "EA9 to CM5 Ver9 Conversion Results" for an EA9 project.
CONVERSION_RESULTS = Prompt("Conversion Results", "EA9 to CM5 Ver9 Conversion Results", "OK")
# "All objects have been converted from EA9 to CM5 Ver9. Would you like to check the conversion
# results?" C-more shows it instead of Conversion Results if it has nothing to report.
ALL_CONVERTED = Prompt(
    "All objects converted", MAIN_TITLE, "&No", exact=True, text="All objects have been converted"
)
SAVE_CHANGES = Prompt("Save changes", MAIN_TITLE, "&No", exact=True, text="Save changes to")

STARTUP_PROMPTS = (WHATS_NEW,)
OPEN_PROMPTS = (
    WHATS_NEW,
    OLDER_VERSION,
    PROJECT_CONVERSION,
    PANEL_RESOLUTION,
    PROJECT_READING,
    CONVERSION_RESULTS,
    ALL_CONVERTED,
)
SAVE_PROMPTS = (WHATS_NEW, PROJECT_READING)
CLOSE_PROMPTS = (WHATS_NEW, SAVE_CHANGES)


def is_main(window: Window, editor: Editor = CM5) -> bool:
    """Return whether *window* is EA-PGM's main frame (an MFC ``Afx:`` window)."""
    return window.cls.startswith("Afx:") and window.title.startswith(editor.title)


def main_title_for(file_name: str, editor: Editor = CM5) -> str:
    """Return the start of the main frame's title while the project *file_name* is open.

    The title goes on with the screen: ``C-more HMI (Ver9.03) - [base_T4W.cmpv - #1 Screen 1]``.
    """
    return f"{editor.open_title} - [{file_name} - "


@dataclass
class Settings:
    """How long a session waits.

    *timeout* is the longest that one step may take. A window that pycmore does not know
    stops the session once it has been up for *grace* seconds. EA-PGM shows some windows only
    for a moment. Live runs saw a WinForms window with no title for a few seconds after a
    project opened. *poll* is the time between two looks at the windows. *press_timeout* is how
    long a button may take to answer a press.

    A user can turn "Start a Project" off in C-more. So a session starts without that dialog once
    the main frame has been enabled for *no_dialog* seconds with no other window. In live runs
    of 9.03 and 6.80 with the dialog, the main frame was disabled until pycmore pressed Cancel.
    Only tests with a fake cover a start without the dialog.
    """

    timeout: float = 120.0
    grace: float = 10.0
    poll: float = 0.25
    press_timeout: float = 5.0
    no_dialog: float = 5.0


SettingsT = TypeVar("SettingsT", bound=Settings)


@dataclass
class Session(Generic[DesktopT, SettingsT]):
    """One EA-PGM on the hidden desktop, and what pycmore has done with it.

    *out* is the folder where ``dump`` writes. If *record* is True, the session calls ``dump`` at
    each step, and not only when it stops. *main* is the main frame, once it has appeared.
    *answered* lists each button that the session pressed.
    """

    desktop: DesktopT
    pid: int
    out: Path
    settings: SettingsT
    record: bool = False
    editor: Editor = CM5
    main: Window | None = None
    answered: list[dict[str, Any]] = field(default_factory=list)

    def prompts(self) -> dict[str, tuple[Prompt, ...]]:
        """Return the prompts that the session answers when it opens, saves and closes."""
        return {"open": OPEN_PROMPTS, "save": SAVE_PROMPTS, "close": CLOSE_PROMPTS}

    # ------------------------------------------------------------------ dumps

    def dump(self, label: str) -> Path | None:
        """Save a picture of one window as ``label.png`` in the out folder.

        It is the first dialog that is enabled, or else another dialog, or else the main frame.
        Return the path of the picture, or None if EA-PGM shows no window or did not draw it.
        """
        windows = self._shown()
        if not windows:
            return None
        window = min(windows, key=lambda w: (is_main(w, self.editor), not w.enabled))
        path = self.out / f"{label}.png"
        return path if self.desktop.screenshot(window.hwnd, path) else None

    def _maybe_dump(self, label: str) -> None:
        if self.record:
            self.dump(label)

    def _fail(self, error: type[RunnerError], message: str, label: str) -> RunnerError:
        try:
            path = self.dump(label)
        except Exception as exc:  # The dump is a help. The error is what matters.
            path = None
            message += f" pycmore could not dump the windows: {exc}"
        return error(message, path)

    def _unexpected(self, step: str, window: Window) -> RunnerError:
        """Return the error for *window*, which pycmore does not know."""
        text = " | ".join(self._texts(window.hwnd)())[:300]
        return self._fail(
            UnexpectedWindowError,
            f"C-more showed a window that pycmore does not know: {window.title!r}. "
            f"Its text is: {text!r}.",
            f"{step}_unexpected",
        )

    # ------------------------------------------------------------------ waiting

    def _windows(self) -> list[Window]:
        if not self.desktop.alive(self.pid):
            raise RunnerError(f"EA-PGM (pid {self.pid}) has ended.")
        return self._shown()

    def _shown(self) -> list[Window]:
        """Return the windows of EA-PGM, without those that pycmore ignores."""
        ignored = _IGNORED_CLASSES | self.editor.ignored_classes
        return [w for w in self.desktop.windows(self.pid) if w.cls not in ignored]

    def _texts(self, hwnd: int) -> Callable[[], list[str]]:
        def read() -> list[str]:
            return [c.text for c in self.desktop.controls(hwnd) if c.visible and c.text]

        return read

    def settle(
        self,
        step: str,
        prompts: tuple[Prompt, ...],
        *,
        target: Callable[[Window], bool] | None = None,
        finished: Callable[[Window], bool] | None = None,
        background: Callable[[Window], bool] | None = None,
    ) -> Window:
        """Answer *prompts* until the step is over, and return the window that ends it.

        With *target*, the step is over when a window matches *target* and no prompt is up,
        not even a progress window. That window is returned. Without *target*, the step is over
        when the main frame is the only window and *finished* returns True for it. The main
        frame is returned.

        A window that matches *background* may stay up during the step. The session does not
        answer it, and it does not keep the step from ending. A database window, such as the
        Event Manager, stays up in this way while its Import dialog is open.

        Raise UnexpectedWindowError if a window that is neither the main frame, the target, a
        background window nor one of *prompts* stays up for ``grace`` seconds. The session
        presses nothing while such a window is up. Raise StepTimeoutError if the step is not
        over within ``timeout`` seconds.
        """

        def matches(window: Window) -> bool:
            return target is not None and target(window)

        def done(windows: list[Window]) -> Window | None:
            found = [w for w in windows if matches(w)]
            if found:
                return found[0]
            if (
                target is None
                and self.main is not None
                and any(is_main(w, self.editor) for w in windows)
                and (finished is None or finished(self.main))
            ):
                return self.main
            return None

        def allowed(window: Window) -> bool:
            return matches(window) or (background is not None and background(window))

        return self.watch(step, prompts, done, allowed=allowed)

    def watch(
        self,
        step: str,
        prompts: tuple[Prompt, ...],
        done: Callable[[list[Window]], T | None],
        *,
        allowed: Callable[[Window], bool],
        steady: Callable[[T], float] = lambda _: 0.0,
    ) -> T:
        """Answer *prompts* until *done* returns something other than None, and return that.

        At each poll, once no prompt is up, the session calls *done* with every window of
        EA-PGM. A window that matches *allowed* may stay up: it is neither a prompt nor a
        window that pycmore does not know.

        *steady* returns for how many seconds *done* must go on returning a result before this
        one counts. Only the waits between the polls count, because a poll takes long when
        EA-PGM is slow to answer. The time starts again after a poll with a prompt, with a window
        that pycmore does not know, or with None from *done*.

        Raise UnexpectedWindowError if a window that is neither the main frame, an allowed
        window nor one of *prompts* stays up for ``grace`` seconds. The session presses nothing
        while such a window is up. Raise StepTimeoutError if there is no result that
        counts within ``timeout`` seconds. The main frame has an empty title while EA-PGM is too
        busy to answer. The session waits then, and does nothing.
        """
        settings = self.settings
        end = time.monotonic() + settings.timeout
        unknown_since: dict[int, float] = {}
        done_for: float | None = None
        waited = 0.0  # The length of the wait before this poll
        while True:
            windows = self._windows()
            now = time.monotonic()
            mains = [w for w in windows if is_main(w, self.editor)]
            if mains:
                self.main = mains[0]
            others = [w for w in windows if not is_main(w, self.editor) and not allowed(w)]
            known: list[tuple[Window, Prompt]] = []
            unknown: list[Window] = []
            for window in others:
                prompt = next(
                    (p for p in prompts if p.matches(window, self._texts(window.hwnd))), None
                )
                if prompt is None:
                    unknown.append(window)
                else:
                    known.append((window, prompt))
            # A main frame that is too busy to answer has no title here. It is no dialog, so only
            # *timeout* ends the wait for it.
            silent = [w for w in unknown if self._is_silent_main(w)]
            asked = [w for w in unknown if w not in silent]
            unknown_since = {w.hwnd: unknown_since.get(w.hwnd, now) for w in asked}
            for window in asked:
                if now - unknown_since[window.hwnd] >= settings.grace:
                    raise self._unexpected(step, window)
            result: T | None = None
            if not unknown:
                to_answer = [(w, p) for w, p in known if p.button is not None]
                if to_answer:
                    self.answer(step, *to_answer[0])
                    done_for = None
                    continue
                if not known:
                    result = done(windows)
            if result is None:
                done_for = None
            else:
                done_for = 0.0 if done_for is None else done_for + waited
                if done_for >= steady(result):
                    return result
            if now >= end:
                shown = [(w.cls, w.title) for w in windows]
                raise self._fail(
                    StepTimeoutError,
                    f"'{step}' did not finish within {settings.timeout} s. "
                    + ("Its main window did not answer. " if silent else "")
                    + f"EA-PGM shows these windows: {shown}.",
                    f"{step}_timeout",
                )
            before = time.monotonic()
            time.sleep(settings.poll)
            waited = time.monotonic() - before

    def _is_silent_main(self, window: Window) -> bool:
        """Return whether *window* can be the main frame while EA-PGM does not answer."""
        if window.title or not window.cls.startswith("Afx:"):
            return False
        return self.main is None or window.hwnd == self.main.hwnd

    def wait_closed(self, step: str, window: Window, what: str) -> None:
        """Wait until *window* has closed. Raise StepTimeoutError if it is still up after
        ``timeout`` seconds."""
        end = time.monotonic() + self.settings.timeout
        while any(w.hwnd == window.hwnd for w in self._windows()):
            if time.monotonic() >= end:
                raise self._fail(
                    StepTimeoutError,
                    f"{window.title!r} did not close within {self.settings.timeout} s "
                    f"after pycmore pressed {what}.",
                    f"{step}_not_closed",
                )
            time.sleep(self.settings.poll)

    # ------------------------------------------------------------------ actions

    def _button(self, window: Window, text: str) -> Control | None:
        for control in self.desktop.controls(window.hwnd):
            if control.visible and control.text == text and is_class(control.cls, "button"):
                return control
        return None

    def press(self, step: str, window: Window, button: Control, label: str) -> None:
        """Press *button* in *window* and wait until *window* closes."""
        pressed = self.desktop.press(button.hwnd, self.settings.press_timeout)
        self.wait_closed(step, window, repr(button.text))
        self.answered.append(
            {
                "step": step,
                "window": window.title,
                "prompt": label,
                "button": button.text,
                "msaa_name": pressed.before.name,
            }
        )

    def answer(self, step: str, window: Window, prompt: Prompt) -> None:
        """Press *prompt*'s button in *window*."""
        assert prompt.button is not None
        self._maybe_dump(f"{step}_{prompt.name.replace(' ', '_')}")
        names = [name for name in (prompt.button, prompt.other_button) if name is not None]
        buttons = (self._button(window, name) for name in names)
        button = next((found for found in buttons if found is not None), None)
        if button is None:
            raise self._fail(
                UnexpectedWindowError,
                f"{window.title!r} shows no button {' or '.join(map(repr, names))} to press. "
                "The run stopped.",
                f"{step}_no_button",
            )
        self.press(step, window, button, prompt.name)

    def command(self, command_id: int) -> None:
        if self.main is None:
            raise RunnerError("pycmore has not found EA-PGM's main frame.")
        self.desktop.command(self.main.hwnd, command_id)

    def file_dialog(
        self,
        step: str,
        title: str,
        path: Path,
        background: Callable[[Window], bool] | None = None,
    ) -> None:
        """Wait for the file dialog *title*, enter *path* and press its OK button (id 1).

        Windows that match *background* may stay up, as in ``settle``.
        """
        dialog = self.settle(
            step,
            STARTUP_PROMPTS,
            target=lambda w: w.cls == "#32770" and w.title == title,
            background=background,
        )
        self._maybe_dump(f"{step}_dialog")
        controls = self.desktop.controls(dialog.hwnd)
        edit = next(
            (
                c
                for c in controls
                if c.visible and c.cls == "Edit" and c.id in _FILE_NAME_IDS and c.enabled
            ),
            None,
        )
        # The list of files in the older dialog has the id 1 too.
        ok = next(
            (
                c
                for c in controls
                if c.visible and c.id == 1 and c.enabled and is_class(c.cls, "button")
            ),
            None,
        )
        if edit is None or ok is None:
            raise self._fail(
                UnexpectedWindowError,
                f"The {title!r} dialog has no file name box or no OK button. The run stopped.",
                f"{step}_dialog_controls",
            )
        self.desktop.set_text(edit.hwnd, str(path))
        typed = self.desktop.read_text(edit.hwnd)
        if typed != str(path):
            raise self._fail(
                RunnerError,
                f"The file name box of {title!r} reads {typed!r} after pycmore set it to "
                f"{str(path)!r}.",
                f"{step}_file_name",
            )
        self.press(step, dialog, ok, f"{title} dialog")

    # ------------------------------------------------------------------ steps

    def start(self) -> None:
        """Wait for the main frame, and cancel "Start a Project" if EA-PGM shows it."""
        start_dialog = replace(START_A_PROJECT, title=self.editor.start_dialog)

        def is_dialog(window: Window) -> bool:
            return start_dialog.matches(window, lambda: [])

        def is_ready(main: Window) -> bool:
            return main.enabled and main.title == self.editor.title

        def done(windows: list[Window]) -> Window | None:
            dialogs = [w for w in windows if is_dialog(w)]
            if dialogs:
                return dialogs[0]
            return next((w for w in windows if is_main(w, self.editor) and is_ready(w)), None)

        found = self.watch(
            "startup",
            STARTUP_PROMPTS,
            done,
            allowed=is_dialog,
            steady=lambda window: 0.0 if is_dialog(window) else self.settings.no_dialog,
        )
        if is_dialog(found):
            self.answer("startup", found, start_dialog)
            self.settle("startup", STARTUP_PROMPTS, finished=is_ready)
        self._maybe_dump("startup_done")

    def open(self, project: Path) -> None:
        """Open *project* and answer the prompts of an older project."""
        self.command(OPEN_PROJECT)
        self.file_dialog("open", "Open", project)
        self.settle(
            "open",
            self.prompts()["open"],
            finished=lambda m: (
                m.enabled and m.title.startswith(main_title_for(project.name, self.editor))
            ),
        )
        self._maybe_dump("open_done")

    def save_as(self, path: Path) -> None:
        """Save the open project as *path*."""
        self.command(SAVE_PROJECT_AS)
        self.file_dialog("save_as", "Save As", path)
        self.settle(
            "save_as",
            self.prompts()["save"],
            finished=lambda m: (
                m.enabled and m.title.startswith(main_title_for(path.name, self.editor))
            ),
        )
        if not path.is_file():
            raise self._fail(
                RunnerError, f"EA-PGM did not write {path} after Save As.", "save_as_missing"
            )
        self._maybe_dump("save_as_done")

    def close(self) -> None:
        """Close the project. If EA-PGM asks to save the changes, answer No."""
        self.command(CLOSE_PROJECT)
        self.settle(
            "close",
            self.prompts()["close"],
            # The EA9 editor shows its version in the title after the first project.
            finished=lambda m: m.enabled and m.title in (self.editor.title, self.editor.open_title),
        )
        self._maybe_dump("close_done")
