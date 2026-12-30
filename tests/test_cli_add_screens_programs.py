"""Unit tests of `pycmore add-screens` for the EA9 editor and C-more Micro, and for the tags of every PLC.

They use the fakes of tests/test_cli_add_screens.py and tests/test_cli_programs.py.
tests/test_cli_add_screens_programs_live.py runs the command and the import in both programs.
"""

from __future__ import annotations

import json
import sys
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import EXIT_OK, EXIT_REFUSED
from pycmore.ea9._container import MICRO as MICRO_FILE
from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._micro import PANEL_TYPE_AT
from pycmore.ea9._micro_alarms import _HEAD
from pycmore.ea9._records import ObjectRecord, format_screen, parse_screen
from pycmore.ea9._source import read_source
from pycmore.ea9.micro import _base
from pycmore.live._editors import CM5, EA9, MICRO, Editor
from pycmore.live._win32 import Control
from pycmore.live._workspace import read_workspace
from pycmore.tags import CLICK_PROTOCOL, Device, Tag, TagDataType, read_tags_csv, write_tags_csv
from tests.live_fakes import _message, _tag
from tests.plc_addresses import ADDRESSES
from tests.test_cli_add_screens import DRINKS, picture, write_screens
from tests.test_cli_programs import Program, ProgramSystem

T = TagDataType
RUN = Tag("RUN CMD", T.DISCRETE, "C1", Device("click"))  # The project has this tag.
PACK = 212  # The protocol of a Productivity on Ethernet.


def plc_row(number: int, name: str, protocol: int, ip: str = "", **more: Any) -> dict[str, Any]:
    row = {"DeviceID": number, "DeviceName": name, "Protocol": protocol}
    return {**row, "Port": 5 if protocol else 1, "PLCIPAddress": ip, "StationNumber": 1, **more}


DEVICES = [plc_row(1, "<INTERNAL>", 0), plc_row(2, "DEV001", CLICK_PROTOCOL)]
WITH_PACK = [*DEVICES, plc_row(3, "PACK", PACK, "192.0.2.10")]
COUNT = _tag(20, 3, "COUNT", 1, "S16", "000001")
# A driver for which pycmore has no rules, so `push` cannot add its tags.
WITH_LOGIX = [*DEVICES, plc_row(3, "PACK", 409, "192.0.2.10")]
RUN_ROW = _tag(1, 2, "RUN CMD", 0, "C", "1")


@dataclass
class File:
    """The database of an `.eap9` or `.mgp` file, and what else the test gives it."""

    tags: list[dict[str, Any]] = field(default_factory=lambda: [RUN_ROW])
    devices: list[dict[str, Any]] = field(default_factory=lambda: DEVICES)
    messages: list[dict[str, Any]] = field(default_factory=list)
    numbers: tuple[int, ...] = (7, 8)
    sheets: dict[str, str] | None = None
    panel: int = 20  # The type of the panel of an .mgp file.
    alarm: bool = False  # Whether an .mgp file has an alarm.

    def write(self, path: Path) -> Path:
        tables = {"Device": self.devices, "Tag": self.tags, "Message": self.messages}
        micro = path.suffix == ".mgp"
        if micro:
            base = _base(CLICK_PROTOCOL)
        else:
            write_screens(path, [], sheets=self.sheets)
            base = parse_container(path.read_bytes())
        sections = list(base.sections)
        first, database = sections[0], sections[6]
        assert first is not None and database is not None
        sections[6] = database[:48] + json.dumps(tables).encode()
        form = {"form": MICRO_FILE} if micro else {}
        if micro:
            sections[0] = (
                first[:PANEL_TYPE_AT] + bytes([self.panel, 0]) + first[PANEL_TYPE_AT + 2 :]
            )
        if self.alarm:
            empty = bytes(_HEAD.size)
            record = _HEAD.pack(RUN_ROW["TagID"], 0, 0xFF, 0, 8, 0, 0, 0, 0, 4) + b"Trip"
            sections[1] = (sections[1] or b"").removesuffix(empty * 16) + record + empty * 15
        blank = parse_screen(base.screens[0], **form)
        text = ObjectRecord("TxStaticText" if micro else "StaticText", (0, 0, 100, 60), ())
        screens = tuple(
            format_screen(replace(blank, number=n, title=f"Screen {n}", objects=(text,)), **form)
            for n in self.numbers
        )
        path.write_bytes(format_container(Container(tuple(sections), screens), **form))
        return path


class Bench(Program):
    """A project that is open in *editor*, its workspace, and the file of generated screens."""

    def __init__(self, tmp_path: Path, editor: Editor, change: Callable[[Any], None]) -> None:
        super().__init__(tmp_path, editor)
        self.editor = editor
        self.db.tables["Device"] = [dict(row) for row in DEVICES]
        for row in self.db.tables["Tag"]:
            if row["TagName"] == "SPEED":
                row["TagID"] = (
                    editor.user_tag_ids.start + 1
                )  # So `push` has a number for a new tag.
        change(self.db.tables)
        self.pull()

    @property
    def tags_file(self) -> Path:
        return self.workspace / "tags.csv"

    @property
    def file(self) -> Path:
        return self.workspace.with_name(f"pumps{self.editor.screens_suffix}")

    @property
    def folder(self) -> Path:
        """C-more's working folder."""
        (folder,) = self.system.temp.glob(f"{self.editor.folder} (*)")
        return folder

    def pull(self, *options: str) -> None:
        code, result, _ = self("pull", "DIR", *options)
        assert code == EXIT_OK, result

    def push(self) -> None:
        code, result, _ = self("push", "DIR")
        assert code == EXIT_OK, result

    def add(self, file: File | None = None, *options: str) -> tuple[dict[str, Any], str]:
        """Run `add-screens` once with `--json` and once with the output for a user.

        The run for the user comes first. It writes nothing, so that both say the same."""
        (file or File()).write(self.file)
        argv = ["add-screens", str(self.file), "DIR", *options]
        _, text = self.run(*argv, "--dry-run")
        code, out = self.run(*argv, "--json")
        result = json.loads(out)
        assert result["exit_code"] == code
        return result, text


def nothing(_: Any) -> None:
    """Leave the project as it is."""


@pytest.fixture(params=[EA9, MICRO], ids=lambda e: e.product)
def bench(request: pytest.FixtureRequest, tmp_path: Path) -> Bench:
    return Bench(tmp_path, request.param, nothing)


def with_pack(tables: dict[str, Any]) -> None:
    tables["Device"] = [dict(row) for row in WITH_PACK]
    tables["Tag"].append(dict(COUNT))


@pytest.fixture(params=[CM5, EA9, MICRO], ids=lambda e: e.product)
def pack(request: pytest.FixtureRequest, tmp_path: Path) -> Bench:
    """A project of each program with the Productivity `PACK` and its tag `COUNT`."""

    def change(tables: dict[str, Any]) -> None:
        with_pack(tables)
        if request.param == CM5:
            tables["Tag"][-1]["TagID"] = 10099

    return Bench(tmp_path, request.param, change)


@pytest.fixture
def logix(pack: Bench) -> Bench:
    """The project of `pack`, in which `PACK` is a PLC that pycmore has no rules for."""
    pack.db.tables["Device"] = [dict(row) for row in WITH_LOGIX]
    pack.pull()
    return pack


def test_a_tag_and_the_next_steps(bench: Bench) -> None:
    result, _ = bench.add(File([RUN_ROW, _tag(2, 2, "NEW", 0, "C", "9")]))
    assert result["counts"]["tags"] == {"add": 1, "waiting": 0, "unchanged": 1, "conflicts": 0}
    assert (result["written"], result["ready"]) == (True, False)
    assert read_tags_csv(bench.tags_file)["NEW"] == Tag("NEW", T.DISCRETE, "C9", Device("click"))
    assert (bench.db.writes, bench.system.posted) == ([], [])
    bench.push()
    result, text = bench.add(File([RUN_ROW, _tag(2, 2, "NEW", 0, "C", "9")]))
    assert result["ready"], result
    assert text.endswith(
        "  1. Save the project in C-more.\n"
        f"  2. In {bench.editor.product}, choose File > Import > Project Data and open {bench.file}.\n"
        "  3. Tick Screen Data and Tag Name Database, and nothing else. Select all screens and press OK.\n"
    )
    assert "convert-screens" not in text


@pytest.mark.parametrize(
    ("change", "fields", "reason"),
    [
        ({"Address": "2"}, ["address"], "another address"),
        ({"Address": "001"}, ["address"], "the same address, written in another way"),
        ({"MemoryType": "", "Address": "C1"}, ["address"], "the same address, stored in another"),
        ({"DataType": 1}, ["data_type"], "another data type"),
        ({"Retentive": True}, ["retentive"], "another retentive setting"),
        ({"ArrayEnd": 5}, ["array_end"], "another end of the array"),
        ({"ArrayStart": 1, "ArrayEnd": 5}, ["array_start", "array_end"], "another start of the"),
        ({"Bit": 3}, ["address"], "another address"),
        ({"Flag": 3}, ["address"], "another address"),
    ],
)
def test_what_makes_a_second_tag(
    bench: Bench, change: dict[str, Any], fields: list[str], reason: str
) -> None:
    before = bench.tags_file.read_bytes()
    result, text = bench.add(File([{**RUN_ROW, **change}]))
    assert (result["exit_code"], result["error"]["code"]) == (EXIT_REFUSED, "conflicts")
    (conflict,) = result["conflicts"]
    assert (conflict["fields"], conflict["second_name"]) == (fields, "RUN CMD(1)")
    assert conflict["reason"].startswith(reason)
    assert "C-more would add the tag RUN CMD(1) and use that one." in text
    for choice in conflict["choices"]:
        assert not ({".eap9", ".mgp"} - {bench.editor.screens_suffix}) & set(choice.split())
    assert bench.editor.writer in text or "write the" in text
    assert bench.tags_file.read_bytes() == before


@pytest.mark.parametrize("change", [{"Bit": 3}, {"Flag": 2}, {"ArrayEnd": 5}])
def test_the_same_bit_flag_or_array_is_the_same_tag(pack: Bench, change: dict[str, Any]) -> None:
    """The project and the file have the tag of the PLC in the same cells."""
    pack.db.tables["Tag"][-1].update(change)
    pack.pull()
    result, _ = pack.add(File([{**COUNT, **change}], WITH_PACK))
    assert result["ready"], result


def test_the_data_count_of_a_number(bench: Bench) -> None:
    """The EA9 editor ignores it, and C-more Micro adds a second tag."""
    result, _ = bench.add(File([{**RUN_ROW, "DataCount": 2}]))
    assert result["ready"] == (bench.editor == EA9)
    if bench.editor == MICRO:
        assert result["conflicts"][0]["fields"] == ["data_count"]


def test_the_cells_of_an_internal_tag_count(bench: Bench) -> None:
    """An empty cell and a cell without a value are the same."""
    page = _tag(30, 1, "PAGE", 1)
    bench.db.tables["Tag"].append({**page, "MemoryType": None, "Address": None})
    bench.pull()
    assert bench.add(File([page]))[0]["ready"]
    bench.db.tables["Tag"][-1].update(MemoryType="C", Address="7")
    bench.pull()
    (conflict,) = bench.add(File([page]))[0]["conflicts"]
    assert conflict["reason"] == "the same address, stored in another way"
    assert [text.partition(":")[0] for text in conflict["choices"]] == ["Keep both tags"]


def test_a_tag_of_another_plc_that_the_project_has(pack: Bench) -> None:
    result, _ = pack.add(File([COUNT], WITH_PACK))
    assert (result["ready"], result["notes"]) == (True, [])
    # Together with one of the CLICK. In C-more 9.03, the fakes have no RUN CMD.
    result, _ = pack.add(File([COUNT, _tag(2, 2, "NEW", 0, "C", "9")], WITH_PACK))
    assert result["counts"]["tags"] == {"add": 1, "waiting": 0, "unchanged": 1, "conflicts": 0}


def test_push_adds_a_tag_of_a_productivity(pack: Bench) -> None:
    new = _tag(21, 3, "TOTAL", 1, "S16", "000002")
    assert pack.add(File([COUNT, new], WITH_PACK))[0]["written"]
    pack.push()
    assert pack.add(File([COUNT, new], WITH_PACK))[0]["ready"]


@pytest.mark.parametrize("protocol", ADDRESSES)
def test_add_screens_can_run_again_before_and_after_a_push(pack: Bench, protocol: int) -> None:
    """The tags are in the cells that C-more stores, with a bit or a part."""
    devices = [*DEVICES, plc_row(3, "PACK", protocol, "192.0.2.10")]
    pack.db.tables["Device"] = [dict(row) for row in devices]
    pack.db.tables["Tag"] = [row for row in pack.db.tables["Tag"] if row["DeviceID"] != 3]
    pack.pull()
    ours = [
        _tag(
            20 + n,
            3,
            f"T{n}",
            list(T).index(row.data_type),
            row.cells.memory,
            row.cells.address,
            count=2 if row.data_type == T.ASCII_STRING else 1,
            Bit=row.cells.bit,
            Flag=row.cells.flag,
        )
        for n, row in enumerate(ADDRESSES[protocol])
    ]
    counts = {"add": 0, "waiting": 0, "unchanged": 0, "conflicts": 0}
    for step in ("add", "waiting", "unchanged"):
        result, text = pack.add(File(ours, devices))
        assert result["counts"]["tags"] == {**counts, step: len(ours)}, text
        if step == "waiting":
            pack.push()


def test_a_tag_in_cells_that_push_does_not_write(pack: Bench) -> None:
    """The text of these cells is `O0:0/03`. `push` would store `:0`, and the import would add a second tag."""
    devices = [*DEVICES, plc_row(3, "PACK", 407, "192.0.2.10")]
    pack.db.tables["Device"] = [dict(row) for row in devices]
    pack.db.tables["Tag"] = [row for row in pack.db.tables["Tag"] if row["DeviceID"] != 3]
    pack.pull()
    result, _ = pack.add(File([_tag(20, 3, "OUT", 0, "O", "0:0", Bit=3)], devices))
    (conflict,) = result["conflicts"]
    assert conflict["reason"].endswith("pycmore cannot store its address as your file does")


def test_a_tag_of_another_plc_that_the_project_lacks(logix: Bench) -> None:
    pack, new = logix, _tag(21, 3, "TOTAL", 1, "S16", "000002")
    before = pack.tags_file.read_bytes()
    result, _ = pack.add(File([COUNT, new], WITH_LOGIX))
    (conflict,) = result["conflicts"]
    assert conflict["code"] == "missing"
    assert conflict["reason"] == (
        "the project lacks it, and pycmore cannot add or change a tag of the PLC 'PACK', because it does not know "
        "the addresses of the protocol 409"
    )
    assert conflict["choices"] == [
        "Add the tag of your file in the Tag Name Database of C-more, with the device PACK. Then run "
        f"pycmore pull {pack.workspace}."
    ]
    assert pack.tags_file.read_bytes() == before
    pack.db.tables["Tag"].append({**new, "TagID": new["TagID"] + pack.editor.user_tag_ids.start})
    pack.pull()
    assert pack.add(File([COUNT, new], WITH_LOGIX))[0]["ready"]


def test_a_tag_of_another_plc_with_another_address(logix: Bench) -> None:
    pack = logix
    result, text = pack.add(File([{**COUNT, "Address": "000009"}], WITH_LOGIX))
    (conflict,) = result["conflicts"]
    assert (conflict["fields"], conflict["second_name"]) == (["address"], "COUNT(1)")
    keep, change, both = conflict["choices"]
    assert keep == (
        "Keep the project's tag: in your code, set address='S16000001'. "
        f"Pass workspace={str(pack.workspace)!r} to {pack.editor.writer} and write the "
        f"{pack.editor.screens_suffix} file again."
    )
    assert change.startswith("Change the project's tag: in C-more, give the tag the values of")
    assert both.startswith(
        "Keep both tags: add your tag on the PLC PACK in C-more, under a name that"
    )
    assert "Nobody has tested" not in text


def test_another_split_of_the_same_address(pack: Bench) -> None:
    """The text of both addresses is S16000001, and an import still adds a second tag."""
    result, _ = pack.add(File([{**COUNT, "MemoryType": "S160", "Address": "00001"}], WITH_PACK))
    (conflict,) = result["conflicts"]
    assert conflict["reason"] == "the same address, stored in another way"
    assert conflict["second_name"] == "COUNT(1)"
    assert conflict["choices"][0].startswith(
        "Keep the project's tag, with the address as the project stores it. Pass workspace="
    )


@pytest.mark.parametrize(
    ("row", "code", "reason", "choice"),
    [
        (
            plc_row(66, "PACK", PACK, "192.0.2.10"),
            "device",
            "the Productivity PACK has the number 66 in the file and 3 in the project. C-more finds the tags by this "
            "number",
            "Use the Productivity PACK of the project. Pass workspace=",
        ),
        (
            plc_row(3, "Pack", PACK, "192.0.2.10"),
            "device",
            "your file has the Productivity as Pack, and the project has it as PACK",
            "Write the name as the project has it: in your code, put the tag on the Productivity PACK (device=Device(",
        ),
        (
            plc_row(3, "PACK", PACK, "192.0.2.20"),
            "device",
            "the Productivity PACK has the IP address 192.0.2.20 in the file, and the Productivity PACK of the "
            "project has 192.0.2.10. An import keeps the IP address of the project, so your screens would run that "
            "machine",
            'Correct the address in your code: make the tag with Device("productivity", "PACK", ip="192.0.2.10"). Pass',
        ),
        (
            plc_row(3, "PACK", 111, "192.0.2.10"),
            "device",
            "PACK is another kind of PLC in the project",
            "Add your PLC in C-more, on Ethernet. Give the PLC a name that the project does not have.",
        ),
        (
            plc_row(4, "MILL", 111, "192.0.2.10"),
            "device",
            "the project has no PLC MILL. The address in your file, 192.0.2.10, is that of the Productivity PACK",
            "Add the PLC MILL in C-more, on Ethernet. Then run",
        ),
    ],
)  # fmt: skip
def test_the_plc_must_be_the_one_of_the_project(
    pack: Bench, row: dict[str, Any], code: str, reason: str, choice: str
) -> None:
    result, _ = pack.add(File([{**COUNT, "DeviceID": row["DeviceID"]}], [*DEVICES, row]))
    (conflict,) = result["conflicts"]
    assert (conflict["code"], conflict["reason"]) == (code, reason)
    assert conflict["choices"][0].startswith(choice)
    assert not result["written"]


def test_a_plc_that_the_project_lacks(pack: Bench) -> None:
    mill = plc_row(66, "MILL", 111, "192.0.2.30")
    result, _ = pack.add(File([_tag(21, 66, "V", 1, "V", "2000")], [*DEVICES, mill]))
    (conflict,) = result["conflicts"]
    assert conflict["reason"] == "the project has no PLC MILL"
    (add,) = conflict["choices"]
    assert add.startswith("Add the PLC MILL in C-more, on Ethernet. Also add the tag of your file")


def test_a_click_with_the_number_of_another_plc(tmp_path: Path) -> None:
    """An import finds only the number, so it would put a lamp for the CLICK on the other PLC."""

    def change(tables: dict[str, Any]) -> None:
        tables["Device"] = [DEVICES[0], plc_row(2, "PACK", PACK)]

    bench = Bench(tmp_path, EA9, change)
    result, text = bench.add()
    (conflict,) = result["conflicts"]
    assert conflict["second_name"] is None
    assert conflict["reason"] == "the project has no CLICK DEV001"
    assert "Nobody has tested" not in text


def test_serial_clicks(bench: Bench) -> None:
    serial = [DEVICES[0], plc_row(2, "DEV001", 107, Port=1)]
    bench.db.tables["Device"] = serial
    bench.pull()
    result, _ = bench.add(File([RUN_ROW, _tag(2, 2, "NEW", 0, "C", "9")], serial))
    assert result["written"]
    bench.push()
    assert bench.add(File([RUN_ROW, _tag(2, 2, "NEW", 0, "C", "9")], serial))[0]["ready"]


def test_a_tag_that_push_refuses_does_not_go_into_tags_csv(tmp_path: Path) -> None:
    """A file with the tags of an old project can have an address that pycmore does not know."""
    bench = Bench(tmp_path, MICRO, nothing)
    result, _ = bench.add(File([_tag(2, 2, "ODD", 1, "ZZ", "9")]))
    (conflict,) = result["conflicts"]
    assert conflict["reason"].startswith("the project lacks it, and pycmore cannot add it: ")
    assert conflict["choices"][0].startswith("Add the tag of your file in the Tag Name Database")
    assert not result["written"]


def test_a_name_with_small_letters_in_a_micro_project(tmp_path: Path) -> None:
    """`write_micro` writes capitals, so the code cannot have the name of the project."""

    def change(tables: dict[str, Any]) -> None:
        tables["Tag"][0]["TagName"] = "Run Cmd"

    result, _ = Bench(tmp_path, MICRO, change).add()
    (conflict,) = result["conflicts"]
    assert conflict["reason"] == "the project has the name as Run Cmd"
    assert [text.partition(":")[0] for text in conflict["choices"]] == [
        "Keep your spelling", "Keep both tags"
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("editor", "name", "parts"),
    [
        (MICRO, "pumps.eap9", ["is for C-more Micro", "write_micro('pumps.mgp', ...)"]),
        (EA9, "pumps.mgp", ["is for C-more EA9", "write_ea9('pumps.eap9', ...)", "write-script"]),
        (CM5, "pumps.mgp", ["is for C-more,", "write_ea9('pumps.eap9', ...)", "write-script"]),
        (CM5, "pumps.cmpv", ["the .eap9 file that write_ea9 wrote", "Run pycmore add-screens"]),
        (EA9, "pumps.cmpv", ["cannot import a .cmpv file", "Run pycmore add-screens"]),
    ],
)
def test_a_file_for_another_program(
    tmp_path: Path, editor: Editor, name: str, parts: list[str]
) -> None:
    bench = Bench(tmp_path, editor, nothing)
    path = tmp_path / name
    path.write_bytes(b"")
    code, result, _ = bench("add-screens", str(path), "DIR")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "file_kind")
    for part in parts:
        assert part in result["error"]["message"]


# Messages of C-more Micro.

IDLE = _message(5, "Full", TextForeColor=0, TextBackColor=12, TextSize=0)  # The project has it.
NEW = _message(9, "Empty", TextForeColor=0, TextBackColor=12, TextSize=3)


@pytest.fixture
def micro(tmp_path: Path) -> Bench:
    return Bench(tmp_path, MICRO, nothing)


def test_a_message_that_the_project_lacks_goes_into_messages_json(micro: Bench) -> None:
    result, text = micro.add(File(messages=[IDLE, NEW]))
    counts = {"add": 1, "waiting": 0, "unchanged": 1, "conflicts": 0}
    assert result["counts"]["messages"] == counts
    assert (result["written"], result["ready"]) == (True, False)
    assert "messages: 1 to add, 0 in messages.json and not pushed, 1 unchanged" in text
    messages = {each.number: each.texts[0] for each in read_workspace(micro.workspace).messages}
    assert messages == {5: "Full", 9: "Empty"}
    result, _ = micro.add(File(messages=[IDLE, NEW]))
    assert (result["waiting_messages"], result["ready"], result["written"]) == ([9], False, False)
    micro.push()
    result, text = micro.add(File(messages=[IDLE, NEW]))
    assert result["ready"], result
    assert "plant.mgp has every tag and every message of pumps.mgp, so you can import" in text
    assert "and nothing else" in text


def test_a_message_with_another_text_is_refused(micro: Bench) -> None:
    before = (micro.workspace / "messages.json").read_bytes()
    result, text = micro.add(File(messages=[{**IDLE, "String1": "Fill"}, NEW]))
    assert (result["exit_code"], result["error"]["code"]) == (EXIT_REFUSED, "conflicts")
    (conflict,) = result["message_conflicts"]
    assert conflict["number"] == 5
    assert (conflict["file"]["texts"], conflict["project"]["texts"]) == (["Fill"], ["Full"])
    assert text.startswith("1 message of pumps.mgp would show another text, so pycmore wrote")
    for part in (
        "  Message 5: the project has another text for this number.",
        "    pumps.mgp: 'Fill'",
        "    the project: 'Full'",
        "  - Keep the project's text: use it in the messages of write_micro, and write the .mgp file",
        "messages.json, give the message your text. Then run pycmore push",
        "  - Keep both: give your message a number that the project does not have",
    ):
        assert part in text
    assert (micro.workspace / "messages.json").read_bytes() == before


def test_a_change_in_messages_json_counts(micro: Bench) -> None:
    path = micro.workspace / "messages.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Full", "Fill"), encoding="utf-8")
    fill = {**IDLE, "String1": "Fill"}
    assert micro.add(File(messages=[fill]))[0]["waiting_messages"] == [5]
    result, text = micro.add(File(messages=[IDLE]))
    (conflict,) = result["message_conflicts"]
    assert conflict["workspace"]["texts"] == ["Fill"]
    assert "messages.json, not pushed: 'Fill'" in text
    micro.push()
    assert micro.add(File(messages=[fill]))[0]["ready"]


def test_another_look_of_a_message_is_a_note(micro: Bench) -> None:
    result, _ = micro.add(File(messages=[{**IDLE, "TextForeColor": 3}]))
    assert result["ready"]
    assert result["notes"] == [
        "The message 5 of the project has the same text, but another color, size or sound. Your screens show the "
        "text as the project has it."
    ]


def test_the_alarms_of_the_file_are_a_note(micro: Bench) -> None:
    result, _ = micro.add(File(alarm=True))
    assert result["ready"]
    assert result["notes"] == [
        "pumps.mgp has 1 alarm. The import leaves them out. Write them into the saved project with pycmore push "
        "--alarms, or type them in C-more Micro, in Setup > Alarm Control Setup."
    ]


def test_a_message_that_pycmore_cannot_read_is_refused(micro: Bench) -> None:
    result, _ = micro.add(File(messages=[{**IDLE, "MsgID": 6}]))
    (conflict,) = result["message_conflicts"]
    assert conflict["reason"].startswith("pycmore cannot compare the project's message, because ")
    assert conflict["project"] is None


# Panels, screens and sheets.


@pytest.mark.parametrize(("panel", "size"), [(20, "480 x 272"), (21, "272 x 480")])
def test_a_micro_file_says_its_panel(micro: Bench, panel: int, size: str) -> None:
    result, text = micro.add(File(panel=panel))
    assert result["panel"] is None
    assert f"pumps.mgp is for a panel of {size} pixels. Check the panel, because C-more Mi" in text
    assert "so you can import after you have checked the panel:" in text


class Measured(ProgramSystem):
    """The EA9 editor with a frame of 2 pixels and scroll bars of 17 around the view of the screen."""

    def client_area(self, hwnd: int) -> tuple[int, int, int, int] | None:
        assert hwnd == self.mdi[2].hwnd
        return (102, 102, 1102, 802)


@pytest.mark.parametrize(
    ("shown", "size"), [((800, 480), (800, 480)), ((1024, 768), None), ((700, 420), None)]
)
def test_the_size_of_the_screen_in_the_ea9_editor(
    tmp_path: Path, shown: tuple[int, int], size: tuple[int, int] | None
) -> None:
    bench = Bench(tmp_path, EA9, nothing)
    system = Measured(tmp_path / "ea9", EA9)
    system.mdi[2] = Control(0x3002, 0x3001, "AfxFrameOrView100u", True, True, (100, 100, 1121, 821))
    inner = picture(min(shown[0], 1000), min(shown[1], 700), (1000, 700))
    frame, bar = bytes([1, 2, 3, 255]) * 2, bytes([9, 9, 9, 255]) * 19
    rows = [inner.bgra[y * 4000 : (y + 1) * 4000] for y in range(700)]
    blank = bytes([5, 5, 5, 255]) * 1021
    pixels = blank * 2 + b"".join(frame + row + bar for row in rows) + blank * 19
    system.capture_result = replace(inner, width=1021, height=721, bgra=pixels)
    bench.system = system
    result, _ = bench.add()
    assert result["panel"] == (size and {"width": size[0], "height": size[1]})


def test_a_screen_number_that_the_project_uses_is_the_first_step(bench: Bench) -> None:
    (bench.folder / "Scr8.tmp").write_bytes(b"")
    new = _tag(2, 2, "NEW", 0, "C", "9")
    for file, second in ((File(), "Save the project"), (File([RUN_ROW, new]), "Run pycmore push")):
        assert (
            "\nThe project seems to use these screen numbers" in bench.add(file)[1]
            or not file.tags[1:]
        )
        result, text = bench.add(file)  # The first run wrote the missing tag.
        (note,) = result["notes"]
        assert note.startswith("The project seems to use these screen numbers of your file: 8. ")
        assert note.endswith("or delete the old screens. If you deleted them already, go on.")
        assert "you can import" not in text
        assert text.count(note) == 1 and f"  1. {note}\n  2. {second}" in text
    # A refusal has no steps.
    result, text = bench.add(File([{**RUN_ROW, "Address": "2"}]))
    assert result["notes"] == [note] and note in text


def test_a_tag_that_only_an_import_can_add(logix: Bench) -> None:
    """The heading says that pycmore cannot add the tags, and the text names both ways."""
    new = [_tag(20 + n, 3, f"N{n}", 1, "S16", f"00000{n}") for n in (4, 5, 6)]
    pack = logix
    result, text = pack.add(File([COUNT, *new], WITH_LOGIX))
    name = pack.file.name
    assert text.startswith(f"pycmore cannot add 3 tags of {name}, so pycmore wrote nothing.")
    assert "go wrong" not in text
    assert (
        "  - Add the tag of your file in the Tag Name Database of C-more, with the device" in text
    )
    way = "Or import the screens without add-screens. The import adds these tags on the PLC that"
    assert f"{way} your file names:\n    1. Save the project in C-more.\n    2. " in text
    # If something else goes wrong, an import is no way out.
    bad = {**COUNT, "Address": "000009"}
    text = pack.add(File([bad, *new], WITH_LOGIX))[1]
    assert f"1 tag of {name} would go wrong in an import and pycmore cannot add 3 tags of" in text
    assert way not in text


def test_a_tag_past_the_limits_of_a_micro_is_not_added(micro: Bench) -> None:
    micro.db.tables["Tag"].append(_tag(30, 2, "LONG", 8, "TXT", "5", count=60))
    micro.pull()
    before = micro.tags_file.read_bytes()
    long, text = _tag(2, 2, "N" * 60, 0, "C", "9"), _tag(3, 2, "NAME", 8, "TXT", "1", count=60)
    result, _ = micro.add(File([long, text]))
    assert [each["code"] for each in result["conflicts"]] == ["missing", "missing"]
    assert ["at most 40" in each["reason"] or "is 40" in each["reason"] for each in result["conflicts"]] == [True] * 2  # fmt: skip
    for each in result["conflicts"]:
        assert each["choices"] == ["Correct the tag in your code. Then write the .mgp file again."]
    assert micro.tags_file.read_bytes() == before
    assert not any("without add-screens" in line for line in result["error"]["details"])
    # `write_micro` refuses a string of 60 also if the project has it.
    result, _ = micro.add(File([_tag(3, 2, "LONG", 8, "TXT", "5", count=40)]))
    assert [each.partition(":")[0] for each in result["conflicts"][0]["choices"]] == [
        "Change the project's tag", "Keep both tags"
    ]  # fmt: skip


def test_two_spellings_of_an_address_of_a_productivity(pack: Bench) -> None:
    pack.db.tables["Tag"][-1]["Address"] = "1"
    pack.pull()
    (conflict,) = pack.add(File([COUNT], WITH_PACK))[0]["conflicts"]
    assert conflict["reason"] == "the same address, written in another way"


def test_a_serial_productivity_beside_one_on_ethernet(tmp_path: Path) -> None:
    """The number and the driver are those of DRYER. But the project has two Productivity PLCs."""

    def change(tables: dict[str, Any]) -> None:
        dryer = plc_row(3, "DRYER", 201, Port=1)
        tables["Device"] = [*DEVICES, dryer, plc_row(4, "PACK", PACK)]
        tables["Tag"].append(dict(COUNT))

    bench = Bench(tmp_path, EA9, change)
    oven = plc_row(3, "OVEN", 201, Port=1)
    (conflict,) = bench.add(File([COUNT], [DEVICES[0], oven]))[0]["conflicts"]
    assert conflict["reason"] == (
        "the project has no Productivity OVEN. It has the Productivity DRYER and the Productivity PACK"
    )


def test_a_recipe_sheet_with_a_taken_name_in_the_ea9_editor(tmp_path: Path) -> None:
    bench = Bench(tmp_path, EA9, nothing)
    (bench.folder / "Recipe").mkdir()
    sheet = bench.folder / "Recipe" / "Drinks.csv"
    sheet.write_bytes(f"\ufeff{DRINKS}".encode("utf-16-le"))
    assert bench.add(File(sheets={"Drinks": DRINKS}))[0]["notes"] == []
    result, _ = bench.add(File(sheets={"Drinks": DRINKS.replace("140", "141")}))
    assert result["ready"]
    assert result["notes"] == [
        "The project has another recipe sheet Drinks. The import adds yours as Drinks(1), and your buttons use that "
        "one."
    ]
    result, text = bench.add(File(sheets={"DRINKS": DRINKS}))
    assert result["exit_code"] == EXIT_REFUSED
    assert "give your sheet the name as the project has it" in text


def test_the_edits_of_the_workspace_are_kept(micro: Bench) -> None:
    mine = Tag("MINE", T.DISCRETE, "C77", Device("click"))
    (micro.workspace / "messages.json").unlink()
    result, _ = micro.add()
    assert result["error"]["code"] == "workspace"
    micro.pull("--force")
    write_tags_csv(micro.tags_file, {**read_tags_csv(micro.tags_file), "MINE": mine})
    result, _ = micro.add(File([RUN_ROW, _tag(2, 2, "NEW", 0, "C", "9")], messages=[NEW]))
    assert result["written"], result
    assert {"MINE", "NEW"} <= read_tags_csv(micro.tags_file).keys()


@pytest.mark.skipif(sys.platform != "win32", reason="write_micro needs Jet for tags")
def test_read_source_reads_what_write_micro_wrote(tmp_path: Path) -> None:
    from pycmore.screens import (
        PANEL_EA3_6IN,
        MicroAlarm,
        Panel,
        Screen,
        lamp,
        row,
        when,
        write_micro,
    )

    path, tags = tmp_path / "a.mgp", [RUN, Tag("PAGE", T.SIGNED_INT_16)]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with Panel(PANEL_EA3_6IN.portrait, tags=tags) as hmi, Screen(3, "Main"), row():
            lamp("Run", tag="RUN CMD")
        alarms = [MicroAlarm("Stop", when("RUN CMD", "==", 1))]
        write_micro(path, hmi, tags, messages={4: "Idle"}, alarms=alarms)
    source = read_source(path)
    assert source.tags == {tag.tag_name: tag for tag in tags}
    assert (source.panel, source.alarms) == ((240, 320), 1)
    assert {n: m.texts[0] for n, m in source.messages.items()} == {4: "Idle"}
    assert source.cells["RUN CMD"].memory == "C"
