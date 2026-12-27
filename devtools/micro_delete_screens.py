"""Delete screens of a C-more Micro project in the hidden EA1-PGM, and count the uses of the tags again.

uv run python devtools/micro_delete_screens.py PROJECT.mgp --out DIR --first N [--count]

The run works on a copy of PROJECT in DIR and saves the result as DIR/deleted.mgp. It uses Screen > Delete
Screen for the N screens with the lowest numbers. The run fails if the saved project lacks any other screen. If
N is the number of all screens, the saved project has an empty screen 1, which EA1-PGM makes. With --count, the
run then opens the Tag Name Database, presses OK there, and saves DIR/counted.mgp too. DIR/result.json records
the run and the hash of the project. The run stops at any dialog that it does not know.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Iterable
from pathlib import Path

import cmore_desktop as cd
import cmore_runner as cr
import micro_folder
import micro_state

from pycmore.ea9._container import MICRO
from pycmore.ea9._records import parse_project


def delete_screens(s: cr.Session, numbers: Iterable[int], screens: Iterable[int]) -> list[int]:
    """Delete the screens *numbers* and return the numbers of the screens that are left.

    *screens* has the numbers of all screens of the open project. The dialog lists them in this order.
    `renumber_screens.py` calls this for the EA9 editor too.
    """
    left = sorted(screens)
    this = "" if s.editor == cd.MICRO else "this "
    question = f"Are you sure you want to delete {this}screen?"
    title = s.editor.open_title
    prompts = (
        cr.Prompt("Confirm the deletion", title, "&Yes", exact=True, text=question),
        # The EA9 editor shows this for the screen of a window, and then deletes the screen.
        cr.Prompt("Screen of a window", title, "OK", exact=True, text="Warning GUI-222"),
    )

    def is_dialog(window: cd.Window) -> bool:
        return window.cls == "#32770" and window.title == "Delete Screen"

    def view(window: cd.Window) -> int:
        return next(c.hwnd for c in s.desktop.controls(window.hwnd) if c.cls == "SysListView32")

    def count(window: cd.Window) -> int | None:
        return s.desktop.list_view_count(view(window))

    for number in numbers:
        # After a deletion the button Delete is off, so open the dialog for each screen.
        if s.editor != cd.MICRO and len(left) == 1:
            raise cr.RunnerError("No run has shown what this program does without a screen.")
        s.command(cd.DELETE_SCREEN)
        window = s.settle("delete", (), target=lambda w: is_dialog(w) and w.enabled)
        found = count(window)
        if found != len(left):
            raise cr.RunnerError(f"The list has {found} screens, and the project {len(left)}.")
        s.desktop.select_row(view(window), left.index(number))
        s.dump("delete")
        s.click("delete", window, "Delete")
        left.remove(number)
        if not left:
            # EA1-PGM closes the dialog by itself then, and makes an empty screen 1.
            s.settle("delete", prompts, background=is_dialog, finished=lambda m: m.enabled)
            return [1]
        s.settle(
            "delete",
            prompts,
            background=is_dialog,
            target=lambda w: is_dialog(w) and w.enabled and count(w) == len(left),
        )
        s.dump("deleted")
        s.click("delete", window, "Close")
        s.settle("delete", ())
    return left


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
            left = delete_screens(session, old[: args.first], old)
            session.save_as(out / "deleted.mgp")
            saved = parse_project((out / "deleted.mgp").read_bytes(), MICRO).screens
            if sorted(s.number for s in saved) != left:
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
