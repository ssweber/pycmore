"""Ask what Auto Save writes after `pycmore push` and after `pycmore undo`, and whether `undo` still works.

uv run python spike/micro/auto_save_undo.py --out DIR [--idle]

The run makes a project with a message and an alarm. It sets Auto Save to 5 minutes and sends Backup
Save into --out. Then it does this in EA1-PGM on the hidden desktop:

1. It opens the project, pushes one tag and one message, and waits for Auto Save. With --idle, it waits for
   one more interval, in which nothing changes.
2. It runs `pycmore undo` and waits for Auto Save again.
3. It pushes again, puts back the backup of the database with the steps in docs/limits.md, saves the
   project under a new name and opens the result.

It logs each change of the project file and of the `.bak` file with the tags and the messages in it, and
the tables of the open project after each step. It takes 12 minutes, or 17 with --idle. DIR must not
exist yet.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path
from typing import Any

from auto_save import files, option_controls
from save_question import TAGS, ImportDesktop, Probe, cd, cr, micro_state

# Load every module of the command first, so that an edit of the code during the run changes nothing.
import pycmore.live._edits
import pycmore.live._jet
import pycmore.live._project
import pycmore.live._undo
import pycmore.live._win32
import pycmore.live._workspace  # noqa: F401
from pycmore.ea9.micro import read_micro
from pycmore.live._cmore import mark_changed, select_target
from pycmore.live._editors import MICRO
from pycmore.live._workspace import format_messages_json, read_workspace
from pycmore.messages import Message
from pycmore.screens import PANEL_EA3_4IN, MicroAlarm, button, panel, row, screen, when, write_micro
from pycmore.tags import Tag, TagDataType, format_tags_csv
from tests.test_cli_live import cli, live_system, on_desktop
from tests.test_undo_push_live import close, open_project, read_tables, replace_file, working_database

INTERVAL = 5 * 60


def content(path: Path, scratch: Path) -> dict[str, Any]:
    """Return the names of the tags and the numbers of the messages in the project file *path*."""
    copy = scratch / "read.mgp"
    shutil.copyfile(path, copy)
    held = read_micro(copy)
    return {"tags": sorted(held.tags), "messages": sorted(held.messages)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--idle", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    for name in ("backup", "scratch"):
        (out / name).mkdir()
    start, project, workspace = out / "start.mgp", out / "auto.mgp", out / "ws"
    with panel(PANEL_EA3_4IN, tags=TAGS) as hmi:
        with screen(1, "Main"), row():
            button("Run", tag="RUN CMD")
    alarms = [MicroAlarm("Running", when("RUN CMD", "==", 1), backlight="yellow")]
    write_micro(start, hmi, click="ethernet", messages={1: "Idle"}, alarms=alarms)
    log: list[dict[str, Any]] = []
    outside: dict[str, Any] = {}
    try:
        with (
            micro_state.guard(outside),
            cd.cmore_session(
                "micro-save undo after auto save", editor=cd.MICRO, desktop_factory=ImportDesktop
            ) as (desktop, pid),
        ):
            s = cr.Session(desktop, pid, out, cr.Settings(timeout=45), False, cd.MICRO)
            s.start()
            probe = Probe(s, out, start, log)

            def run(*argv: str) -> dict[str, Any]:
                code, result = cli(desktop, *argv, "--pid", str(pid))
                probe.note(
                    at=at(),
                    command=argv[0],
                    code=code,
                    reminder=result.get("reminder"),
                    error=result.get("error"),
                    title=[w.title for w in s._windows() if cr.is_main(w, cd.MICRO)],
                )
                assert code == 0, result
                return result

            def tables() -> dict[str, list[str]]:
                """Return the rows of the open project, without ``Tag.Ref``."""
                found = read_tables(working_database(desktop, pid))
                rows = [json.loads(r) for r in found["Tag"]]
                found["Tag"] = [str({k: v for k, v in r.items() if k != "Ref"}) for r in rows]
                return found

            def at() -> int:
                return round(time.monotonic() - opened)

            def wait(intervals: int) -> None:
                """Wait *intervals* of Auto Save and 45 seconds, and log what changes."""
                until = at() + intervals * INTERVAL + 45
                before = files(out)
                while at() < until:
                    time.sleep(3)
                    now = files(out)
                    if now != before and "locked" not in "".join(now.values()):
                        for path in (project, out / "backup" / "auto.bak"):
                            name = str(path.relative_to(out))
                            if now.get(name) != before.get(name):
                                probe.note(at=at(), changed=name, **content(path, out / "scratch"))
                        before = files(out)

            def edit() -> None:
                held = read_workspace(workspace)
                tag = Tag("PUSHED", TagDataType.DISCRETE, "C50", "DEV001", 113)
                tags = {t.tag_name: t for t in [*held.tags, tag]}
                messages = [*held.messages, Message(2, ("Pushed",), text_size=3)]
                (workspace / "tags.csv").write_bytes(format_tags_csv(tags).encode("cp1252"))
                (workspace / "messages.json").write_bytes(format_messages_json(messages))

            opened = time.monotonic()
            s.open(start)
            window = probe.open_dialog(cd.MICRO_PROJECT_OPTION)
            controls = option_controls(probe, window)
            assert desktop._select(controls["minutes"].hwnd, 0, cd.CBN_SELCHANGE)
            desktop.set_text(controls["folder"].hwnd, str(out / "backup") + "\\")
            shown = desktop.combo_box(controls["minutes"].hwnd)
            assert shown is not None and int(shown[0][shown[1]]) * 60 == INTERVAL
            probe.finish(window, "OK")
            s.save_as(project)
            s.close()
            open_project(s, project)
            opened = time.monotonic()

            run("pull", str(workspace))
            before = tables()
            edit()
            run("push", str(workspace))
            pushed = tables()
            probe.note(at=at(), push_changed=[n for n in before if before[n] != pushed[n]])
            wait(2 if args.idle else 1)
            probe.note(at=at(), open_project_still_as_pushed=tables() == pushed)
            run("undo", str(workspace))
            probe.note(at=at(), undo_gave_the_first_rows=tables() == before)
            wait(1)

            backup = Path(run("push", str(workspace))["backup"])
            probe.note(at=at(), pushed_again=tables() == pushed)
            replace_file(working_database(desktop, pid), backup)
            system = live_system(desktop)
            for dialog in (None, MICRO.save_dialog):
                on_desktop(
                    desktop,
                    lambda d=dialog: mark_changed(system, select_target(system, pid=pid), dialog=d),
                )
            probe.note(at=at(), backup_gave_the_first_rows=tables() == before)
            s.save_as(out / "restored.mgp")
            probe.note(at=at(), asks_after_save_as=close(s))
            open_project(s, out / "restored.mgp")
            probe.note(at=at(), restored_has_the_first_rows=tables() == before)
            probe.note(at=at(), asks_after_open=close(s))
        old, new = read_micro(start), read_micro(out / "restored.mgp")
        fields = ("panel", "click", "screens", "tags", "messages", "alarms", "losses", "model")
        probe.note(restored_differs_in=[f for f in fields if getattr(old, f) != getattr(new, f)])
    finally:
        print("outside:", json.dumps(outside, default=str)[:2000])
        (out / "result.json").write_text(
            json.dumps(cr.scrub_all({"log": log, "outside": outside}, out), indent=1, default=str),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
