"""Read and write C-more's Event Manager files, in the Simple (Alarm Only) and All layouts.

Both files are `.xls` workbooks of text cells with a header row, a `_DO NOT MODIFY THIS ROW_`
row, the events and an `End Of Record` row.

- The Simple layout has one row for each event: a tag trigger and its Alarm action.
  `read_events_xls`, `write_events_xls` and `format_events_xls` handle it.
- The All layout has one row for each event's trigger and one row for each of its actions.
  `read_events_all_xls`, `write_events_all_xls` and `format_events_all_xls` handle it.

`docs/formats/events.md` describes the columns, what each layout does not hold and the
limits that are not confirmed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import time
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Any

from ._common import (
    BLACK,
    FILL,
    GREY,
    LANGUAGE_COUNT,
    MARKER,
    OPT_OUT,
    check_bool,
    check_characters,
    check_int,
    check_length,
    check_str,
    check_type,
    has_palette_numbers,
    palette_color,
    refuse_palette_numbers,
    texts,
    to_enum,
    unique_records,
)
from ._xls import build_xls, read_text_xls
from .colors import Color
from .tags import Tag, TagDataType

__all__ = [
    "AlarmAction",
    "BacklightAction",
    "Event",
    "FTPAction",
    "MailAction",
    "MathAction",
    "MathFormat",
    "MessageBoxAction",
    "MessageBoxIcon",
    "ScheduleTrigger",
    "ScreenCaptureAction",
    "ScreenChangeAction",
    "ScreenState",
    "ScreenTrigger",
    "SoundAction",
    "SpecialScreen",
    "TagAction",
    "TagCombinationTrigger",
    "TagCopyAction",
    "TagTrigger",
    "TriggerDataType",
    "TriggerState",
    "ValueFormat",
    "Weekday",
    "format_events_all_xls",
    "format_events_xls",
    "read_events_all_xls",
    "read_events_xls",
    "write_events_all_xls",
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


# ---------------------------------------------------------------------------- triggers


class TriggerDataType(StrEnum):
    """A data type code that the Event Manager writes for a tag, such as `TagDataType`.

    A tag trigger and the Tag and Tag Copy actions use these codes. `D`, `S16` and `S32`
    are in the fixtures. C-more accepted the others in the `events_all` round trip, each
    on a tag of the matching data type.
    """

    DISCRETE = "D"
    SIGNED_INT_16 = "S16"
    SIGNED_INT_32 = "S32"
    UNSIGNED_INT_16 = "U16"
    UNSIGNED_INT_32 = "U32"
    BCD_INT_16 = "B16"
    BCD_INT_32 = "B32"
    FLOATING_PT_32 = "F32"
    ASCII_STRING = "A"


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
        TagDataType.UNSIGNED_INT_16: TriggerDataType.UNSIGNED_INT_16,
        TagDataType.UNSIGNED_INT_32: TriggerDataType.UNSIGNED_INT_32,
        TagDataType.BCD_INT_16: TriggerDataType.BCD_INT_16,
        TagDataType.BCD_INT_32: TriggerDataType.BCD_INT_32,
        TagDataType.FLOATING_PT_32: TriggerDataType.FLOATING_PT_32,
        TagDataType.ASCII_STRING: TriggerDataType.ASCII_STRING,
    }
)


@dataclass(frozen=True)
class TagTrigger:
    """An event that starts when a tag reaches a state.

    `data_type` accepts a `TriggerDataType` or its text, and `state` a `TriggerState` or its
    text. The trigger stores the members. `limit_min` and `limit_max` matter only for a range
    state. They are ints, or floats for an F32 tag. The writers write a float in decimal
    digits with a decimal point, such as "0.00001" or "2.0", and an int with none. Pass an
    int for a whole number on a tag that is not F32. A new trigger is a Discrete tag going
    ON, with the limits 0 and 4294967295 that C-more writes for an event with no range. A
    sample project holds 0 and 0.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `data_type` or `state` is not the text of a member, or a limit is a
            float that is not finite.
    """

    tag_name: str
    data_type: TriggerDataType | str = TriggerDataType.DISCRETE
    state: TriggerState | str = TriggerState.ON
    limit_min: int | float = 0
    limit_max: int | float = _NO_RANGE_MAX

    def __post_init__(self) -> None:
        check_str("TagTrigger", "tag_name", self.tag_name)
        owner = f"TagTrigger on {self.tag_name!r}"
        data_type = to_enum(owner, "data_type", self.data_type, TriggerDataType)
        object.__setattr__(self, "data_type", data_type)
        object.__setattr__(self, "state", to_enum(owner, "state", self.state, TriggerState))
        _check_limit(owner, "limit_min", self.limit_min)
        _check_limit(owner, "limit_max", self.limit_max)

    @classmethod
    def for_tag(
        cls,
        tag: Tag,
        state: TriggerState | str = TriggerState.ON,
        limit_min: int | float = 0,
        limit_max: int | float = _NO_RANGE_MAX,
    ) -> TagTrigger:
        """Return a trigger on *tag*, with the trigger data type of the tag's data type.

        For example, a Discrete tag gives `D`, a Signed_int_16 tag `S16` and a BCD_int_16
        tag `B16`.

        Raises:
            TypeError: *tag* is not a `Tag`.
        """
        check_type("TagTrigger.for_tag", "tag", tag, Tag)
        return cls(tag.tag_name, _data_type_for(tag), state, limit_min, limit_max)


def _data_type_for(tag: Tag) -> TriggerDataType:
    """Return the code that the Event Manager writes for the data type of *tag*.

    Raises:
        TypeError: *tag* is not a `Tag`.
    """
    check_type("_data_type_for", "tag", tag, Tag)
    return _TRIGGER_TYPES[TagDataType(tag.data_type)]


class Weekday(StrEnum):
    """A day of the week, as the `Week` column of a Date & Time trigger names it."""

    SUNDAY = "SUN"
    MONDAY = "MON"
    TUESDAY = "TUE"
    WEDNESDAY = "WED"
    THURSDAY = "THU"
    FRIDAY = "FRI"
    SATURDAY = "SAT"


@dataclass(frozen=True)
class ScheduleTrigger:
    """An event that starts on days of the week, the Date & Time trigger of the Event Manager.

    `days` accepts a sequence of `Weekday` members or their texts. It stores a tuple of
    members from Sunday to Saturday, each once. C-more refused an empty `Week`, and
    `write_events_all_xls` refuses a trigger with no day.
    `start_time` and `end_time` are `datetime.time` values to the minute. `all_day`,
    `every_hour` and `every_minute` are the columns `AllDayEvent`, `EveryHour` and
    `EveryMin`. Which check boxes of the trigger dialog they stand for is not confirmed. The
    defaults are those of `ExportEventManager.ini` in the C-more install folder.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: A day is not the text of a `Weekday` member, or a time has seconds.
    """

    days: Sequence[Weekday | str] = tuple(Weekday)
    start_time: time = time(0, 0)
    end_time: time = time(23, 59)
    all_day: bool = False
    every_hour: int = 0
    every_minute: int = 5

    def __post_init__(self) -> None:
        owner = "ScheduleTrigger"
        if isinstance(self.days, str) or not isinstance(self.days, Sequence):
            raise TypeError(f"{owner}: days is {self.days!r}. Pass a sequence of weekdays.")
        chosen = {to_enum(owner, "days", day, Weekday) for day in self.days}
        object.__setattr__(self, "days", tuple(day for day in Weekday if day in chosen))
        for name in ("start_time", "end_time"):
            value = getattr(self, name)
            check_type(owner, name, value, time)
            if value.second or value.microsecond or value.tzinfo is not None:
                raise ValueError(f"{owner}: {name} is {value}. Pass hours and minutes only.")
        check_bool(owner, "all_day", self.all_day)
        check_int(owner, "every_hour", self.every_hour)
        check_int(owner, "every_minute", self.every_minute)


class ScreenState(StrEnum):
    """When a screen trigger starts its event: as the screen opens or as it closes."""

    OPENED = "Opened"
    CLOSED = "Closed"


@dataclass(frozen=True)
class ScreenTrigger:
    """An event that starts when a screen opens or closes.

    `when` accepts a `ScreenState` or its text and stores the member.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `screen_number` is negative, or `when` is not the text of a member.
    """

    screen_number: int
    when: ScreenState | str = ScreenState.OPENED

    def __post_init__(self) -> None:
        _check_screen("ScreenTrigger", "screen_number", self.screen_number)
        object.__setattr__(self, "when", to_enum("ScreenTrigger", "when", self.when, ScreenState))


@dataclass(frozen=True)
class TagCombinationTrigger:
    """An event that starts when a combination of two to four tag conditions is true.

    `tags` holds the conditions a, b, c and d as `TagTrigger` objects, and stores a tuple.
    `combination` is C-more's number for the way the conditions combine. C-more accepted 1
    and 2 for two tags, 3 to 6 for three tags and 7 to 11 for four tags.
    `write_events_all_xls` refuses other numbers, and a combination of one tag. Which
    number means which combination ("a AND b", "(a OR b) AND c" and so on) is not
    confirmed.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `tags` holds no condition, or more than the file's four.
    """

    combination: int
    tags: Sequence[TagTrigger]

    def __post_init__(self) -> None:
        owner = "TagCombinationTrigger"
        check_int(owner, "combination", self.combination)
        if isinstance(self.tags, str) or not isinstance(self.tags, Sequence):
            raise TypeError(f"{owner}: tags is {self.tags!r}. Pass a sequence of TagTrigger.")
        tags = tuple(self.tags)
        for tag in tags:
            check_type(owner, "tags", tag, TagTrigger)
        if not 1 <= len(tags) <= _COMBINATION_TAGS:
            raise ValueError(
                f"{owner} has {len(tags)} tags. Pass 1 to {_COMBINATION_TAGS}, the tags "
                "that the file has columns for."
            )
        object.__setattr__(self, "tags", tags)


# The CombinationType numbers that C-more 9.03 accepted for each number of tags. It refused
# the others with "ConditionNum Data Range Error" or "CombinationType Data Range Error".
_COMBINATIONS = MappingProxyType({2: range(1, 3), 3: range(3, 7), 4: range(7, 12)})
_COMBINATION_TAGS = 4

Trigger = TagTrigger | ScheduleTrigger | ScreenTrigger | TagCombinationTrigger


# ---------------------------------------------------------------------------- actions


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

    texts: Sequence[str] = ("",) * LANGUAGE_COUNT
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


def _check_screen(owner: str, name: str, value: object) -> None:
    """Raise if *value* is not an int of 0 or more. No screen has a negative number."""
    check_int(owner, name, value)
    if value < 0:  # ty: ignore[unsupported-operator]
        raise ValueError(f"{owner}: {name} is {value}. Pass 0 or more.")


def _check_fields(record: object, **kinds: type) -> None:
    """Raise `TypeError` if a field of *record* named in *kinds* has another type.

    `int` excludes `bool`, as `check_int` does.
    """
    owner = type(record).__name__
    for name, kind in kinds.items():
        value = getattr(record, name)
        if kind is int:
            check_int(owner, name, value)
        elif kind is bool:
            check_bool(owner, name, value)
        elif kind is str:
            check_str(owner, name, value)
        else:
            check_type(owner, name, value, kind)


class ValueFormat(StrEnum):
    """The format of the value that a Tag action writes, its `DataType` column.

    C-more checks the format against the tag's data type. It accepted Discrete for a
    Discrete tag, Signed Decimal for S16, Unsigned Decimal and Octal for U16, BCD for B16,
    Floating Point for F32 and Ascii String for an ASCII tag. It refused Hex with every
    value tried, so the form of a Hex value is not known.
    """

    DISCRETE = "Discrete"
    SIGNED_DECIMAL = "Signed Decimal"
    UNSIGNED_DECIMAL = "Unsigned Decimal"
    OCTAL = "Octal"
    HEX = "Hex"
    BCD = "BCD"
    FLOATING_POINT = "Floating Point"
    ASCII_STRING = "Ascii String"


@dataclass(frozen=True)
class TagAction:
    """The Tag action of an event: write a state or a value to a tag.

    `data_type` accepts a `TriggerDataType` or its text and stores the member. It must
    match the tag's data type. `on` is the Write State of a Discrete tag. C-more writes ON
    for the other data types, so leave it True there. `value` is the Write Value, as C-more
    writes it, such as "1.5" or "AB". `value_format` accepts a `ValueFormat` member or its
    text and stores the member. `enabled` is the check box of the action in the Sequence
    List.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `data_type` or `value_format` is not the text of a member.
    """

    tag_name: str
    data_type: TriggerDataType | str = TriggerDataType.DISCRETE
    on: bool = True
    value: str = "0"
    value_format: ValueFormat | str = ValueFormat.DISCRETE
    byte_swap: bool = False
    enabled: bool = True

    def __post_init__(self) -> None:
        _check_fields(self, tag_name=str, on=bool, value=str, byte_swap=bool, enabled=bool)
        owner = f"TagAction on {self.tag_name!r}"
        data_type = to_enum(owner, "data_type", self.data_type, TriggerDataType)
        object.__setattr__(self, "data_type", data_type)
        value_format = to_enum(owner, "value_format", self.value_format, ValueFormat)
        object.__setattr__(self, "value_format", value_format)


@dataclass(frozen=True)
class TagCopyAction:
    """The Tag Copy action of an event: copy the value of one tag to another.

    The data types accept a `TriggerDataType` or its text and store the member. `enabled` is
    the check box of the action in the Sequence List.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: A data type is not the text of a member.
    """

    source: str
    source_data_type: TriggerDataType | str
    destination: str
    destination_data_type: TriggerDataType | str
    source_byte_swap: bool = False
    destination_byte_swap: bool = False
    enabled: bool = True

    def __post_init__(self) -> None:
        _check_fields(self, source=str, destination=str)
        _check_fields(self, source_byte_swap=bool, destination_byte_swap=bool, enabled=bool)
        for name in ("source_data_type", "destination_data_type"):
            value = to_enum("TagCopyAction", name, getattr(self, name), TriggerDataType)
            object.__setattr__(self, name, value)


@dataclass(frozen=True)
class SoundAction:
    """The Sound action of an event.

    `sound_file` is the file's name in the project's sound library, as C-more writes it,
    such as "beep_ADC002.wav<1>". "" is the beep. `repeat` is the number of times the sound
    plays. C-more accepted 0 to 10, and `write_events_all_xls` refuses other values. What 0
    does is not confirmed. `enabled` is the check box of the action in the Sequence List.

    Raises:
        TypeError: A field has the wrong type.
    """

    sound_file: str = ""
    repeat: int = 1
    enabled: bool = True

    def __post_init__(self) -> None:
        _check_fields(self, sound_file=str, repeat=int, enabled=bool)


@dataclass(frozen=True)
class ScreenCaptureAction:
    """The Screen Capture action of an event: save an image of a screen.

    `screen_number` is the screen to capture. C-more accepted 0. `quality` is the JPEG
    quality. The C-more dialog offers 20, 40, 60, 80 and 100. `enabled` is the check box of
    the action in the Sequence List.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `screen_number` is negative.
    """

    screen_number: int = 0
    file_name: str = "FileName.jpg"
    quality: int = 60
    enabled: bool = True

    def __post_init__(self) -> None:
        _check_fields(self, file_name=str, quality=int, enabled=bool)
        _check_screen("ScreenCaptureAction", "screen_number", self.screen_number)


@dataclass(frozen=True)
class MailAction:
    """The Mail action of an event: send an e-mail.

    `address` names entries of the project's mail address book. In one run C-more accepted
    "No.1", "No.2" and "No.1,No.2", and refused "1" and "Mail1".
    `titles` and `messages` hold the subject and the body in languages 1 to 9. Each accepts
    up to nine strings and stores a tuple of nine, padded with "". `attachment` is the
    attached file, as C-more writes it. `enabled` is the check box of the action in the
    Sequence List.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `titles` or `messages` holds more than nine texts.
    """

    address: str = "No.1"
    titles: Sequence[str] = ("",) * LANGUAGE_COUNT
    messages: Sequence[str] = ("",) * LANGUAGE_COUNT
    attachment: str = ""
    enabled: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "titles", texts(self.titles, "MailAction titles"))
        object.__setattr__(self, "messages", texts(self.messages, "MailAction messages"))
        _check_fields(self, address=str, attachment=str, enabled=bool)


@dataclass(frozen=True)
class FTPAction:
    """The FTP action of an event: send a file to an FTP server.

    `address` names an entry of the project's FTP address book, and `file` the file to
    send. `enabled` is the check box of the action in the Sequence List. The defaults come
    from `ExportEventManager.ini` in the C-more install folder. C-more refused every FTP
    action that a run imported, so no C-more export holds one and the form of `address` is
    not confirmed. `write_events_all_xls` refuses an FTP action unless `check_limits` is off.

    Raises:
        TypeError: A field has the wrong type.
    """

    address: str = "No.1"
    file: str = "Log Message of Message Database"
    enabled: bool = True

    def __post_init__(self) -> None:
        _check_fields(self, address=str, file=str, enabled=bool)


@dataclass(frozen=True)
class BacklightAction:
    """The Backlight action of an event: turn the panel's backlight on or off.

    `enabled` is the check box of the action in the Sequence List.

    Raises:
        TypeError: A field has the wrong type.
    """

    on: bool = True
    enabled: bool = True

    def __post_init__(self) -> None:
        _check_fields(self, on=bool, enabled=bool)


class SpecialScreen(StrEnum):
    """A screen that a Screen Change action opens without naming its number."""

    POWER_UP = "Power Up Screen"
    PREVIOUS = "Previous Screen"
    FORWARD = "Forward Screen"


@dataclass(frozen=True)
class ScreenChangeAction:
    """The Screen Change action of an event: open a screen.

    `screen` is a screen number, or a `SpecialScreen` member or its text. The action stores
    the member. `enabled` is the check box of the action in the Sequence List.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `screen` is a negative number, or a text that is not the text of a
            member.
    """

    screen: int | SpecialScreen | str = SpecialScreen.POWER_UP
    enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.screen, int) or isinstance(self.screen, bool):
            screen = to_enum("ScreenChangeAction", "screen", self.screen, SpecialScreen)
            object.__setattr__(self, "screen", screen)
        else:
            _check_screen("ScreenChangeAction", "screen", self.screen)
        _check_fields(self, enabled=bool)


class MessageBoxIcon(StrEnum):
    """The icon of a Message Box action."""

    INFORMATION = "INFORMATION"
    QUESTION = "QUESTION"
    EXCLAMATION = "EXCLAMATION"
    ERROR = "ERROR"


@dataclass(frozen=True)
class MessageBoxAction:
    """The Message Box action of an event: show a message box on the panel.

    `icon` accepts a `MessageBoxIcon` or its text and stores the member. `titles` and
    `texts` hold the title and the text in languages 1 to 9. Each accepts up to nine strings
    and stores a tuple of nine, padded with "". `enabled` is the check box of the action in
    the Sequence List.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `icon` is not the text of a member, or `titles` or `texts` holds more
            than nine texts.
    """

    icon: MessageBoxIcon | str = MessageBoxIcon.INFORMATION
    titles: Sequence[str] = ("",) * LANGUAGE_COUNT
    texts: Sequence[str] = ("",) * LANGUAGE_COUNT
    enabled: bool = True

    def __post_init__(self) -> None:
        icon = to_enum("MessageBoxAction", "icon", self.icon, MessageBoxIcon)
        object.__setattr__(self, "icon", icon)
        object.__setattr__(self, "titles", texts(self.titles, "MessageBoxAction titles"))
        object.__setattr__(self, "texts", texts(self.texts, "MessageBoxAction texts"))
        _check_fields(self, enabled=bool)


class MathFormat(StrEnum):
    """How a Math action reads the numbers in its formula: decimal or hexadecimal."""

    DEC = "Dec"
    HEX = "Hex"


@dataclass(frozen=True)
class MathAction:
    """The Math action of an event: write the result of a formula to a tag.

    `number_format` accepts a `MathFormat` member or its text and stores the member.
    `formula` names a tag in angle brackets. C-more imported and exported unchanged the
    formulas "<Ev S16b> + 1", "SIN ( 1 ) " and "1H": one space around each operator and
    inside each parenthesis, and an H after a Hex number. No committed run shows what C-more
    does with another form. `enabled` is the check box of the action in the Sequence List.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `number_format` is not the text of a member.
    """

    tag_name: str
    formula: str
    number_format: MathFormat | str = MathFormat.DEC
    enabled: bool = True

    def __post_init__(self) -> None:
        _check_fields(self, tag_name=str, formula=str, enabled=bool)
        owner = f"MathAction on {self.tag_name!r}"
        number_format = to_enum(owner, "number_format", self.number_format, MathFormat)
        object.__setattr__(self, "number_format", number_format)


Action = (
    AlarmAction
    | TagAction
    | TagCopyAction
    | SoundAction
    | ScreenCaptureAction
    | MailAction
    | FTPAction
    | BacklightAction
    | ScreenChangeAction
    | MessageBoxAction
    | MathAction
)
_ACTION_TYPES = (
    AlarmAction,
    TagAction,
    TagCopyAction,
    SoundAction,
    ScreenCaptureAction,
    MailAction,
    FTPAction,
    BacklightAction,
    ScreenChangeAction,
    MessageBoxAction,
    MathAction,
)
_TRIGGER_TYPES_ALL = (TagTrigger, ScheduleTrigger, ScreenTrigger, TagCombinationTrigger)


_MAX_ACTIONS = 99


def _default_actions() -> tuple[Action, ...]:
    return (AlarmAction(),)


@dataclass(frozen=True)
class Event:
    """One event of the Event Manager: a trigger and the actions of its Sequence List.

    `actions` accepts any sequence of actions and stores a tuple, in the order of the
    Sequence List. A new event has one Alarm action with the defaults of `AlarmAction`.
    The Simple layout holds only an event with a `TagTrigger` and one `AlarmAction`.

    `Event` accepts actions that C-more would not import, such as a second Sound action, a
    17th action, no action, or only unchecked actions. `write_events_all_xls` refuses
    them. The Simple layout shows only the Alarm action of an event, and that action may
    be unchecked.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `number` is negative, or `actions` holds more than 99 actions (the
            most that the two digits of a row's step number hold).
    """

    number: int
    name: str
    trigger: Trigger
    actions: Sequence[Action] = field(default_factory=_default_actions)

    def __post_init__(self) -> None:
        check_int("Event", "number", self.number)
        if self.number < 0:
            raise ValueError(f"Event: number is {self.number}. Pass 0 or more.")
        owner = f"Event {self.number}"
        check_str(owner, "name", self.name)
        if not isinstance(self.trigger, _TRIGGER_TYPES_ALL):
            raise TypeError(
                f"{owner}: trigger is {self.trigger!r}. Pass a TagTrigger, ScheduleTrigger, "
                "ScreenTrigger or TagCombinationTrigger."
            )
        if isinstance(self.actions, str) or not isinstance(self.actions, Sequence):
            raise TypeError(f"{owner}: actions is {self.actions!r}. Pass a sequence of actions.")
        actions = tuple(self.actions)
        for action in actions:
            if not isinstance(action, _ACTION_TYPES):
                raise TypeError(f"{owner}: {action!r} in actions is not an action.")
        if len(actions) > _MAX_ACTIONS:
            raise ValueError(f"{owner} has {len(actions)} actions. The most is {_MAX_ACTIONS}.")
        object.__setattr__(self, "actions", actions)

    @property
    def alarm(self) -> AlarmAction | None:
        """The event's Alarm action, or None if the event has none."""
        return next((a for a in self.actions if isinstance(a, AlarmAction)), None)


# ---------------------------------------------------------------------------- shared cells


def _flag(value: bool) -> str:
    return "True" if value else "False"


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


def _parse_limit(text: str, column: str, where: str) -> int | float:
    """Return the limit in *text*: an int, or a float for the limit of an F32 tag."""
    try:
        return int(text)
    except ValueError:
        pass
    try:
        value = float(text)
    except ValueError:
        value = None
    if value is None or not math.isfinite(value):
        raise ValueError(f"{where}: column {column} holds {text!r}, not a number.")
    return value


def _check_limit(owner: str, name: str, value: object) -> None:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{owner}: {name} is {value!r}. Pass a finite number.")
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{owner}: {name} is {value!r}. Pass an integer or a float.")


def _parse_color(text: str, column: str, where: str) -> Color:
    value = _parse_int(text, column, where)
    try:
        return Color.from_cmore(value)
    except ValueError as err:
        raise ValueError(f"{where}: column {column} holds {text!r}. {err}") from None


def _alarm_colors(events: Iterable[Event]) -> list[Color]:
    alarms = [a for event in events for a in event.actions if isinstance(a, AlarmAction)]
    return [color for a in alarms for color in (a.text_color, a.back_color)]


def _with_palette_colors(events: dict[int, Event]) -> dict[int, Event]:
    """Return *events* with the colors of the EA9 palette, if the file has palette numbers."""
    if not has_palette_numbers(_alarm_colors(events.values())):
        return events

    def shown(action: Any) -> Any:
        if not isinstance(action, AlarmAction):
            return action
        return replace(
            action,
            text_color=palette_color(action.text_color),
            back_color=palette_color(action.back_color),
        )

    return {
        number: replace(event, actions=tuple(shown(action) for action in event.actions))
        for number, event in events.items()
    }


def _unique_events(events: Mapping[int, Event] | Iterable[Event]) -> dict[int, Event]:
    return unique_records(events, Event, lambda event: event.number, "number")


# The limits that C-more 9.03 showed in the events_limits and events_all_limits round trips of
# tests/fixtures/cmore/v9.03/roundtrip/. The Simple import refused a longer name or alarm text
# with a row in its import log, and dropped event 1000 with no row. The All import refused a
# longer alarm text with a row in its log.
_MAX_EVENT_NUMBER = 999
_MAX_NAME = 40
_MAX_ALARM_TEXT = 64
# The All layout's import kept the first 16 actions of an event, and only the first action of
# each type in _ONE_PER_EVENT. It dropped the others with no row in its import log.
_MAX_IMPORTED_ACTIONS = 16
_ONE_PER_EVENT = (
    AlarmAction,
    SoundAction,
    ScreenCaptureAction,
    BacklightAction,
    ScreenChangeAction,
)
_MAX_REPEAT = 10


def _check_simple(event: Event) -> None:
    owner = f"Event {event.number}"
    if event.number > _MAX_EVENT_NUMBER:
        raise ValueError(
            f"{owner}: the number is above {_MAX_EVENT_NUMBER}. C-more drops such an event "
            f"with no row in its import log. {OPT_OUT}"
        )
    check_length(owner, "name", event.name, _MAX_NAME)


def _check_all(event: Event) -> None:
    """Raise `ValueError` for what C-more's All import refused or dropped in *event*."""
    owner = f"Event {event.number}"
    trigger = event.trigger
    if isinstance(trigger, ScheduleTrigger) and not trigger.days:
        raise ValueError(f"{owner}: the trigger has no day. C-more refuses it. {OPT_OUT}")
    if isinstance(trigger, TagCombinationTrigger):
        allowed = _COMBINATIONS.get(len(trigger.tags))
        if allowed is None:
            raise ValueError(
                f"{owner}: the trigger combines {len(trigger.tags)} tag. C-more refuses fewer "
                f"than 2. {OPT_OUT}"
            )
        if trigger.combination not in allowed:
            raise ValueError(
                f"{owner}: combination is {trigger.combination}. For {len(trigger.tags)} tags "
                f"C-more accepts {allowed.start} to {allowed.stop - 1}. {OPT_OUT}"
            )
    if not any(action.enabled for action in event.actions):
        raise ValueError(
            f"{owner}: it has no checked action. C-more refuses such an event. {OPT_OUT}"
        )
    if len(event.actions) > _MAX_IMPORTED_ACTIONS:
        raise ValueError(
            f"{owner}: it has {len(event.actions)} actions. C-more imports the first "
            f"{_MAX_IMPORTED_ACTIONS} and drops the rest with no row in its import log. {OPT_OUT}"
        )
    for kind in _ONE_PER_EVENT:
        count = sum(type(action) is kind for action in event.actions)
        if count > 1:
            raise ValueError(
                f"{owner}: it has {count} actions of type {kind.__name__}. C-more imports the "
                f"first and drops the rest with no row in its import log. {OPT_OUT}"
            )
    for action in event.actions:
        if isinstance(action, SoundAction) and not 0 <= action.repeat <= _MAX_REPEAT:
            raise ValueError(
                f"{owner}: a SoundAction repeats {action.repeat} times. C-more accepts 0 to "
                f"{_MAX_REPEAT}. {OPT_OUT}"
            )
        if isinstance(action, FTPAction):
            raise ValueError(
                f"{owner}: it has an FTPAction. C-more refused every FTP action that a run "
                f"imported, so pycmore cannot check its fields. {OPT_OUT}"
            )


def _checked_events(
    events: Mapping[int, Event] | Iterable[Event], check_limits: bool, *, simple: bool
) -> dict[int, Event]:
    """Return *events* by number. Raise `ValueError` for a value past C-more's limits.

    The Simple layout's import drops an event above 999 and refuses a name over 40
    characters. The All layout's import accepted event 0, event 1000 and a name of 60
    characters. It refused or dropped what `_check_all` refuses. Both imports refuse an
    alarm text over 64 characters.
    """
    unique = _unique_events(events)
    if not check_limits:
        return unique
    for event in unique.values():
        if simple:
            _check_simple(event)
        else:
            _check_all(event)
        alarm = event.alarm
        for column, text in enumerate(alarm.texts if alarm else (), start=1):
            check_length(
                f"Event {event.number}", f"Text{column}", text, _MAX_ALARM_TEXT, markup=True
            )
    return unique


def _end_rows(width: int) -> list[list[str]]:
    rows = [[""] * width for _ in range(_BLANK_ROWS)]
    rows.append([_END_MARKER] + [""] * (width - 1))
    return rows


def _event_rows(
    path: str | Path, header: Sequence[str], marker: int, head: int, layout: str
) -> tuple[str, list[list[str]], list[tuple[int, list[str]]]]:
    """Return the file name of *path*, all its rows, and its event rows with their numbers.

    Row *marker* is the `_DO NOT MODIFY THIS ROW_` row, and *head* rows come before the
    first event. *layout* names the layout in the messages.

    Raises:
        ValueError: The sheet, the header, the marker row or the `End Of Record` row is not
            as C-more writes them, or a row that follows an empty row is not empty.
    """
    name = Path(path).name
    sheet, rows = read_text_xls(path)
    if sheet != SHEET:
        raise ValueError(f"{name}: the sheet is {sheet!r}, not {SHEET!r}.")
    if not rows or tuple(rows[0]) != tuple(header):
        raise ValueError(
            f"{name}: the header row is not the {layout} layout's {len(header)} columns."
        )
    if len(rows) <= head or rows[marker - 1][0] != MARKER:
        raise ValueError(f"{name}: row {marker} does not start with {MARKER!r}.")
    if rows[-1][0] != _END_MARKER:
        raise ValueError(f"{name}: the last row does not start with {_END_MARKER!r}.")
    result = []
    ended = False
    for number, row in enumerate(rows[head:-1], start=head + 1):
        if ended:
            if any(row):
                raise ValueError(
                    f"{name} row {number}: this row follows an empty row and is not empty."
                )
        elif any(row):
            result.append((number, row))
        else:
            ended = True
    return name, rows, result


# ---------------------------------------------------------------------------- Simple layout


def _simple_alarm(event: Event) -> AlarmAction:
    """Return the Alarm action of *event*, or raise if the Simple layout cannot hold it."""
    if not isinstance(event.trigger, TagTrigger):
        raise ValueError(
            f"Event {event.number} has a {type(event.trigger).__name__}. The Simple layout "
            "holds only a TagTrigger. Write the event with format_events_all_xls."
        )
    if len(event.actions) != 1 or not isinstance(event.actions[0], AlarmAction):
        kinds = ", ".join(type(a).__name__ for a in event.actions) or "no actions"
        raise ValueError(
            f"Event {event.number} has {kinds}. The Simple layout holds exactly one "
            "AlarmAction. Write the event with format_events_all_xls."
        )
    return event.actions[0]


def _event_row(event: Event) -> list[str]:
    alarm = _simple_alarm(event)
    trigger = event.trigger
    assert isinstance(trigger, TagTrigger)
    row = [
        str(event.number),
        event.name,
        trigger.tag_name,
        TriggerDataType(trigger.data_type).value,
        TriggerState(trigger.state).value,
        _format_limit(trigger.limit_min),
        _format_limit(trigger.limit_max),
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
    check_characters(f"Event {event.number}", zip(COLUMNS, row, strict=True))
    return row


def _rows(events: Iterable[Event]) -> list[list[str]]:
    """Return the rows of the Simple layout for *events*, framing rows included."""
    width = len(COLUMNS)
    schema = [MARKER] + [""] * (_FIRST_TEXT - 1) + [FILL] * (width - _FIRST_TEXT)
    rows = [list(COLUMNS), schema]
    rows += [_event_row(event) for event in events]
    rows += _end_rows(width)
    return rows


def _for_file(
    events: Mapping[int, Event] | Iterable[Event], check_limits: bool, *, simple: bool
) -> dict[int, Event]:
    """Return *events* by number. With *check_limits*, refuse what the readers would misread."""
    unique = _checked_events(events, check_limits, simple=simple)
    if check_limits:
        refuse_palette_numbers("events", _alarm_colors(unique.values()))
    return unique


def check_events(events: Mapping[int, Event]) -> None:
    """Raise what `format_events_xls` raises for *events*, except for their colors.

    `push` calls this. An alarm in the database of C-more 9.03 can have any color.
    """
    build_xls(SHEET, _rows(_checked_events(events, True, simple=True).values()))


def format_events_xls(
    events: Mapping[int, Event] | Iterable[Event], *, check_limits: bool = True
) -> bytes:
    """Return the bytes of a Simple-layout `.xls` file that holds *events*.

    *events* is the dict that `read_events_xls` returns, or any iterable of `Event` objects.
    The rows keep the order of *events*. Every cell is a text cell, as in C-more's export.
    With *check_limits* on, the default, a value past a limit that C-more showed is
    refused: an event number above 999, a name of more than 40 characters, or an alarm
    text of more than 64 characters in any language (outside its embedded values). Pass
    False to write such a file, for example to probe C-more.

    Raises:
        TypeError: *events* is a single event, a path or another value that is not a collection. Or an item is not an `Event`.
        ValueError: Two events share a number, a value is past a limit, a text has a control character, an event has a
            trigger other than a `TagTrigger` or actions other than one `AlarmAction`,
            or the rows do not fit in an `.xls` file (cell length, row count, file size).
    """
    return build_xls(SHEET, _rows(_for_file(events, check_limits, simple=True).values()))


def write_events_xls(
    path: str | Path,
    events: Mapping[int, Event] | Iterable[Event],
    *,
    check_limits: bool = True,
) -> int:
    """Write *events* to the `.xls` file *path* in the Simple layout.

    The file holds the bytes of `format_events_xls`. Nothing is written if that function
    raises. Return the number of events written.
    """
    unique = _for_file(events, check_limits, simple=True)
    Path(path).write_bytes(build_xls(SHEET, _rows(unique.values())))
    return len(unique)


def _parse_event(row: Sequence[str], where: str) -> Event:
    cell = dict(zip(COLUMNS, row, strict=True))
    for column in (COLUMNS[i] for i in _DATE_TIME_COLUMNS):
        if cell[column]:
            raise ValueError(
                f"{where}: column {column} holds {cell[column]!r}. The Simple layout has a tag "
                "trigger, so this column is empty."
            )
    alarm = AlarmAction(
        texts=row[_FIRST_TEXT : _FIRST_TEXT + LANGUAGE_COUNT],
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
    limit_min = _parse_limit(cell["LimitMin"], "LimitMin", where)
    limit_max = _parse_limit(cell["LimitMax"], "LimitMax", where)
    number = _parse_int(cell["EventNo"], "EventNo", where)
    try:
        trigger = TagTrigger(
            cell["TagName"], cell["TagDataType"], cell["AlarmState"], limit_min, limit_max
        )
    except ValueError as err:
        raise ValueError(f"{where}: {err}") from None
    return Event(number=number, name=cell["EventName"], trigger=trigger, actions=(alarm,))


def read_events_xls(path: str | Path) -> dict[int, Event]:
    """Return the events in the Simple-layout `.xls` file at *path* by number, in file order.

    Each event has a `TagTrigger` and one `AlarmAction`. The export of the EA9 editor has a number
    from 0 to 127 for each color. If every color of the file is such a number, the function
    returns the colors of the EA9 palette.

    Raises:
        ValueError: The file is not a Simple-layout export (the sheet, the header, the
            `_DO NOT MODIFY THIS ROW_` row or the `End Of Record` row is missing or
            different), a cell holds a number or another value that is not text, a cell of
            an event row does not parse, or two rows have the same EventNo. The message
            names the file and, for a cell, the row and the column.
    """
    name, _, rows = _event_rows(path, COLUMNS, 2, 2, "Simple")
    events: dict[int, Event] = {}
    for number, row in rows:
        where = f"{name} row {number}"
        event = _parse_event(row, where)
        if event.number in events:
            raise ValueError(f"{where}: EventNo {event.number} is on an earlier row.")
        events[event.number] = event
    return _with_palette_colors(events)


# ---------------------------------------------------------------------------- All layout

#: The number of `Field` columns of the All layout.
_ALL_FIELDS = 23
ALL_COLUMNS = ("EventNo", "EventType", "EventName") + tuple(
    f"Field{i}" for i in range(1, _ALL_FIELDS + 1)
)
_ALL_WIDTH = len(ALL_COLUMNS)
# The cells before Field1: EventNo, EventType, and the event name or the Valid flag.
_LEAD = 3


@dataclass(frozen=True)
class _Field:
    """How one field of a trigger or an action maps to the cells of its columns."""

    attr: str
    columns: tuple[str, ...]
    write: Callable[[Any], list[str]]
    read: Callable[[list[str], str], Any]


def _text(attr: str, column: str) -> _Field:
    return _Field(attr, (column,), lambda value: [value], lambda cells, where: cells[0])


def _int(attr: str, column: str) -> _Field:
    return _Field(
        attr,
        (column,),
        lambda value: [str(value)],
        lambda cells, where: _parse_int(cells[0], column, where),
    )


def _format_limit(value: float) -> str:
    """Return *value* in decimal digits. `str` writes 1e-05 for a small float."""
    if isinstance(value, float):
        text = format(Decimal(repr(value)), "f")
        return text if "." in text else text + ".0"
    return str(value)


def _limit(attr: str, column: str) -> _Field:
    return _Field(
        attr,
        (column,),
        lambda value: [_format_limit(value)],
        lambda cells, where: _parse_limit(cells[0], column, where),
    )


def _bool(attr: str, column: str) -> _Field:
    return _Field(
        attr,
        (column,),
        lambda value: [_flag(value)],
        lambda cells, where: _parse_flag(cells[0], column, where),
    )


def _color(attr: str, column: str) -> _Field:
    return _Field(
        attr,
        (column,),
        lambda value: [str(value.to_cmore())],
        lambda cells, where: _parse_color(cells[0], column, where),
    )


def _member(attr: str, column: str, kind: type[StrEnum]) -> _Field:
    """Return a field that holds a member of *kind*. The record turns the text into it."""
    return _Field(attr, (column,), lambda value: [kind(value).value], lambda cells, where: cells[0])


def _languages(attr: str, prefix: str) -> _Field:
    columns = tuple(f"{prefix}{i}" for i in range(1, LANGUAGE_COUNT + 1))
    return _Field(attr, columns, list, lambda cells, where: tuple(cells))


def _on_off(attr: str, column: str) -> _Field:
    def read(cells: list[str], where: str) -> bool:
        if cells[0] in ("ON", "OFF"):
            return cells[0] == "ON"
        raise ValueError(f"{where}: column {column} holds {cells[0]!r}, not ON or OFF.")

    return _Field(attr, (column,), lambda value: ["ON" if value else "OFF"], read)


def _days(attr: str, column: str) -> _Field:
    return _Field(
        attr,
        (column,),
        lambda value: [",".join(Weekday(day).value for day in value)],
        lambda cells, where: tuple(cells[0].split(",")) if cells[0] else (),
    )


_TIME = re.compile(r"(\d{1,2}):(\d\d)")
# C-more pads the StartTime and EndTime cells with spaces to this many characters.
_TIME_WIDTH = 8


def _time(attr: str, column: str) -> _Field:
    def read(cells: list[str], where: str) -> time:
        match = _TIME.fullmatch(cells[0].rstrip(" "))
        try:
            if match is None:
                raise ValueError
            return time(int(match[1]), int(match[2]))
        except ValueError:
            raise ValueError(
                f"{where}: column {column} holds {cells[0]!r}, not a time such as 8:05."
            ) from None

    def write(value: time) -> list[str]:
        return [f"{value.hour}:{value.minute:02}".ljust(_TIME_WIDTH)]

    return _Field(attr, (column,), write, read)


def _screen(attr: str, column: str) -> _Field:
    def read(cells: list[str], where: str) -> int | str:
        return int(cells[0]) if cells[0].isdigit() else cells[0]

    def write(value: int | str) -> list[str]:
        return [str(value) if isinstance(value, int) else SpecialScreen(value).value]

    return _Field(attr, (column,), write, read)


_TAG_FIELDS = (
    _text("tag_name", "TagName"),
    _member("data_type", "TagDataType", TriggerDataType),
    _member("state", "AlarmState", TriggerState),
    _limit("limit_min", "LimitMin"),
    _limit("limit_max", "LimitMax"),
)


@dataclass(frozen=True)
class _Layout:
    """The row of one trigger or action type in the All layout.

    *first* is the number of the `Field` column that holds the first of *fields*. The
    columns of *fields* follow each other. The layout's schema row names them.
    """

    event_type: str
    kind: type
    first: int
    fields: tuple[_Field, ...]

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(column for f in self.fields for column in f.columns)

    def cells(self, record: object) -> list[str]:
        """Return the 23 `Field` cells of *record*."""
        values = [cell for f in self.fields for cell in f.write(getattr(record, f.attr))]
        cells = [""] * (self.first - 1) + values
        return cells + [""] * (_ALL_FIELDS - len(cells))

    def parse(self, cells: list[str], where: str, **extra: Any) -> Any:
        """Return the record of the 23 `Field` cells *cells*, with the fields in *extra*."""
        start = self.first - 1
        end = start + len(self.columns)
        for index, cell in enumerate(cells):
            if cell and not start <= index < end:
                raise ValueError(
                    f"{where}: column Field{index + 1} holds {cell!r}. A {self.event_type} row "
                    f"has only Field{self.first} to Field{end}."
                )
        values = dict(extra)
        position = start
        for f in self.fields:
            values[f.attr] = f.read(cells[position : position + len(f.columns)], where)
            position += len(f.columns)
        try:
            return self.kind(**values)
        except ValueError as err:
            raise ValueError(f"{where}: {err}") from None


class _CombinationLayout(_Layout):
    """The row of a tag combination trigger: ConditionNum, CombinationType and four tags.

    ConditionNum is the number of tags. The tags that the trigger does not use are empty.
    """

    @property
    def columns(self) -> tuple[str, ...]:
        tags = (f"{f.columns[0]}{n}" for n in range(1, _COMBINATION_TAGS + 1) for f in _TAG_FIELDS)
        return ("ConditionNum", "CombinationType", *tags)

    def cells(self, record: object) -> list[str]:
        assert isinstance(record, TagCombinationTrigger)
        values = [str(len(record.tags)), str(record.combination)]
        for tag in record.tags:
            values += [cell for f in _TAG_FIELDS for cell in f.write(getattr(tag, f.attr))]
        return values + [""] * (_ALL_FIELDS - len(values))

    def parse(self, cells: list[str], where: str, **extra: Any) -> Any:
        width = len(self.columns)
        if any(cells[width:]):
            raise ValueError(f"{where}: a cell after LimitMax{_COMBINATION_TAGS} is not empty.")
        count = _parse_int(cells[0], "ConditionNum", where)
        combination = _parse_int(cells[1], "CombinationType", where)
        if not 1 <= count <= _COMBINATION_TAGS:
            raise ValueError(f"{where}: column ConditionNum holds {count}, not 1 to 4.")
        size = len(_TAG_FIELDS)
        tags = []
        for n in range(_COMBINATION_TAGS):
            group = cells[2 + n * size : 2 + (n + 1) * size]
            if n >= count:
                if any(group):
                    raise ValueError(
                        f"{where}: ConditionNum is {count}, and tag {n + 1} is not empty."
                    )
                continue
            values = {
                f.attr: f.read([cell], where) for f, cell in zip(_TAG_FIELDS, group, strict=True)
            }
            tags.append(values)
        try:
            return TagCombinationTrigger(combination, [TagTrigger(**t) for t in tags], **extra)
        except ValueError as err:
            raise ValueError(f"{where}: {err}") from None


_TRIGGER_LAYOUTS = (
    _Layout("EventTag", TagTrigger, 1, _TAG_FIELDS),
    _Layout(
        "EventDate",
        ScheduleTrigger,
        6,
        (
            _days("days", "Week"),
            _time("start_time", "StartTime"),
            _time("end_time", "EndTime"),
            _bool("all_day", "AllDayEvent"),
            _int("every_hour", "EveryHour"),
            _int("every_minute", "EveryMin"),
        ),
    ),
    _Layout(
        "EventScreen",
        ScreenTrigger,
        12,
        (_int("screen_number", "ScreenNumber"), _member("when", "WhenScreenIs", ScreenState)),
    ),
    _CombinationLayout("EventTagCombination", TagCombinationTrigger, 1, ()),
)

_ACTION_LAYOUTS = (
    _Layout(
        "Alarm",
        AlarmAction,
        1,
        (
            _languages("texts", "Text"),
            _bool("show_in_list", "Log"),
            _bool("require_confirmation", "Confirmation"),
            _bool("save_to_sd", "AlarmSave"),
            _bool("show_banner", "AlarmDisplay"),
            _color("text_color", "AlarmTextColor"),
            _color("back_color", "AlarmBackColor"),
            _bool("text_blink", "AlarmTextBlink"),
            _bool("back_blink", "AlarmBackBlink"),
        ),
    ),
    _Layout(
        "Tag",
        TagAction,
        1,
        (
            _text("tag_name", "TagName"),
            _member("data_type", "TagDataType", TriggerDataType),
            _on_off("on", "WriteState"),
            _text("value", "WriteValue"),
            _member("value_format", "DataType", ValueFormat),
            _bool("byte_swap", "ByteSwap"),
        ),
    ),
    _Layout(
        "TagCopy",
        TagCopyAction,
        1,
        (
            _text("source", "SrcTagName"),
            _member("source_data_type", "SrcTagDataType", TriggerDataType),
            _text("destination", "DstTagName"),
            _member("destination_data_type", "DstTagDataType", TriggerDataType),
            _bool("source_byte_swap", "SrcByteSwap"),
            _bool("destination_byte_swap", "DstByteSwap"),
        ),
    ),
    _Layout(
        "Sound", SoundAction, 1, (_text("sound_file", "SoundFile"), _int("repeat", "SoundRepeat"))
    ),
    _Layout(
        "ScreenCapture",
        ScreenCaptureAction,
        1,
        (
            _int("screen_number", "ScreenNumber"),
            _text("file_name", "SaveFileName"),
            _int("quality", "CaptureQuality"),
        ),
    ),
    _Layout(
        "Mail",
        MailAction,
        1,
        (
            _text("address", "SendAddress"),
            _languages("titles", "Title"),
            _languages("messages", "Message"),
            _text("attachment", "AttachedFileInfo"),
        ),
    ),
    _Layout("FTP", FTPAction, 1, (_text("address", "SendAddress"), _text("file", "SendFileInfo"))),
    _Layout("Backlight", BacklightAction, 1, (_on_off("on", "Backlight"),)),
    _Layout("ScreenChange", ScreenChangeAction, 1, (_screen("screen", "ScreenChange"),)),
    _Layout(
        "MessageBox",
        MessageBoxAction,
        1,
        (
            _member("icon", "Icon", MessageBoxIcon),
            _languages("titles", "Title"),
            _languages("texts", "Text"),
        ),
    ),
    _Layout(
        "Math",
        MathAction,
        1,
        (
            _text("tag_name", "TagName"),
            _member("number_format", "DataType", MathFormat),
            _text("formula", "Formula"),
        ),
    ),
)

_BY_TYPE = {layout.event_type: layout for layout in _TRIGGER_LAYOUTS + _ACTION_LAYOUTS}
_BY_KIND = {layout.kind: layout for layout in _TRIGGER_LAYOUTS + _ACTION_LAYOUTS}
_TRIGGER_NAMES = {layout.event_type for layout in _TRIGGER_LAYOUTS}


def _schema_row(layout: _Layout, lead: str) -> list[str]:
    cells = [""] * (layout.first - 1) + list(layout.columns)
    return ["", layout.event_type, lead] + cells + [""] * (_ALL_FIELDS - len(cells))


def _all_schema() -> list[list[str]]:
    """Return the rows between the header and the first event: the schema of each type."""
    rows = [_schema_row(layout, "") for layout in _TRIGGER_LAYOUTS]
    rows.append([MARKER, "", ""] + [FILL] * _ALL_FIELDS)
    rows += [_schema_row(layout, "Valid") for layout in _ACTION_LAYOUTS]
    return rows


_ALL_SCHEMA = _all_schema()
# The rows above the first event: the header and the schema rows.
_ALL_HEAD = 1 + len(_ALL_SCHEMA)
_ALL_MARKER_ROW = 1 + len(_TRIGGER_LAYOUTS) + 1
_STEP = re.compile(r"(\d+)-(\d\d)")


def _all_event_rows(event: Event) -> list[list[str]]:
    owner = f"Event {event.number}"
    check_characters(owner, [("EventName", event.name)])

    def cells(record: object) -> list[str]:
        layout = _BY_KIND[type(record)]
        found = layout.cells(record)
        check_characters(owner, zip(layout.columns, found[layout.first - 1 :], strict=False))
        return found

    layout = _BY_KIND[type(event.trigger)]
    rows = [[f"{event.number}-00", layout.event_type, event.name] + cells(event.trigger)]
    for step, action in enumerate(event.actions, 1):
        layout = _BY_KIND[type(action)]
        lead = [f"{event.number}-{step:02}", layout.event_type, _flag(action.enabled)]
        rows.append(lead + cells(action))
    return rows


def _all_rows(events: Iterable[Event]) -> list[list[str]]:
    """Return the rows of the All layout for *events*, framing rows included."""
    rows = [list(ALL_COLUMNS)] + [list(row) for row in _ALL_SCHEMA]
    for event in events:
        rows += _all_event_rows(event)
    rows += _end_rows(_ALL_WIDTH)
    return rows


def format_events_all_xls(
    events: Mapping[int, Event] | Iterable[Event], *, check_limits: bool = True
) -> bytes:
    """Return the bytes of an All-layout `.xls` file that holds *events*.

    *events* is the dict that `read_events_all_xls` or `read_events_xls` returns, or any
    iterable of `Event` objects. The events keep the order of *events*, and each event's
    actions keep their order. Every cell is a text cell, as in C-more's export.
    With *check_limits* on, the default, the function refuses what C-more's All import
    refused or dropped in a round trip:

    - an alarm text of more than 64 characters in any language, outside its embedded
      values;
    - an event with no checked action, or with more than 16 actions;
    - an event with two Alarm, Sound, Screen Capture, Backlight or Screen Change actions;
    - a Date & Time trigger with no day;
    - a tag combination of one tag, or with a combination number that C-more refused;
    - a Sound action that repeats fewer than 0 or more than 10 times;
    - any FTP action, because C-more refused every FTP action that a run imported.

    Pass False to write such a file, for example to probe C-more. Unlike the Simple
    layout, the All import accepted event 1000 and a name of 60 characters.

    Raises:
        TypeError: *events* is a single event, a path or another value that is not a collection. Or an item is not an `Event`.
        ValueError: Two events share a number, a value is past a limit, a text has a control character, or the rows do
            not fit in an `.xls` file (cell length, row count, file size).
    """
    return build_xls(SHEET, _all_rows(_for_file(events, check_limits, simple=False).values()))


def write_events_all_xls(
    path: str | Path,
    events: Mapping[int, Event] | Iterable[Event],
    *,
    check_limits: bool = True,
) -> int:
    """Write *events* to the `.xls` file *path* in the All layout.

    The file holds the bytes of `format_events_all_xls`. Nothing is written if that function
    raises. Return the number of events written.
    """
    unique = _for_file(events, check_limits, simple=False)
    Path(path).write_bytes(build_xls(SHEET, _all_rows(unique.values())))
    return len(unique)


def read_events_all_xls(path: str | Path) -> dict[int, Event]:
    """Return the events in the All-layout `.xls` file at *path* by number, in file order.

    Each event's first row is its trigger, numbered `<event>-00`. Its actions follow,
    numbered `<event>-01`, `<event>-02` and so on. The function reads the color numbers of the EA9
    editor as `read_events_xls` does.

    Raises:
        ValueError: The file is not an All-layout export (the sheet, the header, a schema
            row, the `_DO NOT MODIFY THIS ROW_` row or the `End Of Record` row is missing or
            different), a cell holds a number or another value that is not text, a cell of
            an event row does not parse, the rows of an event are not numbered in order, or
            two events have the same number. The message names the file and, for a cell,
            the row and the column.
    """
    name, all_rows, rows = _event_rows(path, ALL_COLUMNS, _ALL_MARKER_ROW, _ALL_HEAD, "All")
    for number, (row, expected) in enumerate(zip(all_rows[1:], _ALL_SCHEMA, strict=False), start=2):
        if number != _ALL_MARKER_ROW and row != expected:
            raise ValueError(
                f"{name} row {number}: the schema row of {expected[1]} is not C-more's. "
                f"C-more writes {expected}."
            )
    events: dict[int, Event] = {}
    current: dict[str, Any] | None = None

    def finish() -> None:
        if current is not None:
            try:
                event = Event(**current)
            except ValueError as err:
                raise ValueError(f"{name}: {err}") from None
            events[event.number] = event

    for number, row in rows:
        where = f"{name} row {number}"
        match = _STEP.fullmatch(row[0])
        if match is None:
            raise ValueError(f"{where}: EventNo is {row[0]!r}, not <event>-<step> as 1-00.")
        event_number, step = int(match[1]), int(match[2])
        layout = _BY_TYPE.get(row[1])
        if layout is None:
            raise ValueError(f"{where}: EventType {row[1]!r} is not a type that pycmore knows.")
        if step == 0:
            if layout.event_type not in _TRIGGER_NAMES:
                raise ValueError(f"{where}: step 00 is the trigger, and {row[1]} is an action.")
            finish()
            if event_number in events:
                raise ValueError(f"{where}: event {event_number} is on earlier rows.")
            trigger = layout.parse(row[_LEAD:], where)
            current = {"number": event_number, "name": row[2], "trigger": trigger, "actions": []}
            continue
        if current is None or event_number != current["number"]:
            raise ValueError(f"{where}: EventNo {row[0]} does not follow the row of its trigger.")
        if step != len(current["actions"]) + 1:
            raise ValueError(
                f"{where}: EventNo {row[0]} is out of order. The step after "
                f"{len(current['actions']):02} is {len(current['actions']) + 1:02}."
            )
        if layout.event_type in _TRIGGER_NAMES:
            raise ValueError(f"{where}: {row[1]} is a trigger, and step {step:02} is an action.")
        enabled = _parse_flag(row[2], "EventName (Valid)", where)
        current["actions"].append(layout.parse(row[_LEAD:], where, enabled=enabled))
    finish()
    return _with_palette_colors(events)
