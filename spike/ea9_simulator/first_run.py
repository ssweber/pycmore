"""Start the simulator of the EA9 editor 6.80 one time, look at it, and say what the run changed.

    uv run python spike/ea9_simulator/first_run.py --out DIR

The run opens a project with a few objects and internal tags in a hidden copy of the editor. It opens the
Simulate dialog and presses Start there. It presses nothing in the simulator. It writes a picture and the
controls of each window, then ends both programs. DIR/result.json has the windows, the processes and what changed.

Besides the folders of `ea9_state`, the run compares all C-more folders in Documents, the whole ``VirtualStore``
folder, the entries in the root of drive C and in the home folder, and each value below ``HKCU\\Software``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "devtools"))

import cmore_desktop as cd
import cmore_runner as cr
import cmore_simulator as cs
import micro_state

from pycmore.screens import PANEL_EA9_7IN, PLANT_LIGHT, Panel, Screen, button, lamp, row, write_ea9
from pycmore.tags import Tag, TagDataType

PROGRAM = replace(cs.CM5, editor=cd.EA9, environment={})
SECONDS = 20.0  # How long the run looks at the windows.


def entries(folder: Path) -> dict[str, tuple[int | None, int]]:
    """Return the names directly in *folder*. The time of a folder does not count."""
    found: dict[str, tuple[int | None, int]] = {}
    for entry in os.scandir(folder):
        try:
            info = entry.stat(follow_symlinks=False)
            found[entry.path] = (None, 0) if entry.is_dir() else (info.st_size, info.st_mtime_ns)
        except OSError:
            continue
    return found


def registry(key: str = "Software") -> dict[tuple[str, str], str]:
    """Return every value below *key* that this user can read, without those of the file types."""
    import winreg

    found: dict[tuple[str, str], str] = {}
    names: list[str] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            subkeys, values, _ = winreg.QueryInfoKey(handle)
            for index in range(values):
                name, value, _ = winreg.EnumValue(handle, index)
                found[key, name] = repr(value)
            names = [winreg.EnumKey(handle, index) for index in range(subkeys)]
    except OSError:  # The user may not read it, or another program changed it during the look.
        pass
    if key.casefold() != r"software\classes":
        for name in names:
            found |= registry(f"{key}\\{name}")
    return found


def wide() -> micro_state.State:
    home, local = Path.home(), Path(os.environ["LOCALAPPDATA"])
    state = micro_state.take(
        [home / "Documents" / "AutomationDirect", local / "VirtualStore"], r"Software\WinSystem"
    )
    for folder in (Path("C:/"), home, home / "Documents", Path(os.environ["PUBLIC"]) / "Documents"):
        state.files.update(entries(folder))
    state.registry.update(registry())
    return state


def look(desktop: cs.SimulatorDesktop, pid: int) -> dict[str, Any]:
    """Return the processes of the session and the windows that they show."""
    running, started = desktop._child_processes()
    programs = {pid: "EA-PGM.exe", **running}
    windows = {p: [asdict(w) for w in desktop.windows(p)] for p in programs}
    return {"programs": programs, "started": started, "windows": windows}


def run(out: Path, result: dict[str, Any]) -> None:
    tags = [Tag("Lit", TagDataType.DISCRETE)]
    with Panel(PANEL_EA9_7IN, PLANT_LIGHT, tags=tags) as hmi, Screen(1, "First"):
        with row():
            button("Turn", tag="Lit", action="toggle")
            lamp("Lamp", tag="Lit", on="On", off="Off")
            cs.marks("Lit", 0, 1)
    write_ea9(project := out / "first.eap9", hmi)
    result["project"] = {"file": project.name, "sha256": cr.sha256(project)}
    with cs.started_editor(PROGRAM, result, alone=True) as (desktop, pid):
        assert isinstance(desktop, cs.SimulatorDesktop)
        s = cr.Session(desktop, pid, out, cr.Settings(), True, cd.EA9)
        try:
            s.start()
            s.open(project)
            cs._check_tags(cs._tags_of(s, PROGRAM))
            s.command(PROGRAM.command)
            dialog = s.settle(
                "simulate", (), target=lambda w: w.title == PROGRAM.dialog and w.enabled
            )
            s.dump("dialog")
            result["dialog"] = [asdict(c) for c in desktop.controls(dialog.hwnd)]
            s.click("simulate", dialog, PROGRAM.button)
            result["seen"] = seen = []
            begin = time.monotonic()
            while time.monotonic() < begin + SECONDS:
                desktop.check_processes()
                assert desktop.watch is not None
                desktop.watch.check()
                now = look(desktop, pid)
                if not seen or now != seen[-1]["state"]:
                    seen.append({"after": round(time.monotonic() - begin, 1), "state": now})
                time.sleep(0.25)
            for program, name in seen[-1]["state"]["programs"].items():
                cd.dump(desktop, program, out / "last", f"{name}_{program}")
        finally:
            result["answered"] = s.answered


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True)
    result: dict[str, Any] = {"git": cr.git_state(), "error": None}
    before = wide()
    try:
        run(out, result)
    except BaseException as error:
        result["error"] = cr.error_text(error)
        raise
    finally:
        result["wide"] = micro_state.changes(before, wide())
        text = json.dumps(cr.scrub_all(result, out), indent=1, default=str)
        (out / "result.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
