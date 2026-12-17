"""Tests for the `.xls` writer and reader in `pycmore._xls`."""

from __future__ import annotations

import io
import struct
from pathlib import Path

import pytest
import xlrd

from pycmore import _xls

FIXTURE = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "EvtMgr_simple.XLS"

HEADER = [
    "EventNo", "EventName", "TagName", "TagDataType", "AlarmState", "LimitMin", "LimitMax",
    "Week", "StartTime", "EndTime", "AllDayEvent", "EveryHour", "EveryMin", "Valid",
    "Text1", "Text2", "Text3", "Text4", "Text5", "Text6", "Text7", "Text8", "Text9",
    "Log", "Confirmation", "AlarmSave", "AlarmDisplay", "AlarmTextColor", "AlarmBackColor",
    "AlarmTextBlink", "AlarmBackBlink",
]  # fmt: skip


def _defined_names(path: Path) -> list[tuple[str, int, str]]:
    book = xlrd.open_workbook(str(path), logfile=io.StringIO())
    return [(n.name, n.scope, n.result.text) for n in book.name_obj_list]


def test_read_cmore_export() -> None:
    sheet, rows = _xls.read_xls(FIXTURE)

    assert sheet == "EventMgr"
    assert len(rows) == 10
    assert all(len(row) == 31 for row in rows)
    assert rows[0] == HEADER
    assert rows[1][0] == "_DO NOT MODIFY THIS ROW_"
    stars = {HEADER[c] for c, value in enumerate(rows[1]) if value == "*" * 256}
    assert stars == set(HEADER[14:])
    assert rows[2][:5] == ["1", "First Alarm Events", "C1", "D", "ON"]
    assert rows[2][14] == "alarm #1 occured at <!<12H:MM:SS>!> on <!<dd-mmm-yy>!>"
    assert rows[2][27:29] == ["-16777216", "-527616"]
    assert rows[5][:3] == ["4", "Fourth", "C4"]
    assert rows[6:9] == [[""] * 31] * 3
    assert rows[9] == ["End Of Record (DO NOT MODIFY THIS ROW)"] + [""] * 30


def test_write_reproduces_cmore_export_rows(tmp_path: Path) -> None:
    sheet, rows = _xls.read_xls(FIXTURE)
    out = tmp_path / "out.xls"

    _xls.write_xls(out, sheet, rows)

    assert _xls.read_xls(out) == (sheet, rows)


def test_write_adds_the_defined_name_that_cmore_writes(tmp_path: Path) -> None:
    sheet, rows = _xls.read_xls(FIXTURE)
    out = tmp_path / "out.xls"

    _xls.write_xls(out, sheet, rows)

    expected = [("EventMgr", -1, "EventMgr!$A$1:$AE$10")]
    assert _defined_names(FIXTURE) == expected
    assert _defined_names(out) == expected


def test_trailing_empty_rows_and_columns_read_back(tmp_path: Path) -> None:
    rows = [["a", "", ""], ["", "", ""], ["", "", ""]]
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "S", rows)

    assert _xls.read_xls(out) == ("S", rows)
    assert _defined_names(out) == [("S", -1, "S!$A$1:$C$3")]


def test_ragged_rows_read_back_padded(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "S", [["a"], ["b", "c", "d"], []])

    assert _xls.read_xls(out) == ("S", [["a", "", ""], ["b", "c", "d"], ["", "", ""]])


def test_long_and_non_latin_strings_span_continue_records(tmp_path: Path) -> None:
    # About 60 KB of shared strings, so the SST spills into CONTINUE records. Strings of odd
    # and even lengths, with and without characters above U+00FF, land on record boundaries
    # in both encodings.
    rows = [
        [f"{r:04d}" + "x" * (300 + r), f"{r} Grüße Ω" + "λ" * (200 + r), "*" * 256, ""]
        for r in range(60)
    ]
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "Long", rows)

    assert _xls.read_xls(out) == ("Long", rows)


def test_characters_beyond_u_ffff_span_continue_records(tmp_path: Path) -> None:
    # Each string is 6000 UTF-16 code units or more. The odd prefixes move the record
    # boundaries so that some of them fall inside a surrogate pair.
    rows = [["a" * k + "\U0001f600" * 3000] for k in range(1, 5)]
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "Emoji", rows)

    assert _xls.read_xls(out) == ("Emoji", rows)


def test_a_character_beyond_u_ffff_counts_twice_toward_the_limit(tmp_path: Path) -> None:
    rows = [["\U0001f600" * (_xls.MAX_CELL_CHARS // 2 + 1)]]
    with pytest.raises(ValueError, match="32768 characters"):
        _xls.write_xls(tmp_path / "out.xls", "S", rows)


def test_many_rows_use_several_fat_sectors(tmp_path: Path) -> None:
    rows = [[f"r{r}c{c}" for c in range(31)] for r in range(3000)]
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "Big", rows)

    (fat_sectors,) = struct.unpack_from("<I", out.read_bytes(), 0x2C)
    assert fat_sectors > 1
    assert _xls.read_xls(out) == ("Big", rows)


def test_widest_sheet_and_longest_cell(tmp_path: Path) -> None:
    rows = [[str(c) for c in range(_xls.MAX_COLS)], ["y" * _xls.MAX_CELL_CHARS]]
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "Wide", rows)

    sheet, back = _xls.read_xls(out)
    assert back[0] == rows[0]
    assert back[1][0] == rows[1][0]


def test_small_workbook_is_padded_past_the_mini_stream_cutoff(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "S", [["a"]])

    data = out.read_bytes()
    assert data[:8] == bytes.fromhex("D0CF11E0A1B11AE1")
    # Header, 4096-byte Workbook stream, one directory sector, one FAT sector.
    assert len(data) == 512 + 4096 + 512 + 512
    assert _xls.read_xls(out) == ("S", [["a"]])


@pytest.mark.parametrize(
    ("sheet", "rows", "error", "message"),
    [
        ("", [["a"]], ValueError, "Sheet name"),
        ("x" * 32, [["a"]], ValueError, "Sheet name"),
        ("A/B", [["a"]], ValueError, "Sheet name"),
        ("Event Mgr", [["a"]], ValueError, "Sheet name"),
        ("S\U0001f600", [["a"]], ValueError, "Sheet name"),
        ("1st", [["a"]], ValueError, "Sheet name"),
        ("A1", [["a"]], ValueError, "Sheet name"),
        ("XFD65536", [["a"]], ValueError, "Sheet name"),
        ("R1C1", [["a"]], ValueError, "Sheet name"),
        ("S", [], ValueError, "at least one cell"),
        ("S", [[], []], ValueError, "at least one cell"),
        ("S", [[""], ["", ""]], ValueError, "at least one cell"),
        ("S", [[""] * (_xls.MAX_COLS + 1)], ValueError, "Row 1 has 257 cells"),
        ("S", [["a", 1]], TypeError, "Row 1, column 2"),
        ("S", [["y" * (_xls.MAX_CELL_CHARS + 1)]], ValueError, "32768 characters"),
    ],
)
def test_write_rejects(
    tmp_path: Path, sheet: str, rows: list[list[str]], error: type[Exception], message: str
) -> None:
    with pytest.raises(error, match=message):
        _xls.write_xls(tmp_path / "out.xls", sheet, rows)


def test_write_rejects_too_many_rows(tmp_path: Path) -> None:
    rows = [["a"]] * (_xls.MAX_ROWS + 1)
    with pytest.raises(ValueError, match="65537 rows"):
        _xls.write_xls(tmp_path / "out.xls", "S", rows)


def _with_number_cell(stream: bytes) -> bytes:
    """Return *stream* with its last LABELSST cell replaced by a NUMBER cell."""
    pos = 0
    last = None
    while pos < len(stream):
        rid, length = struct.unpack_from("<HH", stream, pos)
        if rid == 0x00FD:
            last = pos
        pos += 4 + length
    assert last is not None
    row, col, xf = struct.unpack_from("<HHH", stream, last + 4)
    number = struct.pack("<HHHHHd", 0x0203, 14, row, col, xf, 5.0)
    return stream[:last] + number + stream[last + 14 :]


def test_read_rejects_a_number_cell(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"
    stream = _xls._workbook_stream("S", [["a", "b"]])
    out.write_bytes(_xls._compound_file(_with_number_cell(stream)))

    with pytest.raises(ValueError, match="Cell B1 of sheet 'S'.*5.0, not text"):
        _xls.read_xls(out)
