"""Tests of `pycmore push`, `undo` and `add-nicknames` on a project that is open in C-more Micro.

They use the fakes of tests/live_fakes.py. tests/test_cli.py and tests/test_undo.py test the steps that all
programs share. tests/test_cli_micro_live.py compares the rows with those of EA1-PGM.
"""

from __future__ import annotations

import copy
import io
import json
import shutil
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import (
    DO_NOT_SAVE,
    EXIT_CMORE,
    EXIT_OK,
    EXIT_PARTIAL,
    EXIT_REFUSED,
    SAVE_NOW,
    Env,
    main,
)
from pycmore.colors import Color
from pycmore.ea9 import _micro_messages
from pycmore.ea9._container import MICRO as MICRO_FILE
from pycmore.ea9._records import parse_project
from pycmore.ea9._source import tag_database
from pycmore.events import AlarmAction, Event, TagTrigger
from pycmore.live._editors import MICRO
from pycmore.live._jet import JetDatabase
from pycmore.live._project import capitals
from pycmore.live._undo import read_state
from pycmore.live._workspace import (
    format_events_json,
    format_messages_json,
    read_workspace,
)
from pycmore.messages import Message
from pycmore.tags import Tag, TagDataType, format_tags_csv, read_tags_csv
from tests import micro_tables
from tests.live_fakes import MAIN
from tests.test_cli import FAST
from tests.test_cli_programs import Program, ProgramSystem

T = TagDataType
BLACK, YELLOW = Color(0, 0, 0), Color(247, 243, 0)
Tables = dict[str, list[dict[str, Any]]]


class Micro(Program):
    """Runs `pycmore` on the project plant.mgp, after a pull. The message 6 is taken out, because its
    color is not in the palette."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path, MICRO)
        del self.db.tables["Message"][1]
        assert self("pull", "DIR")[0] == EXIT_OK

    def __call__(self, *argv: str) -> tuple[int, dict[str, Any], str]:
        out = io.StringIO()
        code = self.run(out, *argv, "--json")
        return code, json.loads(out.getvalue()), ""

    def run(self, out: io.StringIO, *argv: str) -> int:
        env = Env(
            system=lambda: self.system,
            database=self.db,
            out=out,
            now=lambda: datetime(2026, 12, 25, 9, 30, 0),
            step_times=FAST,
        )
        return main([str(self.workspace) if a == "DIR" else a for a in argv], env)

    def lines(self, *argv: str) -> list[str]:
        out = io.StringIO()
        assert self.run(out, *argv) == EXIT_OK, out.getvalue()
        return out.getvalue().splitlines()

    def add(self, *records: Tag | Message) -> None:
        """Add *records* to the workspace, or replace those with the same key."""
        held = read_workspace(self.workspace)
        tags = {t.tag_name: t for t in held.tags}
        messages = {m.number: m for m in held.messages}
        for record in records:
            if isinstance(record, Tag):
                tags[record.tag_name] = record
            else:
                messages[record.number] = record
        (self.workspace / "tags.csv").write_bytes(format_tags_csv(tags).encode("cp1252"))
        (self.workspace / "messages.json").write_bytes(format_messages_json(messages.values()))

    def refusal(self, *records: Tag | Message) -> list[str]:
        """Return the problems that `push` lists for *records*, and check that it writes nothing."""
        self.add(*records)
        return self.problems()

    def problems(self) -> list[str]:
        before = copy.deepcopy(self.db.tables)
        code, result, _ = self("push", "DIR")
        assert (code, result["written"]) == (EXIT_REFUSED, False), result
        assert (self.db.writes, self.system.posted) == ([], [])
        assert self.db.tables == before
        return result["error"]["details"]


def click(name: str, data_type: TagDataType, address: str, count: int = 1) -> Tag:
    return Tag(name, data_type, address, "DEV001", 113, data_count=count)


def message(number: int, text: str, **more: Any) -> Message:
    return Message(number, (text,), text_size=3, **more)


@pytest.fixture
def micro(tmp_path: Path) -> Micro:
    return Micro(tmp_path)


def low_numbers(micro: Micro) -> None:
    """Give the user tag SPEED the number 2, so that the project has room for more tags."""
    micro.db.tables["Tag"][1]["TagID"] = 2
    assert micro("pull", "DIR")[0] == EXIT_OK


def without_ref(tables: Tables) -> Tables:
    return {n: [{k: v for k, v in r.items() if k != "Ref"} for r in t] for n, t in tables.items()}


def test_push_writes_tags_and_messages_and_undo_takes_them_out(micro: Micro) -> None:
    low_numbers(micro)
    before = copy.deepcopy(micro.db.tables)
    micro.add(
        click("STOP CMD", T.DISCRETE, "C2"),
        Tag("NOTE", T.ASCII_STRING, data_count=40),
        click("SPEED", T.SIGNED_INT_16, "DS70"),
        message(5, "Tank full", text_color=YELLOW, back_color=YELLOW),
        message(255, "Last", sound=True, sound_repeat=10),
    )
    lines = micro.lines("push", "DIR")
    assert (
        lines[-1] == SAVE_NOW == "Save in C-more now. It does not ask when you close the project."
    )
    assert micro.system.posted == [40397]

    tags = {row["TagName"]: row for row in micro.db.tables["Tag"]}
    assert (tags["STOP CMD"]["TagID"], tags["NOTE"]["TagID"], tags["SYS"]["TagID"]) == (3, 4, 30001)
    assert (tags["SPEED"]["TagID"], tags["SPEED"]["Address"]) == (2, "70")
    full, last = micro.db.tables["Message"]
    assert (full["TextForeColor"], full["TextBackColor"], full["TextSize"]) == (24, 24, 3)
    assert (last["MsgID"], last["TextForeColor"], last["TextBackColor"]) == (255, 0, 12)
    assert (last["Sound"], last["SoundRepeat"], last["String1"]) == (True, 10, "Last")
    assert micro("diff", "DIR")[1]["changes"] == []

    lines = micro.lines("undo", "DIR")
    assert lines[-1] == SAVE_NOW
    assert without_ref(micro.db.tables) == without_ref(before)


def test_the_json_output_has_the_reminder(micro: Micro) -> None:
    micro.add(message(9, "Nine"))
    code, result, _ = micro("push", "DIR")
    assert (code, result["reminder"]) == (EXIT_OK, SAVE_NOW)
    code, result, _ = micro("undo", "DIR")
    assert (code, result["reminder"]) == (EXIT_OK, SAVE_NOW)


@pytest.mark.parametrize("command", ["push", "undo"])
def test_a_failure_after_the_write_does_not_say_that_c_more_will_ask(
    micro: Micro, command: str
) -> None:
    micro.add(message(9, "Nine"))
    if command == "undo":
        assert micro("push", "DIR")[0] == EXIT_OK
    micro.system.dialog_opens = False
    code, result, _ = micro(command, "DIR")
    assert code == EXIT_PARTIAL
    assert SAVE_NOW in result["error"]["message"]
    assert "To make it ask" not in result["error"]["message"]


def wrong_row(micro: Micro) -> None:
    """Make the check after the write find a wrong record."""
    micro.db.on_write = lambda: micro.db.tables["Message"][-1].update(String1="wrong")


def no_read(micro: Micro) -> None:
    """Make the read after the write fail."""

    def fail(*args: Any) -> None:
        raise OSError("the disk is gone")

    micro.db.on_write = lambda: setattr(micro.db, "query_many", fail)


def no_answer(micro: Micro) -> None:
    micro.db.lost_answer = True


def stop(micro: Micro) -> None:
    """Press Ctrl+C during the write."""

    def interrupt() -> None:
        raise KeyboardInterrupt

    micro.db.on_write = interrupt


@pytest.mark.parametrize("command", ["push", "undo"])
@pytest.mark.parametrize("fault", [wrong_row, no_read, no_answer, stop])
def test_after_a_doubtful_write_the_text_says_first_not_to_save(
    micro: Micro, command: str, fault: Any
) -> None:
    micro.add(message(9, "Nine"))
    if command == "undo":
        assert micro("push", "DIR")[0] == EXIT_OK
    fault(micro)
    code, result, _ = micro(command, "DIR")
    text = result["error"]["message"]
    assert code == EXIT_PARTIAL
    assert text.startswith(DO_NOT_SAVE)
    look = "undo" if (command, fault) == ("undo", no_answer) else "diff"
    assert text.index(f"Run pycmore {look} {micro.workspace}") < text.index("close the project")
    assert text.count("Run pycmore") == 1
    assert "It is then as it was at your last save" in text
    assert SAVE_NOW not in text


@pytest.mark.parametrize("command", ["push", "undo"])
def test_after_a_good_check_ctrl_c_still_says_to_save(micro: Micro, command: str) -> None:
    micro.add(message(9, "Nine"))
    if command == "undo":
        assert micro("push", "DIR")[0] == EXIT_OK

    def interrupt() -> None:
        raise KeyboardInterrupt

    micro.system.on_ok = interrupt
    code, result, _ = micro(command, "DIR")
    text = result["error"]["message"]
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "interrupted")
    assert SAVE_NOW in text
    assert DO_NOT_SAVE not in text


def test_a_second_push_reminds_of_the_save(micro: Micro) -> None:
    nothing = "Nothing to push: the project holds every record of the workspace."
    assert micro.lines("push", "DIR") == [nothing]
    micro.add(message(9, "Nine"))
    micro.lines("push", "DIR")
    reminder = "Save in C-more, if you have not saved since the last push."
    assert micro.lines("push", "DIR") == [nothing, reminder]
    assert micro("push", "DIR")[1]["reminder"] == reminder


# ---------------------------------------------------------------------------- the data type of a tag


def test_push_changes_the_data_type_of_a_tag_that_nothing_uses(micro: Micro) -> None:
    micro.add(click("RUN CMD", T.SIGNED_INT_16, "DS1"))
    before = copy.deepcopy(micro.db.tables)
    lines = micro.lines("push", "DIR", "--dry-run")
    assert "It still refuses if the project uses a tag whose data type changes." in lines[-2]
    assert (micro.system.posted, micro.db.writes, micro.db.tables) == ([], [], before)
    assert micro("push", "DIR")[0] == EXIT_OK
    assert micro.system.posted == [40397, 40397]  # Before the write and after it.
    assert micro.db.tables["Tag"][0]["DataType"] == 1
    assert micro("undo", "DIR")[0] == EXIT_OK
    assert without_ref(micro.db.tables) == without_ref(before)


def test_push_counts_the_uses_before_it_changes_a_data_type(micro: Micro) -> None:
    """An alarm is not in the database, and `Tag.Ref` is 0 until the Tag Name Database closes with OK."""
    micro.add(click("RUN CMD", T.SIGNED_INT_16, "DS1"))
    micro.db.object_uses = [1]
    before = copy.deepcopy(micro.db.tables)
    code, result, _ = micro("push", "DIR")
    assert (code, result["written"], result["error"]["code"]) == (EXIT_REFUSED, False, "invalid")
    assert result["error"]["details"] == [
        "Tag 'RUN CMD': its data type changes, and the project uses it (Ref 1). Change it in C-more."
    ]
    assert (micro.system.posted, micro.db.writes) == ([40397], [])
    assert without_ref(micro.db.tables) == without_ref(before)


def test_push_does_not_change_a_data_type_if_c_more_cannot_count(micro: Micro) -> None:
    micro.add(click("RUN CMD", T.SIGNED_INT_16, "DS1"))
    micro.system.dialog_opens = False
    code, result, _ = micro("push", "DIR")
    assert (code, result["written"]) == (EXIT_CMORE, False)
    assert result["error"]["message"].startswith("pycmore wrote nothing to the project. C-more has")
    assert result["error"]["message"].endswith("then run push again.")
    assert micro.db.writes == []


def test_push_writes_nothing_if_windows_refuses_the_command_to_count(
    micro: Micro, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(hwnd: int, command_id: int) -> None:
        raise OSError("Access is denied")

    micro.add(click("RUN CMD", T.SIGNED_INT_16, "DS1"))
    monkeypatch.setattr(micro.system, "post_command", refuse)
    code, result, _ = micro("push", "DIR")
    assert (code, result["written"]) == (EXIT_CMORE, False)
    assert "Access is denied" in result["error"]["message"]
    assert micro.db.writes == []


def test_the_output_has_what_push_wrote_if_a_file_changes_during_the_count(micro: Micro) -> None:
    micro.add(click("RUN CMD", T.SIGNED_INT_16, "DS1"))
    micro.system.on_ok = lambda: micro.add(message(9, "Nine"))
    code, result, _ = micro("push", "DIR")
    assert code == EXIT_OK
    assert {change["kind"] for change in result["changes"]} == {"tag", "message"}
    assert 9 in [row["MsgID"] for row in micro.db.tables["Message"]]


# ---------------------------------------------------------------------------- the size of a message


def write_message(micro: Micro, **more: Any) -> bytes:
    """Write a `messages.json` that has only the message 9, and return its bytes."""
    record = {"number": 9, "texts": ["Nine"], **more}
    data = json.dumps({"version": 1, "messages": [record]}).encode()
    (micro.workspace / "messages.json").write_bytes(data)
    return data


def kept(micro: Micro, result: dict[str, Any]) -> bytes:
    assert result["edits_backup"]["records"]["messages"] == ["9"]
    return (Path(result["edits_backup"]["folder"]) / "messages.json").read_bytes()


@pytest.mark.parametrize("snapshot", ["valid", "damaged"])
@pytest.mark.parametrize(("first", "then"), [({}, {"text_size": 12}), ({"text_size": 12}, {})])
def test_restore_backs_up_a_message_that_differs_only_in_a_size_left_out(
    micro: Micro, snapshot: str, first: dict[str, int], then: dict[str, int]
) -> None:
    write_message(micro, **first)
    backup = micro("pull", "DIR", "--force")[1]["edits_backup"]["name"]
    edit = write_message(micro, **then)
    if snapshot == "damaged":
        (micro.workspace / ".pycmore/base.json").write_text("{", encoding="utf-8")
    code, result, _ = micro("restore", "DIR", backup)
    assert code == EXIT_OK
    assert kept(micro, result) == edit


@pytest.mark.parametrize("snapshot", ["valid", "damaged", "missing"])
def test_pull_backs_up_a_message_that_differs_only_in_a_size_left_out(
    micro: Micro, snapshot: str
) -> None:
    write_message(micro, text_size=12)
    assert micro("push", "DIR")[0] == EXIT_OK
    edit = write_message(micro)
    base = micro.workspace / ".pycmore/base.json"
    if snapshot == "damaged":
        base.write_text("{", encoding="utf-8")
    elif snapshot == "missing":
        base.unlink()
    code, result, _ = micro("pull", "DIR", "--force")
    assert code == EXIT_OK
    assert kept(micro, result) == edit


def test_undo_refuses_if_something_uses_a_tag_of_the_push(micro: Micro) -> None:
    low_numbers(micro)
    micro.add(click("STOP CMD", T.DISCRETE, "C2"))
    assert micro("push", "DIR")[0] == EXIT_OK
    after = copy.deepcopy(micro.db.tables)
    micro.db.object_uses = [3]
    code, result, _ = micro("undo", "DIR")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "tag_in_use")
    assert without_ref(micro.db.tables) == without_ref(after)


def test_undo_warns_about_the_uses_that_nobody_has_tested(micro: Micro) -> None:
    low_numbers(micro)
    micro.add(click("STOP CMD", T.DISCRETE, "C2"))
    assert micro("push", "DIR")[0] == EXIT_OK
    code, result, _ = micro("undo", "DIR", "--dry-run")
    assert code == EXIT_OK
    assert "counts uses outside screens and alarms." in " ".join(result["warnings"])


def test_a_workspace_with_events_is_refused(micro: Micro) -> None:
    event = Event(1, "Trip", TagTrigger("RUN CMD"), (AlarmAction(("Tripped",)),))
    (micro.workspace / "events.json").write_bytes(format_events_json([event]))
    micro.add(message(9, "Nine"))
    assert micro.problems() == [
        "C-more Micro has no events, so pycmore cannot write those of events.json. Take them out of the "
        "file, and make the alarms in C-more Micro."
    ]


NAME = "Tag 'Stop Température': "


@pytest.mark.parametrize(
    ("tag", "problems"),
    [
        (
            click("Stop Température", T.DISCRETE, "C2"),
            [NAME + "C-more Micro writes tag names in capitals. Write 'STOP TEMPÉRATURE'."],
        ),
        (
            click("N" * 41, T.DISCRETE, "C2"),
            [f"Tag '{'N' * 41}': its name has 41 characters. The most in C-more Micro is 40."],
        ),
        (
            Tag("NOTE", T.ASCII_STRING, data_count=42),
            [
                "Tag 'NOTE': data_count is 42. A string has at most 40 characters in C-more Micro.",
            ],
        ),
    ],
    ids=["capitals", "name", "string"],
)
def test_push_refuses_a_tag_past_the_limits(micro: Micro, tag: Tag, problems: list[str]) -> None:
    low_numbers(micro)
    assert micro.refusal(tag) == problems


def test_push_updates_a_tag_whose_name_is_not_in_capitals(micro: Micro) -> None:
    """`write_micro` writes such names, and EA1-PGM keeps them."""
    micro.db.tables["Tag"][0]["TagName"] = "Run Cmd"
    assert micro("pull", "DIR")[0] == EXIT_OK
    micro.add(click("Run Cmd", T.DISCRETE, "C9"))
    assert micro("push", "DIR")[0] == EXIT_OK
    assert micro.db.tables["Tag"][0]["Address"] == "9"


def test_push_refuses_a_tag_when_no_number_is_left(micro: Micro) -> None:
    (problem,) = micro.refusal(click("STOP CMD", T.DISCRETE, "C2"))
    assert problem == (
        "The highest number of a tag in C-more Micro is 30000. The project has a tag with the number "
        "30000, so there is no number for each added tag (1)."
    )


def test_push_writes_a_tag_of_a_serial_click(micro: Micro) -> None:
    low_numbers(micro)
    micro.db.tables["Device"][1]["Protocol"] = 107
    assert micro("pull", "DIR")[0] == EXIT_OK
    micro.add(replace(click("STOP CMD", T.DISCRETE, "C2"), protocol_id=107))
    assert micro("push", "DIR")[0] == EXIT_OK
    assert micro.db.tables["Tag"][-1]["TagName"] == "STOP CMD"


@pytest.mark.parametrize(
    ("new", "problem"),
    [
        (message(256, "a"), "C-more Micro shows only the messages 1 to 255."),
        (message(9, "a" * 129), "its text has 129 characters. The most in C-more Micro is 128."),
        (message(9, "20 °C"), "its text has '°'. The fonts for a message"),
        (message(9, "one\ntwo"), "its text has '\\n'. The fonts for a message"),
        (Message(9, ("a", "b"), text_size=3), "a message has only one text in C-more Micro."),
        (
            Message(9, ("a",), text_size=13),
            "text_size is 13. In C-more Micro, it is the number of a",
        ),
        (
            message(9, "a", text_color=Color(255, 0, 0)),
            "text_color #FF0000 is not one of the 128 col",
        ),
        (
            message(9, "a", back_color=YELLOW),
            "a message has no back_color in C-more Micro. Write #C",
        ),
        (
            message(9, "a", text_blink=True),
            "a message has no text_blink in C-more Micro. Write fals",
        ),
        (message(9, "a", back_blink=True), "a message has no back_blink in C-more Micro."),
        (message(9, "a", log=True), "a message has no log in C-more Micro."),
        (
            message(9, "a", sound=True, sound_file="a.wav"),
            "a message has no sound_file in C-more M",
        ),
        (
            message(9, "a", sound=True, sound_repeat=11),
            "sound_repeat is 11. pycmore writes 1 to 10 b",
        ),
        (
            message(9, "a", sound=True, sound_repeat=0),
            "sound_repeat is 0. pycmore writes 1 to 10 be",
        ),
    ],
)
def test_push_refuses_a_message_past_the_limits(micro: Micro, new: Message, problem: str) -> None:
    (found,) = micro.refusal(new)
    assert found.startswith(f"Message {new.number}: {problem}")


def test_push_keeps_what_a_message_has_and_c_more_micro_does_not_show(micro: Micro) -> None:
    row = micro.db.tables["Message"][0]
    row |= {"TextForeBlink": True, "Log": True, "String2": "zwei", "SoundFile": "a.wav"}
    row |= {"Sound": True, "SoundRepeat": 0}
    assert micro("pull", "DIR")[0] == EXIT_OK
    old = read_workspace(micro.workspace).messages[0]
    micro.add(replace(old, texts=("New", *old.texts[1:])))
    assert micro("push", "DIR")[0] == EXIT_OK
    assert micro.db.tables["Message"][0] == {**row, "String1": "New"}


def test_push_refuses_to_change_a_message_that_pull_left_out(tmp_path: Path) -> None:
    program = Program(tmp_path, MICRO)  # Its message 6 has a color that is not in the palette.
    program.__class__ = Micro
    assert isinstance(program, Micro)
    assert program("pull", "DIR")[0] == EXIT_OK
    assert program.refusal(message(6, "Mine")) == [
        "Message 6: pycmore cannot change it, because its color 128 is not in the palette of C-more Micro."
    ]


def test_a_message_without_a_size_gets_the_size_of_c_more_micro(micro: Micro) -> None:
    path = micro.workspace / "messages.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    (records,) = [v for v in data.values() if isinstance(v, list)]
    records.append({"number": 9, "texts": ["Nine"]})
    path.write_text(json.dumps(data), encoding="utf-8")
    lines = micro.lines("diff", "DIR")
    assert not any("text_size" in line for line in lines)
    assert micro("push", "DIR")[0] == EXIT_OK
    assert micro.db.tables["Message"][-1]["TextSize"] == 3


def test_push_refuses_while_the_message_database_is_open(micro: Micro) -> None:
    micro.add(message(9, "Nine"))
    micro.system.main = replace(micro.system.main, enabled=False)
    micro.system.windows = lambda pid: [micro.system.main]
    code, result, _ = micro("push", "DIR")
    assert (code, result["error"]["code"]) == (3, "busy")
    assert micro.db.writes == []


# ---------------------------------------------------------------------------- add-nicknames


def nicknames(micro: Micro, *rows: tuple[str, str, str]) -> tuple[int, dict[str, Any]]:
    pytest.importorskip("pyclickplc")
    path = micro.workspace.with_name("nick.csv")
    lines = ["Address,Data Type,Nickname,Initial Value,Retentive,Address Comment"]
    lines += [f'{address},{kind},"{name}",0,No,""' for address, kind, name in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, result, _ = micro("add-nicknames", str(path), "DIR")
    return code, result


@pytest.mark.parametrize("protocol", [113, 107])
def test_nicknames_become_tags_that_push_takes(micro: Micro, protocol: int) -> None:
    low_numbers(micro)
    micro.db.tables["Tag"][0]["TagName"] = "Run Cmd"
    micro.db.tables["Device"][1]["Protocol"] = protocol
    assert micro("pull", "DIR")[0] == EXIT_OK
    code, result = nicknames(micro, ("C2", "BIT", "Stop Cmd"), ("C5", "BIT", "Run Cmd"))
    assert code == EXIT_OK, result
    tags = read_tags_csv(micro.workspace / "tags.csv")
    assert (tags["STOP CMD"].address, tags["STOP CMD"].protocol_id) == ("C2", protocol)
    assert tags["Run Cmd"].address == "C5"  # The project has this name.
    code, result, _ = micro("push", "DIR")
    assert code == EXIT_OK, result


def test_nicknames_that_differ_only_in_case_are_refused(micro: Micro) -> None:
    code, result = nicknames(micro, ("C2", "BIT", "Stop"), ("C3", "BIT", "STOP"))
    assert code == EXIT_REFUSED
    assert "these nicknames differ only in case" in result["error"]["message"]
    assert result["error"]["details"] == [
        "'Stop' (C2) becomes 'STOP'",
        "'STOP' (C3) becomes 'STOP'",
    ]


# ---------------------------------------------------------------------------- the data


def test_each_color_of_the_palette_keeps_its_number() -> None:
    assert [MICRO.color_number(MICRO.color(n)) for n in range(128)] == list(range(128))


def test_an_unknown_color_names_the_closest_one() -> None:
    with pytest.raises(ValueError, match=r"128 colors of C-more Micro. The closest one is #F7F300"):
        MICRO.color_number(Color(250, 240, 10))


def test_the_capitals_are_those_of_ea1_pgm() -> None:
    assert capitals("Low Température ß ÿ µ ƒx žš œ") == "LOW TEMPÉRATURE ß Ÿ µ ƒX ŽŠ Œ"


def test_the_message_sizes_are_the_fonts_that_write_micro_uses() -> None:
    assert MICRO.limits is not None
    assert len(MICRO.limits.message_sizes) == len(_micro_messages.MESSAGE_FONTS)


@pytest.mark.skipif(sys.platform != "win32", reason="needs the Jet driver of Windows")
def test_push_and_undo_on_a_real_database(tmp_path: Path) -> None:
    """The database is that of a project that `write_micro` made. No C-more counts the uses."""
    project = tmp_path / "tables.mgp"
    micro_tables.write_project(project)
    section = parse_project(project.read_bytes(), MICRO_FILE).sections[micro_tables.DATABASE]
    system = ProgramSystem(tmp_path / "temp", MICRO)
    database = tmp_path / "temp" / f"C-more micro ({MAIN.hwnd:08X})" / "EA_.mdb"
    with tag_database(section) as db:
        shutil.copyfile(db.path, database)

    def run(*argv: str) -> dict[str, Any]:
        out = io.StringIO()
        code = main([*argv, "--json"], Env(system=lambda: system, out=out, step_times=FAST))
        assert code == EXIT_OK, out.getvalue()
        return json.loads(out.getvalue())

    workspace = tmp_path / "ws"
    before = read_state(JetDatabase(database), MICRO)
    run("pull", str(workspace))
    held = read_workspace(workspace)
    tags = [
        *held.tags,
        Tag("NEW TEXT", T.ASCII_STRING, data_count=40, retentive=True),
        replace(click("NEW BIT", T.DISCRETE, "C77"), protocol_id=107),
    ]
    messages = [replace(held.messages[0], text_color=YELLOW), *held.messages[1:]]
    messages.append(message(20, "Twenty"))
    (workspace / "tags.csv").write_bytes(format_tags_csv(tags).encode("cp1252"))
    (workspace / "messages.json").write_bytes(format_messages_json(messages))
    pushed = run("push", str(workspace))
    assert pushed["counts"]["tags"]["add"] == 2
    after = read_state(JetDatabase(database), MICRO).project
    assert after.tags == {tag.tag_name: tag for tag in tags}
    assert after.messages == {m.number: m for m in messages}
    assert after.tag_rows["NEW TEXT"].tag_id == before.project.max_tag_id + 1
    run("undo", str(workspace))
    assert read_state(JetDatabase(database), MICRO).rows == before.rows
