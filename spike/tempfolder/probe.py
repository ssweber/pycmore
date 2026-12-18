"""Find the files that EA-PGM creates or holds open while a project is open.

Usage: uv run --with psutil python probe.py WORKTREE OUT SCRATCH LANGFILE

Opens a copy of fixture.cmpv in OUT on the hidden desktop through cmore_session. It imports
a tag CSV, an Event Manager file and a Language Edit file, exports the Event Manager and
Language Edit, saves with Save Project, and closes. At each stage it records the files that
changed in the watched folders, the files that EA-PGM holds open, and the sha256 of each
file in EA-PGM's CMv9 folder. It copies that folder to SCRATCH/<stage>/. A thread
polls %TEMP%, the CMv9 folder and OUT every 0.2 s to catch files that live only briefly.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import psutil

WORKTREE = Path(sys.argv[1])
OUT = Path(sys.argv[2])
SCRATCH = Path(sys.argv[3])
LANGFILE = Path(sys.argv[4])
sys.path.insert(0, str(WORKTREE / "devtools"))
sys.path.insert(0, str(WORKTREE))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

from pycmore import Tag, write_events_xls, write_tags_csv  # noqa: E402
from tests.event_candidates import build_candidate_events  # noqa: E402

TEMP = Path(os.environ["TEMP"])
BIG = [TEMP, Path(os.environ["APPDATA"])]
FAST = [
    Path(os.environ["LOCALAPPDATA"]) / "VirtualStore",
    Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03"),
    Path(os.environ["USERPROFILE"]) / "Documents" / "AutomationDirect",
    OUT,
]
SCRATCH_KEY = str(SCRATCH).lower()


def stat_walk(root: Path, files: dict[str, list]) -> None:
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
        if dirpath.lower().startswith(SCRATCH_KEY) or "\\claude\\" in dirpath.lower():
            dirnames[:] = []
            continue
        if Path(dirpath) == TEMP:
            # These folders belong to an EA-PGM that the script did not start.
            dirnames[:] = [name for name in dirnames if not name.startswith("CMv9")]
        for name in dirnames:
            files[os.path.join(dirpath, name) + os.sep] = [0, 0]
        for name in filenames:
            p = os.path.join(dirpath, name)
            try:
                st = os.stat(p)
            except OSError:
                continue
            files[p] = [st.st_size, st.st_mtime_ns]


# The session's temp folder, once EA-PGM runs. The CMv9 folders in %TEMP% belong to the user's
# own EA-PGM, so the script does not read them.
private: list[Path] = []


def cmv_dirs() -> list[Path]:
    return sorted(p for root in private if root.is_dir() for p in root.glob("CMv9*"))


def sha(p: Path) -> str:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    except OSError as exc:
        return f"<{exc.__class__.__name__}>"


def fast_snapshot() -> dict[str, list]:
    files: dict[str, list] = {}
    for p in TEMP.iterdir():
        if p.name.startswith("CMv9"):
            continue
        try:
            st = p.stat()
            files[str(p) + (os.sep if p.is_dir() else "")] = [st.st_size, st.st_mtime_ns]
        except OSError:
            pass
    for d in cmv_dirs():
        stat_walk(d, files)
    for root in FAST:
        stat_walk(root, files)
    pd = Path(os.environ["PROGRAMDATA"])
    for p in pd.iterdir():
        files[str(p) + os.sep] = [0, 0]
    return files


def held(pid: int) -> list[str]:
    paths: set[str] = set()
    try:
        procs = [psutil.Process(pid), *psutil.Process(pid).children(recursive=True)]
    except psutil.Error:
        return []
    for proc in procs:
        try:
            for f in proc.open_files():
                paths.add(f.path)
        except psutil.Error as exc:
            paths.add(f"<error {exc!r}>")
    return sorted(paths)


def diff(a: dict, b: dict) -> dict[str, list[str]]:
    return {
        "added": sorted(set(b) - set(a)),
        "removed": sorted(set(a) - set(b)),
        "changed": sorted(p for p in set(a) & set(b) if a[p] != b[p]),
    }


report: dict = {"stages": {}, "seen": {}}
current_stage = "start"
pid_box: list[int] = []
stop = threading.Event()


def poller() -> None:
    seen = report["seen"]
    while not stop.is_set():
        names: list[str] = []
        try:
            names += [str(p) for p in TEMP.iterdir()]
            for d in cmv_dirs():
                for dirpath, dirnames, filenames in os.walk(d):
                    names += [os.path.join(dirpath, n) for n in filenames + dirnames]
            if OUT.exists():
                names += [str(p) for p in OUT.iterdir()]
        except OSError:
            pass
        if pid_box:
            names += [f"HELD {p}" for p in held(pid_box[0])]
        for n in names:
            if n not in seen:
                seen[n] = current_stage
        time.sleep(0.2)


def save_report() -> None:
    (SCRATCH / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


prev = fast_snapshot()


def stage(name: str, pid: int | None) -> None:
    global prev, current_stage
    snap = fast_snapshot()
    d = diff(prev, snap)
    h = held(pid) if pid else []
    hashes = {}
    for cmv in cmv_dirs():
        for p in cmv.rglob("*"):
            if p.is_file():
                st = p.stat()
                hashes[str(p)] = [sha(p), st.st_size, datetime.fromtimestamp(st.st_mtime).isoformat()]
        dest = SCRATCH / name / cmv.name
        try:
            shutil.copytree(cmv, dest)
        except (OSError, shutil.Error) as exc:
            report.setdefault("copy_errors", []).append(f"{name}: {exc}")
    report["stages"][name] = {"time": datetime.now().isoformat(), "diff": d, "held": h, "hashes": hashes}
    prev = snap
    current_stage = f"after {name}"
    save_report()
    print(name, {k: len(v) for k, v in d.items()}, "held", len(h), "cmv", len(hashes), flush=True)


def big_snapshot() -> dict[str, list]:
    files: dict[str, list] = {}
    for root in BIG:
        stat_walk(root, files)
    return files


OUT.mkdir(parents=True, exist_ok=True)
SCRATCH.mkdir(parents=True, exist_ok=True)
copy = OUT / "probe.cmpv"
shutil.copyfile(WORKTREE / "tests/fixtures/cmore/v9.03/fixture.cmpv", copy)
tags_csv = OUT / "probe_tags.csv"
write_tags_csv(
    tags_csv,
    [Tag("ProbeTagA", "Signed_int_16"), Tag("ProbeTagB", "Discrete", retentive=True)],
)
events_xls = OUT / "probe_events.xls"
write_events_xls(events_xls, build_candidate_events())
lang_xls = OUT / "probe_language.xls"
shutil.copyfile(LANGFILE, lang_xls)
report["cmv_before"] = [p.name for p in cmv_dirs()]
print("big walk before", flush=True)
big_before = big_snapshot()
prev = fast_snapshot()

threading.Thread(target=poller, daemon=True).start()
settings = cr.Settings()
try:
    with cd.cmore_session("tempprobe probe.py") as (desktop, pid):
        pid_box.append(pid)
        private.append(desktop.temp_folder)
        report["pid"] = [pid, f"{pid:08X}"]
        report["pid_create_time"] = psutil.Process(pid).create_time()
        s = cr.Session(desktop, pid, OUT, settings, record=False)
        s.start()
        report["main_hwnd"] = [s.main.hwnd, f"{s.main.hwnd:08X}"] if s.main else None
        stage("launched", pid)
        s.open(copy)
        time.sleep(3)
        stage("opened", pid)
        report["import_tags"] = cr.import_file(
            s, "import_tags", cr.KINDS["tags"], tags_csv, False, OUT / "log_tags.csv"
        )
        time.sleep(2)
        stage("imported_tags", pid)
        report["import_events"] = cr.import_file(
            s, "import_events", cr.KINDS["events-simple"], events_xls, True, OUT / "log_ev.csv"
        )
        time.sleep(2)
        stage("imported_events", pid)
        cr.export_kind(s, "export_events", cr.KINDS["events-simple"], "exp_events")
        time.sleep(2)
        stage("exported_events", pid)
        report["import_language"] = cr.import_file(
            s, "import_language", cr.KINDS["language"], lang_xls, False, OUT / "log_lang.csv"
        )
        time.sleep(2)
        stage("imported_language", pid)
        cr.export_kind(s, "export_language", cr.KINDS["language"], "exp_language")
        time.sleep(2)
        stage("exported_language", pid)
        s.command(cd.SAVE_PROJECT)
        s.settle("save", cr.SAVE_PROMPTS, finished=lambda m: m.enabled)
        time.sleep(3)
        stage("saved", pid)
        s.close()
        time.sleep(3)
        stage("closed", pid)
        pid_box.clear()
    time.sleep(2)
    stage("ended", None)
finally:
    stop.set()
    save_report()
print("big walk after", flush=True)
big_after = big_snapshot()
d = diff(big_before, big_after)
report["big_diff"] = {k: [p for p in v if "\\claude\\" not in p.lower()] for k, v in d.items()}
report["cmv_after"] = [p.name for p in cmv_dirs()]
save_report()
print("done", flush=True)
