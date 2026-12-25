"""Delete screens of a C-more Micro project in the hidden EA1-PGM, and count the uses of the tags again.

uv run python devtools/micro_delete_screens.py PROJECT.mgp --out DIR --first N [--count]

The run works on a copy of PROJECT in DIR and saves the result as DIR/deleted.mgp. It uses Screen > Delete
Screen for the N screens with the lowest numbers, because EA1-PGM selects the first screen of its list by
itself. The run fails if the saved project lacks any other screen. With --count, it then opens the Tag Name
Database, presses OK there, and saves DIR/counted.mgp too. DIR/result.json records the run and the hash of the
project. The run stops at any dialog that it does not know.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import cmore_desktop as cd
import cmore_runner as cr
import micro_folder
import micro_state

from pycmore.ea9._container import MICRO
from pycmore.ea9._records import parse_project

CONFIRM = cr.Prompt(
    "Confirm the deletion",
    cd.MICRO.open_title,
    "&Yes",
    exact=True,
    text="Are you sure you want to delete screen?",
)


def delete_screens(s: cr.Session, count: int) -> None:
    """Delete the first *count* screens of the list."""

    def is_dialog(window: cd.Window) -> bool:
        return window.cls == "#32770" and window.title == "Delete Screen"

    def rows(window: cd.Window) -> int | None:
        found = next(c for c in s.desktop.controls(window.hwnd) if c.cls == "SysListView32")
        return s.desktop.list_view_count(found.hwnd)

    for _ in range(count):
        # After a deletion the list has no selected screen, so open the dialog for each screen.
        s.command(cd.MICRO_DELETE_SCREEN)
        window = s.settle("delete", (), target=lambda w: is_dialog(w) and w.enabled)
        before = rows(window)
        assert before is not None
        s.click("delete", window, "Delete")
        s.settle(
            "delete",
            (CONFIRM,),
            background=is_dialog,
            target=lambda w, left=before - 1: is_dialog(w) and w.enabled and rows(w) == left,
        )
        s.dump("deleted")
        s.click("delete", window, "Close")
        s.settle("delete", ())


def count_uses(s: cr.Session) -> None:
    """Open the Tag Name Database and press OK there."""
    s.command(cd.MICRO_TAG_NAME_DATABASE)
    window = s.settle("count", (), target=lambda w: w.title == "Tag Name Database" and w.enabled)
    s.dump("count")
    s.click("count", window, "OK")
    s.settle("count", ())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--first", type=int, required=True, metavar="N")
    parser.add_argument("--count", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    copy = out / "project.mgp"
    micro_folder.copy_project(args.project, copy, out)
    old = sorted(s.number for s in parse_project(copy.read_bytes(), MICRO).screens)
    owner = "deletion of Micro screens"
    result: dict[str, object] = {
        "git": cr.git_state(),
        "project": {"file": args.project.name, "sha256": cr.sha256(args.project)},
        "deleted": old[: args.first],
        "error": None,
    }
    session = None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner, micro=True) as lock,
            micro_state.guard(result),
            cd.cmore_session(owner, editor=cd.MICRO, held=lock) as (desktop, pid),
        ):
            result["ea1_pgm"] = desktop.file_version(cd.MICRO.exe)
            session = cr.Session(desktop, pid, out, cr.Settings(timeout=30), False, cd.MICRO)
            session.start()
            session.open(copy)
            delete_screens(session, args.first)
            session.save_as(out / "deleted.mgp")
            left = parse_project((out / "deleted.mgp").read_bytes(), MICRO).screens
            if sorted(s.number for s in left) != old[args.first :]:
                raise cr.RunnerError("EA1-PGM deleted other screens than the first ones.")
            if args.count:
                count_uses(session)
                session.save_as(out / "counted.mgp")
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
