"""Delete screens of a project and change the numbers of others, in a hidden C-more.

    uv run python devtools/renumber_screens.py PROJECT --out DIR delete:1 delete:2 rename:101:1 rename:102:2

The steps run in the order that you give. `delete:1` uses Screen > Delete Screen for screen 1, and
`rename:101:1` uses Screen > Rename Screen to give screen 101 the number 1. The ending of PROJECT chooses
the program: C-more 9.03, the EA9 editor or C-more Micro. In 9.03, the runner does not send Delete Screen.

The run works on a copy of PROJECT in DIR. It saves the result as DIR/renumbered with the ending of PROJECT,
opens that file again and compares the Screen List with the steps. DIR/result.json records the run. The run
stops at any dialog that it does not know, such as the error for a number that another screen has.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import time
from contextlib import nullcontext
from pathlib import Path
from typing import cast

import cmore_desktop as cd
import cmore_runner as cr
import ea9_sheet
import micro_folder
import micro_state
from micro_delete_screens import delete_screens

from pycmore.live._screens import _click_point, _item_screen
from pycmore.live._win32 import System

RENAME = "Rename Screen"
OLD_NUMBER, NEW_NUMBER = 1317, 1320  # Control ids in the dialog, the same in the three programs.
Step = tuple[str, int, int]
Listed = tuple[int, dict[int, int]]


class Screens:
    """The Screen List of the project that is open in *s*."""

    def __init__(self, s: cr.Session) -> None:
        desktop = s.desktop
        assert isinstance(desktop, ea9_sheet.SheetDesktop) and desktop.temp_folder is not None
        system = ea9_sheet._SessionSystem(desktop.temp_folder)
        self.s = s
        self.system = cast(System, ea9_sheet._OnDesktop(desktop, system))

    def active(self) -> int | None:
        """Return the number in the title of the main window, such as 101 in `[a.mgp - #101 Main]`."""
        titles = [w.title for w in self.s.desktop.windows(self.s.pid) if w.hwnd == self._main()]
        found = [match for title in titles if (match := re.search(r" - #(\d+) ", title))]
        return int(found[0][1]) if found else None

    def _main(self) -> int:
        assert self.s.main is not None
        return self.s.main.hwnd

    def _listed(self) -> Listed:
        """Return the handle of the Screen List, and the index of each screen by its number."""
        for control in self.s.desktop.controls(self._main()):
            if control.visible and cd.is_class(control.cls, "syslistview32"):
                items = self.system.list_items(control.hwnd) or []
                screens = [_item_screen(item) for item in items]
                if screens and None not in screens:
                    return control.hwnd, {
                        x.number: n for n, x in enumerate(screens) if x is not None
                    }
        raise cr.RunnerError("The program shows no Screen List.")

    def numbers(self) -> list[int]:
        return sorted(self._listed()[1])

    def show(self, number: int) -> None:
        """Double-click the screen *number* in the Screen List, unless it is the active one."""
        if self.active() == number:
            return
        box, index = self._listed()
        if number not in index:
            raise cr.RunnerError(f"The Screen List has no screen {number}.")
        self.system.scroll_to_item(box, index[number])
        item = self.system.list_item(box, index[number])
        point = _click_point(self.system, box, index[number], item) if item else None
        if point is None:
            raise cr.RunnerError(f"The Screen List shows no place to click for screen {number}.")
        self.system.post_double_click(box, *point)
        end = time.monotonic() + self.s.settings.timeout
        while self.active() != number:
            if time.monotonic() > end:
                self.s.dump("not_shown")
                raise cr.RunnerError(f"The program did not show screen {number}.")
            time.sleep(0.2)
        self.s.settle("show", (), finished=lambda main: main.enabled)

    def rename(self, old: int, new: int) -> None:
        """Give the screen *old* the number *new* in Screen > Rename Screen."""
        s = self.s
        self.show(old)
        s.command(cd.RENAME_SCREEN)
        window = s.settle("rename", (), target=lambda w: w.title == RENAME and w.enabled)
        fields = {c.id: c.hwnd for c in s.desktop.controls(window.hwnd)}
        # The dialog changes the active screen, whichever that is.
        if (shown := s.desktop.read_text(fields[OLD_NUMBER])) != str(old):
            raise cr.RunnerError(f"The dialog shows screen {shown}, not {old}.")
        s.desktop.set_text(fields[NEW_NUMBER], str(new))
        if (shown := s.desktop.read_text(fields[NEW_NUMBER])) != str(new):
            raise cr.RunnerError(f"The dialog shows the new number {shown}, not {new}.")
        s.dump("rename")
        s.click("rename", window, "Rename")
        s.settle("rename", (), finished=lambda main: main.enabled)


def parse_step(text: str) -> Step:
    match = re.fullmatch(r"(delete):(\d+)|(rename):(\d+):(\d+)", text)
    if match is None:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a step such as delete:1 or rename:101:1."
        )
    if match[1]:
        return "delete", int(match[2]), 0
    return "rename", int(match[4]), int(match[5])


def renumber(s: cr.Session, steps: list[Step]) -> list[int]:
    """Take *steps* in the open project and return the numbers of its screens after them."""
    screens = Screens(s)
    numbers = screens.numbers()
    for kind, number, new in steps:
        if number not in numbers:
            raise cr.RunnerError(f"The project has no screen {number}. It has {numbers}.")
        if kind == "delete":
            numbers = delete_screens(s, [number], numbers)
        else:
            screens.rename(number, new)
            numbers = sorted({*numbers, new} - {number})
    return numbers


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("steps", type=parse_step, nargs="+", metavar="STEP")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=cr.STEP_TIMEOUT)
    args = parser.parse_args()
    suffix = args.project.suffix.lower()
    editor = next((e for e in cd.EDITORS.values() if e.suffix == suffix), None)
    if editor is None:
        parser.error(f"{args.project} is not a project of C-more.")
    out = args.out.resolve()
    out.mkdir(parents=True)
    copy, saved = out / f"project{suffix}", out / f"renumbered{suffix}"
    is_micro = editor == cd.MICRO
    if is_micro:
        micro_folder.copy_project(args.project, copy, out)
    else:
        shutil.copyfile(args.project, copy)
    owner = "new numbers of screens"
    result: dict[str, object] = {
        "git": cr.git_state(),
        "project": {"file": args.project.name, "sha256": cr.sha256(args.project)},
        "steps": args.steps,
        "error": None,
    }
    session = None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner, micro=is_micro) as lock,
            micro_state.guard(result) if is_micro else nullcontext(),
            cd.cmore_session(
                owner, editor=editor, held=lock, desktop_factory=ea9_sheet.SheetDesktop
            ) as (desktop, pid),
        ):
            result["version"] = desktop.file_version(editor.exe)
            settings = cr.Settings(timeout=args.timeout)
            session = cr.Session(desktop, pid, out, settings, False, editor)
            session.start()
            session.open(copy)
            result["screens"] = expected = renumber(session, args.steps)
            session.save_as(saved)
            session.close()
            session.open(saved)
            if (found := Screens(session).numbers()) != expected:
                raise cr.RunnerError(f"The saved project has the screens {found}, not {expected}.")
            session.close()
    except Exception as exc:
        result["error"] = cr.error_text(exc)
        raise
    finally:
        result["answered"] = session.answered if session else []
        text = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
