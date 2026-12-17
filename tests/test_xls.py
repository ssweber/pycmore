"""Tests for the `.xls` writer and reader in `pycmore._xls`."""

from __future__ import annotations

import importlib.util
import io
import struct
import sys
from pathlib import Path
from types import ModuleType

import pytest
import xlrd

from pycmore import _xls

FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
FIXTURE = FIXTURES / "EvtMgr_simple.XLS"
TAGS = FIXTURES / "fixture_tags.XLS"
MESSAGES = FIXTURES / "fixture_messages.XLS"
TEXT_ONLY = [
    "EvtMgr_simple.XLS",
    "fixture_events_simple.XLS",
    "fixture_events_all.XLS",
    "fixture_language.XLS",
]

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
    assert _xls.build_xls(sheet, rows) == out.read_bytes()


def test_write_creates_no_file_when_build_fails(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    with pytest.raises(ValueError):
        _xls.write_xls(out, "A1", [["a"]])

    assert not out.exists()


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


def test_read_text_rejects_a_number_cell(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"
    stream = _xls._workbook_stream("S", [["a", "b"]])
    out.write_bytes(_xls._compound_file(_with_number_cell(stream)))

    assert _xls.read_xls(out) == ("S", [["a", 5]])
    with pytest.raises(ValueError, match="Cell B1 of sheet 'S'.*holds 5, not text"):
        _xls.read_text_xls(out)


def test_read_text_rejects_a_boolean_cell(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"
    _xls.write_xls(out, "S", [["a", False]])

    with pytest.raises(ValueError, match="Cell B1 of sheet 'S'.*holds False, not text"):
        _xls.read_text_xls(out)


@pytest.mark.parametrize("name", TEXT_ONLY)
def test_read_text_reads_the_text_only_exports(name: str) -> None:
    assert _xls.read_text_xls(FIXTURES / name) == _xls.read_xls(FIXTURES / name)


@pytest.mark.parametrize("path", [TAGS, MESSAGES])
def test_read_text_rejects_the_tag_and_message_exports(path: Path) -> None:
    with pytest.raises(ValueError, match="Cell (A2|C2) of sheet .*, not text"):
        _xls.read_text_xls(path)


@pytest.mark.parametrize("path", sorted(FIXTURES.rglob("*.[xX][lL][sS]")), ids=lambda p: p.name)
def test_read_every_fixture(path: Path) -> None:
    sheet, rows = _xls.read_xls(path)

    assert sheet
    assert rows
    for row in rows:
        for value in row:
            assert type(value) in (str, bool, int)


def test_read_message_export_cell_types() -> None:
    # MsgID, the colors, TextSize and SoundRepeat are number cells. The four flags are
    # boolean cells. C-more's color for red is -65536.
    sheet, rows = _xls.read_xls(MESSAGES)

    assert sheet == "Message"
    assert rows[0][:10] == [
        "MsgID", "TextForeColor", "TextForeBlink", "TextBackColor", "TextBackBlink",
        "TextSize", "Log", "Sound", "SoundFile", "SoundRepeat",
    ]  # fmt: skip
    assert rows[1][:10] == ["", "", False, "", False, "", False, False, "", ""]
    assert rows[1][10] == "_DO NOT MODIFY THIS ROW_".ljust(256, "*")
    assert rows[2][:10] == [5, -65536, True, -256, False, 12, True, False, "", 1]
    assert rows[3][:10] == [
        8, -16744449, False, -16711936, True, 16, False, True, "1-SpeakerTest.wav<1>", 3,
    ]  # fmt: skip
    assert rows[4][:10] == [12, -16777216, False, -3750970, False, 20, True, True, "", 0]
    assert rows[3][11] == 'Füllstand niedrig, "Ventil" prüfen'
    for row in rows[2:]:
        assert [type(v) for v in row[:8]] == [int, int, bool, int, bool, int, bool, bool]


def test_read_tag_export_cell_types() -> None:
    # ProtocolID, DataCount, ArrayStart and ArrayEnd are number cells. Retentive is a
    # boolean cell.
    sheet, rows = _xls.read_xls(TAGS)

    assert sheet == "TAG"
    assert len(rows) == 20
    assert rows[1] == [0, "<INTERNAL>", "Int Bit", "Discrete", 1, True, "", 0, 0]
    assert rows[4] == [0, "<INTERNAL>", "Int Text", "Ascii_String", 12, False, "", 0, 0]
    assert rows[5] == [113, "DEV001", "Start PB", "Discrete", 1, False, "X001", 0, 0]
    assert rows[18][2] == "Température"
    assert rows[19] == [113, "DEV001", "Recipe Name", "Ascii_String", 6, False, "TXT16", 0, 0]
    for row in rows[1:]:
        assert [type(v) for v in row] == [int, str, str, str, int, bool, str, int, int]


@pytest.mark.parametrize("path", [TAGS, MESSAGES], ids=lambda p: p.name)
def test_write_reproduces_number_and_boolean_cells(tmp_path: Path, path: Path) -> None:
    sheet, rows = _xls.read_xls(path)
    out = tmp_path / "out.xls"

    _xls.write_xls(out, sheet, rows)

    assert _xls.read_xls(out) == (sheet, rows)
    assert _defined_names(out) == _defined_names(path)
    theirs = xlrd.open_workbook(str(path), logfile=io.StringIO()).sheet_by_index(0)
    ours = xlrd.open_workbook(str(out), logfile=io.StringIO()).sheet_by_index(0)
    for r in range(theirs.nrows):
        assert ours.row_types(r).tolist() == theirs.row_types(r).tolist(), f"row {r + 1}"


def _load_q5() -> ModuleType:
    """Load go-no-go/q5_make_imports.py without writing a __pycache__ into the fixtures."""
    path = FIXTURES / "go-no-go" / "q5_make_imports.py"
    spec = importlib.util.spec_from_file_location("q5_make_imports", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = old
    return module


@pytest.mark.parametrize("as_text", [False, True], ids=["numbers", "text"])
def test_q5_import_candidates_are_what_write_xls_writes(tmp_path: Path, as_text: bool) -> None:
    # C-more imported these two files in go/no-go Q5. Check that write_xls still writes them
    # byte for byte, so that the import still speaks for this writer.
    q5 = _load_q5()
    name = "q5_messages_text.xls" if as_text else "q5_messages_numbers.xls"
    out = tmp_path / name

    _xls.write_xls(out, q5.SHEET, q5.rows(as_text=as_text))

    assert out.read_bytes() == (FIXTURES / "go-no-go" / name).read_bytes()


def _typed(rows: list[list[_xls.Cell]]) -> list[list[tuple[type, _xls.Cell]]]:
    # True == 1, so compare each cell's type as well as its value.
    return [[(type(v), v) for v in row] for row in rows]


@pytest.mark.parametrize("name", ["numbers", "text"])
def test_q5_cmore_exported_the_imported_messages(name: str) -> None:
    q5 = _load_q5()
    folder = FIXTURES / "go-no-go" / "q5" / name
    _, fixture = _xls.read_xls(MESSAGES)
    _, before = _xls.read_xls(folder / "before.XLS")
    _, after = _xls.read_xls(folder / "after.XLS")

    assert _typed(before) == _typed(fixture)
    assert _typed(after) == _typed(fixture) + _typed(q5.MESSAGES)


@pytest.mark.parametrize("value", [1e20, -1e20, 2.0**53 + 2])
def test_a_whole_number_beyond_max_exact_int_reads_as_a_float(tmp_path: Path, value: float) -> None:
    # write_xls refuses an int this large, so read_xls must not return one.
    first = tmp_path / "first.xls"
    second = tmp_path / "second.xls"

    _xls.write_xls(first, "S", [[value]])
    sheet, rows = _xls.read_xls(first)
    _xls.write_xls(second, sheet, rows)

    assert _typed(rows) == [[(float, value)]]
    assert _typed(_xls.read_xls(second)[1]) == [[(float, value)]]


def test_max_exact_int_reads_as_an_int(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "S", [[float(_xls.MAX_EXACT_INT), -float(_xls.MAX_EXACT_INT)]])

    assert _typed(_xls.read_xls(out)[1]) == [
        [(int, _xls.MAX_EXACT_INT), (int, -_xls.MAX_EXACT_INT)]
    ]


def test_zero_false_and_fractions_are_cells_not_empty(tmp_path: Path) -> None:
    rows: list[list[_xls.Cell]] = [
        [0, False, 0.0, ""],
        [-2.5, True, _xls.MAX_EXACT_INT, -_xls.MAX_EXACT_INT],
    ]
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "S", rows)

    sheet, back = _xls.read_xls(out)
    assert back == rows
    assert [type(v) for v in back[0]] == [int, bool, int, str]
    assert [type(v) for v in back[1]] == [float, bool, int, int]
    book = xlrd.open_workbook(str(out), logfile=io.StringIO())
    sh = book.sheet_by_index(0)
    assert sh.row_types(0).tolist() == [
        xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_BOOLEAN, xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_EMPTY
    ]  # fmt: skip


def test_a_workbook_of_only_numbers(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    _xls.write_xls(out, "S", [[0]])

    assert _xls.read_xls(out) == ("S", [[0]])
    assert _defined_names(out) == [("S", -1, "S!$A$1")]


@pytest.mark.parametrize(
    ("value", "error", "message"),
    [
        (None, TypeError, "Row 1, column 2 is None"),
        (b"a", TypeError, "Row 1, column 2 is b'a'"),
        (_xls.MAX_EXACT_INT + 1, ValueError, "9007199254740993. A number cell"),
        (-_xls.MAX_EXACT_INT - 1, ValueError, "-9007199254740993. A number cell"),
        (float("nan"), ValueError, "only a finite number"),
        (float("inf"), ValueError, "only a finite number"),
    ],
)
def test_write_rejects_cell(
    tmp_path: Path, value: object, error: type[Exception], message: str
) -> None:
    rows = [["a", value]]
    with pytest.raises(error, match=message):
        _xls.write_xls(tmp_path / "out.xls", "S", rows)  # ty: ignore[invalid-argument-type]
