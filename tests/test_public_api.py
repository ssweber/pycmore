"""A snapshot of the public API: the names in `pycmore.__all__` and their signatures.

A change to this file is a change to the public API. Say so in the CHANGELOG.
"""

from __future__ import annotations

import enum
import importlib
import inspect
import typing

import pytest

import pycmore

_NINE = "('', '', '', '', '', '', '', '', '')"
_DATACLASS_TEXTS = f"texts: 'Sequence[str]' = {_NINE}"
_FORMAT_EVENTS = (
    "(events: 'Mapping[int, Event] | Iterable[Event]', *, check_limits: 'bool' = True) -> 'bytes'"
)
_WRITE_EVENTS = (
    "(path: 'str | Path', events: 'Mapping[int, Event] | Iterable[Event]', *, "
    "check_limits: 'bool' = True) -> 'int'"
)
_BLACK = "Color(red=0, green=0, blue=0, alpha=255)"
_GREY = "Color(red=198, green=195, blue=198, alpha=255)"

# Each public name, mapped to its signature, its enum members or its value. A class also
# lists the signature of each public method that it defines.
EXPECTED: dict[str, object] = {
    "ALARM_SCREEN": "<AlarmActionAlarm>",
    "AlarmAction": (
        f"({_DATACLASS_TEXTS}, enabled: 'bool' = True, show_in_list: 'bool' = True, "
        "require_confirmation: 'bool' = False, save_to_sd: 'bool' = False, "
        f"show_banner: 'bool' = True, text_color: 'Color' = {_BLACK}, "
        f"back_color: 'Color' = {_GREY}, text_blink: 'bool' = False, "
        "back_blink: 'bool' = False) -> None"
    ),
    "Color": "(red: 'int', green: 'int', blue: 'int', alpha: 'int' = 255) -> None",
    "Color.from_cmore": "(value: 'int') -> 'Color'",
    "Color.to_cmore": "(self) -> 'int'",
    "BacklightAction": "(on: 'bool' = True, enabled: 'bool' = True) -> None",
    "Device": (
        "(kind: 'DeviceKind | int', name: 'str' = 'DEV001', *, ip: 'str | None' = None, "
        "station: 'int | None' = None) -> None"
    ),
    "Device.read_nicknames": (
        "(self, nicknames: 'str | Path | Mapping[int, AddressRecord] | Iterable[AddressRecord]', "
        "prefix: 'str' = '') -> 'list[Tag]'"
    ),
    "Device.read_tags": (
        "(self, path: 'str | Path', prefix: 'str' = '', *, "
        "system_tags: 'bool' = False) -> 'list[Tag]'"
    ),
    "Device.tag": (
        "(self, name: 'str', address: 'str', data_type: 'TagDataType | str | None' = None, *, "
        "data_count: 'int | None' = None) -> 'Tag'"
    ),
    "Event": (
        "(number: 'int', name: 'str', trigger: 'Trigger', "
        "actions: 'Sequence[Action]' = <factory>) -> None"
    ),
    "FTPAction": (
        "(address: 'str' = 'No.1', file: 'str' = 'Log Message of Message Database', "
        "enabled: 'bool' = True) -> None"
    ),
    "LANGUAGE_COUNT": 9,
    "LanguageKey": "(screen: 'str', name: 'str', property: 'str', index: 'int | None' = None) "
    "-> None",
    "LanguageRow": "(key: 'LanguageKey', texts: 'Sequence[str]', *, was_empty: 'bool' = False) "
    "-> None",
    "MESSAGE_BOX_SCREEN": "<AlarmActionMsgBox>",
    "MESSAGE_SCREEN": "<Message>",
    "MailAction": (
        f"(address: 'str' = 'No.1', titles: 'Sequence[str]' = {_NINE}, "
        f"messages: 'Sequence[str]' = {_NINE}, attachment: 'str' = '', "
        "enabled: 'bool' = True) -> None"
    ),
    "MathAction": (
        "(tag_name: 'str', formula: 'str', number_format: 'MathFormat | str' = "
        "<MathFormat.DEC: 'Dec'>, enabled: 'bool' = True) -> None"
    ),
    "MathFormat": [("DEC", "Dec"), ("HEX", "Hex")],
    "MessageBoxAction": (
        "(icon: 'MessageBoxIcon | str' = <MessageBoxIcon.INFORMATION: 'INFORMATION'>, "
        f"titles: 'Sequence[str]' = {_NINE}, texts: 'Sequence[str]' = {_NINE}, "
        "enabled: 'bool' = True) -> None"
    ),
    "MessageBoxIcon": [
        ("INFORMATION", "INFORMATION"),
        ("QUESTION", "QUESTION"),
        ("EXCLAMATION", "EXCLAMATION"),
        ("ERROR", "ERROR"),
    ],
    "Message": (
        f"(number: 'int', {_DATACLASS_TEXTS}, text_color: 'Color' = {_BLACK}, "
        f"text_blink: 'bool' = False, back_color: 'Color' = {_GREY}, "
        "back_blink: 'bool' = False, text_size: 'int' = 12, log: 'bool' = False, "
        "sound: 'bool' = False, sound_file: 'str' = '', sound_repeat: 'int' = 1) -> None"
    ),
    "ScheduleTrigger": (
        "(days: 'Sequence[Weekday | str]' = (<Weekday.SUNDAY: 'SUN'>, "
        "<Weekday.MONDAY: 'MON'>, <Weekday.TUESDAY: 'TUE'>, <Weekday.WEDNESDAY: 'WED'>, "
        "<Weekday.THURSDAY: 'THU'>, <Weekday.FRIDAY: 'FRI'>, <Weekday.SATURDAY: 'SAT'>), "
        "start_time: 'time' = datetime.time(0, 0), end_time: 'time' = datetime.time(23, 59), "
        "all_day: 'bool' = False, every_hour: 'int' = 0, every_minute: 'int' = 5) -> None"
    ),
    "ScreenCaptureAction": (
        "(screen_number: 'int' = 0, file_name: 'str' = 'FileName.jpg', quality: 'int' = 60, "
        "enabled: 'bool' = True) -> None"
    ),
    "ScreenChangeAction": (
        "(screen: 'int | SpecialScreen | str' = <SpecialScreen.POWER_UP: 'Power Up Screen'>, "
        "enabled: 'bool' = True) -> None"
    ),
    "ScreenState": [("OPENED", "Opened"), ("CLOSED", "Closed")],
    "ScreenTrigger": (
        "(screen_number: 'int', when: 'ScreenState | str' = <ScreenState.OPENED: 'Opened'>) -> None"
    ),
    "SoundAction": "(sound_file: 'str' = '', repeat: 'int' = 1, enabled: 'bool' = True) -> None",
    "SpecialScreen": [
        ("POWER_UP", "Power Up Screen"),
        ("PREVIOUS", "Previous Screen"),
        ("FORWARD", "Forward Screen"),
    ],
    "Tag": (
        "(tag_name: 'str', data_type: 'TagDataType | str', address: 'str' = '', "
        "device: 'Device | None' = None, data_count: 'int' = 1, "
        "retentive: 'bool' = False, array_start: 'int' = 0, array_end: 'int' = 0) -> None"
    ),
    "TagAction": (
        "(tag_name: 'str', data_type: 'TriggerDataType | str' = "
        "<TriggerDataType.DISCRETE: 'D'>, on: 'bool' = True, value: 'str' = '0', "
        "value_format: 'ValueFormat | str' = <ValueFormat.DISCRETE: 'Discrete'>, "
        "byte_swap: 'bool' = False, enabled: 'bool' = True) -> None"
    ),
    "TagCombinationTrigger": "(combination: 'int', tags: 'Sequence[TagTrigger]') -> None",
    "TagCopyAction": (
        "(source: 'str', source_data_type: 'TriggerDataType | str', destination: 'str', "
        "destination_data_type: 'TriggerDataType | str', source_byte_swap: 'bool' = False, "
        "destination_byte_swap: 'bool' = False, enabled: 'bool' = True) -> None"
    ),
    "TagDataType": [
        ("DISCRETE", "Discrete"),
        ("SIGNED_INT_16", "Signed_int_16"),
        ("SIGNED_INT_32", "Signed_int_32"),
        ("UNSIGNED_INT_16", "Unsigned_int_16"),
        ("UNSIGNED_INT_32", "Unsigned_int_32"),
        ("BCD_INT_16", "BCD_int_16"),
        ("BCD_INT_32", "BCD_int_32"),
        ("FLOATING_PT_32", "Floating_PT_32"),
        ("ASCII_STRING", "Ascii_String"),
    ],
    "TagTrigger": (
        "(tag_name: 'str', data_type: 'TriggerDataType | str' = "
        "<TriggerDataType.DISCRETE: 'D'>, state: 'TriggerState | str' = "
        "<TriggerState.ON: 'ON'>, limit_min: 'int | float' = 0, "
        "limit_max: 'int | float' = 4294967295) -> None"
    ),
    "TagTrigger.for_tag": (
        "(tag: 'Tag', state: 'TriggerState | str' = <TriggerState.ON: 'ON'>, "
        "limit_min: 'int | float' = 0, limit_max: 'int | float' = 4294967295) -> 'TagTrigger'"
    ),
    "TriggerDataType": [
        ("DISCRETE", "D"),
        ("SIGNED_INT_16", "S16"),
        ("SIGNED_INT_32", "S32"),
        ("UNSIGNED_INT_16", "U16"),
        ("UNSIGNED_INT_32", "U32"),
        ("BCD_INT_16", "B16"),
        ("BCD_INT_32", "B32"),
        ("FLOATING_PT_32", "F32"),
        ("ASCII_STRING", "A"),
    ],
    "TriggerState": [
        ("ON", "ON"),
        ("OFF", "OFF"),
        ("OUTSIDE_RANGE", "Outside"),
        ("INSIDE_RANGE", "Range"),
    ],
    "ValueFormat": [
        ("DISCRETE", "Discrete"),
        ("SIGNED_DECIMAL", "Signed Decimal"),
        ("UNSIGNED_DECIMAL", "Unsigned Decimal"),
        ("OCTAL", "Octal"),
        ("HEX", "Hex"),
        ("BCD", "BCD"),
        ("FLOATING_POINT", "Floating Point"),
        ("ASCII_STRING", "Ascii String"),
    ],
    "Weekday": [
        ("SUNDAY", "SUN"),
        ("MONDAY", "MON"),
        ("TUESDAY", "TUE"),
        ("WEDNESDAY", "WED"),
        ("THURSDAY", "THU"),
        ("FRIDAY", "FRI"),
        ("SATURDAY", "SAT"),
    ],
    "format_events_all_xls": _FORMAT_EVENTS,
    "format_events_xls": _FORMAT_EVENTS,
    "format_language_xls": (
        "(rows: 'Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow]', *, "
        "allow_empty_object_text: 'bool' = False, check_limits: 'bool' = True) -> 'bytes'"
    ),
    "format_messages_xls": (
        "(messages: 'Mapping[int, Message] | Iterable[Message]', *, "
        "check_limits: 'bool' = True) -> 'bytes'"
    ),
    "format_tags_csv": (
        "(tags: 'Mapping[str, Tag] | Iterable[Tag]', *, check_limits: 'bool' = True) -> 'str'"
    ),
    "read_events_all_xls": "(path: 'str | Path') -> 'dict[int, Event]'",
    "read_events_xls": "(path: 'str | Path') -> 'dict[int, Event]'",
    "read_language_xls": "(path: 'str | Path') -> 'dict[LanguageKey, LanguageRow]'",
    "read_messages_xls": "(path: 'str | Path') -> 'dict[int, Message]'",
    "read_tags_csv": "(path: 'str | Path') -> 'dict[str, Tag]'",
    "set_language_text": [
        "(records: 'Mapping[int, Message] | Iterable[Message]', language: 'int', "
        "texts: 'Mapping[int, str]') -> 'dict[int, Message]'",
        "(records: 'Mapping[int, Event] | Iterable[Event]', language: 'int', "
        "texts: 'Mapping[int, str]') -> 'dict[int, Event]'",
        "(records: 'Mapping[LanguageKey, LanguageRow] | Iterable[LanguageRow]', "
        "language: 'int', texts: 'Mapping[LanguageKey, str]') -> "
        "'dict[LanguageKey, LanguageRow]'",
    ],
    "write_events_all_xls": _WRITE_EVENTS,
    "write_events_xls": _WRITE_EVENTS,
    "write_language_xls": (
        "(path: 'str | Path', rows: 'Mapping[LanguageKey, LanguageRow] | "
        "Iterable[LanguageRow]', *, allow_empty_object_text: 'bool' = False, "
        "check_limits: 'bool' = True) -> 'int'"
    ),
    "write_messages_xls": (
        "(path: 'str | Path', messages: 'Mapping[int, Message] | Iterable[Message]', *, "
        "check_limits: 'bool' = True) -> 'int'"
    ),
    "write_tags_csv": (
        "(path: 'str | Path', tags: 'Mapping[str, Tag] | Iterable[Tag]', *, "
        "check_limits: 'bool' = True) -> 'int'"
    ),
}


def _describe(name: str, obj: object) -> dict[str, object]:
    """Return the snapshot entries for the public name *name*."""
    if isinstance(obj, type) and issubclass(obj, enum.Enum):
        return {name: [(member.name, member.value) for member in obj]}
    if isinstance(obj, type):
        signature = inspect.signature(obj)
        public = [each for each in signature.parameters.values() if not each.name.startswith("_")]
        entries: dict[str, object] = {name: str(signature.replace(parameters=public))}
        for attr, value in vars(obj).items():
            if attr.startswith("_"):
                continue
            if isinstance(value, classmethod | staticmethod) or inspect.isfunction(value):
                entries[f"{name}.{attr}"] = str(inspect.signature(getattr(obj, attr)))
        return entries
    if callable(obj):
        overloads = typing.get_overloads(obj)
        if overloads:
            return {name: [str(inspect.signature(o)) for o in overloads]}
        return {name: str(inspect.signature(obj))}
    return {name: obj}


def test_all_names_are_unique_and_in_the_snapshot() -> None:
    assert len(set(pycmore.__all__)) == len(pycmore.__all__)
    assert sorted(pycmore.__all__) == sorted(name for name in EXPECTED if "." not in name)


def test_public_api_matches_the_snapshot() -> None:
    actual: dict[str, object] = {}
    for name in sorted(pycmore.__all__):
        actual.update(_describe(name, getattr(pycmore, name)))
    assert actual == EXPECTED


@pytest.mark.parametrize(
    "module",
    [
        "pycmore.colors",
        "pycmore.events",
        "pycmore.language",
        "pycmore.messages",
        "pycmore.tags",
    ],
)
def test_every_name_in_a_module_all_resolves(module: str) -> None:
    loaded = importlib.import_module(module)
    for name in loaded.__all__:
        assert getattr(loaded, name) is getattr(pycmore, name)


def test_every_name_in_all_resolves() -> None:
    for name in pycmore.__all__:
        assert hasattr(pycmore, name), name
