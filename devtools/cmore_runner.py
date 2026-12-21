"""Drive EA-PGM on a hidden desktop: open a copy of a project, or round-trip files.

    uv run python devtools/cmore_runner.py open PROJECT --out DIR [--save-as NAME] [--record]
        [--editor cm5|ea9]
    uv run python devtools/cmore_runner.py roundtrip KIND CANDIDATE --project PROJECT --out DIR
        [--pre KIND FILE]... [--overwrite] [--expect FILE] [--record]
    uv run python devtools/cmore_runner.py pipeline --project PROJECT --out DIR
        --import KIND FILE [--import KIND FILE]... --expect KIND FILE [--expect KIND FILE]...
        [--save-as NAME] [--record]

``open`` copies PROJECT into DIR and opens the copy. It answers the prompts that EA-PGM shows
at startup and while it opens or converts a project. With ``--save-as NAME`` it saves the
project as DIR/NAME. Then it closes the project without saving and ends EA-PGM. With
``--editor ea9``, ``open`` runs C-more 6.80, which opens and saves ``.eap9`` projects. Without
that option it runs C-more 9.03, as the other commands always do. DIR must be empty or not
exist yet. The runner writes nothing outside DIR, except for the temp folder that it makes for
EA-PGM and deletes at the end.

``roundtrip`` opens a copy of PROJECT in the same way. It imports each ``--pre`` file, in the
order given. Then it exports KIND to DIR/before.XLS, imports a copy of CANDIDATE and exports
KIND again to DIR/after.XLS. A tag kind exports to DIR/before.CSV and DIR/after.CSV. It
closes the project without saving. ``KINDS`` lists the kinds, and ``compare`` says how the
runner compares CANDIDATE with the two exports. With ``--expect FILE`` it compares the rows
of FILE instead of CANDIDATE's. The CLICK preset needs this, because it reads a file in
another layout than the export. result.json holds a verdict:

- ``accepted``: C-more showed no import log, and the rows match.
- ``accepted-with-warnings``: C-more showed an import log, and every row of it has a
  severity other than ``Error`` and holds no error code.
- ``refused``: C-more showed an error box, or a log row with the severity ``Error`` or with
  an error code, such as ``Error GUI-185``. ``refusal`` holds the text.
- ``mismatch``: C-more showed no import log and no error, and the rows do not match.

``roundtrip`` exits with 0 only for ``accepted``. It exits with 1 for any other verdict and
for a run that failed.

``pipeline`` opens a copy of PROJECT and exports each kind that an ``--expect`` names. It
imports each ``--import`` file in the order given, exports each kind again, saves the
project as DIR/NAME (``pipeline.cmpv`` by default) and ends EA-PGM. Then it starts EA-PGM
again, opens the saved project and exports each kind a third time. For each kind, it
compares the rows of the ``--expect`` file with what the imports added or changed, both
before and after the reopen, and it checks that the reopen changed no row. The function
``pipeline`` says how. Its verdicts and exit codes are those of ``roundtrip``, over every
import.

The runner stops when it sees a window that it does not know, or when a step does not finish
within ``--timeout`` seconds. Before it stops, it writes every window of EA-PGM (JSON and PNG)
to DIR/record/. With ``--record`` it also writes them at every step. EA-PGM ends and the C-more
lock is freed in every case. DIR/result.json records what happened. It names each file by its
name and sha256, and it writes ``<out>`` for DIR and ``~`` for your home folder. Its
``crashes`` lists each crash of the run's EA-PGM that Windows' Application log recorded: the
time, the module that faulted, the offset and the exception code (``cmore_desktop.Crash``).
Its ``other_ea_pgm`` is true if an EA-PGM that the session did not start, such as the
user's, ran when a session started or ended. It is null if no session got as far as looking
for one, for example because another run held the lock.

If you put DIR inside the repository, put it under ``tmp/``, which git ignores. The dumps
hold window text, such as the paths in EA-PGM's dialogs.

The rules about what the runner may send to EA-PGM live in ``cmore_desktop``. This module
only decides which window to wait for and which button to press.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import time
import traceback
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cmore_desktop as cd  # noqa: E402

from pycmore._xls import Cell, read_xls  # noqa: E402

T = TypeVar("T")

# The main frame's title with no project open. The version prompt and the "Save changes"
# prompt have the same title, so the runner tells them apart by class and by text.
MAIN_TITLE = cd.CM5.title
# The file types that EA-PGM's Open dialog lists.
PROJECT_SUFFIXES = {".cmpv", ".cppv", ".eapv", ".eppv", ".eap9", ".epp9"}

# Live runs found windows of these two classes in EA-PGM's process in every step. The class
# names are those of Windows' input indicator, not of EA-PGM, so the runner ignores them.
_IGNORED_CLASSES = {"UAC_InputIndicatorOverlayWnd", "UAC Input Indicator"}

# The file name box of the Open and Save As dialogs: an ``Edit`` inside the combo box 1148.
# The Open dialog gives the edit the id 1148, and the Save As dialog gives it 1001.
_FILE_NAME_IDS = (1148, 1001)


class RunnerError(RuntimeError):
    """Raised when a run cannot go on. *dump* is the JSON file of the windows, if any."""

    def __init__(self, message: str, dump: Path | None = None) -> None:
        super().__init__(message)
        self.dump = dump


class UnexpectedWindowError(RunnerError):
    """Raised when EA-PGM shows a window that the runner does not know."""


class StepTimeoutError(RunnerError):
    """Raised when a step does not finish within its timeout."""


@dataclass(frozen=True)
class Prompt:
    """A dialog that EA-PGM shows, and the button that the runner presses in it.

    The dialog matches if its title starts with *title* (or equals it, if *exact*), its class
    is *cls* (any class if None), and, if *text* is set, one of its controls has a text that
    starts with *text*. *button* is the text of the button to press. If *button* is None, the
    dialog is a progress window, and the runner waits for it to close.
    """

    name: str
    title: str
    button: str | None
    cls: str | None = "#32770"
    exact: bool = False
    text: str | None = None

    def matches(self, window: cd.Window, texts: Callable[[], list[str]]) -> bool:
        if self.cls is not None and window.cls != self.cls:
            return False
        if self.exact and window.title != self.title:
            return False
        if not self.exact and not window.title.startswith(self.title):
            return False
        return self.text is None or any(t.startswith(self.text) for t in texts())


# Its title is "Start a Project : Version 9.03 ". If you open a project while it is up, the
# Property List stays empty for the whole session, so the runner cancels it first.
START_A_PROJECT = Prompt("Start a Project", "Start a Project", "Cancel")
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


# The EA9 editor's prompts that the runner knows. Each has the title that the main
# frame starts with while a project is open.
EA9_SAVE_CHANGES = Prompt(
    "Save changes", cd.EA9.open_title, "&No", exact=True, text="Save changes to"
)

# The runner already works on a copy, so it answers No to "Do you want to make a copy of your
# original project?".
EA9_OLDER_VERSION = Prompt(
    "Older version",
    cd.EA9.open_title,
    "&No",
    exact=True,
    text="This project has been saved with an earlier version of EA9 software",
)


def prompts_for(editor: cd.Editor) -> dict[str, tuple[Prompt, ...]]:
    """Return the prompts that the runner answers when *editor* opens, saves and closes."""
    if editor == cd.EA9:
        return {
            "open": (EA9_OLDER_VERSION, PROJECT_READING),
            "save": (PROJECT_READING,),
            "close": (EA9_SAVE_CHANGES,),
        }
    return {"open": OPEN_PROMPTS, "save": SAVE_PROMPTS, "close": CLOSE_PROMPTS}


def is_main(window: cd.Window, editor: cd.Editor = cd.CM5) -> bool:
    """Return whether *window* is EA-PGM's main frame (an MFC ``Afx:`` window)."""
    return window.cls.startswith("Afx:") and window.title.startswith(editor.title)


def main_title_for(file_name: str, editor: cd.Editor = cd.CM5) -> str:
    """Return the start of the main frame's title while the project *file_name* is open.

    The title goes on with the screen: ``C-more HMI (Ver9.03) - [base_T4W.cmpv - #1 Screen 1]``.
    """
    return f"{editor.open_title} - [{file_name} - "


def scrub(text: str, out: Path) -> str:
    """Return *text* with the path of *out* replaced by ``<out>`` and the user's home folder
    by ``~``. A run's result.json then names no user folder."""
    for folder, short in ((out, "<out>"), (Path.home(), "~")):
        for form in {str(folder), folder.as_posix()}:
            text = text.replace(form, short)
    return text


def scrub_all(value: Any, out: Path) -> Any:
    """Return *value* with ``scrub`` applied to every string in it, at any depth."""
    if isinstance(value, str):
        return scrub(value, out)
    if isinstance(value, dict):
        return {scrub_all(k, out): scrub_all(v, out) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [scrub_all(v, out) for v in value]
    return value


def error_text(exc: BaseException) -> str:
    """Return the type, the message and the notes of *exc*. The session adds a note when its
    cleanup fails after another error."""
    return " ".join([f"{type(exc).__name__}: {exc}", *getattr(exc, "__notes__", ())])


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class Settings:
    """How long the runner waits.

    *timeout* is the longest that one step may take. A window that the runner does not know
    stops the run once it has been up for *grace* seconds. EA-PGM shows some windows only for
    a moment. Live runs saw a WinForms window with no title for a few seconds after a project
    opened. *after_close* is how long the runner waits after the last Close Project of a
    pipeline session before it checks that EA-PGM is still running. After a run fails, the
    runner reads Windows' Application log for a crash of EA-PGM until it finds one or
    *crash_wait* seconds have passed. Windows can record a crash some seconds after the
    process ends.
    """

    timeout: float = 120.0
    grace: float = 10.0
    poll: float = 0.25
    press_timeout: float = 5.0
    after_close: float = 2.0
    crash_wait: float = 20.0


@dataclass
class Session:
    """One EA-PGM on the hidden desktop, and what the runner has done with it."""

    desktop: cd.Desktop
    pid: int
    out: Path
    settings: Settings = field(default_factory=Settings)
    record: bool = False
    editor: cd.Editor = cd.CM5
    main: cd.Window | None = None
    answered: list[dict[str, Any]] = field(default_factory=list)
    dumps: list[str] = field(default_factory=list)
    _dump_count: int = 0

    # ------------------------------------------------------------------ dumps

    def dump(self, label: str) -> Path:
        """Write every window of EA-PGM to ``record/NN_label.json`` in the out folder."""
        self._dump_count += 1
        path = cd.dump(
            self.desktop, self.pid, self.out / "record", f"{self._dump_count:02d}_{label}"
        )
        self.dumps.append(path.relative_to(self.out).as_posix())
        return path

    def _maybe_dump(self, label: str) -> None:
        if self.record:
            self.dump(label)

    def _fail(self, error: type[RunnerError], message: str, label: str) -> RunnerError:
        try:
            path: Path | None = self.dump(label)
        except Exception as exc:  # The dump is a help. The error is what matters.
            path = None
            message += f" The runner could not dump the windows: {exc}"
        if path is not None:
            message += f" The windows are in {path.relative_to(self.out).as_posix()} in --out."
        return error(message, path)

    # ------------------------------------------------------------------ waiting

    def _windows(self) -> list[cd.Window]:
        if not self.desktop.alive(self.pid):
            raise RunnerError(f"EA-PGM (pid {self.pid}) has ended.")
        return [w for w in self.desktop.windows(self.pid) if w.cls not in _IGNORED_CLASSES]

    def _texts(self, hwnd: int) -> Callable[[], list[str]]:
        def read() -> list[str]:
            return [c.text for c in self.desktop.controls(hwnd) if c.visible and c.text]

        return read

    def settle(
        self,
        step: str,
        prompts: tuple[Prompt, ...],
        *,
        target: Callable[[cd.Window], bool] | None = None,
        finished: Callable[[cd.Window], bool] | None = None,
        background: Callable[[cd.Window], bool] | None = None,
    ) -> cd.Window:
        """Answer *prompts* until the step is over, and return the window that ends it.

        With *target*, the step is over when a window matches *target* and no prompt is up,
        not even a progress window. That window is returned. Without *target*, the step is over
        when the main frame is the only window and *finished* returns True for it. The main
        frame is returned.

        A window that matches *background* may stay up during the step. The runner does not
        answer it, and it does not keep the step from ending. A database window, such as the
        Event Manager, stays up in this way while its Import dialog is open.

        Raise UnexpectedWindowError if a window that is neither the main frame, the target, a
        background window nor one of *prompts* stays up for ``grace`` seconds. The runner
        presses nothing while such a window is up. Raise StepTimeoutError if the step is not
        over within ``timeout`` seconds.
        """

        def matches(window: cd.Window) -> bool:
            return target is not None and target(window)

        def done(windows: list[cd.Window]) -> cd.Window | None:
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

        def allowed(window: cd.Window) -> bool:
            return matches(window) or (background is not None and background(window))

        return self.watch(step, prompts, done, allowed=allowed)

    def watch(
        self,
        step: str,
        prompts: tuple[Prompt, ...],
        done: Callable[[list[cd.Window]], T | None],
        *,
        allowed: Callable[[cd.Window], bool],
    ) -> T:
        """Answer *prompts* until *done* returns something other than None, and return that.

        At each poll, once no prompt is up, the runner calls *done* with every window of
        EA-PGM. A window that matches *allowed* may stay up: it is neither a prompt nor a
        window that the runner does not know.

        Raise UnexpectedWindowError if a window that is neither the main frame, an allowed
        window nor one of *prompts* stays up for ``grace`` seconds. The runner presses nothing
        while such a window is up. Raise StepTimeoutError if *done* has returned None for
        ``timeout`` seconds.
        """
        settings = self.settings
        end = time.monotonic() + settings.timeout
        unknown_since: dict[int, float] = {}
        while True:
            now = time.monotonic()
            windows = self._windows()
            mains = [w for w in windows if is_main(w, self.editor)]
            if mains:
                self.main = mains[0]
            others = [w for w in windows if not is_main(w, self.editor) and not allowed(w)]
            known: list[tuple[cd.Window, Prompt]] = []
            unknown: list[cd.Window] = []
            for window in others:
                prompt = next(
                    (p for p in prompts if p.matches(window, self._texts(window.hwnd))), None
                )
                if prompt is None:
                    unknown.append(window)
                else:
                    known.append((window, prompt))
            unknown_since = {w.hwnd: unknown_since.get(w.hwnd, now) for w in unknown}
            for window in unknown:
                if now - unknown_since[window.hwnd] >= settings.grace:
                    text = " | ".join(self._texts(window.hwnd)())[:300]
                    raise self._fail(
                        UnexpectedWindowError,
                        f"EA-PGM showed a window that the runner does not know during "
                        f"'{step}': {window.cls!r} titled {window.title!r}, with the text "
                        f"{text!r}. The run stopped.",
                        f"{step}_unexpected",
                    )
            if not unknown:
                to_answer = [(w, p) for w, p in known if p.button is not None]
                if to_answer:
                    self.answer(step, *to_answer[0])
                    continue
                if not known:
                    result = done(windows)
                    if result is not None:
                        return result
            if now >= end:
                shown = [(w.cls, w.title) for w in windows]
                raise self._fail(
                    StepTimeoutError,
                    f"'{step}' did not finish within {settings.timeout} s. "
                    f"EA-PGM shows these windows: {shown}.",
                    f"{step}_timeout",
                )
            time.sleep(settings.poll)

    def wait_closed(self, step: str, window: cd.Window, what: str) -> None:
        """Wait until *window* has closed. Raise StepTimeoutError if it is still up after
        ``timeout`` seconds."""
        end = time.monotonic() + self.settings.timeout
        while any(w.hwnd == window.hwnd for w in self._windows()):
            if time.monotonic() >= end:
                raise self._fail(
                    StepTimeoutError,
                    f"{window.title!r} did not close within {self.settings.timeout} s "
                    f"after the runner pressed {what}.",
                    f"{step}_not_closed",
                )
            time.sleep(self.settings.poll)

    # ------------------------------------------------------------------ actions

    def _button(self, window: cd.Window, text: str) -> cd.Control | None:
        for control in self.desktop.controls(window.hwnd):
            if control.visible and control.text == text and cd.is_class(control.cls, "button"):
                return control
        return None

    def press(self, step: str, window: cd.Window, button: cd.Control, label: str) -> None:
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

    def answer(self, step: str, window: cd.Window, prompt: Prompt) -> None:
        """Press *prompt*'s button in *window*."""
        assert prompt.button is not None
        self._maybe_dump(f"{step}_{prompt.name.replace(' ', '_')}")
        button = self._button(window, prompt.button)
        if button is None:
            raise self._fail(
                UnexpectedWindowError,
                f"{window.title!r} has no button {prompt.button!r} to press. The run stopped.",
                f"{step}_no_button",
            )
        self.press(step, window, button, prompt.name)

    def click(self, step: str, window: cd.Window, text: str) -> cd.Pressed:
        """Press the button *text* in *window*, which stays up, and return the press.

        A button that opens a modal dialog does not return from the press while that dialog
        is up, so ``Pressed.answered`` is then False.
        """
        button = self._button(window, text)
        if button is None:
            raise self._fail(
                UnexpectedWindowError,
                f"{window.title!r} has no button {text!r} to press. The run stopped.",
                f"{step}_no_button",
            )
        pressed = self.desktop.press(button.hwnd, self.settings.press_timeout)
        self.answered.append(
            {
                "step": step,
                "window": window.title,
                "prompt": None,
                "button": button.text,
                "msaa_name": pressed.before.name,
            }
        )
        return pressed

    def set_check(self, step: str, window: cd.Window, text: str, want: bool) -> None:
        """Make the check box or radio button *text* in *window* checked if *want*, or not.

        The runner reads the state through MSAA. It presses the control only if the state is
        wrong, and then reads it back.
        """
        button = self._button(window, text)
        state = self.desktop.accessible(button.hwnd) if button is not None else None
        if button is None or state is None:
            raise self._fail(
                UnexpectedWindowError,
                f"{window.title!r} has no option {text!r} that MSAA can read. The run stopped.",
                f"{step}_no_option",
            )
        if state.checked != want:
            pressed = self.click(step, window, text)
            state = pressed.after
        if state is None or state.checked != want:
            raise self._fail(
                RunnerError,
                f"The option {text!r} of {window.title!r} is not "
                f"{'checked' if want else 'cleared'} after the runner pressed it.",
                f"{step}_option",
            )

    def choose(self, step: str, window: cd.Window, text: str) -> None:
        """Select the item *text* in the one combo box of *window* that lists it.

        The runner reads the items of each visible combo box of *window*. It stops if no box
        or more than one box lists *text*. It records the selection in ``answered``, with
        whether the box and its parent answered it. It stops if they did not answer. Then it
        reads the box back, and it stops unless the box shows *text*.
        """
        boxes = []
        for control in self.desktop.controls(window.hwnd):
            if control.visible and cd.is_class(control.cls, "combobox"):
                box = self.desktop.combo_box(control.hwnd)
                if box is not None and text in box[0]:
                    boxes.append(control)
        if len(boxes) != 1:
            raise self._fail(
                UnexpectedWindowError,
                f"{window.title!r} has {len(boxes)} combo boxes that list {text!r}, not one. "
                "The run stopped.",
                f"{step}_no_choice",
            )
        selected = self.desktop.select(boxes[0].hwnd, text)
        self.answered.append(
            {
                "step": step,
                "window": window.title,
                "prompt": None,
                "choice": text,
                "before": selected.items[selected.before] if selected.before >= 0 else None,
                "answered": selected.answered,
            }
        )
        if not selected.answered:
            raise self._fail(
                RunnerError,
                f"The combo box of {window.title!r} or its parent did not answer when the "
                f"runner selected {text!r}.",
                f"{step}_choice",
            )
        if selected.after != (selected.items.index(text), text):
            raise self._fail(
                RunnerError,
                f"The combo box of {window.title!r} does not show {text!r} after the runner "
                f"selected it. It reads {selected.after}.",
                f"{step}_choice",
            )

    def command(self, command_id: int) -> None:
        if self.main is None:
            raise RunnerError("The runner has not found EA-PGM's main frame.")
        self.desktop.command(self.main.hwnd, command_id)

    def file_dialog(
        self,
        step: str,
        title: str,
        path: Path,
        background: Callable[[cd.Window], bool] | None = None,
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
        ok = next((c for c in controls if c.visible and c.id == 1 and c.enabled), None)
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
                f"The file name box of {title!r} reads {typed!r} after the runner set it to "
                f"{str(path)!r}.",
                f"{step}_file_name",
            )
        self.press(step, dialog, ok, f"{title} dialog")

    # ------------------------------------------------------------------ steps

    def start(self) -> None:
        """Wait for the main frame and cancel "Start a Project"."""
        start = self.settle(
            "startup", STARTUP_PROMPTS, target=lambda w: START_A_PROJECT.matches(w, lambda: [])
        )
        self.answer("startup", start, START_A_PROJECT)
        self.settle(
            "startup",
            STARTUP_PROMPTS,
            finished=lambda m: m.enabled and m.title == self.editor.title,
        )
        self._maybe_dump("startup_done")

    def open(self, project: Path) -> None:
        """Open *project* and answer the prompts of an older project."""
        self.command(cd.OPEN_PROJECT)
        self.file_dialog("open", "Open", project)
        self.settle(
            "open",
            prompts_for(self.editor)["open"],
            finished=lambda m: (
                m.enabled and m.title.startswith(main_title_for(project.name, self.editor))
            ),
        )
        self._maybe_dump("open_done")

    def save_as(self, path: Path) -> None:
        """Save the open project as *path*."""
        self.command(cd.SAVE_PROJECT_AS)
        self.file_dialog("save_as", "Save As", path)
        self.settle(
            "save_as",
            prompts_for(self.editor)["save"],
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
        self.command(cd.CLOSE_PROJECT)
        self.settle(
            "close",
            prompts_for(self.editor)["close"],
            # The EA9 editor shows its version in the title after the first project.
            finished=lambda m: m.enabled and m.title in (self.editor.title, self.editor.open_title),
        )
        self._maybe_dump("close_done")

    def check_alive(self, step: str) -> None:
        """Wait *after_close* seconds and raise RunnerError if EA-PGM has ended by then.

        The session ends EA-PGM after the last step, so a crash after that step would go
        unseen without this check.
        """
        time.sleep(self.settings.after_close)
        if not self.desktop.alive(self.pid):
            raise RunnerError(f"EA-PGM (pid {self.pid}) ended after {step}.")


# ---------------------------------------------------------------------------
# The open command


def git_state() -> dict[str, Any]:
    """Return the commit of this checkout and whether it has changes that are not committed."""
    here = Path(__file__).resolve().parent

    def git(*args: str) -> str | None:
        try:
            done = subprocess.run(
                ["git", *args], cwd=here, capture_output=True, text=True, check=True
            )
        except (OSError, subprocess.CalledProcessError):
            return None
        return done.stdout.strip()

    status = git("status", "--porcelain")
    return {"sha": git("rev-parse", "HEAD"), "dirty": None if status is None else bool(status)}


def find_crashes(
    sessions: list[Session], since: datetime, *, failed: bool, settings: Settings
) -> list[dict[str, Any]] | str:
    """Return the crashes of each session's EA-PGM that Windows' Application log recorded at
    or after *since*, as dicts for result.json.

    If the run *failed* and the log lists no crash yet, read it again until it does or
    ``crash_wait`` seconds have passed. If the log cannot be read, return the error's text
    instead.
    """
    end = time.monotonic() + (settings.crash_wait if failed else 0.0)
    while True:
        try:
            found = [
                asdict(crash)
                for session in sessions
                for crash in session.desktop.crashes(session.pid, since)
            ]
        except Exception as exc:  # A crash record that cannot be read must not fail the run.
            return f"{type(exc).__name__}: {exc}"
        if found or time.monotonic() >= end:
            return found
        time.sleep(min(1.0, max(settings.poll, 0.001)))


def recording_factory(
    factory: Callable[[], cd.Desktop] | None, made: list[cd.Desktop]
) -> Callable[[], cd.Desktop]:
    """Return a factory that makes a desktop with *factory* and appends it to *made*.

    result.json can then say what a desktop saw even if its session failed before it yielded.
    If *factory* is None, the desktops are ``Win32Desktop``.
    """

    def make() -> cd.Desktop:
        desktop = factory() if factory is not None else cd.Win32Desktop()
        made.append(desktop)
        return desktop

    return make


def other_ea_pgm(desktops: list[cd.Desktop]) -> bool | None:
    """Return whether a session on one of *desktops* saw an EA-PGM that it did not start, or
    None if no session looked."""
    seen = [d.other_ea_pgm for d in desktops if d.other_ea_pgm is not None]
    return any(seen) if seen else None


def check_paths(
    project: Path, out: Path, save_as: str | None, suffix: str = ".cmpv"
) -> tuple[Path, Path | None]:
    """Check the arguments of ``open`` and return the paths of the copy and of the Save As.

    Raise RunnerError, before anything is written, in these cases:

    - *project* is not a file with a suffix that EA-PGM opens.
    - *out* is a file, or a folder that is not empty.
    - *save_as* is not a bare file name ending in *suffix*, or it is the copy's name.
    """
    if not project.is_file():
        raise RunnerError(f"{project} is not a file.")
    if project.suffix.lower() not in PROJECT_SUFFIXES:
        raise RunnerError(
            f"{project} is not a C-more project. EA-PGM opens {sorted(PROJECT_SUFFIXES)}."
        )
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise RunnerError(
            f"{out} is not an empty folder. Give --out a new or empty folder. "
            "The runner writes only there."
        )
    copy = out / project.name
    target = None
    if save_as is not None:
        # Windows paths use \, / and :, and Linux takes \ and : as part of a name. Refuse
        # all three, so the check is the same on both.
        if (
            Path(save_as).name != save_as
            or save_as in ("", ".", "..")
            or any(c in save_as for c in "\\/:")
        ):
            raise RunnerError(f"--save-as takes a file name, not a path: {save_as!r}.")
        if Path(save_as).suffix.lower() != suffix:
            raise RunnerError(f"--save-as needs a name that ends in {suffix}: {save_as!r}.")
        if save_as.casefold() == project.name.casefold():
            raise RunnerError(
                f"--save-as {save_as!r} is the name of the copy. Give the saved project another "
                "name."
            )
        target = out / save_as
    return copy, target


def open_project(
    project: Path,
    out: Path,
    *,
    save_as: str | None = None,
    record: bool = False,
    settings: Settings | None = None,
    lock_path: Path | None = None,
    exe: Path | None = None,
    editor: cd.Editor = cd.CM5,
    desktop_factory: Callable[[], cd.Desktop] | None = None,
) -> dict[str, Any]:
    """Run ``open`` and return what ``result.json`` holds. Write it to *out* as well.

    Raise RunnerError, before anything starts, if the arguments are wrong (see
    ``check_paths``). Every other error ends up in the result, whose ``status`` is then
    ``"failed"``.
    """
    project = project.resolve()
    out = out.resolve()
    exe = exe or editor.exe
    if editor == cd.EA9 and project.suffix.lower() != editor.suffix:
        raise RunnerError(f"{editor.name} opens only {editor.suffix} projects: {project}.")
    copy, target = check_paths(project, out, save_as, editor.suffix)
    settings = settings or Settings()
    started = time.monotonic()
    since = datetime.now(UTC)
    failed = False
    result: dict[str, Any] = {
        "command": "open",
        "status": "failed",
        "error": None,
        "crashes": [],
        "started": datetime.now().isoformat(timespec="seconds"),
        "ea_pgm": {"path": str(exe), "version": None},
        "other_ea_pgm": None,
        "git": git_state(),
        "editor": editor.name,
        "options": {"save_as": save_as, "record": record, "timeout": settings.timeout},
        "project": {"file": project.name, "sha256": sha256(project)},
        "copy": None,
        "saved_as": None,
        "answered": [],
        "dumps": [],
    }
    out.mkdir(parents=True, exist_ok=True)
    session: Session | None = None
    desktops: list[cd.Desktop] = []
    try:
        shutil.copyfile(project, copy)
        result["copy"] = {"file": copy.name, "sha256": sha256(copy)}
        with cd.cmore_session(
            f"cmore_runner open {project.name}",
            lock_path=lock_path,
            exe=exe,
            editor=editor,
            desktop_factory=recording_factory(desktop_factory, desktops),
        ) as (desktop, pid):
            version = desktop.file_version(exe)
            result["ea_pgm"]["version"] = ".".join(map(str, version)) if version else None
            session = Session(desktop, pid, out, settings, record, editor)
            session.start()
            session.open(copy)
            if target is not None:
                session.save_as(target)
                result["saved_as"] = {"file": target.name, "sha256": sha256(target)}
            session.close()
        # The copy stays as it was, because the runner closes the project without saving.
        result["copy"]["sha256_after"] = sha256(copy)
        result["status"] = "ok"
    except Exception as exc:
        failed = True
        result["error"] = scrub(error_text(exc), out)
        result["traceback"] = scrub(traceback.format_exc(), out)
    except BaseException as exc:
        # Ctrl+C or SystemExit. Record it, then let it end the program.
        result["error"] = scrub(error_text(exc), out)
        result["traceback"] = scrub(traceback.format_exc(), out)
        raise
    finally:
        result["other_ea_pgm"] = other_ea_pgm(desktops)
        if session is not None:
            result["answered"] = session.answered
            result["dumps"] = session.dumps
            result["crashes"] = find_crashes([session], since, failed=failed, settings=settings)
        result["seconds"] = round(time.monotonic() - started, 1)
        (out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


# ---------------------------------------------------------------------------
# The roundtrip command

# The boxes that end an import or an export, and the boxes of some errors, have this title.
BOX_TITLE = "C-more HMI"
IMPORT_COMPLETED = "Import Completed."
EXPORT_COMPLETED = "Export Completed."
# The box after the import log's Export.
LOG_EXPORTED = Prompt(
    "Log exported", "Export Log", "OK", exact=True, text="Log file has been exported."
)
# A C-more error code in a row of the import log. The Event Manager logs an import that it
# refuses as "Error GUI-185 : Import File is already opened, corrupted or invalid data. ...".
ERROR_CODE = re.compile(r"\bError [A-Z]+-\d+\b")
# The verdicts of a round trip.
ACCEPTED = "accepted"
ACCEPTED_WITH_WARNINGS = "accepted-with-warnings"
REFUSED = "refused"
MISMATCH = "mismatch"

Row = tuple[tuple[str, Cell], ...]


@dataclass(frozen=True)
class Kind:
    """How EA-PGM imports and exports one kind of file.

    *database* is the title of the window that *open_command* opens, and whose Import and
    Export buttons open the dialogs. If it is None, *import_command* and *export_command*
    open the dialogs from the main frame. *export_dialog* is None for a kind that the runner
    only imports, through ``--pre``.

    Before it presses Import, the runner selects each item of *choices* in the combo box
    that lists it. Then it sets each check box or radio button of *options* to its state,
    and *overwrite* (the text of a check box) to ``--overwrite``. It checks that the import
    dialog shows each of *import_texts*, such as the text of a combo box. The export dialog
    works the same way, with *export_choices*, *export_options* and *export_texts*. The file
    name box of the export dialog is the box whose text ends with *export_name*.

    *identity* names the columns of the export that C-more matches an imported row by.
    ``compare`` uses them to tell a row that the import replaced from a row that it deleted.
    ``normalize_rows`` drops the columns that *ignore* names from every file that the run
    compares.
    """

    name: str
    suffixes: tuple[str, ...]
    import_dialog: str
    export_dialog: str | None
    database: str | None = None
    open_command: int | None = None
    import_command: int | None = None
    export_command: int | None = None
    choices: tuple[str, ...] = ()
    options: tuple[tuple[str, bool], ...] = ()
    overwrite: str | None = None
    import_texts: tuple[str, ...] = ()
    export_choices: tuple[str, ...] = ()
    export_options: tuple[tuple[str, bool], ...] = ()
    export_texts: tuple[str, ...] = ()
    export_name: str = ""
    identity: tuple[str, ...] = ()
    ignore: tuple[str, ...] = ()


HEADER_ROW = "My file contains a Header Row"


def _tag_kind(name: str, csv_format: str, device: str) -> Kind:
    """Return the tag kind that imports with the CSV Format *csv_format* to *device*.

    The import dialog chose the CSV Format by itself in live runs: CLICK for a nickname CSV,
    and C-more (Default) for a file in C-more's layout. The runner selects it anyway and
    reads it back. With the Device ``-Default-``, C-more imports each tag to the device that
    the file names. A nickname CSV names no device. In one uncommitted live run with Device
    ``-Default-``, C-more refused it with "Error GUI-007 : Select a device". The committed
    runs select DEV001.

    The export is a CSV file of every tag, internal and unused tags too, as
    ``tests/fixtures/cmore/v9.03/fixture_tags.CSV`` was exported.
    """
    return Kind(
        name,
        (".csv",),
        "Import Tag Name Database from Excel/CSV File",
        "Export Tag Name Database",
        database="Tag Name Database",
        open_command=cd.TAG_NAME_DATABASE,
        choices=(csv_format, device),
        options=((HEADER_ROW, True),),
        overwrite="Overwrite Existing Tags",
        import_texts=(csv_format, device),
        export_choices=("CSV",),
        export_options=(("All", True), ("With Internal Tags", True), ("With Unused Tags", True)),
        export_texts=("CSV",),
        export_name="TagDB",
        identity=("TagName",),
    )


KINDS = {
    kind.name: kind
    for kind in (
        Kind(
            "events-simple",
            (".xls",),
            "Import Event Manager Database",
            "Export Event Manager Database",
            database="Event Manager",
            open_command=cd.EVENT_MANAGER,
            options=(("Simple(Alarm)", True),),
            overwrite="Overwrite Existing Event Manager",
            export_options=(("Simple (Alarm Only)", True),),
            export_texts=("XLS",),
            export_name="EvtMgr",
            identity=("EventNo",),
        ),
        Kind(
            "events-all",
            (".xls",),
            "Import Event Manager Database",
            "Export Event Manager Database",
            database="Event Manager",
            open_command=cd.EVENT_MANAGER,
            options=(("All", True),),
            overwrite="Overwrite Existing Event Manager",
            export_options=(("All", True),),
            export_texts=("XLS",),
            export_name="EvtMgr",
            # The All layout numbers each row "<event>-<step>", so a row's EventNo names it.
            identity=("EventNo",),
        ),
        Kind(
            "messages",
            (".xls",),
            "Import Message Database",
            "Export Message Database",
            database="Message Database",
            open_command=cd.MESSAGE_DATABASE,
            options=((HEADER_ROW, True),),
            overwrite="Overwrite existing messages",
            export_texts=("XLS",),
            export_name="MsgDB",
            identity=("MsgID",),
        ),
        Kind(
            "language",
            (".xls",),
            "Import Language Edit",
            "Export Language Edit",
            import_command=cd.LANGUAGE_IMPORT,
            export_command=cd.LANGUAGE_EXPORT,
            options=((HEADER_ROW, True),),
            export_texts=("XLS",),
            export_name="_LangDB",
            # C-more matches a row by Key1 to Key3 and ignores Key4. An import keeps the
            # project's Key4, and a file's Key4 need not match it. See Q4 and Q6 in
            # tests/fixtures/cmore/v9.03/go-no-go/README.md.
            identity=("Key1", "Key2", "Key3"),
            ignore=("Key4",),
        ),
        _tag_kind("tags", "C-more (Default)", "-Default-"),
        # The CLICK preset reads a nickname CSV. Its round trip compares the export with a
        # file in C-more's layout that ``--expect`` names.
        _tag_kind("tags-click", "CLICK", "DEV001"),
    )
}
ROUNDTRIP_KINDS = sorted(name for name, kind in KINDS.items() if kind.export_dialog is not None)


def normalize_rows(path: Path, ignore: tuple[str, ...] = ()) -> list[Row]:
    """Return the rows of the ``.xls`` or ``.csv`` file at *path* in the form that ``compare``
    compares.

    This function holds every rule that decides which differences a round trip ignores.

    ``pycmore._xls.read_xls`` reads an ``.xls`` file, and its cells keep their types. The
    ``csv`` module reads a ``.csv`` file as cp1252, and all its cells are text. Each cell
    becomes the pair of its type name and its value, so a number cell differs from the same
    number as text, and a boolean cell differs from 1 or 0. The columns that the first row
    names in *ignore* (``Kind.ignore``) are dropped from every row. Then empty cells at the
    end of a row are dropped, and so are rows with no cell left. All other text counts as it
    is, whitespace too.
    """
    suffix = path.suffix.lower()
    if suffix == ".xls":
        _, rows = read_xls(path)
    elif suffix == ".csv":
        text = path.read_bytes().decode("cp1252")
        rows = list(csv.reader(io.StringIO(text, newline="")))
    else:
        raise RunnerError(f"The runner reads only .xls and .csv files, not {path.name}.")
    header = list(rows[0]) if rows else []
    dropped = {i for i, name in enumerate(header) if isinstance(name, str) and name in ignore}
    result: list[Row] = []
    for row in rows:
        cells: list[Cell] = [cell for i, cell in enumerate(row) if i not in dropped]
        while cells and isinstance(cells[-1], str) and cells[-1] == "":
            cells.pop()
        if cells:
            result.append(tuple((type(cell).__name__, cell) for cell in cells))
    return result


def _rows_of(counter: Counter[Row], order: Iterable[Row]) -> list[list[Cell]]:
    """Return the rows that *counter* holds, as lists of values, in the order of *order*."""
    left = Counter(counter)
    rows = []
    for row in order:
        if left[row] > 0:
            left[row] -= 1
            rows.append([value for _, value in row])
    return rows


def identity_columns(header: Row, names: tuple[str, ...]) -> tuple[int, ...]:
    """Return the positions of the columns *names* in the export's *header* row.

    Raise RunnerError if the header does not name one of them.
    """
    cells = [value for _, value in header]
    try:
        return tuple(cells.index(name) for name in names)
    except ValueError:
        raise RunnerError(
            f"The export's header row {cells} does not name all of {names}."
        ) from None


def compare(
    candidate: list[Row], before: list[Row], after: list[Row], identity: tuple[int, ...]
) -> dict[str, Any]:
    """Compare the candidate's rows with what the import added, changed or deleted.

    The rows are multisets: a row that appears twice must appear twice. *identity* holds the
    positions of the columns that C-more matches an imported row by (``Kind.identity``).
    The result holds:

    - ``missing``: candidate rows that the export after the import does not hold.
    - ``unexpected``: rows that the import added or changed (after minus before), and that
      the candidate does not hold.
    - ``removed``: rows that the export before the import held and the export after it does
      not. A changed row shows up here with its old cells.
    - ``deleted``: the rows of ``removed`` that no candidate row replaces. A candidate row
      replaces a removed row if the cells in the *identity* columns are equal.
    - ``equal``: whether ``missing``, ``unexpected`` and ``deleted`` are all empty.

    A candidate row passes if the export after the import holds it. So a candidate row that
    is the same as a row of the base passes whether or not the import touched that row. A
    candidate should therefore hold no row that is already in the base. The header row and
    the marker row are the exceptions: they are in every file, and they pass.
    """

    def key(row: Row) -> tuple[tuple[str, Cell] | None, ...]:
        return tuple(row[i] if i < len(row) else None for i in identity)

    want, old, new = Counter(candidate), Counter(before), Counter(after)
    missing = want - new
    unexpected = (new - old) - want
    removed = old - new
    replaced = {key(row) for row in candidate}
    deleted = Counter({row: n for row, n in removed.items() if key(row) not in replaced})
    return {
        "equal": not missing and not unexpected and not deleted,
        "missing": _rows_of(missing, candidate),
        "unexpected": _rows_of(unexpected, after),
        "removed": _rows_of(removed, before),
        "deleted": _rows_of(deleted, before),
    }


def read_log(path: Path) -> list[dict[str, str]]:
    """Return the rows of an import log that EA-PGM exported as CSV, keyed by its header.

    The Event Manager writes the columns ``Severity``, ``Event No.`` and ``Message``.
    """
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    rows = [row for row in csv.reader(io.StringIO(text, newline="")) if any(row)]
    if not rows:
        return []
    header, *body = rows
    return [dict(zip(header, row, strict=False)) for row in body]


def _has_code(row: dict[str, str]) -> bool:
    return any(ERROR_CODE.search(cell or "") for cell in row.values())


def file_refused(outcome: dict[str, Any]) -> bool:
    """Return whether C-more refused the whole file: an error box, or a log row with a C-more
    error code. Live runs found that the import dialog then stays up."""
    boxes = [box for box in outcome["boxes"] if box["text"] != IMPORT_COMPLETED]
    return bool(boxes) or any(_has_code(row) for row in outcome["log"] or [])


def import_errors(outcome: dict[str, Any]) -> list[str]:
    """Return the texts of an import's outcome that refuse it.

    They are the boxes other than "Import Completed.", and the log rows whose ``Severity`` is
    ``Error`` or that hold a C-more error code (``ERROR_CODE``). A live run without the tags
    that the events use logged "Unable to add to Event Manager Database." with the severity
    ``Error`` for each event, and C-more added none of them.
    """
    errors = [box["text"] for box in outcome["boxes"] if box["text"] != IMPORT_COMPLETED]
    errors += [
        " | ".join(row.values())
        for row in outcome["log"] or []
        if row.get("Severity") == "Error" or _has_code(row)
    ]
    return errors


def verdict(outcome: dict[str, Any], diff: dict[str, Any]) -> tuple[str, list[str]]:
    """Return the verdict of a round trip, and the texts that refused the import.

    Any text of ``import_errors`` gives ``refused``. A log row of any other severity gives
    ``accepted-with-warnings``. With no log row, the diff decides between ``accepted`` and
    ``mismatch``.
    """
    return verdict_of([outcome], diff["equal"])


def verdict_of(outcomes: list[dict[str, Any]], equal: bool) -> tuple[str, list[str]]:
    """Return the verdict of a run that made the imports *outcomes*, and the texts that
    refused them.

    The rules are those of ``verdict``, over every import. *equal* says whether every
    comparison of the run matched.
    """
    errors = [text for outcome in outcomes for text in import_errors(outcome)]
    if errors:
        return REFUSED, errors
    if any(outcome["log"] for outcome in outcomes):
        return ACCEPTED_WITH_WARNINGS, []
    return (ACCEPTED if equal else MISMATCH), []


def _box_text(s: Session, window: cd.Window) -> str:
    """Return the text of a message box: every visible text that is not a button's."""
    return " ".join(
        c.text.strip()
        for c in s.desktop.controls(window.hwnd)
        if c.visible and c.text and c.text.strip() and not cd.is_class(c.cls, "button")
    )


def _is_box(window: cd.Window) -> bool:
    return window.cls == "#32770" and window.title == BOX_TITLE


def _titled(title: str) -> Callable[[cd.Window], bool]:
    return lambda w: not is_main(w) and w.title == title


def _check_texts(s: Session, step: str, window: cd.Window, texts: tuple[str, ...]) -> None:
    """Stop the run unless *window* shows each of *texts*, such as a combo box's choice."""
    shown = {c.text for c in s.desktop.controls(window.hwnd) if c.visible and c.text}
    for text in texts:
        if text not in shown:
            raise s._fail(
                RunnerError,
                f"{window.title!r} does not show {text!r}. The runner checks it before it goes on.",
                f"{step}_text",
            )


def _open_database(s: Session, step: str, kind: Kind) -> cd.Window | None:
    if kind.database is None:
        return None
    assert kind.open_command is not None
    s.command(kind.open_command)
    return s.settle(step, STARTUP_PROMPTS, target=_titled(kind.database))


def _close_database(s: Session, step: str, database: cd.Window | None) -> None:
    """Press OK in the database window and wait for the main frame."""
    if database is not None:
        s.answer(step, database, Prompt(database.title, database.title, "OK", cls=None))
    s.settle(step, STARTUP_PROMPTS, finished=lambda m: m.enabled)


def _one_of(*windows: cd.Window | None) -> Callable[[cd.Window], bool]:
    hwnds = {w.hwnd for w in windows if w is not None}
    return lambda w: w.hwnd in hwnds


def import_file(
    s: Session, step: str, kind: Kind, path: Path, overwrite: bool, log_path: Path
) -> dict[str, Any]:
    """Import *path* as *kind* and return what EA-PGM showed.

    The result holds the options that the runner set, the text of each box, and the rows of
    the import log, or None if EA-PGM showed no log. The runner exports the log to
    *log_path* through the log's Export button, and reads that file. Through MSAA, a live
    run read only the first 79 characters of each column of the log's list. The exported
    file holds the whole text.

    When C-more refuses the whole file (``file_refused``), the import dialog stays up, and
    the runner presses its Cancel.
    """
    database = _open_database(s, step, kind)
    if database is not None:
        s.click(step, database, "Import")
    else:
        assert kind.import_command is not None
        s.command(kind.import_command)
    s.file_dialog(step, "Open", path, background=_one_of(database))
    dialog = s.settle(
        step, STARTUP_PROMPTS, target=_titled(kind.import_dialog), background=_one_of(database)
    )
    for text in kind.choices:
        s.choose(step, dialog, text)
    options = dict(kind.options)
    if kind.overwrite is not None:
        options[kind.overwrite] = overwrite
    for text, want in options.items():
        s.set_check(step, dialog, text, want)
    _check_texts(s, step, dialog, kind.import_texts)
    s._maybe_dump(f"{step}_options")
    s.click(step, dialog, "Import")

    def is_log(w: cd.Window) -> bool:
        return w.owner == dialog.hwnd and w.title.endswith("Log View")

    def done(windows: list[cd.Window]) -> cd.Window | None:
        return next((w for w in windows if _is_box(w) or (is_log(w) and w.enabled)), None)

    background = _one_of(database, dialog)
    end = s.watch(
        step, STARTUP_PROMPTS, done, allowed=lambda w: background(w) or _is_box(w) or is_log(w)
    )
    s._maybe_dump(f"{step}_end")
    outcome: dict[str, Any] = {
        "file": path.name,
        "sha256": sha256(path),
        "options": options,
        "boxes": [],
        "log": None,
        "log_file": None,
    }
    if _is_box(end):
        text = _box_text(s, end)
        outcome["boxes"].append({"title": end.title, "text": text})
        s.answer(step, end, Prompt("Import box", BOX_TITLE, "OK", exact=True))
    else:
        s.click(step, end, "Export")
        s.file_dialog(step, "Save As", log_path, background=_one_of(database, dialog, end))
        box = s.settle(
            step,
            STARTUP_PROMPTS,
            target=lambda w: LOG_EXPORTED.matches(w, s._texts(w.hwnd)),
            background=_one_of(database, dialog, end),
        )
        s.answer(step, box, LOG_EXPORTED)
        outcome["log"] = read_log(log_path)
        outcome["log_file"] = log_path.name
        s.answer(step, end, Prompt("Import log", end.title, "OK", cls=None, exact=True))
    if file_refused(outcome) and any(w.hwnd == dialog.hwnd for w in s._windows()):
        # After C-more refuses the whole file, the import dialog stays up.
        s.answer(step, dialog, Prompt("Import dialog", dialog.title, "Cancel", cls=None))
    else:
        s.wait_closed(step, dialog, "OK in the box or the log")
    _close_database(s, step, database)
    s._maybe_dump(f"{step}_done")
    return outcome


def export_kind(s: Session, step: str, kind: Kind, stem: str) -> Path:
    """Export *kind* to the out folder as *stem* and return the file that EA-PGM wrote."""
    assert kind.export_dialog is not None
    database = _open_database(s, step, kind)
    if database is not None:
        s.click(step, database, "Export")
    else:
        assert kind.export_command is not None
        s.command(kind.export_command)
    dialog = s.settle(
        step, STARTUP_PROMPTS, target=_titled(kind.export_dialog), background=_one_of(database)
    )
    for text in kind.export_choices:
        s.choose(step, dialog, text)
    for text, want in kind.export_options:
        s.set_check(step, dialog, text, want)
    _check_texts(s, step, dialog, kind.export_texts)
    edits = [
        c
        for c in s.desktop.controls(dialog.hwnd)
        if c.visible and c.enabled and cd.is_class(c.cls, "edit")
    ]
    names = [c for c in edits if (c.text or "").endswith(kind.export_name)]
    folders = [c for c in edits if c not in names]
    if len(names) != 1 or len(folders) != 1:
        raise s._fail(
            UnexpectedWindowError,
            f"{dialog.title!r} does not have one file name box that ends with "
            f"{kind.export_name!r} and one folder box. The run stopped.",
            f"{step}_edits",
        )
    for edit, text in ((names[0], stem), (folders[0], str(s.out))):
        s.desktop.set_text(edit.hwnd, text)
        if s.desktop.read_text(edit.hwnd) != text:
            raise s._fail(
                RunnerError, f"A box of {dialog.title!r} does not read {text!r}.", f"{step}_edit"
            )
    s._maybe_dump(f"{step}_options")
    s.click(step, dialog, "Export")
    box = s.settle(step, STARTUP_PROMPTS, target=_is_box, background=_one_of(database, dialog))
    text = _box_text(s, box)
    if text != EXPORT_COMPLETED:
        raise s._fail(RunnerError, f"The export of {kind.name} ended with {text!r}.", step)
    s.answer(step, box, Prompt("Export box", BOX_TITLE, "OK", exact=True))
    s.wait_closed(step, dialog, "OK in the box")
    _close_database(s, step, database)
    written = [p for p in s.out.iterdir() if p.stem == stem and p.is_file()]
    if len(written) != 1:
        raise s._fail(
            RunnerError, f"EA-PGM did not write one file named {stem} in --out.", f"{step}_file"
        )
    s._maybe_dump(f"{step}_done")
    return written[0]


def check_roundtrip(
    kind: str,
    candidate: Path,
    project: Path,
    out: Path,
    pre: list[tuple[str, Path]],
    overwrite: bool,
    expect: Path | None = None,
) -> Path:
    """Check the arguments of ``roundtrip`` and return the path of the project's copy.

    Raise RunnerError, before anything is written, if a kind is not known, a file does not
    exist or has a suffix that its kind does not import, ``--overwrite`` is given for a kind
    with no such option, or ``check_paths`` refuses *project* or *out*. *expect* is checked
    like the candidate.
    """
    if kind not in ROUNDTRIP_KINDS:
        raise RunnerError(f"roundtrip takes one of {ROUNDTRIP_KINDS}, not {kind!r}.")
    files = [("CANDIDATE", kind, candidate)] + [("--pre", k, p) for k, p in pre]
    if expect is not None:
        files.append(("--expect", kind, expect))
    for what, name, path in files:
        if name not in KINDS:
            raise RunnerError(f"{what} takes one of {sorted(KINDS)}, not {name!r}.")
        if not path.is_file():
            raise RunnerError(f"{path} is not a file.")
        if path.suffix.lower() not in KINDS[name].suffixes:
            raise RunnerError(
                f"{what} {path.name}: the runner imports {name} from "
                f"{list(KINDS[name].suffixes)} files."
            )
    if overwrite and KINDS[kind].overwrite is None:
        raise RunnerError(f"The import of {kind} has no overwrite option.")
    copy, _ = check_paths(project, out, None)
    return copy


def roundtrip(
    kind_name: str,
    candidate: Path,
    project: Path,
    out: Path,
    *,
    pre: list[tuple[str, Path]] | None = None,
    overwrite: bool = False,
    expect: Path | None = None,
    record: bool = False,
    settings: Settings | None = None,
    lock_path: Path | None = None,
    exe: Path = cd.EA_PGM,
    desktop_factory: Callable[[], cd.Desktop] | None = None,
) -> dict[str, Any]:
    """Run ``roundtrip`` and return what ``result.json`` holds. Write it to *out* as well.

    ``compare`` checks the rows of *expect* against the exports. Without *expect*, it checks
    the candidate's rows.

    Raise RunnerError, before anything starts, if the arguments are wrong (see
    ``check_roundtrip``). Every other error ends up in the result, whose ``status`` is then
    ``"failed"`` and whose ``verdict`` is None.
    """
    pre = [(k, p.resolve()) for k, p in pre or []]
    candidate = candidate.resolve()
    expect = expect.resolve() if expect is not None else None
    project = project.resolve()
    out = out.resolve()
    copy = check_roundtrip(kind_name, candidate, project, out, pre, overwrite, expect)
    kind = KINDS[kind_name]
    settings = settings or Settings()
    started = time.monotonic()
    since = datetime.now(UTC)
    failed = False
    result: dict[str, Any] = {
        "command": "roundtrip",
        "status": "failed",
        "verdict": None,
        "refusal": [],
        "error": None,
        "crashes": [],
        "started": datetime.now().isoformat(timespec="seconds"),
        "ea_pgm": {"path": str(exe), "version": None},
        "other_ea_pgm": None,
        "git": git_state(),
        "options": {
            "kind": kind_name,
            "overwrite": overwrite,
            "record": record,
            "timeout": settings.timeout,
        },
        "project": {"file": project.name, "sha256": sha256(project)},
        "copy": None,
        "candidate": {"file": candidate.name, "sha256": sha256(candidate)},
        "expect": None if expect is None else {"file": expect.name, "sha256": sha256(expect)},
        "pre": [],
        "import": None,
        "before": None,
        "after": None,
        "diff": None,
        "answered": [],
        "dumps": [],
    }
    out.mkdir(parents=True, exist_ok=True)
    session: Session | None = None
    desktops: list[cd.Desktop] = []
    try:
        shutil.copyfile(project, copy)
        result["copy"] = {"file": copy.name, "sha256": sha256(copy)}
        candidate_copy = out / f"candidate{candidate.suffix}"
        shutil.copyfile(candidate, candidate_copy)
        expect_copy = None
        if expect is not None:
            expect_copy = out / f"expect{expect.suffix}"
            shutil.copyfile(expect, expect_copy)
        pre_copies = []
        for index, (name, path) in enumerate(pre, start=1):
            pre_copy = out / f"pre{index}_{name}{path.suffix}"
            shutil.copyfile(path, pre_copy)
            pre_copies.append((name, path, pre_copy))
        with cd.cmore_session(
            f"cmore_runner roundtrip {kind_name} {candidate.name}",
            lock_path=lock_path,
            exe=exe,
            desktop_factory=recording_factory(desktop_factory, desktops),
        ) as (desktop, pid):
            version = desktop.file_version(exe)
            result["ea_pgm"]["version"] = ".".join(map(str, version)) if version else None
            session = Session(desktop, pid, out, settings, record)
            session.start()
            session.open(copy)
            for index, (name, path, pre_copy) in enumerate(pre_copies, start=1):
                step = f"pre{index}"
                outcome = import_file(
                    session, step, KINDS[name], pre_copy, False, out / f"{step}_log.csv"
                )
                result["pre"].append({"kind": name, "source": path.name, **outcome})
                if outcome["log"] is not None or outcome["boxes"] != [
                    {"title": BOX_TITLE, "text": IMPORT_COMPLETED}
                ]:
                    raise RunnerError(
                        f"The --pre import of {path.name} did not end with only "
                        f"{IMPORT_COMPLETED!r}. result.json holds what EA-PGM showed."
                    )
            before = export_kind(session, "before", kind, "before")
            outcome = import_file(
                session, "import", kind, candidate_copy, overwrite, out / "import_log.csv"
            )
            result["import"] = outcome
            after = export_kind(session, "after", kind, "after")
            session.close()
        result["copy"]["sha256_after"] = sha256(copy)
        wanted = expect_copy if expect_copy is not None else candidate_copy
        rows = {path: normalize_rows(path, kind.ignore) for path in (wanted, before, after)}
        for key, path in (("before", before), ("after", after)):
            result[key] = {"file": path.name, "sha256": sha256(path), "rows": len(rows[path])}
        identity = identity_columns(rows[before][0], kind.identity) if rows[before] else ()
        diff = compare(rows[wanted], rows[before], rows[after], identity)
        result["diff"] = diff
        result["verdict"], result["refusal"] = verdict(outcome, diff)
        result["status"] = "ok"
    except Exception as exc:
        failed = True
        result["error"] = scrub(error_text(exc), out)
        result["traceback"] = scrub(traceback.format_exc(), out)
    except BaseException as exc:
        result["error"] = scrub(error_text(exc), out)
        result["traceback"] = scrub(traceback.format_exc(), out)
        raise
    finally:
        result["other_ea_pgm"] = other_ea_pgm(desktops)
        if session is not None:
            result["answered"] = session.answered
            result["dumps"] = session.dumps
            result["crashes"] = find_crashes([session], since, failed=failed, settings=settings)
        result["seconds"] = round(time.monotonic() - started, 1)
        result = scrub_all(result, out)
        (out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


# ---------------------------------------------------------------------------
# The pipeline command

# The three exports of each kind that ``pipeline`` checks, in the order that it makes them.
STAGES = ("start", "imported", "reopened")


def check_pipeline(
    project: Path,
    out: Path,
    imports: list[tuple[str, Path]],
    expect: list[tuple[str, Path]],
    save_as: str,
) -> tuple[Path, Path]:
    """Check the arguments of ``pipeline`` and return the paths of the copy and of the save.

    Raise RunnerError, before anything is written, in these cases:

    - *imports* or *expect* is empty.
    - A kind is not known, a file does not exist, or a file has a suffix that its kind does
      not import.
    - An *expect* kind is one that the runner does not export, or two *expect* files name
      the same kind.
    - ``check_paths`` refuses *project*, *out* or *save_as*.
    """
    if not imports:
        raise RunnerError("pipeline needs at least one --import.")
    if not expect:
        raise RunnerError("pipeline needs at least one --expect.")
    for what, kinds, files in (
        ("--import", sorted(KINDS), imports),
        ("--expect", ROUNDTRIP_KINDS, expect),
    ):
        for name, path in files:
            if name not in kinds:
                raise RunnerError(f"{what} takes one of {kinds}, not {name!r}.")
            if not path.is_file():
                raise RunnerError(f"{path} is not a file.")
            if path.suffix.lower() not in KINDS[name].suffixes:
                raise RunnerError(
                    f"{what} {path.name}: the runner reads {name} from "
                    f"{list(KINDS[name].suffixes)} files."
                )
    twice = sorted(name for name, n in Counter(name for name, _ in expect).items() if n > 1)
    if twice:
        raise RunnerError(f"--expect names {twice} more than once. Give one file per kind.")
    copy, target = check_paths(project, out, save_as)
    assert target is not None
    return copy, target


def reopen_diff(imported: list[Row], reopened: list[Row]) -> dict[str, Any]:
    """Compare the export after the imports with the export of the same kind after the reopen.

    The rows are multisets. ``lost`` holds the rows that the reopened project no longer
    exports, and ``gained`` the rows that it exports in addition. ``equal`` is True if both
    are empty.
    """
    before, after = Counter(imported), Counter(reopened)
    lost, gained = before - after, after - before
    return {
        "equal": not lost and not gained,
        "lost": _rows_of(lost, imported),
        "gained": _rows_of(gained, reopened),
    }


def pipeline(
    project: Path,
    out: Path,
    imports: list[tuple[str, Path]],
    expect: list[tuple[str, Path]],
    *,
    save_as: str = "pipeline.cmpv",
    record: bool = False,
    settings: Settings | None = None,
    lock_path: Path | None = None,
    exe: Path = cd.EA_PGM,
    desktop_factory: Callable[[], cd.Desktop] | None = None,
) -> dict[str, Any]:
    """Run ``pipeline`` and return what ``result.json`` holds. Write it to *out* as well.

    The run holds the C-more lock from start to end, over two EA-PGM sessions. In the
    first, it opens a copy of *project* and exports each kind of *expect* (``start``). It
    imports each file of *imports* in order, with overwrite off, and exports each kind again
    (``imported``). It saves the project as *out*/*save_as*, closes it and ends EA-PGM. In
    the second session, it opens the saved project, exports each kind a third time
    (``reopened``) and closes the project without saving. After each session's Close
    Project, it checks that EA-PGM is still running (``Session.check_alive``), so that a
    crash after the last step fails the run.

    For each kind of *expect*, ``compare`` checks the rows of the *expect* file against the
    ``start`` and ``imported`` exports, and against the ``start`` and ``reopened`` exports.
    ``reopen_diff`` checks that the ``reopened`` export holds the same rows as the
    ``imported`` one. The verdict is ``verdict_of`` over every import. It is ``accepted``
    only if no import showed a log and each of these checks matched for every kind.

    Raise RunnerError, before anything starts, if the arguments are wrong (see
    ``check_pipeline``). Every other error ends up in the result, whose ``status`` is then
    ``"failed"`` and whose ``verdict`` is None.
    """
    imports = [(k, p.resolve()) for k, p in imports]
    expect = [(k, p.resolve()) for k, p in expect]
    project = project.resolve()
    out = out.resolve()
    copy, target = check_pipeline(project, out, imports, expect, save_as)
    settings = settings or Settings()
    started = time.monotonic()
    since = datetime.now(UTC)
    failed = False
    result: dict[str, Any] = {
        "command": "pipeline",
        "status": "failed",
        "verdict": None,
        "refusal": [],
        "error": None,
        "crashes": [],
        "started": datetime.now().isoformat(timespec="seconds"),
        "ea_pgm": {"path": str(exe), "version": None},
        "other_ea_pgm": None,
        "git": git_state(),
        "options": {"save_as": save_as, "record": record, "timeout": settings.timeout},
        "project": {"file": project.name, "sha256": sha256(project)},
        "copy": None,
        "imports": [],
        "expect": [{"kind": k, "file": p.name, "sha256": sha256(p)} for k, p in expect],
        "saved_as": None,
        "exports": {},
        "answered": [],
        "dumps": [],
    }
    out.mkdir(parents=True, exist_ok=True)
    sessions: list[Session] = []
    desktops: list[cd.Desktop] = []
    factory = recording_factory(desktop_factory, desktops)
    owner = f"cmore_runner pipeline {project.name}"
    exports: dict[str, dict[str, Path]] = {name: {} for name, _ in expect}

    def export_all(s: Session, stage: str) -> None:
        for name in exports:
            exports[name][stage] = export_kind(s, f"{stage}_{name}", KINDS[name], f"{stage}_{name}")

    def run_session(desktop: cd.Desktop, pid: int, path: Path) -> Session:
        """Start a session on *desktop*, open the project *path* in it and return it."""
        session = Session(desktop, pid, out, settings, record)
        if sessions:
            # Go on with the numbers of the first session, so no dump overwrites another.
            session._dump_count = sessions[-1]._dump_count
        sessions.append(session)
        session.start()
        session.open(path)
        return session

    try:
        shutil.copyfile(project, copy)
        result["copy"] = {"file": copy.name, "sha256": sha256(copy)}
        import_copies = []
        for index, (name, path) in enumerate(imports, start=1):
            import_copy = out / f"import{index}_{name}{path.suffix}"
            shutil.copyfile(path, import_copy)
            import_copies.append((name, path, import_copy))
        expect_copies = {}
        for name, path in expect:
            expect_copies[name] = out / f"expect_{name}{path.suffix}"
            shutil.copyfile(path, expect_copies[name])
        outcomes = []
        # The two sessions run under one lock, so no other run starts EA-PGM between them.
        held = cd.CmoreLock(lock_path if lock_path is not None else cd.default_lock_path(), owner)
        with held:
            with cd.cmore_session(owner, exe=exe, desktop_factory=factory, held=held) as (
                desktop,
                pid,
            ):
                version = desktop.file_version(exe)
                result["ea_pgm"]["version"] = ".".join(map(str, version)) if version else None
                session = run_session(desktop, pid, copy)
                export_all(session, "start")
                for index, (name, path, import_copy) in enumerate(import_copies, start=1):
                    step = f"import{index}"
                    outcome = import_file(
                        session, step, KINDS[name], import_copy, False, out / f"{step}_log.csv"
                    )
                    outcomes.append(outcome)
                    result["imports"].append({"kind": name, "source": path.name, **outcome})
                export_all(session, "imported")
                session.save_as(target)
                result["saved_as"] = {"file": target.name, "sha256": sha256(target)}
                session.close()
                session.check_alive("the first Close Project")
            with cd.cmore_session(owner, exe=exe, desktop_factory=factory, held=held) as (
                desktop,
                pid,
            ):
                session = run_session(desktop, pid, target)
                export_all(session, "reopened")
                session.close()
                session.check_alive("the second Close Project")
        result["copy"]["sha256_after"] = sha256(copy)
        # The second session closes the saved project without saving, so it stays as it was.
        result["saved_as"]["sha256_after"] = sha256(target)
        all_equal = True
        for name, files in exports.items():
            kind = KINDS[name]
            wanted = normalize_rows(expect_copies[name], kind.ignore)
            rows = {stage: normalize_rows(files[stage], kind.ignore) for stage in STAGES}
            start = rows["start"]
            identity = identity_columns(start[0], kind.identity) if start else ()
            entry: dict[str, Any] = {
                stage: {"file": files[stage].name, "sha256": sha256(files[stage]), "rows": len(r)}
                for stage, r in rows.items()
            }
            entry["imported_diff"] = compare(wanted, start, rows["imported"], identity)
            entry["reopened_diff"] = compare(wanted, start, rows["reopened"], identity)
            entry["reopen"] = reopen_diff(rows["imported"], rows["reopened"])
            entry["equal"] = (
                entry["imported_diff"]["equal"]
                and entry["reopened_diff"]["equal"]
                and entry["reopen"]["equal"]
            )
            all_equal = all_equal and entry["equal"]
            result["exports"][name] = entry
        result["verdict"], result["refusal"] = verdict_of(outcomes, all_equal)
        result["status"] = "ok"
    except Exception as exc:
        failed = True
        result["error"] = scrub(error_text(exc), out)
        result["traceback"] = scrub(traceback.format_exc(), out)
    except BaseException as exc:
        result["error"] = scrub(error_text(exc), out)
        result["traceback"] = scrub(traceback.format_exc(), out)
        raise
    finally:
        result["other_ea_pgm"] = other_ea_pgm(desktops)
        for session in sessions:
            result["answered"] += session.answered
            result["dumps"] += session.dumps
        if sessions:
            result["crashes"] = find_crashes(sessions, since, failed=failed, settings=settings)
        result["seconds"] = round(time.monotonic() - started, 1)
        result = scrub_all(result, out)
        (out / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    opener = commands.add_parser(
        "open",
        help="open a copy of a project, optionally save it under a new name, and close it",
    )
    opener.add_argument("project", type=Path, help="the project to copy (.cmpv, .eap9, ...)")
    opener.add_argument(
        "--out", type=Path, required=True, help="a new or empty folder for the copy and results"
    )
    opener.add_argument(
        "--save-as", metavar="NAME", help="save the project as OUT/NAME (.cmpv or .eap9)"
    )
    opener.add_argument(
        "--editor",
        choices=sorted(cd.EDITORS),
        default="cm5",
        help="the C-more version to run: cm5 is 9.03, ea9 is 6.80 (default %(default)s)",
    )
    tripper = commands.add_parser(
        "roundtrip",
        help="import a file into a copy of a project and compare it with what the import changed",
    )
    tripper.add_argument("kind", choices=ROUNDTRIP_KINDS, help="what the file holds")
    tripper.add_argument("candidate", type=Path, help="the file to import")
    tripper.add_argument(
        "--project", type=Path, required=True, help="the project to copy (.cmpv, .eap9, ...)"
    )
    tripper.add_argument(
        "--pre",
        nargs=2,
        action="append",
        default=[],
        metavar=("KIND", "FILE"),
        help=f"import FILE first, without overwrite; KIND is one of {sorted(KINDS)}",
    )
    tripper.add_argument(
        "--overwrite", action="store_true", help="import the candidate with overwrite on"
    )
    tripper.add_argument(
        "--expect",
        type=Path,
        metavar="FILE",
        help="compare the exports with the rows of FILE instead of the candidate's rows",
    )
    tripper.add_argument(
        "--out", type=Path, required=True, help="a new or empty folder for the copies and results"
    )
    piper = commands.add_parser(
        "pipeline",
        help="import files into a copy of a project, save it, reopen it and compare the exports",
    )
    piper.add_argument(
        "--project", type=Path, required=True, help="the project to copy (.cmpv, .eap9, ...)"
    )
    piper.add_argument(
        "--import",
        dest="imports",
        nargs=2,
        action="append",
        required=True,
        metavar=("KIND", "FILE"),
        help=f"import FILE, in the order given, without overwrite; KIND is one of {sorted(KINDS)}",
    )
    piper.add_argument(
        "--expect",
        nargs=2,
        action="append",
        required=True,
        metavar=("KIND", "FILE"),
        help=f"export KIND and compare it with the rows of FILE; KIND is one of {ROUNDTRIP_KINDS}",
    )
    piper.add_argument(
        "--save-as",
        metavar="NAME",
        default="pipeline.cmpv",
        help="save the project as OUT/NAME (.cmpv, default %(default)s)",
    )
    piper.add_argument(
        "--out", type=Path, required=True, help="a new or empty folder for the copies and results"
    )
    for sub in (opener, tripper, piper):
        sub.add_argument(
            "--record", action="store_true", help="dump every window to OUT/record/ at every step"
        )
        sub.add_argument(
            "--timeout",
            type=float,
            default=Settings.timeout,
            help="seconds that one step may take (default %(default)s)",
        )
    args = parser.parse_args(argv)
    try:
        if args.command == "open":
            result = open_project(
                args.project,
                args.out,
                save_as=args.save_as,
                record=args.record,
                settings=Settings(timeout=args.timeout),
                editor=cd.EDITORS[args.editor],
            )
        elif args.command == "pipeline":
            result = pipeline(
                args.project,
                args.out,
                [(kind, Path(path)) for kind, path in args.imports],
                [(kind, Path(path)) for kind, path in args.expect],
                save_as=args.save_as,
                record=args.record,
                settings=Settings(timeout=args.timeout),
            )
        else:
            result = roundtrip(
                args.kind,
                args.candidate,
                args.project,
                args.out,
                pre=[(kind, Path(path)) for kind, path in args.pre],
                overwrite=args.overwrite,
                expect=args.expect,
                record=args.record,
                settings=Settings(timeout=args.timeout),
            )
    except RunnerError as exc:
        print(f"cmore_runner: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: v for k, v in result.items() if k != "traceback"}, indent=1))
    if result["status"] != "ok":
        return 1
    return 0 if result.get("verdict", ACCEPTED) == ACCEPTED else 1


if __name__ == "__main__":
    sys.exit(main())
