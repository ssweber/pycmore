"""Fakes of the window and database layers of `pycmore.live`, for the unit tests.

`FakeDatabase` holds a small project, shaped as the fixture project's `EA_.mdb` (the
TagIDs, EventIDs and ActionIDs follow on from the fixture's), and runs the SELECT, INSERT
and UPDATE statements that `pycmore.live` sends. `FakeSystem` plays one EA-PGM whose Tag
Name Database opens on command 40396 and closes when its OK button is pressed.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from pycmore.live._jet import Guard, JetError, Statement, Table
from pycmore.live._win32 import (
    ROLE_PUSHBUTTON,
    Accessible,
    Capture,
    Control,
    System,
    Window,
)

TEXTS = [f"Text{n}" for n in range(1, 33)]
STRINGS = [f"String{n}" for n in range(1, 33)]


def _tag(tag_id, device, name, data_type, memory="", address="", ref=0, count=1, **more):
    row = {
        "TagID": tag_id,
        "DeviceID": device,
        "TagName": name,
        "Ref": ref,
        "DataType": data_type,
        "DataCount": count,
        "Retentive": False,
        "MemoryType": memory,
        "Address": address,
        "Bit": 255,
        "Flag": 255,
        "ArrayStart": 0,
        "ArrayEnd": 0,
    }
    row.update(more)
    return row


def _message(number: int, *texts: str, **more: Any) -> dict[str, Any]:
    row = {
        "MsgID": number,
        "TextForeColor": -16777216,
        "TextForeBlink": False,
        "TextBackColor": -3750970,
        "TextBackBlink": False,
        "TextFontID": 0,
        "TextSize": 12,
        "Log": False,
        "LogWriteTo": 0,
        "Sound": False,
        "SoundFile": "",
        "SoundRepeat": 1,
    }
    for index, column in enumerate(STRINGS):
        row[column] = (texts[index] if index < len(texts) else "") if index < 9 else None
    row.update(more)
    return row


def _event(
    number,
    event_id,
    action_id,
    tag_id,
    name,
    text,
    *,
    enable=True,
    action=None,
    state=True,
    limits=(0, 4294967295),
    expr="0",
):
    alarm = {
        "AlarmID": number,
        "Enable": enable,
        "EventType": 0,
        "EventID": event_id,
        "Action": action or f"0 {action_id} 1",
        "EventName": name,
    }
    trigger = {
        "AlarmID": number,
        "Enable": True,
        "EventID": event_id,
        "TagID": tag_id,
        "AlarmState": state,
        "UseExpr": False,
        "LimitMin": float(limits[0]),
        "LimitMax": float(limits[1]),
        "ExprString": expr,
    }
    action_row = {"AlarmID": number, "ActionID": action_id}
    action_row.update({c: "" for c in TEXTS})
    action_row["Text1"] = text
    action_row.update(
        {
            "Log": True,
            "Confirmation": False,
            "AlarmSave": False,
            "AlarmSaveTo": 0,
            "AlarmDisplay": True,
            "AlarmTextColor": -16777216,
            "AlarmBackColor": -3750970,
            "AlarmTextBlink": False,
            "AlarmBackBlink": False,
        }
    )
    return alarm, trigger, action_row


def project_tables() -> dict[str, list[dict[str, Any]]]:
    """Return the rows of a small project, keyed by table."""
    events = [
        _event(1, 1, 1, 10003, "Pump fault", "Pump fault"),
        _event(2, 2, 2, 10006, "Overspeed", "Speed out of range", state=False, limits=(-120, 1500)),
        _event(3, 3, 3, 10004, "Timer done", "Timer done", enable=False, state=False),
        # An alarm and a sound, as event 4 of the fixture.
        _event(4, 4, 4, 10003, "Two actions", "Alarm and sound", action="0 4 0,3 1 1"),
    ]
    return {
        "Device": [
            {"DeviceID": 1, "DeviceName": "<INTERNAL>", "Protocol": 0},
            {"DeviceID": 2, "DeviceName": "DEV001", "Protocol": 113},
        ],
        "Tag": [
            _tag(1, 1, "SYS Run", 0),
            _tag(10003, 2, 'Bit "Q"', 0, "C", "3", ref=2),
            _tag(10004, 2, "Timer Done", 0, "T", "4"),
            _tag(10005, 2, "Ctr Done", 0, "CT", "5"),
            _tag(10006, 2, "Speed SP", 1, "DS", "7", ref=1),
            _tag(10016, 1, "Int Bit", 0),
            _tag(10017, 2, "Bit of word", 1, "DS", "9", Bit=3),
            _tag(10019, 1, "Recipe Name", 8, count=12),
        ],
        "Message": [
            _message(8, "Tank level low", "Füllstand niedrig"),
            _message(
                12, "\x073208<String>Only Language 1 has text\x1b\x0b2\x0b10015\x0b0\x0b0\x0b"
            ),
        ],
        "Alarm": [e[0] for e in events],
        "AlarmEventTag": [e[1] for e in events],
        "AlarmActionAlarm": [e[2] for e in events],
    }


def shared_number_tables() -> dict[str, list[dict[str, Any]]]:
    """Return a project whose events 5 to 7 have the kinds and the numbers of issue #55.

    Event 5 has a tag combination trigger, whose row is in a table that pycmore does not read.
    Its numbers are larger than those of every tag trigger and Alarm action. Events 5 to 7
    each have a Message Box action.
    """
    tables = project_tables()
    for number, event_id, action_id in ((5, 7, 7), (6, 5, 5), (7, 6, 6)):
        alarm, trigger, _ = _event(
            number, event_id, action_id, 10003, f"Box {number}", "", action=f"9 {action_id} 1"
        )
        tables["Alarm"].append(alarm)
        if number == 5:
            alarm["EventType"] = 3
        else:
            tables["AlarmEventTag"].append(trigger)
    return tables


_SELECT = re.compile(r"^SELECT (?P<columns>.+) FROM \[(?P<table>\w+)\] ORDER BY (?P<order>.+)$")
_INSERT = re.compile(
    r"^INSERT INTO \[(?P<table>\w+)\] \((?P<columns>.+)\) VALUES \((?P<marks>.+)\)$"
)
_UPDATE = re.compile(r"^UPDATE \[(?P<table>\w+)\] SET (?P<sets>.+) WHERE (?P<where>.+)$")
_NAME = re.compile(r"\[(\w+)\]")


class FakeDatabase:
    """Runs the statements of `pycmore.live` against rows in memory.

    `writes` records each call of `write`. Set `fail_write` to make the next write raise
    `JetError`, with nothing changed. Set `lost_answer` to make it change the rows and then
    raise `JetError` as a worker that died before it answered. `before_write` runs before
    the guards, as a change by C-more between the read and the write.
    """

    def __init__(self, tables: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.tables = tables if tables is not None else project_tables()
        self.writes: list[list[Statement]] = []
        self.fail_write: str | None = None
        self.lost_answer = False
        self.before_write: Callable[[], None] | None = None
        self.on_write: Callable[[], None] | None = None

    def __call__(self, path: Path) -> FakeDatabase:
        return self

    def query_many(self, sqls: Sequence[str]) -> list[Table]:
        return [self.query(sql) for sql in sqls]

    def query(self, sql: str) -> Table:
        match = _SELECT.match(sql)
        assert match, sql
        columns = tuple(_NAME.findall(match["columns"]))
        order = _NAME.findall(match["order"])
        rows = sorted(self.tables[match["table"]], key=lambda r: [r[c] for c in order])
        values = tuple(tuple(r[c] for c in columns) for r in rows)
        text = json.dumps([columns, values], default=str)
        return Table(
            columns,
            ("Object",) * len(columns),
            values,
            hashlib.sha256(text.encode("utf-8")).hexdigest(),
        )

    def write(self, statements: Sequence[Statement], guards: Sequence[Guard] = ()) -> list[int]:
        self.writes.append(list(statements))
        if self.before_write:
            self.before_write()
        if self.fail_write:
            raise JetError(self.fail_write, nothing_written=True)
        for guard in guards:
            if self.query(guard.sql).hash != guard.hash:
                raise JetError(
                    f"The database changed since pycmore read it: {guard.sql}",
                    nothing_written=True,
                    code="guard",
                )
        copy = {name: [dict(r) for r in rows] for name, rows in self.tables.items()}
        counts = []
        for statement in statements:
            values = [p.value for p in statement.params]
            if match := _INSERT.match(statement.sql):
                columns = _NAME.findall(match["columns"])
                copy[match["table"]].append(dict(zip(columns, values, strict=True)))
                counts.append(1)
            else:
                match = _UPDATE.match(statement.sql)
                assert match, statement.sql
                sets = _NAME.findall(match["sets"])
                keys = _NAME.findall(match["where"])
                new, where = values[: len(sets)], values[len(sets) :]
                hits = [
                    r
                    for r in copy[match["table"]]
                    if all(r[k] == v for k, v in zip(keys, where, strict=True))
                ]
                for row in hits:
                    row.update(zip(sets, new, strict=True))
                counts.append(len(hits))
            if statement.expect is not None and counts[-1] != statement.expect:
                raise JetError(f"{statement.sql} changed {counts[-1]} rows.", nothing_written=True)
        self.tables = copy
        if self.on_write:
            self.on_write()
        if self.lost_answer:
            raise JetError("The Jet worker did not answer within 60 s.")
        return counts


MAIN = Window(
    0x1000, "Afx:00400000:b:00010003", "C-more HMI (Ver9.03) - [plant.cmpv - #1 Screen 1]", 0, True
)
DIALOG = Window(0x2000, "WindowsForms10.Window.8.app.0.1", "Tag Name Database", MAIN.hwnd, True)
OK = Control(0x2001, DIALOG.hwnd, "WindowsForms10.BUTTON.app.0.1", "OK", True, True, (0, 0, 80, 24))
CANCEL = Control(
    0x2002, DIALOG.hwnd, "WindowsForms10.BUTTON.app.0.1", "Cancel", True, True, (0, 0, 80, 24)
)


class FakeSystem(System):
    """One EA-PGM, pid 42, with the project plant.cmpv open.

    `extra` holds more top-level windows of EA-PGM. `dialog_opens` decides whether command
    40396 shows the Tag Name Database, and `ok_closes` whether OK closes it. `on_post` and
    `after_ok` hold windows that appear when a command is posted and when OK is pressed.
    `press_works` False makes the MSAA press fail.
    """

    def __init__(self, temp: Path, *, pids: Sequence[int] = (42,)) -> None:
        self.temp = temp
        self.pids = list(pids)
        self.version: tuple[int, int, int, int] | None = (9, 3, 0, 0)
        self.main = MAIN
        self.extra: list[Window] = []
        self.users: list[int] = []
        self.dialog = False
        self.dialog_opens = True
        self.ok_closes = True
        self.after_ok: list[Window] = []
        self.on_post: list[Window] = []
        self.press_works = True
        self.ok_state = Accessible("OK", ROLE_PUSHBUTTON, 0)
        self.posted: list[int] = []
        self.clicked: list[int] = []
        self.capture_result: Capture | None = Capture(
            2, 1, bytes([0, 0, 0, 255, 255, 255, 255, 255])
        )
        self.mdi: list[Control] = [
            Control(0x3000, MAIN.hwnd, "MDIClient", "", True, True, (0, 0, 800, 600)),
            Control(
                0x3001,
                0x3000,
                "Afx:00400000:b",
                "plant.cmpv - #1 Screen 1",
                True,
                True,
                (0, 0, 800, 600),
            ),
            Control(0x3002, 0x3001, "AfxFrameOrView140u", "", True, True, (0, 0, 800, 600)),
            Control(0x3003, 0x3002, "Qt51519QWindowIcon", "EA-PGM", True, True, (0, 0, 640, 480)),
        ]
        folder = temp / f"CMv9 ({MAIN.hwnd:08X})"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "EA_.mdb").write_bytes(b"the project's database")

    def ea_pgm_processes(self) -> list[int]:
        return list(self.pids)

    def exe_path(self, pid: int) -> Path | None:
        return Path("C:/Program Files (x86)/AutomationDirect/C-more/EA-PGM.exe")

    def file_version(self, path: Path) -> tuple[int, int, int, int] | None:
        return self.version

    def windows(self, pid: int) -> list[Window]:
        if pid != 42:
            return []
        main = Window(self.main.hwnd, self.main.cls, self.main.title, 0, not self.dialog)
        return [main, *([DIALOG] if self.dialog else []), *self.extra]

    def controls(self, hwnd: int) -> list[Control]:
        if hwnd == DIALOG.hwnd and self.dialog:
            return [OK, CANCEL]
        if hwnd == MAIN.hwnd:
            return list(self.mdi)
        return []

    def accessible(self, hwnd: int) -> Accessible | None:
        return self.ok_state if hwnd == OK.hwnd else None

    def post_command(self, hwnd: int, command_id: int) -> None:
        self.posted.append(command_id)
        if command_id == 40396 and self.dialog_opens:
            self.dialog = True
        self.extra += self.on_post

    def default_action(self, hwnd: int, timeout: float) -> bool:
        self.clicked.append(hwnd)
        if not self.press_works:
            return False
        if hwnd == OK.hwnd and self.ok_closes:
            self.dialog = False
        self.extra += self.after_ok
        return True

    def users_of(self, path: Path) -> list[int]:
        return list(self.users)

    def capture(self, hwnd: int) -> Capture | None:
        self.captured = hwnd
        return self.capture_result

    def temp_root(self) -> Path:
        return self.temp
