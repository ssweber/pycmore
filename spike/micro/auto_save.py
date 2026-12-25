"""Ask what Auto Save of EA1-PGM writes, with and without OK in Project Option after a direct write.

uv run python spike/micro/auto_save.py --out DIR --step ok|none|items

The run makes a project, sets its Auto Save to the shortest interval that the dialog offers, and sends
its Backup Save into --out. It saves that project as auto.mgp, opens it again, writes a tag into the
database, does the step and then waits longer than the interval. It logs each file of --out that
appears or changes. DIR must not exist yet.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Any

from save_question import TAGS, ImportDesktop, Probe, cd, cr, micro_state

from pycmore.screens import PANEL_EA3_4IN, button, panel, row, screen, write_micro


def files(out: Path) -> dict[str, str]:
    """Return the size, the time and a hash of each file of *out*. A locked file has no hash."""
    found = {}
    for p in sorted(out.rglob("*")):
        if not p.is_file() or p.relative_to(out).parts[0] == "record":
            continue
        info = p.stat()
        try:
            digest = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
        except PermissionError:
            digest = "locked"
        found[str(p.relative_to(out))] = f"{info.st_size} {info.st_mtime_ns} {digest}"
    return found


def option_controls(probe: Probe, window: cd.Window) -> dict[str, cd.Control]:
    found = {}
    for c in probe.d.controls(window.hwnd):
        if c.visible and cd.is_class(c.cls, "tcombobox"):
            found["minutes"] = c
        elif c.visible and cd.is_class(c.cls, "tedit"):
            found["folder"] = c
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--step", choices=("ok", "none", "items"), required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    (out / "backup").mkdir()
    project = out / "start.mgp"
    with panel(PANEL_EA3_4IN, tags=TAGS) as hmi:
        with screen(1, "Main"), row():
            button("Run", tag="RUN CMD")
    write_micro(project, hmi, click="ethernet")
    log: list[dict[str, Any]] = []
    outside: dict[str, Any] = {}
    try:
        with (
            micro_state.guard(outside),
            cd.cmore_session(
                "micro-save auto save probe", editor=cd.MICRO, desktop_factory=ImportDesktop
            ) as (desktop, pid),
        ):
            s = cr.Session(desktop, pid, out, cr.Settings(timeout=45), False, cd.MICRO)
            s.start()
            probe = Probe(s, out, project, log)
            s.open(project)
            window = probe.open_dialog(cd.MICRO_PROJECT_OPTION)
            controls = option_controls(probe, window)
            shown = desktop.combo_box(controls["minutes"].hwnd)
            assert shown is not None
            probe.note(minutes=shown[0], selected=shown[1])
            if args.step == "items":
                probe.finish(window, "Cancel")
                s.close()
                return
            shortest = min(range(len(shown[0])), key=lambda i: int(shown[0][i]))
            assert desktop._select(controls["minutes"].hwnd, shortest, cd.CBN_SELCHANGE)
            desktop.set_text(controls["folder"].hwnd, str(out / "backup") + "\\")
            probe.note(
                set_to=desktop.combo_box(controls["minutes"].hwnd)[0][shortest],
                folder=desktop.read_text(controls["folder"].hwnd),
            )
            probe.finish(window, "OK")
            s.save_as(out / "auto.mgp")
            s.close()
            s.open(out / "auto.mgp")
            opened = time.monotonic()
            probe.write_tag()
            if args.step == "ok":
                probe.finish(probe.open_dialog(cd.MICRO_PROJECT_OPTION), "OK")
            minutes = int(shown[0][shortest])
            before = files(out)
            probe.note(before=before)
            while time.monotonic() < opened + minutes * 60 + 45:
                time.sleep(5)
                now = files(out)
                if now != before:
                    probe.note(
                        after_seconds=round(time.monotonic() - opened),
                        changed={k: v for k, v in now.items() if before.get(k) != v},
                        gone=sorted(set(before) - set(now)),
                    )
                    before = now
                others = [(w.cls, w.title) for w in probe.others() if w.title]
                if len(others) > 1:
                    probe.note(windows=others)
            answered = len(s.answered)
            s.close()
            probe.note(asks=any(a["prompt"] == "Save changes" for a in s.answered[answered:]))
    finally:
        print("outside:", json.dumps(outside, default=str)[:2000])
        (out / "result.json").write_text(
            json.dumps(cr.scrub_all({"log": log, "outside": outside}, out), indent=1, default=str),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
