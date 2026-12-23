"""Make a blank project in the hidden C-more 9.03 or the hidden EA9 editor 6.80.

uv run python spike/eap9/new_project.py NAME --out DIR [--panel EA9-T7CL] [--turned 90]
    [--plc "CLICK Ethernet"]

A panel such as CM5-T10W makes DIR/NAME.cmpv in C-more 9.03. A panel such as EA9-T7CL makes
DIR/NAME.eap9 in the EA9 editor. `--turned` is how far the panel is turned clockwise, in degrees. A panel
that is turned by 90 or 270 is in portrait.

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

# Control ids in "Start a Project".
PANEL, PLC, NAME, FOLDER, TURNED = 1233, 1234, 1218, 1240, 1235


def new_project(s: cr.Session, name: str, panel: str, turned: str, plc: str) -> None:
    d = s.desktop
    window = s.settle(
        "startup",
        cr.STARTUP_PROMPTS,
        target=lambda w: w.title.startswith("Start a Project") and w.enabled,
    )
    # MSAA does not report this radio button as checked. The press shows the list of panels.
    s.click("new", window, "Make a New Project")
    time.sleep(1)

    def handles() -> dict[int, int]:
        return {c.id: c.hwnd for c in d.controls(window.hwnd) if c.visible}

    def choose(control: int, wanted: str) -> None:
        """Select the entry that is *wanted*, or that has it as its first word or in brackets."""
        items, _ = d.combo_box(handles()[control]) or ([], 0)
        pattern = re.compile(rf"{re.escape(wanted)}( +:.*)?|.*\({re.escape(wanted)}\b.*\)")
        found = [item for item in items if pattern.fullmatch(item)]
        if len(found) != 1:
            raise cr.RunnerError(f"The dialog does not list {wanted!r} once. It lists {items}.")
        chosen = d.select(handles()[control], found[0])
        if not chosen.answered or chosen.after is None or chosen.after[1] != found[0]:
            raise cr.RunnerError(f"The editor did not select {found[0]!r}.")

    if PANEL not in handles():
        raise cr.RunnerError("The dialog does not show the list of panels.")
    choose(PANEL, panel)
    choose(TURNED, turned)
    choose(PLC, plc)
    time.sleep(0.5)
    # The editor suggests a folder of the user. Set the run's own folder before the OK press.
    folder = f"{s.out}\\"
    for control, text in ((NAME, name), (FOLDER, folder)):
        d.set_text(handles()[control], text)
        if d.read_text(handles()[control]) != text:
            raise cr.RunnerError(f"The dialog did not accept {text!r}.")
    s.dump("new_filled")
    ok = next(c for c in d.controls(window.hwnd) if c.id == 1)
    s.press("new", window, ok, "Start a Project")
    title = cr.main_title_for(f"{name}{suffix(s.editor)}", s.editor)
    s.settle("new", (), finished=lambda m: m.enabled and m.title.startswith(title))


def suffix(editor: cd.Editor) -> str:
    return ".cmpv" if editor == cd.CM5 else ".eap9"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panel", default="EA9-T7CL")
    parser.add_argument("--turned", type=int, choices=(0, 90, 180, 270), default=0)
    parser.add_argument("--plc", default="CLICK Ethernet")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.name):
        parser.error(f"NAME holds only letters, digits, '-' and '_': {args.name!r}.")
    editor = cd.CM5 if args.panel.startswith("CM5-") else cd.EA9
    out = args.out.resolve()
    out.mkdir(parents=True)
    saved = out / f"{args.name}{suffix(editor)}"
    result = {"git": cr.git_state(), "panel": args.panel, "turned": args.turned, "plc": args.plc}
    with cd.cmore_session(f"new {args.panel} project", editor=editor) as (desktop, pid):
        result["ea_pgm"] = desktop.file_version(editor.exe)
        s = cr.Session(desktop, pid, out, cr.Settings(timeout=40), False, editor)
        turned = f"{args.turned} deg" if args.turned else "Default"
        new_project(s, args.name, args.panel, turned, args.plc)
        s.save_as(saved)
        s.close()
    result["saved"] = {"file": saved.name, "sha256": cr.sha256(saved)}
    text = json.dumps(result, indent=1)
    (out / "result.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
