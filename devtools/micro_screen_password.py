"""Set the password option of a screen in the hidden EA1-PGM 4.51, and show which bytes of the file it changes.

uv run python devtools/micro_screen_password.py --out DIR

The run makes a project with two screens in DIR. Screen > Screen Option has a password option, and a check box for each
password group. For each case of `CASES`, the run sets them for screen 1 and saves the project with Save Project As as
DIR/<case>.mgp. DIR/result.json has the settings of both screens in each file, and the sections that differ from those
of the first case. The run types no password, so every group has the one of a new project.

`tests/fixtures/cmore-micro/v4.51/password.mgp` is the file of the case `one_group`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cmore_desktop as cd
import cmore_runner as cr
import micro_state

from pycmore.ea9._container import MICRO
from pycmore.ea9._records import parse_project
from pycmore.ea9.micro import write_micro
from tests.micro_candidates import micro_screen

TITLE, PAGE = "Screen Option", 2  # The third tab of the dialog is Password.
OPTION, ALL = "Password Option", "Enable All Passwords"
GROUPS = ("Managers", "Engineers", "Supervisors", "Maintenance")
GROUPS += ("Shift 1 Operators", "Shift 2 Operators", "Shift 3 Operators", "General")
# The groups of each case, or None if the password option is off. The cases follow each other in one project.
CASES: dict[str, tuple[str, ...] | None] = {
    "untouched": None,
    "one_group": GROUPS[:1],
    "last_group": GROUPS[-1:],
    "all_groups": GROUPS,
    "off_again": None,
    "no_group": (),
}
PSM_SETCURSEL = 0x0400 + 101


class PageDesktop(cd.Win32Desktop):
    """The desktop of the runner, which can also show another page of a dialog with tabs."""

    def show_page(self, hwnd: int, index: int) -> None:
        """Show the page *index*, from 0, of the dialog *hwnd*, as a click on its tab does.

        Raise ForeignWindowError, and send nothing, if this session did not start the program of *hwnd*.
        """
        self._check_owner(hwnd, cd.ForeignWindowError, "show a page of")
        if not self._show_page(hwnd, index):
            raise cr.RunnerError(f"The dialog {hwnd:#x} did not show its page {index}.")

    @cd._on_desktop_thread
    def _show_page(self, hwnd: int, index: int) -> bool:
        return bool(self._send(hwnd, PSM_SETCURSEL, index))


def set_groups(s: cr.Session, case: str, groups: tuple[str, ...] | None) -> None:
    """Set the password option of the open screen, and check only *groups*."""
    assert isinstance(s.desktop, PageDesktop)
    s.command(cd.MICRO_SCREEN_OPTION)
    window = s.settle(case, (), target=lambda w: w.title == TITLE and w.enabled)
    s.desktop.show_page(window.hwnd, PAGE)
    time.sleep(0.5)
    s.set_check(case, window, OPTION, groups is not None)
    if groups is not None:
        # The boxes of the groups are off while this one is checked.
        s.set_check(case, window, ALL, False)
        for group in GROUPS:
            s.set_check(case, window, group, group in groups)
    s.dump(case)
    s.click(case, window, "OK")
    s.settle(case, (), finished=lambda m: m.enabled)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True)
    project = out / "project.mgp"
    write_micro(project, [micro_screen(1, "Settings"), micro_screen(2, "Main")])
    result: dict[str, object] = {"git": cr.git_state(), "error": None}
    owner, session = "password option of a Micro screen", None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner, micro=True) as lock,
            micro_state.guard(result),
            cd.cmore_session(owner, editor=cd.MICRO, held=lock, desktop_factory=PageDesktop) as (
                desktop,
                pid,
            ),
        ):
            result["ea1_pgm"] = desktop.file_version(cd.MICRO.exe)
            session = cr.Session(desktop, pid, out, cr.Settings(), False, cd.MICRO)
            session.start()
            session.open(project)
            for case, groups in CASES.items():
                if case != "untouched":
                    set_groups(session, case, groups)
                session.save_as(out / f"{case}.mgp")
            session.close()
    except Exception as exc:
        result["error"] = cr.error_text(exc)
        raise
    finally:
        result["answered"] = session.answered if session else []
        result["files"] = compared(out)
        text = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")


def compared(out: Path) -> dict[str, object]:
    """Return the settings of the screens in each file of a case, and the numbers of the sections that differ."""
    found: dict[str, object] = {}
    first = None
    for case in CASES:
        if not (path := out / f"{case}.mgp").is_file():
            continue
        project = parse_project(path.read_bytes(), MICRO)
        first = first or project
        # The bytes from 10 to 60 of a section have the version and the date.
        pairs = zip(project.sections, first.sections, strict=True)
        found[case] = {
            "screens": {s.title: s.settings.hex(" ") for s in project.screens},
            "sections": [n for n, (a, b) in enumerate(pairs) if (a or b"")[60:] != (b or b"")[60:]],
            "sha256": cr.sha256(path),
        }
    return found


if __name__ == "__main__":
    main()
