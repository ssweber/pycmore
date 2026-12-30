"""Fakes of the window and database layers of `pycmore.live`, for the unit tests.

`FakeDatabase` holds a small project, shaped as the fixture project's `EA_.mdb` (the
TagIDs, EventIDs and ActionIDs follow on from the fixture's), and runs the SELECT, INSERT,
UPDATE and DELETE statements that `pycmore.live` sends. It keeps its rows in the
`EA_.mdb` of `FakeSystem` too, so a copy of the file is a backup of the rows. `FakeSystem` plays one EA-PGM whose Tag
Name Database opens on command 40396 and closes when its OK button is pressed. `FakeScreens`
is a `FakeSystem` whose project has several screens.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from pycmore.live._editors import program_name
from pycmore.live._jet import Guard, JetError, Statement, Table
from pycmore.live._win32 import (
    ROLE_LISTITEM,
    ROLE_PUSHBUTTON,
    Accessible,
    Capture,
    Control,
    ListItem,
    NoAnswer,
    System,
    Window,
    WindowGone,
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


_SELECT = re.compile(
    r"^SELECT (?P<columns>.+) FROM \[(?P<table>\w+)\](?: ORDER BY (?P<order>.+))?$"
)
_INSERT = re.compile(
    r"^INSERT INTO \[(?P<table>\w+)\] \((?P<columns>.+)\) VALUES \((?P<marks>.+)\)$"
)
_UPDATE = re.compile(r"^UPDATE \[(?P<table>\w+)\] SET (?P<sets>.+) WHERE (?P<where>.+)$")
_DELETE = re.compile(r"^DELETE FROM \[(?P<table>\w+)\] WHERE (?P<where>.+)$")
_NAME = re.compile(r"\[(\w+)\]")
#: The columns of each table, also of one with no rows.
_COLUMNS = {name: tuple(rows[0]) for name, rows in project_tables().items()}


class FakeDatabase:
    """Runs the statements of `pycmore.live` against rows in memory.

    `writes` records each call of `write`. Set `fail_write` to make the next write raise
    `JetError`, with nothing changed. Set `lost_answer` to make it change the rows and then
    raise `JetError` as a worker that died before it answered. `before_write` runs before
    the guards, as a change by C-more between the read and the write. `object_uses` holds the
    TagID of each object on a screen that uses a tag, for `count_uses`.
    """

    def __init__(self, tables: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.tables = tables if tables is not None else project_tables()
        self.writes: list[list[Statement]] = []
        self.fail_write: str | None = None
        self.lost_answer = False
        self.before_write: Callable[[], None] | None = None
        self.on_write: Callable[[], None] | None = None
        self.object_uses: list[int] = []
        self.path: Path | None = None

    def __call__(self, path: Path) -> FakeDatabase:
        """Open the database *path*: this one, or a copy of its file."""
        if path.name != "EA_.mdb":
            return FakeDatabase(json.loads(path.read_bytes()))
        self.path = path
        self.save()
        return self

    def save(self) -> None:
        """Write the rows to the file of the open project."""
        if self.path is not None:
            self.path.write_text(json.dumps(self.tables), encoding="utf-8")

    def count_uses(self) -> None:
        """Set each `Tag.Ref`, as C-more does when its Tag Name Database closes with OK."""
        used = [*self.object_uses, *(row["TagID"] for row in self.tables.get("AlarmEventTag", []))]
        for row in self.tables["Tag"]:
            row["Ref"] = used.count(row["TagID"])
        self.save()

    def table_names(self) -> list[str]:
        return list(self.tables)

    def query_many(self, sqls: Sequence[str]) -> list[Table]:
        return [self.query(sql) for sql in sqls]

    def query(self, sql: str) -> Table:
        match = _SELECT.match(sql)
        assert match, sql
        rows = self.tables[match["table"]]
        columns = tuple(_NAME.findall(match["columns"]))
        if match["columns"] == "*":
            columns = tuple(rows[0]) if rows else _COLUMNS[match["table"]]
        if match["order"]:
            order = _NAME.findall(match["order"])
            rows = sorted(rows, key=lambda r: [r[c] for c in order])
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
                # Jet stores null in a column that an INSERT does not name.
                rows = copy[match["table"]]
                row = dict.fromkeys(rows[0] if rows else _COLUMNS[match["table"]])
                assert set(columns) <= set(row), statement.sql
                copy[match["table"]].append({**row, **dict(zip(columns, values, strict=True))})
                counts.append(1)
            elif match := _DELETE.match(statement.sql):
                keys = _NAME.findall(match["where"])
                rows = copy[match["table"]]
                kept = [
                    r for r in rows if any(r[k] != v for k, v in zip(keys, values, strict=True))
                ]
                copy[match["table"]] = kept
                counts.append(len(rows) - len(kept))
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
        self.save()
        if self.lost_answer:
            raise JetError("The Jet worker did not answer within 60 s.")
        return counts


MAIN = Window(
    0x1000, "Afx:00400000:b:00010003", "C-more HMI (Ver9.03) - [plant.cmpv - #1 Screen 1]", 0, True
)
DIALOG = Window(0x2000, "WindowsForms10.Window.8.app.0.1", "Tag Name Database", MAIN.hwnd, True)
OK = Control(0x2001, DIALOG.hwnd, "WindowsForms10.BUTTON.app.0.1", True, True, (0, 0, 80, 24))
CANCEL = Control(0x2002, DIALOG.hwnd, "WindowsForms10.BUTTON.app.0.1", True, True, (0, 0, 80, 24))


class FakeSystem(System):
    """One EA-PGM, pid 42, with the project plant.cmpv open.

    `extra` holds more top-level windows of EA-PGM. `dialog_opens` decides whether `dialog_command`
    shows the Tag Name Database, and `ok_closes` whether OK closes it. `on_post` and
    `after_ok` hold windows that appear when a command is posted and when OK is pressed.
    `press_works` False makes the MSAA press fail. `on_ok` runs when OK closes the dialog.
    """

    def __init__(self, temp: Path, *, pids: Sequence[int] = (42,)) -> None:
        self.temp = temp
        self.pids = list(pids)
        self.version: tuple[int, int, int, int] | None = (9, 3, 0, 0)
        self.main = MAIN
        self.extra: list[Window] = []
        self.users: list[int] = []
        self.dialog = False
        self.dialog_command = 40396
        self.dialog_opens = True
        self.ok_closes = True
        self.after_ok: list[Window] = []
        self.on_post: list[Window] = []
        self.press_works = True
        self.on_ok: Callable[[], None] | None = None
        self.ok_state = Accessible("OK", ROLE_PUSHBUTTON, 0)
        self.posted: list[int] = []
        self.clicked: list[int] = []
        self.capture_result: Capture | None = Capture(
            2, 1, bytes([0, 0, 0, 255, 255, 255, 255, 255])
        )
        self.mdi: list[Control] = [
            Control(0x3000, MAIN.hwnd, "MDIClient", True, True, (0, 0, 800, 600)),
            Control(0x3001, 0x3000, "Afx:00400000:b", True, True, (0, 0, 800, 600)),
            Control(0x3002, 0x3001, "AfxFrameOrView140u", True, True, (0, 0, 800, 600)),
            Control(0x3003, 0x3002, "Qt51519QWindowIcon", True, True, (0, 0, 640, 480)),
        ]
        self.texts = {OK.hwnd: "OK", CANCEL.hwnd: "Cancel", 0x3001: "plant.cmpv - #1 Screen 1"}
        folder = temp / f"CMv9 ({MAIN.hwnd:08X})"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "EA_.mdb").write_bytes(b"the project's database")

    def ea_pgm_processes(self) -> list[int]:
        return list(self.pids)

    def programs(self) -> dict[int, str]:
        # `ProgramSystem` and others replace the two methods.
        paths = {pid: self.exe_path(pid) for pid in self.ea_pgm_processes()}
        return {pid: program_name(path) if path else "ea-pgm.exe" for pid, path in paths.items()}

    def in_this_session(self, pid: int) -> bool:
        return True

    def exe_path(self, pid: int) -> Path | None:
        return Path("C:/Program Files (x86)/AutomationDirect/C-more/EA-PGM.exe")

    def file_version(self, path: Path) -> tuple[int, int, int, int] | None:
        return self.version

    def windows(self, pid: int) -> list[Window]:
        if pid != 42:
            return []
        main = Window(self.main.hwnd, self.main.cls, self.main.title, 0, not self.dialog)
        return [main, *([DIALOG] if self.dialog else []), *self.extra]

    def titles(self, pid: int) -> list[tuple[str, str]]:
        return [(window.cls, window.title or "") for window in self.windows(pid)]

    def exists(self, hwnd: int) -> bool:
        return True

    def text(self, hwnd: int) -> str:
        return self.texts[hwnd]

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
        if command_id == self.dialog_command and self.dialog_opens:
            self.dialog = True
        self.extra += self.on_post

    def default_action(self, hwnd: int, timeout: float) -> bool:
        self.clicked.append(hwnd)
        if not self.press_works:
            return False
        if hwnd == OK.hwnd and self.ok_closes:
            self.dialog = False
            if self.on_ok:
                self.on_ok()
        self.extra += self.after_ok
        return True

    def users_of(self, path: Path) -> list[int]:
        return list(self.users)

    def capture(self, hwnd: int) -> Capture | None:
        self.captured = hwnd
        return self.capture_result

    def temp_root(self) -> Path:
        return self.temp

    def minimized(self, hwnd: int) -> bool:
        return False

    def client_area(self, hwnd: int) -> tuple[int, int, int, int] | None:
        raise AssertionError("no test of FakeSystem reads a client area")

    def list_items(self, hwnd: int) -> list[ListItem] | None:
        raise AssertionError("no test of FakeSystem reads a list")

    def list_item(self, hwnd: int, index: int) -> ListItem | None:
        raise AssertionError("no test of FakeSystem reads a list")

    def list_item_at(self, hwnd: int, x: int, y: int) -> int | None:
        raise AssertionError("no test of FakeSystem reads a list")

    def scroll_to_item(self, hwnd: int, index: int) -> None:
        raise AssertionError("no test of FakeSystem scrolls a list")

    def post_double_click(self, hwnd: int, x: int, y: int) -> None:
        raise AssertionError("no test of FakeSystem double-clicks")

    def activate_mdi_child(self, client: int, child: int) -> None:
        raise AssertionError("no test of FakeSystem activates a screen")

    def post_close(self, hwnd: int) -> None:
        raise AssertionError("no test of FakeSystem closes a window")


CLIENT, PANEL, LIST = 0x3000, 0x4000, 0x4001
ROW, ROWS_SHOWN = 20, 3


def screen_picture(number: int) -> Capture:
    """Return the picture that `FakeScreens` paints for the screen *number*."""
    return Capture(2, 1, bytes([number, 0, 0, 255, 255, 255, 255, 255]))


class FakeClock:
    """A clock that moves only when the code sleeps."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class FakeScreens(FakeSystem):
    """An EA-PGM whose project has the screens *screens*, with the windows of *opened* open.

    `frames` lists the numbers of the open screens, the topmost first. `steps` records what
    pycmore sent, in order. The Screen List shows `ROWS_SHOWN` rows, and `scrolled` is the
    index of its first row. `item_span` is the part of a row, in pixels from its left edge, that
    the list counts as the item. C-more ignores a double-click beside it.

    The canvas paints a screen `paint_delay` captures after C-more showed it. Until then it
    holds the picture from before. `hooks` maps a step to a function that runs after it.
    Set `stuck` to a step to make C-more ignore it. `delays` maps a step to the seconds on
    `clock` that C-more takes to do it. `minimized_windows` holds the handles of minimized
    windows. `recent` holds the `remembers` screens that C-more showed last, the latest first. To
    show another one, C-more drops the oldest from it and closes its window.

    Until `clock` reaches `silent_until`, C-more does not answer. Its top-level windows then
    have no title, and each read that asks a window raises NoAnswer, as in `Win32System`. C-more does each step
    afterwards. `unheard` lists the steps that pycmore sent while C-more did not answer.

    `reads` counts the reads of a window. `before_read` runs just before each of them, with the
    number of the read. `canvas` and `list` are the handles of the canvas and of the Screen List.
    A read of a handle that is not there raises WindowGone. If `alive` is False, C-more has ended.
    """

    def __init__(self, temp: Path, screens: dict[int, str], opened: Sequence[int]) -> None:
        super().__init__(temp)
        self.screens = dict(screens)
        self.frames = list(opened)
        self.steps: list[tuple[str, int]] = []
        self.list_shown = True
        self.list_rows: list[str] | None = None
        self.scrolls = True
        self.scrolled = 0
        self.item_span = (0, 300)
        self.paint_delay = 0
        self.pictures = {n: screen_picture(n) for n in screens}
        self.painted = screen_picture(self.frames[0])
        self.unpainted = 0
        self.hooks: dict[tuple[str, int], Callable[[], None]] = {}
        self.stuck: tuple[str, int] | None = None
        self.minimized_windows: set[int] = set()
        self.remembers = 12
        self.recent = list(opened)
        self.clock = FakeClock()
        self.delays: dict[tuple[str, int], float] = {}
        self.late: list[tuple[float, Callable[[], None]]] = []
        self.silent_until = 0.0
        self.reads = 0
        self.before_read: Callable[[int], None] = lambda number: None
        self.canvas = 0x3003
        self.list = LIST
        self.alive = True
        self.unheard: list[tuple[str, int]] = []

    def title(self, number: int) -> str:
        return f"plant.cmpv - #{number} {self.screens[number]}"

    def _do(self, kind: str, number: int, effect: Callable[[], None]) -> None:
        """Record a step and do *effect*, at once or after the delay of the step. Then run the
        hook of the step."""
        self.steps.append((kind, number))
        if self.silent:
            self.unheard.append((kind, number))
        if self.stuck != (kind, number):
            delay = self.delays.get((kind, number), 0)
            if delay or self.silent:
                self.late.append((self.clock() + delay, effect))
            else:
                effect()
        if hook := self.hooks.pop((kind, number), None):
            hook()

    def _read(self) -> bool:
        """Count a read, and return whether C-more answers it."""
        self.reads += 1
        self.before_read(self.reads)
        self.tick()
        return not self.silent

    def _read_window(self, hwnd: int) -> None:
        """Count a read that asks the window *hwnd*. Raise as `Win32System` does."""
        answers = self._read()
        if not self.exists(hwnd):
            raise WindowGone(hwnd)
        if not answers:
            raise NoAnswer(hwnd)

    def exists(self, hwnd: int) -> bool:
        there = {MAIN.hwnd, PANEL, self.list, *(0x3100 + number for number in self.frames)}
        if self.frames:
            there.add(self.canvas)
        return self.alive and hwnd in there

    def close_by_user(self, number: int) -> None:
        """Close the screen *number*, as the user can."""
        self.frames.remove(number)
        if self.frames:
            self._remember(self.frames[0])
        self.unpainted = self.paint_delay

    @property
    def silent(self) -> bool:
        return self.clock() < self.silent_until

    def tick(self) -> None:
        """Do the delayed effects whose time has come, if C-more answers."""
        if self.silent:
            return
        due = [effect for at, effect in self.late if at <= self.clock()]
        self.late = [(at, effect) for at, effect in self.late if at > self.clock()]
        for effect in due:
            effect()

    def show(self, number: int) -> None:
        """Show the screen, as C-more does after a step of pycmore or of the user."""
        if number in self.frames:
            self.frames.remove(number)
        self.frames.insert(0, number)
        self._remember(number)
        self.unpainted = self.paint_delay

    def _remember(self, number: int) -> None:
        self.recent = [number, *(n for n in self.recent if n != number)]
        forgotten = self.recent[self.remembers :]
        self.recent = self.recent[: self.remembers]
        self.frames = [n for n in self.frames if n not in forgotten]

    def windows(self, pid: int) -> list[Window]:
        answers = self._read()
        if not self.alive:
            return []
        shown = f" - [{self.title(self.frames[0])}]" if self.frames else ""
        self.main = Window(MAIN.hwnd, MAIN.cls, f"C-more HMI (Ver9.03){shown}", 0, True)
        windows = super().windows(pid)
        return windows if answers else [replace(w, title=None) for w in windows]

    def text(self, hwnd: int) -> str:
        self._read_window(hwnd)
        if hwnd == MAIN.hwnd:
            return self.main.title or ""
        return "Screen List" if hwnd == PANEL else self.title(hwnd - 0x3100)

    def controls(self, hwnd: int) -> list[Control]:
        if hwnd != MAIN.hwnd:
            return super().controls(hwnd)
        self._read()
        if not self.alive:
            raise WindowGone(hwnd)
        area = (0, 0, 800, 600)
        found = [Control(CLIENT, MAIN.hwnd, "MDIClient", True, True, area)]
        for place, number in enumerate(self.frames):
            frame = 0x3100 + number
            found.append(Control(frame, CLIENT, "Afx:00400000:b", True, True, area))
            if place == 0:
                found.append(Control(self.canvas, frame, "Qt51519QWindowIcon", True, True, area))
        shown = self.list_shown
        found.append(Control(PANEL, MAIN.hwnd, "Afx:1", shown, True, area))
        found.append(Control(self.list, PANEL, "SysListView32", shown, True, area))
        # Another list of C-more, outside the Screen List.
        found.append(Control(0x4100, MAIN.hwnd, "SysListView32", True, True, area))
        return found

    def capture(self, hwnd: int) -> Capture | None:
        self._read_window(hwnd)
        if self.unpainted:
            self.unpainted -= 1
        else:
            self.painted = self.pictures[self.frames[0]]
        return self.painted

    def minimized(self, hwnd: int) -> bool:
        return hwnd in self.minimized_windows

    def client_area(self, hwnd: int) -> tuple[int, int, int, int] | None:
        if not self.exists(hwnd):
            raise WindowGone(hwnd)
        return (100, 200, 250, 200 + ROW * ROWS_SHOWN)

    def rows(self) -> list[str]:
        if self.list_rows is not None:
            return self.list_rows
        return [f"{number} - {name}" for number, name in sorted(self.screens.items())]

    def list_items(self, hwnd: int) -> list[ListItem] | None:
        self._read_window(hwnd)
        return [self._item(i) for i in range(len(self.rows()))]

    def list_item(self, hwnd: int, index: int) -> ListItem | None:
        self._read_window(hwnd)
        return self._item(index) if index < len(self.rows()) else None

    def _item(self, index: int) -> ListItem:
        top = 200 + ROW * (index - self.scrolled)
        return ListItem(self.rows()[index], ROLE_LISTITEM, (100, top, 400, top + ROW))

    def list_item_at(self, hwnd: int, x: int, y: int) -> int | None:
        self._read_window(hwnd)
        return self._item_at(x, y)

    def _item_at(self, x: int, y: int) -> int | None:
        index = self.scrolled + (y - 200) // ROW
        on_item = self.item_span[0] <= x - 100 < self.item_span[1]
        return index if on_item and 0 <= index < len(self.rows()) else None

    def scroll_to_item(self, hwnd: int, index: int) -> None:
        if self.scrolls and self.exists(hwnd):
            self.scrolled = min(max(self.scrolled, index - ROWS_SHOWN + 1), index)

    def post_double_click(self, hwnd: int, x: int, y: int) -> None:
        self._post_to(hwnd)
        assert hwnd == self.list and 100 <= x < 250 and 200 <= y < 200 + ROW * ROWS_SHOWN
        index = self._item_at(x, y)
        assert index is not None, "pycmore double-clicked beside the item"
        number = int(self.rows()[index].split(" - ")[0])
        self._do("open", number, lambda: self.show(number))

    def _post_to(self, hwnd: int) -> None:
        if not self.exists(hwnd):
            raise OSError(22, "Invalid window handle")

    def activate_mdi_child(self, client: int, child: int) -> None:
        assert client == CLIENT
        number = child - 0x3100
        self._do("activate", number, lambda: self.show(number) if number in self.frames else None)

    def post_close(self, hwnd: int) -> None:
        self._post_to(hwnd)
        number = hwnd - 0x3100
        self._do(
            "close", number, lambda: self.close_by_user(number) if number in self.frames else None
        )
