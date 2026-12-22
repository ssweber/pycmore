"""Unit tests of `pycmore add-screens`, with fakes of EA-PGM and of the databases.

tests/test_cli_add_screens_live.py runs the command and the import that follows it in EA-PGM.
"""

from __future__ import annotations

import gzip
import io
import json
import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import EXIT_DATABASE, EXIT_OK, EXIT_REFUSED, Env, main
from pycmore.ea9 import project as ea9_project
from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._records import ObjectRecord, format_screen, parse_screen
from pycmore.ea9._source import read_source
from pycmore.live._cmore import StepTimes
from pycmore.live._jet import JetError
from pycmore.live._project import DATA_TYPES, insert_tag
from pycmore.live._win32 import Capture
from pycmore.tags import Tag, TagDataType, read_tags_csv, write_tags_csv
from tests.live_fakes import FakeDatabase, FakeSystem, _tag, project_tables

T = TagDataType
BASE = Path(ea9_project.__file__).with_name("base_t7cl.eap9.gz")
FAST = StepTimes(open_timeout=0.05, close_timeout=0.05, grace=0.02, poll=0.001)


def click(name: str, address: str, data_type: TagDataType = T.DISCRETE, count: int = 1) -> Tag:
    return Tag(name, data_type, address, "DEV001", 113, data_count=count)


BIT = click('Bit "Q"', "C3")  # The project has this tag.


def write_screens(
    path: Path,
    tags: list[Tag],
    rect: tuple[int, int, int, int] = (0, 0, 800, 480),
    titles: tuple[str, ...] = ("Pump 1", "Pump 2"),
) -> None:
    """Write an `.eap9` with *tags* and a screen for each of *titles*, numbered from 1.

    The first screen has an object with the rectangle *rect*, and the others have a small one.

    The section of the database holds the rows as `FakeDatabase` reads them, so this works without
    Jet."""
    base = parse_container(gzip.decompress(BASE.read_bytes()))
    rows = [_tag(30001, 1, "SYS Run", 0)]
    for number, tag in enumerate(tags, 1):
        row = insert_tag(number, 1 if tag.is_internal else 2, tag, 1)
        rows.append({name: param.value for name, param in row.values.items()})
    tables = {"Device": project_tables()["Device"], "Tag": rows}
    sections = list(base.sections)
    head = sections[6]
    assert head is not None
    sections[6] = head[:48] + json.dumps(tables).encode()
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
        (click("Bit of word", "DS9", T.SIGNED_INT_16), "left_out", [], "uses a bit of a word"),
    ],
)
def test_a_tag_that_c_more_would_add_again_is_refused(
    bench: Bench, tag: Tag, code: str, fields: list[str], reason: str
) -> None:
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
        "The project: change the tag in your code",
        "The project: use the name Speed SP in your code",
        "Your code: give the tag in",
        "Both tags: give the tag in your code a name that the project does not have",
        "Your screens need 1024 x 600 pixels, but the panel of plant.cmpv has 800 x 480.",
    ):
        assert part in text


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
    assert read_tags_csv(bench.tags_file)["Pump1_Cmd"].device_name == "Mixer"
    (note,) = result["notes"]
    assert "The project has no device DEV001, so the import adds a CLICK with that name." in note


def add_click(bench: Bench, name: str, number: int) -> None:
    bench.db.tables["Device"].append({"DeviceID": number, "DeviceName": name, "Protocol": 113})


def test_the_click_that_an_import_left_behind_does_not_get_the_tags(bench: Bench) -> None:
    bench.db.tables["Device"][1]["DeviceName"] = "Mixer"
    add_click(bench, "DEV001", 3)
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    result = bench.add_json([BIT, click("Pump1_Cmd", "C150")])
    assert result["counts"]["tags"]["unchanged"] == 1
    assert read_tags_csv(bench.tags_file)["Pump1_Cmd"].device_name == "Mixer"
    assert result["notes"] == []


def test_a_tag_on_a_click_with_another_device_id_is_refused(bench: Bench) -> None:
    add_click(bench, "PLC9", 3)
    bench.db.tables["Tag"].append(_tag(10020, 3, "Device bit", 0, "C", "310"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([click("Device bit", "C310")])["conflicts"]
    assert (conflict["code"], conflict["fields"]) == ("different", ["device_name"])
    assert conflict["reason"] == "another device. An import can use only the tags of DEV001"
    assert conflict["second_name"] == "Device bit(1)"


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
    assert [c.split(",")[0] for c in conflict["choices"]] == [
        "An import cannot use the tags of another CLICK or PLC. To import the screens all the same"
    ]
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
        (click("BIT OF WORD", "DS9", T.SIGNED_INT_16), "left_out"),
    ],
)
def test_a_name_that_nobody_can_rename_gets_only_the_choice_in_the_code(
    bench: Bench, tag: Tag, code: str
) -> None:
    (conflict,) = bench.add_json([tag])["conflicts"]
    assert (conflict["code"], conflict["second_name"]) == (code, None)
    (choice,) = conflict["choices"]
    assert choice.startswith("Both tags: give the tag in your code a name")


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


def rename_in_cmore(bench: Bench, table: str, column: str, old: str, new: str) -> None:
    row = next(r for r in bench.db.tables[table] if r[column] == old)
    row[column] = new
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK


def edit_and_push(bench: Bench, tag: Tag) -> None:
    bench.edit(lambda tags: tags.update({tag.tag_name: tag}))
    code, text = bench.run("push", bench.workspace)
    assert code == EXIT_OK, text


SLOW = click("Speed SP", "DS7", T.BCD_INT_16)


def change_the_type_in_cmore(bench: Bench) -> None:
    """Push the type of a tag that the project uses, which push refuses. Then do as the text says."""
    row = next(r for r in bench.db.tables["Tag"] if r["TagName"] == "Speed SP")
    row["Ref"] = 1
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    bench.edit(lambda tags: tags.update({"Speed SP": SLOW}))
    code, text = bench.run("push", bench.workspace)
    assert code == EXIT_REFUSED and "Change it in C-more." in text
    row["DataType"] = DATA_TYPES.index(T.BCD_INT_16)
    assert bench.run("pull", bench.workspace)[0] == EXIT_REFUSED
    assert bench.run("pull", bench.workspace, "--force")[0] == EXIT_OK


NEW = click("New", "C500")
MOVED = click('Bit "Q"', "C4")
DEVICE = ("Device", "DeviceName")


@pytest.mark.parametrize(
    ("devices", "tag", "start", "carry_out", "then"),
    [
        ({}, MOVED, "The project: change", None, BIT),
        ({}, MOVED, "Your code: give", lambda b: edit_and_push(b, MOVED), MOVED),
        ({}, MOVED, "Both tags: give", None, click("Other", "C4")),
        ({}, click('BIT "Q"', "C3"), 'The project: use the name Bit "Q"', None, BIT),
        ({}, SLOW, "Your code: give", change_the_type_in_cmore, SLOW),
        (
            {},
            click('BIT "Q"', "C3"),
            'Your spelling: rename Bit "Q" to BIT "Q" in C-more',
            lambda b: rename_in_cmore(b, "Tag", "TagName", 'Bit "Q"', 'BIT "Q"'),
            click('BIT "Q"', "C3"),
        ),
        (
            {"Mixer": (2, 113), "Tank": (3, 113)},
            NEW,
            "An import can use only the tags of Mixer.",
            lambda b: edit_and_push(b, replace(NEW, device_name="Mixer")),
            NEW,
        ),
        (
            {"Mixer": (2, 113), "DEV001": (3, 5)},
            NEW,
            "Rename the device DEV001 in C-more",
            lambda b: rename_in_cmore(b, *DEVICE, "DEV001", "KOYO"),
            NEW,
        ),
        (
            {"Mixer": (3, 113)},
            NEW,
            "An import cannot use the tags of another CLICK or PLC.",
            None,
            Tag("Other", T.DISCRETE),
        ),
    ],
)
def test_each_choice_can_be_carried_out(
    bench: Bench,
    devices: dict[str, tuple[int, int]],
    tag: Tag,
    start: str,
    carry_out: Callable[[Bench], None] | None,
    then: Tag,
) -> None:
    tables = bench.db.tables
    if devices:
        tables["Device"] = tables["Device"][:1]
        for name, (number, protocol) in devices.items():
            add_click(bench, name, number)
            tables["Device"][-1]["Protocol"] = protocol
        tables["Tag"] = [row for row in tables["Tag"] if row["DeviceID"] == 1]
        tables["Tag"] += [_tag(10020 + n, n, f"On {n}", 0, "C", "7") for n, _ in devices.values()]
        for name in ("Alarm", "AlarmEventTag", "AlarmActionAlarm"):
            tables[name] = []
        assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([tag])["conflicts"]
    assert any(choice.startswith(start) for choice in conflict["choices"]), conflict["choices"]
    if carry_out:
        carry_out(bench)
    result = bench.add_json([then])
    assert result["exit_code"] == EXIT_OK, result


def test_an_edit_that_waits_for_a_push_gets_its_own_choices(bench: Bench) -> None:
    """C-more has C3, tags.csv has C4 and the file has C3."""
    bench.edit(lambda tags: tags.update({'Bit "Q"': MOVED}))
    (conflict,) = bench.add_json([BIT])["conflicts"]
    match, drop, rename = conflict["choices"]
    assert match.startswith("tags.csv: change the tag in your code to match ")
    assert drop.startswith("The project: give the tag in ")
    assert rename.startswith("Both tags:")
    assert bench.add_json([MOVED])["exit_code"] == EXIT_OK
    bench.edit(lambda tags: tags.update({'Bit "Q"': BIT}))
    assert bench.add_json([BIT])["ready"]


def test_a_device_is_not_to_be_renamed_if_the_project_has_no_click(bench: Bench) -> None:
    bench.db.tables["Device"][1]["Protocol"] = 5
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([NEW])["conflicts"]
    (choice,) = conflict["choices"]
    assert choice.startswith("An import cannot use the tags of another CLICK or PLC.")


def test_nobody_can_rename_a_system_tag(bench: Bench) -> None:
    bench.db.tables["Tag"].append(_tag(10020, 2, "sys run", 0, "C", "9"))
    assert bench.run("pull", bench.workspace)[0] == EXIT_OK
    (conflict,) = bench.add_json([click("sys run", "C9")])["conflicts"]
    (choice,) = conflict["choices"]
    assert choice.startswith("Both tags:")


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
                "screens do not use it."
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
