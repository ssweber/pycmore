"""Open a copy of a C-more project in EA-PGM 9.03 on a hidden desktop, then close it.

    uv run python devtools/cmore_runner.py open PROJECT --out DIR [--save-as NAME] [--record]

``open`` copies PROJECT into DIR and opens the copy. It answers the prompts that EA-PGM shows
at startup and while it opens or converts a project. With ``--save-as NAME`` it saves the
project as DIR/NAME. Then it closes the project without saving and ends EA-PGM. DIR must be
empty or not exist yet. The runner writes nothing outside DIR.

The runner stops when it sees a window that it does not know, or when a step does not finish
within ``--timeout`` seconds. Before it stops, it writes every window of EA-PGM (JSON and PNG)
to DIR/record/. With ``--record`` it also writes them at every step. EA-PGM ends and the C-more
lock is freed in every case. DIR/result.json records what happened. It names the project by
its file name and sha256, and it writes ``<out>`` for DIR and ``~`` for your home folder.

If you put DIR inside the repository, put it under ``tmp/``, which git ignores. The dumps
hold window text, such as the paths in EA-PGM's dialogs.

The rules about what the runner may send to EA-PGM live in ``cmore_desktop``. This module
only decides which window to wait for and which button to press.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cmore_desktop as cd  # noqa: E402

# The main frame's title with no project open. The version prompt and the "Save changes"
# prompt have the same title, so the runner tells them apart by class and by text.
MAIN_TITLE = "C-more HMI (Ver9.03)"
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
SAVE_CHANGES = Prompt("Save changes", MAIN_TITLE, "&No", exact=True, text="Save changes to")

STARTUP_PROMPTS = (WHATS_NEW,)
OPEN_PROMPTS = (
    WHATS_NEW,
    OLDER_VERSION,
    PROJECT_CONVERSION,
    PANEL_RESOLUTION,
    PROJECT_READING,
    CONVERSION_RESULTS,
)
SAVE_PROMPTS = (WHATS_NEW, PROJECT_READING)
CLOSE_PROMPTS = (WHATS_NEW, SAVE_CHANGES)


def is_main(window: cd.Window) -> bool:
    """Return whether *window* is EA-PGM's main frame (an MFC ``Afx:`` window)."""
    return window.cls.startswith("Afx:") and window.title.startswith(MAIN_TITLE)


def main_title_for(file_name: str) -> str:
    """Return the start of the main frame's title while the project *file_name* is open.

    The title goes on with the screen: ``C-more HMI (Ver9.03) - [base_T4W.cmpv - #1 Screen 1]``.
    """
    return f"{MAIN_TITLE} - [{file_name} - "


def scrub(text: str, out: Path) -> str:
    """Return *text* with the path of *out* replaced by ``<out>`` and the user's home folder
    by ``~``. A run's result.json then names no user folder."""
    for folder, short in ((out, "<out>"), (Path.home(), "~")):
        for form in {str(folder), folder.as_posix()}:
            text = text.replace(form, short)
    return text


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass
class Settings:
    """How long the runner waits.

    *timeout* is the longest that one step may take. A window that the runner does not know
    stops the run once it has been up for *grace* seconds. EA-PGM shows some windows only for
    a moment. Live runs saw a WinForms window with no title for a few seconds after a project
    opened.
    """

    timeout: float = 120.0
    grace: float = 10.0
    poll: float = 0.25
    press_timeout: float = 5.0


@dataclass
class Session:
    """One EA-PGM on the hidden desktop, and what the runner has done with it."""

    desktop: cd.Desktop
    pid: int
    out: Path
    settings: Settings = field(default_factory=Settings)
    record: bool = False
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
    ) -> cd.Window:
        """Answer *prompts* until the step is over, and return the window that ends it.

        With *target*, the step is over when a window matches *target* and no prompt is up,
        not even a progress window. That window is returned. Without *target*, the step is over
        when the main frame is the only window and *finished* returns True for it. The main
        frame is returned.

        Raise UnexpectedWindowError if a window that is neither the main frame, the target nor
        one of *prompts* stays up for ``grace`` seconds. The runner presses nothing while such
        a window is up. Raise StepTimeoutError if the step is not over within ``timeout``
        seconds.
        """
        settings = self.settings
        end = time.monotonic() + settings.timeout
        unknown_since: dict[int, float] = {}
        while True:
            now = time.monotonic()
            windows = self._windows()
            mains = [w for w in windows if is_main(w)]
            if mains:
                self.main = mains[0]
            found = [w for w in windows if target is not None and target(w)]
            others = [w for w in windows if not is_main(w) and w not in found]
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
                if found and not known:
                    return found[0]
                if (
                    target is None
                    and not known
                    and self.main is not None
                    and mains
                    and (finished is None or finished(self.main))
                ):
                    return self.main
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

    def command(self, command_id: int) -> None:
        if self.main is None:
            raise RunnerError("The runner has not found EA-PGM's main frame.")
        self.desktop.command(self.main.hwnd, command_id)

    def file_dialog(self, step: str, title: str, path: Path) -> None:
        """Wait for the file dialog *title*, enter *path* and press its OK button (id 1)."""
        dialog = self.settle(
            step, STARTUP_PROMPTS, target=lambda w: w.cls == "#32770" and w.title == title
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
            "startup", STARTUP_PROMPTS, finished=lambda m: m.enabled and m.title == MAIN_TITLE
        )
        self._maybe_dump("startup_done")

    def open(self, project: Path) -> None:
        """Open *project* and answer the prompts of an older project."""
        self.command(cd.OPEN_PROJECT)
        self.file_dialog("open", "Open", project)
        self.settle(
            "open",
            OPEN_PROMPTS,
            finished=lambda m: m.enabled and m.title.startswith(main_title_for(project.name)),
        )
        self._maybe_dump("open_done")

    def save_as(self, path: Path) -> None:
        """Save the open project as *path*."""
        self.command(cd.SAVE_PROJECT_AS)
        self.file_dialog("save_as", "Save As", path)
        self.settle(
            "save_as",
            SAVE_PROMPTS,
            finished=lambda m: m.enabled and m.title.startswith(main_title_for(path.name)),
        )
        if not path.is_file():
            raise self._fail(
                RunnerError, f"EA-PGM did not write {path} after Save As.", "save_as_missing"
            )
        self._maybe_dump("save_as_done")

    def close(self) -> None:
        """Close the project. If EA-PGM asks to save the changes, answer No."""
        self.command(cd.CLOSE_PROJECT)
        self.settle("close", CLOSE_PROMPTS, finished=lambda m: m.enabled and m.title == MAIN_TITLE)
        self._maybe_dump("close_done")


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


def check_paths(project: Path, out: Path, save_as: str | None) -> tuple[Path, Path | None]:
    """Check the arguments of ``open`` and return the paths of the copy and of the Save As.

    Raise RunnerError, before anything is written, in these cases:

    - *project* is not a file with a suffix that EA-PGM opens.
    - *out* is a file, or a folder that is not empty.
    - *save_as* is not a bare file name ending in ``.cmpv``, or it is the copy's name.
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
        if Path(save_as).suffix.lower() != ".cmpv":
            raise RunnerError(f"--save-as needs a name that ends in .cmpv: {save_as!r}.")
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
    exe: Path = cd.EA_PGM,
    desktop_factory: Callable[[], cd.Desktop] | None = None,
) -> dict[str, Any]:
    """Run ``open`` and return what ``result.json`` holds. Write it to *out* as well.

    Raise RunnerError, before anything starts, if the arguments are wrong (see
    ``check_paths``). Every other error ends up in the result, whose ``status`` is then
    ``"failed"``.
    """
    project = project.resolve()
    out = out.resolve()
    copy, target = check_paths(project, out, save_as)
    settings = settings or Settings()
    started = time.monotonic()
    result: dict[str, Any] = {
        "command": "open",
        "status": "failed",
        "error": None,
        "started": datetime.now().isoformat(timespec="seconds"),
        "ea_pgm": {"path": str(exe), "version": None},
        "git": git_state(),
        "options": {"save_as": save_as, "record": record, "timeout": settings.timeout},
        "project": {"file": project.name, "sha256": sha256(project)},
        "copy": None,
        "saved_as": None,
        "answered": [],
        "dumps": [],
    }
    out.mkdir(parents=True, exist_ok=True)
    session: Session | None = None
    try:
        shutil.copyfile(project, copy)
        result["copy"] = {"file": copy.name, "sha256": sha256(copy)}
        with cd.cmore_session(
            f"cmore_runner open {project.name}",
            lock_path=lock_path,
            exe=exe,
            desktop_factory=desktop_factory,
        ) as (desktop, pid):
            version = desktop.file_version(exe)
            result["ea_pgm"]["version"] = ".".join(map(str, version)) if version else None
            session = Session(desktop, pid, out, settings, record)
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
        result["error"] = scrub(f"{type(exc).__name__}: {exc}", out)
        result["traceback"] = scrub(traceback.format_exc(), out)
    except BaseException as exc:
        # Ctrl+C or SystemExit. Record it, then let it end the program.
        result["error"] = scrub(f"{type(exc).__name__}: {exc}", out)
        result["traceback"] = scrub(traceback.format_exc(), out)
        raise
    finally:
        if session is not None:
            result["answered"] = session.answered
            result["dumps"] = session.dumps
        result["seconds"] = round(time.monotonic() - started, 1)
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
    opener.add_argument("--save-as", metavar="NAME", help="save the project as OUT/NAME (.cmpv)")
    opener.add_argument(
        "--record", action="store_true", help="dump every window to OUT/record/ at every step"
    )
    opener.add_argument(
        "--timeout",
        type=float,
        default=Settings.timeout,
        help="seconds that one step may take (default %(default)s)",
    )
    args = parser.parse_args(argv)
    try:
        result = open_project(
            args.project,
            args.out,
            save_as=args.save_as,
            record=args.record,
            settings=Settings(timeout=args.timeout),
        )
    except RunnerError as exc:
        print(f"cmore_runner: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: v for k, v in result.items() if k != "traceback"}, indent=1))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
