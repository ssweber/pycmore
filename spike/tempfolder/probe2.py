"""Check whether EA-PGM sees a change made to its working EA_.mdb while a project is open.

Usage: uv run python probe2.py WORKTREE OUT SCRATCH

Opens a copy of fixture.cmpv in OUT on the hidden desktop, exports the Event Manager
(Simple), renames event 3 in the working EA_.mdb through 32-bit Jet, exports the Event
Manager again, and closes the project without saving.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

WORKTREE = Path(sys.argv[1])
OUT = Path(sys.argv[2])
SCRATCH = Path(sys.argv[3])
sys.path.insert(0, str(WORKTREE / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

PS32 = r"C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe"
HERE = Path(__file__).resolve().parent
SQL = "UPDATE Alarm SET EventName = 'Timer done; PROBE' WHERE AlarmID = 3"


def ps(script: str, *args: str) -> str:
    run = subprocess.run(
        [PS32, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / script), *args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    return (run.stdout + run.stderr).strip()


OUT.mkdir(parents=True, exist_ok=True)
SCRATCH.mkdir(parents=True, exist_ok=True)
copy = OUT / "probe2.cmpv"
shutil.copyfile(WORKTREE / "tests/fixtures/cmore/v9.03/fixture.cmpv", copy)
report: dict = {}
with cd.cmore_session("tempprobe probe2.py") as (desktop, pid):
    s = cr.Session(desktop, pid, OUT, cr.Settings(), record=False)
    s.start()
    assert s.main is not None
    folder = Path(os.environ["TEMP"]) / f"CMv9 ({s.main.hwnd:08X})"
    report["folder_exists"] = folder.is_dir()
    s.open(copy)
    time.sleep(2)
    mdb = folder / "EA_.mdb"
    report["ldb_before_edit"] = (folder / "EA_.ldb").exists()
    cr.export_kind(s, "before", cr.KINDS["events-simple"], "before_events")
    time.sleep(2)
    report["ldb_after_export"] = (folder / "EA_.ldb").exists()
    shutil.copyfile(mdb, SCRATCH / "before_edit.mdb")
    report["edit"] = ps("mdbexec.ps1", "-Path", str(mdb), "-Sql", SQL)
    shutil.copyfile(mdb, SCRATCH / "after_edit.mdb")
    cr.export_kind(s, "after", cr.KINDS["events-simple"], "after_events")
    time.sleep(2)
    shutil.copyfile(mdb, SCRATCH / "after_export.mdb")
    s.close()
    report["answered"] = s.answered
    s.check_alive("close")
(SCRATCH / "report2.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
print(json.dumps(report, indent=1))
