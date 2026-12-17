"""Tests for `pycmore.language`."""

from __future__ import annotations

from pathlib import Path

import pytest

from pycmore import _xls
from pycmore.language import (
    ALARM_SCREEN,
    MESSAGE_SCREEN,
    LanguageKey,
    LanguageRow,
    format_language_rows,
    read_language_xls,
    write_language_xls,
)

from .language_candidates import candidates

FIXTURE = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "fixture_language.XLS"

DEFAULT_ON = ("On",) * 8
DEFAULT_OFF = ("Off",) * 8
LABEL = ("BUTTON/IND",) * 9


def _key(screen: str, name: str, prop: str) -> LanguageKey:
    return LanguageKey(screen, name, prop)


# Every row of the fixture, as the fixture README lists it. One entry per row, in file order.
EXPECTED: dict[LanguageKey, tuple[str, ...]] = {
    _key(ALARM_SCREEN, "1", "Text"): ("Pump fault", "Pumpenstörung", *[""] * 7),
    _key(ALARM_SCREEN, "2", "Text"): ("Speed out of range", "Drehzahl außerhalb", *[""] * 7),
    _key(ALARM_SCREEN, "3", "Text"): ("Timer done, no German text", *[""] * 8),
    _key(ALARM_SCREEN, "4", "Text"): (
        "Count inside window",
        "Zählerstand im Fenster",
        "Compteur dans la fenêtre",
        "Contador dentro de la ventana",
        "Conteggio nella finestra",
        "Teller binnen venster",
        "Contagem dentro da janela",
        "Räknare inom fönstret",
        "Licznik w oknie",
    ),
    _key(MESSAGE_SCREEN, "5", "Text"): (
        'Speed, "set": <!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal,'
        ' Justify=Leading Spaces, Use 1000 Separator=FALSE, Left Format="", Right Format="",'
        " Auto Check=FALSE, Total Digits=5, Fractional Digits=0)!> rpm",
        "Drehzahl größer als Soll",
        *[""] * 7,
    ),
    _key(MESSAGE_SCREEN, "8", "Text"): (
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
    _key(MESSAGE_SCREEN, "12", "Text"): (
        '<!<String> (Tag Name="Recipe Name", ByteSwap=False)!>Only Language 1 has text',
        *[""] * 8,
    ),
    _key("Screen 1", "PB_Pump", "OnText"): ("Pump On", *DEFAULT_ON),
    _key("Screen 1", "PB_Pump", "OffText"): ("Pump Off", *DEFAULT_OFF),
    _key("Screen 1", "PB_Pump", "LabelText"): LABEL,
    _key("Screen 1", "PB_Fan", "OnText"): ("Fan Run", *DEFAULT_ON),
    _key("Screen 1", "PB_Fan", "OffText"): ("Fan Stop", *DEFAULT_OFF),
    _key("Screen 1", "PB_Fan", "LabelText"): LABEL,
    _key("Screen 1", "Lamp_Run", "OnText"): ("Running", *DEFAULT_ON),
    _key("Screen 1", "Lamp_Run", "OffText"): ("Idle", *DEFAULT_OFF),
    _key("Screen 1", "Lamp_Run", "LabelText"): LABEL,
    _key("Screen 1", "NE_Speed", "LabelText"): ("NUM ENT/DISPLAY",) * 9,
}


def test_field_mapping() -> None:
    rows = read_language_xls(FIXTURE)

    assert list(rows) == list(EXPECTED)
    for key, texts in EXPECTED.items():
        assert rows[key] == LanguageRow(key, texts)
        assert rows[key].key == key


def test_kinds() -> None:
    rows = read_language_xls(FIXTURE)

    kinds = [row.kind for row in rows.values()]
    assert kinds == ["alarm"] * 4 + ["message"] * 3 + ["object"] * 10


def test_write_reproduces_fixture_rows() -> None:
    _, fixture_rows = _xls.read_xls(FIXTURE)
    rows = read_language_xls(FIXTURE)

    assert format_language_rows(rows) == fixture_rows


def test_write_reproduces_fixture_file(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    write_language_xls(out, read_language_xls(FIXTURE))

    assert _xls.read_xls(out) == _xls.read_xls(FIXTURE)


def test_key4_counts_rows_from_one() -> None:
    rows = list(read_language_xls(FIXTURE).values())

    key4 = [r[-1] for r in format_language_rows(reversed(rows))[2:]]

    assert key4[:3] == ["0000000001", "0000000002", "0000000003"]
    assert key4[-1] == "0000000017"


def test_write_then_read_gives_back_candidates(tmp_path: Path) -> None:
    for name, rows in candidates().items():
        out = tmp_path / f"{name}.xls"

        write_language_xls(out, rows)

        assert list(read_language_xls(out).values()) == rows, name


def test_candidates_have_edge_cases() -> None:
    every = [row for rows in candidates().values() for row in rows]
    texts = [t for row in every for t in row.texts]

    assert any(len(t) > 255 for t in texts)
    assert any("," in t and '"' in t for t in texts)
    assert any(ord(ch) > 0xFF for t in texts for ch in t)
    assert any(t == "" for t in texts)


def test_duplicate_key_is_rejected(tmp_path: Path) -> None:
    key = _key("Screen 1", "PB_Pump", "OnText")
    rows = [LanguageRow(key, ("a",) * 9), LanguageRow(key, ("b",) * 9)]

    with pytest.raises(ValueError, match="Two rows have the key"):
        write_language_xls(tmp_path / "dup.xls", rows)


def test_write_accepts_the_dict_that_read_returns(tmp_path: Path) -> None:
    out = tmp_path / "again.xls"

    write_language_xls(out, read_language_xls(FIXTURE))

    assert read_language_xls(out) == read_language_xls(FIXTURE)


def test_row_rejects_a_single_string() -> None:
    with pytest.raises(TypeError, match="nine strings"):
        LanguageRow(_key("S", "o", "OnText"), "abcdefghi")  # ty: ignore[invalid-argument-type]


def test_row_needs_nine_texts() -> None:
    with pytest.raises(ValueError, match="9"):
        LanguageRow(_key("S", "o", "OnText"), ("a",) * 8)


@pytest.mark.parametrize("bad", [("", "o", "p"), ("s", "", "p"), ("s", "o", "")])
def test_key_parts_may_not_be_empty(bad: tuple[str, str, str]) -> None:
    with pytest.raises(ValueError, match="empty"):
        LanguageKey(*bad)


def test_key_may_not_be_the_marker() -> None:
    with pytest.raises(ValueError, match="marker"):
        LanguageKey("_DO NOT MODIFY THIS ROW_", "1", "Text")


def test_numbered_screen_name_is_kept_as_written() -> None:
    key = _key("1:Main Panel", "PB_Pump", "OnText")

    assert key.screen == "1:Main Panel"


def test_read_rejects_other_header(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    _xls.write_xls(out, "Lang", [["Key1", "Key2"], ["a", "b"]])

    with pytest.raises(ValueError, match="header"):
        read_language_xls(out)


def test_read_rejects_a_number_cell(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    row = LanguageRow(_key("S", "o", "OnText"), ("a",) * 9)
    rows: list[list[_xls.Cell]] = [list(r) for r in format_language_rows([row])]
    rows[2][3] = 7
    _xls.write_xls(out, "Lang", rows)

    with pytest.raises(ValueError, match="Cell D3 of sheet 'Lang'.*holds 7, not text"):
        read_language_xls(out)


def test_read_rejects_other_sheet(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    _xls.write_xls(out, "EventMgr", format_language_rows([]))

    with pytest.raises(ValueError, match="sheet"):
        read_language_xls(out)


def test_read_rejects_missing_marker(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    rows = format_language_rows([LanguageRow(_key("S", "o", "OnText"), ("a",) * 9)])
    _xls.write_xls(out, "Lang", [rows[0], *rows[2:]])

    with pytest.raises(ValueError, match="DO NOT MODIFY"):
        read_language_xls(out)


def test_read_rejects_repeated_key(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    row = LanguageRow(_key("S", "o", "OnText"), ("a",) * 9)
    rows = format_language_rows([row])
    _xls.write_xls(out, "Lang", [*rows, rows[2]])

    with pytest.raises(ValueError, match="repeats the key"):
        read_language_xls(out)


def test_read_ignores_key4_and_order(tmp_path: Path) -> None:
    rows = format_language_rows(read_language_xls(FIXTURE))
    body = rows[2:][::-1]
    for row in body:
        row[-1] = ""
    out = tmp_path / "shuffled.xls"
    _xls.write_xls(out, "Lang", [*rows[:2], *body])

    assert read_language_xls(out) == read_language_xls(FIXTURE)
