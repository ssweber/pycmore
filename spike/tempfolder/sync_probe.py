"""Compare writing straight into the working EA_.mdb with C-more's own import.

Usage, from the worktree:

    uv run python spike/tempfolder/sync_probe.py import OUT SCRATCH
    uv run python spike/tempfolder/sync_probe.py direct OUT SCRATCH SQLFILE

Both modes hold the C-more lock over two EA-PGM sessions on the hidden desktop. The first
session opens a copy of fixture.cmpv in OUT and exports the four kinds (``start``). Then:

- ``import`` writes the records of ``records()`` with pycmore's writers and imports them:
  tags and messages with overwrite on, events with overwrite off.
- ``direct`` runs each line of SQLFILE on the working EA_.mdb (``mdbexec.ps1``), between
  steps, with no dialog open.

It exports the four kinds again (``after``), saves with Save Project As to OUT/saved.cmpv
and ends EA-PGM. The second session opens saved.cmpv and exports the four kinds a third
time (``reopened``). It copies the working EA_.mdb to SCRATCH at each step and dumps its
tables there (``mdb.ps1``). SCRATCH/result.json records what EA-PGM showed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import traceback
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(WORKTREE / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

from pycmore import (  # noqa: E402
    LANGUAGES,
    AlarmAction,
    Event,
    Message,
    Tag,
    TagTrigger,
    read_messages_xls,
    write_events_xls,
    write_messages_xls,
    write_tags_csv,
)

PS32 = r"C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe"
FIXTURES = WORKTREE / "tests/fixtures/cmore/v9.03"
EXPORTS = ("tags", "messages", "events-simple", "language")


def records() -> tuple[list[Tag], list[Message], list[Event]]:
    """Return the tags, messages and events that both modes add or change."""
    dev = {"device_name": "DEV001", "protocol_id": 113}
    tags = [
        Tag("Sync Bit", "Discrete", "C100", **dev),
        Tag("Sync S16", "Signed_int_16", "DS100", **dev),
        Tag("Sync F32", "Floating_PT_32", "DF100", **dev),
        Tag("Sync Text", "Ascii_String", data_count=10),
        # A changed tag: CT5 in the fixture.
        Tag("Ctr Done", "Discrete", "CT6", **dev),
    ]
    old = read_messages_xls(FIXTURES / "fixture_messages.XLS")[8]
    messages = [
        Message(20, ("Sync message", "Sync Nachricht")),
        replace(old, texts=("Tank level LOW (sync)", *old.texts[1:])),
    ]
    events = [
        Event(
            5,
            "Sync event",
            TagTrigger("Sync Bit", "D", "ON"),
            [AlarmAction(texts=("Sync alarm",) + ("",) * (LANGUAGES - 1))],
        )
    ]
    return tags, messages, events


def ps(script: str, *args: str) -> str:
    run = subprocess.run(
        [PS32, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / script), *args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    out = (run.stdout + run.stderr).strip()
    if run.returncode:
        raise RuntimeError(f"{script} failed: {out}")
    return out


def main() -> None:
    mode, out, scratch = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    sql = Path(sys.argv[4]).resolve() if mode == "direct" else None
    out.mkdir(parents=True, exist_ok=False)
    scratch.mkdir(parents=True, exist_ok=True)
    copy = out / "probe.cmpv"
    saved = out / "saved.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", copy)
    tags, messages, events = records()
    files = {
        "tags": out / "in_tags.csv",
        "messages": out / "in_messages.xls",
        "events-simple": out / "in_events.xls",
    }
    write_tags_csv(files["tags"], tags)
    write_messages_xls(files["messages"], messages)
    write_events_xls(files["events-simple"], events)
    result: dict = {"mode": mode, "steps": [], "imports": [], "sql": None, "error": None}

    def snap(s: cr.Session, label: str) -> None:
        assert s.main is not None
        folder = Path(os.environ["TEMP"]) / f"CMv9 ({s.main.hwnd:08X})"
        dest = scratch / label
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / "EA_.mdb", dest / "EA_.mdb")
        ps("mdb.ps1", "-Path", str(dest / "EA_.mdb"), "-Dump", str(dest))
        result["steps"].append({"step": label, "ldb": (folder / "EA_.ldb").exists()})

    def export_all(s: cr.Session, stage: str) -> None:
        for kind in EXPORTS:
            cr.export_kind(s, f"{stage}_{kind}", cr.KINDS[kind], f"{stage}_{kind}")

    held = cd.CmoreLock(cd.default_lock_path(), f"sync_probe {mode}")
    try:
        with held:
            with cd.cmore_session("sync_probe", held=held) as (desktop, pid):
                s = cr.Session(desktop, pid, out, cr.Settings(), record=False)
                s.start()
                s.open(copy)
                export_all(s, "start")
                snap(s, "start")
                if mode == "import":
                    for kind, overwrite in (
                        ("tags", True),
                        ("messages", True),
                        ("events-simple", False),
                    ):
                        outcome = cr.import_file(
                            s, f"import_{kind}", cr.KINDS[kind], files[kind], overwrite,
                            out / f"log_{kind}.csv",
                        )
                        result["imports"].append({"kind": kind, **outcome})
                else:
                    assert sql is not None
                    assert s.main is not None
                    folder = Path(os.environ["TEMP"]) / f"CMv9 ({s.main.hwnd:08X})"
                    result["sql"] = ps(
                        "mdbexec.ps1", "-Path", str(folder / "EA_.mdb"), "-SqlFile", str(sql)
                    ).splitlines()
                snap(s, "written")
                export_all(s, "after")
                snap(s, "after")
                s.save_as(saved)
                s.close()
                s.check_alive("close")
                result["answered_1"] = s.answered
            with cd.cmore_session("sync_probe", held=held) as (desktop, pid):
                s = cr.Session(desktop, pid, out, cr.Settings(), record=False)
                s.start()
                s.open(saved)
                export_all(s, "reopened")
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
