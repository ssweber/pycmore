"""Tests for the limits that the writers check.

Each limit has a case at the limit, which is written, and a case one past it, which is
refused with nothing written. The limits come from the round trips in
`tests/fixtures/cmore/v9.03/roundtrip/` (`*_limits`).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from pycmore import (
    ALARM_SCREEN,
    MESSAGE_SCREEN,
    LanguageKey,
    LanguageRow,
    Message,
    Tag,
    format_language_xls,
    format_messages_xls,
    format_tags_csv,
    write_language_xls,
    write_messages_xls,
    write_tags_csv,
)


def _ascii(count: int) -> Tag:
    return Tag("Text", "Ascii_String", data_count=count)


TAG_CASES = [
    pytest.param(Tag("a" * 128, "Signed_int_16"), Tag("b" * 129, "Signed_int_16"), id="name"),
    pytest.param(_ascii(2), _ascii(0), id="ascii-min"),
    pytest.param(_ascii(2), _ascii(1), id="ascii-one"),
    pytest.param(_ascii(128), _ascii(3), id="ascii-odd"),
    pytest.param(_ascii(128), _ascii(129), id="ascii-max"),
    pytest.param(
        Tag("T", "Discrete", "C1", "DEV001", 113), Tag("T", "Discrete", "C1"), id="no-device"
    ),
    pytest.param(Tag("T", "Discrete"), Tag("T", "Discrete", "C1", "DEV001"), id="protocol-0"),
    pytest.param(
        Tag("T", "Discrete"),
        Tag("T", "Discrete", "C1", protocol_id=113),
        id="internal-with-protocol",
    ),
]


def _message(number: int, text: str = "x", column: int = 1) -> Message:
    texts = [""] * 9
    texts[column - 1] = text
    return Message(number, texts=texts)


MESSAGE_CASES = [
    pytest.param(_message(999), _message(1000), id="number"),
    pytest.param(_message(5, "a" * 200), _message(5, "a" * 201), id="String1"),
    pytest.param(_message(5, "a" * 200, 2), _message(5, "a" * 201, 2), id="String2"),
    pytest.param(_message(5, "a" * 200, 9), _message(5, "a" * 201, 9), id="String9"),
    pytest.param(Message(5, text_size=1), Message(5, text_size=0), id="size-min"),
    pytest.param(Message(5, text_size=500), Message(5, text_size=501), id="size-max"),
    pytest.param(Message(5, sound_repeat=0), Message(5, sound_repeat=-1), id="repeat-min"),
    pytest.param(Message(5, sound_repeat=10), Message(5, sound_repeat=11), id="repeat-max"),
]


def _row(screen: str, name: str, prop: str, length: int) -> LanguageRow:
    return LanguageRow(LanguageKey(screen, name, prop), ["a" * length])


LANGUAGE_CASES = [
    pytest.param(
        _row("Screen 1", "PB", prop, limit), _row("Screen 1", "PB", prop, limit + 1), id=prop
    )
    for prop, limit in (("OffText", 500), ("LabelText", 40))
] + [
    pytest.param(_row(MESSAGE_SCREEN, "5", "Text", 200), _row(MESSAGE_SCREEN, "5", "Text", 201)),
    pytest.param(_row(ALARM_SCREEN, "1", "Text", 64), _row(ALARM_SCREEN, "1", "Text", 65)),
]


def _check(record, past, fmt: Callable, write: Callable, tmp_path: Path) -> None:
    fmt([record])
    assert write(tmp_path / "at", [record]) == 1

    out = tmp_path / "past"
    with pytest.raises(ValueError, match="check_limits=False"):
        fmt([past])
    with pytest.raises(ValueError, match="check_limits=False"):
        write(out, [past])
    assert not out.exists()

    fmt([past], check_limits=False)
    assert write(out, [past], check_limits=False) == 1


@pytest.mark.parametrize(("at", "past"), TAG_CASES)
def test_tag_limits(at: Tag, past: Tag, tmp_path: Path) -> None:
    _check(at, past, format_tags_csv, write_tags_csv, tmp_path)


@pytest.mark.parametrize(("at", "past"), MESSAGE_CASES)
def test_message_limits(at: Message, past: Message, tmp_path: Path) -> None:
    _check(at, past, format_messages_xls, write_messages_xls, tmp_path)


@pytest.mark.parametrize(("at", "past"), LANGUAGE_CASES)
def test_language_limits(at: LanguageRow, past: LanguageRow, tmp_path: Path) -> None:
    _check(at, past, format_language_xls, write_language_xls, tmp_path)


def test_errors_name_the_record_field_size_and_limit() -> None:
    with pytest.raises(ValueError, match=r"Tag 'bbb+': tag_name has 129 characters\. .* 128\."):
        format_tags_csv([Tag("b" * 129, "Signed_int_16")])
    with pytest.raises(ValueError, match=r"Tag 'Text': data_count is 3\."):
        format_tags_csv([_ascii(3)])
    with pytest.raises(ValueError, match=r"Tag 'T' has the address 'C1' but no device_name"):
        format_tags_csv([Tag("T", "Discrete", "C1")])
    with pytest.raises(ValueError, match=r"Message 7: String2 has 201 characters\. .* 200\."):
        format_messages_xls([_message(7, "a" * 201, 2)])
    with pytest.raises(ValueError, match=r"Message 1000: number is 1000\. .* above 999\."):
        format_messages_xls([_message(1000)])
    with pytest.raises(
        ValueError, match=r"Screen 1 / PB / LabelText: Language1 has 41 characters\. .* 40\."
    ):
        format_language_xls([_row("Screen 1", "PB", "LabelText", 41)])


def test_unmeasured_values_are_not_checked() -> None:
    # No run measured these, so the writers accept them.
    format_tags_csv([Tag("Count", "Signed_int_16", data_count=3)])
    format_language_xls([LanguageRow(LanguageKey("Screen 1", "PB", "OnText"), ["a", "b" * 501])])
    format_language_xls([_row("Screen 1", "PB", "Other", 1000)])


def test_ontext_is_not_checked(tmp_path: Path) -> None:
    # No run showed C-more refuse an OnText.
    assert write_language_xls(tmp_path / "on.xls", [_row("Screen 1", "PB", "OnText", 501)]) == 1


def test_embedded_values_are_not_counted() -> None:
    # The 225-character message text with markup that C-more wrote in fixture_language.XLS.
    text = (
        'Speed, "set": <!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal, '
        'Justify=Leading Spaces, Use 1000 Separator=FALSE, Left Format="", Right Format="", '
        "Auto Check=FALSE, Total Digits=5, Fractional Digits=0)!> rpm"
    )
    assert len(text) == 225
    format_messages_xls([_message(5, text)])
    format_language_xls([LanguageRow(LanguageKey(MESSAGE_SCREEN, "5", "Text"), [text])])

    past = "<!<x!>" + "a" * 201
    with pytest.raises(ValueError, match="201 characters outside its embedded values"):
        format_messages_xls([_message(5, past)])
    with pytest.raises(ValueError, match="201 characters outside its embedded values"):
        format_language_xls([LanguageRow(LanguageKey(MESSAGE_SCREEN, "5", "Text"), [past])])


def test_unclosed_markup_is_counted() -> None:
    text = "a" * 297 + "<!<"
    with pytest.raises(ValueError, match="300 characters"):
        format_messages_xls([_message(5, text)])
    with pytest.raises(ValueError, match="300 characters"):
        format_language_xls([LanguageRow(LanguageKey(MESSAGE_SCREEN, "5", "Text"), [text])])


def test_tag_name_with_markup_is_checked() -> None:
    with pytest.raises(ValueError, match="tag_name has 203 characters"):
        format_tags_csv([Tag("<!<" + "a" * 200, "Signed_int_16")])
    with pytest.raises(ValueError, match="tag_name has 135 characters"):
        format_tags_csv([Tag("<!<x!>" + "a" * 129, "Signed_int_16")])
