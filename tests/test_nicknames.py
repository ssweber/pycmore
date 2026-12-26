"""Unit tests of `pycmore add-nicknames`, with the fakes of tests/live_fakes.py.

Each test writes its nickname CSV with pyclickplc's `write_csv`. The exceptions are the tests
of files that `write_csv` refuses to write.
"""

from __future__ import annotations

import io
import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

pyclickplc = pytest.importorskip("pyclickplc")

from pycmore.cli import EXIT_OK, EXIT_REFUSED, EXIT_USAGE, Env, main  # noqa: E402
from pycmore.events import AlarmAction, Event, TagTrigger  # noqa: E402
from pycmore.tags import Device, Tag, TagDataType, device_name, format_tags_csv, read_tags_csv  # noqa: E402

from .live_fakes import _tag  # noqa: E402
from .test_cli import Run  # noqa: E402

FULL_EXPORT = Path(__file__).parent / "fixtures" / "click" / "NicknameExportTxtSpecials.csv"

# The CLICK tags of the fake project: Bit "Q" C3, Timer Done T4, Ctr Done CT5, Speed SP DS7.


class Nicknames(Run):
    """Runs `add-nicknames` on a workspace that `pull` wrote."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.csv = tmp_path / "nicknames.csv"
        self.ws = str(self.workspace)

    @property
    def tags_file(self) -> Path:
        return self.workspace / "tags.csv"

    def tags(self) -> dict[str, Tag]:
        return read_tags_csv(self.tags_file)

    def pull(self) -> None:
        code, result = self("pull", self.ws)
        assert code == EXIT_OK, result

    def write(self, *pairs: tuple[str, str]) -> None:
        """Write the nickname CSV for *pairs* of nickname and address."""
        records = [
            pyclickplc.AddressRecord.from_address(address, nickname=name, comment="a, comment")
            for name, address in pairs
        ]
        assert pyclickplc.write_csv(self.csv, records) == len(records)

    def add(self, *pairs: tuple[str, str], options: tuple[str, ...] = ()) -> dict[str, Any]:
        """Run the command for *pairs*, check that it succeeds and return its JSON."""
        self.write(*pairs)
        code, result = self("add-nicknames", str(self.csv), self.ws, *options)
        assert code == EXIT_OK, result
        return result

    def refuse(self, *options: str) -> dict[str, Any]:
        """Run the command, check that it refuses and writes nothing, and return its error."""
        before = self.tags_file.read_bytes() if self.tags_file.exists() else None
        code, result = self("add-nicknames", str(self.csv), self.ws, *options)
        assert code == EXIT_REFUSED, result
        assert (self.tags_file.read_bytes() if self.tags_file.exists() else None) == before
        return result["error"]


@pytest.fixture
def empty(tmp_path: Path) -> Nicknames:
    """Return a runner with no workspace yet."""
    return Nicknames(tmp_path)


@pytest.fixture
def nick(empty: Nicknames) -> Nicknames:
    """Return a runner with a pulled workspace."""
    empty.pull()
    return empty


def skipped(result: dict[str, Any]) -> list[tuple[str, str]]:
    return [(s["nickname"], s["code"]) for s in result["skipped"]]


def counts(result: dict[str, Any]) -> tuple[int, int, int, int]:
    c = result["counts"]["tags"]
    return c["add"], c["update"], c["unchanged"], c["skipped"]


def test_a_full_click_export_counts_the_system_nicknames(nick: Nicknames) -> None:
    nick.csv = FULL_EXPORT
    command = ("add-nicknames", str(nick.csv), nick.ws, "--dry-run")
    code, result = nick(*command)
    assert code == EXIT_OK, result
    assert result["counts"]["tags"]["system"] == 357
    assert len(result["changes"]) + len(result["skipped"]) == 15
    assert not [s for s in result["skipped"] if s["address"].startswith(("SC", "SD"))]
    lines = nick.text(*command)
    assert [line for line in lines if "system" in line] == [
        "left out: 357 system nicknames of CLICK"
    ]


def test_system_nicknames_are_left_out_before_the_check_for_repeats(nick: Nicknames) -> None:
    # A user gave C10 the name that CLICK gives SC1.
    nick.csv.write_text(
        "Address,Data Type,Nickname,Initial Value,Retentive,Address Comment\n"
        'C10,BIT,"_Always_ON",0,No,""\nSC1,BIT,"_Always_ON",0,No,""\n',
        encoding="utf-8",
    )
    code, result = nick("add-nicknames", str(nick.csv), nick.ws)
    assert code == EXIT_OK, result
    assert [c["key"] for c in result["changes"]] == ["_Always_ON"]
    assert result["counts"]["tags"]["system"] == 1


NEW = [
    ("Pump Run", "Y001"),
    ('Tank, "main"', "DF10"),
    ("Größe Ñandú", "TXT2"),
    ("007", "DS8"),
    ("A" * 24, "DD1"),
]


def test_new_nicknames_become_the_tags_of_the_click_preset(nick: Nicknames) -> None:
    before = nick.tags()
    result = nick.add(*NEW)
    assert counts(result) == (5, 0, 0, 0)
    assert (result["written"], result["device"]) == (True, "DEV001")
    after = nick.tags()
    assert list(after)[: len(before)] == list(before)
    assert {n: after[n] for n in before} == before
    assert [t for n, t in after.items() if n not in before] == [
        Tag("Pump Run", TagDataType.DISCRETE, "Y001", Device("click")),
        Tag("007", TagDataType.SIGNED_INT_16, "DS8", Device("click")),
        Tag("A" * 24, TagDataType.SIGNED_INT_32, "DD1", Device("click")),
        Tag('Tank, "main"', TagDataType.FLOATING_PT_32, "DF10", Device("click")),
        Tag("Größe Ñandú", TagDataType.ASCII_STRING, "TXT2", Device("click"), 40),
    ]


def test_diff_shows_exactly_the_added_tags_and_push_writes_them(nick: Nicknames) -> None:
    added = nick.add(*NEW)
    code, diff = nick("diff", nick.ws)
    assert code == EXIT_OK, diff
    assert diff["changes"] == added["changes"]
    assert {c["key"] for c in diff["changes"]} == {name for name, _ in NEW}
    assert all((c["kind"], c["action"]) == ("tag", "add") for c in diff["changes"])
    code, result = nick("push", nick.ws)
    assert code == EXIT_OK, result


def test_a_second_run_changes_nothing(nick: Nicknames) -> None:
    pairs = [*NEW, ("Speed SP", "DS70"), ("Renamed", "T4")]
    assert counts(nick.add(*pairs)) == (5, 1, 0, 1)
    content = nick.tags_file.read_bytes()
    result = nick.add(*pairs)
    assert counts(result) == (0, 0, 6, 1)
    assert (result["written"], result["changes"]) == (False, [])
    assert nick.tags_file.read_bytes() == content


def test_the_workspace_then_holds_unpushed_edits(nick: Nicknames) -> None:
    nick.add(("Pump Run", "Y001"))
    code, result = nick("pull", nick.ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "edited")
    assert "tags.csv" in result["error"]["message"]


def test_the_command_does_not_reach_cmore(nick: Nicknames) -> None:
    def fail(*_: Any) -> Any:
        raise AssertionError("add-nicknames reached C-more")

    nick.write(("Pump Run", "Y001"))
    out = io.StringIO()
    env = Env(system=fail, database=fail, out=out)
    assert main(["add-nicknames", str(nick.csv), nick.ws], env) == EXIT_OK, out.getvalue()


def test_a_tag_with_the_same_address_keeps_every_field(nick: Nicknames) -> None:
    # X1 and X001 are the same address. A DS address may also hold BCD.
    nick.edit(
        tags=[
            Tag("In", TagDataType.DISCRETE, "X1", Device("click"), retentive=True),
            Tag("Code", TagDataType.BCD_INT_16, "DS20", Device("click")),
            Tag("Text", TagDataType.ASCII_STRING, "TXT5", Device("click"), 12),
        ]
    )
    content = nick.tags_file.read_bytes()
    result = nick.add(("In", "X001"), ("Code", "DS20"), ("Text", "TXT5"), ("Ctr Done", "CT5"))
    assert counts(result) == (0, 0, 4, 0)
    assert nick.tags_file.read_bytes() == content


def test_a_moved_tag_gets_the_address_and_keeps_the_other_fields(nick: Nicknames) -> None:
    code = Tag("Code", TagDataType.BCD_INT_16, "DS20", Device("click"), retentive=True)
    nick.edit(tags=[code])
    result = nick.add(("Code", "DS21"), ("Ctr Done", "CT6"))
    assert counts(result) == (0, 2, 0, 0)
    fields = {c["key"]: c["fields"] for c in result["changes"]}
    assert fields["Code"] == [{"field": "address", "old": "DS20", "new": "DS21"}]
    assert nick.tags()["Code"] == replace(code, address="DS21")
    assert nick.tags()["Ctr Done"].address == "CT6"


def test_a_move_to_a_bank_of_another_type_changes_the_type(nick: Nicknames) -> None:
    result = nick.add(("Timer Done", "T4"), ("Ctr Done", "TXT9"))
    assert [f["field"] for f in result["changes"][0]["fields"]] == [
        "data_type",
        "address",
        "data_count",
    ]
    assert nick.tags()["Ctr Done"] == Tag(
        "Ctr Done", TagDataType.ASCII_STRING, "TXT9", Device("click"), 40
    )
    code, diff = nick("diff", nick.ws)
    assert code == EXIT_OK, diff


@pytest.mark.parametrize(
    ("data_type", "old", "new", "fits"),
    [
        (TagDataType.DISCRETE, "CT9", "C70", True),
        (TagDataType.SIGNED_INT_16, "DS30", "TD3", True),
        (TagDataType.BCD_INT_16, "DS30", "TD3", False),
    ],
)
def test_a_move_to_another_bank_keeps_a_type_that_fits(
    nick: Nicknames, data_type: TagDataType, old: str, new: str, fits: bool
) -> None:
    tag = Tag("Mover", data_type, old, Device("click"), retentive=True)
    nick.edit(tags=[tag])
    result = nick.add(("Mover", new))
    if fits:
        assert result["changes"][0]["fields"] == [{"field": "address", "old": old, "new": new}]
        assert nick.tags()["Mover"] == replace(tag, address=new)
    else:
        # The preset has shown no type for TD, so the tag cannot get one.
        assert skipped(result) == [("Mover", "invalid")]
        assert nick.tags()["Mover"] == tag
    assert nick("diff", nick.ws)[0] == EXIT_OK


def test_a_type_change_of_a_used_tag_is_skipped(nick: Nicknames) -> None:
    # The project's events and `Ref` use the first three tags. An event of the workspace
    # that is not in the project yet uses the last one.
    tag = Tag("Level", TagDataType.DISCRETE, "C50", Device("click"))
    event = Event(9, "Level", TagTrigger("Level"), (AlarmAction(("Level",)),))
    nick.edit(tags=[tag], events=[event])
    before = nick.tags()
    result = nick.add(
        ("Speed SP", "C70"), ("Timer Done", "DS71"), ('Bit "Q"', "DS72"), ("Level", "DS50")
    )
    assert {code for _, code in skipped(result)} == {"type_in_use"}
    assert (len(result["skipped"]), result["written"]) == (4, False)
    assert nick.tags() == before


def test_two_tags_can_trade_addresses_and_a_new_tag_can_use_a_free_one(nick: Nicknames) -> None:
    a = Tag("A", TagDataType.DISCRETE, "C10", Device("click"))
    nick.edit(tags=[a, replace(a, tag_name="B", address="C11")])
    result = nick.add(("A", "C11"), ("B", "C10"), ('Bit "Q"', "C4"), ("New", "C3"))
    assert counts(result) == (1, 3, 0, 0)
    assert all(c["notes"] == [] for c in result["changes"])
    addresses = {n: t.address for n, t in nick.tags().items()}
    assert (addresses["A"], addresses["B"], addresses["New"]) == ("C11", "C10", "C3")


def test_a_move_to_the_address_of_another_tag_says_so(nick: Nicknames) -> None:
    result = nick.add(("Ctr Done", "C3"))
    assert result["changes"][0]["notes"] == ["C3 is also the address of 'Bit \"Q\"'."]


def test_a_probable_rename_adds_nothing_and_names_both(nick: Nicknames) -> None:
    result = nick.add(("Timer Finished", "T4"), ("Pump Run", "Y001"))
    assert counts(result) == (1, 0, 0, 1)
    (entry,) = result["skipped"]
    assert (entry["code"], entry["tags"]) == ("renamed", ["Timer Done"])
    assert "Did you rename it to 'Timer Finished' in CLICK?" in entry["reason"]
    assert "Timer Finished" not in nick.tags() and nick.tags()["Timer Done"].address == "T4"


def test_the_advice_for_a_rename_works_in_its_order(nick: Nicknames) -> None:
    pairs = (("Timer Finished", "T4"), ("Pump Run", "Y001"))
    reason = nick.add(*pairs)["skipped"][0]["reason"]
    assert "push your edits, rename the tag in C-more, then pull again" in reason
    code, result = nick("push", nick.ws)
    assert code == EXIT_OK, result
    (row,) = [r for r in nick.db.tables["Tag"] if r["TagName"] == "Timer Done"]
    row["TagName"] = "Timer Finished"
    nick.pull()
    assert counts(nick.add(*pairs)) == (0, 0, 2, 0)


def test_a_nickname_at_the_address_of_a_move_that_was_skipped(nick: Nicknames) -> None:
    result = nick.add(("Timer Done", "SC1"), ("Other", "T4"))
    assert sorted(skipped(result)) == [("Other", "address_in_use"), ("Timer Done", "invalid")]
    (reason,) = [s["reason"] for s in result["skipped"] if s["nickname"] == "Other"]
    assert "The CSV has 'Timer Done' at SC1" in reason and "rename" not in reason


def test_the_address_of_a_tag_that_only_the_project_has(nick: Nicknames) -> None:
    tags = nick.tags()
    del tags["Ctr Done"], tags["Timer Done"]
    nick.tags_file.write_bytes(format_tags_csv(tags).encode("cp1252"))
    result = nick.add(("New", "T4"), ('Bit "Q"', "CT5"))
    assert skipped(result) == [("New", "not_in_workspace")]
    assert "T4 is the address of 'Timer Done'" in result["skipped"][0]["reason"]
    assert result["changes"][0]["notes"] == ["CT5 is also the address of 'Ctr Done'."]


def test_names_that_differ_only_in_case_are_skipped(nick: Nicknames) -> None:
    result = nick.add(
        ("SPEED SP", "DS7"), ("sys run", "C60"), ("Valve", "C61"), ("VALVE", "C62"), ("Ok", "C63")
    )
    assert sorted(skipped(result)) == [
        ("SPEED SP", "case"),
        ("VALVE", "case"),
        ("Valve", "case"),
        ("sys run", "case"),
    ]
    assert [c["key"] for c in result["changes"]] == ["Ok"]
    assert nick("diff", nick.ws)[0] == EXIT_OK


def test_names_that_the_project_has_outside_the_workspace_are_skipped(nick: Nicknames) -> None:
    nick.db.tables["Tag"].append(_tag(10018, 2, "Odd", 99, "DS", "9"))
    nick("pull", nick.ws)
    tags = nick.tags()
    del tags["Speed SP"]
    nick.tags_file.write_bytes(format_tags_csv(tags).encode("cp1252"))
    result = nick.add(("SYS Run", "C60"), ("Odd", "DS9"), ("Speed SP", "DS7"))
    assert {code for _, code in skipped(result)} == {"not_in_workspace"}
    reasons = {s["nickname"]: s["reason"] for s in result["skipped"]}
    assert "its DataType 99 is not one" in reasons["Odd"]
    assert "system tag" in reasons["SYS Run"]
    assert len(reasons) == 3


def test_a_bank_that_the_preset_has_not_shown_is_skipped(nick: Nicknames) -> None:
    result = nick.add(("First scan", "SC2"), ("Ctr 8", "CT8"), ("Speed SP", "SD1"))
    assert {code for _, code in skipped(result)} == {"invalid"}
    assert counts(result) == (0, 0, 0, 3)
    assert nick.tags()["Speed SP"].address == "DS7"


def test_a_character_that_tags_csv_cannot_hold_is_skipped(nick: Nicknames) -> None:
    # pyclickplc's write_csv refuses this character, and its read_csv reads it from UTF-8.
    nick.csv.write_text("Address,Nickname\nC20,Насос\nC21,Pumpe\n", encoding="utf-8")
    code, result = nick("add-nicknames", str(nick.csv), nick.ws)
    assert (code, skipped(result)) == (EXIT_OK, [("Насос", "invalid")])
    assert "cp1252" in result["skipped"][0]["reason"]
    assert "Pumpe" in nick.tags()


def test_a_tag_of_another_device_is_skipped(nick: Nicknames) -> None:
    result = nick.add(("Int Bit", "C60"))
    assert skipped(result) == [("Int Bit", "other_device")]


def test_a_tag_whose_type_the_bank_cannot_hold_is_skipped(nick: Nicknames) -> None:
    nick.edit(tags=[Tag("Odd", TagDataType.DISCRETE, "DS30", Device("click"))])
    result = nick.add(("Odd", "DS30"))
    assert skipped(result) == [("Odd", "invalid")]
    assert "a DS address holds" in result["skipped"][0]["reason"]


def test_dry_run_shows_the_same_changes_and_writes_nothing(nick: Nicknames) -> None:
    content = nick.tags_file.read_bytes()
    dry = nick.add(*NEW, options=("--dry-run",))
    assert dry["written"] is False
    assert nick.tags_file.read_bytes() == content
    assert nick.add(*NEW) == {**dry, "written": True}


def test_the_text_output(nick: Nicknames) -> None:
    nick.write(("Pump Run", "Y001"), ("Ctr Done", "CT6"), ("Speed SP", "DS7"), ("Run 2", "SC1"))
    argv = ("add-nicknames", str(nick.csv), nick.ws)
    lines = [
        "tags: 1 to add, 1 to update, 1 unchanged, 1 skipped (device DEV001)",
        "  ~ tag Ctr Done",
        "      address: CT5 -> CT6",
        "  + tag Pump Run",
        "      data_type: Discrete",
        "      address: Y001",
        "      device_name: DEV001",
        "      protocol_id: 113",
        "  skipped Run 2 (SC1): SC1 is in bank SC. No C-more file shows what the CLICK preset "
        "makes of that bank.",
    ]
    dry = [*lines, "This was a dry run, so pycmore wrote nothing."]
    assert nick.text(*argv, "--dry-run") == dry
    wrote = f"Wrote {nick.tags_file}. Run pycmore diff {nick.ws} to see what push would change."
    assert nick.text(*argv) == [*lines, wrote]
    nothing = f"There is nothing to write, so {nick.tags_file} stays as it is."
    assert nick.text(*argv)[-1] == nothing


# ---------------------------------------------------------------------------- the device


def add_device(nick: Nicknames, name: str) -> None:
    nick.db.tables["Device"].append({"DeviceID": 3, "DeviceName": name, "Protocol": 113})


def test_the_device_is_the_one_that_the_tags_use(empty: Nicknames) -> None:
    add_device(empty, "SPARE")
    empty.pull()
    assert empty.add(("Pump Run", "Y001"))["device"] == "DEV001"


def test_two_devices_need_the_device_option(empty: Nicknames) -> None:
    add_device(empty, "LINE2")
    empty.db.tables["Tag"].append(_tag(10040, 3, "Line 2 run", 0, "C", "3"))
    empty.pull()
    empty.write(("Pump Run", "T4"))
    error = empty.refuse()
    assert error["code"] == "device"
    assert "--device NAME: DEV001, LINE2" in error["message"]
    # T4 is the address of a tag on DEV001 only, so it is free on LINE2.
    result = empty.add(("Pump Run", "T4"), ("Speed SP", "DS7"), options=("--device", "LINE2"))
    assert result["device"] == "LINE2"
    assert skipped(result) == [("Speed SP", "other_device")]
    assert device_name(empty.tags()["Pump Run"]) == "LINE2"
    assert empty("diff", empty.ws)[0] == EXIT_OK


def test_a_workspace_with_no_click_tags_takes_the_only_click_device(empty: Nicknames) -> None:
    empty.db.tables["Device"][1]["DeviceName"] = "PLC"
    empty.db.tables["Tag"] = empty.db.tables["Tag"][:1]
    for table in ("Alarm", "AlarmEventTag", "AlarmActionAlarm"):
        empty.db.tables[table] = []
    empty.pull()
    assert empty.add(("Pump Run", "Y001"))["device"] == "PLC"
    assert empty("diff", empty.ws)[0] == EXIT_OK


@pytest.mark.parametrize("name", ["NOPE", "<INTERNAL>"])
def test_the_device_option_must_name_a_click_device(nick: Nicknames, name: str) -> None:
    nick.write(("Pump Run", "Y001"))
    error = nick.refuse("--device", name)
    assert error["code"] == "device"
    assert name in error["message"] and "DEV001" in error["message"]


def test_a_project_with_no_click_device_is_refused(empty: Nicknames) -> None:
    empty.db.tables["Device"][1]["Protocol"] = 5
    empty.pull()
    empty.write(("Pump Run", "Y001"))
    error = empty.refuse()
    assert error["code"] == "device"
    assert "no CLICK device" in error["message"]


# ---------------------------------------------------------------------------- refusals


def test_a_repeated_nickname_stops_the_command(nick: Nicknames) -> None:
    nick.csv.write_text("Address,Nickname\nC20,Pump\nC21,Pump\nC22,Fan\n", encoding="utf-8")
    error = nick.refuse()
    assert error["code"] == "csv"
    assert error["details"] == ["'Pump': C20, C21"]


@pytest.mark.parametrize(
    ("rows", "detail"),
    [
        ('C20,BIT,"Pump",0,No,""\nC20,BIT,"Fan",0,No,""\n', "C20: line 2 'Pump', line 3 'Fan'"),
        ('X1,BIT,"Pump",0,No,""\nx001,BIT,"Fan",0,No,""\n', "X001: line 2 'Pump', line 3 'Fan'"),
        ('C20,BIT,"Pump",0,No,""\nC20,BIT,"",0,No,"note"\n', "C20: line 2 'Pump', line 3 ''"),
        # CLICK writes a Text value that is a double quote or a line break without quotes.
        (
            'TXT1,TEXT,"A",",No,"1"" x, two\nlines"\nC20,BIT,"Größe",0,No,""\n'
            'TXT2,TEXT,"B",\n,No,""\nC20,BIT,"Fan",0,No,""\n',
            "C20: line 4 'Größe', line 7 'Fan'",
        ),
    ],
)
@pytest.mark.parametrize("encoding", ["cp1252", "utf-8", "utf-8-sig"])
def test_an_address_on_two_rows_stops_the_command(
    nick: Nicknames, rows: str, detail: str, encoding: str
) -> None:
    header = "Address,Data Type,Nickname,Initial Value,Retentive,Address Comment\n"
    nick.csv.write_bytes((header + rows).encode(encoding))
    error = nick.refuse()
    assert (error["code"], error["details"]) == ("csv", [detail])
    assert "same address on more than one row" in error["message"]


def test_a_quote_that_is_never_closed_stops_the_command(nick: Nicknames) -> None:
    # read_csv reads the row of Fan as a part of Pump's comment.
    nick.csv.write_text(
        'Address,Nickname,Address Comment\nC1,A,"two\nlines"\nC20,Pump,"open\nC21,Fan,""\n',
        encoding="utf-8",
    )
    error = nick.refuse()
    assert error["code"] == "csv"
    assert "never closed, in the row that starts on line 4" in error["message"]


def test_an_address_without_a_nickname_may_repeat(nick: Nicknames) -> None:
    nick.csv.write_text(
        "Address,Nickname,Address Comment\nC20,,a\nC20,,b\nC21,Fan,\n", encoding="utf-8"
    )
    code, result = nick("add-nicknames", str(nick.csv), nick.ws)
    assert (code, counts(result)) == (EXIT_OK, (1, 0, 0, 0))


@pytest.mark.parametrize(
    "text",
    [",Address,Nickname,\n,C21,Fan,\n", "Note,Address,Nickname,Note\na,C21,Fan,b\n"],
)
def test_a_column_name_may_repeat(nick: Nicknames, text: str) -> None:
    nick.csv.write_text(text, encoding="utf-8")
    code, result = nick("add-nicknames", str(nick.csv), nick.ws)
    assert (code, counts(result)) == (EXIT_OK, (1, 0, 0, 0))


def test_a_comment_that_looks_like_rows_is_not_a_repeated_address(nick: Nicknames) -> None:
    nick.csv.write_text(
        "Address,Data Type,Nickname,Initial Value,Retentive,Address Comment\n"
        'TXT1,TEXT,"A",",No,"first\nC20,BIT,x,0,No,y\nlast"\nC20,BIT,"Pump",0,No,""\n,,,,,\n',
        encoding="utf-8",
    )
    code, result = nick("add-nicknames", str(nick.csv), nick.ws)
    assert (code, counts(result)) == (EXIT_OK, (2, 0, 0, 0))


def test_nicknames_of_spaces_are_skipped_and_spaces_at_the_ends_are_noted(nick: Nicknames) -> None:
    nick.csv.write_text(
        'Address,Nickname\nC20,"  "\nC21,"  "\nC22,"Pump "\nSC1," Odd"\n', encoding="utf-8"
    )
    argv = ("add-nicknames", str(nick.csv), nick.ws, "--dry-run")
    code, result = nick(*argv)
    assert (code, counts(result)) == (EXIT_OK, (1, 0, 0, 3))
    assert result["changes"][0]["notes"] == ["The name 'Pump ' starts or ends with a space."]
    lines = nick.text(*argv)
    assert "  skipped '  ' (C20): the nickname holds only spaces." in lines
    assert any(line.startswith("  skipped ' Odd' (SC1): ") for line in lines)


@pytest.mark.parametrize(
    ("content", "text"),
    [
        ("Name,Where\nPump,C1\n", "missing required column"),
        ("Address,Nickname\nC1,Fan\nQ9,Pump\n", "line 3: Address 'Q9'"),
        ("", "missing required column"),
    ],
)
def test_a_malformed_csv_is_refused(nick: Nicknames, content: str, text: str) -> None:
    nick.csv.write_text(content, encoding="utf-8")
    error = nick.refuse()
    assert error["code"] == "csv"
    assert text in error["message"]


def test_a_missing_csv_is_refused(nick: Nicknames) -> None:
    error = nick.refuse()
    assert error["code"] == "file"
    assert str(nick.csv) in error["message"]


def test_a_folder_that_is_no_workspace_is_refused(empty: Nicknames) -> None:
    empty.write(("Pump Run", "Y001"))
    error = empty.refuse()
    assert error["code"] == "workspace"
    assert "run pycmore pull" in error["details"][0]
    assert not empty.workspace.exists()


def test_a_missing_pyclickplc_is_refused(nick: Nicknames, monkeypatch) -> None:
    nick.write(("Pump Run", "Y001"))
    monkeypatch.setitem(sys.modules, "pyclickplc", None)
    error = nick.refuse()
    assert error["code"] == "no_pyclickplc"
    assert "pycmore[click]" in error["message"]


def test_a_tags_csv_that_cannot_be_written_is_refused(nick: Nicknames, monkeypatch) -> None:
    write = Path.write_bytes

    def fail(self: Path, data: bytes) -> int:
        write(self, data[:60])
        raise OSError(28, "No space left on device")

    nick.write(("Pump Run", "Y001"))
    monkeypatch.setattr(Path, "write_bytes", fail)
    assert nick.refuse()["code"] == "file"


def test_an_edit_that_is_saved_during_the_command_is_kept(nick: Nicknames, monkeypatch) -> None:
    copy = shutil.copyfile

    def copy_and_edit(source: Path, target: Path) -> Any:
        copy(source, target)
        nick.tags_file.write_bytes(b"an edit")

    nick.write(("Pump Run", "Y001"))
    monkeypatch.setattr("pycmore.live._workspace.shutil.copyfile", copy_and_edit)
    code, result = nick("add-nicknames", str(nick.csv), nick.ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "file_changed")
    assert nick.tags_file.read_bytes() == b"an edit"


def test_a_snapshot_without_the_devices_needs_a_pull(nick: Nicknames) -> None:
    path = nick.workspace / ".pycmore" / "base.json"
    base = json.loads(path.read_text(encoding="utf-8"))
    for key in ("devices", "project_tags", "used_tags"):
        del base[key]
    path.write_text(json.dumps(base), encoding="utf-8")
    nick.write(("Pump Run", "Y001"))
    error = nick.refuse()
    assert error["code"] == "old_workspace"
    assert "Push your edits or discard them, then pull" in error["message"]
    # The other commands still accept the snapshot.
    assert nick("diff", nick.ws)[0] == EXIT_OK


def test_the_command_needs_both_arguments(nick: Nicknames) -> None:
    assert main(["add-nicknames", str(nick.csv)], Env(out=io.StringIO())) == EXIT_USAGE
