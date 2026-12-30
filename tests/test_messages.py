"""Tests for `pycmore.messages`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pycmore import (
    AlarmAction,
    Color,
    Event,
    LanguageKey,
    LanguageRow,
    MessageBoxAction,
    TagTrigger,
    _xls,
    format_events_all_xls,
    format_events_xls,
    format_language_xls,
)
from pycmore.messages import (
    Message,
    _rows,
    format_messages_xls,
    read_messages_xls,
    write_messages_xls,
)

from . import ea9_tables
from .message_candidates import build_candidate_messages, build_max_messages

FIXTURE = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "fixture_messages.XLS"

# The messages of the fixture, as the fixture README lists them.
EXPECTED = [
    Message(
        number=5,
        texts=(
            'Speed, "set": <!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal,'
            ' Justify=Leading Spaces, Use 1000 Separator=FALSE, Left Format="", Right Format="",'
            " Auto Check=FALSE, Total Digits=5, Fractional Digits=0)!> rpm",
            "Drehzahl größer als Soll",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ),
        text_color=Color(255, 0, 0),
        text_blink=True,
        back_color=Color(255, 255, 0),
        back_blink=False,
        text_size=12,
        log=True,
        sound=False,
        sound_file="",
        sound_repeat=1,
    ),
    Message(
        number=8,
        texts=(
            "Tank level low, check valve",
            'Füllstand niedrig, "Ventil" prüfen',
            "Niveau bas, vérifier la vanne",
            "Nivel bajo, revise la válvula",
            "Livello basso, controllare valvola",
            "Laag niveau, klep controleren",
            "Nível baixo, verifique a válvula",
            "Låg nivå, kontrollera ventilen",
            "Niski poziom, sprawdź zawór",
        ),
        text_color=Color(0, 127, 255),
        text_blink=False,
        back_color=Color(0, 255, 0),
        back_blink=True,
        text_size=16,
        log=False,
        sound=True,
        sound_file="1-SpeakerTest.wav<1>",
        sound_repeat=3,
    ),
    Message(
        number=12,
        texts=(
            '<!<String> (Tag Name="Recipe Name", ByteSwap=False)!>Only Language 1 has text',
            "",
            "",
            "",
            "",
            "",
            "",
            "",
            "",
        ),
        text_color=Color(0, 0, 0),
        text_blink=False,
        back_color=Color.from_cmore(-3750970),
        back_blink=False,
        text_size=20,
        log=True,
        sound=True,
        sound_file="",
        sound_repeat=0,
    ),
]


def test_field_mapping() -> None:
    messages = read_messages_xls(FIXTURE)
    assert list(messages.values()) == EXPECTED
    assert list(messages) == [5, 8, 12]


def test_fixture_colors_are_the_signed_ints_in_the_file() -> None:
    _, rows = _xls.read_xls(FIXTURE)
    assert [(r[1], r[3]) for r in rows[2:]] == [
        (-65536, -256),
        (-16744449, -16711936),
        (-16777216, -3750970),
    ]
    assert [(m.text_color.to_cmore(), m.back_color.to_cmore()) for m in EXPECTED] == [
        (-65536, -256),
        (-16744449, -16711936),
        (-16777216, -3750970),
    ]


def test_write_reproduces_the_rows_cmore_wrote(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"
    assert write_messages_xls(str(out), EXPECTED) == 3
    assert _xls.read_xls(out) == _xls.read_xls(FIXTURE)
    assert format_messages_xls(read_messages_xls(FIXTURE)) == out.read_bytes()


def test_write_reproduces_the_cell_types_cmore_wrote() -> None:
    _, expected = _xls.read_xls(FIXTURE)
    rows = _rows(EXPECTED)
    assert rows == expected
    for ours, theirs in zip(rows, expected, strict=True):
        assert [type(v) for v in ours] == [type(v) for v in theirs]


@pytest.mark.parametrize("build", [build_candidate_messages, build_max_messages])
def test_candidate_round_trip(build, tmp_path: Path) -> None:  # noqa: ANN001
    messages = build()
    out = tmp_path / "candidate.xls"
    write_messages_xls(out, messages)
    assert list(read_messages_xls(out).values()) == messages


def test_candidate_holds_cases_that_no_fixture_holds() -> None:
    messages = build_candidate_messages()
    fixture_numbers = {m.number for m in EXPECTED}
    assert not fixture_numbers & {m.number for m in messages}
    texts = [t for m in messages for t in m.texts]
    assert any(len(t) == 200 for t in texts)  # C-more's limit
    assert any("温" in t for t in texts)
    assert any('"' in t and "," in t for t in texts)
    assert any(t.startswith("<!<Numeric>") for t in texts)
    assert any(t.endswith("!>") for t in texts)
    assert any(m.text_color.alpha == 0 for m in messages)
    assert {m.sound_repeat for m in messages} >= {0, 1, 5}


def test_max_candidate_has_the_most_messages_one_object_shows() -> None:
    messages = build_max_messages()
    assert len(messages) == 255
    assert len({m.number for m in messages}) == 255


def test_no_messages_round_trip(tmp_path: Path) -> None:
    out = tmp_path / "none.xls"
    assert write_messages_xls(out, []) == 0
    assert read_messages_xls(out) == {}


def test_rows_have_framing() -> None:
    rows = _rows([Message(number=1)])
    assert rows[0][0] == "MsgID"
    assert len(rows[0]) == 19
    assert rows[1][10] == "_DO NOT MODIFY THIS ROW_".ljust(256, "*")
    assert rows[1][11:] == ["*" * 256] * 8
    assert len(rows) == 3


def test_writer_rejects_a_duplicate_number(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="number 5"):
        write_messages_xls(tmp_path / "x.xls", [Message(number=5), Message(number=5)])
    assert not (tmp_path / "x.xls").exists()
    with pytest.raises(ValueError, match="holds Message 5 under the key 6"):
        format_messages_xls({5: Message(number=5), 6: Message(number=5)})


def test_writer_accepts_the_dict_that_read_returns(tmp_path: Path) -> None:
    out = tmp_path / "x.xls"
    assert write_messages_xls(out, read_messages_xls(FIXTURE)) == 3
    assert _xls.read_xls(out) == _xls.read_xls(FIXTURE)


def test_writer_rejects_an_item_that_is_not_a_message() -> None:
    with pytest.raises(TypeError, match="Expected a Message"):
        format_messages_xls([5])  # ty: ignore[invalid-argument-type]


def test_reader_rejects_a_repeated_number(tmp_path: Path) -> None:
    rows = _rows([Message(number=1)])
    rows.append(list(rows[2]))
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Message", rows)
    with pytest.raises(ValueError, match=r"x\.xls row 4 repeats the MsgID 1"):
        read_messages_xls(out)


def test_reader_rejects_a_non_message_sheet(tmp_path: Path) -> None:
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Other", [["a"]])
    with pytest.raises(ValueError, match="sheet 'Other'"):
        read_messages_xls(out)


def test_reader_rejects_a_text_cell_in_a_number_column(tmp_path: Path) -> None:
    rows = _rows([Message(number=1)])
    rows[2][5] = "12"
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Message", rows)
    with pytest.raises(ValueError, match=r"x\.xls row 3: column TextSize holds '12'"):
        read_messages_xls(out)


def test_reader_rejects_a_number_cell_in_a_boolean_column(tmp_path: Path) -> None:
    rows = _rows([Message(number=1)])
    rows[2][2] = 1
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Message", rows)
    with pytest.raises(ValueError, match="TextForeBlink"):
        read_messages_xls(out)


def test_reader_rejects_a_missing_marker_row(tmp_path: Path) -> None:
    rows = _rows([Message(number=1)])
    del rows[1]
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Message", rows)
    with pytest.raises(ValueError, match="DO NOT MODIFY"):
        read_messages_xls(out)


def test_message_pads_short_texts() -> None:
    message = Message(number=1, texts=["a", "b"])
    assert message.texts == ("a", "b") + ("",) * 7
    assert message == Message(number=1, texts=("a", "b", "", "", "", "", "", "", ""))


def test_message_rejects_ten_texts() -> None:
    with pytest.raises(ValueError, match="Message 1 has 10 texts"):
        Message(number=1, texts=("a",) * 10)


@pytest.mark.parametrize("number", [0, -1])
def test_message_refuses_a_number_below_one(number: int) -> None:
    with pytest.raises(ValueError, match=f"Message {number}: C-more numbers messages from 1"):
        Message(number=number)


def test_a_file_with_the_message_0_names_its_row(tmp_path: Path) -> None:
    rows = _rows([Message(1), Message(2)])
    rows[3][0] = 0
    path = tmp_path / "zero.xls"
    _xls.write_xls(path, "Message", rows)
    with pytest.raises(
        ValueError, match="zero.xls row 4: Message 0: C-more numbers messages from 1"
    ):
        read_messages_xls(path)


def test_message_rejects_a_bool_number() -> None:
    with pytest.raises(TypeError):
        Message(number=True)  # type: ignore[arg-type]


def test_message_is_frozen() -> None:
    with pytest.raises(AttributeError):
        EXPECTED[0].number = 1  # ty: ignore[invalid-assignment]


def test_reader_returns_the_palette_colors_of_a_file_from_the_ea9_editor() -> None:
    path = FIXTURE.parents[2] / "cmore-ea9" / "v6.80" / "messages.XLS"
    assert _xls.read_xls(path)[1][2][:5] == [5, 24, False, 12, True]
    assert read_messages_xls(path) == {5: ea9_tables.MESSAGE_READ}


def test_writer_refuses_messages_that_the_reader_would_take_for_ea9(tmp_path: Path) -> None:
    hidden = Message(1, text_color=Color.from_cmore(24), back_color=Color.from_cmore(0))
    out = tmp_path / "messages.xls"
    with pytest.raises(ValueError, match="colors of the EA9 palette"):
        write_messages_xls(out, [hidden])
    # One other color is enough to tell that the numbers are ARGB.
    write_messages_xls(out, [hidden, Message(2)])
    assert read_messages_xls(out)[1] == hidden
    write_messages_xls(out, [hidden], check_limits=False)
    assert read_messages_xls(out)[1].text_color == ea9_tables.YELLOW


@pytest.mark.parametrize("bad", ["\0", "\x0c", "\x7f", "\ud800"])
@pytest.mark.parametrize(
    ("write", "record", "words"),
    [
        (format_messages_xls, lambda text: Message(3, ("", text)), "Message 3: String2"),
        (
            format_events_xls,
            lambda text: Event(4, "E", TagTrigger("T"), [AlarmAction(("a", text))]),
            "Event 4: Text2",
        ),
        (format_events_xls, lambda text: Event(4, text, TagTrigger("T")), "Event 4: EventName"),
        (format_events_xls, lambda text: Event(4, "E", TagTrigger(text)), "Event 4: TagName"),
        (format_events_all_xls, lambda text: Event(4, text, TagTrigger("T")), "Event 4: EventName"),
        (
            format_events_all_xls,
            lambda text: Event(
                4, "E", TagTrigger("T"), [AlarmAction(), MessageBoxAction(texts=(text,))]
            ),
            "Event 4: Text1",
        ),
        (
            format_language_xls,
            lambda text: LanguageRow(LanguageKey("<Message>", "3", "String"), (text,)),
            ": Language1",
        ),
    ],
)
def test_each_writer_of_texts_refuses_a_control_character(
    write: Any, record: Any, words: str, bad: str
) -> None:
    for check_limits in (True, False):
        with pytest.raises(ValueError, match="is not valid. It has ") as error:
            write([record(f"a{bad}")], check_limits=check_limits)
        assert words in str(error.value)
    assert write([record("a\tb\nc")])
