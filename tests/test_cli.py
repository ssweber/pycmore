"""Unit tests of the `pycmore` command and of `pycmore.live`, with fakes of EA-PGM and of
`EA_.mdb` (tests/live_fakes.py). tests/test_cli_live.py runs the command against EA-PGM."""

from __future__ import annotations

import io
import json
import re
import struct
import sys
import zlib
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from importlib.metadata import version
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
    EXIT_USAGE,
    Env,
    main,
)
from pycmore.colors import Color
from pycmore.events import (
    AlarmAction,
    Event,
    SoundAction,
    TagTrigger,
    TriggerDataType,
    TriggerState,
)
from pycmore.live import _workspace as workspace
from pycmore.live._cmore import (
    StepError,
    StepTimes,
    TargetError,
    busy_reasons,
    canvas,
    mark_changed,
    select_target,
    send_command,
)
from pycmore.live._jet import JetError, Param, Statement, Table
from pycmore.live._project import (
    KINDS,
    Plan,
    PlanError,
    check_address,
    listed_fields,
    plan,
    project_from_tables,
)
from pycmore.live._screenshot import crop, is_blank, png, screen_area
from pycmore.live._win32 import (
    STATE_UNAVAILABLE,
    Accessible,
    Capture,
    NoAnswer,
    Window,
    WindowGone,
)
from pycmore.live._workspace import (
    WorkspaceError,
    event_from_json,
    event_json,
    message_from_json,
    message_json,
    read_workspace,
)
from pycmore.messages import Message
from pycmore.tags import Device, Tag, TagDataType, format_tags_csv, read_tags_csv
from tests.live_fakes import (
    CANCEL,
    DIALOG,
    MAIN,
    OK,
    FakeDatabase,
    FakeSystem,
    _event,
    _tag,
    shared_number_tables,
)

SYNC_SQL = Path(__file__).resolve().parents[1] / "spike" / "tempfolder" / "sync.sql"
FAST = StepTimes(open_timeout=0.05, close_timeout=0.05, grace=0.02, poll=0.001)


def project(db: FakeDatabase | None = None):
    db = db or FakeDatabase()
    return project_from_tables({name: db.query(sql) for name, sql in _queries().items()})


def _queries() -> dict[str, str]:
    from pycmore.live import _project

    return _project._QUERIES  # noqa: SLF001


def rows_of(statement: Statement) -> tuple[str, str, dict[str, Any]]:
    """Return the kind, table and column values of an INSERT or UPDATE from pycmore."""
    values = [p.value for p in statement.params]
    if m := re.match(r"INSERT INTO \[(\w+)\] \((.+)\) VALUES", statement.sql):
        return "insert", m[1], dict(zip(re.findall(r"\[(\w+)\]", m[2]), values, strict=True))
    m = re.match(r"UPDATE \[(\w+)\] SET (.+) WHERE (.+)$", statement.sql)
    assert m
    names = re.findall(r"\[(\w+)\]", m[2]) + re.findall(r"\[(\w+)\]", m[3])
    return "update", m[1], dict(zip(names, values, strict=True))


def sync_sql_inserts() -> list[tuple[str, dict[str, Any]]]:
    """Return the INSERTs of spike/tempfolder/sync.sql: the rows that C-more's import wrote."""
    result = []
    for line in SYNC_SQL.read_text(encoding="utf-8").splitlines():
        m = re.match(r"INSERT INTO \[(\w+)\] \((.+)\) VALUES \((.+)\)$", line)
        if not m:
            continue
        columns = re.findall(r"\[(\w+)\]", m[2])
        values: list[Any] = []
        for token in re.findall(r"'[^']*'|[^,\s]+", m[3]):
            if token.startswith("'"):
                values.append(token[1:-1])
            elif token in ("True", "False"):
                values.append(token == "True")
            else:
                values.append(int(token))
        result.append((m[1], dict(zip(columns, values, strict=True))))
    return result


def as_sql_values(row: dict[str, Any]) -> dict[str, Any]:
    """Return *row* with each Double that holds a whole number as an int, as sync.sql writes it."""
    return {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in row.items()}


# ---------------------------------------------------------------------------- reading


def test_read_project_shows_user_tags_in_export_order_and_skips_what_it_cannot_write() -> None:
    p = project()
    # C-more's tag export lists the tags by DeviceID, then TagID.
    assert list(p.tags) == [
        "Int Bit",
        "Recipe Name",
        'Bit "Q"',
        "Timer Done",
        "Ctr Done",
        "Speed SP",
        "Bit of word",
    ]
    assert p.tags["Bit of word"].address == "DS9/03"
    assert p.tags["Ctr Done"] == Tag("Ctr Done", TagDataType.DISCRETE, "CT5", Device("click"))
    assert p.tags["Recipe Name"] == Tag("Recipe Name", TagDataType.ASCII_STRING, data_count=12)
    assert "SYS Run" not in p.tags
    assert p.skipped["tags"] == {}
    assert p.skipped["messages"] == {"12": "a text holds an embedded value"}
    assert p.skipped["events"] == {"4": "its actions are Alarm and Sound, not one Alarm"}
    assert p.disabled_events == [3]
    assert p.max_tag_id == 10019
    assert (p.event_ids, p.action_ids, p.unmatched_rows) == ((1, 2, 3, 4), (1, 2, 3, 4), ())


def test_read_project_builds_events_from_their_three_tables() -> None:
    p = project()
    assert p.events[2].trigger == TagTrigger(
        "Speed SP", TriggerDataType.SIGNED_INT_16, TriggerState.OUTSIDE_RANGE, -120, 1500
    )
    assert p.events[3].trigger.state == TriggerState.OFF
    assert p.events[1].actions == (AlarmAction(("Pump fault",)),)
    assert p.messages[8].texts[:2] == ("Tank level low", "Füllstand niedrig")


@pytest.mark.parametrize(
    ("event_type", "action", "reason"),
    [
        (3, "0 1 1", "its trigger is a combination of tags"),
        (1, "0 1 1", "its trigger is a date and time"),
        (2, "9 1 1", "its trigger is a screen"),
        (4, "9 1 1", "its trigger has the EventType 4, which pycmore does not know"),
        (0, "9 1 1", "its action is Message Box, not Alarm"),
        (0, "6 1 1", "its action is type 6, not Alarm"),
        (0, "7 1 1,10 1 1", "its actions are Backlight and Math, not one Alarm"),
        (0, "0 1 1,9 2 1,5 3 1", "its actions are Alarm, Message Box and type 5, not one Alarm"),
        (0, "0 1 1,0 2 1", "its actions are Alarm and Alarm, not one Alarm"),
        (0, None, "it has no action"),
        (0, "0 1", "pycmore cannot read its list of actions, '0 1'"),
    ],
)
def test_read_project_says_why_it_skips_an_event(event_type, action, reason) -> None:
    db = FakeDatabase()
    db.tables["Alarm"][0].update(EventType=event_type, Action=action)
    p = project(db)
    assert p.skipped["events"]["1"] == reason
    assert 1 not in p.events


def test_hash_of_tags_ignores_ref_and_sees_every_other_change() -> None:
    db = FakeDatabase()
    before = project(db).hashes
    db.tables["Tag"][1]["Ref"] = 9
    assert project(db).hashes == before
    db.tables["Tag"][1]["Address"] = "30"
    after = project(db).hashes
    assert after["tags"] != before["tags"]
    assert after["messages"] == before["messages"]


# ---------------------------------------------------------------------------- planning


SYNC_TAGS = [
    Tag("Sync Bit", TagDataType.DISCRETE, "C100", Device("click")),
    Tag("Sync S16", TagDataType.SIGNED_INT_16, "DS100", Device("click")),
    Tag("Sync F32", TagDataType.FLOATING_PT_32, "DF100", Device("click")),
    Tag("Sync Text", TagDataType.ASCII_STRING, data_count=10),
]
SYNC_MESSAGE = Message(20, ("Sync message", "Sync Nachricht"))
SYNC_EVENT = Event(5, "Sync event", TagTrigger("Sync Bit"), (AlarmAction(("Sync alarm",)),))


def test_plan_writes_the_rows_that_cmores_import_wrote() -> None:
    result = plan(project(), SYNC_TAGS, [SYNC_MESSAGE], [SYNC_EVENT])
    written = [rows_of(s) for s in result.statements]
    assert [(kind, table) for kind, table, _ in written] == [
        ("insert", t) for t, _ in sync_sql_inserts()
    ]
    for (_, _, row), (table, expected) in zip(written, sync_sql_inserts(), strict=True):
        assert as_sql_values(row) == expected, table
    assert [(c.kind, c.key, c.action) for c in result.changes] == [
        ("tags", "Sync Bit", "add"),
        ("tags", "Sync S16", "add"),
        ("tags", "Sync F32", "add"),
        ("tags", "Sync Text", "add"),
        ("messages", "20", "add"),
        ("events", "5", "add"),
    ]


def test_plan_writes_cmores_trigger_columns_for_each_state() -> None:
    tags = [Tag("Level", TagDataType.FLOATING_PT_32, "DF5", Device("click"))]
    events = [
        Event(10, "off", TagTrigger("Timer Done", TriggerDataType.DISCRETE, TriggerState.OFF)),
        Event(
            11,
            "out",
            TagTrigger(
                "Speed SP", TriggerDataType.SIGNED_INT_16, TriggerState.OUTSIDE_RANGE, -5, 50
            ),
        ),
        Event(
            12,
            "in",
            TagTrigger(
                "Level", TriggerDataType.FLOATING_PT_32, TriggerState.INSIDE_RANGE, 0.5, 2.25
            ),
            (AlarmAction(save_to_sd=True),),
        ),
    ]
    written = [rows_of(s) for s in plan(project(), tags, (), events).statements]
    triggers = [row for _, table, row in written if table == "AlarmEventTag"]
    assert [
        (t["EventID"], t["TagID"], t["AlarmState"], t["LimitMin"], t["LimitMax"], t["ExprString"])
        for t in triggers
    ] == [
        (5, 10004, False, 0.0, 4294967295.0, "0"),
        (6, 10006, False, -5.0, 50.0, "0"),
        (7, 10020, False, 0.5, 2.25, "1"),
    ]
    alarms = [row for _, table, row in written if table == "Alarm"]
    assert [a["Action"] for a in alarms] == ["0 5 1", "0 6 1", "0 7 1"]
    saves = [row["AlarmSaveTo"] for _, table, row in written if table == "AlarmActionAlarm"]
    assert saves == [0, 0, 255]


def numbers_of(result: Plan) -> list[tuple[int, int, int]]:
    """Return the AlarmID, EventID and ActionID of each event that *result* adds, after a
    check that the three rows of the event agree."""
    rows = [rows_of(s) for s in result.statements]
    alarms, triggers, actions = (
        [row for kind, table, row in rows if (kind, table) == ("insert", name)]
        for name in ("Alarm", "AlarmEventTag", "AlarmActionAlarm")
    )
    numbers = []
    for alarm, trigger, action in zip(alarms, triggers, actions, strict=True):
        assert alarm["AlarmID"] == trigger["AlarmID"] == action["AlarmID"]
        assert alarm["EventID"] == trigger["EventID"]
        assert alarm["Action"] == f"0 {action['ActionID']} 1"
        numbers.append((alarm["AlarmID"], alarm["EventID"], action["ActionID"]))
    return numbers


def alarm_event(number: int) -> Event:
    return Event(number, f"Event {number}", TagTrigger("Timer Done"))


def renumber(db: FakeDatabase, number: int, event_id: int, action_id: int) -> None:
    """Give event *number*, which has a tag trigger and one Alarm action, these ids."""
    for table, change in (
        ("Alarm", {"EventID": event_id, "Action": f"0 {action_id} 1"}),
        ("AlarmEventTag", {"EventID": event_id}),
        ("AlarmActionAlarm", {"ActionID": action_id}),
    ):
        for row in db.tables[table]:
            if row["AlarmID"] == number:
                row.update(change)


def test_plan_numbers_an_added_event_in_the_two_tables_that_hold_its_rows() -> None:
    # AlarmEventTag has six rows and AlarmActionAlarm has four. The tag combination trigger
    # and the Message Box actions are in other tables, and their numbers do not count.
    p = project(FakeDatabase(shared_number_tables()))
    result = plan(p, (), (), [alarm_event(21), alarm_event(20)])
    assert numbers_of(result) == [(20, 7, 5), (21, 8, 6)]


def test_plan_numbers_added_events_from_the_row_count_not_the_largest_id() -> None:
    db = FakeDatabase()
    renumber(db, 1, 30, 50)
    assert numbers_of(plan(project(db), (), (), [alarm_event(20)])) == [(20, 5, 5)]


@pytest.mark.parametrize(
    ("event_id", "action_id", "added", "problem"),
    [
        (5, 1, [20], "Event 20: pycmore cannot add events yet, because EventID 5 is already in"),
        (1, 5, [20], "because ActionID 5 is already in AlarmActionAlarm"),
        (6, 1, [20, 21], "Events 20, 21: .* because EventID 6 is already in AlarmEventTag"),
    ],
)
def test_plan_refuses_an_added_event_whose_number_is_taken(
    event_id, action_id, added, problem
) -> None:
    db = FakeDatabase()
    renumber(db, 1, event_id, action_id)
    p = project(db)
    with pytest.raises(PlanError, match=problem) as error:
        plan(p, (), (), [alarm_event(n) for n in added])
    assert "guides/command-details/#if-an-event-number-is-already-taken" in str(error.value)
    assert "Overwrite replaces all actions of that event" in str(error.value)
    assert len(error.value.problems) == 1
    # An update keeps its ids, so it needs no free number.
    renamed = Event(1, "Renamed", p.events[1].trigger, p.events[1].actions)
    assert [c.action for c in plan(p, (), (), [renamed]).changes] == ["update"]


@pytest.mark.parametrize("table", ["AlarmEventTag", "AlarmActionAlarm"])
def test_plan_refuses_to_add_an_event_when_a_row_belongs_to_no_event(table: str) -> None:
    db = FakeDatabase()
    db.tables[table].append({**db.tables[table][0], "AlarmID": 99})
    p = project(db)
    assert p.unmatched_rows == (table,)
    with pytest.raises(PlanError, match=f"the rows of {table} are not the ones"):
        plan(p, (), (), [alarm_event(20)])


def test_an_event_with_a_null_id_can_be_read_and_stops_only_added_events() -> None:
    db = FakeDatabase()
    next(row for row in db.tables["Alarm"] if row["AlarmID"] == 1)["EventID"] = None
    p = project(db)
    assert p.unmatched_rows == ("AlarmEventTag",)
    assert plan(p, (), (), ()).changes == []
    with pytest.raises(PlanError, match="the rows of AlarmEventTag are not the ones"):
        plan(p, (), (), [alarm_event(20)])


def test_plan_updates_keep_the_keys_and_match_cmores_update() -> None:
    p = project()
    ctr = Tag("Ctr Done", TagDataType.DISCRETE, "CT6", Device("click"))
    message = Message(8, ("Tank level LOW (sync)", "Füllstand niedrig"))
    result = plan(p, [ctr], [message], [])
    (_, tag_table, tag_row), (_, msg_table, msg_row) = [rows_of(s) for s in result.statements]
    # sync.sql: UPDATE [Tag] SET [Address] = '6' WHERE [TagName] = 'Ctr Done'
    assert (tag_table, tag_row["MemoryType"], tag_row["Address"], tag_row["TagID"]) == (
        "Tag",
        "CT",
        "6",
        10005,
    )
    assert "Ref" not in tag_row
    # sync.sql: UPDATE [Message] SET [String1] = 'Tank level LOW (sync)' WHERE [MsgID] = 8
    assert (msg_table, msg_row["String1"], msg_row["MsgID"]) == (
        "Message",
        "Tank level LOW (sync)",
        8,
    )
    assert result.changes[0].fields == (("address", "CT5", "CT6"),)
    assert result.changes[1].fields[0][0] == "texts"


def test_plan_of_a_disabled_event_enables_it_and_says_so() -> None:
    p = project()
    event = Event(
        3,
        "Timer done",
        TagTrigger("Timer Done", state=TriggerState.ON),
        (AlarmAction(("Timer done",)),),
    )
    result = plan(p, (), (), [event])
    alarm, trigger, action = [rows_of(s) for s in result.statements]
    assert alarm[2] == {"Enable": True, "Action": "0 3 1", "EventName": "Timer done", "AlarmID": 3}
    assert (trigger[2]["AlarmState"], trigger[2]["EventID"]) == (True, 3)
    assert action[2]["ActionID"] == 3
    assert "enables it" in result.changes[0].notes[0]


def listed(result, index: int = 0) -> list[str]:
    return [name for name, _, _ in listed_fields(result.changes[index])]


def test_listed_fields_of_an_added_record_leave_out_its_key_and_its_defaults() -> None:
    result = plan(project(), SYNC_TAGS[:1], [SYNC_MESSAGE], [SYNC_EVENT])
    assert listed(result, 0) == ["data_type", "address", "device_name", "protocol_id"]
    assert listed_fields(result.changes[1]) == (
        ("texts", "", '["Sync message", "Sync Nachricht"]'),
    )
    assert listed_fields(result.changes[2]) == (
        ("name", "", "Sync event"),
        ("trigger.tag_name", "", "Sync Bit"),
        ("trigger.state", "", "ON"),
        ("actions[0].texts", "", '["Sync alarm"]'),
        ("actions[0].show_in_list", "", "True"),
        ("actions[0].show_banner", "", "True"),
    )
    # The change itself, which --json prints, holds every field and every text.
    fields = {name: new for name, _, new in result.changes[2].fields}
    assert fields["number"] == "5" and fields["actions[0].text_blink"] == "False"
    assert len(json.loads(fields["actions[0].texts"])) == 9


def test_listed_fields_show_what_is_not_a_default() -> None:
    trigger = TagTrigger("Speed SP", TriggerDataType.SIGNED_INT_16, TriggerState.INSIDE_RANGE, 0, 9)
    alarm = AlarmAction(("", "b"), require_confirmation=True, back_color=Color(255, 0, 0))
    result = plan(
        project(), [Tag("Note", TagDataType.DISCRETE)], (), [Event(9, "", trigger, (alarm,))]
    )
    assert listed_fields(result.changes[0]) == (
        ("data_type", "", "Discrete"),
        ("device_name", "", "<INTERNAL>"),
    )
    shown = {name: new for name, _, new in listed_fields(result.changes[1])}
    # limit_min holds its default, but a range trigger needs both limits to be read.
    assert (shown["trigger.limit_min"], shown["trigger.limit_max"]) == ("0", "9")
    assert shown["actions[0].texts"] == '["", "b"]'
    assert shown["actions[0].require_confirmation"] == "True"
    assert shown["actions[0].back_color"] == "#FF0000"
    assert "actions[0].text_color" not in shown


def test_listed_fields_of_an_update_show_a_change_to_a_default() -> None:
    message = Message(8, ("Tank level low",))
    result = plan(project(), (), [message], ())
    assert listed_fields(result.changes[0]) == (
        ("texts", '["Tank level low", "Füllstand niedrig"]', '["Tank level low"]'),
    )


def test_plan_skips_unchanged_records_and_lists_what_it_does_not_delete() -> None:
    p = project()
    result = plan(p, list(p.tags.values())[1:], list(p.messages.values()), [p.events[1]])
    assert result.statements == [] and result.changes == []
    assert result.unchanged == {"tags": 6, "messages": 1, "events": 1}
    assert result.not_deleted == {"tags": ["Int Bit"], "messages": [], "events": ["2", "3"]}


@pytest.mark.parametrize(
    ("tags", "events", "problem"),
    [
        (
            [Tag("A", TagDataType.DISCRETE, "C1", Device("click", "PLC9"))],
            [],
            "has no device 'PLC9'",
        ),
        ([Tag("A", TagDataType.DISCRETE, "C1", Device(7))], [], "ProtocolID is 7"),
        ([Tag("A", TagDataType.DISCRETE, "Q1", Device("click"))], [], "not Q"),
        ([Tag("A", TagDataType.DISCRETE, "X17", Device("click"))], [], "outside CLICK's X"),
        ([Tag("A", TagDataType.SIGNED_INT_16, "C1", Device("click"))], [], "a C address holds"),
        ([Tag("A", TagDataType.DISCRETE, "C 1", Device("click"))], [], "not a CLICK address"),
        ([Tag("", TagDataType.DISCRETE)], [], "Tag '': its name is empty"),
        ([Tag("A", TagDataType.DISCRETE, data_count=40000)], [], "Tag 'A': data_count is 40000"),
        ([Tag("A", TagDataType.DISCRETE, array_start=-1)], [], "Tag 'A': array_start is -1"),
        ([Tag("A", TagDataType.DISCRETE, array_end=40000)], [], "Tag 'A': array_end is 40000"),
        ([Tag("SYS Run", TagDataType.DISCRETE)], [], "is a system tag"),
        (
            [Tag("Bit of word", TagDataType.SIGNED_INT_16, "DS9/4", Device("click"))],
            [],
            "is a bit or a part of an address",
        ),
        (
            [Tag("Speed SP", TagDataType.SIGNED_INT_32, "DD7", Device("click"))],
            [],
            "its data type changes, and the project uses it",
        ),
        ([], [Event(9, "e", TagTrigger("Nowhere"))], "is neither in the project"),
        ([], [Event(9, "e", TagTrigger("Speed SP"))], "but the tag 'Speed SP' is"),
        (
            [],
            [Event(9, "e", TagTrigger("Timer Done"), (AlarmAction(enabled=False),))],
            "its Alarm action is unchecked",
        ),
        (
            [],
            [Event(9, "e", TagTrigger("Timer Done"), (AlarmAction(), SoundAction()))],
            "one Alarm action, not AlarmAction, SoundAction",
        ),
        (
            [],
            [Event(9, "e", TagTrigger("Speed SP", TriggerDataType.SIGNED_INT_16, TriggerState.ON))],
            "is Outside or Range",
        ),
        (
            [],
            [
                Event(
                    9,
                    "e",
                    TagTrigger(
                        "Speed SP", TriggerDataType.SIGNED_INT_16, TriggerState.INSIDE_RANGE, 0.5, 9
                    ),
                )
            ],
            "whole numbers",
        ),
        ([], [Event(4, "e", TagTrigger("Timer Done"))], "its actions are Alarm and Sound"),
        ([], [Event(9, "<!<x!>", TagTrigger("Timer Done"))], "embedded value"),
    ],
)
def test_plan_refuses_records_that_it_cannot_write(tags, events, problem) -> None:
    with pytest.raises(PlanError) as error:
        plan(project(), tags, (), events)
    assert any(problem in line for line in error.value.problems), error.value.problems


def test_plan_lists_every_problem_at_once() -> None:
    with pytest.raises(PlanError) as error:
        plan(
            project(),
            [Tag("A", TagDataType.DISCRETE, "Q1", Device("click"))],
            [Message(12, ("x",))],
            [Event(9, "e", TagTrigger("Nowhere"))],
        )
    assert len(error.value.problems) == 3


def odd_project_db() -> FakeDatabase:
    """Return a project that holds records pycmore would refuse to write, as C-more may."""
    db = FakeDatabase()
    db.tables["Tag"] += [
        _tag(10030, 2, "Old SC", 0, "SC", "50"),
        _tag(10031, 2, "Old XD", 1, "XD", "0"),
        _tag(10032, 2, "Old DS", 1, "DS", "9999"),
    ]
    events = [
        _event(7, 7, 7, 10004, "Unchecked", "Unchecked alarm", action="0 7 0"),
        _event(8, 8, 8, 10019, "On a string", "String trigger", state=False),
        _event(9, 9, 9, 10006, "Half", "Fractional limits", state=False, limits=(0.5, 9)),
    ]
    for table, index in (("Alarm", 0), ("AlarmEventTag", 1), ("AlarmActionAlarm", 2)):
        db.tables[table] += [e[index] for e in events]
    return db


def test_plan_checks_only_the_records_that_the_push_changes() -> None:
    p = project(odd_project_db())
    assert {"Old SC", "Old XD", "Old DS"} <= set(p.tags)
    assert {7, 8, 9} <= set(p.events)
    tag = Tag("New Bit", TagDataType.DISCRETE, "C200", Device("click"))
    result = plan(p, [*p.tags.values(), tag], list(p.messages.values()), list(p.events.values()))
    assert [(c.kind, c.key) for c in result.changes] == [("tags", "New Bit")]
    assert result.unchanged == {"tags": 10, "messages": 1, "events": 6}
    # A change to one of them is checked.
    old = p.tags["Old DS"]
    with pytest.raises(PlanError, match="outside CLICK's DS"):
        plan(p, [Tag(old.tag_name, old.data_type, "DS9998", Device("click"))])
    renamed = Event(7, "Renamed", p.events[7].trigger, p.events[7].actions)
    with pytest.raises(PlanError, match="unchecked"):
        plan(p, (), (), [renamed])


def test_an_address_with_a_line_break_is_not_a_click_address() -> None:
    tag = Tag("A", TagDataType.DISCRETE, "C1\n", Device("click"))
    assert check_address(tag) == ("the address 'C1\\n' is not a CLICK address such as C100 or DS5")


@pytest.mark.parametrize("address", ["DS9/03", "T4.2", "T4.2/12"])
def test_a_tag_on_a_bit_can_only_change_in_cmore(address: str) -> None:
    tag = Tag("Bit of word", TagDataType.DISCRETE, address, Device("click"))
    assert check_address(tag) == (
        f"{address} is a bit or a part of an address. pycmore cannot write a tag there. If the project has the tag, "
        "write its address as pycmore pull shows it. Otherwise add or change the tag in C-more"
    )


def test_plan_names_every_tag_that_a_csv_cannot_hold() -> None:
    tags = [Tag(name, TagDataType.DISCRETE) for name in ("a\nb", "Насос", "n" * 129)]
    with pytest.raises(PlanError) as error:
        plan(project(), tags)
    assert [line.split(":")[0].split(" has")[0] for line in error.value.problems] == [
        f"Tag {tag.tag_name!r}" for tag in tags
    ]
    # A push has no option with that name.
    assert "check_limits" not in str(error.value)


@pytest.mark.parametrize(
    ("names", "problem"),
    [
        (["speed sp"], "'speed sp': its name differs from the tag 'Speed SP' only in case"),
        (["SYS RUN"], "differs from the tag 'SYS Run' only in case"),
        (["Pump A", "PUMP a"], "'PUMP a': its name differs from the tag 'Pump A' only in case"),
    ],
)
def test_plan_refuses_an_added_tag_whose_name_differs_only_in_case(names, problem) -> None:
    tags = [Tag(n, TagDataType.DISCRETE) for n in names]
    with pytest.raises(PlanError) as error:
        plan(project(), tags)
    assert any(problem in line for line in error.value.problems), error.value.problems


def test_plan_keeps_the_stored_alarm_save_to_unless_save_to_sd_changes() -> None:
    db = FakeDatabase()
    db.tables["AlarmActionAlarm"][0]["AlarmSaveTo"] = 7
    p = project(db)
    event = p.events[1]
    alarm = event.actions[0]
    assert isinstance(alarm, AlarmAction)

    def save_to(changed: Event) -> int:
        (row,) = [
            r
            for _, t, r in map(rows_of, plan(p, (), (), [changed]).statements)
            if t == "AlarmActionAlarm"
        ]
        return row["AlarmSaveTo"]

    assert save_to(Event(1, "Renamed", event.trigger, event.actions)) == 7
    saved = AlarmAction(alarm.texts, save_to_sd=True)
    assert save_to(Event(1, event.name, event.trigger, (saved,))) == 255


def test_plan_takes_a_trigger_tag_from_the_same_push() -> None:
    tag = Tag("New Bit", TagDataType.DISCRETE, "C200", Device("click"))
    result = plan(project(), [tag], (), [Event(9, "e", TagTrigger("New Bit"))])
    trigger = next(
        row for _, table, row in map(rows_of, result.statements) if table == "AlarmEventTag"
    )
    assert trigger["TagID"] == 10020


# ---------------------------------------------------------------------------- JSON


def test_event_and_message_json_round_trip_and_drop_trailing_texts() -> None:
    event = Event(
        7,
        "Über",
        TagTrigger("Level", TriggerDataType.FLOATING_PT_32, TriggerState.INSIDE_RANGE, 0.5, 2.25),
        (AlarmAction(("a", "b"), text_color=Color(1, 2, 3, 4), back_blink=True),),
    )
    data = event_json(event)
    assert data["trigger"]["type"] == "tag" and data["actions"][0]["type"] == "alarm"
    assert data["actions"][0]["texts"] == ["a", "b"]
    assert data["actions"][0]["text_color"] == "#04010203"
    assert data["actions"][0]["back_color"] == "#C6C3C6"
    assert event_from_json(json.loads(json.dumps(data)), 1) == event
    message = Message(3, ("x",), back_color=Color(255, 0, 0), sound=True)
    assert message_json(message)["texts"] == ["x"]
    assert message_from_json(message_json(message), 1) == message


def test_json_takes_the_defaults_for_keys_left_out() -> None:
    event = event_from_json(
        {"number": 9, "name": "e", "trigger": {"type": "tag", "tag_name": "T"}}, 1
    )
    assert event == Event(9, "e", TagTrigger("T"), (AlarmAction(),))
    assert message_from_json({"number": 4, "texts": ["hi"]}, 1) == Message(4, ("hi",))


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"number": 1, "name": "e", "trigger": {"type": "screen"}}, '"type": "tag"'),
        (
            {
                "number": 1,
                "name": "e",
                "trigger": {"type": "tag", "tag_name": "T"},
                "actions": [{"type": "sound"}],
            },
            '"type": "alarm"',
        ),
        (
            {"number": 1, "name": "e", "trigger": {"type": "tag", "tag_name": "T", "tag": 1}},
            "the keys ['tag']",
        ),
        (
            {
                "number": 1,
                "name": "e",
                "trigger": {"type": "tag", "tag_name": "T"},
                "actions": [{"type": "alarm", "text_color": "red"}],
            },
            "#RRGGBB",
        ),
        *(
            (
                {
                    "number": 1,
                    "name": "e",
                    "trigger": {"type": "tag", "tag_name": "T"},
                    "actions": [{"type": "alarm", "text_color": color}],
                },
                "#RRGGBB",
            )
            for color in ("#112233\n", "#80112233\n")
        ),
        ({"name": "e", "trigger": {"type": "tag", "tag_name": "T"}}, "needs a number"),
    ],
)
def test_event_json_refuses_what_pycmore_cannot_write(data, problem) -> None:
    with pytest.raises((TypeError, ValueError), match=re.escape(problem)):
        event_from_json(data, 1)


# ---------------------------------------------------------------------------- EA-PGM


def test_select_target_finds_the_one_ea_pgm_and_its_working_folder(tmp_path: Path) -> None:
    target = select_target(FakeSystem(tmp_path))
    assert (target.pid, target.project, target.screen) == (42, "plant.cmpv", "#1 Screen 1")
    assert target.database == tmp_path / "CMv9 (00001000)" / "EA_.mdb"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda s: setattr(s, "pids", []), "is not running"),
        (lambda s: setattr(s, "pids", [43]), "shows no main window on this desktop"),
        (lambda s: setattr(s, "version", (9, 2, 0, 0)), "has the file version 9.2.0.0"),
        (
            lambda s: setattr(
                s, "main", Window(MAIN.hwnd, MAIN.cls, "C-more HMI (Ver9.03)", 0, True)
            ),
            "Open a project in C-more 9.03 first",
        ),
    ],
)
def test_select_target_refuses_and_says_why(tmp_path: Path, change, message) -> None:
    system = FakeSystem(tmp_path)
    change(system)
    with pytest.raises(TargetError, match=re.escape(message)):
        select_target(system)


def test_a_cmore_that_does_not_answer_is_not_called_hidden(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path)
    system.main = replace(MAIN, title=None)
    for hwnd, pid in ((None, None), (None, 42), (MAIN.hwnd, None), (MAIN.hwnd, 42)):
        with pytest.raises(TargetError, match="C-more pid 42 does not answer") as error:
            select_target(system, hwnd=hwnd, pid=pid)
        assert error.value.found == ["C-more pid 42, window 0x1000: does not answer"]
        assert "pick another" not in str(error.value)
    with pytest.raises(TargetError, match="Found 0 C-more main windows with window 0x9"):
        select_target(system, hwnd=9)


class TwoMainWindows(FakeSystem):
    """EA-PGMs 42 and 43, and both show a main window."""

    def __init__(self, temp: Path) -> None:
        super().__init__(temp, pids=(42, 43))

        self.other_title: str | None = MAIN.title

    def windows(self, pid: int) -> list[Window]:
        if pid == 43:
            return [Window(MAIN.hwnd + 1, MAIN.cls, self.other_title, 0, True)]
        return super().windows(pid)


def test_select_target_refuses_to_choose_between_two_main_windows(tmp_path: Path) -> None:
    system = TwoMainWindows(tmp_path)
    with pytest.raises(TargetError, match="More than one C-more runs") as error:
        select_target(system)
    assert len(error.value.found) == 2
    assert select_target(system, hwnd=MAIN.hwnd).pid == 42
    assert select_target(system, pid=42).pid == 42


def test_select_target_refuses_to_choose_while_another_cmore_does_not_answer(
    tmp_path: Path,
) -> None:
    system = TwoMainWindows(tmp_path)
    system.other_title = None
    with pytest.raises(TargetError, match="pid 43 does not answer.*--hwnd or --pid") as error:
        select_target(system)
    assert error.value.found[1] == "C-more pid 43, window 0x1001: does not answer"
    assert select_target(system, hwnd=MAIN.hwnd).pid == 42
    assert select_target(system, pid=42).pid == 42


def test_select_target_ignores_an_ea_pgm_without_a_main_window(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path, pids=(43, 42))
    assert select_target(system).pid == 42
    with pytest.raises(TargetError, match="Found 0 C-more main windows with pid 43"):
        select_target(system, pid=43)


def test_busy_reasons_name_each_reason(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    assert busy_reasons(system, target) == []
    system.dialog = True
    system.users = [77]
    target.lock_file.write_bytes(b"")
    reasons = busy_reasons(system, target)
    assert reasons == [
        "C-more's main window is disabled, so a dialog is probably open.",
        "C-more shows the window 'Tag Name Database' (WindowsForms10.Window.8.app.0.1).",
        "EA_.ldb exists, so a program has the database open.",
        "The process with pid 77 holds EA_.mdb open.",
    ]


def silence_main(system: FakeSystem) -> None:
    system.main = replace(MAIN, title=None)


def silence_dialog(system: FakeSystem) -> None:
    system.extra = [replace(DIALOG, title=None)]


@pytest.mark.parametrize(
    ("silence", "message"),
    [
        (silence_main, "did not answer within 0.05 s, so pycmore did not open"),
        (silence_dialog, "busy, so pycmore did not open"),
    ],
)
def test_a_c_more_that_does_not_answer_counts_as_busy(
    tmp_path: Path, silence, message: str
) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    silence(system)
    assert "C-more does not answer. Wait until it does." in busy_reasons(system, target)
    with pytest.raises(StepError, match=message):
        mark_changed(system, target, FAST)
    assert system.posted == []


def test_send_command_refuses_a_command_outside_the_allowlist(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path)
    with pytest.raises(ValueError, match="never sends the command 57603"):
        send_command(system, select_target(system), 57603)
    assert system.posted == []


def test_mark_changed_opens_the_tag_name_database_and_presses_ok(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path)
    record = mark_changed(system, select_target(system), FAST)
    assert system.posted == [40396]
    assert system.clicked == [OK.hwnd]
    assert (record.dialog, record.button, record.msaa_name) == ("Tag Name Database", "OK", "OK")
    assert CANCEL.hwnd not in system.clicked


@pytest.mark.parametrize(
    ("setup", "message", "clicked"),
    [
        (lambda s: setattr(s, "dialog_opens", False), "did not show the Tag Name Database", []),
        (
            lambda s: setattr(s, "ok_state", Accessible("OK", 43, STATE_UNAVAILABLE)),
            "pressed nothing",
            [],
        ),
        (lambda s: setattr(s, "ok_state", Accessible("OK", 12, 0)), "pressed nothing", []),
        (lambda s: setattr(s, "ok_closes", False), "did not close", [OK.hwnd]),
        (
            lambda s: setattr(
                s, "after_ok", [Window(0x5000, "#32770", "C-more HMI", MAIN.hwnd, True)]
            ),
            "showed a window after pycmore pressed OK",
            [OK.hwnd],
        ),
        (
            lambda s: setattr(s, "on_post", [Window(0x5000, "#32770", "Error", MAIN.hwnd, True)]),
            "did not expect",
            [],
        ),
        (lambda s: setattr(s, "press_works", False), "MSAA refused to press", [OK.hwnd]),
    ],
)
def test_mark_changed_stops_without_pressing_anything_else(
    tmp_path, setup, message, clicked
) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    setup(system)
    with pytest.raises(StepError, match=message):
        mark_changed(system, target, FAST)
    assert system.clicked == clicked


def test_mark_changed_waits_for_a_dialog_that_does_not_answer_yet(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    system.dialog_opens = False
    unread = Window(DIALOG.hwnd, DIALOG.cls, None, MAIN.hwnd, True)
    system.on_post = [unread]
    now = 0.0

    def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds
        if now >= 5 and unread in system.extra:
            system.extra = []
            system.dialog = True

    record = mark_changed(system, target, StepTimes(), lambda: now, sleep)
    assert (record.dialog, system.clicked) == ("Tag Name Database", [OK.hwnd])


@pytest.mark.parametrize("read", ["text", "accessible"])
@pytest.mark.parametrize("seconds", [5, 1000])
def test_mark_changed_waits_for_a_button_that_does_not_answer_yet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, read: str, seconds: float
) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    real = getattr(system, read)
    now = 0.0

    def answer(hwnd: int) -> Any:
        if now < seconds:
            raise NoAnswer(hwnd)
        return real(hwnd)

    def sleep(time: float) -> None:
        nonlocal now
        now += time

    monkeypatch.setattr(system, read, answer)
    if seconds < 30:
        mark_changed(system, target, StepTimes(), lambda: now, sleep)
        assert system.clicked == [OK.hwnd]
        return
    with pytest.raises(StepError, match="did not answer within 30.0 s. pycmore pressed nothing"):
        mark_changed(system, target, StepTimes(), lambda: now, sleep)
    assert system.clicked == []


def test_mark_changed_does_not_say_that_the_dialog_is_missing_if_another_window_is_silent(
    tmp_path: Path,
) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    system.on_post = [Window(0x5000, "#32770", None, MAIN.hwnd, True)]
    with pytest.raises(StepError, match="did not answer within") as error:
        mark_changed(system, target, FAST)
    assert any("Tag Name Database" in window for window in error.value.windows)
    assert system.clicked == []


def test_mark_changed_waits_for_a_c_more_that_does_not_answer_after_the_write(
    tmp_path: Path,
) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    silence_main(system)
    now = 0.0

    def sleep(seconds: float) -> None:
        nonlocal now
        now += seconds
        if now >= 6:
            system.main = MAIN

    mark_changed(system, target, StepTimes(), lambda: now, sleep)
    assert (system.posted, system.clicked) == ([40396], [OK.hwnd])
    assert now >= 6


@pytest.mark.parametrize("times", [1, 10**9])
def test_mark_changed_looks_again_if_only_a_button_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, times: int
) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    reads = 0

    def text(hwnd: int) -> str:
        nonlocal reads
        reads += 1
        if reads <= times:
            raise WindowGone(hwnd)
        return system.texts[hwnd]

    monkeypatch.setattr(system, "text", text)
    if times == 1:
        mark_changed(system, target, FAST)
        assert system.clicked == [OK.hwnd]
        return
    with pytest.raises(StepError, match="did not finish opening the Tag Name Database"):
        mark_changed(system, target, FAST)
    assert system.clicked == []


def test_mark_changed_says_that_the_dialog_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)

    def gone(hwnd: int) -> str:
        raise WindowGone(hwnd)

    monkeypatch.setattr(system, "text", gone)
    monkeypatch.setattr(system, "exists", lambda hwnd: hwnd != DIALOG.hwnd)
    with pytest.raises(StepError, match="closed before pycmore pressed OK"):
        mark_changed(system, target, FAST)
    assert system.clicked == []


def test_mark_changed_posts_nothing_while_c_more_is_busy(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path)
    target = select_target(system)
    system.extra = [Window(0x5000, "#32770", "Error", MAIN.hwnd, True)]
    with pytest.raises(StepError, match="busy, so pycmore did not open") as error:
        mark_changed(system, target, FAST)
    assert error.value.windows == ["C-more shows the window 'Error' (#32770)."]
    assert (system.posted, system.clicked) == ([], [])


def test_canvas_is_the_qt_window_of_the_open_screen(tmp_path: Path) -> None:
    system = FakeSystem(tmp_path)
    assert canvas(system, select_target(system)) == (0x3003, "plant.cmpv - #1 Screen 1")
    system.mdi = system.mdi[:3]
    assert canvas(system, select_target(system)) == (0x3001, "plant.cmpv - #1 Screen 1")


def test_png_holds_the_rgb_pixels_and_is_blank_sees_one_color() -> None:
    capture = Capture(2, 1, bytes([1, 2, 3, 255, 4, 5, 6, 255]))  # BGRA
    data = png(capture)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (2, 1)
    idat = data[data.index(b"IDAT") + 4 : data.index(b"IEND") - 8]
    assert zlib.decompress(idat) == bytes([0, 3, 2, 1, 6, 5, 4])
    assert not is_blank(capture)
    assert is_blank(Capture(2, 1, bytes([9, 9, 9, 255, 9, 9, 9, 0])))


GREY, WHITE, RED = (192, 192, 192), (255, 255, 255), (0, 0, 255)


def canvas_capture(
    size: tuple[int, int], *boxes: tuple[int, int, int, int, tuple[int, int, int]]
) -> Capture:
    """Return a grey canvas of *size* with *boxes* painted on it: left, top, right, bottom and
    a BGR color."""
    width, height = size
    data = bytearray(bytes([*GREY, 255]) * (width * height))
    for left, top, right, bottom, color in boxes:
        right, bottom = min(right, width), min(bottom, height)
        for y in range(top, bottom):
            start = (y * width + left) * 4
            data[start : start + (right - left) * 4] = bytes([*color, 255]) * (right - left)
    return Capture(width, height, bytes(data))


CANVAS = (1368, 645)
T4W_SCREEN = (0, 0, 480, 272, WHITE)


@pytest.mark.parametrize(
    ("canvas_size", "boxes", "expected", "note"),
    [
        (CANVAS, [T4W_SCREEN], (480, 272), ""),
        (CANVAS, [(0, 0, 272, 480, WHITE)], (272, 480), ""),
        (CANVAS, [(0, 0, 1024, 600, WHITE)], (1024, 600), ""),
        # Grey objects that reach the right and the bottom edge, with a bit of screen left.
        (
            CANVAS,
            [T4W_SCREEN, (300, 0, 480, 271, GREY), (0, 200, 479, 272, GREY)],
            (480, 272),
            "",
        ),
        # The screen is higher than the canvas, or wider.
        (CANVAS, [(0, 0, 1280, 800, WHITE)], (1280, 645), "only its width"),
        ((700, 645), [(0, 0, 800, 480, WHITE)], (700, 480), "only its height"),
        # A grey object covers the whole right or bottom edge.
        (CANVAS, [T4W_SCREEN, (400, 0, 480, 272, GREY)], CANVAS, "400x272"),
        (CANVAS, [T4W_SCREEN, (0, 271, 480, 272, GREY)], CANVAS, "480x271"),
        # A grey screen with one object.
        (CANVAS, [(10, 10, 60, 40, RED)], CANVAS, "60x40"),
        # Zoomed to 150 %, and scrolled by 20 pixels.
        (CANVAS, [(0, 0, 720, 408, WHITE)], CANVAS, "720x408"),
        (CANVAS, [(0, 0, 460, 272, WHITE)], CANVAS, "460x272"),
        (CANVAS, [(0, 0, 1920, 1080, WHITE)], CANVAS, "no grey area"),
    ],
)
def test_screen_area_never_cuts_a_screen_whose_edge_is_not_clear(
    canvas_size, boxes, expected, note
) -> None:
    area = screen_area(canvas_capture(canvas_size, *boxes))
    assert (area.width, area.height) == expected
    assert note in area.note and bool(area.note) == bool(note)


def test_crop_keeps_the_top_left_pixels() -> None:
    capture = Capture(3, 2, bytes(range(24)))
    assert crop(capture, 2, 2) == Capture(2, 2, bytes([*range(8), *range(12, 20)]))
    assert crop(capture, 3, 2) is capture


# ---------------------------------------------------------------------------- the command


class Run:
    """Runs `pycmore ... --json` against the fakes."""

    def __init__(self, tmp_path: Path) -> None:
        self.system = FakeSystem(tmp_path / "temp")
        self.db = FakeDatabase()
        self.system.on_ok = lambda: self.db.count_uses()
        self.workspace = tmp_path / "ws"

    def __call__(self, *argv: str) -> tuple[int, dict[str, Any]]:
        out = io.StringIO()
        env = Env(
            system=lambda: self.system,
            database=self.db,
            out=out,
            now=lambda: datetime(2026, 12, 17, 9, 30, 0),
            step_times=FAST,
        )
        code = main([*argv, "--json"], env)
        return code, json.loads(out.getvalue())

    def text(self, *argv: str) -> list[str]:
        """Run the command without --json, check that it succeeds and return its lines."""
        out = io.StringIO()
        env = Env(
            system=lambda: self.system,
            database=self.db,
            out=out,
            now=lambda: datetime(2026, 12, 17, 9, 30, 0),
            step_times=FAST,
        )
        assert main(list(argv), env) == EXIT_OK, out.getvalue()
        return out.getvalue().splitlines()

    def edit(self, tags=(), messages=(), events=()) -> None:
        """Add or replace records in the workspace, as a user would."""
        path = self.workspace / "tags.csv"
        current = read_tags_csv(path)
        current.update({t.tag_name: t for t in tags})
        path.write_bytes(format_tags_csv(current).encode("cp1252"))
        for kind, records, to_json in (
            ("messages", messages, message_json),
            ("events", events, event_json),
        ):
            path = self.workspace / f"{kind}.json"
            document = json.loads(path.read_text(encoding="utf-8"))
            merged = {r["number"]: r for r in document[kind]}
            merged.update({r.number: to_json(r) for r in records})
            document[kind] = list(merged.values())
            path.write_text(json.dumps(document), encoding="utf-8")


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


def test_status_names_the_target_and_says_it_is_idle(run: Run) -> None:
    code, result = run("status")
    assert code == EXIT_OK
    assert result["target"]["project"] == "plant.cmpv"
    assert result["busy"] == []


@pytest.mark.parametrize(
    "argv",
    [
        ["--json", "--hwnd", "0x10", "--pid", "5", "push", "DIR"],
        ["push", "DIR", "--json", "--hwnd", "0x10", "--pid", "5"],
        ["--json", "--pid", "5", "push", "DIR", "--hwnd", "0x10"],
    ],
)
def test_common_options_work_before_and_after_the_command(argv: list[str]) -> None:
    args = cli._parser().parse_args(argv)
    assert (args.json, args.hwnd, args.pid) == (True, 0x10, 5)


@pytest.mark.parametrize(
    ("argv", "name", "value"),
    [
        ("add-screens FILE --dry-run DIR", "dir", "DIR"),
        ("add-screens --dry-run FILE --json DIR --force", "dir", "DIR"),
        ("add-screens FILE --dry-run", "dir", "."),
        ("add-nicknames CSV --dry-run DIR", "dir", "DIR"),
        ("add-nicknames CSV --device CLICK DIR", "dir", "DIR"),
        ("convert-screens A.eap9 --force B.cmpv", "out", "B.cmpv"),
        ("convert-screens A.eap9 --timeout 5 B.cmpv --json", "out", "B.cmpv"),
        ("convert-screens A.eap9 --force", "out", None),
        ("restore DIR --json list", "time", "list"),
        ("restore DIR --json", "time", None),
        ("pull --force DIR", "dir", "DIR"),
        ("diff --json DIR --pid 5", "dir", "DIR"),
        ("push --dry-run DIR --backup-dir B", "dir", "DIR"),
        ("push --dry-run --backup-dir B", "dir", "."),
        ("undo --backup-dir B DIR", "dir", "DIR"),
        ("screenshot --full A.png --screen 2", "out", "A.png"),
        ("write-script A.mgp --force B.py", "python", "B.py"),
    ],
)
def test_a_name_can_come_after_an_option(argv: str, name: str, value: str | None) -> None:
    """In Python 3.11, argparse fills an optional name with its default at the first option."""
    assert getattr(cli._parser().parse_args(argv.split()), name) == value


@pytest.mark.parametrize(
    "argv", ["add-screens FILE --dry-run DIR MORE", "push --json DIR MORE", "status --json DIR"]
)
def test_a_name_too_many_is_refused(argv: str) -> None:
    assert main(argv.split(), Env(out=io.StringIO())) == EXIT_USAGE


def test_common_options_have_defaults() -> None:
    args = cli._parser().parse_args(["status"])
    assert (args.json, args.hwnd, args.pid) == (False, None, None)


def test_no_ea_pgm_exits_3_and_says_what_to_do(run: Run) -> None:
    run.system.pids = []
    code, result = run("list", "tags")
    assert code == EXIT_CMORE
    assert result["error"]["code"] == "no_target"


def test_list_and_get_show_records_and_say_why_one_is_not_shown(run: Run) -> None:
    code, result = run("list", "events")
    assert code == EXIT_OK
    assert [e["number"] for e in result["events"]] == [1, 2, 3]
    assert result["left_out"] == {"4": "its actions are Alarm and Sound, not one Alarm"}
    code, result = run("get", "tag", "Speed SP")
    assert (code, result["record"]["address"]) == (EXIT_OK, "DS7")
    code, result = run("get", "message", "12")
    assert code == EXIT_REFUSED
    assert "because a text holds an embedded value" in result["error"]["message"]


def test_pull_writes_the_workspace_and_refuses_to_overwrite_edits(run: Run) -> None:
    code, result = run("pull", str(run.workspace))
    assert code == EXIT_OK, result
    assert result["counts"] == {"tags": 7, "messages": 1, "events": 3}
    records = read_workspace(run.workspace)
    assert [t.tag_name for t in records.tags][0] == "Int Bit"
    assert [e.number for e in records.events] == [1, 2, 3]
    run.edit(tags=[Tag("New", TagDataType.DISCRETE, "C9", Device("click"))])
    code, result = run("pull", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "edited")
    code, _ = run("pull", str(run.workspace), "--force")
    assert code == EXIT_OK


def _open_project(run: Run, name: str) -> None:
    title = f"C-more HMI (Ver9.03) - [{name} - #1 S]"
    run.system.main = Window(MAIN.hwnd, MAIN.cls, title, 0, True)


def test_pull_replaces_a_workspace_of_another_project_only_with_force(run: Run) -> None:
    """Save Project As gives a project a new name, so --force is for that too."""
    _, first = run("pull", str(run.workspace))
    assert first["replaced_project"] is None
    # `pull` names the other project first, because --force would be the wrong advice for the edits.
    run.edit(tags=[Tag("New", TagDataType.DISCRETE, "C9", Device("click"))])
    before = {p: p.read_bytes() for p in run.workspace.rglob("*") if p.is_file()}
    _open_project(run, "other.cmpv")
    code, result = run("pull", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "other_project")
    assert (
        "was pulled from plant.cmpv, but C-more has other.cmpv open" in result["error"]["message"]
    )
    assert {p: p.read_bytes() for p in run.workspace.rglob("*") if p.is_file()} == before
    code, result = run("pull", str(run.workspace), "--force")
    assert (code, result["replaced_project"]) == (EXIT_OK, "plant.cmpv")
    assert "New" in result["edits_backup"]["records"]["tags"]
    code, _ = run("push", str(run.workspace))
    assert code == EXIT_OK


def test_the_commands_use_the_current_folder(run: Run, monkeypatch: pytest.MonkeyPatch) -> None:
    run.workspace.mkdir(exist_ok=True)
    monkeypatch.chdir(run.workspace)
    code, result = run("pull")
    assert (code, result["error"]["code"]) == (EXIT_USAGE, "usage")
    assert [*run.workspace.iterdir()] == []
    code, result = run("diff")
    assert code == EXIT_REFUSED
    assert "is not a workspace" in str(result["error"])
    assert run("pull", ".")[0] == EXIT_OK
    run.edit(tags=SYNC_TAGS[:1])
    assert [c["key"] for c in run("diff")[1]["changes"]] == ["Sync Bit"]
    assert run("push")[1]["written"] is True
    assert run("undo")[0] == EXIT_OK
    assert run("pull", "--force")[0] == EXIT_OK


def test_push_writes_backs_up_reads_back_and_marks_the_project_changed(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS, messages=[SYNC_MESSAGE], events=[SYNC_EVENT])
    code, diff = run("diff", str(run.workspace))
    assert code == EXIT_OK
    assert diff["counts"]["tags"] == {"add": 4, "update": 0, "unchanged": 7, "not_deleted": 0}
    assert run.db.writes == []
    before = json.dumps(run.db.tables)
    code, result = run("push", str(run.workspace))
    assert code == EXIT_OK, result
    assert result["written"] is True
    backup = run.workspace / ".pycmore" / "backups" / "plant-EA_-20261217-093000.mdb"
    assert Path(result["backup"]) == backup
    assert backup.read_text(encoding="utf-8") == before != json.dumps(run.db.tables)
    # The working folder holds only C-more's files.
    assert [p.name for p in (run.system.temp / "CMv9 (00001000)").iterdir()] == ["EA_.mdb"]
    assert run.system.posted == [40396] and run.system.clicked == [OK.hwnd]
    assert len(run.db.writes) == 1
    assert "Save the project in C-more" in result["reminder"]
    # The snapshot is refreshed, so a second push has nothing to write.
    code, again = run("push", str(run.workspace))
    assert (code, again["written"]) == (EXIT_OK, False)
    assert len(run.db.writes) == 1


def test_push_dry_run_shows_the_changes_and_writes_nothing(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    code, result = run("push", str(run.workspace), "--dry-run")
    assert code == EXIT_OK
    assert [c["key"] for c in result["changes"]] == ["Sync Bit"]
    assert result["written"] is False
    assert run.db.writes == [] and run.system.posted == []
    assert not (run.workspace / ".pycmore" / "backups").exists()


def _busy(run: Run) -> None:
    run.system.extra = [DIALOG]


def _changed_in_cmore(run: Run) -> None:
    run.db.tables["Message"][0]["String1"] = "changed in C-more"


def _invalid(run: Run) -> None:
    run.edit(tags=[Tag("Bad", "Discrete", "C9999", Device("click"))])


def _other_project(run: Run) -> None:
    base = run.workspace / ".pycmore" / "base.json"
    data = json.loads(base.read_text(encoding="utf-8"))
    base.write_text(json.dumps({**data, "project": "other.cmpv"}), encoding="utf-8")


def _unreadable(run: Run) -> None:
    (run.workspace / "events.json").write_text("{", encoding="utf-8")


def _backup_folder_is_a_file(run: Run) -> None:
    (run.workspace / ".pycmore" / "backups").write_text("x", encoding="utf-8")


def _backup_exists(run: Run) -> None:
    backups = run.workspace / ".pycmore" / "backups"
    backups.mkdir()
    (backups / "plant-EA_-20261217-093000.mdb").write_bytes(b"x")


@pytest.mark.parametrize(
    ("spoil", "exit_code", "error"),
    [
        (_busy, EXIT_CMORE, "busy"),
        (_changed_in_cmore, EXIT_REFUSED, "changed_since_pull"),
        (_invalid, EXIT_REFUSED, "invalid"),
        (_other_project, EXIT_REFUSED, "other_project"),
        (_unreadable, EXIT_REFUSED, "workspace"),
        (_backup_folder_is_a_file, EXIT_REFUSED, "backup"),
        (_backup_exists, EXIT_REFUSED, "backup_exists"),
    ],
)
def test_push_dry_run_fails_as_the_push_would(run: Run, spoil, exit_code, error) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    spoil(run)
    files = {p: p.read_bytes() for p in run.workspace.rglob("*") if p.is_file()}
    for options in (["--dry-run"], []):
        code, result = run("push", str(run.workspace), *options)
        assert (code, result["error"]["code"]) == (exit_code, error), options
        assert result["written"] is False
        assert run.db.writes == [] and run.system.posted == []
        assert {p: p.read_bytes() for p in run.workspace.rglob("*") if p.is_file()} == files


def test_push_dry_run_refuses_a_backup_dir_on_a_missing_path(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    blocker = run.workspace / "file"
    blocker.write_text("x", encoding="utf-8")
    code, result = run(
        "push", str(run.workspace), "--dry-run", "--backup-dir", str(blocker / "backups")
    )
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "backup")


@pytest.mark.skipif(sys.platform != "win32", reason="the rules of Windows for file names")
@pytest.mark.parametrize("name", ["a<b", "a|b/c", "a:b", "x" * 256, "new/a?b"])
def test_push_dry_run_refuses_a_backup_dir_that_windows_does_not_allow(
    run: Run, tmp_path: Path, name: str
) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    folder = tmp_path / "bak"
    for options in (["--dry-run"], []):
        code, result = run("push", str(run.workspace), *options, "--backup-dir", str(folder / name))
        assert (code, result["error"]["code"]) == (EXIT_REFUSED, "backup"), options
    assert run.db.writes == [] and not folder.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="the rules of Windows for file names")
@pytest.mark.parametrize("allowed", [False, True])
def test_push_dry_run_checks_the_length_of_the_backup_path(
    run: Run, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, allowed: bool
) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    monkeypatch.setattr(cli, "_long_paths", lambda: allowed)
    folder = tmp_path / ("x" * 100) / ("y" * 100) / ("z" * 100)
    code, _ = run("push", str(run.workspace), "--dry-run", "--backup-dir", str(folder))
    assert code == (EXIT_OK if allowed else EXIT_REFUSED)


@pytest.mark.parametrize(
    ("spoil", "error", "text"),
    [
        (_changed_in_cmore, "changed_since_pull", "C-more's messages changed since the pull, so"),
        (_backup_folder_is_a_file, "backup", "push will refuse, because it cannot back up"),
    ],
)
def test_diff_says_that_push_would_refuse(run: Run, spoil, error, text) -> None:
    ws = str(run.workspace)
    run("pull", ws)
    run.edit(tags=SYNC_TAGS[:1])
    assert run("diff", ws)[1]["push_refusal"] is None
    spoil(run)
    code, result = run("diff", ws)
    assert (code, result["push_refusal"]["code"]) == (EXIT_OK, error)
    assert text in result["push_refusal"]["message"]
    assert run.text("diff", ws)[-1] == result["push_refusal"]["message"]


@pytest.mark.parametrize("name", ["messages.json", "events.json"])
def test_a_json_file_with_a_byte_order_mark_is_refused(run: Run, name: str) -> None:
    run("pull", str(run.workspace))
    path = run.workspace / name
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    code, result = run("diff", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "workspace")
    assert result["error"]["details"] == [
        f"{name} starts with a byte-order mark. Save it in UTF-8 without one."
    ]


def test_a_json_file_that_is_not_utf8_is_refused(run: Run) -> None:
    run("pull", str(run.workspace))
    (run.workspace / "messages.json").write_bytes("Füll".encode("cp1252"))
    code, result = run("diff", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "workspace")
    assert "messages.json is not UTF-8 text" in result["error"]["details"][0]


def test_a_tags_csv_in_utf8_with_a_byte_order_mark_is_refused(run: Run) -> None:
    run("pull", str(run.workspace))
    path = run.workspace / "tags.csv"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    code, result = run("diff", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "workspace")
    assert "Save the file in Windows-1252" in result["error"]["details"][0]


def test_counts_use_the_singular_for_one(run: Run) -> None:
    run.db.tables["Message"] = run.db.tables["Message"][:1]
    assert "  1 message" in run.text("pull", str(run.workspace))
    assert run.text("list", "messages")[-1] == "1 message"
    run.db.tables["Tag"].append(_tag(10040, 1, "Added In C-more", 0))
    assert "  not deleted: 1 tag in C-more is not in the workspace: Added In C-more" in run.text(
        "diff", str(run.workspace)
    )


def test_version_prints_the_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--version"]) == EXIT_OK
    assert capsys.readouterr().out == f"pycmore {version('pycmore')}\n"


def test_diff_and_dry_run_list_the_changes_and_push_prints_a_summary(run: Run) -> None:
    ws = str(run.workspace)
    run.text("pull", ws)
    run.edit(
        tags=SYNC_TAGS[:2],
        messages=[Message(8, ("Tank level LOW", "Füllstand niedrig"))],
        events=[
            SYNC_EVENT,
            Event(3, "Timer", TagTrigger("Timer Done"), (AlarmAction(("Timer done",)),)),
        ],
    )
    diff = run.text("diff", ws)
    assert diff[:3] == [
        "tags: 2 to add, 0 to update, 7 unchanged",
        "messages: 0 to add, 1 to update, 0 unchanged",
        "events: 1 to add, 1 to update, 2 unchanged",
    ]
    start = diff.index("  + event 5")
    assert diff[start : start + 7] == [
        "  + event 5",
        "      name: Sync event",
        "      trigger.tag_name: Sync Bit",
        "      trigger.state: ON",
        '      actions[0].texts: ["Sync alarm"]',
        "      actions[0].show_in_list: True",
        "      actions[0].show_banner: True",
    ]
    assert (
        '      texts: ["Tank level low", "Füllstand niedrig"] -> '
        '["Tank level LOW", "Füllstand niedrig"]'
    ) in diff
    assert run.text("push", ws, "--dry-run") == [
        *diff,
        "This was a dry run, so pycmore wrote nothing.",
    ]
    backup = run.workspace / ".pycmore" / "backups" / "plant-EA_-20261217-093000.mdb"
    assert run.text("push", ws) == [
        "Wrote to plant.cmpv: 2 tags added, 1 message updated, 1 event added, 1 event updated.",
        "Enabled events that were disabled in C-more: 3.",
        f"Backup of EA_.mdb: {backup}",
        "C-more's Tag Name Database opened and closed with OK.",
        cli.SAVE_REMINDER,
    ]


def test_push_refuses_when_the_project_changed_since_the_pull(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    run.db.tables["Message"][0]["String1"] = "changed in C-more"
    code, result = run("push", str(run.workspace))
    assert code == EXIT_REFUSED
    assert result["error"]["code"] == "changed_since_pull"
    assert "C-more's messages changed since the pull" in result["error"]["message"]
    assert run.db.writes == []


@pytest.mark.parametrize("command", ["push", "undo"])
def test_writes_nothing_if_cmore_stops_answering_during_the_command(
    run: Run, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    run("pull", str(run.workspace))
    run.edit(messages=[Message(8, ["Tank level very low"])])
    if command == "undo":
        assert run("push", str(run.workspace))[0] == EXIT_OK
    writes = len(run.db.writes)
    users_of = run.system.users_of
    checks = 0

    def users_then_silence(path: Path) -> list[int]:
        nonlocal checks
        checks += 1
        if checks == 1:  # C-more answered the first check.
            silence_main(run.system)
        return users_of(path)

    monkeypatch.setattr(run.system, "users_of", users_then_silence)
    code, result = run(command, str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "busy")
    assert result["error"]["message"].startswith("C-more does not answer, so pycmore wrote nothing")
    assert result["error"]["details"] == ["C-more does not answer. Wait until it does."]
    assert len(run.db.writes) == writes


def test_push_refuses_while_cmore_is_busy(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    run.system.extra = [DIALOG]
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "busy")
    assert run.db.writes == []
    assert not (run.workspace / ".pycmore" / "backups").exists()


def test_push_refuses_invalid_records_and_writes_nothing(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=[Tag("Bad", TagDataType.DISCRETE, "Q1", Device("click"))])
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "invalid")
    assert run.db.writes == []


def test_diff_shows_the_other_changes_beside_a_record_that_push_refuses(run: Run) -> None:
    run("pull", str(run.workspace))
    bad = Tag("Bad", TagDataType.DISCRETE, "Q1", Device("click"))
    run.edit(tags=[bad, SYNC_TAGS[0]])
    code, result = run("diff", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "invalid")
    assert [each["key"] for each in result["changes"]] == ["Bad", SYNC_TAGS[0].tag_name]
    assert result["counts"]["tags"]["add"] == 2
    assert [each.split(":")[0] for each in result["error"]["details"]] == ["Tag 'Bad'"]
    assert (result["changed_in_cmore"], result["push_refusal"]) == ([], None)
    assert result["push_counts_uses"] is False


def test_diff_says_that_the_project_changed_also_beside_an_invalid_record(run: Run) -> None:
    ws = str(run.workspace)
    run("pull", ws)
    run.edit(tags=[Tag("Bad", TagDataType.DISCRETE, "Q1", Device("click"))])
    _changed_in_cmore(run)
    code, result = run("diff", ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "invalid")
    assert result["changed_in_cmore"] == ["messages"]
    assert result["push_refusal"]["code"] == "changed_since_pull"
    out = io.StringIO()
    env = Env(system=lambda: run.system, database=run.db, out=out, step_times=FAST)
    assert main(["diff", ws], env) == EXIT_REFUSED
    parts = ("+ tag Bad", "messages changed since the pull", "Tag 'Bad'")
    places = [out.getvalue().index(part) for part in parts]
    assert places == sorted(places)


@pytest.mark.parametrize("number", [0, -1])
def test_push_refuses_message_numbers_below_one(run: Run, number: int) -> None:
    run("pull", str(run.workspace))
    path = run.workspace / "messages.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["messages"].append({"number": number, "texts": ["Filling"]})
    path.write_text(json.dumps(document), encoding="utf-8")
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "workspace")
    assert result["error"]["details"] == [f"Message {number}: C-more numbers messages from 1."]
    assert run.db.writes == []


def test_push_names_the_field_and_the_range_of_a_message_that_cmore_refuses(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(messages=[Message(40, ("a",), text_size=0)])
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "invalid")
    assert result["error"]["details"] == ["Message 40: text_size is 0. C-more accepts 1 to 500."]
    assert run.db.writes == []


def test_push_refuses_a_taken_event_number_and_writes_nothing(run: Run) -> None:
    renumber(run.db, 1, 5, 5)
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS, events=[alarm_event(20)])
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "invalid")
    assert len(result["error"]["details"]) == 2  # EventID and ActionID
    assert run.db.writes == [] and run.system.posted == []


def test_push_refuses_a_workspace_of_another_project(run: Run) -> None:
    run("pull", str(run.workspace))
    _open_project(run, "other.cmpv")
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "other_project")


def test_push_reports_a_rolled_back_write_as_exit_5(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    run.db.fail_write = "Jet refused it"
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_DATABASE, "write_failed")
    assert run.system.posted == []


def test_push_reports_a_failed_tag_name_database_step_as_exit_4(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    run.system.dialog_opens = False
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "tag_name_database")
    assert result["written"] is True
    assert "close it with OK" in result["error"]["message"]
    # The snapshot follows the write, so the next push has nothing to do and does not refuse.
    run.system.dialog_opens = True
    code, again = run("push", str(run.workspace))
    assert (code, again["written"]) == (EXIT_OK, False)


def test_push_reports_a_failed_read_back_as_exit_4(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])

    def lose_the_tag() -> None:
        run.db.tables["Tag"] = [r for r in run.db.tables["Tag"] if r["TagName"] != "Sync Bit"]

    run.db.on_write = lose_the_tag
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "read_back")
    assert cli.ASK_TO_SAVE in result["error"]["message"]
    assert run.system.posted == []


def test_screenshot_writes_a_png_and_says_if_it_is_blank(run: Run, tmp_path: Path) -> None:
    code, result = run("screenshot", str(tmp_path / "s.png"))
    assert code == EXIT_OK
    assert (result["width"], result["blank"]) == (2, False)
    assert run.system.captured == 0x3003
    run.system.capture_result = Capture(1, 1, bytes(4))
    code, result = run("screenshot", str(tmp_path / "t.png"))
    assert (code, result["blank"]) == (EXIT_OK, True)


def png_size(path: Path) -> tuple[int, int]:
    return struct.unpack(">II", path.read_bytes()[16:24])


@pytest.mark.parametrize("read", ["capture", "text"])
@pytest.mark.parametrize(
    ("error", "message"),
    [
        (NoAnswer(0x3003), "C-more does not answer. Wait until it does"),
        (WindowGone(0x3003), "C-more closed the window of the screen before pycmore had"),
    ],
)
def test_screenshot_says_why_there_is_no_picture(
    run: Run,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    read: str,
    error: Exception,
    message: str,
) -> None:
    def fail(hwnd: int) -> None:
        raise error

    monkeypatch.setattr(run.system, read, fail)
    code, result = run("screenshot", str(tmp_path / "s.png"))
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "no_screen")
    assert message in result["error"]["message"]


def test_screenshot_saves_the_screen_and_full_saves_the_canvas(run: Run, tmp_path: Path) -> None:
    run.system.capture_result = canvas_capture(CANVAS, T4W_SCREEN)
    path = tmp_path / "s.png"
    code, result = run("screenshot", str(path))
    assert (code, result["width"], result["height"]) == (EXIT_OK, 480, 272)
    assert (result["cropped"], result["blank"], result["note"]) == (True, False, "")
    assert png_size(path) == (480, 272)
    code, result = run("screenshot", str(path), "--full")
    assert (code, result["width"], result["height"], result["cropped"]) == (EXIT_OK, *CANVAS, False)
    assert png_size(path) == CANVAS


def test_screenshot_saves_the_canvas_and_says_so_when_the_edge_is_not_clear(
    run: Run, tmp_path: Path
) -> None:
    run.system.capture_result = canvas_capture(CANVAS, (10, 10, 60, 40, RED))
    path = tmp_path / "s.png"
    lines = run.text("screenshot", str(path))
    assert lines[0] == f"Saved 1368x645 of plant.cmpv - #1 Screen 1 to {path}."
    assert "could not tell where the screen ends" in lines[1]
    assert png_size(path) == CANVAS


def test_a_workspace_with_an_invalid_record_names_it(run: Run) -> None:
    run("pull", str(run.workspace))
    path = run.workspace / "events.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["events"][0]["trigger"]["type"] = "schedule"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(WorkspaceError, match="Event 1"):
        read_workspace(run.workspace)
    code, result = run("diff", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "workspace")


def test_push_refuses_when_the_guard_sees_a_change_after_the_read(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])

    def cmore_edits() -> None:
        run.db.tables["Message"][0]["String1"] = "changed in C-more"

    run.db.before_write = cmore_edits
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "changed_since_pull")
    assert result["written"] is False
    assert "Sync Bit" not in [r["TagName"] for r in run.db.tables["Tag"]]
    assert run.system.posted == []


def test_push_checks_that_cmore_is_idle_again_after_the_backup(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    backup = cli._backup

    def backup_then_open_a_dialog(*args: Any) -> Path:
        path = backup(*args)
        run.system.extra = [DIALOG]
        return path

    monkeypatch.setattr(cli, "_backup", backup_then_open_a_dialog)
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "busy")
    assert run.db.writes == []


def test_push_reports_a_write_of_unknown_state_as_exit_4(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])
    run.db.lost_answer = True
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "write_unknown")
    assert cli.ASK_TO_SAVE in result["error"]["message"]
    assert result["written"] is None
    assert result["backup"] in result["error"]["message"]
    assert run.system.posted == []


def test_push_reports_a_failed_read_after_the_write_as_exit_4(run: Run) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])

    def fail(sql: str) -> Table:
        raise JetError("The Jet worker did not answer within 60 s.")

    run.db.on_write = lambda: setattr(run.db, "query", fail)
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "database")
    assert result["written"] is True
    assert "pycmore wrote the records, but a later step failed" in result["error"]["message"]
    assert result["backup"] in result["error"]["message"]


def test_push_reports_any_other_error_after_the_write_as_exit_4(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    run("pull", str(run.workspace))
    run.edit(tags=SYNC_TAGS[:1])

    def fail(*args: Any) -> None:
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(workspace, "write_base", fail)
    code, result = run("push", str(run.workspace))
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "after_write")
    assert result["written"] is True
    assert "PermissionError" in result["error"]["message"]


def test_pull_leaves_out_message_zero(run: Run) -> None:
    messages = run.db.tables["Message"]
    messages.append({**messages[0], "MsgID": 0})
    code, result = run("pull", str(run.workspace))
    assert code == EXIT_OK, result
    assert result["left_out"]["messages"]["0"] == "C-more numbers messages from 1"
    assert [message.number for message in read_workspace(run.workspace).messages] == [8]
    code, result = run("get", "message", "0")
    said = "pycmore does not show message 0, because C-more numbers messages from 1."
    assert (code, result["error"]["message"]) == (EXIT_REFUSED, said)


def test_pull_leaves_out_a_tag_that_a_tag_csv_cannot_hold(run: Run) -> None:
    run.db.tables["Tag"].append(_tag(10040, 1, "Pump \u2713", 0))
    code, result = run("pull", str(run.workspace))
    assert code == EXIT_OK, result
    assert "cp1252" in result["left_out"]["tags"]["Pump \u2713"]
    assert "Pump" not in (run.workspace / "tags.csv").read_text(encoding="cp1252")


def _change(table: str, row: int, **cells: Any) -> Callable[[Run], None]:
    """Return a function that writes *cells* to a row of *table*."""
    return lambda run: run.db.tables[table][row].update(cells)


HALF = "a\ud800b"
NO_HALF = "half of a surrogate pair"


@pytest.mark.parametrize(
    ("change", "kind", "key", "reason"),
    [
        (_change("Tag", 2, TagName="Timer\nDone"), "tags", "Timer\nDone", "a line break"),
        (_change("Tag", 2, Address="4\r"), "tags", "Timer Done", "a line break"),
        (_change("Tag", 2, TagName=HALF), "tags", HALF, "cp1252"),
        (_change("Tag", 2, DataCount=None), "tags", "Timer Done", "its DataCount is empty"),
        (_change("Tag", 2, ArrayStart=None), "tags", "Timer Done", "its ArrayStart is empty"),
        (_change("Tag", 2, Bit=None), "tags", "Timer Done", "its Bit is empty"),
        (_change("Device", 1, DeviceName="DEV\n1"), "tags", "Timer Done", "a line break"),
        (_change("Device", 1, Protocol=None), "tags", "Timer Done", "cannot use its device"),
        (_change("Message", 0, String2=HALF), "messages", "8", NO_HALF),
        (_change("Message", 0, SoundFile=HALF), "messages", "8", NO_HALF),
        (_change("Message", 0, TextSize=None), "messages", "8", "its TextSize is empty"),
        (_change("Message", 0, TextForeColor=None), "messages", "8", "its TextForeColor is empty"),
        (_change("Message", 0, SoundRepeat=None), "messages", "8", "its SoundRepeat is empty"),
        (_change("Alarm", 1, EventName=HALF), "events", "2", NO_HALF),
        (_change("AlarmActionAlarm", 1, Text1=HALF), "events", "2", NO_HALF),
        (_change("AlarmActionAlarm", 1, AlarmBackColor=None), "events", "2", "AlarmBackColor"),
        (_change("AlarmEventTag", 1, TagID=None), "events", "2", "its TagID is empty"),
        (_change("AlarmEventTag", 1, LimitMin=None), "events", "2", "its LimitMin is empty"),
        (_change("AlarmEventTag", 1, LimitMax=float("inf")), "events", "2", "its LimitMax is not"),
        (_change("AlarmEventTag", 1, LimitMax=float("nan")), "events", "2", "its LimitMax is not"),
    ],
)
def test_pull_and_list_leave_out_a_record_that_no_file_can_hold(
    run: Run, change: Callable[[Run], None], kind: str, key: str, reason: str
) -> None:
    change(run)
    ws = str(run.workspace)
    code, result = run("list", kind)
    assert code == EXIT_OK, result
    assert reason in result["left_out"][key]
    code, result = run("pull", ws)
    assert code == EXIT_OK, result
    assert reason in result["left_out"][kind][key]
    # The rest is there, and the workspace works.
    code, result = run("diff", ws)
    assert (code, result["changes"], result["push_refusal"]) == (EXIT_OK, [], None)
    records = read_workspace(run.workspace)
    assert sum(len(getattr(records, name)) for name in KINDS) >= 3


@pytest.mark.parametrize("bad", ["\x00", "\x01", "\x7f"])
def test_push_refuses_a_control_character_in_a_message_and_an_event(run: Run, bad: str) -> None:
    ws = str(run.workspace)
    run("pull", ws)
    alarm = replace(SYNC_EVENT.actions[0], texts=(f"a{bad}",))
    event = replace(SYNC_EVENT, name=f"b{bad}", actions=(alarm,))
    run.edit(
        tags=SYNC_TAGS,
        messages=[replace(SYNC_MESSAGE, texts=("Two\nlines\there", f"c{bad}"))],
        events=[event],
    )
    code, result = run("push", ws)
    assert (code, result["error"]["code"], result["written"]) == (EXIT_REFUSED, "invalid", False)
    words = f"is not valid. It has a control character (U+{ord(bad):04X}). Remove it."
    assert result["error"]["details"] == [
        f"Message {SYNC_MESSAGE.number}: String2 {words}",
        f"Event {SYNC_EVENT.number}: EventName {words}",
    ]
    assert run.db.writes == []


def test_push_refuses_a_control_character_but_pull_keeps_that_of_the_project(run: Run) -> None:
    run.db.tables["Tag"].append(_tag(10040, 1, "Old\x7f", 0))
    ws = str(run.workspace)
    assert run("pull", ws)[0] == EXIT_OK
    path = run.workspace / "tags.csv"
    held = path.read_bytes()
    assert b'"Old\x7f"' in held and run("diff", ws)[1]["changes"] == []
    path.write_bytes(held + b'0,"<INTERNAL>","a\x00b","Discrete",1,0,"",0,0\r\n')
    code, result = run("push", ws)
    assert (code, result["error"]["code"], result["written"]) == (EXIT_REFUSED, "invalid", False)
    assert result["error"]["details"] == [
        "Tag 'a\\x00b': its name is not valid. It has a control character (U+0000). Remove it."
    ]


def test_screenshot_to_a_missing_folder_exits_1(run: Run, tmp_path: Path) -> None:
    code, result = run("screenshot", str(tmp_path / "missing" / "s.png"))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "file")
    assert "Check that the folder exists" in result["error"]["message"]


def test_param_kinds_are_oledb_type_names() -> None:
    result = plan(project(), SYNC_TAGS, [SYNC_MESSAGE], [SYNC_EVENT])
    kinds = {p.kind for s in result.statements for p in s.params}
    assert kinds <= {
        "Integer",
        "SmallInt",
        "UnsignedTinyInt",
        "Boolean",
        "Double",
        "VarWChar",
        "LongVarWChar",
    }
    assert Statement("x", (Param("Integer", 1),)).to_json()["params"] == [["Integer", 1]]
