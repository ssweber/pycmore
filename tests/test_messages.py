"""Tests for `pycmore.messages`."""

from __future__ import annotations

from pathlib import Path

import pytest

from pycmore import Color, _xls
from pycmore.messages import (
    MAX_MESSAGES_PER_OBJECT,
    Message,
    format_messages_rows,
    read_messages_xls,
    write_messages_xls,
)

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
    assert read_messages_xls(FIXTURE) == EXPECTED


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
    write_messages_xls(out, EXPECTED)
    assert _xls.read_xls(out) == _xls.read_xls(FIXTURE)


def test_write_reproduces_the_cell_types_cmore_wrote() -> None:
    _, expected = _xls.read_xls(FIXTURE)
    rows = format_messages_rows(EXPECTED)
    assert rows == expected
    for ours, theirs in zip(rows, expected, strict=True):
        assert [type(v) for v in ours] == [type(v) for v in theirs]


@pytest.mark.parametrize("build", [build_candidate_messages, build_max_messages])
def test_candidate_round_trip(build, tmp_path: Path) -> None:  # noqa: ANN001
    messages = build()
    out = tmp_path / "candidate.xls"
    write_messages_xls(out, messages)
    assert read_messages_xls(out) == messages


def test_candidate_holds_cases_that_no_fixture_holds() -> None:
    messages = build_candidate_messages()
    fixture_numbers = {m.number for m in EXPECTED}
    assert not fixture_numbers & {m.number for m in messages}
    texts = [t for m in messages for t in m.texts]
    assert any(len(t) == 256 for t in texts)
    assert any("温" in t for t in texts)
    assert any('"' in t and "," in t for t in texts)
    assert any(t.startswith("<!<Numeric>") for t in texts)
    assert any(t.endswith("!>") for t in texts)
    assert any(m.text_color.alpha == 0 for m in messages)
    assert {m.sound_repeat for m in messages} >= {0, 1, 5}


def test_max_candidate_has_the_most_messages_one_object_shows() -> None:
    messages = build_max_messages()
    assert len(messages) == MAX_MESSAGES_PER_OBJECT == 255
    assert len({m.number for m in messages}) == 255


def test_no_messages_round_trip(tmp_path: Path) -> None:
    out = tmp_path / "none.xls"
    write_messages_xls(out, [])
    assert read_messages_xls(out) == []


def test_rows_have_framing() -> None:
    rows = format_messages_rows([Message(number=1)])
    assert rows[0][0] == "MsgID"
    assert len(rows[0]) == 19
    assert rows[1][10] == "_DO NOT MODIFY THIS ROW_".ljust(256, "*")
    assert rows[1][11:] == ["*" * 256] * 8
    assert len(rows) == 3


def test_writer_rejects_a_duplicate_number(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="number 5"):
        write_messages_xls(tmp_path / "x.xls", [Message(number=5), Message(number=5)])


def test_reader_rejects_a_non_message_sheet(tmp_path: Path) -> None:
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Other", [["a"]])
    with pytest.raises(ValueError, match="sheet 'Other'"):
        read_messages_xls(out)


def test_reader_rejects_a_text_cell_in_a_number_column(tmp_path: Path) -> None:
    rows = format_messages_rows([Message(number=1)])
    rows[2][5] = "12"
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Message", rows)
    with pytest.raises(ValueError, match=r"row 3, column TextSize holds '12'"):
        read_messages_xls(out)


def test_reader_rejects_a_number_cell_in_a_boolean_column(tmp_path: Path) -> None:
    rows = format_messages_rows([Message(number=1)])
    rows[2][2] = 1
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Message", rows)
    with pytest.raises(ValueError, match="TextForeBlink"):
        read_messages_xls(out)


def test_reader_rejects_a_missing_marker_row(tmp_path: Path) -> None:
    rows = format_messages_rows([Message(number=1)])
    del rows[1]
    out = tmp_path / "x.xls"
    _xls.write_xls(out, "Message", rows)
    with pytest.raises(ValueError, match="DO NOT MODIFY"):
        read_messages_xls(out)


def test_message_needs_nine_texts() -> None:
    with pytest.raises(ValueError, match="9"):
        Message(number=1, texts=("a", "b"))


def test_message_rejects_a_bool_number() -> None:
    with pytest.raises(TypeError):
        Message(number=True)  # type: ignore[arg-type]


def test_message_is_frozen() -> None:
    with pytest.raises(AttributeError):
        EXPECTED[0].number = 1  # ty: ignore[invalid-assignment]
