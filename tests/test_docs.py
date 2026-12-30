"""Tests that run what the README and the docs site show.

A ```text block whose commands start with `> pycmore` or `> uv run pycmore` is a transcript. The test runs each
command against the fakes of EA-PGM and `EA_.mdb`, and compares the output with the block.
`convert-screens` runs against a fake of the C-more that pycmore starts. A ```csv block is a line
that the page tells the reader to add to `tags.csv`, except on the page about tags and PLCs, where it is the
`tags.csv` that `pull` writes for a Modbus device. A ```json block before a transcript is an event for
`events.json`. The ```python blocks of a page run in order, in one namespace. If a block
about screens gives a `LayoutError` or a `LayoutWarning`, the ```text block after it has the message.
A ```toml block is the file `pycmore.toml` of the blocks after it, unless it starts with `[programs]`.
On the page about the objects, a ```python block without a `Panel` has only calls for a screen. `run_calls` runs it on
a screen of its own, and saves the picture that the page shows below the block.

The page of the cheat sheet includes a file of the package, so that file has a test of its own.

The previews of the screens that a page builds are in `docs/guides/images/`. If you change such a
screen, run this file with PYCMORE_WRITE_PICTURES=1 to write the pictures again.
"""

from __future__ import annotations

import functools
import io
import json
import os
import re
import shlex
import shutil
import sys
import warnings
from collections.abc import Callable, Mapping
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from devtools.check_docs_site import broken_links
from pycmore import screens
from pycmore.cli import EXIT_OK, Env, main
from pycmore.ea9 import _alarm_file
from pycmore.ea9._images import PictureFile, png_of
from pycmore.ea9._theme_file import read_programs
from pycmore.ea9.objects import Screen
from pycmore.live._cmore import StepTimes
from pycmore.live._win32 import Capture
from pycmore.tags import Device, Tag, TagDataType

from .live_fakes import FakeDatabase, FakeScreens, FakeSystem, _event, _message, _tag
from .test_cli_add_screens import picture, write_screens
from .test_ea9_cmpv import Bench, FakeConverter, UserCmore, archive

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FIXTURES = ROOT / "tests" / "fixtures" / "cmore" / "v9.03"
PAGES = [ROOT / "README.md", *sorted(DOCS.glob("**/*.md"))]
PAGES = [p for p in PAGES if p.name != "prd.md" and "research" not in p.parts]
FENCE = re.compile(r"^```(\w+)\n(.*?)^```$", re.MULTILINE | re.DOTALL)
PROMPT = re.compile(r"^> (?:uv run )?pycmore ", re.MULTILINE)
TRANSCRIPT_PAGES = [
    "docs/getting-started/first-screen.md",
    "docs/getting-started/quickstart.md",
    "docs/guides/command.md",
    "docs/guides/command-details.md",
    "docs/guides/nicknames.md",
    "docs/guides/screens.md",
    "docs/guides/screenshots.md",
]
FIRST_SCREEN_PAGE = DOCS / "getting-started" / "first-screen.md"
SCREENS_PAGE = DOCS / "guides" / "screens.md"
OBJECTS_PAGE = DOCS / "guides" / "screens-objects.md"
TAGS_PAGE = DOCS / "guides" / "screens-tags.md"
LOOK_PAGE = DOCS / "guides" / "screens-look.md"
IMPORT_PAGE = DOCS / "guides" / "screens-import.md"
TRANSLATIONS_PAGE = DOCS / "guides" / "translations.md"
DETAILS_PAGE = DOCS / "guides" / "command-details.md"
MICRO_PAGE = DOCS / "guides" / "screens-micro.md"
OLD_PROJECT_PAGE = DOCS / "guides" / "screens-old-project.md"
# The examples of these pages need the files that `prepare_screens` writes.
PAGES_ABOUT_SCREENS = [
    FIRST_SCREEN_PAGE,
    SCREENS_PAGE,
    OBJECTS_PAGE,
    TAGS_PAGE,
    LOOK_PAGE,
    IMPORT_PAGE,
    TRANSLATIONS_PAGE,
    MICRO_PAGE,
    OLD_PROJECT_PAGE,
]
EXAMPLES_PAGE = DOCS / "guides" / "examples.md"
CHEATSHEET = ROOT / "src" / "pycmore" / "cmore-cheatsheet.md"
# Each picture of these pages, and the file that the examples of the page save.
PICTURES = {
    FIRST_SCREEN_PAGE: {"first-screen.svg": "preview/101 - Pump.svg"},
    SCREENS_PAGE: {
        "conveyor.svg": "preview/101 - Conveyor.svg",
        "rows.svg": "preview/1 - Rows.svg",
        "groups.svg": "preview/2 - Groups.svg",
        "pumps.svg": "preview/7 inch/11 - Pumps 2 of 3.svg",
        "pumps-4-inch.svg": "preview/4 inch/11 - Pumps 2 of 3.svg",
        "too-wide.svg": "preview/too wide/1 - Pumps.svg",
    },
    # `run_calls` saves the pictures whose names start with "object-".
    OBJECTS_PAGE: {
        "objects.svg": "preview/1 - Mixer.svg",
        **{
            f"object-{name}.svg": f"calls/object-{name}.svg"
            for name in """button switch selector screen-button screen-list
            lamp emergency-stop text-display text-entry text shapes
            numeric-display numeric-entry up-down slider thumbwheel gauge bar""".split()
        },
        "trend.svg": "preview/1 - History.svg",
        **{
            f"object-{name}.svg": f"calls/object-{name}.svg"
            for name in """alarm-list recipe-button recipe-table-button valve valve-fault
            clock brightness volume language-button system-button qr""".split()
        },
        "stacks.svg": "preview/1 - Pump 1.svg",
        "popup.svg": "preview/101 - Pump 1.svg",
        "roles.svg": "preview/1 - Roles.svg",
    },
    LOOK_PAGE: {
        **{
            f"{name}.svg": f"{name}/1 - Mixer.svg"
            for name in """plant-light plain-buttons plant-dark classic material-light
            material-dark own-color own-font grow one-row""".split()
        },
        "frames.svg": "frames/1 - Frames.svg",
    },
    EXAMPLES_PAGE: {
        "inputs.svg": "preview/10 - Inputs 1 of 2.svg",
        "by-hand.svg": "preview/30 - By hand.svg",
        "pump-tiles.svg": "preview/7 inch/1 - Pumps.svg",
        "pump-tiles-4-inch.svg": "preview/4 inch/1 - Pumps.svg",
        "tanks.svg": "preview/1 - Tanks.svg",
        "valves.svg": "preview/1 - Valves.svg",
        "setpoints.svg": "preview/1 - Setpoints.svg",
        "batch.svg": "preview/1 - Batch.svg",
        "menu.svg": "preview/1 - Menu.svg",
        "settings.svg": "preview/90 - Settings.svg",
    },
}
# The nicknames for the pages of inputs and outputs in the examples. Spare_Relay has no bit for a
# hand button. `read_nicknames` refuses a nickname in the banks CT and XD.
INPUTS = """Start_PB Stop_PB Guard_Closed Fan_Overload Pump_Overload Mixer_Overload Level_High Level_Low
Inlet_Opened Inlet_Closed Drain_Opened Drain_Closed Air_Pressure_OK Door_Switch""".split()
OUTPUTS = "Fan Pump Mixer Heater Inlet_Valve Drain_Valve Horn Beacon_Red".split()
IO_NICKNAMES = (
    {f"X{n}": name for n, name in enumerate(INPUTS, start=1)}
    | {f"Y{n}": name for n, name in enumerate(OUTPUTS, start=1)}
    | {f"C{n}": f"{name}_Hand" for n, name in enumerate(OUTPUTS, start=101)}
    | {"Y9": "Spare_Relay", "CT1": "Part_Count", "DS1": "Batch_Size", "XD0": "Input_Word"}
)


def page_name(page: Path) -> str:
    return page.relative_to(ROOT).as_posix()


def blocks(page: Path) -> list[tuple[str, str]]:
    """Return the language and the text of each fenced block of *page*."""
    return FENCE.findall(page.read_text(encoding="utf-8"))


def transcript(text: str) -> list[tuple[str, list[str]]]:
    """Return each command of a transcript with the lines that the block shows under it."""
    steps: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if found := PROMPT.match(line):
            steps.append((line[found.end() :], []))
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


def modbus_drive() -> FakeDatabase:
    """Return the project with a Modbus TCP device that the page about tags and PLCs uses."""
    empty = {name: [] for name in ("Message", "Alarm", "AlarmEventTag", "AlarmActionAlarm")}
    return FakeDatabase(
        {
            "Device": [
                {"DeviceID": 1, "DeviceName": "<INTERNAL>", "Protocol": 0},
                {"DeviceID": 2, "DeviceName": "DRIVE", "Protocol": 211},
            ],
            "Tag": [
                _tag(10001, 2, "Drive_Speed", 3, "4", "0001"),
                _tag(10002, 2, "Drive_Fault", 0, "4", "0002", Bit=3),
                _tag(10003, 2, "Drive_Run", 0, "0", "0001"),
            ],
            **empty,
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


def write_nicknames(path: Path, page: Path | None = None) -> None:
    """Write the nickname CSV that the examples of *page* read."""
    import pyclickplc

    names = {"C10": "Pump Fault", "DS21": "Tank Level", "Y1": "Pump Run", "C3": "Valve 2 Open"}
    if page == EXAMPLES_PAGE:
        names = IO_NICKNAMES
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
    pages = {page_name(p) for p in PAGES if PROMPT.search(p.read_text(encoding="utf-8"))}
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
            Tag("Valve Open", TagDataType.DISCRETE, "C3", Device("click")),
            Tag("Pump1_Cmd", TagDataType.DISCRETE, "C150", Device("click")),
        ]
        write_screens(tmp_path / "station.eap9", tags, titles=("Main", "Pumps"))
        convert = converter(tmp_path / "converter")
        run(["pull", "plant"], system, db)
        edit_for_command_page(workspace)
    script_pages = {page_name(FIRST_SCREEN_PAGE), page_name(SCREENS_PAGE)}
    if name in script_pages:
        pytest.importorskip("pyclickplc")
        system.capture_result = picture(800, 480)
        tags = [Device("click").tag("Jog", "C1"), Device("click").tag("Speed", "DS1")]
        write_screens(tmp_path / "conveyor.eap9", tags, titles=("Conveyor",))
        tags = [Tag("First_Start", "Discrete"), Tag("First_Stop", "Discrete")]
        tags.append(Tag("First_Speed", "Signed_int_16"))
        write_screens(tmp_path / "pump.eap9", tags, titles=("Pump",))
        convert = converter(tmp_path / "converter")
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
        elif language == "text" and PROMPT.match(text):
            for command, shown in transcript(text):
                printed = run(shlex.split(command), system, db, convert)
                # pycmore prints the paths of the system that runs it.
                assert printed.replace("\\", "/").splitlines() == [
                    line.replace("\\", "/") for line in shown
                ], command
                commands += 1
        elif language == "bash" and name in script_pages:
            for command in text.splitlines():
                if command.startswith("uv run pycmore "):
                    run(shlex.split(command)[3:], system, db, convert)
                    commands += 1
    assert commands >= (4 if name in script_pages else 1)


def test_the_event_file_of_the_command_page_is_valid(tmp_path: Path) -> None:
    """The page's example of events.json must load, and `push` must accept its event."""
    system, db = FakeSystem(tmp_path / "temp"), plant()
    run(["pull", str(tmp_path / "ws")], system, db)
    text = next(t for lang, t in blocks(DOCS / "guides" / "command.md") if lang == "json")
    add_event(tmp_path / "ws" / "events.json", json.loads(text)["events"][0])
    assert "1 event added" in run(["push", str(tmp_path / "ws")], system, db)


def test_the_readme_example_writes_its_picture_and_a_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    if sys.platform != "win32":  # The writer needs Windows for the tags. The preview does not.
        monkeypatch.setattr(screens, "write_ea9", lambda *args, **options: None)
    run_python(ROOT / "README.md")
    compare_picture(DOCS / "guides" / "images" / "readme.svg", Path("preview/1 - Fill tank.svg"))
    if sys.platform != "win32":
        return
    project = screens.read_ea9("tank.eap9")
    assert [screen.title for screen in project.screens] == ["Fill tank"]
    assert set(project.tags) == {"Start", "Stop", "Valve_Open", "State", "Level", "Setpoint"}


def run_python(page: Path, *, pyrung: bool = False) -> None:
    """Run the ```python blocks of *page* that import pyrung, or those that do not.

    pyrung is not a dependency of pycmore, so most environments do not have it.
    """
    namespace: dict[str, Any] = {}
    if page in (IMPORT_PAGE, TRANSLATIONS_PAGE):  # There, `hmi` is the panel of the reader.
        with screens.Panel(screens.PANEL_7IN) as hmi, screens.Screen(1, "Main"):
            screens.text("Hello")
        namespace["hmi"] = hmi
    found = blocks(page)
    for (language, text), (_, after) in pairwise([*found, ("", "")]):
        if language == "toml" and not text.startswith("[programs]"):
            Path("pycmore.toml").write_text(text, encoding="utf-8")
        if language == "python" and ("from pyrung" in text) == pyrung:
            if page == OBJECTS_PAGE and "Panel(" not in text:
                run_calls(text, page.read_text(encoding="utf-8"))
                continue
            said = said_by(compile(text, page_name(page), "exec"), namespace)
            shown = MESSAGE.search(after)
            assert said == ([(shown[1], without_places(shown[2]))] if shown else [])


ON_A_SCREEN = """
with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Pumps", title_bar=False):
        exec(calls)
    with Screen(2, "Tanks"):
        text("Tanks")
"""
# The tags of the calls, with the value that a picture shows. The value decides the data type.
SAMPLES: dict[str, bool | int | float | str] = {
    **dict.fromkeys(("P1_Jog", "P1_Start", "P1_Stop", "P1_Reset", "P1_Reverse", "P1_Hand"), False),
    **dict.fromkeys(("P1_Run", "P1_Fault", "P1_Auto", "Light", "Heat", "Guard_Open"), True),
    **dict.fromkeys(("Fan", "EStop_OK", "V2_Open", "V3_Open", "V1_Closed", "V3_Closed"), False),
    **dict.fromkeys(("V1_Open", "V2_Closed", "V4_Open", "V4_Closed", "V5_Open"), True),
    **{"Mode": 4, "Step": 2, "Speed": 850, "My_Speed": 120, "Level": 505, "Parts": 128},
    **{"Pressure": 165, "Fan_Speed": 60, "Count": 24, "Temp": 82.5},
    **{"Recipe_Name": "Cola", "Batch_Name": "B-1024"},
}
TYPES: dict[type, str] = {
    bool: "Discrete",
    int: "Signed_int_16",
    float: "Floating_PT_32",
    str: "Ascii_String",
}


def run_calls(text: str, page: str) -> None:
    """Run *text*, the calls for one screen. Save its picture under the name that *page* has below the block.

    The picture ends 16 pixels after the last object.
    """
    tags = [
        Tag(
            name,
            "Unsigned_int_16" if name == "Count" else TYPES[type(value)],
            data_count=16 if isinstance(value, str) else 1,
        )
        for name, value in SAMPLES.items()
    ]
    names = {name: getattr(screens, name) for name in screens.__all__}
    names |= {"calls": text, "tags": tags}
    assert said_by(compile(ON_A_SCREEN, "calls", "exec"), names) == [], text
    found = re.match(r"```\n\n!\[[^\]]*\]\(images/(.+?)\)", page.partition(text)[2])
    if found is None:
        return
    values = {name: value for name, value in SAMPLES.items() if f'"{name}"' in text}
    path = names["hmi"].save_preview("calls", values=values)[0]
    objects = [obj.rect for obj in names["hmi"].screens[0].objects if obj.name != "ST_Page"]
    width = max(rect.x + rect.width for rect in objects) + 16
    height = max(rect.y + rect.height for rect in objects) + 16
    picture = path.read_text(encoding="utf-8")
    whole = 'width="800" height="480" viewBox="0 0 800 480"'
    assert picture.count(whole) == 1
    cut = f'width="{width}" height="{height}" viewBox="0 0 {width} {height}"'
    Path("calls", found[1]).write_text(picture.replace(whole, cut), encoding="utf-8")


MESSAGE = re.compile(r"(LayoutError|LayoutWarning): (.*)", re.DOTALL)


def without_places(message: str) -> str:
    """Return *message* without the name and the line number of the script."""
    return re.sub(r"[^\s(]+:\d+", "PLACE", message.strip())


def said_by(code: Any, namespace: dict[str, Any]) -> list[tuple[str, str]]:
    """Run *code*. Return the `LayoutError` that it raises, or each `LayoutWarning`."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            exec(code, namespace)
        except screens.LayoutError as error:
            return [("LayoutError", without_places(str(error)))]
    return [
        ("LayoutWarning", without_places(str(warning.message)))
        for warning in caught
        if warning.category is screens.LayoutWarning
    ]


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
    if "nicknames.csv" in page.read_text(encoding="utf-8"):
        pytest.importorskip("pyclickplc")
        write_nicknames(tmp_path / "nicknames.csv", page)
        write_nicknames(tmp_path / "line2.csv")
    monkeypatch.chdir(tmp_path)
    if page in PAGES_ABOUT_SCREENS:
        pytest.importorskip("pyclickplc")
        prepare_screens(tmp_path, monkeypatch)
    run_python(page)


def test_the_examples_of_the_cheat_sheet_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first example imports what it uses. The others leave the imports from `pycmore.screens` out."""
    pytest.importorskip("pyclickplc")
    monkeypatch.chdir(tmp_path)
    write_nicknames(tmp_path / "nicknames.csv")
    prepare_screens(tmp_path, monkeypatch)
    first, *others = [text for language, text in blocks(CHEATSHEET) if language == "python"]
    namespace: dict[str, Any] = {}
    assert said_by(compile(first, "first", "exec"), namespace) == []
    assert "RUN" in Path("preview/101 - Pump.svg").read_text(encoding="utf-8")
    assert "850" in Path("preview/101 - Pump.svg").read_text(encoding="utf-8")
    namespace |= {name: getattr(screens, name) for name in screens.__all__}
    assert len(others) == 5
    for number, text in enumerate(others, start=2):
        assert said_by(compile(text, f"example {number}", "exec"), namespace) == [], text
    if sys.platform == "win32":
        assert Path("pump.eap9").is_file() and Path("tank.mgp").is_file()


def prepare_screens(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pull the workspaces `plant` and `drive` into *folder*, for the examples about screens."""
    columns = "## System ID,Tag Name,Number of Characters\r\n## 2.0\r\n"
    rows = "C-000001,Pack_Run,\r\nSTR-000001,Recipe_Name,16\r\n"
    (folder / "line_Basic.csv").write_bytes((columns + rows).encode())
    shutil.copy(ROOT / "tests" / "fixtures" / "domore" / "line.csv", folder)
    run(["pull", "plant"], FakeSystem(folder / "temp"), plant())
    run(["pull", "drive"], FakeSystem(folder / "temp of the drive"), modbus_drive())
    (rows,) = [text for language, text in blocks(TAGS_PAGE) if language == "csv"]
    assert (folder / "drive" / "tags.csv").read_text(encoding="cp1252") == rows
    shutil.copy(FIXTURES / "fixture_language.XLS", folder / "texts.xls")
    for name in ("logo", "run", "stop", "pump"):
        # `picture_button` warns if its two pictures are the same.
        color = (0, 200, 0) if name == "run" else (0, 0, 200)
        (folder / f"{name}.png").write_bytes(png_of(PictureFile(60, 40, bytes(color) * 2400)))
    fault = Tag("PUMP1_FAULT", TagDataType.DISCRETE)
    alarm = screens.MicroAlarm("Pump fault", screens.when(fault, "==", 1))
    if sys.platform != "win32":
        # The writers need Windows for the tags. Everything else runs everywhere.
        for writer in ("write_ea9", "write_micro", "write_micro_alarms", "write_script"):
            monkeypatch.setattr(screens, writer, lambda *args, **options: None)
        for reader in ("read_ea9", "read_micro"):
            monkeypatch.setattr(
                screens, reader, lambda path: SimpleNamespace(messages={}, alarms=[alarm])
            )
        return
    # The old projects of the examples.
    screens.write_ea9(folder / "drinks.eap9", [Screen(1, "Main")])
    blank = Screen(1, "Main", panel=screens.PANEL_EA3_4IN)
    screens.write_micro(folder / "line3.mgp", [blank], messages={3: "Stopped"}, alarms=[alarm])
    # The user can have C-more Micro open during the test.
    monkeypatch.setattr(_alarm_file, "_system", lambda: FakeSystem(folder / "no C-more", pids=()))


@pytest.mark.parametrize("page", PICTURES, ids=page_name)
def test_the_pictures_are_those_of_the_examples(
    page: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("pyclickplc")
    shown = re.findall(r"\((?:\.\./guides/)?images/(.+?)\)", page.read_text(encoding="utf-8"))
    assert shown == list(PICTURES[page])
    write_nicknames(tmp_path / "nicknames.csv", page)
    monkeypatch.chdir(tmp_path)
    prepare_screens(tmp_path, monkeypatch)
    run_python(page)
    for name, saved in PICTURES[page].items():
        compare_picture(DOCS / "guides" / "images" / name, Path(saved))


def compare_picture(image: Path, saved: Path) -> None:
    """Check that *image* of the docs is the picture *saved*, or write it if the variable says so."""
    picture = saved.read_text(encoding="utf-8")
    if os.environ.get("PYCMORE_WRITE_PICTURES") == "1":
        image.parent.mkdir(exist_ok=True)
        image.write_text(picture, encoding="utf-8")
    assert image.read_text(encoding="utf-8") == picture, image.name


def test_the_functions_of_the_examples_work_in_one_panel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reader can copy several examples into one script, so their addresses must differ."""
    pytest.importorskip("pyclickplc")
    write_nicknames(tmp_path / "nicknames.csv", EXAMPLES_PAGE)
    monkeypatch.chdir(tmp_path)
    copied: dict[str, Any] = {}
    tags: list[Tag] = []
    for language, text in blocks(EXAMPLES_PAGE):
        if language == "python" and "pyclickplc" not in text:
            namespace: dict[str, Any] = {}
            exec(text, namespace)
            tags += namespace["tags"]
            copied |= namespace
    with screens.Panel(screens.PANEL_7IN, tags=tags) as hmi:
        with screens.Screen(1, "Pumps"), screens.row(grow=1):
            copied["pump"]("Pump1", "Well pump")
            copied["pump"]("Pump2", "Booster pump")
        with screens.Screen(2, "Tanks"), screens.row(grow=1):
            copied["tank"]("Tank1", "Raw water")
            copied["tank"]("Tank2", "Clean water")
        with screens.Screen(3, "Valves"), screens.row(grow=1):
            for name in copied["valves"]:
                copied["valve_tile"](name)
        with screens.Screen(4, "Setpoints"), screens.grid(3):
            for name, (unit, limits) in copied["loops"].items():
                copied["loop"](name, unit, limits)
        with screens.Screen(5, "Motors"):
            for name in copied["motors"]:
                copied["motor"](name)
    assert hmi.warnings == ()
    addresses = [tag.address for tag in tags]
    assert len(addresses) == len(set(addresses))


def read_programs_of(text: str, folder: Path) -> Mapping[str, object]:
    """Return the folders that *text* sets as the file `pycmore.toml` of *folder*."""
    (folder / "pycmore.toml").write_text(text, encoding="utf-8")
    found = read_programs("")
    assert found.problems == ()
    return found.folders


@pytest.mark.parametrize(
    ("size", "points"), [("PANEL_7IN", 30), ("PANEL_4IN", 22), ("PANEL_EA3_4IN", 22)]
)
def test_a_panel_reads_the_example_of_pycmore_toml(
    size: str, points: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`Panel` refuses a file with a wrong key, so this test fails if the page shows one."""
    monkeypatch.chdir(tmp_path)
    (example,) = [text for language, text in blocks(LOOK_PAGE) if language == "toml"]
    (programs,) = [text for language, text in blocks(DETAILS_PAGE) if language == "toml"]
    assert read_programs_of(programs, tmp_path).keys() == {"cm5", "micro"}
    Path("pycmore.toml").write_text(example, encoding="utf-8")
    code = f"""
with Panel({size}) as hmi, Screen(1, "Main"):
    numeric_display("Speed", tag="Speed")
"""
    names = dict(vars(screens))
    assert said_by(compile(code, "hmi.py", "exec"), names) == []
    assert names["hmi"].theme_file == tmp_path / "pycmore.toml"
    assert names["hmi"].screens[0].objects[-1].value.font.size == points


def test_the_check_of_the_site_finds_each_broken_link(tmp_path: Path) -> None:
    """`make docs-check` runs this check with the built site. Here the site has one page."""
    site, root = tmp_path / "site", tmp_path / "repo"
    (site / "guides" / "files").mkdir(parents=True)
    (site / "guides" / "files" / "index.html").write_text("<h2 id=tags>Tags</h2>", "utf-8")
    url = "https://pyrung.com/pycmore/guides"
    files = {
        "README.md": f"[a]({url}/files/) [b]({url}/files/#tags) [c]({url}/files/#gone)",
        "CHANGELOG.md": f"[a]({url}/gone/#tags)",
        "AGENTS.md": "[a](docs/guides/files.md#tags) [b](docs/guides/files.md#gone) [c](docs/no.md)",
        "docs/research/plan.md": "[a](../guides/files.md) [b](../guides/files.md#away)",
        "src/pycmore/_agents.py": 'f"[a]({DOCS}/guides/files/#tags) [b]({docs}/guides/files/#gone)."',
        "src/pycmore/cli.py": f'GUIDE = "{url}/files/#moved"',
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, "utf-8")
    found = [
        (line.split(" links to ")[0], line.split(": ")[-1]) for line in broken_links(root, site)
    ]
    assert found == [
        ("README.md", f"{url}/files/#gone"),
        ("CHANGELOG.md", f"{url}/gone/#tags"),
        ("AGENTS.md", "docs/guides/files.md#gone"),
        ("AGENTS.md", "docs/no.md"),
        ("docs/research/plan.md", "../guides/files.md#away"),
        ("src/pycmore/_agents.py", f"{url}/files/#gone"),
        ("src/pycmore/cli.py", f"{url}/files/#moved"),
    ]


def test_docs_pages_name_no_person_and_no_local_path() -> None:
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        assert not re.search(r"\bSam\b|[A-Z]:[\\/]Users", text), page_name(page)
