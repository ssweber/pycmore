"""Read and write the Event Manager file of C-more's Simple (Alarm Only) layout.

The file is a `.xls` workbook of text cells with a header row, a `_DO NOT MODIFY THIS ROW_` row,
one row for each event and an `End Of Record` row. `docs/formats/events.md` describes the
columns, what the layout does not hold and the limits that are not confirmed.
"""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ._xls import read_text_xls, write_xls
from .colors import Color

__all__ = [
    "AlarmAction",
    "Event",
    "TagTrigger",
    "format_events_rows",
    "read_events_xls",
    "write_events_xls",
]

SHEET = "EventMgr"
LANGUAGES = 9

COLUMNS = (
    "EventNo", "EventName", "TagName", "TagDataType", "AlarmState", "LimitMin", "LimitMax",
    "Week", "StartTime", "EndTime", "AllDayEvent", "EveryHour", "EveryMin", "Valid",
    "Text1", "Text2", "Text3", "Text4", "Text5", "Text6", "Text7", "Text8", "Text9",
    "Log", "Confirmation", "AlarmSave", "AlarmDisplay", "AlarmTextColor", "AlarmBackColor",
    "AlarmTextBlink", "AlarmBackBlink",
)  # fmt: skip

_FIRST_TEXT = COLUMNS.index("Text1")
_DATE_TIME_COLUMNS = range(COLUMNS.index("Week"), COLUMNS.index("EveryMin") + 1)
_SCHEMA_MARKER = "_DO NOT MODIFY THIS ROW_"
_SCHEMA_FILL = "*" * 256
_END_MARKER = "End Of Record (DO NOT MODIFY THIS ROW)"
_BLANK_ROWS = 3

DEFAULT_TEXT_COLOR = Color.from_cmore(-16777216)
DEFAULT_BACK_COLOR = Color.from_cmore(-3750970)


@dataclass(frozen=True)
class TagTrigger:
    """An event that starts when a tag reaches a state.

    `data_type` and `state` hold the text that C-more writes. The fixture holds the data types
    `D` (Discrete), `S16` and `S32`, and the states `ON`, `OFF`, `Outside` (Outside Range) and
    `Range` (Inside Range). C-more may write others. `limit_min` and `limit_max` matter only
    for a range state. A new trigger is a Discrete tag going ON, with the limits 0 and
    4294967295 that C-more writes for an event with no range. A sample project holds 0 and 0.
    """

    tag_name: str
    data_type: str = "D"
    state: str = "ON"
    limit_min: int = 0
    limit_max: int = 4294967295


@dataclass(frozen=True)
class AlarmAction:
    """The Alarm action of an event.

    `enabled` is the check box of the action in the Sequence List. `texts` holds the alarm text
    of languages 1 to 9, and an unused language holds "". `show_in_list` is "Show in Alarm List",
    `require_confirmation` is "Require Confirmation", `save_to_sd` is "Save file to SD1" and
    `show_banner` is the banner. The colors and blink flags belong to the banner.
    """

    texts: tuple[str, ...] = ("",) * LANGUAGES
    enabled: bool = True
    show_in_list: bool = True
    require_confirmation: bool = False
    save_to_sd: bool = False
    show_banner: bool = True
    text_color: Color = DEFAULT_TEXT_COLOR
    back_color: Color = DEFAULT_BACK_COLOR
    text_blink: bool = False
    back_blink: bool = False

    def __post_init__(self) -> None:
        if len(self.texts) != LANGUAGES:
            raise ValueError(f"texts holds one text for each of {LANGUAGES} languages.")


@dataclass(frozen=True)
class Event:
    """One event of the Simple layout: a tag trigger and its Alarm action."""

    number: int
    name: str
    trigger: TagTrigger
    alarm: AlarmAction = field(default_factory=AlarmAction)


# ---------------------------------------------------------------------------- writing


def _flag(value: bool) -> str:
    return "True" if value else "False"


def _event_row(event: Event) -> list[str]:
    trigger, alarm = event.trigger, event.alarm
    row = [
        str(event.number),
        event.name,
        trigger.tag_name,
        trigger.data_type,
        trigger.state,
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


def format_events_rows(events: Iterable[Event]) -> list[list[str]]:
    """Return the rows of the Simple layout for *events*, framing rows included."""
    width = len(COLUMNS)
    schema = [_SCHEMA_MARKER] + [""] * (_FIRST_TEXT - 1) + [_SCHEMA_FILL] * (width - _FIRST_TEXT)
    rows = [list(COLUMNS), schema]
    rows += [_event_row(event) for event in events]
    rows += [[""] * width for _ in range(_BLANK_ROWS)]
    rows.append([_END_MARKER] + [""] * (width - 1))
    return rows


def write_events_xls(path: str | os.PathLike[str], events: Iterable[Event]) -> None:
    """Write *events* to the `.xls` file *path* in the Simple layout."""
    write_xls(path, SHEET, format_events_rows(events))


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
        texts=tuple(row[_FIRST_TEXT : _FIRST_TEXT + LANGUAGES]),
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
    trigger = TagTrigger(
        tag_name=cell["TagName"],
        data_type=cell["TagDataType"],
        state=cell["AlarmState"],
        limit_min=_parse_int(cell["LimitMin"], "LimitMin", where),
        limit_max=_parse_int(cell["LimitMax"], "LimitMax", where),
    )
    return Event(
        number=_parse_int(cell["EventNo"], "EventNo", where),
        name=cell["EventName"],
        trigger=trigger,
        alarm=alarm,
    )


def read_events_xls(path: str | os.PathLike[str]) -> list[Event]:
    """Return the events in the Simple-layout `.xls` file at *path*, in file order.

    Raises:
        ValueError: The file is not a Simple-layout export (the sheet, the header, the
            `_DO NOT MODIFY THIS ROW_` row or the `End Of Record` row is missing or
            different), a cell holds a number or another value that is not text, or a
            cell of an event row does not parse. The message names the row and the column.
    """
    sheet, rows = read_text_xls(path)
    if sheet != SHEET:
        raise ValueError(f"{path}: the sheet is {sheet!r}, not {SHEET!r}.")
    if not rows or tuple(rows[0]) != COLUMNS:
        raise ValueError(f"{path}: the header row is not the Simple layout's 31 columns.")
    if len(rows) < 3 or rows[1][0] != _SCHEMA_MARKER:
        raise ValueError(f"{path}: row 2 does not start with {_SCHEMA_MARKER!r}.")
    if rows[-1][0] != _END_MARKER:
        raise ValueError(f"{path}: the last row does not start with {_END_MARKER!r}.")
    events: list[Event] = []
    ended = False
    for number, row in enumerate(rows[2:-1], start=3):
        where = f"{Path(path).name} row {number}"
        if ended:
            if any(row):
                raise ValueError(f"{where}: this row follows an empty row and is not empty.")
        elif any(row):
            events.append(_parse_event(row, where))
        else:
            ended = True
    return events
