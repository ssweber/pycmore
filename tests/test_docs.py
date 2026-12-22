"""Tests that run what the README and the docs site show.

A ```text block whose commands start with `> pycmore` is a transcript. The test runs each
command against the fakes of EA-PGM and `EA_.mdb`, and compares the output with the block.
`convert-screens` runs against a fake of the C-more that pycmore starts. A ```csv block is a line
that the page tells the reader to add to `tags.csv`, and a ```json block before a transcript is an
event for `events.json`. The ```python blocks of a page run in order, in one namespace.
"""

from __future__ import annotations

import functools
import io
import json
import re
import shlex
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from pycmore import read_events_xls, read_tags_csv
from pycmore.cli import EXIT_OK, Env, main
from pycmore.live._cmore import StepTimes
from pycmore.live._win32 import Capture
from pycmore.tags import Tag, TagDataType

from .live_fakes import FakeDatabase, FakeScreens, FakeSystem, _event, _message, _tag
from .test_cli_add_screens import picture, write_screens
from .test_ea9_cmpv import Bench, FakeConverter, UserCmore, archive

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FIXTURES = ROOT / "tests" / "fixtures" / "cmore" / "v9.03"
PAGES = [ROOT / "README.md", *sorted(DOCS.glob("**/*.md"))]
PAGES = [p for p in PAGES if p.name != "prd.md" and "research" not in p.parts]
FENCE = re.compile(r"^```(\w+)\n(.*?)^```$", re.MULTILINE | re.DOTALL)
PROMPT = "> pycmore "
TRANSCRIPT_PAGES = [
    "README.md",
    "docs/getting-started/quickstart.md",
    "docs/guides/command.md",
    "docs/guides/command-details.md",
    "docs/guides/nicknames.md",
    "docs/guides/screenshots.md",
]


def page_name(page: Path) -> str:
    return page.relative_to(ROOT).as_posix()


def blocks(page: Path) -> list[tuple[str, str]]:
    """Return the language and the text of each fenced block of *page*."""
    return FENCE.findall(page.read_text(encoding="utf-8"))


def transcript(text: str) -> list[tuple[str, list[str]]]:
    """Return each command of a transcript with the lines that the block shows under it."""
    steps: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith(PROMPT):
            steps.append((line.removeprefix(PROMPT), []))
        else:
            steps[-1][1].append(line)
    return steps


def plant(*, enabled: bool = True) -> FakeDatabase:
    """Return the project that the docs use: four tags, one message and one event."""
    alarm, trigger, action = _event(1, 1, 1, 10001, "Pump fault", "Pump fault", enable=enabled)
    return FakeDatabase(
        {
            "Device": [
                {"DeviceID": 1, "DeviceName": "<INTERNAL>", "Protocol": 0},
                {"DeviceID": 2, "DeviceName": "DEV001", "Protocol": 113},
            ],
            "Tag": [
                _tag(10001, 2, "Pump Fault", 0, "C", "10", ref=1),
                _tag(10002, 2, "Tank Level", 1, "DS", "20"),
                _tag(10003, 2, "Valve Open", 0, "C", "3"),
                _tag(10004, 1, "Batch Count", 2),
            ],
            "Message": [_message(8, "Tank low")],
            "Alarm": [alarm],
            "AlarmEventTag": [trigger],
            "AlarmActionAlarm": [action],
        }
    )


def screen(red: int) -> Capture:
    """Return an 800x600 canvas with a 480x272 screen in its corner and C-more's grey around it."""
    row = bytes([0, 0, red, 255]) * 480 + bytes([192, 192, 192, 255]) * 320
    return Capture(800, 600, row * 272 + bytes([192, 192, 192, 255]) * (800 * 328))


def add_event(path: Path, event: dict[str, Any]) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    document["events"].append(event)
    path.write_text(json.dumps(document), encoding="utf-8")


def edit_for_command_page(workspace: Path) -> None:
    with (workspace / "tags.csv").open("ab") as file:
        file.write(b'113,"DEV001","Tank High","Discrete",1,0,"C100",0,0\r\n')
    for name, old, new in (
        ("messages.json", "Tank low", "Tank level low"),
        ("events.json", '"Pump fault"\n', '"Pump 1 fault"\n'),
    ):
        path = workspace / name
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, text
        path.write_text(text.replace(old, new), encoding="utf-8")


def converter(folder: Path) -> Callable[..., Any]:
    """Return a stand-in for `convert_ea9`, with a C-more that saves the screens 1 and 2."""
    folder.mkdir()
    exe = folder / "EA-PGM.exe"
    exe.write_bytes(b"")
    fake = FakeConverter()
    fake.saved = archive("Scr1.kescr", "Scr2.kescr")
    bench = Bench(folder, folder, exe, folder, UserCmore(folder / "user"))
    return functools.partial(bench.run, fake=fake)


def write_nicknames(path: Path) -> None:
    import pyclickplc

    names = {"C10": "Pump Fault", "DS21": "Tank Level", "Y1": "Pump Run", "C3": "Valve 2 Open"}
    records = {}
    for address, nickname in names.items():
        record = pyclickplc.make_address_record(address, nickname=nickname)
        records[record.addr_key] = record
    pyclickplc.write_csv(path, records)


def run(
    argv: list[str],
    system: FakeSystem,
    db: FakeDatabase,
    convert: Callable[..., Any] | None = None,
) -> str:
    """Run the command, check that it exits with 0 and return its output."""
    out = io.StringIO()
    times: dict[str, Any] = {}
    if isinstance(system, FakeScreens):
        times = {"clock": system.clock, "sleep": system.clock.sleep}
    env = Env(
        system=lambda: system,
        database=db,
        out=out,
        now=lambda: datetime(2026, 12, 17, 9, 30, 0),
        convert=convert,
        step_times=StepTimes(open_timeout=0.05, close_timeout=0.05, grace=0.02, poll=0.001),
        **times,
    )
    assert main(argv, env) == EXIT_OK, out.getvalue()
    return out.getvalue()


def test_every_page_with_a_transcript_is_tested() -> None:
    pages = {page_name(p) for p in PAGES if f"\n{PROMPT}" in p.read_text(encoding="utf-8")}
    assert pages == set(TRANSCRIPT_PAGES)


@pytest.mark.parametrize("name", TRANSCRIPT_PAGES)
def test_commands_print_what_the_page_shows(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    workspace = tmp_path / "plant"
    system = FakeSystem(tmp_path / "temp")
    db = plant(enabled=name != "docs/guides/command.md")
    convert = None
    if name.endswith("command.md"):
        system.capture_result = picture(800, 480)
        tags = [
            Tag("Valve Open", TagDataType.DISCRETE, "C3", "DEV001", 113),
            Tag("Pump1_Cmd", TagDataType.DISCRETE, "C150", "DEV001", 113),
        ]
        write_screens(tmp_path / "station.eap9", tags, titles=("Main", "Pumps"))
        convert = converter(tmp_path / "converter")
        run(["pull", "plant"], system, db)
        edit_for_command_page(workspace)
    if name.endswith("nicknames.md"):
        pytest.importorskip("pyclickplc")
        write_nicknames(tmp_path / "nicknames.csv")
    if name.endswith("screenshots.md"):
        system = FakeScreens(tmp_path / "temp", {1: "Main", 2: "Settings"}, [1])
        system.pictures = {1: screen(10), 2: screen(20)}
        system.painted = system.pictures[1]

    commands = 0
    for language, text in blocks(ROOT / name):
        if language == "csv":
            with (workspace / "tags.csv").open("ab") as file:
                file.write(text.replace("\n", "\r\n").encode("cp1252"))
        elif language == "json" and "trigger" in (event := json.loads(text)):
            add_event(workspace / "events.json", event)
        elif language == "text" and text.startswith(PROMPT):
            for command, shown in transcript(text):
                printed = run(shlex.split(command), system, db, convert)
                # pycmore prints the paths of the system that runs it.
                assert printed.replace("\\", "/").splitlines() == [
                    line.replace("\\", "/") for line in shown
                ], command
                commands += 1
    assert commands


def test_the_event_file_of_the_command_page_is_valid(tmp_path: Path) -> None:
    """The page's example of events.json must load, and `push` must accept its event."""
    system, db = FakeSystem(tmp_path / "temp"), plant()
    run(["pull", str(tmp_path / "ws")], system, db)
    text = next(t for lang, t in blocks(DOCS / "guides" / "command.md") if lang == "json")
    add_event(tmp_path / "ws" / "events.json", json.loads(text)["events"][0])
    assert "1 event added" in run(["push", str(tmp_path / "ws")], system, db)


def test_readme_example_writes_files_that_pycmore_reads_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    run_python(ROOT / "README.md")
    assert list(read_tags_csv("tags.csv")) == ["Pump Fault"]
    alarm = read_events_xls("events.xls")[1].alarm
    assert alarm is not None
    assert alarm.texts[:2] == ("Pump fault", "Pumpenstörung")


def run_python(page: Path, *, pyrung: bool = False) -> None:
    """Run the ```python blocks of *page* that import pyrung, or those that do not.

    pyrung is not a dependency of pycmore, so most environments do not have it.
    """
    namespace: dict[str, Any] = {}
    for language, text in blocks(page):
        if language == "python" and ("from pyrung" in text) == pyrung:
            exec(compile(text, page_name(page), "exec"), namespace)


def test_the_public_tag_script_writes_only_public_tags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("pyrung")
    import pyclickplc

    comments = {
        "Y1": ("Run Lamp", "[public] Run lamp"),
        "DS1": ("Tank Level", "[readonly, public] Tank level"),
        "C1": ("Door", "The public door"),
        "C2": ("Step", "[readonly]"),
        "C3": ("Spare", ""),
    }
    records = {}
    for address, (nickname, comment) in comments.items():
        record = pyclickplc.make_address_record(address, nickname=nickname, comment=comment)
        records[record.addr_key] = record
    pyclickplc.write_csv(tmp_path / "nicknames.csv", records)
    monkeypatch.chdir(tmp_path)
    run_python(DOCS / "guides" / "nicknames.md", pyrung=True)
    written = pyclickplc.read_csv("public.csv")
    assert {r.nickname for r in written.values() if r.nickname} == {"Run Lamp", "Tank Level"}


@pytest.mark.parametrize(
    "page",
    [p for p in PAGES if p.name != "README.md" and "```python" in p.read_text(encoding="utf-8")],
    ids=page_name,
)
def test_python_examples_run(page: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for fixture in FIXTURES.iterdir():
        if fixture.suffix.lower() in {".csv", ".xls"}:
            shutil.copy(fixture, tmp_path / fixture.name)
    shutil.copy(FIXTURES / "fixture_language.XLS", tmp_path / "language_export.XLS")
    shutil.copy(FIXTURES / "fixture_language.XLS", tmp_path / "export.XLS")
    shutil.copy(FIXTURES / "fixture_events_all.XLS", tmp_path / "all_events.XLS")
    if "pyclickplc" in page.read_text(encoding="utf-8"):
        pytest.importorskip("pyclickplc")
        write_nicknames(tmp_path / "nicknames.csv")
        write_nicknames(tmp_path / "line2.csv")
    monkeypatch.chdir(tmp_path)
    run_python(page)


def test_docs_pages_name_no_person_and_no_local_path() -> None:
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        assert not re.search(r"\bSam\b|[A-Z]:[\\/]Users", text), page_name(page)
