"""Unit tests of `pycmore undo`, with the fakes of tests/live_fakes.py."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from pycmore import cli
from pycmore.cli import (
    EXIT_CMORE,
    EXIT_DATABASE,
    EXIT_OK,
    EXIT_PARTIAL,
    EXIT_REFUSED,
)
from pycmore.events import AlarmAction, Event, TagTrigger
from pycmore.live import _undo
from pycmore.live import _workspace as workspace
from pycmore.live._jet import Param
from pycmore.messages import Message
from pycmore.tags import Device, Tag, TagDataType

from .live_fakes import DIALOG, MAIN, FakeDatabase, Window, _tag, project_tables
from .test_cli import SYNC_EVENT, SYNC_MESSAGE, SYNC_TAGS, Run

Tables = dict[str, list[dict[str, Any]]]
SYNC_BIT_ID = 10020

NEW_MESSAGE_8 = Message(8, ("Tank level LOW", "Füllstand niedrig"))
NEW_EVENT_3 = Event(3, "Timer", TagTrigger("Timer Done"), (AlarmAction(("Timer done",)),))
NEW_SPEED = Tag("Speed SP", TagDataType.SIGNED_INT_16, "DS70", Device("click"))


def without_ref(tables: Tables) -> Tables:
    """Return *tables* without `Tag.Ref`, and with the rows of each table in one order."""
    return {
        name: sorted(
            ({c: v for c, v in row.items() if c != "Ref"} for row in rows),
            key=lambda row: json.dumps(row, sort_keys=True),
        )
        for name, rows in tables.items()
    }


class Pushed(Run):
    """Runs the command on a workspace and a project after a push that adds and updates tags,
    messages and events. `before` holds the rows from before the push."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.ws = str(self.workspace)
        # Message 8 plays a sound that the push takes off.
        self.db.tables["Message"][0].update(Sound=True, SoundFile="horn.wav")
        self("pull", self.ws)
        self.edit(
            tags=[*SYNC_TAGS, NEW_SPEED],
            messages=[SYNC_MESSAGE, NEW_MESSAGE_8],
            events=[SYNC_EVENT, NEW_EVENT_3],
        )
        self.before = copy.deepcopy(self.db.tables)
        code, result = self("push", self.ws)
        assert code == EXIT_OK, result
        self.backup = Path(result["backup"])
        self.after = copy.deepcopy(self.db.tables)
        self.forget_steps()

    @property
    def record(self) -> Path:
        return self.workspace / ".pycmore" / "last_push.json"

    def forget_steps(self) -> None:
        self.db.writes.clear()
        self.system.posted.clear()

    def refuses(self, code: str, *, recounted: bool = False) -> dict[str, Any]:
        """Run undo, and check that it refuses with *code* and changes no row and no file."""
        tables = copy.deepcopy(self.db.tables)
        files = {p: p.read_bytes() for p in self.workspace.rglob("*") if p.is_file()}
        exit_code, result = self("undo", self.ws)
        assert (exit_code, result["error"]["code"]) == (EXIT_REFUSED, code), result
        assert result["written"] is False
        assert "limits/#undo-a-push" in result["error"]["message"]
        assert self.db.writes == []
        assert without_ref(self.db.tables) == without_ref(tables)
        assert {p: p.read_bytes() for p in files} == files
        assert self.system.posted == ([40396] if recounted else [])
        return result


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


@pytest.fixture
def pushed(tmp_path: Path) -> Pushed:
    return Pushed(tmp_path)


def test_undo_puts_back_every_row_and_presses_ok(pushed: Pushed) -> None:
    code, result = pushed("undo", pushed.ws)
    assert code == EXIT_OK, result
    assert result["written"] is True
    assert without_ref(pushed.db.tables) == without_ref(pushed.before)
    assert result["counts"] == {
        "tags": {"remove": 4, "revert": 1},
        "messages": {"remove": 1, "revert": 1},
        "events": {"remove": 1, "revert": 1},
    }
    # One OK makes C-more count the uses of the tags, and one marks the project as changed.
    assert pushed.system.posted == [40396, 40396]
    assert len(pushed.db.writes) == 1
    backup = Path(result["backup"])
    assert backup.name == "plant-EA_-20261217-093000-before-undo.mdb"
    assert without_ref(json.loads(backup.read_bytes())) == without_ref(pushed.after)


def test_undo_writes_only_the_rows_and_columns_of_the_push(pushed: Pushed) -> None:
    pushed("undo", pushed.ws)
    (statements,) = pushed.db.writes
    deletes = [s.sql for s in statements if s.sql.startswith("DELETE")]
    assert deletes == [
        "DELETE FROM [AlarmActionAlarm] WHERE [AlarmID] = ? AND [ActionID] = ?",
        "DELETE FROM [AlarmEventTag] WHERE [AlarmID] = ? AND [EventID] = ?",
        "DELETE FROM [Alarm] WHERE [AlarmID] = ?",
        "DELETE FROM [Message] WHERE [MsgID] = ?",
        *["DELETE FROM [Tag] WHERE [TagID] = ? AND [TagName] = ?"] * 4,
    ]
    assert all(s.expect == 1 for s in statements)
    updates = {s.sql for s in statements if s.sql.startswith("UPDATE")}
    assert "UPDATE [Tag] SET [Address] = ? WHERE [TagID] = ?" in updates
    assert not any("[Ref]" in sql for sql in updates)


def test_undo_prints_what_it_takes_back(pushed: Pushed) -> None:
    would = pushed.text("undo", pushed.ws, "--dry-run")
    assert pushed.db.writes == [] and pushed.system.posted == []
    assert would[0] == (
        "Would undo the push of 2026-12-17 09:30:00 to plant.cmpv: 4 tags removed, 1 tag put "
        "back, 1 message removed, 1 message put back, 1 event removed, 1 event put back."
    )
    assert would[-1] == "This was a dry run, so pycmore wrote nothing."
    assert not list(pushed.workspace.rglob("*-before-undo.mdb"))
    lines = pushed.text("undo", pushed.ws)
    assert lines[0] == would[0].replace("Would undo", "Undid")
    assert "  - tag Sync Bit" in lines
    start = lines.index("  ~ tag Speed SP")
    assert lines[start + 1] == "      address: DS70 -> DS7"
    assert any("The undo disables it again" in line for line in lines)
    assert any("Message 8 plays the sound horn.wav again" in line for line in lines)
    assert any("shows message 20" in line for line in lines)
    assert sum("own count of the uses" in line for line in lines) == 1
    assert lines[-1] == cli.SAVE_REMINDER


def test_undo_gives_no_sound_warning_if_another_message_plays_the_sound() -> None:
    before, now = (_undo.read_state(FakeDatabase(project_tables())).project for _ in range(2))
    sound = Message(8, ("a",), sound=True, sound_file="horn.wav")
    before.messages[8] = sound
    assert len(_undo._sound_warnings(before, now)) == 1  # noqa: SLF001
    now.messages[9] = sound
    assert _undo._sound_warnings(before, now) == []  # noqa: SLF001


def test_a_second_undo_refuses(pushed: Pushed) -> None:
    assert pushed("undo", pushed.ws)[0] == EXIT_OK
    pushed.forget_steps()
    pushed.refuses("no_push")


def test_undo_takes_back_only_the_last_push(pushed: Pushed) -> None:
    pushed.edit(tags=[Tag("Third", TagDataType.DISCRETE, "C300", Device("click"))])
    assert pushed("push", pushed.ws, "--backup-dir", str(pushed.workspace / "b"))[0] == EXIT_OK
    assert pushed("undo", pushed.ws)[0] == EXIT_OK
    assert without_ref(pushed.db.tables) == without_ref(pushed.after)


def test_a_tag_on_a_bit_can_get_the_whole_word_and_undo_gives_the_bit_back(run: Run) -> None:
    before = copy.deepcopy(run.db.tables)
    run("pull", str(run.workspace))
    run.edit(tags=[Tag("Bit of word", TagDataType.SIGNED_INT_16, "DS9", Device("click"))])
    assert run("push", str(run.workspace))[0] == EXIT_OK
    (row,) = (row for row in run.db.tables["Tag"] if row["TagName"] == "Bit of word")
    assert (row["MemoryType"], row["Address"], row["Bit"]) == ("DS", "9", 255)
    backups = str(run.workspace / "b")
    assert run("undo", str(run.workspace), "--backup-dir", backups)[0] == EXIT_OK
    assert without_ref(run.db.tables) == without_ref(before)


def test_the_workspace_keeps_the_edits_and_push_writes_them_again(pushed: Pushed) -> None:
    files = {p.name: p.read_bytes() for p in pushed.workspace.iterdir() if p.is_file()}
    assert pushed("undo", pushed.ws)[0] == EXIT_OK
    assert {p.name: p.read_bytes() for p in pushed.workspace.iterdir() if p.is_file()} == files
    # The files count as edited, so a pull does not replace them.
    code, result = pushed("pull", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "edited")
    code, diff = pushed("diff", pushed.ws)
    assert (code, diff["changed_in_cmore"]) == (EXIT_OK, [])
    assert diff["counts"]["tags"]["add"] == 4 and diff["counts"]["events"]["update"] == 1
    folder = pushed.workspace / "b"
    code, again = pushed("push", pushed.ws, "--backup-dir", str(folder))
    assert code == EXIT_OK, again
    assert without_ref(pushed.db.tables) == without_ref(pushed.after)
    # A backup folder of the second undo, because the clock of the tests stands still.
    assert pushed("undo", pushed.ws, "--backup-dir", str(folder))[0] == EXIT_OK
    assert without_ref(pushed.db.tables) == without_ref(pushed.before)


# ---------------------------------------------------------------------------- refusals


def test_undo_refuses_a_workspace_with_no_push(run: Run) -> None:
    run("pull", str(run.workspace))
    code, result = run("undo", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "no_push")


def test_undo_refuses_another_project(pushed: Pushed) -> None:
    title = "C-more HMI (Ver9.03) - [other.cmpv - #1 S]"
    pushed.system.main = Window(MAIN.hwnd, MAIN.cls, title, 0, True)
    result = pushed.refuses("other_project")
    assert "went to plant.cmpv, but C-more has other.cmpv open" in result["error"]["message"]
    assert "save it as plant.cmpv in another folder" in result["error"]["message"]


def _set(table: str, index: int, **values: Any) -> Callable[[FakeDatabase], None]:
    return lambda db: db.tables[table][index].update(values)


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (_set("Message", 1, TextSize=99), "message 12"),  # A message that the push left alone.
        (_set("Message", 0, String1="typed in C-more"), "message 8"),
        (_set("Message", -1, TextFontID=1), "message 20"),  # A column that no file shows.
        (_set("Tag", -4, Address="101"), "tag Sync Bit"),
        (_set("Alarm", 3, EventName="renamed"), "event 4"),
        (_set("AlarmEventTag", 3, TagID=SYNC_BIT_ID), "event 4"),
        (_set("AlarmEventTag", -1, Enable=False), "event 5"),
        (_set("Device", 1, DeviceName="PLC2"), "device PLC2"),
        (lambda db: db.tables["Tag"].append(_tag(10050, 1, "Extra", 0)), "tag Extra"),
        (lambda db: db.tables["Tag"].pop(), "tag Sync Text"),
        (lambda db: db.tables["Tag"].append(dict(db.tables["Tag"][-1])), "tag Sync Text"),
        (lambda db: db.tables["Message"].pop(1), "message 12"),
        (lambda db: db.tables.update(AlarmActionMail=[{"x": 1}]), "the table AlarmActionMail"),
    ],
)
def test_undo_refuses_if_the_project_is_not_as_the_push_left_it(
    pushed: Pushed, change: Callable[[FakeDatabase], None], named: str
) -> None:
    change(pushed.db)
    result = pushed.refuses("changed_since_push")
    assert named in result["error"]["details"]


def test_undo_refuses_if_the_project_is_as_before_the_push(pushed: Pushed) -> None:
    """The user closed the project without saving it."""
    pushed.db.tables = copy.deepcopy(pushed.before)
    pushed.refuses("not_in_project")


def test_undo_refuses_without_the_backup(pushed: Pushed) -> None:
    pushed.backup.unlink()
    pushed.refuses("no_backup")


def test_undo_refuses_another_backup_with_the_same_name(pushed: Pushed) -> None:
    tables = copy.deepcopy(pushed.before)
    tables["Message"][0]["String1"] = "another state"
    pushed.backup.write_text(json.dumps(tables), encoding="utf-8")
    pushed.refuses("backup_changed")


def edit_record(pushed: Pushed, change: Callable[[dict[str, Any]], Any]) -> None:
    record = json.loads(pushed.record.read_text(encoding="utf-8"))
    change(record)
    pushed.record.write_text(json.dumps(record), encoding="utf-8")


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.update(version=2),
        lambda r: r.pop("project"),
        lambda r: r.update(rows=[]),
        lambda r: r.update(rows=None),
        lambda r: r["backup"].pop("sha256"),
        lambda r: r["rows"][0].update(table="Device"),
        lambda r: r["rows"][0].update(table="Tag] WHERE 1=1 --"),
        lambda r: r["rows"][0].update(action="delete"),
        lambda r: r["rows"][0].update(key={"TagName": ["VarWChar", "Sync Bit"]}),
        lambda r: r["rows"][1]["key"].update(TagID=["Integer", 10003]),
        lambda r: r["rows"][0]["values"].update({"No column": ["Integer", 1]}),
        lambda r: r["rows"][0]["values"].update(DataType=["Variant", 1]),
        lambda r: r["rows"][0]["values"].update(DataType=["Integer", "1"]),
        lambda r: r["rows"][0]["values"].update(DataType=["Integer", True]),
        # The last row updates an event. The backup has no event 99.
        lambda r: r["rows"][-1]["key"].update(AlarmID=["SmallInt", 99]),
    ],
)
def test_undo_refuses_a_record_that_is_not_valid(
    pushed: Pushed, change: Callable[[dict[str, Any]], Any]
) -> None:
    edit_record(pushed, change)
    pushed.refuses("push_record")


@pytest.mark.parametrize("data", [b"", b"{", b"[]", b"null", b"\xff", b"[" * 100_000])
def test_undo_refuses_a_record_that_is_no_record(pushed: Pushed, data: bytes) -> None:
    pushed.record.write_bytes(data)
    pushed.refuses("push_record")


def test_undo_refuses_a_record_that_lacks_a_row_of_the_push(pushed: Pushed) -> None:
    edit_record(pushed, lambda r: r["rows"].pop(0))
    result = pushed.refuses("changed_since_push")
    assert result["error"]["details"] == ["tag Speed SP"]


# ---------------------------------------------------------------------------- tags in use


def test_undo_refuses_if_the_stored_count_shows_an_object(pushed: Pushed) -> None:
    pushed.db.object_uses = [SYNC_BIT_ID]
    pushed.db.count_uses()
    result = pushed.refuses("tag_in_use")
    assert result["error"]["details"] == [
        "tag Sync Bit: C-more counts 2 uses, the push made 1",
    ]


def test_undo_refuses_if_only_the_count_after_ok_shows_an_object(pushed: Pushed) -> None:
    """The stored `Tag.Ref` is out of date."""
    pushed.db.object_uses = [SYNC_BIT_ID + 1]
    result = pushed.refuses("tag_in_use", recounted=True)
    assert result["error"]["details"] == [
        "tag Sync S16: C-more counts 1 uses, the push made 0",
    ]


def test_undo_refuses_if_cmore_counts_fewer_uses_than_the_push_made(pushed: Pushed) -> None:
    """The count is not one that pycmore understands."""

    def count() -> None:
        for row in pushed.db.tables["Tag"]:
            row["Ref"] = 0

    pushed.system.on_ok = count
    pushed.refuses("tag_in_use", recounted=True)


def test_undo_proves_the_push_again_after_the_count(pushed: Pushed) -> None:
    pushed.system.on_ok = lambda: pushed.db.tables["Message"][0].update(String1="typed")
    tables = copy.deepcopy(pushed.db.tables)
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "changed_since_push")
    assert pushed.db.writes == []
    tables["Message"][0]["String1"] = "typed"
    assert pushed.db.tables == tables


def test_undo_does_not_ask_cmore_to_count_if_the_push_added_no_tag(run: Run) -> None:
    ws = str(run.workspace)
    run("pull", ws)
    run.edit(messages=[SYNC_MESSAGE])
    before = copy.deepcopy(run.db.tables)
    assert run("push", ws)[0] == EXIT_OK
    run.system.posted.clear()
    assert run("undo", ws)[0] == EXIT_OK
    assert run.system.posted == [40396]
    assert without_ref(run.db.tables) == without_ref(before)


# ---------------------------------------------------------------------------- C-more, the write


def test_undo_refuses_while_cmore_is_busy(pushed: Pushed) -> None:
    pushed.system.extra = [DIALOG]
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "busy")
    assert pushed.db.writes == [] and pushed.system.posted == []


def test_undo_checks_that_cmore_is_idle_after_the_backup_and_after_the_count(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup = cli._backup  # noqa: SLF001

    def backup_then_open_a_dialog(*args: Any) -> Path:
        path = backup(*args)
        pushed.system.extra = [DIALOG]
        return path

    with monkeypatch.context() as patch:
        patch.setattr(cli, "_backup", backup_then_open_a_dialog)
        code, result = pushed("undo", pushed.ws, "--backup-dir", str(pushed.workspace / "a"))
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "busy")
    assert pushed.system.posted == []

    pushed.system.extra = []
    prove, calls = _undo.prove, []

    def prove_then_open_a_dialog(*args: Any) -> Any:
        calls.append(args)
        if len(calls) == 2:
            pushed.system.extra = [DIALOG]
        return prove(*args)

    monkeypatch.setattr(_undo, "prove", prove_then_open_a_dialog)
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "busy")
    assert len(calls) == 2 and pushed.db.writes == []


def test_undo_stops_if_the_first_tag_name_database_step_fails(pushed: Pushed) -> None:
    pushed.system.dialog_opens = False
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "tag_name_database")
    assert result["written"] is False and pushed.db.writes == []
    pushed.system.dialog_opens = True
    folder = str(pushed.workspace / "b")
    assert pushed("undo", pushed.ws, "--backup-dir", folder)[0] == EXIT_OK


def test_undo_refuses_if_ref_changes_between_the_read_and_the_write(pushed: Pushed) -> None:
    """C-more writes `Ref` as soon as a screen is duplicated (tests/test_undo_live.py). It is not
    known whether it does so when somebody draws an object."""

    def draw_an_object() -> None:
        pushed.db.object_uses = [SYNC_BIT_ID]
        pushed.db.count_uses()

    pushed.db.before_write = draw_an_object
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "changed_since_push")
    assert result["written"] is False
    assert without_ref(pushed.db.tables) == without_ref(pushed.after)
    assert pushed.record.is_file()


def test_undo_reports_a_rolled_back_write_as_exit_5(pushed: Pushed) -> None:
    pushed.db.fail_write = "Jet refused it"
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_DATABASE, "write_failed")
    assert result["written"] is False and pushed.record.is_file()


def test_undo_with_an_unknown_result_can_run_again(pushed: Pushed) -> None:
    pushed.db.lost_answer = True
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "write_unknown")
    assert result["written"] is None
    pushed.db.lost_answer = False
    pushed.forget_steps()
    # The fake wrote the rows before it lost the answer.
    pushed.refuses("not_in_project")


def test_undo_reports_a_failed_read_back_as_exit_4(pushed: Pushed) -> None:
    pushed.db.on_write = lambda: pushed.db.tables["Message"].pop()
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "read_back")
    assert cli.ASK_TO_SAVE in result["error"]["message"]
    assert result["written"] is True and result["error"]["details"] == ["message 12"]


def test_undo_reports_a_failed_last_step_as_exit_4(pushed: Pushed) -> None:
    pushed.db.on_write = lambda: setattr(pushed.system, "dialog_opens", False)
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "tag_name_database")
    assert result["written"] is True
    assert "close it with OK" in result["error"]["message"]
    assert without_ref(pushed.db.tables) == without_ref(pushed.before)
    # The undo is done, so the snapshot follows it and a second one refuses.
    assert pushed("diff", pushed.ws)[1]["changed_in_cmore"] == []
    pushed.forget_steps()
    pushed.refuses("no_push")


@pytest.mark.parametrize("counted", [True, False])
def test_undo_refuses_to_change_back_the_data_type_of_a_used_tag(run: Run, counted: bool) -> None:
    """Nothing uses the tag at the push. Then an object uses it, and C-more has counted the use
    or not."""
    ws = str(run.workspace)
    run.db.object_uses = []
    run.db.count_uses()
    unused = next(r for r in run.db.tables["Tag"] if r["TagName"] == "Int Bit")
    assert unused["Ref"] == 0
    run("pull", ws)
    run.edit(tags=[Tag("Int Bit", TagDataType.SIGNED_INT_16)])
    code, result = run("push", ws)
    assert code == EXIT_OK, result
    run.db.object_uses = [unused["TagID"]]
    if counted:
        run.db.count_uses()
    run.db.writes.clear()
    code, result = run("undo", ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "tag_in_use")
    assert result["error"]["details"] == ["tag Int Bit: C-more counts 1 uses, the push made 0"]
    assert run.db.writes == []


# ---------------------------------------------------------------------------- after the write


def denied(*args: Any) -> None:
    raise PermissionError(13, "Access is denied")


def again(pushed: Pushed, command: str) -> tuple[int, Any]:
    """Run `push` with one more tag, or `undo`."""
    if command == "push":
        pushed.edit(tags=[Tag("Third", TagDataType.DISCRETE, "C300", Device("click"))])
    return pushed(command, pushed.ws, "--backup-dir", str(pushed.workspace / "b"))


@pytest.mark.parametrize(
    ("command", "module", "step"),
    [
        ("push", workspace, "write_base"),
        ("undo", workspace, "write_base"),
        ("undo", _undo, "delete_record"),
    ],
)
def test_cmore_knows_of_the_write_before_a_file_step_fails(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch, command: str, module: Any, step: str
) -> None:
    monkeypatch.setattr(module, step, denied)
    pushed.db.on_write = pushed.system.posted.clear
    code, result = again(pushed, command)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "after_write"), result
    assert pushed.system.posted == [40396]
    assert cli.SAVE_REMINDER in result["error"]["message"]


@pytest.mark.parametrize("command", ["push", "undo"])
def test_a_failed_step_in_cmore_and_a_failed_file_step_are_both_reported(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    monkeypatch.setattr(workspace, "write_base", denied)
    pushed.db.on_write = lambda: setattr(pushed.system, "dialog_opens", False)
    code, result = again(pushed, command)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "tag_name_database"), result
    assert cli.ASK_TO_SAVE in result["error"]["message"]
    assert any("PermissionError" in line for line in result["error"]["details"])


def test_undo_writes_nothing_if_it_cannot_mark_the_files_as_edited(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_undo, "replace_file", denied)
    pushed.db.writes.clear()
    code, result = again(pushed, "undo")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "file"), result
    assert result["written"] is False and pushed.db.writes == []


@pytest.mark.parametrize("how", ["rolled back", "busy", "ctrl+c"])
def test_an_undo_that_wrote_nothing_leaves_the_snapshot(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    base = pushed.workspace / workspace.BASE_FILE
    snapshot = base.read_bytes()
    mark = _undo.count_files_as_edited

    def then_fail(*args: Any) -> Any:
        put_back = mark(*args)
        assert base.read_bytes() != snapshot
        if how == "rolled back":
            pushed.db.fail_write = "Jet refused it"
        elif how == "busy":
            pushed.system.extra = [DIALOG]
        else:
            monkeypatch.setattr(cli, "_require_idle", stop)
        return put_back

    monkeypatch.setattr(_undo, "count_files_as_edited", then_fail)
    code, result = again(pushed, "undo")
    assert code == (EXIT_DATABASE if how == "rolled back" else EXIT_CMORE), result
    assert result["written"] is False and base.read_bytes() == snapshot


@pytest.mark.parametrize("error", [OSError("no windows"), RuntimeError("a fault"), KeyError("x")])
@pytest.mark.parametrize("step", ["read", "last check", "write"])
@pytest.mark.parametrize("command", ["push", "undo"])
def test_an_error_before_the_write_says_that_nothing_was_written(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch, command: str, step: str, error: Exception
) -> None:
    files = [pushed.workspace / workspace.BASE_FILE, pushed.record]
    before, tables = [path.read_bytes() for path in files], copy.deepcopy(pushed.db.tables)
    checks = {"read": 1, "last check": 2 if command == "push" else 3, "write": 99}[step]
    check, calls = cli._require_idle, []  # noqa: SLF001

    def fail_at_the_check(*args: Any) -> None:
        calls.append(args)
        if len(calls) == checks:
            raise error
        check(*args)

    monkeypatch.setattr(cli, "_require_idle", fail_at_the_check)
    if step == "write":
        # `JetDatabase` raises this for every error before its worker runs.
        pushed.db.fail_write = str(error)
    code, result = again(pushed, command)
    assert code == (EXIT_DATABASE if step == "write" else EXIT_CMORE), result
    assert result["error"]["code"] == ("write_failed" if step == "write" else "failed")
    assert str(error) in result["error"]["message"] and result["written"] is False
    assert without_ref(pushed.db.tables) == without_ref(tables)
    assert [path.read_bytes() for path in files] == before


def test_a_push_that_wrote_nothing_leaves_the_record_of_another_push(tmp_path: Path) -> None:
    """The first push saves its record, the second one saves its own and writes, and then the first one fails."""
    backup = tmp_path / "EA_.mdb"
    backup.write_bytes(b"")
    number, value = {"MsgID": Param("SmallInt", 1)}, {"MsgID": Param("SmallInt", 1)}
    rows = [_undo.RowWrite("Message", "insert", number, value)]
    path = tmp_path / _undo.RECORD_FILE
    first = _undo.save_record(tmp_path, "plant.cmpv", "first", backup, rows)
    old = _undo.read_record(tmp_path)
    second = _undo.save_record(tmp_path, "plant.cmpv", "second", backup, rows)
    kept = path.read_bytes()
    first()
    # An undo of the first push does not delete the second one either.
    _undo.delete_record(tmp_path, old)
    assert path.read_bytes() == kept
    second()
    assert _undo.read_record(tmp_path) == old
    _undo.delete_record(tmp_path, old)
    assert not path.exists()


# ---------------------------------------------------------------------------- Ctrl+C


def stop(*args: Any) -> None:
    raise KeyboardInterrupt


@pytest.mark.parametrize("command", ["push", "undo"])
@pytest.mark.parametrize("when", ["read", "write", "read back", "last step", "file step"])
def test_ctrl_c_gives_a_result(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch, command: str, when: str
) -> None:
    base = pushed.workspace / workspace.BASE_FILE
    snapshot = base.read_bytes()
    if when == "read":
        monkeypatch.setattr(pushed.db, "query_many", stop)
    elif when == "write":
        pushed.db.before_write = stop
    elif when == "read back":
        pushed.db.on_write = lambda: monkeypatch.setattr(pushed.db, "query_many", stop)
    elif when == "last step":
        pushed.db.on_write = lambda: monkeypatch.setattr(pushed.system, "post_command", stop)
    else:
        monkeypatch.setattr(workspace, "write_base", stop)
    code, result = again(pushed, command)
    error = result["error"]
    assert error["code"] == "interrupted", result
    if when == "read":
        assert (code, result["written"]) == (EXIT_CMORE, False)
        assert "wrote nothing" in error["message"]
        assert base.read_bytes() == snapshot
        return
    assert (code, result["written"]) == (EXIT_PARTIAL, None if when == "write" else True)
    assert result["backup"] in error["message"]
    hint = cli.SAVE_REMINDER if when == "file step" else cli.ASK_TO_SAVE
    assert hint in error["message"]
    if command == "undo":
        # The files hold edits, so a pull does not replace them without --force.
        assert set(workspace.edited_files(pushed.workspace)) == set(workspace.FILES.values())
    if when == "last step":
        # The next command does not take pycmore's own write for a change in C-more.
        monkeypatch.undo()
        assert pushed("diff", pushed.ws)[1]["changed_in_cmore"] == []
        assert pushed.record.is_file() == (command == "push")


def test_ctrl_c_and_a_failed_file_step_are_both_reported(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workspace, "write_base", denied)
    pushed.db.on_write = lambda: monkeypatch.setattr(pushed.system, "post_command", stop)
    code, result = again(pushed, "undo")
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "interrupted")
    [line] = result["error"]["details"]
    assert "PermissionError" in line


# ---------------------------------------------------------------------------- another pull


def show(run: Run, name: str, tables: Tables) -> None:
    """Open the project *name* with *tables* in the fake C-more."""
    title = f"C-more HMI (Ver9.03) - [{name} - #1 S]"
    run.system.main = Window(MAIN.hwnd, MAIN.cls, title, 0, True)
    run.db.tables = copy.deepcopy(tables)


@pytest.mark.parametrize("interrupted", [False, True])
@pytest.mark.parametrize(
    ("how", "refusal"),
    [
        ("another project", "other_project"),
        ("another project of the same name", "changed_since_pull"),
        ("a change that was taken back", "changed_since_pull"),
        ("missing", "workspace"),
        ("damaged", "workspace"),
    ],
)
def test_undo_leaves_a_snapshot_of_another_state_alone(
    pushed: Pushed,
    monkeypatch: pytest.MonkeyPatch,
    how: str,
    refusal: str,
    interrupted: bool,
) -> None:
    base = pushed.workspace / workspace.BASE_FILE
    other = project_tables()
    other["Message"][0]["String1"] = "of the other project"
    if how == "missing":
        base.unlink()
    elif how == "damaged":
        base.write_bytes(b"{")
    else:
        if how == "a change that was taken back":
            other = copy.deepcopy(pushed.db.tables)
            other["Message"][1]["TextSize"] = 99
        tables = pushed.db.tables
        show(pushed, "other.cmpv" if how == "another project" else "plant.cmpv", other)
        assert pushed("pull", pushed.ws, "--force")[0] == EXIT_OK
        show(pushed, "plant.cmpv", tables)
    snapshot = base.read_bytes() if base.exists() else None

    def push_refuses() -> None:
        pushed.forget_steps()
        code, result = pushed("push", pushed.ws, "--backup-dir", str(pushed.workspace / "c"))
        assert (code, result["error"]["code"]) == (EXIT_REFUSED, refusal), result
        assert pushed.db.writes == []

    push_refuses()
    folder = str(pushed.workspace / "b")
    if interrupted:
        with monkeypatch.context() as patch:
            pushed.db.on_write = lambda: patch.setattr(pushed.system, "post_command", stop)
            code, result = pushed("undo", pushed.ws, "--backup-dir", folder)
        assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "interrupted"), result
    else:
        text = "\n".join(pushed.text("undo", pushed.ws, "--backup-dir", folder))
        assert "keep your edits" not in text and "has no record that the files" in text
    assert without_ref(pushed.db.tables) == without_ref(pushed.before)
    assert (base.read_bytes() if base.exists() else None) == snapshot
    push_refuses()


def test_a_snapshot_from_before_the_push_is_right_after_the_undo(run: Run) -> None:
    before = lost_push(run, arrived=True)
    base = run.workspace / workspace.BASE_FILE
    # A time that shows any new snapshot, also one from the same second.
    data = {**json.loads(base.read_bytes()), "pulled_at": "2020-01-01T00:00:00+00:00"}
    snapshot = json.dumps(data).encode("utf-8")
    base.write_bytes(snapshot)
    ws, folder = str(run.workspace), str(run.workspace / "b")
    assert run("push", ws)[1]["error"]["code"] == "changed_since_pull"
    assert run("undo", ws, "--backup-dir", folder)[0] == EXIT_OK
    assert without_ref(run.db.tables) == without_ref(before)
    assert base.read_bytes() == snapshot
    assert run("diff", ws)[1]["push_refusal"] is None


def test_undo_does_not_take_a_change_during_the_last_step_for_its_own(pushed: Pushed) -> None:
    def edit_in_cmore() -> None:
        pushed.db.count_uses()
        pushed.db.tables["Message"][0]["String1"] = "typed in C-more"

    pushed.db.on_write = lambda: setattr(pushed.system, "on_ok", edit_in_cmore)
    assert pushed("undo", pushed.ws)[0] == EXIT_OK
    assert pushed("diff", pushed.ws)[1]["changed_in_cmore"] == ["messages"]


# ---------------------------------------------------------------------------- the record


def lost_push(run: Run, *, arrived: bool) -> Tables:
    """Push with a lost answer, and return the rows from before it."""
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1], events=[SYNC_EVENT])
    before = copy.deepcopy(run.db.tables)
    run.db.lost_answer = True
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "write_unknown")
    run.db.lost_answer = False
    run.db.writes.clear()
    if not arrived:
        run.db.tables = copy.deepcopy(before)
    return before


def test_undo_takes_back_a_push_of_unknown_result_that_arrived(run: Run) -> None:
    before = lost_push(run, arrived=True)
    code, result = run("undo", str(run.workspace))
    assert code == EXIT_OK, result
    assert without_ref(run.db.tables) == without_ref(before)


def test_undo_refuses_a_push_of_unknown_result_that_did_not_arrive(run: Run) -> None:
    lost_push(run, arrived=False)
    code, result = run("undo", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "not_in_project")
    assert "An earlier push may still be in the project" in result["error"]["message"]
    assert run.db.writes == []


def test_undo_refuses_a_push_that_arrived_in_part(run: Run) -> None:
    lost_push(run, arrived=True)
    run.db.tables["AlarmActionAlarm"].pop()
    code, result = run("undo", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "changed_since_push")
    assert result["error"]["details"] == ["event 5"]
    assert run.db.writes == []


@pytest.mark.parametrize("how", ["rolled back", "guard"])
def test_a_push_that_wrote_nothing_leaves_the_push_before_it_undoable(
    pushed: Pushed, how: str
) -> None:
    record = pushed.record.read_bytes()
    pushed.edit(tags=[Tag("Third", TagDataType.DISCRETE, "C300", Device("click"))])
    tables = copy.deepcopy(pushed.db.tables)
    if how == "guard":
        pushed.db.before_write = lambda: pushed.db.tables["Message"][0].update(String1="typed")
    else:
        pushed.db.fail_write = "Jet refused it"
    folder = str(pushed.workspace / "b")
    assert pushed("push", pushed.ws, "--backup-dir", folder)[0] in (EXIT_REFUSED, EXIT_DATABASE)
    assert pushed.record.read_bytes() == record
    pushed.db.before_write = pushed.db.fail_write = None
    pushed.db.tables = tables
    assert pushed("undo", pushed.ws)[0] == EXIT_OK
    assert without_ref(pushed.db.tables) == without_ref(pushed.before)


def test_a_first_push_that_wrote_nothing_leaves_no_record(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    run.db.fail_write = "Jet refused it"
    assert run("push", str(run.workspace))[0] == EXIT_DATABASE
    assert not (run.workspace / _undo.RECORD_FILE).exists()


def test_a_dry_run_of_push_leaves_the_record(pushed: Pushed) -> None:
    record = pushed.record.read_bytes()
    pushed.edit(tags=[Tag("Third", TagDataType.DISCRETE, "C300", Device("click"))])
    folder = str(pushed.workspace / "b")
    assert pushed("push", pushed.ws, "--dry-run", "--backup-dir", folder)[0] == EXIT_OK
    assert pushed.record.read_bytes() == record


def test_push_refuses_if_it_cannot_write_the_record(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any) -> None:
        raise PermissionError(13, "Access is denied")

    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    monkeypatch.setattr(_undo, "replace_file", fail)
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "record")
    assert result["written"] is False and run.db.writes == []


def test_undo_finds_the_backup_after_the_workspace_moved(pushed: Pushed, tmp_path: Path) -> None:
    moved = tmp_path / "moved"
    pushed.workspace.rename(moved)
    assert pushed("undo", str(moved))[0] == EXIT_OK


def test_undo_finds_a_backup_outside_the_workspace(run: Run, tmp_path: Path) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    before = copy.deepcopy(run.db.tables)
    folder = str(tmp_path / "elsewhere")
    assert run("push", str(run.workspace), "--backup-dir", folder)[0] == EXIT_OK
    assert run("undo", str(run.workspace), "--backup-dir", folder)[0] == EXIT_OK
    assert without_ref(run.db.tables) == without_ref(before)


def test_undo_leaves_the_files_alone_if_the_snapshot_cannot_be_written(
    pushed: Pushed, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any) -> None:
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(workspace, "write_base", fail)
    code, result = pushed("undo", pushed.ws)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "after_write")
    assert "pycmore undid the push, but a later step failed" in result["error"]["message"]


def test_help_keeps_undo_and_restore_apart(capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "undo take the last push back out of the project, not out of the workspace" in text
    assert "restore put back workspace files that pull or restore replaced, not the pro" in text
