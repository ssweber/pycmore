"""Import each Q5 candidate into a copy of the fixture project and export the result.

Run from the repo root, on a machine with C-more 9.03:

    uv run python tests/fixtures/cmore/v9.03/go-no-go/q5_message_import.py OUT [NAME ...]

NAME is `numbers` or `text`, and both run if you leave it out. Each candidate runs in its own
EA-PGM session, on a new copy of `fixture.cmpv` in `OUT/<NAME>/`. The script also copies
`q5_messages_<NAME>.xls` there and imports the copy. It never saves the project, and deletes
both copies when EA-PGM has ended. In each session it does this:

1. Message Database, Export, to `before.XLS`.
2. Message Database, Import of the candidate copy, with "My file contains a Header Row" on and
   "Overwrite existing messages" off, as the dialog opens.
3. Message Database, Export, to `after.XLS`.

The import passes only if C-more shows one "C-more HMI" box that says "Import Completed.", and
no log window.

It writes `OUT/<NAME>/result.json` with the EA-PGM version, the git SHA, the import options,
the SHA-256 of the project and of the candidate, the text of every window that the import
showed, and the rows of `after.XLS` that `before.XLS` does not hold. A window that the script
does not expect stops the run, and the script dumps every window (JSON and PNG) to `OUT/<NAME>/`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[4]
sys.path.insert(0, str(REPO / "devtools"))

import cmore_desktop as cd  # noqa: E402

from pycmore._xls import Cell, read_xls  # noqa: E402

sys.path.insert(0, str(HERE))
# Keep __pycache__ out of the fixtures folder. pytest imports this file too, so restore the flag.
_write_bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True
from q5_make_imports import MESSAGES  # noqa: E402

sys.dont_write_bytecode = _write_bytecode

FIXTURE = HERE.parent / "fixture.cmpv"
CANDIDATES = {
    "numbers": HERE / "q5_messages_numbers.xls",
    "text": HERE / "q5_messages_text.xls",
}
# Windows that EA-PGM shows during the whole session.
_ALWAYS = ("C-more HMI (Ver9.03)", "Message Database")


class UnexpectedWindowError(RuntimeError):
    """Raised when EA-PGM shows a window that the script does not expect."""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _control(
    desktop: cd.Desktop,
    hwnd: int,
    *,
    cid: int | None = None,
    cls: str = "",
    text: str | None = None,
) -> cd.Control:
    for c in desktop.controls(hwnd):
        if (
            (cid is None or c.id == cid)
            and (text is None or c.text == text)
            and (cls == "" or c.cls == cls or cd.is_class(c.cls, cls.casefold()))
        ):
            return c
    raise LookupError(f"No control id={cid} cls={cls!r} text={text!r} in window {hwnd:#x}.")


def _expected(window: cd.Window, allowed: tuple[str, ...]) -> bool:
    if window.cls.startswith("UAC"):
        return True  # The input indicator that Windows adds to EA-PGM's process.
    return any(window.title.startswith(t) for t in (*_ALWAYS, *allowed))


class Session:
    def __init__(self, desktop: cd.Desktop, pid: int, out: Path) -> None:
        self.desktop = desktop
        self.pid = pid
        self.out = out
        self.step = 0
        self.seen: list[dict[str, object]] = []

    def dump(self, label: str) -> Path:
        self.step += 1
        return cd.dump(self.desktop, self.pid, self.out, f"{self.step:02d}_{label}")

    def wait(
        self,
        title: str,
        allowed: tuple[str, ...] = (),
        timeout: float = 30.0,
        cls: str | None = None,
        untitled: bool = False,
    ) -> cd.Window:
        """Return the window called *title*. Stop on a window that is not in *allowed*.

        If *untitled* is True, a window without a title is also allowed. EA-PGM shows one
        while it starts.
        """
        end = time.monotonic() + timeout
        while True:
            windows = self.desktop.windows(self.pid)
            for w in windows:
                if w.title == title and (cls is None or w.cls == cls):
                    return w
            for w in windows:
                if untitled and not w.title:
                    continue
                if not _expected(w, (title, *allowed)):
                    path = self.dump("unexpected")
                    raise UnexpectedWindowError(f"Unexpected window {w.title!r}. See {path}.")
            if time.monotonic() >= end:
                path = self.dump("timeout")
                raise TimeoutError(f"No window {title!r} after {timeout} s. See {path}.")
            time.sleep(0.25)

    def wait_gone(self, title: str, timeout: float = 30.0) -> None:
        """Wait until no window is called *title*."""
        end = time.monotonic() + timeout
        while any(w.title == title for w in self.desktop.windows(self.pid)):
            if time.monotonic() >= end:
                path = self.dump("still_open")
                raise TimeoutError(f"{title!r} is still open after {timeout} s. See {path}.")
            time.sleep(0.25)

    def record(self, window: cd.Window) -> list[str]:
        texts = [c.text for c in self.desktop.controls(window.hwnd) if c.visible and c.text]
        self.seen.append({"title": window.title, "class": window.cls, "texts": texts})
        return texts

    def press(self, hwnd: int, timeout: float = 5.0) -> cd.Pressed:
        return self.desktop.press(hwnd, timeout=timeout)


def _open_project(s: Session, project: Path) -> cd.Window:
    main = s.wait(
        "C-more HMI (Ver9.03)", ("Start a Project", "What's New"), timeout=90, untitled=True
    )
    time.sleep(5)
    s.desktop.command(main.hwnd, cd.OPEN_PROJECT)
    dialog = s.wait("Open", ("Start a Project", "What's New"), cls="#32770")
    s.desktop.set_text(_control(s.desktop, dialog.hwnd, cid=1148, cls="Edit").hwnd, str(project))
    s.press(_control(s.desktop, dialog.hwnd, cid=1, cls="Button").hwnd)
    # EA-PGM shows a "Project Reading" progress window while it opens the project.
    s.wait(
        f"C-more HMI (Ver9.03) - [{project.name} - #1 Screen 1]",
        ("Start a Project", "Open", "Project Reading"),
        timeout=60,
    )
    for w in s.desktop.windows(s.pid):
        if w.title.startswith("Start a Project"):
            s.press(_control(s.desktop, w.hwnd, cid=2, cls="Button").hwnd)
    return main


def _ok_box(s: Session, allowed: tuple[str, ...] = ()) -> list[str]:
    box = s.wait("C-more HMI", allowed, cls="#32770", timeout=60)
    texts = s.record(box)
    s.press(_control(s.desktop, box.hwnd, text="OK").hwnd)
    return texts


def _export(s: Session, msgdb: cd.Window, folder: Path, name: str) -> Path:
    s.press(_control(s.desktop, msgdb.hwnd, text="Export", cls="button").hwnd, timeout=2)
    dialog = s.wait("Export Message Database")
    edits = [c for c in s.desktop.controls(dialog.hwnd) if cd.is_class(c.cls, "edit")]
    file_edit = next(c for c in edits if c.text == "MsgDB")
    folder_edit = next(c for c in edits if c is not file_edit)
    s.desktop.set_text(folder_edit.hwnd, str(folder))
    s.desktop.set_text(file_edit.hwnd, name)
    s.press(_control(s.desktop, dialog.hwnd, text="Export", cls="button").hwnd, timeout=2)
    texts = _ok_box(s, ("Export Message Database",))
    if "Export Completed." not in texts:
        raise RuntimeError(f"Export did not complete: {texts}")
    s.wait_gone("C-more HMI")
    s.wait_gone("Export Message Database")
    for path in folder.iterdir():
        if path.stem == name and path.suffix.lower() == ".xls":
            return path
    raise FileNotFoundError(f"C-more wrote no {name}.xls in {folder}.")


def _import(s: Session, msgdb: cd.Window, candidate: Path) -> dict[str, object]:
    s.press(_control(s.desktop, msgdb.hwnd, text="Import", cls="button").hwnd, timeout=2)
    dialog = s.wait("Open", cls="#32770")
    s.desktop.set_text(_control(s.desktop, dialog.hwnd, cid=1148, cls="Edit").hwnd, str(candidate))
    s.press(_control(s.desktop, dialog.hwnd, cid=1, cls="Button").hwnd, timeout=2)
    options = s.wait("Import Message Database")
    header = s.desktop.accessible(
        _control(s.desktop, options.hwnd, text="My file contains a Header Row").hwnd
    )
    overwrite = s.desktop.accessible(
        _control(s.desktop, options.hwnd, text="Overwrite existing messages").hwnd
    )
    if header is None or overwrite is None or not header.checked or overwrite.checked:
        path = s.dump("options")
        raise RuntimeError(f"The import options are not the defaults. See {path}.")
    s.dump("import_options")
    s.press(_control(s.desktop, options.hwnd, text="Import", cls="button").hwnd, timeout=2)
    # C-more ends an import with a "C-more HMI" box, or shows a log of the rows it refused.
    end = time.monotonic() + 120
    while time.monotonic() < end:
        windows = s.desktop.windows(s.pid)
        for w in windows:
            if not _expected(w, ("Import Message Database", "Open", "C-more HMI")) and (
                "Log" not in w.title
            ):
                path = s.dump("unexpected")
                raise UnexpectedWindowError(f"Unexpected window {w.title!r}. See {path}.")
        if any(_ends_import(w) for w in windows):
            # A log may open next to the box. Wait a moment, then read every window.
            time.sleep(1.0)
            s.dump("import_end")
            ended: list[dict[str, object]] = []
            clean: list[bool] = []
            for w in s.desktop.windows(s.pid):
                if not _ends_import(w):
                    continue
                log_rows = None
                for c in s.desktop.controls(w.hwnd):
                    if cd.is_class(c.cls, "syslistview32"):
                        log_rows = s.desktop.list_view_count(c.hwnd)
                texts = s.record(w)
                ended.append({"title": w.title, "texts": texts, "log_rows": log_rows})
                clean.append(
                    w.title == "C-more HMI" and "Import Completed." in texts and log_rows is None
                )
            completed = clean == [True]
            return {
                "completed": completed,
                "windows": ended,
                "header_row": True,
                "overwrite": False,
            }
        time.sleep(0.25)
    path = s.dump("timeout")
    raise TimeoutError(f"The import did not end. See {path}.")


def _ends_import(window: cd.Window) -> bool:
    """Return whether *window* is the box or the log that ends an import."""
    return (window.cls == "#32770" and window.title == "C-more HMI") or "Log" in window.title


def _typed(rows: list[list[Cell]]) -> list[list[tuple[str, Cell]]]:
    # True == 1 in Python, so compare the type of each cell as well as its value.
    return [[(type(v).__name__, v) for v in row] for row in rows]


def _added(before: Path, after: Path) -> list[list[Cell]]:
    _, old = read_xls(before)
    _, new = read_xls(after)
    return [row for row in new[2:] if _typed([row])[0] not in _typed(old[2:])]


def run(name: str, out: Path) -> dict[str, object]:
    folder = (out / name).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    project = folder / "q5_project.cmpv"
    shutil.copyfile(FIXTURE, project)
    # Import a copy, so that EA-PGM never opens the committed file.
    candidate = folder / CANDIDATES[name].name
    shutil.copyfile(CANDIDATES[name], candidate)
    result: dict[str, object] = {
        "candidate": candidate.name,
        "candidate_sha256": _sha256(candidate),
        "project_sha256": _sha256(project),
        "ea_pgm": str(cd.EA_PGM),
        "git_sha": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
        ).stdout.strip(),
    }
    try:
        _session(name, project, candidate, folder, result)
    finally:
        # The copies equal the committed files, as their hashes in result.json show. EA-PGM
        # has ended and never saved the project.
        project.unlink(missing_ok=True)
        candidate.unlink(missing_ok=True)
        (folder / "result.json").write_text(
            json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8"
        )
    return result


def _session(
    name: str, project: Path, candidate: Path, folder: Path, result: dict[str, object]
) -> None:
    with cd.cmore_session(f"q5 message import {name} (bob/numbers)") as (desktop, pid):
        result["ea_pgm_version"] = ".".join(map(str, desktop.file_version(cd.EA_PGM) or ()))
        s = Session(desktop, pid, folder)
        try:
            main = _open_project(s, project)
            desktop.command(main.hwnd, cd.MESSAGE_DATABASE)
            msgdb = s.wait("Message Database")
            time.sleep(1)
            before = _export(s, msgdb, folder, "before")
            imported = _import(s, msgdb, candidate)
            result["import"] = imported
            if not imported["completed"]:
                raise RuntimeError(f"The import did not complete cleanly: {imported}.")
            for w in desktop.windows(pid):
                if w.title == "C-more HMI":
                    s.press(_control(desktop, w.hwnd, text="OK").hwnd)
            s.wait_gone("C-more HMI")
            s.wait_gone("Import Message Database")
            msgdb = s.wait("Message Database")
            time.sleep(1)
            after = _export(s, msgdb, folder, "after")
            added = _added(before, after)
            result["added_rows"] = added
            # Both candidates hold the same messages. C-more's export uses number and
            # boolean cells, so the added rows are compared with the typed rows.
            result["added_rows_equal_messages"] = _typed(added) == _typed(MESSAGES)
        finally:
            result["windows"] = s.seen


def main() -> None:
    out = Path(sys.argv[1])
    for name in sys.argv[2:] or list(CANDIDATES):
        result = run(name, out)
        imported = result["import"]
        assert isinstance(imported, dict)
        print(
            name,
            "completed:",
            imported["completed"],
            "added_rows_equal_messages:",
            result["added_rows_equal_messages"],
        )


if __name__ == "__main__":
    main()
