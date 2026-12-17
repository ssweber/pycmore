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

_DATACLASS_TEXTS = "texts: 'Sequence[str]' = ('', '', '', '', '', '', '', '', '')"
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
    "Event": (
        "(number: 'int', name: 'str', trigger: 'TagTrigger', "
        "alarm: 'AlarmAction' = <factory>) -> None"
    ),
    "LANGUAGES": 9,
    "LanguageKey": "(screen: 'str', name: 'str', property: 'str') -> None",
    "LanguageRow": "(key: 'LanguageKey', texts: 'Sequence[str]') -> None",
    "MAX_MESSAGES_PER_OBJECT": 255,
    "MESSAGE_SCREEN": "<Message>",
    "Message": (
        f"(number: 'int', {_DATACLASS_TEXTS}, text_color: 'Color' = {_BLACK}, "
        f"text_blink: 'bool' = False, back_color: 'Color' = {_GREY}, "
        "back_blink: 'bool' = False, text_size: 'int' = 12, log: 'bool' = False, "
        "sound: 'bool' = False, sound_file: 'str' = '', sound_repeat: 'int' = 1) -> None"
    ),
    "Tag": (
        "(tag_name: 'str', data_type: 'TagDataType | str', address: 'str' = '', "
        "device_name: 'str' = '<INTERNAL>', protocol_id: 'int' = 0, data_count: 'int' = 1, "
        "retentive: 'bool' = False, array_start: 'int' = 0, array_end: 'int' = 0) -> None"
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
        "<TriggerState.ON: 'ON'>, limit_min: 'int' = 0, limit_max: 'int' = 4294967295) -> None"
    ),
    "TagTrigger.for_tag": (
        "(tag: 'Tag', state: 'TriggerState | str' = <TriggerState.ON: 'ON'>, "
        "limit_min: 'int' = 0, limit_max: 'int' = 4294967295) -> 'TagTrigger'"
    ),
    "TriggerDataType": [("DISCRETE", "D"), ("SIGNED_INT_16", "S16"), ("SIGNED_INT_32", "S32")],
    "TriggerState": [
        ("ON", "ON"),
        ("OFF", "OFF"),
        ("OUTSIDE_RANGE", "Outside"),
        ("INSIDE_RANGE", "Range"),
    ],
    "click_tag": (
        "(name: 'str', address: 'str', *, device_name: 'str' = 'DEV001', "
        "protocol_id: 'int' = 113) -> 'Tag'"
    ),
    "format_events_xls": "(events: 'Mapping[int, Event] | Iterable[Event]') -> 'bytes'",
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
    "tags_from_nicknames": (
        "(records: 'Mapping[int, AddressRecord] | Iterable[AddressRecord]', *, "
        "device_name: 'str' = 'DEV001', protocol_id: 'int' = 113) -> 'list[Tag]'"
    ),
    "write_events_xls": (
        "(path: 'str | Path', events: 'Mapping[int, Event] | Iterable[Event]') -> 'int'"
    ),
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
        entries: dict[str, object] = {name: str(inspect.signature(obj))}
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
        "pycmore.click",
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
