"""Make a blank EA9 project in the hidden EA9 editor and save it as DIR/NAME.eap9.

uv run python spike/eap9/new_project.py NAME --out DIR [--panel EA9-T7CL] [--plc "CLICK Ethernet"]
"""

from __future__ import annotations

import argparse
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
    s.click("new", window, "Make a New Project")
    time.sleep(1)

    def handles() -> dict[int, int]:
        return {c.id: c.hwnd for c in d.controls(window.hwnd) if c.visible}

    for control, text in ((PANEL, panel), (PLC, plc)):
        chosen = d.select(handles()[control], text)
        if not chosen.answered or chosen.after is None or chosen.after[1] != text:
            raise cr.RunnerError(f"The editor did not select {text!r}.")
    time.sleep(0.5)
    # The editor suggests the user's desktop. Point it at the run's own folder first.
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
    out = args.out.resolve()
    out.mkdir(parents=True)
    with cd.cmore_session("new EA9 project", editor=cd.EA9) as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings(timeout=25), False, cd.EA9)
        new_project(s, args.name, args.panel, args.plc)
        s.save_as(out / f"{args.name}.eap9")
        s.close()
    print(f"Saved {out / args.name}.eap9.")


if __name__ == "__main__":
    main()
