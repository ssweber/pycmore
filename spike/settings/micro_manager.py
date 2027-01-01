"""Read the Panel Manager of EA1-PGM for files that differ in one setting.

    python spike/settings/micro_manager.py OUT [SAMPLE.mgp]

OUT must not exist. With the name of an installed sample, the files are a copy of it and two copies with another byte
74. Without one, each file is a project of pycmore with one change in the section ``EA-ATR``. The script opens it,
opens the Panel Manager, writes down each visible control, takes a picture and presses Cancel. Then it prints what
differs from the file without a change.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools"), str(Path(__file__).parent)]

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import micro_folder  # noqa: E402
import micro_state  # noqa: E402
from section import changed, micro_frame  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402

TAGS = [Tag("N", TagDataType.SIGNED_INT_16)]
CASES: dict[str, Any] = {
    "start screen 2": {60: 2},
    "language 3": {66: 2},
    "no beep": {67: 0},
    "large keypad": {67: 5},
    "byte 68 is 21": {68: 0x21},
    "byte 68 is 12": {68: 0x12},
    "byte 74 is 1": {74: 1},
    "byte 74 is 2": {74: 2},
    "frame Green": micro_frame("Green", (4, "Frame_W_Green1.bmp"), (7, "Frame_R_Inner.bmp")),
}


def dialog(session: cr.Session) -> cd.Window:
    """Open the Panel Manager and return its window."""
    session.command(cd.MICRO_PANEL_MANAGER)
    window = session.settle("panel manager", (), target=lambda w: w.title == "Panel Manager" and w.enabled)
    time.sleep(0.5)
    return window


def leave(session: cr.Session, window: cd.Window) -> None:
    """Close the dialog without a change. EA1-PGM always asks whether to save it."""
    session.click("panel manager", window, "Cancel")
    question = session.settle(
        "panel manager",
        (),
        target=lambda w: w.title == "Panel Manager" and w.enabled and w.hwnd != window.hwnd,
        background=lambda w: w.hwnd == window.hwnd,
    )
    texts = [c.text for c in session.desktop.controls(question.hwnd)]
    assert "Do you want to save Panel Manager?" in texts, texts
    session.click("panel manager", question, "&No")
    session.wait_closed("panel manager", window, "No")


def controls(desktop: cd.Desktop, window: cd.Window) -> dict[str, Any]:
    """Return the state of each visible control of *window*, by its class, its place and its text."""
    found: dict[str, Any] = {}
    for c in desktop.controls(window.hwnd):
        if not c.visible:
            continue
        seen = desktop.accessible(c.hwnd)
        left, top = c.rect[0] - window.rect[0], c.rect[1] - window.rect[1]
        name = f"{c.cls} {left},{top}"
        state: Any = [c.text or desktop.read_text(c.hwnd), bool(c.enabled)]
        if c.cls == "Button" and seen is not None:
            state.append("checked" if seen.checked else "clear")
        if c.cls == "ComboBox" and (box := desktop.combo_box(c.hwnd)) is not None:
            state.append(box[0][box[1]] if box[1] >= 0 else None)
        found[name] = state
    return found


def made_files(out: Path) -> list[tuple[str, Path]]:
    """Write the projects of pycmore. Return the panel and the path of each one."""
    files: list[tuple[str, Path]] = []
    for panel, size in (("T4CL", sc.PANEL_EA3_4IN), ("T6CL", sc.PANEL_EA3_6IN)):
        with sc.Panel(size, tags=TAGS) as hmi:
            for number in (1, 2):
                with sc.Screen(number, f"Screen {number}"):
                    sc.numeric_entry("N", tag="N")
        plain = out / f"{panel} plain.mgp"
        sc.write_micro(plain, hmi)
        files.append((panel, plain))
        for name, change in CASES.items():
            files.append((panel, changed(plain, out / f"{panel} {name}.mgp", change)))
    return files


def sample_files(out: Path, name: str) -> list[tuple[str, Path]]:
    """Copy the installed sample *name*, and write the copies with another byte 74."""
    plain = out / "sample plain.mgp"
    micro_folder.copy_project(micro_folder.SAMPLES / name, plain, out)
    others = [changed(plain, out / f"sample byte 74 is {n}.mgp", {74: n}) for n in (0, 1)]
    return [("sample", path) for path in (plain, *others)]


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True)
    outside: dict[str, Any] = {}
    files = sample_files(out, sys.argv[2]) if len(sys.argv) > 2 else made_files(out)
    seen: dict[str, dict[str, Any]] = {}
    with (
        micro_state.guard(outside),
        cd.cmore_session("settings probe", editor=cd.MICRO) as (desktop, pid),
    ):
        session = cr.Session(desktop, pid, out, cr.Settings(timeout=45), False, cd.MICRO)
        session.start()
        for panel, path in files:
            session.open(path)
            window = dialog(session)
            desktop.screenshot(window.hwnd, out / f"{path.stem}.png")
            seen[path.stem] = controls(desktop, window)
            leave(session, window)
            session.close()
            plain = seen[f"{panel} plain"]
            now = seen[path.stem]
            if now is plain:
                print(path.stem, json.dumps(now, indent=1))
            else:
                print(path.stem, {k: (plain.get(k), now.get(k)) for k in plain | now if plain.get(k) != now.get(k)})
            sys.stdout.flush()
    print("outside:", outside)


if __name__ == "__main__":
    main()
