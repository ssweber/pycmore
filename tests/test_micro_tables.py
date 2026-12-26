"""Test the files that C-more Micro 4.51 exports: tags, messages and alarm texts.

EA1-PGM 4.51 wrote the files in `tests/fixtures/cmore-micro/v4.51/tables` from the project of
`tests/micro_tables.py`. In each file, no two columns have the same values in all rows, except ArrayStart and
ArrayEnd. They are 0 in every row.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pycmore._xls import Cell, read_xls
from pycmore.messages import _HEADER, read_messages_xls
from pycmore.tags import TAG_COLUMNS, device_name, format_tags_csv, protocol_id, read_tags_csv

from .micro_tables import ALARM_TYPES, ALARMS, MESSAGE_TYPES, MESSAGES, QUOTED_TAGS, TAGS

TABLES = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "tables"
CMORE_TAGS = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "fixture_tags.XLS"


def test_read_tags_csv_puts_each_value_of_a_micro_export_in_its_field() -> None:
    assert list(read_tags_csv(TABLES / "tags.CSV").values()) == TAGS


def test_read_tags_csv_reads_a_name_with_quotes_from_a_micro_export() -> None:
    assert b'"Bit "Q""' in (TABLES / "tags_quotes.CSV").read_bytes()
    assert list(read_tags_csv(TABLES / "tags_quotes.CSV").values()) == QUOTED_TAGS


@pytest.mark.parametrize(
    "name", ['"', '""', '2" VALVE', 'A","B', '"A"', 'A, "B", C', "A,1,True,,0,0"]
)
def test_read_tags_csv_keeps_every_quote_and_comma_of_a_micro_name(
    tmp_path: Path, name: str
) -> None:
    # No run exported these names. The rows follow those of `tags_quotes.CSV`.
    path = tmp_path / "tags.csv"
    rows = [
        ",".join(TAG_COLUMNS),
        f'0,<INTERNAL>,"{name}",Discrete,1,True,,0,0',
        '0,<INTERNAL>,"B",Discrete,1,False,,0,0',
    ]
    path.write_bytes("".join(f"{row}\r\n" for row in rows).encode("cp1252"))
    assert list(read_tags_csv(path)) == [name, "B"]


def test_the_tag_csv_of_c_more_micro_has_other_quotes_and_flags() -> None:
    # docs/formats/tags.md describes this row. `format_tags_csv` writes that of C-more 9.03.
    lines = (TABLES / "tags.CSV").read_bytes().decode("cp1252").split("\r\n")
    assert lines[0] == ",".join(TAG_COLUMNS)
    assert lines[2] == '0,<INTERNAL>,"INT BIT",Discrete,1,True,,0,0'
    written = format_tags_csv(TAGS).split("\r\n")
    assert written[2] == '0,"<INTERNAL>","INT BIT","Discrete",1,1,"",0,0'


def test_the_tag_xls_of_c_more_micro_has_the_sheet_and_columns_of_c_more() -> None:
    sheet, rows = read_xls(TABLES / "tags.XLS")
    cmore_sheet, cmore_rows = read_xls(CMORE_TAGS)
    assert (sheet, rows[0]) == (cmore_sheet, cmore_rows[0])
    assert [type(cell) for cell in rows[1]] == [type(cell) for cell in cmore_rows[1]]
    expected: list[list[Cell]] = [
        [protocol_id(t), device_name(t), t.tag_name, str(t.data_type), t.data_count]
        + [t.retentive, t.address, t.array_start, t.array_end]
        for t in TAGS
    ]
    assert rows[1:] == expected


def test_no_two_columns_of_a_fixture_are_the_same() -> None:
    # A test cannot see that two such columns are swapped. ArrayStart and ArrayEnd are both 0.
    for name, same in (("tags", 1), ("messages", 0), ("alarms", 0)):
        columns = list(zip(*read_xls(TABLES / f"{name}.XLS")[1][1:], strict=True))
        assert len(columns) - len(set(columns)) == same, name


@pytest.mark.parametrize(
    "rows",
    [
        # The closing quote of the first name is missing.
        '0,<INTERNAL>,"A,Discrete,1,True,,0,0\r\n0,<INTERNAL>,"B",Discrete,1,False,,0,0\r\n',
        '0,<INTERNAL>,"A,Discrete,1,True,,0,0\r\n',
        '113,DEV "1","Bit "Q"",Discrete,1,False,X001,0,0\r\n',
        '113,"DEV001","Bit "Q"",Discrete,1,False,X001,0,0\r\n',
        '113,DEV001,"Bit "Q"",Discrete,1,False,"X001",0,0\r\n',
        '-1,DEV001,"Bit "Q"",Discrete,1,False,X001,0,0\r\n',
        "0,<INTERNAL>,A,Discrete,1,True,,0,0\r\n",
        '0,<INTERNAL>,"A",Discrete,1,TRUE,,0,0\r\n',
    ],
)
def test_read_tags_csv_refuses_a_damaged_micro_row(tmp_path: Path, rows: str) -> None:
    path = tmp_path / "tags.csv"
    path.write_bytes((",".join(TAG_COLUMNS) + "\r\n" + rows).encode("cp1252"))
    with pytest.raises(ValueError, match=r"tags\.csv line \d"):
        read_tags_csv(path)


@pytest.mark.parametrize("end", ["\r", "\n", "\r\n"])
def test_read_tags_csv_reads_micro_rows_with_each_line_end(tmp_path: Path, end: str) -> None:
    path = tmp_path / "tags.csv"
    text = (TABLES / "tags_quotes.CSV").read_bytes().decode("cp1252").replace("\r\n", end)
    path.write_bytes(text.encode("cp1252"))
    assert list(read_tags_csv(path).values()) == QUOTED_TAGS


def test_the_messages_of_c_more_micro_have_the_columns_of_c_more_and_no_marker_row() -> None:
    sheet, rows = read_xls(TABLES / "messages.XLS")
    assert (sheet, rows[0]) == ("Message", _HEADER)
    kept = [n for n, name in enumerate(MESSAGE_TYPES) if name not in ("TextFontID", "LogWriteTo")]
    expected = [["" if row[n] is None else row[n] for n in kept] for row in MESSAGES]
    assert rows[1:] == expected


def test_read_messages_xls_refuses_a_micro_export_and_names_c_more_micro() -> None:
    # Its colors are numbers of a palette. pycmore would read them as almost black.
    with pytest.raises(ValueError, match="If C-more Micro exported this file"):
        read_messages_xls(TABLES / "messages.XLS")


def test_the_alarm_texts_of_c_more_micro_are_in_a_sheet_of_their_own() -> None:
    sheet, rows = read_xls(TABLES / "alarms.XLS")
    columns = [
        name.replace("Text", "Language", 1) if name[-1].isdigit() else name for name in ALARM_TYPES
    ]
    columns.remove("ActionID")
    assert (sheet, rows[0]) == ("AlarmLang", columns)
    assert rows[1:] == [[row[0], *row[2:]] for row in ALARMS]
