"""Read the tags, messages and events of an open project's `EA_.mdb`, and plan a write.

`read_project` turns the rows into pycmore's records: `Tag`, `Message` and `Event`. `plan`
checks records against the database and returns the SQL statements that add or update
them. The statements write the rows that C-more's own import writes for the same records.
tests/test_cli_live.py checks this. It compares every row of the device, tag, message and
event tables after a push with the rows after C-more 9.03 imports the same records. The rows
are these:

- An added tag gets the next `TagID` after the largest one of the user's tags, or the first one
  of `Editor.user_tag_ids` if there is none. Its `Ref` is 0. The statements split
  a CLICK address into its letters (`MemoryType`) and the rest (`Address`), as the user wrote
  it. `X001` becomes `X` and `001`. `X1` becomes `X` and `1`. `Bit` and `Flag` are 255.
  `pycmore._addresses` has the rules for the other PLCs. An update keeps `TagID` and `Ref`, and
  all four columns if the address and the PLC stay the same.
- An added message fills `String1` to `String9`, with "" for an empty text, and leaves
  `String10` to `String32` null. Its `TextFontID` and `LogWriteTo` are 0.
- An added event is one row each in `Alarm`, `AlarmEventTag` and `AlarmActionAlarm`.
  `AlarmID` is the event number. `EventID` is one more than the number of rows in
  `AlarmEventTag`, and `ActionID` one more than the number of rows in `AlarmActionAlarm`.
  C-more numbers each trigger table and each action table on its own, so two tables can hold
  the same number. `Action` is `0 <ActionID> 1`. `AlarmState` is True only for the state ON.
  `ExprString` is `1` for Inside Range and `0` for every other state. `AlarmSaveTo` is 255
  when `save_to_sd` is set, and 0 when it is not. `Text10` to `Text32` are "".
- C-more's import also numbers the rows of every other event again, from 1 in each table, in
  the order of `AlarmID`. A push leaves those rows as they are. If the number that C-more
  would give an added event is already in the same table, `plan` refuses to add events.
  tests/fixtures/cmore/v9.03/event-ids/README.md describes the runs that showed these rules.
- An event update keeps `EventID` and `ActionID`, and sets `Alarm.Enable` to True. C-more's
  import does the same. It enables an event that was disabled. An update that sets
  `save_to_sd` writes `AlarmSaveTo` 255.
- An update that leaves `save_to_sd` as it was keeps the stored `AlarmSaveTo`. No test has
  compared this with C-more's import for a stored value other than 0 or 255.

The statements never write `Tag.Ref` of a tag that exists. C-more sets `Ref` when its Tag
Name Database closes with OK.

In a project of the EA9 editor or of C-more Micro, an added tag gets the number after the largest one
below 30001, and a color is a number of the palette. An alarm of the EA9 editor has only the columns
`Text1` to `Text9`. tests/test_cli_ea9_live.py compares the rows with those that the editor imports, and
finds no difference.

tests/test_cli_micro_live.py compares the rows with those that EA1-PGM 4.51 imports. It names the
differences: the import writes null for an empty text, and it can skip TagIDs.

tests/test_plcs_live.py compares the rows of the tags of each kind of PLC, in the three programs.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Generator, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields, replace
from math import isfinite
from typing import Any, TypeVar

from .._addresses import PROTOCOLS, address_cells, address_text, check_address, spelled
from .._common import LANGUAGE_COUNT, OPT_OUT, shown, word_list
from .._plcs import digits_problem, micro_problem, modbus_by_number, to_check
from ..colors import Color
from ..events import (
    AlarmAction,
    Event,
    TagTrigger,
    TriggerDataType,
    TriggerState,
    check_events,
)
from ..events import _data_type_for as trigger_type_for
from ..messages import Message, check_messages
from ..tags import (
    CLICK_PROTOCOL,
    DO_MORE_PROTOCOL,
    ETHERNET_KINDS,
    FIRST_STATION,
    INTERNAL_DEVICE,
    PRODUCTIVITY_KINDS,
    SERIAL_CLICK_PROTOCOL,
    SERIAL_KINDS,
    Cells,
    Device,
    Tag,
    TagDataType,
    csv_fields,
    device_name,
    protocol_id,
    tag_text_problem,
)
from ._editors import CM5, Editor, Limits
from ._jet import Guard, JetDatabase, Param, Statement, Table

R = TypeVar("R", Message, Event)

#: `Tag.DataType` holds the index of the data type in this tuple.
DATA_TYPES = tuple(TagDataType)
#: The protocol numbers of the drivers for a CLICK, as in the tag CSV and in `Device.Protocol`.
CLICK_PROTOCOLS = (CLICK_PROTOCOL, SERIAL_CLICK_PROTOCOL)
#: `Device.Port` of a PLC on Ethernet.
ETHERNET_PORT = 5
#: The column with the station of a CLICK or a Productivity on the serial port. The Panel Manager of C-more Micro 4.51
#: showed it as "PLC Slave Number" for a project with a CLICK that had 5 in `Addr` and 7 here.
SERIAL_STATION = "StationNumber"
#: The other columns of `Device` that say where a PLC is: two for Ethernet, and one for the serial port.
IP_ADDRESS, TCP_PORT, SERIAL_PORT = "PLCIPAddress", "PLCPort", "Port"
_NEW_ADDRESS: Mapping[str, str | int] = {
    TCP_PORT: "502",
    SERIAL_PORT: 1,
    "StationNumber": FIRST_STATION,
    "Addr": FIRST_STATION,
}
_NEW_DO_MORE: Mapping[str, str | int] = {**_NEW_ADDRESS, TCP_PORT: "28784", SERIAL_STATION: 0}


def new_address(protocol: int) -> Mapping[str, str | int]:
    """Return what a new PLC has there, for the drivers in `pycmore.tags.KINDS`.

    A file can have these values also if nobody typed them. For another driver, the function returns the values of a CLICK. No
    one has compared them with a new PLC of that driver.
    """
    return _NEW_DO_MORE if protocol == DO_MORE_PROTOCOL else _NEW_ADDRESS


# The largest number that `DataCount`, `ArrayStart`, `ArrayEnd` and `Ref` of a tag can hold.
MAX_SMALL_INT = 0x7FFF
#: The section of the guide for an added event whose number is taken.
TAKEN_NUMBER_GUIDE = (
    '"If an event number is already taken" in the guide '
    "(https://pyrung.com/pycmore/guides/command-details/#if-an-event-number-is-already-taken)"
)
#: The kinds of record that the live commands read and write. Each has a hash of its tables.
KINDS = ("tags", "messages", "events")

#: `Alarm.EventType` of an event whose trigger is one tag.
TAG_EVENT = 0
#: Why pycmore does not show an event with another `Alarm.EventType`. C-more's Event Manager
#: shows the type "Tag" for a combination of tags too. Its trigger is in `AlarmEventTagComb`.
TRIGGER_REASONS = {
    1: "its trigger is a date and time",
    2: "its trigger is a screen",
    3: "its trigger is a combination of tags",
}
#: The action type of an Alarm action.
ALARM_ACTION = 0
#: The action types of `Alarm.Action`. No run in this repository shows the numbers of the Mail
#: and FTP actions.
ACTION_KINDS = {
    0: "Alarm",
    1: "Tag",
    2: "Tag Copy",
    3: "Sound",
    4: "Screen Capture",
    7: "Backlight",
    8: "Screen Change",
    9: "Message Box",
    10: "Math",
}
# C-more stores an embedded value in a message or alarm text as these control characters,
# where its export shows `<!<...!>`. pycmore cannot convert between the two forms.
_EMBEDDED_CHARS = re.compile(r"[\x07\x0b\x1b]")

_TAG_COLUMNS = (
    "TagID",
    "DeviceID",
    "TagName",
    "Ref",
    "DataType",
    "DataCount",
    "Retentive",
    "MemoryType",
    "Address",
    "Bit",
    "Flag",
    "ArrayStart",
    "ArrayEnd",
)
#: The columns of a tag that say what it is.
ROW_COLUMNS = tuple(c for c in _TAG_COLUMNS if c not in ("TagID", "Ref"))
_STRINGS = tuple(f"String{n}" for n in range(1, LANGUAGE_COUNT + 1))
_MESSAGE_COLUMNS = (
    "MsgID",
    "TextForeColor",
    "TextForeBlink",
    "TextBackColor",
    "TextBackBlink",
    "TextFontID",
    "TextSize",
    "Log",
    "LogWriteTo",
    "Sound",
    "SoundFile",
    "SoundRepeat",
    *_STRINGS,
)
_TEXTS = tuple(f"Text{n}" for n in range(1, 33))
_ALARM_FIELDS = (
    "Log",
    "Confirmation",
    "AlarmSave",
    "AlarmSaveTo",
    "AlarmDisplay",
    "AlarmTextColor",
    "AlarmBackColor",
    "AlarmTextBlink",
    "AlarmBackBlink",
)
_ALL_QUERIES = {
    "Device": "SELECT [DeviceID], [DeviceName], [Protocol] FROM [Device] ORDER BY [DeviceID]",
    # Every setting of the devices, such as the IP address. No hash has them, so a new address does not
    # stop a push.
    "DeviceSettings": "SELECT * FROM [Device] ORDER BY [DeviceID]",
    # C-more's tag export lists the tags in this order.
    "Tag": "SELECT " + ", ".join(f"[{c}]" for c in _TAG_COLUMNS) + " FROM [Tag] "
    "ORDER BY [DeviceID], [TagID]",
    "Message": "SELECT " + ", ".join(f"[{c}]" for c in _MESSAGE_COLUMNS) + " FROM [Message] "
    "ORDER BY [MsgID]",
    "Alarm": "SELECT [AlarmID], [Enable], [EventType], [EventID], [Action], [EventName] "
    "FROM [Alarm] ORDER BY [AlarmID]",
    "AlarmEventTag": "SELECT [AlarmID], [Enable], [EventID], [TagID], [AlarmState], [UseExpr], "
    "[LimitMin], [LimitMax], [ExprString] FROM [AlarmEventTag] ORDER BY [AlarmID], [EventID]",
    "AlarmActionAlarm": "SELECT [AlarmID], [ActionID], "
    + ", ".join(f"[{c}]" for c in (*_TEXTS, *_ALARM_FIELDS))
    + " FROM [AlarmActionAlarm] ORDER BY [AlarmID], [ActionID]",
    # The tags without `Ref`. C-more changes `Ref` when its Tag Name Database closes, and
    # when it exports the Event Manager. Neither is a change that a push could overwrite.
    "TagGuard": "SELECT "
    + ", ".join(f"[{c}]" for c in _TAG_COLUMNS if c != "Ref")
    + " FROM [Tag] ORDER BY [TagID]",
}
#: The columns that name one row, for each table that a push writes.
KEY_COLUMNS = {
    "Tag": ("TagID",),
    "Message": ("MsgID",),
    "Alarm": ("AlarmID",),
    "AlarmEventTag": ("AlarmID", "EventID"),
    "AlarmActionAlarm": ("AlarmID", "ActionID"),
}
# The queries behind each kind's hash. A push's write runs the same queries as guards.
_KIND_TABLES = {
    "tags": ("Device", "TagGuard"),
    "messages": ("Message",),
    "events": ("Alarm", "AlarmEventTag", "AlarmActionAlarm"),
}


def queries(editor: Editor) -> dict[str, str]:
    """Return the queries of `read_project` for a database of *editor*, by table.

    They leave out the kinds of record and the columns that its database does not have.
    """
    missing = {table for kind in editor.missing_kinds for table in _KIND_TABLES[kind]}
    result = {}
    for table, sql in _ALL_QUERIES.items():
        if table in missing:
            continue
        for column in editor.missing_columns.get(table, ()):
            sql = sql.replace(f"[{column}], ", "")
        result[table] = sql
    return result


# The queries for C-more 9.03. The devices and the tags have the same columns in every program.
_QUERIES = queries(CM5)


class PlanError(ValueError):
    """Raised when records cannot be written. *problems* lists every reason, one per line."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class DeviceRow:
    """A row of the `Device` table. `settings` has all its columns, if the query asked for them."""

    device_id: int
    name: str
    protocol: int
    settings: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @property
    def is_internal(self) -> bool:
        """True if it is not a PLC."""
        return self.name == INTERNAL_DEVICE

    @property
    def is_ethernet(self) -> bool:
        """True if it is a PLC on Ethernet."""
        return self.settings.get("Port") == ETHERNET_PORT or self._kind in ETHERNET_KINDS

    @property
    def _kind(self) -> object:
        """The kind of its `Device`, or its protocol if there is no such kind."""
        return Device(self.protocol).kind if self.protocol > 0 else None

    @property
    def address_columns(self) -> tuple[str, ...]:
        """The columns that say where the PLC is, first the IP address or the serial port, and last the station."""
        if self.is_ethernet:
            return IP_ADDRESS, TCP_PORT, "StationNumber"
        # Nobody has checked which column another serial driver uses. In the samples of the EA9 editor, the
        # `StationNumber` of K-Sequence is 0, and its `Addr` is 1.
        return SERIAL_PORT, SERIAL_STATION if self._kind in SERIAL_KINDS else "Addr"

    @property
    def address_parts(self) -> dict[str, str | int]:
        """The address by its columns, without the cells that are empty. An IP address has no zeros such as 002.

        A serial PLC without `settings` has the port and the station of a new one.
        """
        found = {}
        for column in self.address_columns:
            new = None if self.is_ethernet else new_address(self.protocol)[column]
            value = self.settings.get(column, new)
            if isinstance(value, str):
                parts = value.strip().split(".")
                numbers = all(part.isascii() and part.isdigit() for part in parts)
                value = ".".join(str(int(part)) for part in parts) if numbers else value.strip()
            if value not in (None, ""):
                found[column] = value
        return found

    @property
    def address(self) -> tuple[str | int | None, int | None]:
        """The IP address or the number of the serial port, and the station. None stands for a cell that is empty."""
        columns, parts = self.address_columns, self.address_parts
        station = parts.get(columns[-1])
        return parts.get(columns[0]), None if station is None else int(station)

    def device(self) -> Device:
        """Return the PLC, with the address that it has in `settings`. Leave out the station 1, C-more's default.

        Raises:
            ValueError: No `Device` can have its name or its protocol.
        """
        plc = Device(self.protocol, self.name)
        where, station = self.address
        given: dict[str, Any] = {}
        if plc.kind in ETHERNET_KINDS:
            given = {"ip": where}
        elif plc.kind in SERIAL_KINDS and station != FIRST_STATION:
            given = {"station": station}
        try:
            return replace(plc, **given)
        except (TypeError, ValueError):  # An address that no `Device` can have.
            return plc


@dataclass(frozen=True)
class TagRow:
    """A tag as the database holds it: the record, and its row in `columns`."""

    tag_id: int
    ref: int
    tag: Tag | None
    system: bool
    reason: str = ""
    columns: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)


@dataclass(frozen=True)
class EventRow:
    """The ids of an event's rows, and the columns that `Event` does not show."""

    event_id: int
    action_id: int
    enabled: bool
    save_to: int


@dataclass
class Project:
    """What `read_project` read from `EA_.mdb`.

    `tags`, `messages` and `events` hold the records that pycmore can show and write, in
    database order. `skipped` maps a kind to the keys that pycmore read but cannot show, with
    the reason. `hashes` holds a hash of each kind's rows (`KINDS`). `guards` holds the
    queries behind the hashes, with the hash of each result as read. `event_ids` holds the
    `EventID` of each row of `AlarmEventTag`, and `action_ids` the `ActionID` of each row of
    `AlarmActionAlarm`. `unmatched_rows` names each of these two tables whose rows are not
    the ones that `Alarm` lists. `uses` is a guard for the tags with their `Ref`. `editor` is the program that
    the database belongs to.
    """

    devices: dict[str, DeviceRow]
    tag_rows: dict[str, TagRow]
    tags: dict[str, Tag]
    messages: dict[int, Message]
    events: dict[int, Event]
    event_rows: dict[int, EventRow]
    disabled_events: list[int]
    skipped: dict[str, dict[str, str]]
    hashes: dict[str, str]
    max_tag_id: int
    event_ids: tuple[int, ...]
    action_ids: tuple[int, ...]
    unmatched_rows: tuple[str, ...]
    guards: list[Guard]
    uses: Guard
    editor: Editor = CM5


def _hash(tables: Iterable[Table]) -> str:
    """Return one hash of the hashes that the worker computed for *tables*."""
    return hashlib.sha256("".join(t.hash for t in tables).encode("ascii")).hexdigest()


def _whole(row: Mapping[str, Any], column: str) -> int:
    """Return the number in *column* of *row*. Raise `ValueError` if the cell is empty."""
    if row[column] is None:
        raise ValueError(f"its {column} is empty")
    return int(row[column])


def _limit(row: Mapping[str, Any], column: str, data_type: TriggerDataType) -> int | float:
    if row[column] is None or not isfinite(number := float(row[column])):
        raise ValueError(f"its {column} is {'empty' if row[column] is None else 'not a number'}")
    if data_type == TriggerDataType.FLOATING_PT_32:
        return number
    return int(number) if number.is_integer() else number


def _fits_cp1252(*texts: Any) -> bool:
    try:
        for text in texts:
            str(text or "").encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def _trigger_reason(event_type: Any) -> str | None:
    """Return why pycmore does not show an event with this `Alarm.EventType`, or None."""
    if event_type == TAG_EVENT:
        return None
    if event_type in TRIGGER_REASONS:
        return TRIGGER_REASONS[event_type]
    return f"its trigger has the EventType {event_type}, which pycmore does not know"


def _action_steps(action: str) -> list[tuple[int, int, int]] | None:
    """Return the type, `ActionID` and check box of each action in an `Alarm.Action`.

    Return None if *action* is not a list of actions that pycmore can read.
    """
    steps = [part.split() for part in action.split(",")] if action.strip() else []
    if any(len(step) != 3 or not all(n.isdecimal() for n in step) for step in steps):
        return None
    return [(int(kind), int(action_id), int(checked)) for kind, action_id, checked in steps]


def _action_reason(action: str) -> str | None:
    """Return why pycmore does not show an event with this `Alarm.Action`, or None.

    `Alarm.Action` lists the actions, separated by commas. Each one holds the action type, the
    `ActionID` and 1 or 0 for its check box.
    """
    if not action.strip():
        return "it has no action"
    steps = _action_steps(action)
    if steps is None:
        return f"pycmore cannot read its list of actions, {action!r}"
    types = [kind for kind, _, _ in steps]
    if types == [0]:
        return None
    kinds = [ACTION_KINDS.get(t, f"type {t}") for t in types]
    if len(kinds) == 1:
        return f"its action is {kinds[0]}, not Alarm"
    return f"its actions are {word_list(kinds)}, not one Alarm"


def _unmatched_rows(tables: dict[str, Table]) -> tuple[str, ...]:
    """Return which of `AlarmEventTag` and `AlarmActionAlarm` does not hold exactly the rows
    that `Alarm` lists. An event whose `Alarm.EventID` is null makes `AlarmEventTag` one of
    them."""
    triggers: list[tuple[int, int]] = []
    actions: list[tuple[int, int]] = []
    for row in tables["Alarm"].dicts():
        number = int(row["AlarmID"])
        if row["EventType"] == TAG_EVENT:
            event_id = row["EventID"]
            triggers.append((number, -1 if event_id is None else int(event_id)))
        steps = _action_steps(str(row["Action"] or "")) or []
        actions += [(number, action_id) for kind, action_id, _ in steps if kind == ALARM_ACTION]
    return tuple(
        name
        for name, column, listed in (
            ("AlarmEventTag", "EventID", triggers),
            ("AlarmActionAlarm", "ActionID", actions),
        )
        if sorted((int(r["AlarmID"]), int(r[column])) for r in tables[name].dicts())
        != sorted(listed)
    )


def _has_embedded(texts: Iterable[str]) -> bool:
    return any(_EMBEDDED_CHARS.search(text) for text in texts)


def read_tables(db: JetDatabase, editor: Editor = CM5) -> dict[str, Table]:
    """Return the tables that `read_project` reads, by name, in one request.

    A table that the database of *editor* does not have is empty.
    """
    wanted = queries(editor)
    return with_every_table(dict(zip(wanted, db.query_many(list(wanted.values())), strict=True)))


def with_every_table(tables: dict[str, Table]) -> dict[str, Table]:
    """Return *tables* with an empty table for each one that the database does not have."""
    return {name: tables.get(name, Table((), ())) for name in _ALL_QUERIES}


def devices_from_table(table: Table) -> dict[int, DeviceRow]:
    """Return the devices in the rows of the `Device` table by `DeviceID`."""
    devices = (
        DeviceRow(int(row["DeviceID"]), str(row["DeviceName"]), int(row["Protocol"] or 0), row)
        for row in table.dicts()
    )
    return {device.device_id: device for device in devices}


def cells_from_row(row: Mapping[str, Any]) -> Cells:
    """Return how *row* of the `Tag` table stores the address."""
    return Cells(
        str(row["MemoryType"] or ""),
        str(row["Address"] or ""),
        _whole(row, "Bit"),
        _whole(row, "Flag"),
    )


def tag_from_row(
    row: Mapping[str, Any], devices: Mapping[int, DeviceRow]
) -> tuple[Tag | None, str]:
    """Return the tag that *row* of the `Tag` table holds, or None and why no `Tag` can hold it."""
    try:
        return _tag_from_row(row, devices), ""
    except (TypeError, ValueError) as err:
        return None, str(err)


def _tag_from_row(row: Mapping[str, Any], devices: Mapping[int, DeviceRow]) -> Tag:
    name = str(row["TagName"])
    device = devices.get(_whole(row, "DeviceID"))
    if device is None:
        raise ValueError(f"its DeviceID {row['DeviceID']} is not in the Device table")
    if not 0 <= _whole(row, "DataType") < len(DATA_TYPES):
        raise ValueError(f"its DataType {row['DataType']} is not one that pycmore knows")
    texts = (name, device.name, row["MemoryType"], row["Address"])
    if not _fits_cp1252(*texts):
        raise ValueError(
            "its name or address holds a character that a tag CSV (cp1252) cannot hold"
        )
    if any(end in str(text or "") for text in texts for end in "\r\n"):
        raise ValueError("its name or address holds a line break, which a tag CSV cannot hold")
    try:
        plc = None if device.is_internal else device.device()
    except ValueError as error:
        raise ValueError(f"pycmore cannot use its device: {error}") from error
    return Tag(
        tag_name=name,
        data_type=DATA_TYPES[int(row["DataType"])],
        address="" if plc is None else address_text(plc.protocol, cells_from_row(row)),
        device=plc,
        data_count=_whole(row, "DataCount"),
        retentive=bool(row["Retentive"]),
        array_start=_whole(row, "ArrayStart"),
        array_end=_whole(row, "ArrayEnd"),
    )


@dataclass(frozen=True)
class StoredTag:
    """A row of the `Tag` table. `tag` is None if no `Tag` can hold it, and `ref` is its `Ref`."""

    tag: Tag | None
    ref: int
    cells: Cells


def read_tag_rows(db: JetDatabase) -> dict[int, StoredTag]:
    """Return each tag of the database by `TagID`."""
    devices, tags = db.query_many([_QUERIES["Device"], _QUERIES["Tag"]])
    return stored_tags(tags, devices_from_table(devices))


def stored_tags(tags: Table, by_id: Mapping[int, DeviceRow]) -> dict[int, StoredTag]:
    """Return each tag in the rows of the `Tag` table by `TagID`. *by_id* has the devices by `DeviceID`."""
    return {
        int(row["TagID"]): StoredTag(
            tag_from_row(row, by_id)[0], int(row["Ref"] or 0), cells_from_row(row)
        )
        for row in tags.dicts()
    }


@contextmanager
def _left_out(skipped: dict[str, str], noun: str, key: object) -> Generator[None]:
    """Leave out the record that the block reads, if pycmore cannot hold it.

    *skipped* gets the reason by *key*, as a clause that fits after "because". An error of the record itself
    starts with *noun* and *key*, such as "Message 5: ", and ends with a period.
    """
    try:
        yield
    except (TypeError, ValueError) as err:
        skipped[str(key)] = str(err).removeprefix(f"{noun} {key}: ").removesuffix(".")


def _storable(record: R) -> R:
    """Return *record*, a `Message` or an `Event`, if a JSON file can hold it."""
    try:
        json.dumps(asdict(record), ensure_ascii=False, default=str).encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(
            "a text holds half of a surrogate pair, which is not a character"
        ) from None
    return record


def _message_from_row(number: int, row: Mapping[str, Any], editor: Editor) -> Message:
    """Return the message in *row* of the `Message` table.

    Raises:
        ValueError: No `Message` can hold it. The text is the reason.
    """
    texts = tuple(row[c] or "" for c in _STRINGS)
    if _has_embedded(texts):
        raise ValueError("a text holds an embedded value")
    return Message(
        number=number,
        texts=texts,
        text_color=editor.color(_whole(row, "TextForeColor")),
        text_blink=bool(row["TextForeBlink"]),
        back_color=editor.color(_whole(row, "TextBackColor")),
        back_blink=bool(row["TextBackBlink"]),
        text_size=_whole(row, "TextSize"),
        log=bool(row["Log"]),
        sound=bool(row["Sound"]),
        sound_file=row["SoundFile"] or "",
        sound_repeat=_whole(row, "SoundRepeat"),
    )


def _event_from_rows(
    number: int,
    row: Mapping[str, Any],
    triggers: Mapping[int, Mapping[str, Any]],
    alarms: Mapping[tuple[int, int], Mapping[str, Any]],
    tags: Mapping[int, TagRow],
    editor: Editor,
) -> tuple[Event, EventRow]:
    """Return the event in *row* of the `Alarm` table.

    *triggers* has the rows of `AlarmEventTag` by event, and *alarms* those of `AlarmActionAlarm` by event and
    `ActionID`. *tags* has the tags by `TagID`.

    Raises:
        ValueError: No `Event` can hold it. The text is the reason.
    """
    action = str(row["Action"] or "")
    if reason := _trigger_reason(row["EventType"]) or _action_reason(action):
        raise ValueError(reason)
    _, action_id_text, checked = action.split()
    action_id = int(action_id_text)
    trigger_row = triggers.get(number)
    alarm_row = alarms.get((number, action_id))
    if trigger_row is None or alarm_row is None:
        raise ValueError("its trigger or alarm row is missing")
    trigger_tag = tags.get(_whole(trigger_row, "TagID"))
    if trigger_tag is None or trigger_tag.tag is None:
        raise ValueError("its trigger tag is missing or cannot be shown")
    if trigger_row["UseExpr"]:
        raise ValueError("its trigger uses an expression")
    texts = tuple(alarm_row[c] or "" for c in _TEXTS[:LANGUAGE_COUNT])
    if _has_embedded(texts):
        raise ValueError("an alarm text holds an embedded value")
    data_type = trigger_type_for(trigger_tag.tag)
    if data_type == TriggerDataType.DISCRETE:
        state = TriggerState.ON if trigger_row["AlarmState"] else TriggerState.OFF
    elif str(trigger_row["ExprString"]) == "1":
        state = TriggerState.INSIDE_RANGE
    else:
        state = TriggerState.OUTSIDE_RANGE
    trigger = TagTrigger(
        trigger_tag.tag.tag_name,
        data_type,
        state,
        _limit(trigger_row, "LimitMin", data_type),
        _limit(trigger_row, "LimitMax", data_type),
    )
    alarm = AlarmAction(
        texts=texts,
        enabled=checked == "1",
        show_in_list=bool(alarm_row["Log"]),
        require_confirmation=bool(alarm_row["Confirmation"]),
        save_to_sd=bool(alarm_row["AlarmSave"]),
        show_banner=bool(alarm_row["AlarmDisplay"]),
        text_color=editor.color(_whole(alarm_row, "AlarmTextColor")),
        back_color=editor.color(_whole(alarm_row, "AlarmBackColor")),
        text_blink=bool(alarm_row["AlarmTextBlink"]),
        back_blink=bool(alarm_row["AlarmBackBlink"]),
    )
    return Event(number, str(row["EventName"] or ""), trigger, (alarm,)), EventRow(
        int(trigger_row["EventID"]),
        action_id,
        bool(row["Enable"]),
        int(alarm_row["AlarmSaveTo"] or 0),
    )


def project_from_tables(tables: dict[str, Table], editor: Editor = CM5) -> Project:
    """Return the records that the rows of *tables*, from a database of *editor*, hold.

    *tables* is what `read_tables` returns. A test passes rows of its own.
    """
    hashes = {kind: _hash(tables[t] for t in names) for kind, names in _KIND_TABLES.items()}
    wanted = queries(editor)
    guards = [
        Guard(wanted[name], tables[name].hash)
        for names in _KIND_TABLES.values()
        for name in names
        if name in wanted
    ]
    skipped: dict[str, dict[str, str]] = {kind: {} for kind in KINDS}
    # The tags get the device without its address, as in tags.csv, so that both compare as equal.
    devices_by_id = devices_from_table(tables["Device"])
    settings = devices_from_table(tables["DeviceSettings"])

    tag_rows: dict[str, TagRow] = {}
    tags: dict[str, Tag] = {}
    by_id: dict[int, TagRow] = {}
    max_tag_id = editor.user_tag_ids.start - 1
    for row in tables["Tag"].dicts():
        tag_id = int(row["TagID"])
        system = tag_id not in editor.user_tag_ids
        if not system:
            max_tag_id = max(max_tag_id, tag_id)
        name = str(row["TagName"])
        tag, reason = tag_from_row(row, devices_by_id)
        tag_row = TagRow(tag_id, int(row["Ref"] or 0), tag, system, reason, row)
        tag_rows[name] = tag_row
        by_id[tag_id] = tag_row
        if system:
            continue
        if tag is None:
            skipped["tags"][name] = reason
        else:
            tags[name] = tag

    messages: dict[int, Message] = {}
    for row in tables["Message"].dicts():
        number = int(row["MsgID"])
        with _left_out(skipped["messages"], "Message", number):
            messages[number] = _storable(_message_from_row(number, row, editor))

    triggers = {int(r["AlarmID"]): r for r in tables["AlarmEventTag"].dicts()}
    alarms = {
        (int(r["AlarmID"]), int(r["ActionID"])): r for r in tables["AlarmActionAlarm"].dicts()
    }
    events: dict[int, Event] = {}
    event_rows: dict[int, EventRow] = {}
    disabled: list[int] = []
    for row in tables["Alarm"].dicts():
        number = int(row["AlarmID"])
        if not row["Enable"]:
            disabled.append(number)
        with _left_out(skipped["events"], "Event", number):
            event, event_row = _event_from_rows(number, row, triggers, alarms, by_id, editor)
            events[number], event_rows[number] = _storable(event), event_row

    return Project(
        devices={d.name: settings.get(d.device_id, d) for d in devices_by_id.values()},
        tag_rows=tag_rows,
        tags=tags,
        messages=messages,
        events=events,
        event_rows=event_rows,
        disabled_events=disabled,
        skipped=skipped,
        hashes=hashes,
        max_tag_id=max_tag_id,
        event_ids=tuple(int(r["EventID"]) for r in tables["AlarmEventTag"].dicts()),
        action_ids=tuple(int(r["ActionID"]) for r in tables["AlarmActionAlarm"].dicts()),
        unmatched_rows=_unmatched_rows(tables),
        guards=guards,
        uses=Guard(wanted["Tag"], tables["Tag"].hash),
        editor=editor,
    )


def read_project(db: JetDatabase, editor: Editor = CM5) -> Project:
    """Read the tags, messages and events of *db*, a database of *editor*."""
    return project_from_tables(read_tables(db, editor), editor)


# ---------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class Change:
    """One record that a write adds or updates.

    `fields` lists each field that changes, with its old and new value as text. An added
    record lists every field. `notes` says what else happens to the record.
    """

    kind: str
    key: str
    action: str
    fields: tuple[tuple[str, str, str], ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RowWrite:
    """One row that a push inserts or updates.

    `action` is "insert" or "update". `key` names the row by the `KEY_COLUMNS` of its table, and
    `values` holds the columns that the push writes. For an insert, they include the key.
    """

    table: str
    action: str
    key: dict[str, Param]
    values: dict[str, Param]

    def statement(self) -> Statement:
        """Return the INSERT or the UPDATE of the row."""
        if self.action == "insert":
            columns = ", ".join(f"[{c}]" for c in self.values)
            marks = ", ".join("?" for _ in self.values)
            sql = f"INSERT INTO [{self.table}] ({columns}) VALUES ({marks})"
            return Statement(sql, tuple(self.values.values()))
        sets = ", ".join(f"[{c}] = ?" for c in self.values)
        keys = " AND ".join(f"[{c}] = ?" for c in self.key)
        return Statement(
            f"UPDATE [{self.table}] SET {sets} WHERE {keys}",
            (*self.values.values(), *self.key.values()),
        )


@dataclass
class Plan:
    """The changes that a write makes to a project of `editor`, and the rows that it writes, in
    order."""

    changes: list[Change] = field(default_factory=list)
    rows: list[RowWrite] = field(default_factory=list)
    unchanged: dict[str, int] = field(default_factory=dict)
    not_deleted: dict[str, list[str]] = field(default_factory=dict)
    tags: dict[str, Tag] = field(default_factory=dict)
    messages: dict[int, Message] = field(default_factory=dict)
    events: dict[int, Event] = field(default_factory=dict)
    editor: Editor = CM5

    @property
    def statements(self) -> list[Statement]:
        """The statements that write `rows`."""
        return [row.statement() for row in self.rows]


def _text(value: Any) -> str:
    if isinstance(value, Color):
        return color_text(value)
    if isinstance(value, tuple) and all(isinstance(v, str) for v in value):
        return json.dumps(list(value), ensure_ascii=False)
    if hasattr(value, "value") and isinstance(value.value, str):
        return value.value
    return str(value)


def color_text(color: Color) -> str:
    """Return *color* as `#RRGGBB`, or `#AARRGGBB` if it is not opaque."""
    if color.alpha == 255:
        return f"#{color.red:02X}{color.green:02X}{color.blue:02X}"
    return f"#{color.alpha:02X}{color.red:02X}{color.green:02X}{color.blue:02X}"


def _flatten(record: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(record, Tag):
        return csv_fields(record)
    result: dict[str, Any] = {}
    for f in fields(record):
        value = getattr(record, f.name)
        name = f"{prefix}{f.name}"
        if hasattr(value, "__dataclass_fields__") and not isinstance(value, Color):
            result.update(_flatten(value, f"{name}."))
        elif isinstance(value, tuple) and value and hasattr(value[0], "__dataclass_fields__"):
            for index, item in enumerate(value):
                result.update(_flatten(item, f"{name}[{index}]."))
        else:
            result[name] = value
    return result


def field_changes(old: Any, new: Any) -> tuple[tuple[str, str, str], ...]:
    """Return each field of the records *old* and *new* that differs, with both values as
    text. With *old* None, return every field of *new*."""
    after = _flatten(new)
    before = _flatten(old) if old is not None else {}
    return tuple(
        (name, _text(before[name]) if name in before else "", _text(value))
        for name, value in after.items()
        if old is None or name not in before or before[name] != value
    )


# One record of each kind with every default, to compare an added record with.
_DEFAULTS = {
    kind: {name: text for name, _, text in field_changes(None, record)}
    for kind, record in {
        "tags": Tag("", TagDataType.DISCRETE),
        "messages": Message(1),
        "events": Event(0, "", TagTrigger("")),
    }.items()
}
# The fields that hold the key of the record.
_KEY_FIELDS = frozenset({"tag_name", "number"})
# An added record lists these fields even if they hold their defaults. They say which record
# it is, or what the operator sees.
_ALWAYS_LISTED = frozenset(
    {
        "data_type",
        "device_name",
        "texts",
        "name",
        "trigger.tag_name",
        "trigger.state",
        "actions[0].texts",
        "actions[0].show_in_list",
        "actions[0].show_banner",
    }
)
_LIMITS = frozenset({"trigger.limit_min", "trigger.limit_max"})


def _without_empty_end(name: str, text: str) -> str:
    """Return *text* without the empty texts at the end, if the field *name* holds texts."""
    if name.rpartition(".")[2] != "texts" or not text:
        return text
    values = json.loads(text)
    while values and values[-1] == "":
        values.pop()
    return json.dumps(values, ensure_ascii=False)


def listed_fields(change: Change, editor: Editor = CM5) -> tuple[tuple[str, str, str], ...]:
    """Return the fields of *change*, in a project of *editor*, that the text output lists.

    An added record leaves out its key, and each field that holds its default and does not
    identify the record or change what the operator sees. The limits of a trigger are left
    out only if the trigger has no range. Empty texts at the end of a list are left out.
    """
    shown = change.fields
    if change.action == "add":
        defaults = _DEFAULTS[change.kind]
        if change.kind == "messages":
            defaults = {**defaults, "text_size": str(editor.message_size)}
        always = _ALWAYS_LISTED
        state = next((new for name, _, new in shown if name == "trigger.state"), None)
        if state in (TriggerState.OUTSIDE_RANGE, TriggerState.INSIDE_RANGE):
            always |= _LIMITS
        shown = tuple(
            (name, old, new)
            for name, old, new in shown
            if name not in _KEY_FIELDS and (name in always or new != defaults.get(name))
        )
    return tuple(
        (name, _without_empty_end(name, old), _without_empty_end(name, new))
        for name, old, new in shown
    )


def _check_text(owner: str, texts: Iterable[str], problems: list[str]) -> None:
    for text in texts:
        if "<!<" in text or _EMBEDDED_CHARS.search(text):
            problems.append(
                f"{owner}: a text holds an embedded value. pycmore cannot write one yet. "
                "Add it in C-more."
            )
            return


def tag_problems(
    tag: Tag,
    devices: Mapping[str, DeviceRow],
    protocols: Collection[int] = PROTOCOLS,
) -> list[str]:
    """Return each reason why a project with *devices* cannot hold *tag*.

    *protocols* lists the protocols of the PLCs whose tags the caller can write.
    `push` and `pycmore.ea9.project.write_ea9` both use this check. Each reason names the tag.
    The caller compares the name with the names of the project's other tags.
    """
    owner = f"Tag {tag.tag_name!r}"
    problems = row_problems(tag)
    device = devices.get(device_name(tag))
    if device is None:
        known = ", ".join(sorted(devices))
        problems.append(f"{owner}: the project has no device {device_name(tag)!r} ({known}).")
        return problems
    if protocol_id(tag) != device.protocol:
        problems.append(
            f"{owner}: ProtocolID is {shown(protocol_id(tag))}, but the device {device.name!r} has "
            f"the protocol {device.protocol}."
        )
    if tag.is_internal:
        return problems
    if device.protocol not in protocols:
        problems.append(
            f"{owner}: pycmore cannot add or change a tag of the PLC {device.name!r}, because it does not know "
            f"the addresses of the protocol {device.protocol}. Change the tag in C-more, then pull."
        )
    elif protocol_id(tag) == device.protocol and (why := check_address(tag)):
        problems.append(f"{owner}: {why}.")
    return problems


def row_problems(tag: Tag) -> list[str]:
    """Return each reason why no project can hold *tag*, whatever its PLC and its address are."""
    owner = f"Tag {tag.tag_name!r}"
    problems = [] if tag.tag_name else [f"{owner}: its name is empty."]
    # Only the texts and the length of a string matter here. The other numbers are checked below, and
    # Python cannot turn a very long one into text for a CSV row.
    is_string = tag.data_type == TagDataType.ASCII_STRING
    texts = replace(tag, data_count=tag.data_count if is_string else 1, array_start=0, array_end=0)
    if problem := tag_text_problem(texts):
        problems.append(problem.removesuffix(OPT_OUT).rstrip())
    numbers = ("data_count", "array_start", "array_end")
    # `tag_text_problem` has checked the data_count of a string.
    for name in numbers[1:] if tag.data_type == TagDataType.ASCII_STRING else numbers:
        value = getattr(tag, name)
        if not 0 <= value <= MAX_SMALL_INT:
            problems.append(f"{owner}: {name} is {shown(value)}. It must be 0 to {MAX_SMALL_INT}.")
    return problems


def capitals(name: str) -> str:
    """Return *name* in the capitals that C-more Micro writes.

    A letter without a capital in Windows-1252 stays. In an import of EA1-PGM 4.51, `ÿ` became `Ÿ`,
    and `ß`, `µ` and `ƒ` stayed.
    """

    def capital(letter: str) -> str:
        upper = letter.upper()
        return upper if len(upper) == 1 and _fits_cp1252(upper) else letter

    return "".join(map(capital, name))


def _limit_problems(tag: Tag, limits: Limits, product: str, *, added: bool) -> list[str]:
    """Return each limit of *product* that *tag* is past. The name counts only if it is *added*."""
    owner = f"Tag {tag.tag_name!r}"
    problems = []
    if added and capitals(tag.tag_name) != tag.tag_name:
        problems.append(
            f"{owner}: {product} writes tag names in capitals. Write {capitals(tag.tag_name)!r}."
        )
    if added and len(tag.tag_name) > limits.tag_name:
        problems.append(
            f"{owner}: its name has {len(tag.tag_name)} characters. The most in {product} is "
            f"{limits.tag_name}."
        )
    if tag.data_type == TagDataType.ASCII_STRING and tag.data_count > limits.string:
        problems.append(
            f"{owner}: data_count is {shown(tag.data_count)}. A string has at most {limits.string} "
            f"characters in {product}."
        )
    elif tag.data_type == TagDataType.ASCII_STRING and tag.data_count % 2 and tag.device:
        if tag.device.kind in PRODUCTIVITY_KINDS:  # `row_problems` refuses it for the other tags.
            problems.append(
                f"{owner}: data_count is {tag.data_count}. The import of {product} makes it an even number. "
                f"Write {tag.data_count + 1}."
            )
    return problems


def _check_tags(project: Project, tags: dict[str, Tag], problems: list[str]) -> None:
    """Check *tags*, the tags that a push adds or changes."""
    editor = project.editor
    folded: dict[str, str] = {}
    for name in project.tag_rows:
        folded.setdefault(name.casefold(), name)
    added = [name for name in tags if name not in project.tag_rows]
    if project.max_tag_id + len(added) not in range(editor.user_tag_ids.stop):
        problems.append(
            f"The highest number of a tag in {editor.product} is {editor.user_tag_ids[-1]}. The project "
            f"has a tag with the number {project.max_tag_id}, so there is no number for each added tag "
            f"({len(added)})."
        )
    for name in added:
        other = folded.get(name.casefold())
        if other is not None:
            problems.append(
                f"Tag {name!r}: its name differs from the tag {other!r} only in case. Rename "
                "it, or use the name that the project holds."
            )
        folded.setdefault(name.casefold(), name)
    by_number = modbus_by_number(project.tags.values())
    for name, tag in tags.items():
        owner = f"Tag {name!r}"
        row = project.tag_rows.get(name)
        if row is not None and row.system:
            problems.append(f"{owner} is a system tag. pycmore does not change system tags.")
            continue
        if name in project.skipped["tags"]:
            problems.append(f"{owner}: pycmore cannot change it, because {row and row.reason}.")
            continue
        old = project.tags.get(name)
        if why := digits_problem(old, tag, by_number):
            problems.append(f"{owner}: {why}.")
            continue
        checked = to_check(tag, by_number)
        found = tag_problems(checked, project.devices)
        problems += found
        if editor.limits is not None:
            if not found and (why := micro_problem(checked)):
                problems.append(f"{owner}: {why}.")
            problems += _limit_problems(tag, editor.limits, editor.product, added=row is None)
        if old is not None and old.data_type != tag.data_type and row is not None:
            users = [
                n
                for n, e in project.events.items()
                if isinstance(e.trigger, TagTrigger) and e.trigger.tag_name == name
            ]
            if row.ref or users:
                events = "" if "events" in editor.missing_kinds else f", events {users}"
                problems.append(
                    f"{owner}: its data type changes, and the project uses it "
                    f"(Ref {row.ref}{events}). Change it in C-more."
                )


def _check_messages(project: Project, messages: dict[int, Message], problems: list[str]) -> None:
    """Check *messages*, the messages that a push adds or changes."""
    editor = project.editor
    for number, message in messages.items():
        owner = f"Message {number}"
        if editor.limits is None:
            try:
                check_messages({number: message})
            except (TypeError, ValueError) as err:
                problems.append(str(err).removesuffix(OPT_OUT).rstrip())
            problems += _color_problems(owner, message, editor)
        if reason := project.skipped["messages"].get(str(number)):
            problems.append(f"{owner}: pycmore cannot change it, because {reason}.")
        _check_text(owner, message.texts, problems)
        if editor.limits is not None:
            old = project.messages.get(number, Message(number))
            found = _message_limits(message, old, editor.limits, editor)
            problems += [f"{owner}: {problem}" for problem in found]


def _color_problems(owner: str, record: Message | AlarmAction, editor: Editor) -> Iterator[str]:
    """Yield a problem for each color of *record* that is not in the palette of *editor*."""
    for name in ("text_color", "back_color"):
        color = getattr(record, name)
        try:
            editor.color_number(color)
        except ValueError as err:
            yield f"{owner}: {name} {color_text(color)} {err}."


def _message_limits(
    message: Message, old: Message, limits: Limits, editor: Editor
) -> Iterator[str]:
    """Yield each limit of *editor* that *message* is past.

    *old* is the message in the project, or one with every default. A field that *editor* does not
    have must stay as in *old*.
    """
    product, text = editor.product, message.texts[0]
    if message.number > limits.message_number:
        yield f"{product} shows only the messages 1 to {limits.message_number}."
    if len(text) > limits.message_text:
        yield f"its text has {len(text)} characters. The most in {product} is {limits.message_text}."
    if found := re.search(r"[^ -~\x07\x0b\x1b]", text):  # `_check_text` reports these three.
        yield (
            f"its text has {found[0]!r}. The fonts for a message in {product} have only the printable "
            "ASCII characters."
        )
    if message.texts[1:] != old.texts[1:]:
        yield f"a message has only one text in {product}. Leave out the texts of the other languages."
    if message.text_size not in range(len(limits.message_sizes)):
        sizes = ", ".join(f"{n} is {size}" for n, size in enumerate(limits.message_sizes))
        yield f"text_size is {message.text_size}. In {product}, it is the number of a size: {sizes}."
    try:
        editor.color_number(message.text_color)
    except ValueError as err:
        yield f"text_color {color_text(message.text_color)} {err}."
    for name in ("back_color", "text_blink", "back_blink", "log", "sound_file"):
        if getattr(message, name) != getattr(old, name):
            value = getattr(old, name)
            again = color_text(value) if isinstance(value, Color) else json.dumps(value)
            yield f"a message has no {name} in {product}. Write {again} again."
    sound = (message.sound, message.sound_repeat)
    if sound != (old.sound, old.sound_repeat) and not 1 <= message.sound_repeat <= limits.beeps:
        yield f"sound_repeat is {message.sound_repeat}. pycmore writes 1 to {limits.beeps} beeps."


def added_ids(used: Sequence[int], count: int) -> list[int]:
    """Return the ids that C-more's import gives *count* added rows of a table.

    *used* holds the id of each row that the table has. C-more numbers those rows again from 1
    and gives the next numbers to the added ones.
    """
    return [len(used) + n for n in range(1, count + 1)]


def _check_added_ids(project: Project, numbers: list[int], problems: list[str]) -> None:
    """Check that the events *numbers* can be added with the ids that C-more would give."""
    if not numbers:
        return
    owner = f"Event{'s' if len(numbers) > 1 else ''} {', '.join(map(str, numbers))}"
    for table, column, used in (
        ("AlarmEventTag", "EventID", project.event_ids),
        ("AlarmActionAlarm", "ActionID", project.action_ids),
    ):
        if table in project.unmatched_rows:
            problems.append(
                f"{owner}: pycmore cannot add events, because the rows of {table} are not the "
                "ones that the project's Alarm table lists. Add the events in C-more."
            )
            continue
        taken = sorted(set(used) & set(added_ids(used, len(numbers))))
        if taken:
            advice = (
                f"Follow the steps under {TAKEN_NUMBER_GUIDE}. They import an event "
                "with Overwrite Existing Event Manager on. Overwrite replaces all actions of that "
                "event, so do not import it before you read the steps."
            )
            if project.editor != CM5:  # The EA9 editor refuses the colors in the file of the steps.
                advice = f"Add the events in {project.editor.product}. See {TAKEN_NUMBER_GUIDE}."
            problems.append(
                f"{owner}: pycmore cannot add events yet, because {column} {taken[0]} is already "
                f"in {table}. {advice}"
            )


def _check_events(
    project: Project, tags: dict[str, Tag], events: dict[int, Event], problems: list[str]
) -> None:
    """Check *events*, the events that a push adds or changes.

    A trigger tag is looked up first in *tags*, every tag of the push, then in the project.
    """
    for number, event in events.items():
        try:
            check_events({number: event})
        except (TypeError, ValueError) as err:
            problems.append(str(err).removesuffix(OPT_OUT).rstrip())
    added = [
        n for n in events if n not in project.events and str(n) not in project.skipped["events"]
    ]
    _check_added_ids(project, sorted(added), problems)
    for number, event in events.items():
        owner = f"Event {number}"
        if number < 1:
            problems.append(f"{owner}: pycmore numbers events from 1.")
        reason = project.skipped["events"].get(str(number))
        if reason:
            problems.append(f"{owner}: pycmore cannot change it, because {reason}.")
            continue
        trigger = event.trigger
        if not isinstance(trigger, TagTrigger):
            problems.append(
                f"{owner}: pycmore writes only events with a tag trigger, not "
                f"{type(trigger).__name__}."
            )
            continue
        if len(event.actions) != 1 or not isinstance(event.actions[0], AlarmAction):
            kinds = ", ".join(type(a).__name__ for a in event.actions) or "no action"
            problems.append(
                f"{owner}: pycmore writes only events with one Alarm action, not {kinds}."
            )
            continue
        alarm = event.actions[0]
        if not alarm.enabled:
            problems.append(
                f"{owner}: its Alarm action is unchecked. C-more refuses an event with no "
                "checked action."
            )
        _check_text(owner, (event.name, *alarm.texts), problems)
        problems += _color_problems(owner, alarm, project.editor)
        tag = tags.get(trigger.tag_name)
        if tag is None:
            row = project.tag_rows.get(trigger.tag_name)
            tag = row.tag if row is not None else None
        if tag is None:
            problems.append(
                f"{owner}: the trigger tag {trigger.tag_name!r} is neither in the project nor "
                "in the tags that this push writes."
            )
            continue
        expected = trigger_type_for(tag)
        if trigger.data_type != expected:
            problems.append(
                f"{owner}: the trigger's data type is {TriggerDataType(trigger.data_type).value}, "
                f"but the tag {tag.tag_name!r} is {TagDataType(tag.data_type).value} "
                f"({expected.value})."
            )
            continue
        discrete = expected == TriggerDataType.DISCRETE
        if expected == TriggerDataType.ASCII_STRING:
            problems.append(f"{owner}: pycmore does not write a trigger on a string tag.")
        elif discrete and trigger.state not in (TriggerState.ON, TriggerState.OFF):
            problems.append(f"{owner}: a Discrete trigger is ON or OFF.")
        elif not discrete and trigger.state not in (
            TriggerState.OUTSIDE_RANGE,
            TriggerState.INSIDE_RANGE,
        ):
            problems.append(f"{owner}: a trigger on a word tag is Outside or Range.")
        if expected != TriggerDataType.FLOATING_PT_32:
            for name in ("limit_min", "limit_max"):
                value = getattr(trigger, name)
                if isinstance(value, float) and not value.is_integer():
                    problems.append(f"{owner}: {name} is {value}. The tag holds whole numbers.")


def _p(kind: str, value: Any) -> Param:
    return Param(kind, value)


def _tag_params(device_id: int, tag: Tag, cells: Cells | None = None) -> dict[str, Param]:
    """Return the columns of *tag*. *cells* are those of its address, if they do not follow from it."""
    if cells is None:
        cells = address_cells(tag)
    return {
        "DeviceID": _p("UnsignedTinyInt", device_id),
        "DataType": _p("UnsignedTinyInt", DATA_TYPES.index(TagDataType(tag.data_type))),
        "DataCount": _p("SmallInt", tag.data_count),
        "Retentive": _p("Boolean", tag.retentive),
        "MemoryType": _p("VarWChar", cells.memory),
        "Address": _p("VarWChar", cells.address),
        "Bit": _p("UnsignedTinyInt", cells.bit),
        "Flag": _p("UnsignedTinyInt", cells.flag),
        "ArrayStart": _p("SmallInt", tag.array_start),
        "ArrayEnd": _p("SmallInt", tag.array_end),
    }


def _message_params(message: Message, editor: Editor) -> dict[str, Param]:
    params = {
        "TextForeColor": _p("Integer", editor.color_number(message.text_color)),
        "TextForeBlink": _p("Boolean", message.text_blink),
        "TextBackColor": _p("Integer", editor.color_number(message.back_color)),
        "TextBackBlink": _p("Boolean", message.back_blink),
        "TextSize": _p("SmallInt", message.text_size),
        "Log": _p("Boolean", message.log),
        "Sound": _p("Boolean", message.sound),
        "SoundFile": _p("VarWChar", message.sound_file),
        "SoundRepeat": _p("UnsignedTinyInt", message.sound_repeat),
    }
    for column, text in zip(_STRINGS, message.texts, strict=True):
        params[column] = _p("LongVarWChar", text)
    return params


def _trigger_params(trigger: TagTrigger, tag_id: int) -> dict[str, Param]:
    return {
        "TagID": _p("Integer", tag_id),
        "AlarmState": _p("Boolean", trigger.state == TriggerState.ON),
        "LimitMin": _p("Double", float(trigger.limit_min)),
        "LimitMax": _p("Double", float(trigger.limit_max)),
        "ExprString": _p("VarWChar", "1" if trigger.state == TriggerState.INSIDE_RANGE else "0"),
    }


def _save_to(alarm: AlarmAction, old: AlarmAction | None, stored: int | None) -> int:
    """Return the `AlarmSaveTo` to write.

    An update keeps the stored value unless Save to SD changes. Otherwise the value is 255
    when the alarm is saved and 0 when it is not. C-more's import wrote the same values in
    tests/test_cli_live.py.
    """
    if old is not None and stored is not None and old.save_to_sd == alarm.save_to_sd:
        return stored
    return 255 if alarm.save_to_sd else 0


def _alarm_params(alarm: AlarmAction, save_to: int, editor: Editor) -> dict[str, Param]:
    params = {
        column: _p("VarWChar", text)
        for column, text in zip(_TEXTS[:LANGUAGE_COUNT], alarm.texts, strict=True)
    }
    params.update(
        {
            "Log": _p("Boolean", alarm.show_in_list),
            "Confirmation": _p("Boolean", alarm.require_confirmation),
            "AlarmSave": _p("Boolean", alarm.save_to_sd),
            "AlarmSaveTo": _p("UnsignedTinyInt", save_to),
            "AlarmDisplay": _p("Boolean", alarm.show_banner),
            "AlarmTextColor": _p("Integer", editor.color_number(alarm.text_color)),
            "AlarmBackColor": _p("Integer", editor.color_number(alarm.back_color)),
            "AlarmTextBlink": _p("Boolean", alarm.text_blink),
            "AlarmBackBlink": _p("Boolean", alarm.back_blink),
        }
    )
    return params


def insert(table: str, params: dict[str, Param]) -> RowWrite:
    """Return the insert of one row into *table* with the columns and values of *params*."""
    return RowWrite(table, "insert", {c: params[c] for c in KEY_COLUMNS[table]}, params)


def update(table: str, params: dict[str, Param], where: dict[str, Param]) -> RowWrite:
    """Return the update of the one row of *table* that *where* names."""
    return RowWrite(table, "update", where, params)


def insert_tag(
    tag_id: int, device_id: int, tag: Tag, ref: int = 0, cells: Cells | None = None
) -> RowWrite:
    """Return the insert of *tag* with the number *tag_id*. *ref* is the count of its uses.

    *cells* are those of its address. A tag of a PLC whose kind `Device` does not know needs them.
    """
    params = _tag_params(device_id, tag, cells)
    row = {
        "TagID": _p("Integer", tag_id),
        "DeviceID": params["DeviceID"],
        "TagName": _p("VarWChar", tag.tag_name),
        "Ref": _p("SmallInt", ref),
        **{c: params[c] for c in ("DataType", "DataCount", "Retentive")},
        **{
            c: params[c] for c in ("MemoryType", "Address", "Bit", "Flag", "ArrayStart", "ArrayEnd")
        },
    }
    return insert("Tag", row)


def _by_key(
    tags: Sequence[Tag] | dict[str, Tag],
    messages: Sequence[Message] | dict[int, Message],
    events: Sequence[Event] | dict[int, Event],
    problems: list[str],
) -> tuple[dict[str, Tag], dict[int, Message], dict[int, Event]]:
    """Return the records of each kind by key. Add a line to *problems* for a key that comes
    twice."""

    def keyed(records: Any, key: Any, noun: str) -> dict:
        result: dict = {}
        for record in records.values() if isinstance(records, dict) else records:
            k = key(record)
            if k in result:
                problems.append(f"Two {noun} have the key {k!r}.")
            result[k] = record
        return result

    return (
        keyed(tags, lambda t: t.tag_name, "tags"),
        keyed(messages, lambda m: m.number, "messages"),
        keyed(events, lambda e: e.number, "events"),
    )


def as_stored(old: Tag | None, tag: Tag) -> Tag:
    """Return *tag*. If its address is only another spelling of the one of *old*, it gets the spelling of *old*.

    So `V10/3` is no change of `V10/03`. Without *old*, a bit gets the spelling of C-more's export. An address that
    pycmore does not accept stays as it is.
    """
    text = spelled(tag)
    if old is not None and old.device == tag.device and spelled(old) == text:
        text = old.address
    return tag if text == tag.address else replace(tag, address=text)


def _as_stored(project: Project, tags: dict[str, Tag]) -> dict[str, Tag]:
    return {name: as_stored(project.tags.get(name), tag) for name, tag in tags.items()}


def compare(
    project: Project,
    tags: Sequence[Tag] | dict[str, Tag] = (),
    messages: Sequence[Message] | dict[int, Message] = (),
    events: Sequence[Event] | dict[int, Event] = (),
) -> Plan:
    """Return how *tags*, *messages* and *events* differ from *project*. The result has no rows.

    It does not check whether C-more would take the records. `plan` does that.

    Raises:
        PlanError: Two records of a kind have the same key.
    """
    problems: list[str] = []
    tags_in, messages_in, events_in = _by_key(tags, messages, events, problems)
    if problems:
        raise PlanError(problems)
    tags_in = _as_stored(project, tags_in)
    result = Plan(tags=tags_in, messages=messages_in, events=events_in, editor=project.editor)
    held: dict[str, dict[Any, Any]] = {
        "tags": project.tags,
        "messages": project.messages,
        "events": project.events,
    }
    given: dict[str, dict[Any, Any]] = {
        "tags": tags_in,
        "messages": messages_in,
        "events": dict(sorted(events_in.items())),
    }
    for kind in KINDS:
        result.unchanged[kind] = 0
        result.not_deleted[kind] = [str(key) for key in held[kind] if key not in given[kind]]
        for key, record in given[kind].items():
            old = held[kind].get(key)
            if old == record:
                result.unchanged[kind] += 1
                continue
            notes = ()
            if kind == "events" and old is not None and not project.event_rows[key].enabled:
                notes = (
                    "The event is disabled in C-more. C-more's import enables it, and so does this push.",
                )
            action = "add" if old is None else "update"
            result.changes.append(Change(kind, str(key), action, field_changes(old, record), notes))
    return result


def plan(
    project: Project,
    tags: Sequence[Tag] | dict[str, Tag] = (),
    messages: Sequence[Message] | dict[int, Message] = (),
    events: Sequence[Event] | dict[int, Event] = (),
) -> Plan:
    """Check *tags*, *messages* and *events* against *project*, and return the write.

    A record that the project already holds unchanged is counted in `Plan.unchanged` and
    not written. A record of the project that the input leaves out is listed in
    `Plan.not_deleted`. A push never deletes.

    Raises:
        PlanError: Any record is not valid. The error lists every problem, and nothing may
            be written.
    """
    problems: list[str] = []
    tags_in, messages_in, events_in = _by_key(tags, messages, events, problems)
    tags_in = _as_stored(project, tags_in)
    # Only the records that the push changes are checked. A record that the project holds
    # as it is stays as C-more keeps it, even if pycmore would not write it.
    _check_tags(project, {n: t for n, t in tags_in.items() if project.tags.get(n) != t}, problems)
    _check_messages(
        project,
        {n: m for n, m in messages_in.items() if project.messages.get(n) != m},
        problems,
    )
    if "events" not in project.editor.missing_kinds:
        _check_events(
            project,
            tags_in,
            {n: e for n, e in events_in.items() if project.events.get(n) != e},
            problems,
        )
    elif events_in:
        product = project.editor.product
        problems.append(
            f"{product} has no events, so pycmore cannot write those of events.json. Take them out of "
            f"the file. For the alarms, use pycmore pull DIR --alarms FILE.mgp and pycmore push DIR --alarms."
        )
    if problems:
        raise PlanError(problems)

    result = compare(project, tags_in, messages_in, events_in)
    tag_ids = {name: row.tag_id for name, row in project.tag_rows.items()}
    next_tag = project.max_tag_id
    for name, tag in tags_in.items():
        old = project.tags.get(name)
        if old == tag:
            continue
        device_id = project.devices[device_name(tag)].device_id
        if old is None:
            next_tag += 1
            tag_ids[name] = next_tag
            result.rows.append(insert_tag(next_tag, device_id, tag))
        else:
            row = project.tag_rows[name]
            same = (old.address, old.device) == (tag.address, tag.device)
            cells = cells_from_row(row.columns) if same else None
            where = {"TagID": _p("Integer", row.tag_id)}
            result.rows.append(update("Tag", _tag_params(device_id, tag, cells), where))

    for number, message in messages_in.items():
        old_message = project.messages.get(number)
        if old_message == message:
            continue
        params = _message_params(message, project.editor)
        if old_message is None:
            row = {"MsgID": _p("SmallInt", number), **params}
            row["TextFontID"] = _p("SmallInt", 0)
            row["LogWriteTo"] = _p("UnsignedTinyInt", 0)
            result.rows.append(insert("Message", row))
        else:
            where = {"MsgID": _p("SmallInt", number)}
            result.rows.append(update("Message", params, where))

    added = len([n for n in events_in if n not in project.events])
    event_ids = iter(added_ids(project.event_ids, added))
    action_ids = iter(added_ids(project.action_ids, added))
    missing = project.editor.missing_columns.get("AlarmActionAlarm", ())
    late_texts = [column for column in _TEXTS[LANGUAGE_COUNT:] if column not in missing]
    for number, event in sorted(events_in.items()):
        old_event = project.events.get(number)
        if old_event == event:
            continue
        trigger = event.trigger
        alarm = event.actions[0]
        assert isinstance(trigger, TagTrigger) and isinstance(alarm, AlarmAction)
        trigger_params = _trigger_params(trigger, tag_ids[trigger.tag_name])
        old_alarm = old_event.actions[0] if old_event is not None else None
        stored = project.event_rows[number].save_to if old_event is not None else None
        assert old_alarm is None or isinstance(old_alarm, AlarmAction)
        alarm_params = _alarm_params(alarm, _save_to(alarm, old_alarm, stored), project.editor)
        if old_event is None:
            event_id, action_id = next(event_ids), next(action_ids)
            alarm_id = _p("SmallInt", number)
            result.rows += [
                insert(
                    "Alarm",
                    {
                        "AlarmID": alarm_id,
                        "Enable": _p("Boolean", True),
                        "EventType": _p("UnsignedTinyInt", 0),
                        "EventID": _p("Integer", event_id),
                        "Action": _p("VarWChar", f"0 {action_id} 1"),
                        "EventName": _p("VarWChar", event.name),
                    },
                ),
                insert(
                    "AlarmEventTag",
                    {
                        "AlarmID": alarm_id,
                        "Enable": _p("Boolean", True),
                        "EventID": _p("Integer", event_id),
                        "TagID": trigger_params["TagID"],
                        "AlarmState": trigger_params["AlarmState"],
                        "UseExpr": _p("Boolean", False),
                        "LimitMin": trigger_params["LimitMin"],
                        "LimitMax": trigger_params["LimitMax"],
                        "ExprString": trigger_params["ExprString"],
                    },
                ),
                insert(
                    "AlarmActionAlarm",
                    {
                        "AlarmID": alarm_id,
                        "ActionID": _p("Integer", action_id),
                        **{c: alarm_params[c] for c in _TEXTS[:LANGUAGE_COUNT]},
                        **{c: _p("VarWChar", "") for c in late_texts},
                        **{c: alarm_params[c] for c in _ALARM_FIELDS},
                    },
                ),
            ]
        else:
            ids = project.event_rows[number]
            alarm_id = _p("SmallInt", number)
            result.rows += [
                update(
                    "Alarm",
                    {
                        "Enable": _p("Boolean", True),
                        "Action": _p("VarWChar", f"0 {ids.action_id} 1"),
                        "EventName": _p("VarWChar", event.name),
                    },
                    {"AlarmID": alarm_id},
                ),
                update(
                    "AlarmEventTag",
                    trigger_params,
                    {"AlarmID": alarm_id, "EventID": _p("Integer", ids.event_id)},
                ),
                update(
                    "AlarmActionAlarm",
                    alarm_params,
                    {"AlarmID": alarm_id, "ActionID": _p("Integer", ids.action_id)},
                ),
            ]
    return result


def read_back(project: Project, written: Plan) -> list[str]:
    """Return each record of *written* whose rows in *project* do not hold it.

    *project* is the database as `read_project` read it after the write.
    """
    problems = []
    for change in written.changes:
        if change.kind == "tags":
            want: Any = written.tags[change.key]
            got: Any = project.tags.get(change.key)
        elif change.kind == "messages":
            want = written.messages[int(change.key)]
            got = project.messages.get(int(change.key))
        else:
            want = written.events[int(change.key)]
            got = project.events.get(int(change.key))
        if got != want:
            problems.append(
                f"{change.kind[:-1].capitalize()} {change.key}: the database holds {got!r} "
                f"after the write, not {want!r}."
            )
    return problems
