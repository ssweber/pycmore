"""Live tests of the `pycmore` command against EA-PGM 9.03 on the runner's hidden desktop.

The first test opens two copies of fixture.cmpv in one session. In the first copy, the
command pulls, pushes the candidates below and takes a screenshot. In the second, C-more's own
import adds the same candidates. The database rows and the exports of the two copies must be
the same. The second test does the same with two copies of a base project that holds events
with other triggers and actions, and compares the database rows.

The command runs in this process, on a thread that `SetThreadDesktop` moves onto the hidden
desktop, so it sees EA-PGM's windows there and nothing on Sam's screen. The runner's EA-PGM
has a temp folder of its own, so the tests give the command a `System` that looks there for the
working folder.

These tests run only with PYCMORE_LIVE=1. The runner's lock lets only two runs at a time drive
EA-PGM. Sam may have C-more open meanwhile: he ruled so on 2026-12-18. The tests name their own
EA-PGM with `--pid`.
"""

from __future__ import annotations

import ctypes
import io
import json
import shutil
import struct
import threading
import zlib
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import Env, main
from pycmore.colors import Color
from pycmore.events import (
    AlarmAction,
    Event,
    TagTrigger,
    TriggerDataType,
    TriggerState,
    format_events_all_xls,
    format_events_xls,
)
from pycmore.live._win32 import System
from pycmore.live._workspace import format_events_json, format_messages_json
from pycmore.messages import Message, format_messages_xls
from pycmore.tags import Device, Tag, TagDataType, format_tags_csv, read_tags_csv
from tests.event_id_runs import BIT, MIXED, WORD, alarm
from tests.event_id_runs import TAGS as ID_TAGS
from tests.test_cmore_runner import FIXTURES, cd, cr

pytestmark = pytest.mark.cmore

TEXTS = ("Ünïcode text", "zweite Sprache")
CANDIDATE_TAGS = [
    Tag("Cli X1", TagDataType.DISCRETE, "X1", Device("click")),
    Tag("Cli DF", TagDataType.FLOATING_PT_32, "DF20", Device("click"), retentive=True),
    Tag("Cli Internal", TagDataType.SIGNED_INT_16),
    # An update: the fixture has Speed SP at DS7.
    Tag("Speed SP", TagDataType.SIGNED_INT_16, "DS70", Device("click")),
]
CANDIDATE_MESSAGES = [
    Message(30, TEXTS, text_color=Color(10, 20, 30), sound=True, sound_repeat=3),
    # An update of the fixture's message 8.
    Message(8, ("Changed by pycmore",), back_color=Color(200, 100, 0), log=True),
]
ALARM = AlarmAction(("Alarm text", "Alarmtext"), require_confirmation=True, save_to_sd=True)
CANDIDATE_EVENTS = [
    # Updates of the fixture's events 2 and 3. Event 3 is disabled in the fixture.
    Event(
        2,
        "Speed changed",
        TagTrigger("Speed SP", TriggerDataType.SIGNED_INT_16, TriggerState.OUTSIDE_RANGE, -5, 50),
        (AlarmAction(("Speed alarm",), show_banner=False, text_blink=True),),
    ),
    Event(
        3,
        "Timer on",
        TagTrigger("Timer Done", TriggerDataType.DISCRETE, TriggerState.ON),
        (ALARM,),
    ),
    Event(
        20,
        "Float in range",
        TagTrigger("Cli DF", TriggerDataType.FLOATING_PT_32, TriggerState.INSIDE_RANGE, 0.5, 2.25),
        (ALARM,),
    ),
    Event(
        22,
        "X1 off",
        TagTrigger("Cli X1", TriggerDataType.DISCRETE, TriggerState.OFF),
        (AlarmAction(TEXTS, back_color=Color(0, 0, 255)),),
    ),
]
EXPORTS = ("tags", "messages", "events-simple")


def on_desktop(desktop: cd.Desktop, fn: Callable[[], Any]) -> Any:
    """Run *fn* on a thread that is moved onto *desktop*, and return what it returns."""
    box: dict[str, Any] = {}

    def run() -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetThreadDesktop.argtypes = [ctypes.c_void_p]
        if not user32.SetThreadDesktop(desktop._desktop):  # noqa: SLF001
            box["error"] = ctypes.WinError(ctypes.get_last_error())
            return
        try:
            box["value"] = fn()
        except BaseException as exc:  # The test thread re-raises it.
            box["error"] = exc

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    if "error" in box:
        raise box["error"]
    return box["value"]


def live_system(desktop: cd.Desktop) -> System:
    """Return a `Win32System` whose temp folder is that of the EA-PGM on *desktop*."""
    from pycmore.live._win32 import Win32System

    temp = desktop.temp_folder
    assert temp is not None

    class SessionSystem(Win32System):
        def temp_root(self) -> Path:
            return temp

    return SessionSystem()


def cli(desktop: cd.Desktop, *argv: str) -> tuple[int, dict[str, Any]]:
    """Run `pycmore <argv> --json` on *desktop* and return its exit code and output."""
    out = io.StringIO()
    env = Env(system=lambda: live_system(desktop), out=out)
    code = on_desktop(desktop, lambda: main([*argv, "--json"], env))
    return code, json.loads(out.getvalue())


def png_pixels(path: Path) -> set[bytes]:
    """Return the distinct RGB pixels of a PNG that pycmore wrote (8-bit RGB, filter 0)."""
    data = path.read_bytes()
    width, height = struct.unpack(">II", data[16:24])
    chunks, pos = b"", 8
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        if data[pos + 4 : pos + 8] == b"IDAT":
            chunks += data[pos + 8 : pos + 8 + length]
        pos += 12 + length
    raw = zlib.decompress(chunks)
    stride = 1 + 3 * width
    return {
        raw[row * stride + 1 + 3 * x : row * stride + 4 + 3 * x]
        for row in range(height)
        for x in range(width)
    }


def rows(path: Path, kind: str) -> Counter:
    return Counter(cr.normalize_rows(path, cr.KINDS[kind].row_number))


TABLES = (
    "Device",
    "Tag",
    "Message",
    "Alarm",
    "AlarmEventTag",
    "AlarmEventDate",
    "AlarmEventScr",
    "AlarmEventTagComb",
    "AlarmEventTagCombParam",
    "AlarmActionAlarm",
    "AlarmActionTag",
    "AlarmActionTagCopy",
    "AlarmActionSound",
    "AlarmActionScrCap",
    "AlarmActionBklight",
    "AlarmActionScrChg",
    "AlarmActionMsgBox",
    "AlarmActionMath",
)


def dump_tables(desktop: cd.Desktop, pid: int, path: Path) -> dict[str, list[str]]:
    """Return every row of `TABLES` in the open project's `EA_.mdb`, one JSON line per row,
    sorted, and write them to *path*."""
    from pycmore.live._cmore import select_target
    from pycmore.live._jet import JetDatabase

    database = on_desktop(desktop, lambda: select_target(live_system(desktop), pid=pid).database)
    results = JetDatabase(database).query_many([f"SELECT * FROM [{t}]" for t in TABLES])
    dump = {
        table: sorted(
            json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)
            for row in result.dicts()
        )
        for table, result in zip(TABLES, results, strict=True)
    }
    path.write_text(json.dumps(dump, ensure_ascii=False, indent=1), encoding="utf-8")
    return dump


def press_ok_in_tag_name_database(desktop: cd.Desktop, pid: int) -> None:
    """Open the Tag Name Database of the open project and close it with OK."""
    from pycmore.live._cmore import mark_changed, select_target

    system = live_system(desktop)
    mark_changed(system, select_target(system, pid=pid))


def table_differences(a: dict[str, list[str]], b: dict[str, list[str]]) -> list[str]:
    """Return each row that only one of the dumps *a* and *b* holds."""
    lines = []
    for table in TABLES:
        only_a, only_b = (
            Counter(a[table]) - Counter(b[table]),
            Counter(b[table]) - Counter(a[table]),
        )
        lines += [f"{table} push only: {row}" for row in only_a]
        lines += [f"{table} import only: {row}" for row in only_b]
    return lines


def test_push_matches_cmores_import_and_screenshot_is_not_blank(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    pushed, imported = out / "pushed.cmpv", out / "imported.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", pushed)
    shutil.copyfile(FIXTURES / "fixture.cmpv", imported)
    source = tmp_path / "source"
    source.mkdir()
    files = {
        "tags": source / "tags.csv",
        "messages": source / "messages.xls",
        "events-simple": source / "events.xls",
    }
    files["tags"].write_bytes(format_tags_csv(CANDIDATE_TAGS).encode("cp1252"))
    files["messages"].write_bytes(format_messages_xls(CANDIDATE_MESSAGES))
    files["events-simple"].write_bytes(format_events_xls(CANDIDATE_EVENTS))
    workspace, again = tmp_path / "workspace", tmp_path / "again"
    by_push: dict[str, Path] = {}
    by_import: dict[str, Path] = {}

    with cd.cmore_session("cli builder: live test of pycmore push") as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings())
        s.start()
        s.open(pushed)

        code, status = cli(desktop, "status", "--pid", str(pid))
        assert code == 0, status
        assert status["target"]["project"] == "pushed.cmpv"
        assert status["busy"] == []

        code, result = cli(desktop, "pull", str(workspace), "--pid", str(pid))
        assert code == 0, result
        assert result["left_out"]["messages"] == {
            "5": "a text holds an embedded value",
            "12": "a text holds an embedded value",
        }
        # The workspace gets the candidates on top of what it pulled.
        tags = read_tags_csv(workspace / "tags.csv")
        tags.update({t.tag_name: t for t in CANDIDATE_TAGS})
        (workspace / "tags.csv").write_bytes(format_tags_csv(tags).encode("cp1252"))
        merge(workspace / "messages.json", format_messages_json(CANDIDATE_MESSAGES), "messages")
        merge(workspace / "events.json", format_events_json(CANDIDATE_EVENTS), "events")
        code, listed = cli(desktop, "list", "events", "--pid", str(pid))
        assert code == 0, listed
        assert listed["left_out"] == {"4": "its actions are Alarm and Sound, not one Alarm"}

        code, diff = cli(desktop, "diff", str(workspace), "--pid", str(pid))
        assert code == 0, diff
        assert diff["counts"]["tags"] == {"add": 3, "update": 1, "unchanged": 18, "not_deleted": 0}
        assert diff["counts"]["events"]["add"] == 2
        assert diff["counts"]["events"]["update"] == 2

        # A dialog that is open in C-more stops the push.
        dialog = cr._open_database(s, "busy", cr.KINDS["messages"])  # noqa: SLF001
        code, busy = cli(desktop, "push", str(workspace), "--pid", str(pid))
        assert code == 3, busy
        assert busy["error"]["code"] == "busy"
        cr._close_database(s, "busy", dialog)  # noqa: SLF001

        code, push = cli(
            desktop, "push", str(workspace), "--pid", str(pid), "--backup-dir", str(out / "bak")
        )
        assert code == 0, push
        assert push["written"] is True
        assert Path(push["backup"]).is_file()

        code, after = cli(desktop, "diff", str(workspace), "--pid", str(pid))
        assert code == 0, after
        assert after["changes"] == [] and after["changed_in_cmore"] == []
        # Before any export: C-more's Event Manager export changes Tag.Ref.
        pushed_rows = dump_tables(desktop, pid, out / "tables_push.json")

        code, shot = cli(desktop, "screenshot", str(out / "screen.png"), "--pid", str(pid))
        assert code == 0, shot
        assert shot["blank"] is False
        # fixture.cmpv is a CM5-T7W project.
        assert (shot["width"], shot["height"], shot["cropped"]) == (800, 480, True)
        assert len(png_pixels(out / "screen.png")) > 1

        for kind in EXPORTS:
            by_push[kind] = cr.export_kind(s, f"push_{kind}", cr.KINDS[kind], f"push_{kind}")
        code, pulled = cli(desktop, "pull", str(again), "--pid", str(pid))
        assert code == 0, pulled
        s.close()
        # C-more asked to save the changes, so the push marked the project as changed.
        assert any(a["prompt"] == "Save changes" for a in s.answered)

        s.open(imported)
        for kind in EXPORTS:
            outcome = cr.import_file(
                s, f"import_{kind}", cr.KINDS[kind], files[kind], True, out / f"log_{kind}.csv"
            )
            assert outcome["log"] is None, outcome
            assert cr.import_errors(outcome) == [], outcome
        # The push closes the Tag Name Database with OK, which sets Tag.Ref. Do the same here.
        on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
        imported_rows = dump_tables(desktop, pid, out / "tables_import.json")
        for kind in EXPORTS:
            by_import[kind] = cr.export_kind(s, f"import_{kind}", cr.KINDS[kind], f"imp_{kind}")
        s.close()

    # The push wrote the rows that C-more's import wrote, ids and hidden columns included.
    assert table_differences(pushed_rows, imported_rows) == []
    for kind in EXPORTS:
        assert rows(by_push[kind], kind) == rows(by_import[kind], kind), kind
    # pull writes the tag CSV that C-more's export writes.
    assert (again / "tags.csv").read_bytes() == by_push["tags"].read_bytes()


def test_push_numbers_events_as_cmores_import_in_a_project_with_other_events(
    tmp_path: Path,
) -> None:
    """C-more's import first adds events with every trigger type, and every action type but
    Mail and FTP, to two copies of a base project."""
    out = tmp_path / "out"
    out.mkdir()
    candidates = [
        Event(110, "Changed", WORD, (ALARM,)),  # An update.
        Event(20, "Before the others", BIT, (ALARM,)),
        Event(120, "After the others", WORD, (AlarmAction(TEXTS),)),
    ]
    files = {
        "tags": out / "tags.csv",
        "events-all": out / "mixed.xls",
        "events-simple": out / "candidates.xls",
    }
    files["tags"].write_bytes(format_tags_csv(ID_TAGS).encode("cp1252"))
    files["events-all"].write_bytes(format_events_all_xls([*MIXED, alarm(110)]))
    files["events-simple"].write_bytes(
        format_events_xls(sorted(candidates, key=lambda event: event.number))
    )
    workspace = tmp_path / "workspace"

    def add(s: Any, step: str, kind: str) -> None:
        log = out / f"{step}_log.csv"
        outcome = cr.import_file(s, step, cr.KINDS[kind], files[kind], True, log)
        assert outcome["log"] is None and cr.import_errors(outcome) == [], outcome

    with cd.cmore_session("cli builder: live test of event ids") as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings())
        s.start()
        dumps = {}
        for name in ("pushed", "imported"):
            project = out / f"{name}.cmpv"
            shutil.copyfile(FIXTURES / "base" / "base_T7W.cmpv", project)
            s.open(project)
            add(s, f"{name}_tags", "tags")
            add(s, f"{name}_mixed", "events-all")
            if name == "pushed":
                code, result = cli(desktop, "pull", str(workspace), "--pid", str(pid))
                assert code == 0, result
                merge(workspace / "events.json", format_events_json(candidates), "events")
                code, push = cli(desktop, "push", str(workspace), "--pid", str(pid))
                assert code == 0, push
                assert push["written"] is True
            else:
                add(s, f"{name}_candidates", "events-simple")
                # The push closes the Tag Name Database with OK, which sets Tag.Ref.
                on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
            dumps[name] = dump_tables(desktop, pid, out / f"tables_{name}.json")
            s.close()

    empty = [table for table in TABLES if not dumps["pushed"][table]]
    assert empty == ["Message"]
    assert table_differences(dumps["pushed"], dumps["imported"]) == []


def merge(path: Path, candidates: bytes, kind: str) -> None:
    """Put the records of *candidates* into the workspace file *path*, by number."""
    document = json.loads(path.read_text(encoding="utf-8"))
    merged = {record["number"]: record for record in document[kind]}
    for record in json.loads(candidates)[kind]:
        merged[record["number"]] = record
    document[kind] = list(merged.values())
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
