"""Make a blank EA9 project in the hidden EA9 editor and save it as DIR/NAME.eap9.

uv run python spike/eap9/new_project.py NAME --out DIR [--panel EA9-T7CL] [--plc "CLICK Ethernet"]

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

PANEL, PLC, NAME, FOLDER = 1233, 1234, 1218, 1240  # Control ids in "Start a Project".


def new_project(s: cr.Session, name: str, panel: str, plc: str) -> None:
    d = s.desktop
    window = s.settle("startup", (), target=lambda w: w.title == "Start a Project" and w.enabled)
    # MSAA does not report this radio button as checked. The press shows the list of panels.
    s.click("new", window, "Make a New Project")
    time.sleep(1)

    def handles() -> dict[int, int]:
        return {c.id: c.hwnd for c in d.controls(window.hwnd) if c.visible}

    if PANEL not in handles():
        raise cr.RunnerError("The dialog does not show the list of panels.")
    for control, text in ((PANEL, panel), (PLC, plc)):
        chosen = d.select(handles()[control], text)
        if not chosen.answered or chosen.after is None or chosen.after[1] != text:
            raise cr.RunnerError(f"The editor did not select {text!r}.")
    time.sleep(0.5)
    # The editor suggests the user's desktop. Set the run's own folder before the OK press.
    folder = f"{s.out}\\"
    for control, text in ((NAME, name), (FOLDER, folder)):
        d.set_text(handles()[control], text)
        if d.read_text(handles()[control]) != text:
            raise cr.RunnerError(f"The dialog did not accept {text!r}.")
    ok = next(c for c in d.controls(window.hwnd) if c.id == 1)
    s.press("new", window, ok, "Start a Project")
    title = cr.main_title_for(f"{name}.eap9", s.editor)
    s.settle("new", (), finished=lambda m: m.enabled and m.title.startswith(title))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--panel", default="EA9-T7CL")
    parser.add_argument("--plc", default="CLICK Ethernet")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.name):
        parser.error(f"NAME holds only letters, digits, '-' and '_': {args.name!r}.")
    out = args.out.resolve()
    out.mkdir(parents=True)
    saved = out / f"{args.name}.eap9"
    result = {"git": cr.git_state(), "panel": args.panel, "plc": args.plc}
    with cd.cmore_session("new EA9 project", editor=cd.EA9) as (desktop, pid):
        result["ea_pgm"] = desktop.file_version(cd.EA9.exe)
        s = cr.Session(desktop, pid, out, cr.Settings(timeout=25), False, cd.EA9)
        new_project(s, args.name, args.panel, args.plc)
        s.save_as(saved)
        s.close()
    result["saved"] = {"file": saved.name, "sha256": cr.sha256(saved)}
    text = json.dumps(result, indent=1)
    (out / "result.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
