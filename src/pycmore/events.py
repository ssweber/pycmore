"""Read and write the Event Manager file of C-more's Simple (Alarm Only) layout.

The file is a `.xls` workbook of text cells with a header row, a `_DO NOT MODIFY THIS ROW_` row,
one row for each event and an `End Of Record` row. `docs/formats/events.md` describes the
columns, what the layout does not hold and the limits that are not confirmed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from ._common import (
    BLACK,
    FILL,
    GREY,
    LANGUAGES,
    MARKER,
    check_bool,
    check_int,
    check_str,
    check_type,
    texts,
    to_enum,
    unique_records,
)
from ._xls import build_xls, read_text_xls
from .colors import Color
from .tags import Tag, TagDataType

__all__ = [
    "AlarmAction",
    "Event",
    "TagTrigger",
    "TriggerDataType",
    "TriggerState",
    "format_events_xls",
    "read_events_xls",
    "write_events_xls",
]

SHEET = "EventMgr"

COLUMNS = (
    "EventNo", "EventName", "TagName", "TagDataType", "AlarmState", "LimitMin", "LimitMax",
    "Week", "StartTime", "EndTime", "AllDayEvent", "EveryHour", "EveryMin", "Valid",
    "Text1", "Text2", "Text3", "Text4", "Text5", "Text6", "Text7", "Text8", "Text9",
    "Log", "Confirmation", "AlarmSave", "AlarmDisplay", "AlarmTextColor", "AlarmBackColor",
    "AlarmTextBlink", "AlarmBackBlink",
)  # fmt: skip

_FIRST_TEXT = COLUMNS.index("Text1")
_DATE_TIME_COLUMNS = range(COLUMNS.index("Week"), COLUMNS.index("EveryMin") + 1)
_END_MARKER = "End Of Record (DO NOT MODIFY THIS ROW)"
_BLANK_ROWS = 3
# The LimitMax that C-more writes for an event with no range.
_NO_RANGE_MAX = 4294967295


class TriggerDataType(StrEnum):
    """A `TagDataType` value that C-more writes for a tag trigger.

    The members are the values in `fixture_events_simple.XLS`.
    """

    DISCRETE = "D"
    SIGNED_INT_16 = "S16"
    SIGNED_INT_32 = "S32"


class TriggerState(StrEnum):
    """An `AlarmState` value that C-more writes for a tag trigger.

    The members are the values in `fixture_events_simple.XLS`. `OUTSIDE_RANGE` and
    `INSIDE_RANGE` are the states "Outside Range" and "Inside Range" of the Event Manager
    dialog.
    """

    ON = "ON"
    OFF = "OFF"
    OUTSIDE_RANGE = "Outside"
    INSIDE_RANGE = "Range"


# The trigger data type of each tag data type that a fixture shows in an event.
_TRIGGER_TYPES = MappingProxyType(
    {
        TagDataType.DISCRETE: TriggerDataType.DISCRETE,
        TagDataType.SIGNED_INT_16: TriggerDataType.SIGNED_INT_16,
        TagDataType.SIGNED_INT_32: TriggerDataType.SIGNED_INT_32,
    }
)


@dataclass(frozen=True)
class TagTrigger:
    """An event that starts when a tag reaches a state.

    `data_type` accepts a `TriggerDataType` or its text, and `state` a `TriggerState` or its
    text. The trigger stores the members. `limit_min` and `limit_max` matter only for a range
    state. A new trigger is a Discrete tag going ON, with the limits 0 and 4294967295 that
    C-more writes for an event with no range. A sample project holds 0 and 0.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `data_type` or `state` is not the text of a member.
    """

    tag_name: str
    data_type: TriggerDataType | str = TriggerDataType.DISCRETE
    state: TriggerState | str = TriggerState.ON
    limit_min: int = 0
    limit_max: int = _NO_RANGE_MAX

    def __post_init__(self) -> None:
        check_str("TagTrigger", "tag_name", self.tag_name)
        owner = f"TagTrigger on {self.tag_name!r}"
        data_type = to_enum(owner, "data_type", self.data_type, TriggerDataType)
        object.__setattr__(self, "data_type", data_type)
        object.__setattr__(self, "state", to_enum(owner, "state", self.state, TriggerState))
        check_int(owner, "limit_min", self.limit_min)
        check_int(owner, "limit_max", self.limit_max)

    @classmethod
    def for_tag(
        cls,
        tag: Tag,
        state: TriggerState | str = TriggerState.ON,
        limit_min: int = 0,
        limit_max: int = _NO_RANGE_MAX,
    ) -> TagTrigger:
        """Return a trigger on *tag*, with the trigger data type of the tag's data type.

        A Discrete tag gives `D`, a Signed_int_16 tag `S16` and a Signed_int_32 tag `S32`.

        Raises:
            TypeError: *tag* is not a `Tag`.
            ValueError: The tag has another data type. No C-more file shows the trigger data
                type for it.
        """
        check_type("TagTrigger.for_tag", "tag", tag, Tag)
        tag_type = TagDataType(tag.data_type)
        data_type = _TRIGGER_TYPES.get(tag_type)
        if data_type is None:
            known = ", ".join(t.value for t in _TRIGGER_TYPES)
            raise ValueError(
                f"Tag {tag.tag_name!r} is {tag_type.value}. No C-more file shows the trigger "
                f"data type for that tag data type. pycmore knows it for: {known}."
            )
        return cls(tag.tag_name, data_type, state, limit_min, limit_max)


@dataclass(frozen=True)
class AlarmAction:
    """The Alarm action of an event.

    `enabled` is the check box of the action in the Sequence List. `texts` holds the alarm text
    of languages 1 to 9. It accepts any sequence of up to nine strings and stores a tuple of
    nine, padded with "". `show_in_list` is "Show in Alarm List", `require_confirmation` is
    "Require Confirmation", `save_to_sd` is "Save file to SD1" and `show_banner` is the
    banner. The colors and blink flags belong to the banner.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `texts` holds more than nine texts.
    """

    texts: Sequence[str] = ("",) * LANGUAGES
    enabled: bool = True
    show_in_list: bool = True
    require_confirmation: bool = False
    save_to_sd: bool = False
    show_banner: bool = True
    text_color: Color = BLACK
    back_color: Color = GREY
    text_blink: bool = False
    back_blink: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "texts", texts(self.texts, "AlarmAction"))
        for name in (
            "enabled",
            "show_in_list",
            "require_confirmation",
            "save_to_sd",
            "show_banner",
            "text_blink",
            "back_blink",
        ):
            check_bool("AlarmAction", name, getattr(self, name))
        check_type("AlarmAction", "text_color", self.text_color, Color)
        check_type("AlarmAction", "back_color", self.back_color, Color)


@dataclass(frozen=True)
class Event:
    """One event of the Simple layout: a tag trigger and its Alarm action.

    Raises:
        TypeError: A field has the wrong type.
    """

    number: int
    name: str
    trigger: TagTrigger
    alarm: AlarmAction = field(default_factory=AlarmAction)

    def __post_init__(self) -> None:
        check_int("Event", "number", self.number)
        owner = f"Event {self.number}"
        check_str(owner, "name", self.name)
        check_type(owner, "trigger", self.trigger, TagTrigger)
        check_type(owner, "alarm", self.alarm, AlarmAction)


# ---------------------------------------------------------------------------- writing


def _flag(value: bool) -> str:
    return "True" if value else "False"


def _event_row(event: Event) -> list[str]:
    trigger, alarm = event.trigger, event.alarm
    row = [
        str(event.number),
        event.name,
        trigger.tag_name,
        TriggerDataType(trigger.data_type).value,
        TriggerState(trigger.state).value,
        str(trigger.limit_min),
        str(trigger.limit_max),
    ]
    row += [""] * len(_DATE_TIME_COLUMNS)
    row.append(_flag(alarm.enabled))
    row += alarm.texts
    row += [
        _flag(alarm.show_in_list),
        _flag(alarm.require_confirmation),
        _flag(alarm.save_to_sd),
        _flag(alarm.show_banner),
        str(alarm.text_color.to_cmore()),
        str(alarm.back_color.to_cmore()),
        _flag(alarm.text_blink),
        _flag(alarm.back_blink),
    ]
    return row


def _unique_events(events: Mapping[int, Event] | Iterable[Event]) -> dict[int, Event]:
    return unique_records(events, Event, lambda event: event.number, "number")


def _rows(events: Iterable[Event]) -> list[list[str]]:
    """Return the rows of the Simple layout for *events*, framing rows included."""
    width = len(COLUMNS)
    schema = [MARKER] + [""] * (_FIRST_TEXT - 1) + [FILL] * (width - _FIRST_TEXT)
    rows = [list(COLUMNS), schema]
    rows += [_event_row(event) for event in events]
    rows += [[""] * width for _ in range(_BLANK_ROWS)]
    rows.append([_END_MARKER] + [""] * (width - 1))
    return rows


def format_events_xls(events: Mapping[int, Event] | Iterable[Event]) -> bytes:
    """Return the bytes of a Simple-layout `.xls` file that holds *events*.

    *events* is the dict that `read_events_xls` returns, or any iterable of `Event` objects.
    The rows keep the order of *events*. Every cell is a text cell, as in C-more's export.

    Raises:
        TypeError: An item is not an `Event`.
        ValueError: Two events share a number, or the rows do not fit in an `.xls` file
            (cell length, row count, file size).
    """
    return build_xls(SHEET, _rows(_unique_events(events).values()))


def write_events_xls(path: str | Path, events: Mapping[int, Event] | Iterable[Event]) -> int:
    """Write *events* to the `.xls` file *path* in the Simple layout.

    The file holds the bytes of `format_events_xls`. Nothing is written if that function
    raises. Return the number of events written.
    """
    unique = _unique_events(events)
    Path(path).write_bytes(build_xls(SHEET, _rows(unique.values())))
    return len(unique)


# ---------------------------------------------------------------------------- reading


def _parse_flag(text: str, column: str, where: str) -> bool:
    if text == "True":
        return True
    if text == "False":
        return False
    raise ValueError(f"{where}: column {column} holds {text!r}, not True or False.")


def _parse_int(text: str, column: str, where: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise ValueError(f"{where}: column {column} holds {text!r}, not a whole number.") from None


def _parse_color(text: str, column: str, where: str) -> Color:
    value = _parse_int(text, column, where)
    try:
        return Color.from_cmore(value)
    except ValueError as err:
        raise ValueError(f"{where}: column {column} holds {text!r}. {err}") from None


def _parse_event(row: Sequence[str], where: str) -> Event:
    cell = dict(zip(COLUMNS, row, strict=True))
    for column in (COLUMNS[i] for i in _DATE_TIME_COLUMNS):
        if cell[column]:
            raise ValueError(
                f"{where}: column {column} holds {cell[column]!r}. The Simple layout has a tag "
                "trigger, so this column is empty."
            )
    alarm = AlarmAction(
        texts=row[_FIRST_TEXT : _FIRST_TEXT + LANGUAGES],
        enabled=_parse_flag(cell["Valid"], "Valid", where),
        show_in_list=_parse_flag(cell["Log"], "Log", where),
        require_confirmation=_parse_flag(cell["Confirmation"], "Confirmation", where),
        save_to_sd=_parse_flag(cell["AlarmSave"], "AlarmSave", where),
        show_banner=_parse_flag(cell["AlarmDisplay"], "AlarmDisplay", where),
        text_color=_parse_color(cell["AlarmTextColor"], "AlarmTextColor", where),
        back_color=_parse_color(cell["AlarmBackColor"], "AlarmBackColor", where),
        text_blink=_parse_flag(cell["AlarmTextBlink"], "AlarmTextBlink", where),
        back_blink=_parse_flag(cell["AlarmBackBlink"], "AlarmBackBlink", where),
    )
    limit_min = _parse_int(cell["LimitMin"], "LimitMin", where)
    limit_max = _parse_int(cell["LimitMax"], "LimitMax", where)
    number = _parse_int(cell["EventNo"], "EventNo", where)
    try:
        trigger = TagTrigger(
            cell["TagName"], cell["TagDataType"], cell["AlarmState"], limit_min, limit_max
        )
    except ValueError as err:
        raise ValueError(f"{where}: {err}") from None
    return Event(number=number, name=cell["EventName"], trigger=trigger, alarm=alarm)


def read_events_xls(path: str | Path) -> dict[int, Event]:
    """Return the events in the Simple-layout `.xls` file at *path* by number, in file order.

    Raises:
        ValueError: The file is not a Simple-layout export (the sheet, the header, the
            `_DO NOT MODIFY THIS ROW_` row or the `End Of Record` row is missing or
            different), a cell holds a number or another value that is not text, a cell of
            an event row does not parse, or two rows have the same EventNo. The message
            names the file and, for a cell, the row and the column.
    """
    name = Path(path).name
    sheet, rows = read_text_xls(path)
    if sheet != SHEET:
        raise ValueError(f"{name}: the sheet is {sheet!r}, not {SHEET!r}.")
    if not rows or tuple(rows[0]) != COLUMNS:
        raise ValueError(f"{name}: the header row is not the Simple layout's 31 columns.")
    if len(rows) < 3 or rows[1][0] != MARKER:
        raise ValueError(f"{name}: row 2 does not start with {MARKER!r}.")
    if rows[-1][0] != _END_MARKER:
        raise ValueError(f"{name}: the last row does not start with {_END_MARKER!r}.")
    events: dict[int, Event] = {}
    ended = False
    for number, row in enumerate(rows[2:-1], start=3):
        where = f"{name} row {number}"
        if ended:
            if any(row):
                raise ValueError(f"{where}: this row follows an empty row and is not empty.")
        elif any(row):
            event = _parse_event(row, where)
            if event.number in events:
                raise ValueError(f"{where}: EventNo {event.number} is on an earlier row.")
            events[event.number] = event
        else:
            ended = True
    return events
