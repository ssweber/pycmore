"""Write to the working EA_.mdb and save with no database dialog opened in between.

Usage, from the worktree:

    uv run python spike/tempfolder/nodialog_probe.py OUT SCRATCH SQLFILE

The run holds the C-more lock over two EA-PGM sessions on the hidden desktop. In the first,
it opens a copy of fixture.cmpv in OUT, runs SQLFILE on the working EA_.mdb, and saves with
Save Project As to OUT/saved.cmpv before it opens any dialog. Then it imports, through C-more,
an event whose trigger tag is ``Sync S16``, which only SQLFILE added. If EA-PGM kept the tags
of the project in memory from the open, the import cannot find that tag. It exports the
Event Manager and closes without saving.

In the second session, it opens saved.cmpv, copies the working EA_.mdb before any dialog
opens (``reopened_raw``), and exports the four kinds (``reopened``). SCRATCH/result.json
records what EA-PGM showed.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from sync_probe import EXPORTS, FIXTURES, cd, cr, ps  # noqa: E402

from pycmore import LANGUAGES, AlarmAction, Event, TagTrigger, write_events_xls  # noqa: E402


def main() -> None:
    out, scratch, sql = (Path(p).resolve() for p in sys.argv[1:4])
    out.mkdir(parents=True, exist_ok=False)
    scratch.mkdir(parents=True, exist_ok=True)
    copy = out / "probe.cmpv"
    saved = out / "saved.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", copy)
    event_file = out / "in_event6.xls"
    write_events_xls(
        event_file,
        [
            Event(
                6,
                "Sync S16 outside",
                TagTrigger("Sync S16", "S16", "Outside", 0, 100),
                [AlarmAction(texts=("S16 outside 0..100",) + ("",) * (LANGUAGES - 1))],
            )
        ],
    )
    result: dict = {"steps": [], "sql": None, "import": None, "error": None}

    def working(s: cr.Session) -> Path:
        assert s.main is not None
        return Path(os.environ["TEMP"]) / f"CMv9 ({s.main.hwnd:08X})"

    def snap(s: cr.Session, label: str) -> None:
        dest = scratch / label
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(working(s) / "EA_.mdb", dest / "EA_.mdb")
        ps("mdb.ps1", "-Path", str(dest / "EA_.mdb"), "-Dump", str(dest))
        result["steps"].append(label)

    held = cd.CmoreLock(cd.default_lock_path(), "nodialog_probe")
    try:
        with held:
            with cd.cmore_session("nodialog_probe", held=held) as (desktop, pid):
                s = cr.Session(desktop, pid, out, cr.Settings(), record=False)
                s.start()
                s.open(copy)
                snap(s, "start")
                result["sql"] = ps(
                    "mdbexec.ps1", "-Path", str(working(s) / "EA_.mdb"), "-SqlFile", str(sql)
                ).splitlines()
                s.save_as(saved)
                snap(s, "saved")
                result["import"] = cr.import_file(
                    s, "import_event6", cr.KINDS["events-simple"], event_file, False,
                    out / "log_event6.csv",
                )
                cr.export_kind(s, "s1_events", cr.KINDS["events-simple"], "s1_events-simple")
                snap(s, "s1_after_import")
                s.close()
                s.check_alive("close")
                result["answered_1"] = s.answered
            with cd.cmore_session("nodialog_probe", held=held) as (desktop, pid):
                s = cr.Session(desktop, pid, out, cr.Settings(), record=False)
                s.start()
                s.open(saved)
                snap(s, "reopened_raw")
                for kind in EXPORTS:
                    cr.export_kind(s, f"reopened_{kind}", cr.KINDS[kind], f"reopened_{kind}")
                snap(s, "reopened")
                s.close()
                s.check_alive("close")
                result["answered_2"] = s.answered
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        result["traceback"] = traceback.format_exc()
    finally:
        (scratch / "result.json").write_text(json.dumps(result, indent=1, default=str), "utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "traceback"}, indent=1, default=str))
    if result["error"]:
        print(result["traceback"])
        sys.exit(1)


if __name__ == "__main__":
    main()
