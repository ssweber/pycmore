"""Import a screen of each size of pycmore into a blank project for one EA9 panel, in the hidden EA9 editor 6.80.

    uv run python spike/ea9_import/panels.py PANEL --out DIR [--turned 90] [--blank]

PANEL is an entry of the editor's list, such as EA9-T7CL. The screens are those of `tests/panel_candidates.py`, with
an object in each corner. DIR/result.json has the editor's list of panels, the size of the project, and the objects
that moved, changed their size, or lie outside the panel after the import. With --blank it imports nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import probe  # It sets the paths for the other imports.

import cmore_desktop as cd
import cmore_runner as cr
import import_screens as imports
import new_project as new

from pycmore.ea9 import build
from pycmore.ea9._container import parse_container
from pycmore.ea9.read import _panel, read_ea9
from pycmore.screens import PanelSize, write_ea9
from tests.panel_candidates import corners, places

SIZES = {
    "480x272": build.PANEL_4IN,
    "800x480": build.PANEL_7IN,
    "1024x600": build.PANEL_10IN,
    "1280x800": build.PANEL_12IN,
    "320x240": build.PANEL_EA9_6IN,
    "640x480": PanelSize(640, 480),
    "800x600": build.PANEL_EA9_10IN,
    "1024x768": build.PANEL_EA9_15IN,
}


class Session(probe.Session):
    """A session that also notes what the combo boxes of "Start a Project" list."""

    lists: dict[int, tuple[str, ...]]

    def dump(self, label: str) -> Path:
        if label == "new_filled":
            window = next(w for w in self._windows() if w.title.startswith("Start a Project"))
            self.lists = {}
            for control in self.desktop.controls(window.hwnd):
                box = self.desktop.combo_box(control.hwnd) if control.visible else None
                if box is not None and control.id in (new.PANEL, new.TURNED):
                    self.lists[control.id] = tuple(box[0])
        return super().dump(label)


def moved(hmi: Any, page: Any) -> dict[str, Any]:
    """Return the objects of the imported *page* that are not where *hmi* has them."""
    found = {o.name: (o.rect.x, o.rect.y, o.rect.right, o.rect.bottom) for o in page.objects}
    return {n: (at, found.get(n)) for n, at in places(hmi).items() if found.get(n) != at}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel")
    parser.add_argument("--turned", type=int, default=0)
    parser.add_argument("--blank", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    screens = {name: corners(size) for name, size in SIZES.items() if not args.blank}
    for name, hmi in screens.items():
        write_ea9(out / f"{name}.eap9", hmi)
    result: dict[str, Any] = {"git": cr.git_state(), "panel": args.panel, "turned": args.turned}
    saved = out / "imported.eap9"
    with cd.cmore_session(f"import into {args.panel}", editor=cd.EA9) as (desktop, pid):
        s = Session(desktop, pid, out, cr.Settings(timeout=60), False, cd.EA9)
        turned = f"{args.turned} deg" if args.turned else "Default"
        new.new_project(s, "blank", args.panel, turned, "CLICK Ethernet")
        result["lists"] = s.lists
        s.save_as(out / "blank_saved.eap9")
        for name in screens:
            imports.import_screens(s, out / f"{name}.eap9", True)
        s.save_as(saved)
        s.close()
        result["answered"] = sorted({f"{a['window']}: {a['button']}" for a in s.answered})
    first = parse_container(saved.read_bytes()).sections[0]
    assert first is not None
    width, height = _panel(first)
    result["size"] = [width, height]
    result["type"] = first[60]
    # The blank project has a screen 1. The imported ones follow it.
    pages = read_ea9(saved).screens[1:]
    result["moved"] = {
        name: moved(hmi, page) for (name, hmi), page in zip(screens.items(), pages, strict=True)
    }
    result["outside"] = {
        name: sum(right > width or bottom > height for _, _, right, bottom in places(hmi).values())
        for name, hmi in screens.items()
    }
    text = json.dumps(result, indent=1, default=str)
    (out / "result.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    sys.exit(main())
