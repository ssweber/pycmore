"""Unit tests of `pycmore add-screens`, with fakes of EA-PGM and of the databases.

tests/test_cli_add_screens_live.py runs the command and the import that follows it in EA-PGM.
"""

from __future__ import annotations

import ast
import gzip
import io
import json
import re
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import EXIT_DATABASE, EXIT_OK, EXIT_REFUSED, Env, main
from pycmore.ea9 import project as ea9_project
from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._devices import ProjectDevices, plan_file, workspace_devices
from pycmore.ea9._records import ObjectRecord, format_screen, parse_screen
from pycmore.ea9._sheets import SHEETS, format_sheets
from pycmore.ea9._source import read_source
from pycmore.live._add_screens import FIXES, Check, check_tags, choice
from pycmore.live._cmore import StepTimes
from pycmore.live._jet import Guard, JetError
from pycmore.live._project import (
    CLICK_PROTOCOLS,
    DATA_TYPES,
    DeviceRow,
    Project,
    TagRow,
    _check_tags,
    insert_tag,
    tag_from_row,
    tag_problems,
)
from pycmore.live._win32 import Capture
from pycmore.tags import (
    CLICK_PROTOCOL,
    INTERNAL_DEVICE,
    Device,
    Tag,
    TagDataType,
    device_name,
    read_tags_csv,
    write_tags_csv,
)
from tests.live_fakes import FakeDatabase, FakeSystem, _tag

T = TagDataType
BASE = Path(ea9_project.__file__).with_name("base_t7cl.eap9.gz")
FAST = StepTimes(open_timeout=0.05, close_timeout=0.05, grace=0.02, poll=0.001)


@dataclass(frozen=True)
class Click:
    """The one PLC of an `.eap9` file."""

    name: str = "DEV001"
    number: int = 2
    protocol: int = CLICK_PROTOCOL
    # `write_ea9` writes these two if the `Device` has no address.
    ip: str = ""
    station: int = 1


def click_in(project: ProjectDevices, tag: Tag) -> Click:
    """Return the CLICK that `write_ea9` gives a file with *tag*, for *project* in its argument `workspace`."""
    plan = plan_file({tag.tag_name: tag}, {tag.tag_name: 1}, project)
    assert not plan.problems, plan.problems
    (plc,) = plan.plcs
    ip, station = plc.settings.get("PLCIPAddress"), plc.settings.get("StationNumber")
    return Click(plc.name, plc.device_id, plc.protocol, ip or "", station or 1)


def workspace_click(folder: Path, tag: Tag) -> Click:
    return click_in(workspace_devices(folder), tag)


def click(name: str, address: str, data_type: TagDataType = T.DISCRETE, count: int = 1) -> Tag:
    return Tag(name, data_type, address, Device("click"), data_count=count)


BIT = click('Bit "Q"', "C3")  # The project has this tag.


def device(number: int, name: str, protocol: int, ip: str = "", station: int = 1) -> dict[str, Any]:
    """Return a row of the table `Device`."""
    port = 5 if protocol == CLICK_PROTOCOL else 1
    return {
        "DeviceID": number,
        "DeviceName": name,
        "Protocol": protocol,
        "Port": port,
        "PLCIPAddress": ip,
        "StationNumber": station,
    }


def write_screens(
    path: Path,
    tags: list[Tag],
    rect: tuple[int, int, int, int] = (0, 0, 800, 480),
    titles: tuple[str, ...] = ("Pump 1", "Pump 2"),
    click: Click = Click(),  # noqa: B008
    sheets: dict[str, str] | None = None,
    others: tuple[Click, ...] = (),
) -> None:
    """Write an `.eap9` with *tags* on *click*, and a screen for each of *titles*, numbered from 1.
    *sheets* has the text of each recipe sheet. A tag with the name of one of *others* is on that one.

    The first screen has an object with the rectangle *rect*, and the others have a small one.

    The section of the database holds the rows as `FakeDatabase` reads them, so this works without
    Jet."""
    base = parse_container(gzip.decompress(BASE.read_bytes()))
    rows = [_tag(30001, 1, "SYS Run", 0)]
    for number, tag in enumerate(tags, 1):
        plc = next((each for each in others if each.name == device_name(tag)), click)
        row = insert_tag(number, 1 if tag.is_internal else plc.number, tag, 1)
        rows.append({name: param.value for name, param in row.values.items()})
    devices = [
        device(plc.number, plc.name, plc.protocol, plc.ip, plc.station)
        for plc in (Click(INTERNAL_DEVICE, 1, 0), click, *others)
    ]
    tables = {"Device": devices, "Tag": rows}
    sections = list(base.sections)
    head = sections[6]
    assert head is not None
    sections[6] = head[:48] + json.dumps(tables).encode()
    sections[SHEETS] = format_sheets(sheets or {})
    blank = parse_screen(base.screens[0])
    screens = []
    for number, title in enumerate(titles, 1):
        text = ObjectRecord("StaticText", rect if number == 1 else (0, 0, 10, 10), ())
        screens.append(replace(blank, number=number, title=title, objects=(text,)))
    path.write_bytes(
        format_container(Container(tuple(sections), tuple(format_screen(s) for s in screens)))
    )


def picture(width: int, height: int, canvas: tuple[int, int] = (1000, 700)) -> Capture:
    """Return a canvas that shows a white screen of *width* x *height*, with grey around it."""
    white, grey = bytes([255] * 4), bytes([192, 192, 192, 255])
    shown = white * width + grey * (canvas[0] - width)
    return Capture(*canvas, shown * height + grey * canvas[0] * (canvas[1] - height))


@dataclass
class Bench:
    """A workspace that was pulled from the project of the fakes, and an `.eap9` beside it."""

    folder: Path
    system: FakeSystem
    db: FakeDatabase

    @property
    def workspace(self) -> Path:
        return self.folder / "plant"

    @property
    def tags_file(self) -> Path:
        return self.workspace / "tags.csv"

    def run(self, *argv: str | Path) -> tuple[int, str]:
        out = io.StringIO()
        env = Env(system=lambda: self.system, database=self.db, out=out, step_times=FAST)
        code = main(list(map(str, argv)), env)
        return code, out.getvalue()

    def add(self, tags: list[Tag], *options: str, **source: Any) -> tuple[int, str]:
        """Run `add-screens` on a file with *tags*."""
        write_screens(self.folder / "pumps.eap9", tags, **source)
        return self.run("add-screens", self.folder / "pumps.eap9", self.workspace, *options)

    def add_json(self, tags: list[Tag], *options: str, **source: Any) -> dict[str, Any]:
        code, text = self.add(tags, "--json", *options, **source)
        result = json.loads(text)
        assert result["exit_code"] == code
        return result

    def edit(self, change: Callable[[dict[str, Tag]], None]) -> None:
        tags = read_tags_csv(self.tags_file)
        change(tags)
        write_tags_csv(self.tags_file, tags)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    system, db = FakeSystem(tmp_path / "temp"), FakeDatabase()
    system.on_ok = db.count_uses
    system.capture_result = picture(800, 480)
    result = Bench(tmp_path, system, db)
    assert result.run("pull", result.workspace)[0] == EXIT_OK
    return result


def add_odd_tag(bench: Bench) -> None:
    """Add a tag to the project that `pull` leaves out, because pycmore does not know its data type."""
    bench.db.tables["Tag"].append(_tag(10018, 2, "Odd", 99, "DS", "9"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK


def test_a_tag_that_the_project_lacks_goes_into_tags_csv_and_push_adds_it(bench: Bench) -> None:
    before = read_tags_csv(bench.tags_file)
    pump = click("Pump1_Cmd", "C150")
    internal = Tag("Page", T.UNSIGNED_INT_16)

    result = bench.add_json([BIT, pump, internal])

    assert result["counts"]["tags"] == {"add": 2, "waiting": 0, "unchanged": 1, "conflicts": 0}
    assert (result["written"], result["ready"], result["notes"]) == (True, False, [])
    assert read_tags_csv(bench.tags_file) == {**before, "Pump1_Cmd": pump, "Page": internal}
    assert bench.db.writes == [] and bench.system.posted == []

    code, text = bench.add([BIT, pump, internal])  # Not pushed yet.
    assert code == EXIT_OK
    assert "tags: 0 to add, 2 in tags.csv and not pushed, 1 unchanged" in text
    assert "Until then, do not import." in text

    assert bench.run("push", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([BIT, pump, internal])
    assert result["counts"]["tags"]["unchanged"] == 3
    assert (result["written"], result["ready"]) == (False, True)


DRINKS = "\t!Speed:S16\r\n'Cola\t100\r\n'Water\t140\r\n"


def project_sheet(bench: Bench, name: str, text: str) -> None:
    """Put a recipe sheet into the project, as C-more keeps it in its working folder."""
    (folder,) = (bench.folder / "temp").glob("CMv9 (*)")
    (folder / "Recipe").mkdir(exist_ok=True)
    (folder / "Recipe" / f"{name}.csv").write_bytes(f"\ufeff{text}".encode("utf-16-le"))


def test_a_sheet_that_the_project_lacks_or_has_can_be_imported(bench: Bench) -> None:
    project_sheet(bench, "Other", "\t!Speed:S16\r\n'Cola\t5\r\n")
    result = bench.add_json([BIT], sheets={"Drinks": DRINKS})
    assert (result["exit_code"], result["ready"]) == (EXIT_OK, True)
    assert (result["sheets"], result["sheet_conflicts"]) == (["Drinks"], [])

    project_sheet(bench, "Drinks", DRINKS)
    code, text = bench.add([BIT], sheets={"Drinks": DRINKS})
    assert code == EXIT_OK
    assert "recipe sheet: Drinks" in text


def test_a_number_that_the_project_writes_in_another_way_is_the_same(bench: Bench) -> None:
    project_sheet(bench, "Drinks", "\t!Temp:F32.1\r\n'Cola\t4.0\r\n'Water\t-0.50\r\n")
    mine = "\t!Temp:F32.1\r\n'Cola\t4\r\n'Water\t-0.5\r\n"
    assert bench.add_json([BIT], sheets={"Drinks": mine})["sheet_conflicts"] == []


def test_a_text_that_looks_like_a_number_is_a_text(bench: Bench) -> None:
    project_sheet(bench, "Drinks", "\t!Code:A\r\n'Cola\t'4.0\r\n")
    result = bench.add_json([BIT], sheets={"Drinks": "\t!Code:A\r\n'Cola\t'4\r\n"})
    (conflict,) = result["sheet_conflicts"]
    assert conflict["reason"].endswith("They differ in: Cola")


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("Drinks", DRINKS.replace("140", "141"), "They differ in: Water"),
        ("Drinks", DRINKS.replace("140", "140.5"), "They differ in: Water"),
        ("Drinks", DRINKS + "'Milk\t3\r\n", "They differ in: Milk"),
        ("Drinks", DRINKS.replace("S16", "U16"), "They differ in: the row of the tags"),
        (
            "Drinks",
            "\t!Speed:S16\r\n'Water\t140\r\n'Cola\t100\r\n",
            "They differ in: the order of the recipes",
        ),
        ("drinks", DRINKS, "the project has it as drinks, with other upper and lower case"),
    ],
)
def test_a_sheet_that_the_import_would_leave_out_is_refused(
    bench: Bench, name: str, text: str, reason: str
) -> None:
    before = bench.tags_file.read_bytes()
    project_sheet(bench, name, text)
    pump = click("Pump1_Cmd", "C150")

    result = bench.add_json([BIT, pump], sheets={"Drinks": DRINKS})
    assert (result["exit_code"], result["error"]["code"]) == (EXIT_REFUSED, "conflicts")
    (conflict,) = result["sheet_conflicts"]
    assert conflict["sheet"] == "Drinks" and conflict["reason"].endswith(reason)
    assert (result["written"], result["ready"]) == (False, False)
    assert bench.tags_file.read_bytes() == before

    code, said = bench.add([BIT, pump], "--force", sheets={"Drinks": DRINKS})
    assert code == EXIT_REFUSED
    assert (
        "An import would leave out recipe sheets of pumps.eap9, so pycmore wrote nothing." in said
    )
    assert f"{reason}." in said
    assert "C-more keeps the sheet of the project and shows no message." in said


def test_a_sheet_that_pycmore_cannot_read_is_refused(bench: Bench) -> None:
    (folder,) = (bench.folder / "temp").glob("CMv9 (*)")
    (folder / "Recipe" / "Drinks.csv").mkdir(parents=True)  # Nobody can read a folder as a file.
    result = bench.add_json([BIT], sheets={"Drinks": DRINKS})
    assert result["exit_code"] == EXIT_REFUSED
    (conflict,) = result["sheet_conflicts"]
    assert conflict["reason"].startswith("pycmore could not read ")


def test_the_text_says_when_the_import_can_start_and_what_to_tick(bench: Bench) -> None:
    content = bench.tags_file.read_bytes()
    code, text = bench.add([BIT])
    assert code == EXIT_OK
    assert "plant.cmpv has every tag of pumps.eap9, so you can import now:" in text
    assert "Tick Screen Data and Tag Name Database, and nothing else." in text
    assert "  #1 Pump 1\n  #2 Pump 2\n" in text
    assert "pycmore push" not in text
    assert bench.tags_file.read_bytes() == content


def test_a_dry_run_writes_nothing(bench: Bench) -> None:
    content = bench.tags_file.read_bytes()
    code, text = bench.add([click("Pump1_Cmd", "C150")], "--dry-run")
    assert code == EXIT_OK
    assert "+ tag Pump1_Cmd" in text and "dry run" in text
    assert bench.tags_file.read_bytes() == content


@pytest.mark.parametrize(
    ("tag", "code", "fields", "reason"),
    [
        (click('Bit "Q"', "C4"), "different", ["address"], "another address"),
        (click('Bit "Q"', "C003"), "different", ["address"], "the same address, written"),
        (click("Speed SP", "DS7", T.BCD_INT_16), "different", ["data_type"], "another data type"),
        (replace(BIT, retentive=True), "different", ["retentive"], "another retentive setting"),
        (Tag('Bit "Q"', T.DISCRETE), "different", ["device_name"], "one is an internal tag"),
        (click("Int Bit", "C200"), "different", ["device_name"], "one is an internal tag"),
        (
            Tag("Recipe Name", T.ASCII_STRING, data_count=8),
            "different",
            ["data_count"],
            "another data count",
        ),
        (click('bit "q"', "C3"), "case", [], 'the project has the name as Bit "Q"'),
        (click("SYS Run", "C5"), "system", [], "system tag"),
        (click("Bit of word", "DS9", T.SIGNED_INT_16), "different", ["address"], "another address"),
        (click("Odd", "DS9", T.SIGNED_INT_16), "left_out", [], "its DataType 99 is not one"),
    ],
)
def test_a_tag_that_c_more_would_add_again_is_refused(
    bench: Bench, tag: Tag, code: str, fields: list[str], reason: str
) -> None:
    add_odd_tag(bench)
    content = bench.tags_file.read_bytes()
    result = bench.add_json([tag, click("New", "C500")])
    assert (result["exit_code"], result["error"]["code"]) == (EXIT_REFUSED, "conflicts")
    (conflict,) = result["conflicts"]
    assert (conflict["code"], conflict["tag"]) == (code, tag.tag_name)
    assert conflict["fields"] == fields
    assert reason in conflict["reason"]
    # Nobody has tested a tag that pycmore cannot compare.
    assert conflict["second_name"] == (None if code == "left_out" else f"{tag.tag_name}(1)")
    assert bench.tags_file.read_bytes() == content


def test_one_message_lists_every_problem_and_the_choices(bench: Bench) -> None:
    code, text = bench.add(
        [click('Bit "Q"', "C4"), click("speed sp", "DS7", T.SIGNED_INT_16), click("SYS Run", "C5")],
        rect=(0, 0, 1024, 600),
    )
    assert code == EXIT_REFUSED
    for part in (
        "3 tags of pumps.eap9 would go wrong in an import and the screens do not fit",
        'Bit "Q": another address.',
        "pumps.eap9: C4 on DEV001, Discrete",
        "the project: C3 on DEV001, Discrete (2 uses, event 1)",
        'C-more would add the tag Bit "Q"(1) and use that one.',
        "speed sp: the project has the name as Speed SP.",
        "SYS Run: a system tag has this name.",
        "Keep the project's tag: in your code, set address='C3'. Then write",
        "Keep the project's tag: in your code, set tag_name='Speed SP'. Then write",
        "Keep your spelling: rename Speed SP to speed sp in C-more. Then run pycmore pull",
        "Change the project's tag: in ",
        "Keep both tags: in your code, give your tag a name that the project does not have.",
        "Your screens need 1024 x 600 pixels, but the panel of plant.cmpv has 800 x 480.",
    ):
        assert part in text


@pytest.mark.parametrize("size", [(480, 272), (800, 480), (300, 200)])
def test_screens_for_a_smaller_panel_get_a_note(bench: Bench, size: tuple[int, int]) -> None:
    code, text = bench.add([BIT], rect=(0, 0, *size))
    assert code == EXIT_OK
    said = "Your screens are for a panel of 480 x 272 pixels, but the panel of plant.cmpv has 800 x 480."
    assert (said in text) == (size == (480, 272))
    # Screens without a page can be of any size.
    assert ("a part of the panel stays empty" in text) == (size == (480, 272))


def test_the_name_of_the_added_tag_is_the_first_free_one(bench: Bench) -> None:
    bench.db.tables["Tag"].append(_tag(10020, 2, 'Bit "Q"(1)', 0, "C", "4"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([click('Bit "Q"', "C4")])
    assert result["conflicts"][0]["second_name"] == 'Bit "Q"(2)'
    # The tag itself is fine, and a note names the one that an earlier import may have added.
    code, text = bench.add([BIT])
    assert code == EXIT_OK
    assert 'The project has Bit "Q"(1).' in text


def test_an_edit_of_tags_csv_counts_as_the_tag_of_the_project(bench: Bench) -> None:
    moved = click('Bit "Q"', "C4")
    bench.edit(lambda tags: tags.update({'Bit "Q"': moved}))
    assert bench.add_json([moved])["waiting"] == ['Bit "Q"']
    # The next push would take the tag away from the address of these screens.
    (conflict,) = bench.add_json([BIT])["conflicts"]
    assert (conflict["project"]["address"], conflict["workspace"]["address"]) == ("C3", "C4")
    assert "tags.csv, not pushed: C4 on DEV001" in bench.add([BIT])[1]


def test_a_tag_that_only_tags_csv_lacks_is_not_added_again(bench: Bench) -> None:
    def remove(tags: dict[str, Tag]) -> None:
        del tags['Bit "Q"']

    bench.edit(remove)
    result = bench.add_json([BIT])
    assert (result["ready"], result["written"]) == (True, False)


def test_a_note_names_another_tag_at_the_same_address(bench: Bench) -> None:
    code, text = bench.add([click("Pump1_Cmd", "C003")])
    assert code == EXIT_OK
    assert 'C003, the address of Pump1_Cmd, is also the address of Bit "Q".' in text


def test_a_click_with_another_name_gets_the_tags(bench: Bench) -> None:
    bench.db.tables["Device"][1]["DeviceName"] = "Mixer"
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([BIT, click("Pump1_Cmd", "C150")])
    assert result["counts"]["tags"]["unchanged"] == 1
    assert device_name(read_tags_csv(bench.tags_file)["Pump1_Cmd"]) == "Mixer"
    (note,) = result["notes"]
    assert "The project has no device DEV001, so the import adds a CLICK with that name." in note


def add_click(bench: Bench, name: str, number: int) -> None:
    bench.db.tables["Device"].append({"DeviceID": number, "DeviceName": name, "Protocol": 113})


@pytest.mark.parametrize("protocol", [113, 107])
def test_a_file_with_the_click_of_the_workspace_has_no_conflict(
    bench: Bench, protocol: int
) -> None:
    add_click(bench, "Mixer", 3)
    bench.db.tables["Device"][-1]["Protocol"] = protocol
    bench.db.tables["Tag"].append(_tag(10020, 3, "Device bit", 0, "C", "310"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    tag = replace(click("Device bit", "C310"), device=Device(protocol, "Mixer"))
    mixer = workspace_click(bench.workspace, tag)
    assert mixer == Click("Mixer", 3, protocol)
    result = bench.add_json([tag], click=mixer)
    assert result["ready"], result
    assert result["counts"]["tags"]["unchanged"] == 1
    assert result["notes"] == []
    # A missing tag goes to that CLICK. A push cannot add one on the serial port.
    new = replace(tag, tag_name="Pump1_Cmd", address="C150")
    result = bench.add_json([tag, new], click=mixer)
    if protocol == 113:
        assert read_tags_csv(bench.tags_file)["Pump1_Cmd"] == new
        return
    (conflict,) = result["conflicts"]
    assert conflict["code"] == "device"
    assert "pycmore push adds no tags on the serial port" in conflict["reason"]
    assert conflict["choices"] == [
        "Add the tag of your file in the Tag Name Database of C-more, with the device Mixer. Then "
        f"run pycmore pull {bench.workspace}."
    ]


@pytest.fixture
def mixer(bench: Bench) -> Tag:
    """Add a second CLICK, `Mixer`, to the project of *bench*. Return its tag."""
    add_click(bench, "Mixer", 3)
    bench.db.tables["Tag"].append(_tag(10020, 3, "Device bit", 0, "C", "310"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    return Tag("Device bit", T.DISCRETE, "C310", Device("click", "Mixer"))


def test_a_file_with_the_tags_of_two_clicks(bench: Bench, mixer: Tag) -> None:
    others = (Click("Mixer", 3),)
    new = [NEW, replace(mixer, tag_name="Mixer New", address="C311")]
    result = bench.add_json([BIT, mixer, *new], others=others)
    assert result["counts"]["tags"] == {"add": 2, "waiting": 0, "unchanged": 2, "conflicts": 0}
    assert (result["written"], result["notes"]) == (True, [])
    written = read_tags_csv(bench.tags_file)
    assert [written[tag.tag_name] for tag in new] == new
    assert bench.run("push", bench.workspace)[0] == EXIT_OK
    assert bench.add_json([BIT, mixer, *new], others=others)["ready"]
    # A tag of one CLICK that the project has on the other one.
    moved = replace(BIT, device=mixer.device)
    (conflict,) = bench.add_json([moved, NEW], others=others)["conflicts"]
    assert (conflict["code"], conflict["fields"]) == ("different", ["device_name"])
    assert conflict["reason"] == "another device"


def test_a_file_with_other_numbers_for_two_clicks_is_refused(bench: Bench, mixer: Tag) -> None:
    before = bench.tags_file.read_bytes()
    # `write_ea9` gives the numbers 2 and 215 without a workspace.
    result = bench.add_json([BIT, NEW, mixer], others=(Click("Mixer", 215),))
    assert (result["exit_code"], result["written"]) == (EXIT_REFUSED, False)
    (conflict,) = result["conflicts"]
    assert (conflict["code"], conflict["tag"]) == ("device", "Device bit")
    assert conflict["reason"] == (
        "the CLICK Mixer has the number 215 in the file and 3 in the project. C-more finds the tags by this number"
    )
    assert conflict["choices"] == [
        f"Use the CLICK Mixer of the project. Pass workspace={str(bench.workspace)!r} to write_ea9 and write the "
        ".eap9 file again."
    ]
    # Each CLICK has the number of the other one, so each button would run the wrong machine.
    result = bench.add_json([BIT, mixer], click=Click(number=3), others=(Click("Mixer", 2),))
    assert [each["code"] for each in result["conflicts"]] == ["device", "device"]
    # The project lacks one, although it has a CLICK with that number.
    oven = replace(NEW, device=Device("click", "OVEN"))
    (conflict,) = bench.add_json([BIT, oven], others=(Click("OVEN", 3),))["conflicts"]
    assert conflict["reason"] == "the project has no CLICK OVEN. It has the CLICKs DEV001 and Mixer"
    assert [text.partition(" in ")[0] for text in conflict["choices"]] == [
        "Add the CLICK", "Use a CLICK of the project:"
    ]  # fmt: skip
    assert bench.tags_file.read_bytes() == before


@pytest.mark.parametrize("others", [(), (Click("Mixer", 3),)], ids=["one", "several"])
def test_the_spelling_of_the_project_is_the_first_advice(
    bench: Bench, mixer: Tag, others: tuple[Click, ...]
) -> None:
    tag, plc = replace(BIT, device=Device("click", "Dev001")), Click("Dev001", 90)
    result = bench.add_json([tag, *([mixer] if others else [])], click=plc, others=others)
    (conflict,) = result["conflicts"]
    assert (
        conflict["reason"] == "your file has the CLICK as Dev001, and the project has it as DEV001"
    )
    (choice,) = conflict["choices"]
    assert 'put the tag on the CLICK DEV001 (device=Device("click", "DEV001")). Pass' in choice


@pytest.mark.parametrize("name", ['Bit "Q"', "New"])
@pytest.mark.parametrize("second", ["DEV001", "LINE2"])
def test_the_name_in_the_file_must_be_that_of_the_click(
    bench: Bench, name: str, second: str
) -> None:
    """The file has DEV001 as 2, and 2 is PRESS in the project. The project has the first of the two tags."""
    bench.db.tables["Device"][1]["DeviceName"] = "PRESS"
    add_click(bench, second, 3)
    bench.db.tables["Tag"].append(_tag(10020, 3, "Own", 0, "C", "310"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    before = bench.tags_file.read_bytes()
    result = bench.add_json([click(name, "C3")])
    assert (result["exit_code"], result["ready"], result["written"]) == (EXIT_REFUSED, False, False)
    (conflict,) = result["conflicts"]
    if second == "DEV001":
        assert conflict["reason"] == (
            "the CLICK DEV001 has the number 2 in the file and 3 in the project. C-more finds the tags by this "
            "number, and PRESS has the number 2"
        )
        own, workspace = conflict["choices"]
        assert 'put the tag on the CLICK PRESS (device=Device("click", "PRESS")). Pass' in own
        assert workspace.startswith("Use the CLICK DEV001 of the project. Pass workspace=")
    else:
        assert (
            conflict["reason"]
            == "the project has no CLICK DEV001. It has the CLICKs PRESS and LINE2"
        )
        assert '(device=Device("click", "PRESS")) or the CLICK LINE2' in conflict["choices"][1]
    assert f"Pass workspace={str(bench.workspace)!r} to write_ea9" in conflict["choices"][-1]
    assert bench.tags_file.read_bytes() == before


def at_two_addresses(bench: Bench, protocol: int) -> None:
    """Give the project the CLICKs DEV001 and LINE2, each with an address."""
    serial = protocol == 107
    bench.db.tables["Device"] = [
        device(1, INTERNAL_DEVICE, 0),
        device(2, "DEV001", protocol, "" if serial else "192.0.2.10", 3 if serial else 1),
        device(3, "LINE2", protocol, "" if serial else "192.0.2.20", 4 if serial else 1),
    ]
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK


@pytest.mark.parametrize("several", [False, True])
def test_another_address_than_in_the_project_is_another_machine(
    bench: Bench, several: bool
) -> None:
    at_two_addresses(bench, 113)
    before = bench.tags_file.read_bytes()
    line2 = Tag("Line2 New", T.DISCRETE, "C9", Device("click", "LINE2"))
    result = bench.add_json(
        [BIT, *([line2] if several else [])],
        click=Click(ip="192.0.2.20"),
        others=(Click("LINE2", 3),) if several else (),
    )
    assert (result["exit_code"], result["written"]) == (EXIT_REFUSED, False)
    (conflict,) = result["conflicts"]
    assert (conflict["code"], conflict["tag"], conflict["second_name"]) == (
        "device",
        BIT.tag_name,
        None,
    )
    assert conflict["reason"] == (
        "the CLICK DEV001 has the IP address 192.0.2.20 in the file, and the CLICK DEV001 of the project has "
        "192.0.2.10. An import keeps the IP address of the project, so your screens would run that machine. The "
        "CLICK LINE2 of the project has 192.0.2.20"
    )
    again = "write the .eap9 file again."
    pull = f"first run pycmore pull {bench.workspace}."
    # With this address on DEV001 in C-more, the old buttons would run LINE2. So this is no choice.
    assert conflict["choices"] == [
        'Use a CLICK of the project: in your code, put the tag on the CLICK DEV001 (device=Device("click", '
        '"DEV001")) or the CLICK LINE2 (device=Device("click", "LINE2")). Pass '
        f"workspace={str(bench.workspace)!r} to write_ea9 and {again} If you changed an address in C-more after "
        f"the last pull, {pull}",
        'Correct the address in your code: in the Device of the tag, set ip="192.0.2.10". If you pass workspace to '
        f"write_ea9, {pull} Then {again}",
    ]
    assert bench.tags_file.read_bytes() == before
    # No other CLICK has this address.
    (conflict,) = bench.add_json([BIT], click=Click(ip="192.0.2.30"))["conflicts"]
    assert "the CLICK DEV001 (" in conflict["choices"][0] and "LINE2" not in conflict["choices"][0]
    assert conflict["choices"][2:] == [
        "Correct the address in C-more: give the CLICK DEV001 the IP address 192.0.2.30. Then run pycmore pull "
        f"{bench.workspace}."
    ]


def test_a_note_says_that_the_project_has_no_address(bench: Bench) -> None:
    at_two_addresses(bench, 113)
    bench.db.tables["Device"][1]["PLCIPAddress"] = ""
    start = "The project has no address for DEV001, and your file has "
    result = bench.add_json([BIT], click=Click(ip="192.0.2.30"))
    assert result["ready"]
    (note,) = result["notes"]
    assert note.startswith(start) and note.endswith("Set it in C-more.")
    # The user can mean the other CLICK.
    result = bench.add_json([BIT], click=Click(ip="192.0.2.20"))
    assert result["ready"]
    (note,) = result["notes"]
    assert note.startswith(start) and note.endswith(
        'The CLICK LINE2 of the project has 192.0.2.20. If you mean that one, make your tags with Device("click", '
        '"LINE2").'
    )


@pytest.mark.parametrize("ip", ["", "192.0.2.10"])
def test_the_same_address_or_none_is_fine(bench: Bench, ip: str) -> None:
    """If nobody typed an address, `write_ea9` leaves it empty."""
    at_two_addresses(bench, 113)
    assert bench.add_json([BIT], click=Click(ip=ip))["ready"]


def test_the_station_of_a_serial_click_counts_too(bench: Bench) -> None:
    """The file has the station 1 if nobody typed one, so pycmore cannot compare it."""
    at_two_addresses(bench, 107)
    tag = replace(BIT, device=Device("click serial"))
    for station in (1, 3):
        result = bench.add_json([tag], click=Click(protocol=107, station=station))
        assert result["ready"]
        note = (
            "The CLICK DEV001 has the station 3 in the project, and C-more keeps it. Your file has the station 1, "
            "also if you typed none."
        )
        assert result["notes"] == ([note] if station == 1 else [])
    (conflict,) = bench.add_json([tag], click=Click(protocol=107, station=4))["conflicts"]
    assert conflict["reason"].endswith("The CLICK LINE2 of the project has 4")
    assert len(conflict["choices"]) == 2
    assert conflict["reason"].startswith(
        "the CLICK DEV001 has the station 4 in the file, and the CLICK "
    )
    assert "in the Device of the tag, set station=3. If you pass" in conflict["choices"][1]


@pytest.mark.skipif(sys.platform != "win32", reason="write_ea9 needs Jet for tags")
def test_the_file_has_an_address_only_if_the_user_typed_one(tmp_path: Path) -> None:
    from pycmore.ea9.objects import Screen

    path = tmp_path / "pumps.eap9"
    for plc in (
        Device("click"),
        Device("click", ip="192.0.2.20"),
        Device("click serial", station=4),
    ):
        ea9_project.write_ea9(path, [Screen(7, "Pumps")], [plc.tag("Run", "C1")])
        assert read_source(path).devices["DEV001"].device() == plc


def test_ethernet_and_the_serial_port_are_two_devices(bench: Bench) -> None:
    """The CLICK of the file and that of the project have the same number."""
    bench.db.tables["Device"][1]["Protocol"] = 107
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([BIT])["conflicts"]
    assert conflict["reason"].startswith(
        "the CLICK DEV001 is on Ethernet in the file and on the serial port in the "
    )
    assert 'set device=Device("click serial", "DEV001"). Pass' in conflict["choices"][0]
    bench.db.tables["Device"][1]["DeviceName"] = "Mixer"
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([NEW])["conflicts"]
    assert conflict["reason"] == "the project has the CLICK Mixer with another protocol"
    assert '(device=Device("click serial", "Mixer")). Pass' in conflict["choices"][0]


def test_the_click_that_an_import_left_behind_counts_as_a_second_one(bench: Bench) -> None:
    """The user can have added it too, so pycmore does not guess."""
    bench.db.tables["Device"][1]["DeviceName"] = "Mixer"
    add_click(bench, "DEV001", 3)
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([BIT, click("Pump1_Cmd", "C150")])
    assert (result["written"], result["ready"], result["notes"]) == (False, False, [])
    assert len(result["conflicts"]) == 2
    for conflict in result["conflicts"]:
        assert conflict["reason"].endswith("and Mixer has the number 2")
        assert len(conflict["choices"]) == 2


def test_a_tag_on_a_click_with_another_device_id_is_refused(bench: Bench) -> None:
    add_click(bench, "PLC9", 3)
    bench.db.tables["Tag"].append(_tag(10020, 3, "Device bit", 0, "C", "310"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([click("Device bit", "C310")])["conflicts"]
    assert (conflict["code"], conflict["fields"]) == ("different", ["device_name"])
    assert conflict["reason"] == "another device. An import can use only the tags of DEV001"
    assert conflict["second_name"] == "Device bit(1)"
    assert conflict["choices"][0].startswith(
        'Keep the project\'s tag: in your code, set device=Device("click", "PLC9"). Pass '
    )


@pytest.mark.parametrize(
    ("devices", "reason"),
    [
        ({}, "has no CLICK device"),
        ({2: "Mixer", 3: "Tank"}, "has the CLICKs Mixer and Tank"),
        ({3: "Mixer"}, "has the CLICK Mixer"),
    ],
)
def test_a_tag_without_a_clear_device_is_refused(
    bench: Bench, devices: dict[int, str], reason: str
) -> None:
    tables = bench.db.tables
    tables["Device"] = tables["Device"][:1]
    for number, name in devices.items():
        add_click(bench, name, number)
    tables["Tag"] = [row for row in tables["Tag"] if row["DeviceID"] == 1]
    tables["Tag"] += [_tag(10020 + n, n, f"On {n}", 0, "C", "7") for n in devices]
    for name in ("Alarm", "AlarmEventTag", "AlarmActionAlarm"):
        tables[name] = []
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([click("Pump1_Cmd", "C150")])["conflicts"]
    assert conflict["code"] == "device"
    assert reason in conflict["reason"]
    assert conflict["second_name"] is None


def test_a_project_that_changed_since_the_pull_is_refused(bench: Bench) -> None:
    content = bench.tags_file.read_bytes()
    bench.db.tables["Tag"][1]["Address"] = "4"
    result = bench.add_json([click("Pump1_Cmd", "C150")])
    assert result["error"]["code"] == "changed_since_pull"
    assert bench.tags_file.read_bytes() == content


def test_screens_that_are_larger_than_the_panel_need_force(bench: Bench) -> None:
    bench.system.capture_result = picture(480, 272)
    rect = (0, 0, 481, 272)
    result = bench.add_json([BIT], rect=rect)
    assert (result["exit_code"], result["error"]["code"]) == (EXIT_REFUSED, "panel")
    assert result["area"] == {"width": 481, "height": 272}
    assert result["panel"] == {"width": 480, "height": 272}
    code, text = bench.add([BIT], "--force", rect=rect)
    assert code == EXIT_OK
    assert "Your screens need 481 x 272 pixels" in text
    # A larger panel is fine.
    bench.system.capture_result = picture(800, 480)
    assert "pixels" not in bench.add([BIT], rect=rect)[1]


@pytest.mark.parametrize("shown", [None, picture(700, 420), picture(1000, 600)])
def test_an_unknown_panel_size_is_said_and_not_refused(bench: Bench, shown: Capture | None) -> None:
    bench.system.capture_result = shown
    code, text = bench.add([BIT])
    assert code == EXIT_OK
    assert "could not tell the size of the project's panel. Your screens need 800 x 480" in text


def test_force_does_not_skip_the_check_of_the_tags(bench: Bench) -> None:
    assert bench.add_json([click('Bit "Q"', "C4")], "--force")["exit_code"] == EXIT_REFUSED


def test_the_workspace_is_the_current_folder_by_default(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_screens(bench.folder / "pumps.eap9", [BIT])
    monkeypatch.chdir(bench.workspace)
    assert bench.run("add-screens", "../pumps.eap9")[0] == EXIT_OK


def test_a_file_that_is_no_eap9_is_refused(bench: Bench) -> None:
    path = bench.folder / "pumps.eap9"
    for content in (None, b"", b"PK\x03\x04" + bytes(200)):
        if content is not None:
            path.write_bytes(content)
        code, text = bench.run("add-screens", path, bench.workspace, "--json")
        assert (code, json.loads(text)["error"]["code"]) == (EXIT_REFUSED, "source")


def test_a_tag_database_that_cannot_be_read_ends_with_5(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_screens(bench.folder / "pumps.eap9", [BIT])

    def fail(self: FakeDatabase, path: Path) -> FakeDatabase:
        raise JetError("no Jet")

    monkeypatch.setattr(FakeDatabase, "__call__", fail)
    code, _ = bench.run("add-screens", bench.folder / "pumps.eap9", bench.workspace)
    assert code == EXIT_DATABASE


@pytest.mark.skipif(sys.platform != "win32", reason="write_ea9 needs Jet for tags")
def test_read_source_reads_what_write_ea9_wrote(tmp_path: Path) -> None:
    from pycmore.ea9.objects import Screen

    path = tmp_path / "pumps.eap9"
    tags = [BIT, *(Tag(f"Internal {t}", t, data_count=2) for t in DATA_TYPES)]
    ea9_project.write_ea9(path, [Screen(7, "Pumps")], tags)
    source = read_source(path)
    assert source.tags == {tag.tag_name: tag for tag in tags}
    assert [(s.number, s.title, s.right, s.bottom) for s in source.screens] == [(7, "Pumps", 0, 0)]


@pytest.mark.parametrize("click_id", [None, 3])
def test_a_tag_on_a_plc_of_another_protocol_is_refused(bench: Bench, click_id: int | None) -> None:
    bench.db.tables["Device"][1].update(DeviceName="KOYO", Protocol=5)
    if click_id:
        add_click(bench, "DEV001", click_id)
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([BIT])
    assert result["error"]["code"] == "conflicts"
    (conflict,) = result["conflicts"]
    assert conflict["fields"] == ["device_name"]
    assert conflict["second_name"] is None
    (text,) = conflict["choices"]
    # With another name, the tag can go to the CLICK of the project.
    start = "Keep both tags: in" if click_id else "An import cannot use the tags of another PLC."
    assert text.startswith(start)
    assert "Nobody has tested what C-more does" in bench.add([BIT])[1]


def test_an_array_is_refused_because_nobody_has_tested_one(bench: Bench) -> None:
    array = replace(BIT, array_end=3)
    code, text = bench.add([array])
    assert code == EXIT_REFUSED
    assert "the tag is an array" in text and "C3 on DEV001, Discrete, array 0 to 3" in text
    assert "Nobody has tested what C-more does" in text and "would add" not in text
    row = next(r for r in bench.db.tables["Tag"] if r["TagName"] == 'Bit "Q"')
    row["ArrayEnd"] = 3
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    for tag in (BIT, array):
        assert bench.add_json([tag])["conflicts"][0]["code"] == "array"


@pytest.mark.parametrize(
    ("tag", "code"),
    [
        (click("sys run", "C5"), "system"),
        (click("ODD", "DS9", T.SIGNED_INT_16), "left_out"),
    ],
)
def test_a_name_that_nobody_can_rename_gets_only_the_choice_in_the_code(
    bench: Bench, tag: Tag, code: str
) -> None:
    add_odd_tag(bench)
    (conflict,) = bench.add_json([tag])["conflicts"]
    assert (conflict["code"], conflict["second_name"]) == (code, None)
    (text,) = conflict["choices"]
    assert text.startswith("Keep both tags: in your code, give your tag a name")


def test_a_project_with_two_spellings_of_the_name_is_refused(bench: Bench) -> None:
    bench.db.tables["Tag"].append(_tag(10020, 2, 'BIT "Q"', 0, "C", "9"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([BIT])["conflicts"]
    assert (conflict["code"], conflict["second_name"]) == ("case", None)
    assert conflict["reason"] == 'the project has this tag and also BIT "Q"'


def test_a_note_says_that_the_tags_go_to_a_click_without_tags(bench: Bench) -> None:
    bench.db.tables["Device"][1].update(DeviceName="Line", DeviceID=3)
    for row in bench.db.tables["Tag"]:
        row["DeviceID"] = 3 if row["DeviceID"] == 2 else row["DeviceID"]
    add_click(bench, "DEV001", 2)
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([click("New", "C500")])
    assert result["written"]
    (note,) = result["notes"]
    assert note.startswith("The added tags are on DEV001, which has no other tags.")
    assert "cannot use the tags of Line" in note


@pytest.mark.parametrize("canvas", [(1000, 480), (800, 700)])
def test_a_screen_that_ends_at_the_edge_of_the_view_is_not_measured(
    bench: Bench, canvas: tuple[int, int]
) -> None:
    bench.system.capture_result = picture(800, 480, canvas)
    result = bench.add_json([BIT], rect=(0, 0, 800, 1280))
    assert (result["exit_code"], result["panel"]) == (EXIT_OK, None)
    text = bench.add([BIT])[1]
    assert "so you can import after you have checked the panel:" in text


def test_screens_without_objects_need_no_size(bench: Bench) -> None:
    bench.system.capture_result = None
    code, text = bench.add([BIT], rect=(0, 0, 0, 0), titles=("Empty",))
    assert code == EXIT_OK
    assert "pixels" not in text and "you can import now:" in text


def test_a_write_that_fails_leaves_tags_csv_as_it_was(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.edit(lambda tags: tags.update(Mine=click("Mine", "C77")))
    content = bench.tags_file.read_bytes()
    write_screens(bench.folder / "pumps.eap9", [click("New", "C500")])
    write = Path.write_bytes

    def fail(self: Path, data: bytes) -> int:
        write(self, data[:60])
        raise OSError(28, "No space left on device")

    # The command also writes a temporary database, before it writes to the workspace.
    def fail_in_the_workspace(self: Path, data: bytes) -> int:
        return (fail if bench.workspace in self.parents else write)(self, data)

    monkeypatch.setattr(Path, "write_bytes", fail_in_the_workspace)
    code, text = bench.run("add-screens", bench.folder / "pumps.eap9", bench.workspace)
    assert code == EXIT_REFUSED
    assert "and the file is as it was: No space left on device." in text
    assert bench.tags_file.read_bytes() == content


@pytest.mark.parametrize("late", [False, True])
def test_an_edit_that_is_saved_during_the_command_is_kept(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, late: bool
) -> None:
    def save() -> None:
        bench.edit(lambda tags: tags.update(Mine=click("Mine", "C77")))

    if late:
        copy = shutil.copyfile

        def copy_and_save(source: Path, target: Path) -> Any:
            copy(source, target)
            save()

        monkeypatch.setattr("pycmore.live._workspace.shutil.copyfile", copy_and_save)
    else:
        shown = picture(800, 480)
        monkeypatch.setattr(bench.system, "capture", lambda _: (save(), shown)[1])
    result = bench.add_json([click("New", "C500")])
    assert (result["exit_code"], result["error"]["code"]) == (EXIT_REFUSED, "file_changed")
    tags = read_tags_csv(bench.tags_file)
    assert "Mine" in tags and "New" not in tags


NEW = click("New", "C500")
MOVED = click('Bit "Q"', "C4")
SETTING = re.compile(r"""(\w+)=('[^']*'|"[^"]*"|\d+|True|False)""")
DEVICE = re.compile(r"device=(?:Device(\(.*?\))|None)")
FOLDER = Path("plant")


@dataclass(frozen=True)
class Code:
    """What a user has in Python: one tag, and whether `write_ea9` gets the workspace."""

    tag: Tag
    workspace: bool = False
    #: A tag on another CLICK of the project, which the file has too. The project has the same tag.
    other: Tag | None = None

    @property
    def tags(self) -> dict[str, Tag]:
        return {tag.tag_name: tag for tag in (self.other, self.tag) if tag}


def stored(tag: Tag) -> Tag:
    """Return *tag* as tags.csv and the project have it: without the address of its `Device`."""
    plc = tag.device
    return replace(tag, device=Device(plc.kind, plc.name)) if plc else tag


@dataclass(frozen=True)
class World:
    """The project that is open in C-more, and tags.csv. A user changes them in memory.

    `edits` holds the tags of tags.csv, and `pulled` those that it had after the last pull or push. `workspace` has
    the devices at the last pull. `add-screens` does not refuse if only an address changed since then.
    """

    devices: dict[str, DeviceRow]
    rows: dict[str, TagRow]
    edits: dict[str, Tag]
    pulled: dict[str, Tag]
    workspace: dict[str, DeviceRow]

    @property
    def tags(self) -> dict[str, Tag]:
        """The tags that `pull` writes to tags.csv."""
        return {n: r.tag for n, r in self.rows.items() if r.tag is not None and not r.system}

    @property
    def project(self) -> Project:
        left_out = {name: row.reason for name, row in self.rows.items() if row.tag is None}
        return Project(
            devices=self.devices,
            tag_rows=self.rows,
            tags=self.tags,
            messages={},
            events={},
            event_rows={},
            disabled_events=[],
            skipped={"tags": left_out, "messages": {}, "events": {}},
            hashes={},
            max_tag_id=0,
            event_ids=(),
            action_ids=(),
            unmatched_rows=(),
            guards=[],
            uses=Guard("", ""),
        )

    def pull(self, text: str) -> World:
        """Run the `pull` that *text* names. It refuses to replace an edit without `--force`."""
        assert f"run pycmore pull {FOLDER}" in text
        assert self.edits == self.pulled or "--force" in text, text
        return replace(self, edits=self.tags, pulled=self.tags, workspace=self.devices)

    def push(self) -> World | None:
        """Return the project after a push, or None if `push` refuses."""
        changed = {name: tag for name, tag in self.edits.items() if self.tags.get(name) != tag}
        problems: list[str] = []
        _check_tags(self.project, changed, problems)
        if problems:
            return None
        pushed = replace(self, pulled=self.edits)
        for tag in changed.values():
            pushed = pushed.with_tag(tag)
        return pushed

    def with_tag(self, tag: Tag) -> World:
        """Give the project *tag*. It replaces the tag with that name."""
        old = self.rows.get(tag.tag_name, TagRow(0, 0, tag, False))
        return replace(self, rows=self.rows | {tag.tag_name: replace(old, tag=stored(tag))})

    def with_edit(self, tag: Tag) -> World:
        return replace(self, edits=self.edits | {tag.tag_name: stored(tag)})

    def rename_tag(self, old: str, new: str) -> World:
        assert new not in self.rows
        rows = dict(self.rows)
        row = rows.pop(old)
        assert row.tag is not None and not row.system
        return replace(self, rows=rows | {new: replace(row, tag=replace(row.tag, tag_name=new))})

    def rename_device(self, old: str, new: str) -> World:
        devices = dict(self.devices)
        devices[new] = replace(devices.pop(old), name=new)
        rows = {
            name: replace(row, tag=replace(row.tag, device=replace(row.tag.device, name=new)))
            if row.tag is not None and row.tag.device and row.tag.device.name == old
            else row
            for name, row in self.rows.items()
        }
        return replace(self, devices=devices, rows=rows)


def compare(world: World, code: Code) -> Check:
    """Do what `write_ea9` and `add-screens` do with the tag of *code*."""
    project = ProjectDevices("The project", False, world.workspace)
    uses = dict.fromkeys(code.tags, 1)
    plan = plan_file(code.tags, uses, project if code.workspace else None)
    problems = [*plan.problems, *tag_problems(code.tag, plan.devices, CLICK_PROTOCOLS)]
    assert not problems, (code, problems)  # `write_ea9` refuses these.
    return check_tags(code.tags, plan.devices, world.project, world.edits.values())


def follow_in_code(fix: str, text: str, code: Code) -> list[Code]:
    """Change *code* as *text* says. Return one result for each CLICK that the text offers."""
    assert "n your code" in text or fix == "pass_workspace"
    assert "rite the .eap9 file again." in text
    tag, new = code.tag, code.tag
    if "use an internal tag" in text:
        new = replace(tag, device=None, address="")
    if "use a tag that is not an array" in text:
        new = replace(new, array_start=0, array_end=0)
    if "a name that the project does not have" in text:
        new = replace(new, tag_name=f"{tag.tag_name}_2")
    if "make the tag with the Device of that CLICK" in text:
        new = replace(new, device=Device("click", "Added"))
    if found := re.search(r'in the Device of the tag, set (?:ip="(.+?)"|station=(\d+))\.', text):
        assert tag.device is not None
        ip, station = found.groups()
        plc = replace(tag.device, ip=ip) if ip else replace(tag.device, station=int(station))
        return [replace(code, tag=replace(tag, device=plc))]
    # A text that offers CLICKs has the settings of each in brackets.
    offers = re.findall(r"\((device=Device\(.*?\))\)", text) or [text.partition(" Pass ")[0]]
    result = []
    for offer in offers:
        values = {name: ast.literal_eval(value) for name, value in SETTING.findall(offer)}
        if found := DEVICE.search(offer):
            values["device"] = Device(*ast.literal_eval(found[1])) if found[1] else None
        after = Code(
            replace(new, **values),
            code.workspace or f"Pass workspace={str(FOLDER)!r} to write_ea9" in text,
            code.other,
        )
        changed = {
            field.name
            for field in fields(Tag)
            if getattr(after.tag, field.name) != getattr(tag, field.name)
        }
        # After a pull, the same code writes another file.
        assert after != code or "after the last pull, first run pycmore pull" in text, text
        assert changed <= {*FIXES[fix].copies, *FIXES[fix].chooses}, (text, code)
        result.append(after)
    return result


def addresses(devices: dict[str, DeviceRow]) -> list[tuple[str | int | None, int | None]]:
    """Return the address of each of *devices*. `DeviceRow` neither compares nor shows it."""
    return [row.address for row in devices.values()]


def follow(fix: str, text: str, world: World, code: Code) -> list[tuple[World, Code]]:
    """Do what *text*, a choice of `add-screens`, says and nothing more.

    Return the project and the code after it, one pair for each CLICK that the text offers."""
    tag = code.tag
    named = re.search(", with the device ([^,.]+)", text)
    in_project = (
        replace(tag, device=replace(tag.device, name=named[1])) if named and tag.device else tag
    )
    tags_csv = FOLDER / "tags.csv"
    if text.startswith("Add the CLICK in C-more. "):
        devices = world.devices | {"Added": DeviceRow(9, "Added", 113)}
        world = replace(world, devices=devices).pull(text)
    old = addresses(world.workspace) != addresses(world.devices)
    if (old and "If you changed an address in C-more after the last pull, first run " in text) or (
        code.workspace and "If you pass workspace to write_ea9, first run " in text
    ):
        world = world.pull(text)
    if FIXES[fix].copies or FIXES[fix].chooses or fix == "pass_workspace":
        return [(world, after) for after in follow_in_code(fix, text, code)]
    if text.startswith(f"Keep the project's tag: in {tags_csv}, give the tag the values that it"):
        after = world.with_edit(world.tags[tag.tag_name])
    elif f": in {tags_csv}, give the tag the values of your file" in text:
        assert f"run pycmore push {FOLDER}. If push refuses, change the tag in C-more and" in text
        world = world.with_edit(in_project)
        after = world.push() or world.with_tag(in_project).pull(text)
    elif ": in C-more, give the tag the values of your file" in text:
        after = world.with_tag(in_project).pull(text)
    elif text.startswith("Add the tag of your file in the Tag Name Database of C-more"):
        assert tag.tag_name not in world.rows
        after = world.with_tag(in_project).pull(text)
    elif found := re.match(
        r"Correct the address in C-more: give the CLICK (.+) the (IP address|station) ([\d.]+)\. ",
        text,
    ):
        row = world.devices[found[1]]
        ip, station = (found[3], 1) if found[2] == "IP address" else ("", int(found[3]))
        row = replace(row, settings=device(row.device_id, row.name, row.protocol, ip, station))
        after = replace(world, devices=world.devices | {row.name: row}).pull(text)
    elif found := re.match(r"Rename the device (.+) in C-more\. ", text):
        after = world.rename_device(found[1], "Other PLC").pull(text)
    else:
        found = re.match("Keep .+?: (?:rename (.+) to (.+)|give (.+) another name) in (.+)", text)
        assert found, f"The test does not know this choice: {text}"
        old, new = found[1] or found[3], found[2] or "Renamed"
        if found[4].startswith("C-more. "):
            after = world.rename_tag(old, new).pull(text)
        else:
            assert found[4] == f"{tags_csv}."
            edits = dict(world.edits)
            edits[new] = replace(edits.pop(old), tag_name=new)
            after = replace(world, edits=edits)
    return [(after, code)]


# The devices of a project: the number, the protocol and maybe the address of each. 5 is a PLC that is not a
# CLICK.
Devices = dict[str, tuple[Any, ...]]
PROJECTS: list[Devices] = [
    {"DEV001": (2, 113)},
    {"Mixer": (2, 113)},
    {"Mixer": (3, 113)},
    {"DEV001": (2, 113), "Mixer": (3, 113)},
    {"Mixer": (2, 113), "Tank": (3, 113)},
    {"Mixer": (2, 113), "DEV001": (3, 113)},
    {"DEV001": (2, 113, "192.0.2.10"), "Mixer": (3, 113, "192.0.2.20")},
    {"Mixer": (2, 113, "192.0.2.10")},
    {"DEV001": (2, 107, 3), "Mixer": (3, 107, 4)},
    {"DEV001": (2, 107)},
    {"Mixer": (3, 107)},
    {"Mixer": (2, 107), "Tank": (3, 107)},
    {"DEV001": (2, 113), "Mixer": (3, 107)},
    {"Mixer": (2, 113), "DEV001": (3, 5)},
    {"DEV001": (2, 5), "Mixer": (3, 113)},
    {"DEV001": (2, 5), "Mixer": (3, 113), "Tank": (4, 107)},
    {"KOYO": (2, 5)},
    {"KOYO": (2, 5), "Mixer": (3, 113)},
    {"DEV001": (2, 5)},
    {},
]
NAME = "Bit"


def device_row(name: str, number: int, protocol: int, address: str | int = "") -> DeviceRow:
    """Return a device. *address* is its IP address or its station."""
    where = (address, 1) if isinstance(address, str) else ("", address)
    return DeviceRow(number, name, protocol, device(number, name, protocol, *where))


def worlds(devices: Devices) -> list[World]:
    """Return projects that differ in their tags with the name `Bit`, and in the edits."""
    by_id = {values[0]: device_row(name, *values) for name, values in devices.items()}
    by_id[1] = DeviceRow(1, "<INTERNAL>", 0)
    internal = _tag(10050, 1, NAME, 0)
    found = [[], [internal], [internal | {"Retentive": True}], [internal | {"TagID": 300}]]
    others = [_tag(10040, 1, "Page", 1)]
    for number, protocol, *_ in devices.values():
        # A CLICK has no address with V.
        bits, words = ("V", "V") if protocol == 5 else ("C", "DS")
        others.append(_tag(10020 + number, number, f"On {number}", 1, words, "7"))
        same = _tag(10050, number, NAME, 0, bits, "310")
        word = _tag(10050, number, NAME, 1, words, "7", ref=1)
        found += [
            [same],
            [same | {"Address": "311", "Ref": 1}],
            [word],
            [same | {"ArrayEnd": 3}],
            [same | {"Bit": 2}],  # pycmore cannot read it.
            [same | {"TagName": "BIT"}],
            [word | {"TagName": "BIT"}],
            [same | {"TagName": "BIT", "ArrayEnd": 3}],
            [word | {"MemoryType": "SD"}],  # `write_ea9` refuses SD on a CLICK.
            [word | {"MemoryType": "SD", "TagName": "BIT"}],
            [same, same | {"TagName": "BIT", "TagID": 10051}],
        ]
    result = []
    for tag_rows in found:
        rows = {}
        for row in [*others, *tag_rows]:
            tag, reason = tag_from_row(row, by_id)
            system = row["TagID"] < 10001
            rows[row["TagName"]] = TagRow(
                row["TagID"], row["Ref"], tag and stored(tag), system, reason
            )
        world = World({d.name: d for d in by_id.values()}, rows, {}, {}, {})
        world = replace(world, edits=world.tags, pulled=world.tags, workspace=world.devices)
        result += [world, world.with_edit(replace(world.tags["Page"], retentive=True))]
        if (old := world.tags.get(NAME)) is not None:
            result.append(world.with_edit(replace(old, retentive=not old.retentive)))
        elif not tag_rows:
            clicks = [name for name, values in devices.items() if values[1] == 113]
            edit = (
                Tag(NAME, T.DISCRETE, "C312", Device("click", clicks[0]))
                if clicks
                else Tag(NAME, T.DISCRETE)
            )
            result += [world.with_edit(replace(edit, tag_name=name)) for name in (NAME, "BIT")]
    if any(len(values) > 2 for values in devices.values()):
        # The user changed each address after the last pull.
        old = {
            row.name: row
            if row.is_internal
            else device_row(row.name, row.device_id, row.protocol, "192.0.2.30")
            for row in by_id.values()
            if row.protocol != 107
        } | {
            row.name: device_row(row.name, row.device_id, row.protocol, 5)
            for row in by_id.values()
            if row.protocol == 107
        }
        result += [replace(world, workspace=old) for world in result]
    # `add-screens` refuses an edit that `push` refuses.
    return [world for world in result if world.push()]


def codes(devices: Devices) -> list[Code]:
    bit = click(NAME, "C310")
    found = [
        Code(bit),
        Code(replace(bit, array_end=3)),
        Code(Tag(NAME, T.DISCRETE)),
        Code(replace(bit, device=Device("click serial"))),
        Code(replace(bit, device=Device("click", ip="192.0.2.20"))),
        Code(replace(bit, device=Device("click serial", station=4))),
    ]
    for name, (_, protocol, *_) in devices.items():
        if protocol in CLICK_PROTOCOLS:
            tag = replace(bit, device=Device(protocol, name))
            found.append(Code(tag, workspace=True))
    # Files with two CLICKs: both of the project, or one that it lacks.
    for name, (number, protocol, *_) in devices.items():
        if protocol not in CLICK_PROTOCOLS:
            continue
        other = Tag(f"On {number}", T.SIGNED_INT_16, "DS7", Device(protocol, name))
        for plc in ("New", *(each for each in devices if each != name)):
            driver = devices.get(plc, (0, 113))[1]
            if driver in CLICK_PROTOCOLS:
                tag = replace(bit, device=Device(driver, plc))
                found += [Code(tag, workspace=way, other=other) for way in (False, True)]
    return found


def test_each_choice_can_be_carried_out() -> None:
    """Whatever choices a user follows, no conflict comes back, and the project is ready at the end.

    The user does only what the text says. `FIXES` lists the fields that a choice may change."""
    # The conflicts that the user can still meet, by the state of the project and the code.
    ahead: dict[str, set[tuple[str, str, str]] | None] = {}
    fixes = set()

    def explore(world: World, code: Code) -> set[tuple[str, str, str]]:
        state = repr((world, addresses(world.devices), addresses(world.workspace), code))
        if state in ahead:
            known = ahead[state]
            assert known is not None, f"The choices lead back to {state}"
            return known
        ahead[state] = None
        check = compare(world, code)
        if not check.conflicts:
            # `add-screens` writes the missing tags to tags.csv, and the user pushes them.
            for tag in check.add:
                world = world.with_edit(tag)
            pushed = world.push()
            assert pushed is not None, state
            assert compare(pushed, code).unchanged == len(code.tags), state
        met = set()
        for conflict in check.conflicts:
            assert conflict.fixes, conflict
            kind = conflict.code, conflict.reason
            met.add((*kind, conflict.name))
            # Each tag has conflicts of its own, and the user changes the tag that the conflict names.
            its_code = code
            if code.other and conflict.name == code.other.tag_name:
                its_code = replace(code, tag=code.other, other=code.tag)
            for fix in conflict.fixes:
                fixes.add(fix)
                text = choice(fix, conflict, FOLDER, world.edits != world.pulled)
                for after in follow(fix, text, world, its_code):
                    later = explore(*after)
                    # With two tags, a later choice for the other one can replace the edit of this one.
                    left = later
                    if code.other:
                        left = {(c.code, c.reason, c.name) for c in compare(*after).conflicts}
                    mine = {each[:2] for each in left if each[2] == after[1].tag.tag_name}
                    assert kind not in mine, (text, state)
                    # The tag in the code is then the one that the project has. But an old workspace can have
                    # another address for its CLICK, and that conflict has choices of its own.
                    if addresses(world.workspace) != addresses(world.devices):
                        mine = {
                            c.reason
                            for c in compare(*after).conflicts
                            if c.name == after[1].tag.tag_name and not c.address
                        }
                    assert fix != "match_project" or not mine, (text, state)
                    met |= later
        ahead[state] = met
        return met

    for devices in PROJECTS:
        for world in worlds(devices):
            for code in codes(devices):
                explore(world, code)
    assert fixes == set(FIXES)


@pytest.fixture
def other_plc(bench: Bench) -> Bench:
    """A project with the PLC `DEV001`, which is not a CLICK, and the CLICK `Mixer`."""
    tables = bench.db.tables
    tables["Device"][1]["Protocol"] = 5
    add_click(bench, "Mixer", 3)
    tables["Tag"] = [row for row in tables["Tag"] if row["DeviceID"] == 1]
    tables["Tag"].append(_tag(10020, 2, "Level", 3, "V", "2000"))
    for name in ("Alarm", "AlarmEventTag", "AlarmActionAlarm"):
        tables[name] = []
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    return bench


def test_a_name_that_a_tag_of_another_plc_has_needs_a_new_name(other_plc: Bench) -> None:
    """The choice does not give the CLICK tag the address of the other PLC."""
    bench, level = other_plc, click("Level", "DS7", T.SIGNED_INT_16)
    (conflict,) = bench.add_json([level])["conflicts"]
    assert conflict["choices"] == [
        'Keep both tags: in your code, put your tag on the CLICK Mixer (device=Device("click", '
        '"Mixer")). Give it a name that the project does not have. Upper and lower case do '
        f"not count. Pass workspace={str(bench.workspace)!r} to write_ea9 and write the .eap9 file "
        "again."
    ]
    moved = replace(level, tag_name="Level 2", device=Device("click", "Mixer"))
    mixer = workspace_click(bench.workspace, moved)
    assert bench.add_json([moved], click=mixer)["written"]
    assert bench.run("push", bench.workspace)[0] == EXIT_OK
    assert bench.add_json([moved], click=mixer)["ready"]


def test_an_internal_tag_and_a_plc_tag_with_its_name_can_both_stay(other_plc: Bench) -> None:
    keep, both = other_plc.add_json([click("Int Bit", "C200")])["conflicts"][0]["choices"]
    assert "set device=None and address=''. Then write" in keep
    assert both.startswith("Keep both tags: in your code, put your tag on the CLICK Mixer (")


def test_a_tag_to_add_in_c_more_needs_force_if_an_edit_waits(bench: Bench) -> None:
    """`pull` refuses to replace the edit, so the choice names the option."""
    bench.db.tables["Device"][1]["Protocol"] = 107
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    tag, serial = replace(NEW, device=Device("click serial")), Click(protocol=107)
    text = (
        "Add the tag of your file in the Tag Name Database of C-more, with the device DEV001. "
        f"Then run pycmore pull {bench.workspace}"
    )
    assert bench.add_json([tag], click=serial)["conflicts"][0]["choices"] == [f"{text}."]
    bench.edit(lambda tags: tags.update(Page=Tag("Page", T.UNSIGNED_INT_16)))
    assert bench.add_json([tag], click=serial)["conflicts"][0]["choices"] == [
        f"{text} --force. That replaces all your edits, and keeps a copy of them."
    ]
    bench.db.tables["Tag"].append(_tag(10020, 2, "New", 0, "C", "500"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_REFUSED
    assert bench.run("pull", bench.workspace, "--force")[0] == EXIT_OK
    assert bench.add_json([tag], click=serial)["ready"]


def pumps(bench: Bench, number: int) -> list[Tag]:
    """Give the project *number* tags on the CLICK `Mixer`. Return them on `DEV001`."""
    add_click(bench, "Mixer", 3)
    for n in range(1, number + 1):
        bench.db.tables["Tag"].append(_tag(10020 + n, 3, f"Pump{n}", 0, "C", str(600 + n)))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    return [click(f"Pump{n}", f"C{600 + n}") for n in range(1, number + 1)]


def test_thirty_tags_on_the_wrong_click_share_their_choices(bench: Bench) -> None:
    tags = pumps(bench, 30)
    choices = bench.add(tags)[1].partition("Then run add-screens again.\n")[2]
    assert [line.strip().partition(":")[0] for line in choices.splitlines()] == [
        "For each of the 30 tags",
        "- Keep the project's tag",
        "- Change the project's tag",
        "- Keep both tags",
    ]
    assert 'in your code, set device=Device("click", "Mixer"). Pass workspace=' in choices
    moved = [replace(tag, device=Device("click", "Mixer")) for tag in tags]
    assert bench.add_json(moved, click=workspace_click(bench.workspace, moved[0]))["ready"]


def test_values_that_differ_are_below_the_choice_that_the_tags_share(bench: Bench) -> None:
    first, second = pumps(bench, 2)
    text = bench.add([replace(first, address="C1"), replace(second, retentive=True)])[1]
    assert "For each of the 2 tags:" in text
    assert "- Keep the project's tag: in your code, set the values below. Pass workspace=" in text
    assert '    Pump1: device=Device("click", "Mixer") and address=\'C601\'\n' in text
    assert '    Pump2: device=Device("click", "Mixer") and retentive=False\n' in text
    text = bench.add([replace(first, tag_name="PUMP1"), replace(second, tag_name="PUMP2")])[1]
    assert "- Keep your spelling: rename the tags below in C-more. Then run pycmore pull" in text
    assert "    PUMP1: Pump1 to PUMP1\n" in text


def test_the_type_of_a_tag_with_uses_changes_in_c_more(bench: Bench) -> None:
    """`push` refuses it, and the choice says what to do then."""
    slow = click("Speed SP", "DS7", T.BCD_INT_16)
    row = next(r for r in bench.db.tables["Tag"] if r["TagName"] == "Speed SP")
    row["Ref"] = 1
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    bench.edit(lambda tags: tags.update({"Speed SP": slow}))
    code, text = bench.run("push", bench.workspace)
    assert code == EXIT_REFUSED and "Change it in C-more." in text
    row["DataType"] = DATA_TYPES.index(T.BCD_INT_16)
    assert bench.run("pull", bench.workspace)[0] == EXIT_REFUSED
    assert bench.run("pull", bench.workspace, "--force")[0] == EXIT_OK
    assert bench.add_json([slow])["ready"]


def test_an_edit_that_waits_for_a_push_gets_its_own_choices(bench: Bench) -> None:
    """C-more has C3, tags.csv has C4 and the file has C3."""
    bench.edit(lambda tags: tags.update({'Bit "Q"': MOVED}))
    (conflict,) = bench.add_json([BIT])["conflicts"]
    match, drop, rename = conflict["choices"]
    assert match.startswith("Keep the tag of tags.csv: in your code, set address='C4'. Then")
    assert drop.startswith("Keep the project's tag: in ")
    assert rename.startswith("Keep both tags:")
    assert bench.add_json([MOVED])["exit_code"] == EXIT_OK
    bench.edit(lambda tags: tags.update({'Bit "Q"': BIT}))
    assert bench.add_json([BIT])["ready"]


def test_a_device_is_not_to_be_renamed_if_the_project_has_no_click(bench: Bench) -> None:
    bench.db.tables["Device"][1]["Protocol"] = 5
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([NEW])["conflicts"]
    (text,) = conflict["choices"]
    assert text.startswith("An import cannot use the tags of another PLC.")


def test_nobody_can_rename_a_system_tag(bench: Bench) -> None:
    bench.db.tables["Tag"].append(_tag(10020, 2, "sys run", 0, "C", "9"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([click("sys run", "C9")])["conflicts"]
    (text,) = conflict["choices"]
    assert text.startswith("Keep both tags:")


def test_the_case_of_the_name_of_a_device_does_not_count(bench: Bench) -> None:
    bench.db.tables["Device"][1]["DeviceName"] = "Mixer"
    add_click(bench, "dev001", 3)
    bench.db.tables["Device"][-1]["Protocol"] = 5
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([BIT])["conflicts"]
    assert conflict["reason"].startswith("the project's device dev001 is not a CLICK")
    assert conflict["choices"][0].startswith("Rename the device dev001 in C-more")


@pytest.mark.parametrize(
    ("change", "notes"),
    [
        (
            {"DeviceName": "KOYO"},
            [
                "The project has no device DEV001, so the import adds a CLICK with that name. Your "
                "screens do not use it. To import no device, pass the workspace to write_ea9 and "
                "write the .eap9 file again."
            ],
        ),
        ({"Protocol": 5}, []),
        ({}, []),
    ],
)
def test_internal_tags_need_no_click_and_a_note_names_the_added_device(
    bench: Bench, change: dict[str, Any], notes: list[str]
) -> None:
    bench.db.tables["Device"][1].update(change)
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([Tag("Page", T.UNSIGNED_INT_16)])
    assert result["exit_code"] == EXIT_OK
    assert result["notes"] == notes


@pytest.mark.parametrize("where", ["os.replace", "file_hashes"])
def test_a_file_that_another_program_holds_is_named(
    bench: Bench, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    def fail(*_: Any) -> None:
        raise PermissionError(13, "Permission denied", str(bench.tags_file))

    monkeypatch.setattr(f"pycmore.live._workspace.{where}", fail)
    content = bench.tags_file.read_bytes()
    result = bench.add_json([NEW])
    assert (result["exit_code"], result["error"]["code"]) == (EXIT_REFUSED, "file")
    assert result["error"]["message"].endswith(
        "Permission denied. Close the program that has the file open, then run the command again."
    )
    assert bench.tags_file.read_bytes() == content
