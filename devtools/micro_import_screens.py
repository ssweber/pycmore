"""Import every screen of one C-more Micro project into a copy of another, in the hidden EA1-PGM.

uv run python devtools/micro_import_screens.py TARGET.mgp SOURCE.mgp --out DIR [--tags] [--messages] [--delete-messages]

The run works on copies of both projects in DIR and saves the result as DIR/imported.mgp. It uses
File > Import > Project Data. With --tags it also checks "Tag Name Database" there, and with --messages "Message Database".
With --delete-messages, it first deletes every message of the target in Database > Message Database.
DIR/result.json records the run. The run stops at any dialog that it does not know.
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

DIALOG = "Import Project Data"
SCREENS = 1308  # The control id of the list of screens in the dialog.
COMPLETED = cr.Prompt(
    "Import completed", cd.MICRO.open_title, "OK", exact=True, text="Import Completed."
)


DATABASE = "Message Database"
DELETE = cr.Prompt("Delete", DATABASE, "&Yes", exact=True, text="Do you want to delete")


def delete_messages(s: cr.Session) -> int:
    """Delete every message of the open project, one after the other, and return how many there were."""
    count = 0
    while left := _delete_first_message(s):
        count = max(count, left)
    return count


def _delete_first_message(s: cr.Session) -> int:
    """Delete the first message in Database > Message Database. Return how many there were before.

    After one is deleted, the button Delete stays off when the Home key comes. So this opens the window
    for one message only.
    """
    d = s.desktop
    s.command(cd.MICRO_MESSAGE_DATABASE)
    window = s.settle("messages", (), target=lambda w: w.title == DATABASE and w.enabled)

    def ready(found: cd.Window) -> bool:
        return found.hwnd == window.hwnd and found.enabled

    rows = next(c.hwnd for c in d.controls(window.hwnd) if cd.is_class(c.cls, "syslistview32"))
    before = d.list_view_count(rows)
    if before is None:
        raise cr.RunnerError("The list of messages did not answer.")
    if before:
        d.select_first_row(rows)
        s.click("delete", window, "Delete")
        s.settle("delete", (DELETE,), background=lambda w: w.hwnd == window.hwnd, target=ready)
        if d.list_view_count(rows) != before - 1:
            raise cr.RunnerError(f"The list had {before} messages, and EA1-PGM did not delete one.")
    s.click("messages", window, "Close")
    s.settle("messages", (), finished=lambda m: m.enabled)
    return before


def import_screens(s: cr.Session, source: Path, names: list[str], boxes: list[str]) -> None:
    d = s.desktop

    def is_dialog(window: cd.Window) -> bool:
        return window.cls == "#32770" and window.title == DIALOG

    s.command(cd.IMPORT_PROJECT_DATA)
    s.file_dialog("import", "Open", source)
    window = s.settle("import", (), target=lambda w: is_dialog(w) and w.enabled)
    s.set_check("import", window, "Screen Data", True)
    box = next(c.hwnd for c in d.controls(window.hwnd) if c.id == SCREENS)
    for name in names:
        if not d.select_in_list(box, name):
            raise cr.RunnerError(f"The list of screens did not select {name!r}.")
    for name in boxes:
        s.set_check("import", window, name, True)
    s.dump("import_filled")
    # The dialog stays up until the message about the end of the import is closed.
    s.click("import", window, "OK")
    s.settle("import", (COMPLETED,), background=is_dialog, finished=lambda m: m.enabled)
    s.dump("import_done")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tags", action="store_true")
    parser.add_argument("--messages", action="store_true")
    parser.add_argument("--delete-messages", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    target, source = out / "target.mgp", out / "source.mgp"
    micro_folder.copy_project(args.target, target, out)
    micro_folder.copy_project(args.source, source, out)
    saved = out / "imported.mgp"
    screens = parse_project(source.read_bytes(), MICRO).screens
    names = [f"{screen.number:03} - {screen.title}" for screen in screens]
    wanted = {"Tag Name Database": args.tags, DATABASE: args.messages}
    boxes = [name for name, checked in wanted.items() if checked]
    result: dict[str, object] = {"git": cr.git_state(), "screens": len(names), "checked": boxes}
    session = None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), "import of a Micro screen", micro=True) as lock,
            micro_state.guard(result),
            cd.cmore_session("import of a Micro screen", editor=cd.MICRO, held=lock) as (
                desktop,
                pid,
            ),
        ):
            result["ea1_pgm"] = desktop.file_version(cd.MICRO.exe)
            session = cr.Session(desktop, pid, out, cr.Settings(timeout=30), False, cd.MICRO)
            session.start()
            session.open(target)
            if args.delete_messages:
                result["deleted"] = delete_messages(session)
            import_screens(session, source, names, boxes)
            session.save_as(saved)
            session.close()
    finally:
        result["answered"] = session.answered if session else []
        if saved.is_file():
            result["saved"] = {"file": saved.name, "sha256": cr.sha256(saved)}
        text = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
