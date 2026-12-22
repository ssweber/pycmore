"""Make a blank C-more Micro project in the hidden EA1-PGM and save it as DIR/NAME.mgp.

uv run python spike/micro/new_project.py NAME --out DIR [--panel EA3-T4CL] [--portrait]
    [--plc "AutomationDirect CLICK Serial"]

NAME holds only letters, digits, "-" and "_". DIR/result.json records the run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "devtools"))

import cmore_desktop as cd
import cmore_runner as cr
import micro_state

PANEL, PLC, NAME, FOLDER = 1233, 1234, 1218, 1240  # Control ids in the dialog "Step 1".
SUGGESTED = "suggested"  # The name of the file that the dialog makes. Save As then makes NAME.


def new_project(s: cr.Session, panel: str, portrait: bool, plc: str) -> None:
    d = s.desktop
    window = s.settle(
        "startup", (), target=lambda w: w.title == s.editor.start_dialog and w.enabled
    )
    # The three pages of the dialog are its children. The press shows the page for a new project.
    s.click("new", window, "Make a New Project")
    time.sleep(1)

    def handles() -> dict[int, int]:
        return {c.id: c.hwnd for c in d.controls(window.hwnd) if c.visible}

    def choose(control: int, text: str) -> None:
        chosen = d.select(handles()[control], text)
        if not chosen.answered or chosen.after is None or chosen.after[1] != text:
            raise cr.RunnerError(f"The program did not select {text!r}. It lists {chosen.items}.")

    if PANEL not in handles():
        raise cr.RunnerError("The dialog does not show the list of panels.")
    s.dump("new_page")
    choose(PANEL, panel)
    s.set_check("new", window, "Portrait" if portrait else "Landscape", True)
    choose(PLC, plc)
    time.sleep(0.5)
    folder = f"{s.out}\\"
    for control, text in ((NAME, SUGGESTED), (FOLDER, folder)):
        d.set_text(handles()[control], text)
        if d.read_text(handles()[control]) != text:
            raise cr.RunnerError(f"The dialog did not accept {text!r}.")
    s.dump("new_filled")
    ok = next(c for c in d.controls(window.hwnd) if c.id == 1 and c.visible)
    s.press("new", window, ok, "Start a Project")
    title = cr.main_title_for(f"{SUGGESTED}.mgp", s.editor)
    s.settle("new", (), finished=lambda m: m.enabled and m.title.startswith(title))
    s.dump("new_done")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panel", default="EA3-T4CL")
    parser.add_argument("--portrait", action="store_true")
    parser.add_argument("--plc", default="AutomationDirect CLICK Serial")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.name) or args.name == SUGGESTED:
        parser.error(f"NAME holds only letters, digits, '-' and '_': {args.name!r}.")
    out = args.out.resolve()
    out.mkdir(parents=True)
    saved = out / f"{args.name}.mgp"
    result = {"git": cr.git_state(), "panel": args.panel, "plc": args.plc}
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), "new Micro project", micro=True) as lock,
            micro_state.guard(result),
            cd.cmore_session("new Micro project", editor=cd.MICRO, held=lock) as (desktop, pid),
        ):
            result["ea1_pgm"] = desktop.file_version(cd.MICRO.exe)
            s = cr.Session(desktop, pid, out, cr.Settings(timeout=25), False, cd.MICRO)
            new_project(s, args.panel, args.portrait, args.plc)
            s.save_as(saved)
            s.close()
    finally:
        if saved.is_file():
            result["saved"] = {"file": saved.name, "sha256": cr.sha256(saved)}
        text = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
