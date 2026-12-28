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
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, fields, replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import EXIT_DATABASE, EXIT_OK, EXIT_REFUSED, Env, main
from pycmore.ea9 import project as ea9_project
from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._devices import FilePlan, ProjectDevices, plan_file, workspace_devices
from pycmore.ea9._records import ObjectRecord, format_screen, parse_screen
from pycmore.ea9._sheets import SHEETS, format_sheets
from pycmore.ea9._source import read_source
from pycmore.live._add_screens import FIXES, Check, Conflict, _cells, check_tags, choice
from pycmore.live._cmore import StepTimes
from pycmore.live._editors import MICRO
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
)
from pycmore.live._win32 import Capture
from pycmore.tags import (
    CLICK_PROTOCOL,
    ETHERNET_KINDS,
    INTERNAL_DEVICE,
    KINDS,
    Cells,
    Device,
    Origin,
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
    port = 5 if Device(protocol or 1).kind in ETHERNET_KINDS else 1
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
    # A missing tag goes to that CLICK.
    new = replace(tag, tag_name="Pump1_Cmd", address="C150")
    bench.add_json([tag, new], click=mixer)
    assert read_tags_csv(bench.tags_file)["Pump1_Cmd"] == new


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
    assert (
        conflict["reason"]
        == "the project has no CLICK OVEN. It has the CLICK DEV001 and the CLICK Mixer"
    )
    assert [text.partition(" in ")[0] for text in conflict["choices"]] == [
        "Add the CLICK OVEN", "Use a CLICK of the project:"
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
            == "the project has no CLICK DEV001. It has the CLICK PRESS and the CLICK LINE2"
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
        "address in your file, 192.0.2.20, is that of the CLICK LINE2"
    )
    workspace = (
        f"Pass workspace={str(bench.workspace)!r} to write_ea9 and write the .eap9 file again. If you changed an "
        f"address in C-more after the last pull, first run pycmore pull {bench.workspace}."
    )
    # With this address on DEV001 in C-more, the old buttons would run LINE2. So this is no choice.
    assert conflict["choices"] == [
        "Use a CLICK of the project: in your code, put the tag on the CLICK LINE2 "
        f'(device=Device("click", "LINE2")). {workspace}',
        'Correct the address in your code: make the tag with Device("click", "DEV001", ip="192.0.2.10"). '
        f"{workspace}",
    ]
    assert bench.tags_file.read_bytes() == before
    # No other CLICK has this address.
    (conflict,) = bench.add_json([BIT], click=Click(ip="192.0.2.30"))["conflicts"]
    in_code, *others = conflict["choices"]
    assert 'make the tag with Device("click", "DEV001", ip="192.0.2.10"). ' in in_code
    assert others == [
        "Correct the address in C-more: give the CLICK DEV001 the IP address 192.0.2.30. Then run pycmore pull "
        f"{bench.workspace}."
    ]


def test_a_note_says_that_the_project_has_no_address(bench: Bench) -> None:
    at_two_addresses(bench, 113)
    bench.db.tables["Device"][1]["PLCIPAddress"] = ""
    result = bench.add_json([BIT], click=Click(ip="192.0.2.30"))
    assert result["ready"]
    (note,) = result["notes"]
    assert note.startswith(
        "The project has no IP address for DEV001, and your file has 192.0.2.30."
    )
    assert note.endswith("Set it in C-more.")
    # The user can mean the other CLICK.
    (conflict,) = bench.add_json([BIT], click=Click(ip="192.0.2.20"))["conflicts"]
    assert conflict["reason"] == (
        "the CLICK DEV001 has the IP address 192.0.2.20 in the file, and the project has no IP address for DEV001. "
        "The address in your file, 192.0.2.20, is that of the CLICK LINE2"
    )
    assert "put the tag on the CLICK LINE2 (device=" in conflict["choices"][0]
    assert 'make the tag with Device("click", "DEV001"). Pass' in conflict["choices"][1]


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
            "DEV001 has the station 3 in the project, and C-more keeps it. The file has station 1. It has that also "
            "if you typed no station."
        )
        assert result["notes"] == ([note] if station == 1 else [])
    (conflict,) = bench.add_json([tag], click=Click(protocol=107, station=4))["conflicts"]
    assert conflict["reason"].endswith(
        "The address in your file, station 4 of the serial port 1, is that of the CLICK LINE2"
    )
    assert len(conflict["choices"]) == 2
    assert conflict["reason"].startswith(
        "the CLICK DEV001 has the station 4 in the file, and the CLICK "
    )
    assert (
        'make the tag with Device("click serial", "DEV001", station=3). Pass'
        in conflict["choices"][1]
    )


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
    assert '(device=Device("click serial", "DEV001")). Pass' in conflict["choices"][0]
    bench.db.tables["Device"][1]["DeviceName"] = "Mixer"
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([NEW])["conflicts"]
    assert conflict["reason"] == "the project has no CLICK DEV001. It has the CLICK Mixer"
    assert conflict["choices"][0].startswith("Add the CLICK DEV001 in C-more, on Ethernet. ")
    assert '(device=Device("click serial", "Mixer")). Pass' in conflict["choices"][1]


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
    assert conflict["reason"] == "another device"
    assert conflict["second_name"] == "Device bit(1)"
    assert conflict["choices"][0].startswith(
        'Keep the project\'s tag: in your code, set device=Device("click", "PLC9"). Pass '
    )


@pytest.mark.parametrize(
    ("devices", "reason"),
    [
        ({}, "has no CLICK DEV001"),
        ({2: "Mixer", 3: "Tank"}, "has no CLICK DEV001. It has the CLICK Mixer and the CLICK Tank"),
        ({3: "Mixer"}, "has no CLICK DEV001. It has the CLICK Mixer"),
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
    assert (conflict["code"], conflict["second_name"]) == ("device", None)
    # An import would use the tag of KOYO, because its number and its values are those of the tag in the file.
    if click_id:
        assert conflict["reason"].endswith("by this number, and KOYO has the number 2")
        (use,) = conflict["choices"]
        assert use.startswith("Use the CLICK DEV001 of the project. Pass workspace=")
    else:
        assert conflict["reason"] == "the project has no CLICK DEV001"
        (add,) = conflict["choices"]
        assert add.startswith("Add the CLICK DEV001 in C-more, on Ethernet. Then run pycmore pull")
    assert "Nobody has tested what C-more does" not in bench.add([BIT])[1]


def test_an_array_is_compared_as_the_other_values(bench: Bench) -> None:
    array = replace(BIT, array_end=3)
    code, text = bench.add([array])
    assert code == EXIT_REFUSED
    assert "another end of the array" in text and "C3 on DEV001, Discrete, array 0 to 3" in text
    assert 'C-more would add the tag Bit "Q"(1)' in text
    row = next(r for r in bench.db.tables["Tag"] if r["TagName"] == 'Bit "Q"')
    row["ArrayEnd"] = 3
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    assert bench.add_json([array])["ready"]
    (conflict,) = bench.add_json([BIT])["conflicts"]
    assert conflict["fields"] == ["array_end"]
    assert "in your code, set array_end=3. Then write" in conflict["choices"][0]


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
#: The fields of a tag for which the user finds a value, by the choice that asks for them.
CHOOSES = {
    "move": {"device"},
    "plc_name": {"device"},
    "address_in_code": {"device"},
    "add_plc_renamed": {"device"},
    "rename_code": {"tag_name"},
    "add_renamed": {"tag_name"},
    "correct_code": {"tag_name", "data_count"},
}


@dataclass(frozen=True)
class Code:
    """What a user has in Python: one tag, and whether `write_ea9` gets the workspace.

    With `older`, it gets the file of an older project instead, whose tags are `World.older`."""

    tag: Tag
    workspace: bool = False
    older: bool = False
    #: A tag on another CLICK of the project, which the file has too. The project has the same tag.
    other: Tag | None = None
    #: How an old project stores the address of the tag. With the workspace, the file has the cells of the project.
    cells: Cells | None = None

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
    the devices at the last pull, and `known` the tags of the project then. `add-screens` does not refuse if only an
    address changed since then.
    """

    devices: dict[str, DeviceRow]
    rows: dict[str, TagRow]
    edits: dict[str, Tag]
    pulled: dict[str, Tag]
    workspace: dict[str, DeviceRow]
    known: dict[str, Tag]
    first: dict[str, Tag] = field(default_factory=dict)

    @property
    def older(self) -> dict[str, Tag]:
        """The tags of an older project: each tag of a PLC had another Retentive than when `worlds` made this one."""
        flipped = {
            n: replace(t, retentive=not t.retentive) for n, t in self.first.items() if t.device
        }
        return self.first | flipped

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
        tags = self.tags
        return replace(self, edits=tags, pulled=tags, known=tags, workspace=self.devices)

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
        return replace(pushed, known=pushed.tags)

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

    def has_name(self, name: str) -> bool:
        """Return whether the project has a tag with *name*. Case does not count."""
        return name.casefold() in map(str.casefold, self.rows)


def plan_code(world: World, code: Code) -> FilePlan:
    """Return what `write_ea9` makes of *code*."""
    assert not (code.workspace and code.older)
    tags = world.older if code.older else world.known
    known = {name: (tag, _cells(tag)) for name, tag in tags.items()}
    edited = {n for n, t in world.known.items() if world.edits.get(n, t).retentive != t.retentive}
    project = ProjectDevices(
        "The project",
        False,
        world.workspace,
        known,
        edited=frozenset() if code.older else frozenset(edited),
    )
    uses = dict.fromkeys(code.tags, 1)
    return plan_file(code.tags, uses, project if code.workspace or code.older else None)


def write_file(world: World, code: Code) -> FilePlan | None:
    """Return the PLCs and the tags of the file that `write_ea9` writes for *code*, or None if it refuses.

    It refuses a tag that it must copy from the project and that the project does not have. It can also refuse the
    PLC of a second tag: the project has another one with that name, or the two tags say two addresses."""
    plan = plan_code(world, code)
    if plan.problems:
        copy = all("pycmore can only copy such a tag" in each for each in plan.problems)
        assert copy or code.other, (code, plan.problems)
        return None
    assert plan.tags == file_tags(world, code), (code, plan.notes)
    return plan


def file_tags(world: World, code: Code) -> dict[str, Tag]:
    """Return the tags of the file.

    With the workspace, a tag of a PLC that differs from the last pull only in `retentive` gets that of the project.
    If the code sets it to True, or if tags.csv has another one, that of the code counts."""
    tags = code.tags
    for name, tag in tags.items():
        there = (world.older if code.older else world.known).get(name)
        if (code.workspace or code.older) and there and tag.device and not tag.retentive:
            if code.workspace and world.edits.get(name, there).retentive != there.retentive:
                continue
            if replace(stored(tag), retentive=there.retentive) == there:
                tags[name] = replace(tag, retentive=there.retentive)
    return tags


def where_is(row: DeviceRow) -> dict[str, Any]:
    """Return what *row* says about the place of the PLC. None stands for an empty cell."""
    station = 0 if row.protocol == 2510 else 1
    found = {"Port": 5 if row.protocol in (113, 212, 2510) else 1, "StationNumber": station}
    found["Addr"] = 1
    found |= row.settings
    if found["Port"] == 5:
        return {"ip": found.get("PLCIPAddress") or None, "station": found["StationNumber"]}
    column = "Addr" if row.protocol == 5 else "StationNumber"
    return {"port": found["Port"], "station": found[column]}


def said_in_code(tag: Tag) -> dict[str, Any]:
    """Return what the code says about the place of the PLC of *tag*: the `Device`, or the old project of the tag."""
    assert tag.device is not None
    if tag._origin and tag.device is tag._origin.tag.device:
        return where_is(tag._origin.project.devices[tag.device.name])
    return {"ip": tag.device.ip, "station": tag.device.station}


def also_there(plc: DeviceRow, used: DeviceRow, rows: Iterable[DeviceRow]) -> list[DeviceRow]:
    """Return the PLCs of the project besides *used* that are where the file has *plc*."""
    place = where_is(plc)
    if "ip" in place:
        place = {"ip": place["ip"]}
    if None in place.values():
        return []
    return [row for row in rows if row is not used and place.items() <= where_is(row).items()]


def import_errors(world: World, code: Code, notes: Iterable[str] = ()) -> list[str]:
    """Import the file of *code* into the project of *world*, and return each tag that goes wrong.

    docs/research/screen-import-tags.md has the runs that this follows. An import uses the tag of the project with the
    same name, number of the PLC and values. If the values differ, it adds a second tag. If the project lacks the
    name, it adds the tag on the PLC with the name in the file. The import keeps the address that the project has. So
    each part of the address that the code or the file says must be the one of the project. A part that differs is no
    error if one of *notes* has the name of the PLC and the value, and if the project has no address there, or
    if it is the port 1 or the station 1 of a new PLC. But it is an error if another PLC of the project is there. This
    function does not ask the code that it tests."""
    plan = write_file(world, code)
    assert plan is not None
    rows = [row for row in world.devices.values() if row.protocol]
    errors = []
    for name, tag in plan.tags.items():
        plc, row = plan.devices[device_name(tag)], world.rows.get(name)
        used = world.devices.get(plc.name)
        if row is not None:
            there = row.tag
            used = world.devices[device_name(there)] if there else None
            values = ("data_type", "data_count", "retentive", "array_start", "array_end")
            same = there is not None and all(getattr(there, v) == getattr(tag, v) for v in values)
            own = _cells(tag) if code.cells is None or code.workspace else code.cells
            if not same or used is None or used.device_id != plc.device_id or own != _cells(there):
                errors.append(f"{name}: the import adds a second tag")
                continue
        elif world.has_name(name):
            errors.append(f"{name}: the project has it in another case")
            continue
        if tag.device is None:
            continue
        if used is None:
            errors.append(f"{name}: the project has no {plc.name}")
            continue
        makers = [{113, 107}, {212, 201}]
        maker = next((each for each in makers if plc.protocol in each), {plc.protocol})
        only = len(plan.plcs) == 1 and len([r for r in rows if r.protocol in maker]) == 1
        known = plc.name.casefold() in {r.name.casefold() for r in rows}
        if used.protocol != plc.protocol:
            errors.append(f"{name}: {used.name} is another kind of PLC")
            continue
        if used.name != plc.name and (not only or known or plc.protocol == 5):
            errors.append(f"{name}: it is on {used.name}")
        others = [r.name for r in also_there(plc, used, rows)]
        real = where_is(used)
        for claim in (where_is(plc), said_in_code(tag)):
            for part, value in claim.items():
                if value is None or real[part] == value:
                    continue
                told = any(used.name in note and str(value) in note for note in notes)
                maybe = real[part] is None or (part != "ip" and value == 1)
                if others or not (told and maybe):
                    errors.append(f"{name}: {used.name} has {real}, not {part} {value} as {others}")
    return errors


def compare(world: World, code: Code) -> Check:
    """Do what `write_ea9` and `add-screens` do with the tags of *code*."""
    plan = write_file(world, code)
    assert plan is not None
    cells = {code.tag.tag_name: code.cells} if code.cells and not code.workspace else {}
    return check_tags(plan.tags, plan.devices, world.project, world.edits.values(), cells)


def follow_in_code(fix: str, text: str, code: Code) -> list[Code]:
    """Change *code* as *text* says. Return one result for each PLC that the text offers."""
    assert "n your code" in text or fix in ("pass_workspace", "same_cells", "add_plc")
    assert "rite the .eap9 file again." in text
    tag, new = code.tag, code.tag
    if "In your code, give its Device that name." in text:
        assert tag.device is not None
        new = replace(tag, device=Device(tag.device.kind, ADDED))
    elif "a name that the project does not have" in text:
        new = replace(new, tag_name=f"{tag.tag_name}_2")
    if found := re.search(r"make the tag with (Device\(.+?\))\. ", text):
        return [Code(replace(tag, device=eval(found[1])), True, other=code.other)]  # noqa: S307
    # A text that offers PLCs has the settings of each in brackets.
    offers = re.findall(r"\((device=Device\(.*?\))\)", text) or [text.partition(" Pass ")[0]]
    result = []
    for offer in offers:
        values = {name: ast.literal_eval(value) for name, value in SETTING.findall(offer)}
        if found := DEVICE.search(offer):
            values["device"] = Device(*ast.literal_eval(found[1])) if found[1] else None
        passes = f"Pass workspace={str(FOLDER)!r} to write_ea9" in text
        after = Code(
            replace(new, **values),
            code.workspace or passes,
            code.older and not passes,
            code.other,
        )
        changed = {
            each.name
            for each in fields(Tag)
            if getattr(after.tag, each.name) != getattr(tag, each.name)
        }
        # After a pull, the same code writes another file.
        pulled = "after the last pull, first run pycmore pull" in text or fix == "add_plc"
        assert after != code or pulled, text
        assert changed <= {*FIXES[fix].copies, *CHOOSES.get(fix, ())}, (text, code)
        result.append(after)
    return result


def addresses(devices: dict[str, DeviceRow]) -> list[tuple[str | int | None, int | None]]:
    """Return the address of each of *devices*. `DeviceRow` neither compares nor shows it."""
    return [row.address for row in devices.values()]


#: The name that the user gives a PLC that they add in C-more.
ADDED = "Added"


def conflict_plc(text: str) -> str:
    """Return the PLC of the project on which *text* tells the user to add a tag."""
    found = re.match(
        r"Keep both tags: add your tag on the (?:CLICK|Productivity|Do-more|PLC) (\w+) in", text
    )
    assert found, text
    return found[1]


def follow(fix: str, text: str, world: World, code: Code) -> list[tuple[World, Code]]:
    """Do what *text*, a choice of `add-screens`, says and nothing more.

    Return the project and the code after it, one pair for each PLC that the text offers."""
    tag = code.tag
    named = re.search(", with the device ([^,.]+)", text)
    in_file = file_tags(world, code)[tag.tag_name]
    in_project = (
        replace(in_file, device=replace(tag.device, name=named[1]))
        if named and tag.device
        else in_file
    )
    tags_csv = FOLDER / "tags.csv"
    if fix in ("add_plc", "add_plc_renamed"):
        plc = tag.device
        assert plc is not None
        names = {"click": "CLICK", "productivity": "Productivity", "do-more": "Do-more"}
        kind = names[str(plc.kind).removesuffix(" serial")] if plc.kind in KINDS else "PLC"
        port = "Ethernet" if plc.kind in ETHERNET_KINDS else "the serial port"
        name = plc.name if fix == "add_plc" else ADDED
        what = f"the {kind} {name}" if fix == "add_plc" else f"your {kind}"
        assert text.startswith(f"Add {what} in C-more, on {port}. "), text
        assert name.casefold() not in map(str.casefold, world.devices)
        number = max(row.device_id for row in world.devices.values()) + 1
        # The user types the address that the code has.
        added = device_row(name, number, plc.protocol, plc.ip or plc.station or "")
        world = replace(world, devices=world.devices | {name: added})
        if "Also add the tag of your file on it." in text and not world.has_name(tag.tag_name):
            world = world.with_tag(replace(tag, device=Device(plc.kind, name)))
        world = world.pull(text)
    if fix == "add_renamed":
        assert tag.device is not None and conflict_plc(text) in world.devices
        plc = replace(tag.device, name=conflict_plc(text))
        new = replace(tag, tag_name=f"{tag.tag_name}_2", device=plc)
        copies = f"Pass workspace={str(FOLDER)!r}" in text
        after = replace(code, tag=replace(tag, tag_name=new.tag_name))
        return [
            (
                world.with_tag(new).pull(text),
                replace(after, workspace=code.workspace or copies, older=code.older and not copies),
            )
        ]
    if "If the project does not have this tag on that PLC, first add it there" in text:
        # The user adds it on each PLC that the text offers.
        result = []
        for after in follow_in_code(fix, text, code):
            there = world if world.has_name(tag.tag_name) else world.with_tag(after.tag)
            result.append((there.pull(text), after))
        return result
    old = addresses(world.workspace) != addresses(world.devices)
    if old and "If you changed an address in C-more after the last pull, first run " in text:
        world = world.pull(text)
    if FIXES[fix].copies or fix in CHOOSES or fix in ("pass_workspace", "same_cells", "add_plc"):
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
        r"Correct the address in C-more: give the (?:CLICK|Productivity|Do-more|PLC) (.+) the ((?:IP address|serial port|station) .+?)\. ",
        text,
    ):
        row = world.devices[found[1]]
        columns = {
            "IP address": "PLCIPAddress",
            "serial port": "Port",
            "station": "Addr" if row.protocol == 5 else "StationNumber",
        }
        typed = re.findall(r"(IP address|serial port|station) ([\d.]+)", found[2])
        given = {columns[what]: value if "." in value else int(value) for what, value in typed}
        row = replace(row, settings={**row.settings, **given})
        after = replace(world, devices=world.devices | {row.name: row}).pull(text)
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


# The devices of a project: the number, the protocol and maybe the address of each. No `Device` has the protocol 5.
Devices = dict[str, tuple[Any, ...]]
PROJECTS: list[Devices] = [
    {"DEV001": (2, 113)},
    {"Mixer": (2, 113)},
    {"Mixer": (3, 113)},
    {"DEV001": (2, 113), "Mixer": (3, 113)},
    {"Mixer": (2, 113), "Tank": (3, 113)},
    {"Mixer": (2, 113), "DEV001": (3, 113)},
    {"DEV001": (2, 113, "192.0.2.10"), "Mixer": (3, 113, "192.0.2.20")},
    {"DEV001": (2, 113), "Mixer": (3, 113, "192.0.2.20")},
    {"Mixer": (2, 113, "192.0.2.10")},
    {"DEV001": (2, 107, 3), "Mixer": (3, 107, 4)},
    {"Mixer": (3, 107)},
    {"DEV001": (2, 113), "Mixer": (3, 107)},
    {"Mixer": (2, 113), "DEV001": (3, 5)},
    {"DEV001": (2, 5), "Mixer": (3, 113)},
    {"DEV001": (2, 5), "Mixer": (3, 113), "Tank": (4, 107)},
    {"KOYO": (2, 5)},
    {"KOYO": (2, 5, 3), "MILL": (3, 5, 4)},
    {"KOYO": (2, 5), "Mixer": (3, 113)},
    {"DEV001": (2, 5)},
    {"PACK": (3, 212, "192.0.2.10")},
    {"DEV001": (2, 212, "192.0.2.10"), "MILL": (3, 212, "192.0.2.20")},
    {"DRYER": (2, 201), "PACK": (3, 212)},
    {"DEV001": (2, 201, 3), "OVEN": (3, 201, 4)},
    {"DEV001": (2, 113, "192.0.2.10"), "PACK": (3, 212, "192.0.2.20")},
    {"LINE": (3, 2510, "192.0.2.10")},
    {"DEV001": (2, 2510, "192.0.2.10"), "PACK": (3, 212)},
    {},
]
NAME = "Bit"
#: The address of a bit and that of a word by the protocol, each as the project splits it.
BITS = {113: ("C", "310"), 107: ("C", "310"), 212: ("C", "000310"), 201: ("C", "000310"), 2510: ("C", "310"), 5: ("V", "310")}  # fmt: skip
WORDS = {113: ("DS", "7"), 107: ("DS", "7"), 212: ("S16", "000007"), 201: ("S16", "000007"), 2510: ("V", "7"), 5: ("V", "7")}  # fmt: skip


def device_row(
    name: str, number: int, protocol: int, address: str | int = "", port: int = 1
) -> DeviceRow:
    """Return a device. *address* is its IP address or its station, and *port* its serial port."""
    station = 0 if protocol == 2510 else 1
    where = (address, station) if isinstance(address, str) else ("", address)
    row = device(number, name, protocol, *where)
    if row["Port"] != 5:
        row["Port"] = port
    if protocol == 5:
        row["Addr"] = where[1]
    return DeviceRow(number, name, protocol, row)


def worlds(devices: Devices) -> list[World]:
    """Return projects that differ in their tags with the name `Bit`, and in the edits."""
    by_id = {values[0]: device_row(name, *values) for name, values in devices.items()}
    by_id[1] = DeviceRow(1, "<INTERNAL>", 0)
    internal = _tag(10050, 1, NAME, 0)
    found = [[], [internal], [internal | {"Retentive": True}], [internal | {"TagID": 300}]]
    others = [_tag(10040, 1, "Page", 1)]
    for number, protocol, *_ in devices.values():
        (bits, bit), (words, word) = BITS[protocol], WORDS[protocol]
        others.append(_tag(10020 + number, number, f"On {number}", 1, words, word))
        same = _tag(10050, number, NAME, 0, bits, bit)
        word = _tag(10050, number, NAME, 1, words, word, ref=1)
        # `write_ea9` refuses SD on a CLICK.
        odd = word | ({"MemoryType": "SD"} if protocol in CLICK_PROTOCOLS else {"Address": "9"})
        found += [
            [same],
            [same | {"Address": bit[:-1] + "1", "Ref": 1}],
            [word],
            [same | {"ArrayEnd": 3}],
            [same | {"DataType": 99}],  # pycmore cannot read it.
            [same | {"TagName": "BIT"}],
            [word | {"TagName": "BIT"}],
            [same | {"TagName": "BIT", "ArrayEnd": 3}],
            [odd],
            [odd | {"TagName": "BIT"}],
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
        world = World({d.name: d for d in by_id.values()}, rows, {}, {}, {}, {})
        tags = world.tags
        world = replace(
            world, edits=tags, pulled=tags, known=tags, workspace=world.devices, first=tags
        )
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
            else device_row(
                row.name, row.device_id, row.protocol, "192.0.2.30" if row.is_ethernet else 5
            )
            for row in by_id.values()
        }
        result += [replace(world, workspace=old) for world in result[::4]]
    # `add-screens` refuses an edit that `push` refuses.
    return [world for world in result if world.push()]


def codes(devices: Devices) -> list[Code]:
    """Return what a user can have in Python, for a project with *devices*."""
    found = [Code(Tag(NAME, T.DISCRETE))]
    protocols = {values[1] for values in devices.values()}
    kinds = ({113, 107}, {212, 201}, {2510})
    # `Device` makes no Do-more on the serial port, so its second PLC is a CLICK there.
    for ethernet, serial in ((113, 107), (212, 201), *([(2510, 107)] if 2510 in protocols else [])):
        if not protocols & {ethernet, serial} and (ethernet == 212 or len(devices) > 1):
            continue
        bit = Tag(NAME, T.DISCRETE, "".join(BITS[ethernet]), Device(ethernet))
        found += [
            Code(bit),
            Code(replace(bit, array_end=3)),
            Code(replace(bit, device=Device(serial))),
            Code(replace(bit, device=Device(ethernet, ip="192.0.2.20"))),
            Code(replace(bit, device=Device(ethernet, "Mixer", ip="192.0.2.30"))),
            Code(replace(bit, device=Device(serial, station=4))),
        ]
    known = {name: values for name, values in devices.items() if values[1] != 5}
    for name, (number, protocol, *_) in known.items():
        bit = Tag(NAME, T.DISCRETE, "".join(BITS[protocol]), Device(protocol, name))
        found.append(Code(bit, workspace=True))
        if len(devices) == 1:
            typed = replace(bit, retentive=True)
            found += [Code(bit, older=True), Code(typed, workspace=True), Code(typed, older=True)]
        # Files with two PLCs: both of the project, or one that it lacks.
        other = Tag(f"On {number}", T.SIGNED_INT_16, "".join(WORDS[protocol]), bit.device)
        family = next(each for each in kinds if protocol in each)
        for plc in ("New", *(each for each in known if each != name)):
            driver = known.get(plc, (0, protocol))[1]
            if driver in family:
                tag = replace(bit, device=Device(driver, plc))
                found += [Code(tag, workspace=way, other=other) for way in (False, True)]
    # A tag of a PLC that `Device` cannot make is from an old project, in which its PLC has a number of its own.
    if len(devices) > 1 and 5 not in protocols:
        return found
    old: list[tuple[Any, ...]] = [("KOYO", 2), ("KOYO", 66), ("koyo", 2), ("DEV001", 2), ("MILL", 67), ("KOYO", 2, 4)]  # fmt: skip
    for name, number, *station in old:
        tag = Tag(NAME, T.DISCRETE, "V310", Device(5, name))
        rows = {
            name: device_row(name, number, 5, *station),
            INTERNAL_DEVICE: DeviceRow(1, INTERNAL_DEVICE, 0),
        }
        origin = Origin(tag, _cells(tag), ProjectDevices("old.eap9", False, rows))
        found.append(Code(replace(tag, _origin=origin)))
        if number == 2:
            found.append(replace(found[-1], cells=Cells("V3", "10")))
        found.append(
            Code(
                replace(
                    tag, address="V311", _origin=replace(origin, tag=replace(tag, address="V311"))
                )
            )
        )
    return found


def test_each_choice_can_be_carried_out() -> None:
    """Whatever choices a user follows, no conflict comes back, and at the end each tag is on the right PLC.

    `write_ea9` can also refuse a tag that it can only copy. The user does only what the text says. `FIXES` lists the
    fields that a choice may change."""
    # By the state of the project and the code: the conflicts there, and those that the user can still meet.
    ahead: dict[str, tuple[list[Conflict], set[tuple[str, str, str]]] | None] = {}
    fixes = set()

    def explore(world: World, code: Code) -> tuple[list[Conflict], set[tuple[str, str, str]]]:
        state = repr((world, addresses(world.devices), addresses(world.workspace), code))
        if state in ahead:
            known = ahead[state]
            assert known is not None, f"The choices lead back to {state}"
            return known
        ahead[state] = None
        met: set[tuple[str, str, str]] = set()
        if write_file(world, code) is None:
            ahead[state] = [], met
            return [], met
        check = compare(world, code)
        if check.can_import:
            assert not import_errors(world, code, check.notes), state
        if not check.conflicts:
            # `add-screens` writes the missing tags to tags.csv, and the user pushes them.
            for tag in check.add:
                world = world.with_edit(tag)
            pushed = world.push()
            assert pushed is not None, state
            after_push = compare(pushed, code)
            assert after_push.unchanged == len(code.tags), state
            assert not import_errors(pushed, code, after_push.notes), state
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
                    now, later = explore(*after)
                    # With two tags, a later choice for the other one can replace the edit of this one.
                    left = later
                    if code.other:
                        left = {(c.code, c.reason, c.name) for c in now}
                    mine = {each[:2] for each in left if each[2] == after[1].tag.tag_name}
                    assert kind not in mine, (text, state)
                    # The tag in the code is then the one that the project has. But an old workspace can have
                    # another address for its PLC, and that conflict has choices of its own.
                    if addresses(world.workspace) != addresses(world.devices):
                        mine = {
                            c.reason
                            for c in now
                            if c.name == after[1].tag.tag_name and not c.address
                        }
                    if after[1].older and "retentive" not in text:
                        # The tag can then differ from that of the older project only in Retentive, and get its value.
                        # The next choice corrects that too.
                        retentive = "another retentive setting"
                        mine -= {retentive, ("different", retentive)}
                    assert fix != "match_project" or not mine, (text, state)
                    met |= later
        ahead[state] = check.conflicts, met
        return check.conflicts, met

    for devices in PROJECTS:
        for world in worlds(devices):
            for code in codes(devices):
                explore(world, code)
    # Only a C-more Micro has limits that `correct_code` is for.
    assert fixes == set(FIXES) - {"correct_code"}


@pytest.mark.parametrize("typed", [False, True], ids=["left out", "typed"])
@pytest.mark.parametrize(
    ("name", "older", "now"),
    [("data_count", 0, 1), ("data_count", 1, 0), ("retentive", True, False), ("retentive", False, True)],
)  # fmt: skip
def test_the_choice_for_a_value_without_effect_works_if_workspace_is_older(
    name: str, older: int, now: int, typed: bool
) -> None:
    """The value changed in C-more Micro after the user saved the project that ``workspace=`` names."""
    tag = Device("click").tag("RUN", "C1")
    world = replace(worlds({"DEV001": (2, 113)})[0], rows={}, edits={}, pulled={})
    world = world.with_tag(replace(tag, **{name: now}))
    project = replace(world.project, editor=MICRO)

    def conflicts(code: Tag, there: Tag) -> list[Conflict]:
        known = {"RUN": (there, _cells(there))}
        plan = plan_file(
            {"RUN": code}, {}, ProjectDevices("old", True, world.devices, known), micro=True
        )
        assert not plan.problems
        return check_tags(plan.tags, plan.devices, project, [], plan.cells).conflicts

    code = replace(tag, **{name: older}) if typed else tag
    (conflict,) = conflicts(code, replace(tag, **{name: older}))
    text = choice("match_project", conflict, FOLDER, False, editor=MICRO)
    assert text.startswith(f"Keep the project's tag: in your code, set {name}={now}. ")
    code = replace(tag, **{name: now})
    passes = f"Pass workspace={str(FOLDER)!r} to write_micro" in text
    assert not conflicts(code, replace(tag, **{name: now if passes else older}))
    # Without another workspace, the same conflict would come back.
    assert passes == bool(conflicts(code, replace(tag, **{name: older})))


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
    bench = other_plc
    level = replace(click("Level", "DS7", T.SIGNED_INT_16), device=Device("click", "Mixer"))
    mixer = workspace_click(bench.workspace, level)
    (conflict,) = bench.add_json([level], click=mixer)["conflicts"]
    workspace = (
        f"Pass workspace={str(bench.workspace)!r} to write_ea9 and write the .eap9 file again."
    )
    assert conflict["choices"] == [
        "Keep the project's tag: in your code, set device=Device(5, \"DEV001\"), address='V2000' and "
        f"data_type='Unsigned_int_16'. {workspace}",
        f"Change the project's tag: in {bench.tags_file}, give the tag the values of your file, with the device "
        f"Mixer. Then run pycmore push {bench.workspace}. If push refuses, change the tag in C-more and run pycmore "
        f"pull {bench.workspace} --force. That replaces all your edits, and keeps a copy of them.",
        "Keep both tags: in your code, give your tag a name that the project does not have. Upper and lower case do "
        "not count. Then write the .eap9 file again.",
    ]
    moved = replace(level, tag_name="Level 2")
    assert bench.add_json([moved], click=mixer)["written"]
    assert bench.run("push", bench.workspace)[0] == EXIT_OK
    assert bench.add_json([moved], click=mixer)["ready"]


def test_the_plc_comes_before_the_values_of_the_tag(other_plc: Bench) -> None:
    """The project has an internal tag with this name. The first question is on which PLC the tag is."""
    (conflict,) = other_plc.add_json([click("Int Bit", "C200")])["conflicts"]
    assert conflict["reason"] == "DEV001 is another kind of PLC in the project"
    use, add = conflict["choices"]
    assert 'put the tag on the CLICK Mixer (device=Device("click", "Mixer")). Pass' in use
    assert add.startswith(
        "Add your CLICK in C-more, on Ethernet. Give the CLICK a name that the project"
    )
    tag = replace(click("Int Bit", "C200"), device=Device("click", "Mixer"))
    mixer = workspace_click(other_plc.workspace, tag)
    keep, _, both = other_plc.add_json([tag], click=mixer)["conflicts"][0]["choices"]
    assert "set device=None and address=''. Then write" in keep
    assert both.startswith("Keep both tags: in your code, give your tag a name that")


def test_a_tag_to_add_in_c_more_needs_force_if_an_edit_waits(bench: Bench) -> None:
    """`pull` refuses to replace the edit, so the choice names the option."""
    bench.db.tables["Device"][1]["Protocol"] = 409  # pycmore has no rules for its addresses.
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    tag, serial = replace(NEW, device=Device(409, "DEV001")), Click(protocol=409)
    text = (
        "Add the tag of your file in the Tag Name Database of C-more, with the device DEV001. "
        f"Then run pycmore pull {bench.workspace}"
    )
    assert bench.add_json([tag], click=serial)["conflicts"][0]["choices"] == [f"{text}."]
    bench.edit(lambda tags: tags.update(Page=Tag("Page", T.UNSIGNED_INT_16)))
    assert bench.add_json([tag], click=serial)["conflicts"][0]["choices"] == [
        f"{text} --force. That replaces all your edits, and keeps a copy of them."
    ]
    # `write_screens` writes empty cells for a PLC without rules.
    bench.db.tables["Tag"].append(_tag(10020, 2, "New", 0))
    assert bench.run("pull", bench.workspace)[0] == EXIT_REFUSED
    assert bench.run("pull", bench.workspace, "--force")[0] == EXIT_OK
    result = bench.add_json([tag], click=serial)
    assert result["ready"], result["conflicts"]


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
    assert conflict["reason"] == "dev001 is another kind of PLC in the project"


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
