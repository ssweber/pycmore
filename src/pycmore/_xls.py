"""Write and read the one-sheet `.xls` workbooks that C-more imports and exports.

C-more's Event Manager, Message Database and Language Edit dialogs exchange BIFF8 workbooks
with one sheet, in which every cell holds text. C-more reads them through the Jet 4.0 Excel
driver with a query such as `SELECT * FROM [EventMgr]`. A table name without `$` refers to a
defined name in Jet. Every export that C-more writes has a workbook-level defined name, equal
to the sheet name, over the used range of the sheet.

`write_xls` writes the same defined name, so the range that Jet reads is the range of the rows
that were written. The name is not what makes C-more accept a file. In one run, C-more 9.03
imported a workbook from an earlier `write_xls` that left the name out, and it read the
sheet's rows. C-more refused a workbook that xlwt wrote with the same rows (error `GUI-185`).
The cause of that refusal is unknown. It was not the missing name. Putting xlwt's `Workbook`
stream in this module's compound file did not help, and neither did removing xlwt's
blank-cell records.

`write_xls` writes the workbook with its own code: an OLE2 compound file with one `Workbook`
stream. It does not copy the record layout of Jet's Excel writer, because only the rows need
to match. `read_xls` reads a workbook with xlrd.
"""

from __future__ import annotations

import io
import math
import os
import re
import struct
from collections.abc import Sequence

import xlrd

__all__ = ["read_xls", "write_xls"]

MAX_ROWS = 65536
MAX_COLS = 256
MAX_CELL_CHARS = 32767
# The sheet name is also written as a defined name, so it must be valid as both. A defined
# name may not look like a cell reference, in A1 or R1C1 style.
_SHEET_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,30}")
_CELL_REFERENCE = re.compile(r"[A-Za-z]{1,3}[0-9]+|[Rr][0-9]*[Cc]?[0-9]*|[Cc][0-9]*")

# BIFF8 record ids.
_BOF = 0x0809
_EOF = 0x000A
_CODEPAGE = 0x0042
_WINDOW1 = 0x003D
_FONT = 0x0031
_XF = 0x00E0
_STYLE = 0x0293
_BOUNDSHEET = 0x0085
_SUPBOOK = 0x01AE
_EXTERNSHEET = 0x0017
_NAME = 0x0018
_SST = 0x00FC
_CONTINUE = 0x003C
_EXTSST = 0x00FF
_DIMENSIONS = 0x0200
_ROW = 0x0208
_LABELSST = 0x00FD
_WINDOW2 = 0x023E

_MAX_RECORD_DATA = 8224
_CELL_XF = 15  # The first cell XF follows the 15 style XFs that Excel expects.


# ---------------------------------------------------------------- BIFF8


def _record(rid: int, data: bytes) -> bytes:
    return struct.pack("<HH", rid, len(data)) + data


def _encode(text: str) -> tuple[int, bytes]:
    """Return the BIFF8 option flag and the bytes for *text*.

    Text with only characters up to U+00FF is stored as one byte per character (flag 0).
    Other text is stored as UTF-16 (flag 1). BIFF8 counts UTF-16 code units, so a character
    beyond U+FFFF counts twice.
    """
    if all(ord(ch) < 256 for ch in text):
        return 0, text.encode("latin-1")
    return 1, text.encode("utf-16-le")


def _units(text: str) -> int:
    """Return the length of *text* as BIFF8 counts it."""
    flag, data = _encode(text)
    return len(data) // (flag + 1)


def _short_string(text: str) -> bytes:
    """Return *text* as a BIFF8 string with a 1-byte length."""
    flag, data = _encode(text)
    return struct.pack("<BB", len(data) // (flag + 1), flag) + data


def _bof(kind: int) -> bytes:
    # BIFF8, build 0x0DBB, year 1996, no file history flags, lowest BIFF version 6.
    return _record(_BOF, struct.pack("<HHHHII", 0x0600, kind, 0x0DBB, 0x07CC, 0, 0x0006))


def _font() -> bytes:
    name = "Arial"
    # 10 pt, no flags, automatic color, normal weight.
    head = struct.pack("<HHHHHBBBB", 200, 0, 0x7FFF, 400, 0, 0, 0, 0, 0)
    return _record(_FONT, head + struct.pack("<BB", len(name), 0) + name.encode("latin-1"))


def _xf(style: bool) -> bytes:
    # A style XF has no parent (0xFFF). A cell XF has the Normal style XF 0 as its parent.
    protection = 0xFFF5 if style else 0x0001
    data = struct.pack("<HHHBBBBIIH", 0, 0, protection, 0x20, 0, 0, 0, 0, 0, 0x20C0)
    return _record(_XF, data)


def _sst_records(strings: list[str], total: int) -> tuple[list[bytes], list[tuple[int, int]]]:
    """Return the SST and CONTINUE record bodies, and where each string starts.

    A string's start is (record index, offset into that record's body).
    """
    bodies: list[bytearray] = [bytearray(struct.pack("<II", total, len(strings)))]
    starts: list[tuple[int, int]] = []
    for text in strings:
        flag, data = _encode(text)
        width = flag + 1
        # The 3-byte header and the first character, which may be a surrogate pair, must sit
        # in the same record.
        if len(bodies[-1]) + 3 + 2 * width > _MAX_RECORD_DATA:
            bodies.append(bytearray())
        starts.append((len(bodies) - 1, len(bodies[-1])))
        bodies[-1] += struct.pack("<HB", len(data) // width, flag)
        while data:
            room = (_MAX_RECORD_DATA - len(bodies[-1])) // width * width
            if flag and room < len(data) and 0xD8 <= data[room - 1] <= 0xDB:
                room -= 2  # Keep a surrogate pair in one record.
            bodies[-1] += data[:room]
            data = data[room:]
            if data:
                # A string that continues in a CONTINUE record repeats its flag byte there.
                bodies.append(bytearray([flag]))
    return [bytes(b) for b in bodies], starts


def _extsst(sst_pos: int, bodies: list[bytes], starts: list[tuple[int, int]]) -> bytes:
    record_pos = []
    pos = sst_pos
    for body in bodies:
        record_pos.append(pos)
        pos += 4 + len(body)
    per_bucket = max(8, math.ceil(len(starts) / 128))
    data = bytearray(struct.pack("<H", per_bucket))
    for index, offset in starts[::per_bucket]:
        data += struct.pack("<IHH", record_pos[index] + 4 + offset, 4 + offset, 0)
    return _record(_EXTSST, bytes(data))


def _defined_name(name: str, last_row: int, last_col: int) -> bytes:
    # tArea3d over $A$1 to the last used cell, through EXTERNSHEET entry 0.
    formula = struct.pack("<BHHHHH", 0x3B, 0, 0, last_row, 0, last_col)
    head = struct.pack("<HBBHHHBBBB", 0, 0, _units(name), len(formula), 0, 0, 0, 0, 0, 0)
    encoded = _short_string(name)[1:]  # NAME stores the length in its header.
    return _record(_NAME, head + encoded + formula)


def _validate(sheet: str, rows: Sequence[Sequence[str]]) -> None:
    if not _SHEET_NAME.fullmatch(sheet) or _CELL_REFERENCE.fullmatch(sheet):
        raise ValueError(
            f"Sheet name {sheet!r} cannot also be a defined name. Use 1 to 31 ASCII letters,"
            " digits or underscores, starting with a letter or underscore, and not a cell"
            " reference such as A1."
        )
    if len(rows) > MAX_ROWS:
        raise ValueError(f"{len(rows)} rows do not fit in a sheet. The limit is {MAX_ROWS}.")
    for r, row in enumerate(rows):
        if len(row) > MAX_COLS:
            raise ValueError(f"Row {r + 1} has {len(row)} cells. The limit is {MAX_COLS}.")
        for c, value in enumerate(row):
            if not isinstance(value, str):
                raise TypeError(f"Row {r + 1}, column {c + 1} is {value!r}. Pass only strings.")
            if (units := _units(value)) > MAX_CELL_CHARS:
                raise ValueError(
                    f"Row {r + 1}, column {c + 1} has {units} characters. The limit is "
                    f"{MAX_CELL_CHARS}. A character beyond U+FFFF counts as two."
                )
    if not any(value for row in rows for value in row):
        raise ValueError("The workbook needs at least one cell with text. Pass a non-empty string.")


def _workbook_stream(sheet: str, rows: Sequence[Sequence[str]]) -> bytes:
    last_row = len(rows) - 1
    last_col = max(len(row) for row in rows) - 1

    index: dict[str, int] = {}
    total = 0
    for row in rows:
        for value in row:
            if value:
                index.setdefault(value, len(index))
                total += 1
    bodies, starts = _sst_records(list(index), total)

    head = b"".join(
        [
            _bof(0x0005),
            _record(_CODEPAGE, struct.pack("<H", 1200)),  # UTF-16
            _record(_WINDOW1, struct.pack("<HHHHHHHHH", 0, 0, 0x3FCF, 0x2A4E, 0x38, 0, 0, 1, 600)),
            *[_font() for _ in range(5)],
            *[_xf(style=True) for _ in range(15)],
            _xf(style=False),
            _record(_STYLE, struct.pack("<HBB", 0x8000, 0, 0xFF)),  # Normal, XF 0
        ]
    )
    sheet_name = _short_string(sheet)
    boundsheet_len = 4 + 6 + len(sheet_name)
    links = b"".join(
        [
            _record(_SUPBOOK, struct.pack("<HH", 1, 0x0401)),  # This workbook, one sheet.
            _record(_EXTERNSHEET, struct.pack("<HHHH", 1, 0, 0, 0)),
            _defined_name(sheet, last_row, last_col),
        ]
    )
    sst_pos = len(head) + boundsheet_len + len(links)
    sst = _record(_SST, bodies[0]) + b"".join(_record(_CONTINUE, b) for b in bodies[1:])
    tail = sst + _extsst(sst_pos, bodies, starts) + _record(_EOF, b"")
    sheet_pos = sst_pos + len(tail)
    boundsheet = _record(_BOUNDSHEET, struct.pack("<IBB", sheet_pos, 0, 0) + sheet_name)
    globals_ = head + boundsheet + links + tail
    assert len(globals_) == sheet_pos

    cells = bytearray()
    used = [r for r, row in enumerate(rows) if any(row)]
    for block in range(0, len(used), 32):
        chunk = used[block : block + 32]
        for r in chunk:
            width = max(c for c, value in enumerate(rows[r]) if value) + 1
            # Height 255 twips (default), flags 0x0100, XF 15.
            cells += _record(_ROW, struct.pack("<HHHHHHHH", r, 0, width, 0xFF, 0, 0, 0x0100, 15))
        for r in chunk:
            for c, value in enumerate(rows[r]):
                if value:
                    cells += _record(_LABELSST, struct.pack("<HHHI", r, c, _CELL_XF, index[value]))

    sheet_stream = b"".join(
        [
            _bof(0x0010),
            _record(_DIMENSIONS, struct.pack("<IIHHH", 0, last_row + 1, 0, last_col + 1, 0)),
            bytes(cells),
            _record(_WINDOW2, struct.pack("<HHHHHHHI", 0x06B6, 0, 0, 0x40, 0, 0, 0, 0)),
            _record(_EOF, b""),
        ]
    )
    return globals_ + sheet_stream


# ---------------------------------------------------------------- OLE2 compound file

_SECTOR = 512
_FREESECT = 0xFFFFFFFF
_ENDOFCHAIN = 0xFFFFFFFE
_FATSECT = 0xFFFFFFFD
_NOSTREAM = 0xFFFFFFFF
_MINI_CUTOFF = 4096
_HEADER_DIFAT = 109


def _dir_entry(name: str, kind: int, child: int, start: int, size: int) -> bytes:
    encoded = (name + "\0").encode("utf-16-le")
    return struct.pack(
        "<64sHBBIII16sIQQII",
        encoded,
        len(encoded),
        kind,
        1,  # black
        _NOSTREAM,
        _NOSTREAM,
        child,
        b"",
        0,
        0,
        0,
        start,
        size,
    ) + bytes(4)


def _compound_file(stream: bytes) -> bytes:
    """Return a version 3 compound file that holds *stream* as `Workbook`.

    The stream is padded with zeros to at least 4096 bytes, so it lives in regular sectors and
    the file needs no mini stream.
    """
    if len(stream) < _MINI_CUTOFF:
        stream += bytes(_MINI_CUTOFF - len(stream))
    stream += bytes(-len(stream) % _SECTOR)
    data_sectors = len(stream) // _SECTOR
    dir_sector = data_sectors
    used = data_sectors + 1
    fat_sectors = 1
    while used + fat_sectors > fat_sectors * (_SECTOR // 4):
        fat_sectors += 1
    if fat_sectors > _HEADER_DIFAT:
        raise ValueError("The workbook is too large. pycmore writes workbooks up to about 6.8 MB.")
    first_fat = used

    fat = [*range(1, data_sectors), _ENDOFCHAIN, _ENDOFCHAIN] + [_FATSECT] * fat_sectors
    fat += [_FREESECT] * (fat_sectors * (_SECTOR // 4) - len(fat))

    # An unused directory entry still needs NOSTREAM in its sibling and child fields.
    empty = bytearray(128)
    struct.pack_into("<III", empty, 68, _NOSTREAM, _NOSTREAM, _NOSTREAM)
    directory = (
        _dir_entry("Root Entry", 5, 1, _ENDOFCHAIN, 0)
        + _dir_entry("Workbook", 2, _NOSTREAM, 0, len(stream))
        + bytes(empty) * 2
    )

    difat = [first_fat + i for i in range(fat_sectors)]
    difat += [_FREESECT] * (_HEADER_DIFAT - len(difat))
    header = struct.pack(
        "<8s16sHHHHH6sIIIIIIIII",
        bytes.fromhex("D0CF11E0A1B11AE1"),
        b"",
        0x003E,
        0x0003,
        0xFFFE,
        9,  # 512-byte sectors
        6,  # 64-byte mini sectors
        b"",
        0,
        fat_sectors,
        dir_sector,
        0,
        _MINI_CUTOFF,
        _ENDOFCHAIN,
        0,
        _ENDOFCHAIN,
        0,
    ) + struct.pack(f"<{_HEADER_DIFAT}I", *difat)
    return header + stream + directory + struct.pack(f"<{len(fat)}I", *fat)


# ---------------------------------------------------------------- public helpers


def write_xls(path: str | os.PathLike[str], sheet: str, rows: Sequence[Sequence[str]]) -> None:
    """Write *rows* of strings to a one-sheet `.xls` workbook at *path*.

    The sheet is called *sheet*, and a workbook-level defined name of the same text covers
    `$A$1` to the last row and the widest column. An empty string leaves its cell empty.
    Rows may differ in length.
    """
    _validate(sheet, rows)
    with open(path, "wb") as f:
        f.write(_compound_file(_workbook_stream(sheet, rows)))


def _name_extent(book: xlrd.book.Book, sheet: str) -> tuple[int, int]:
    """Return the row and column count that the defined name *sheet* covers, or (0, 0)."""
    for name in book.name_map.get(sheet.lower(), []):
        result = name.result
        if name.scope != -1 or result is None or result.kind != xlrd.oREF:
            continue
        _, _, _, row_end, _, col_end = result.value[0].coords
        return row_end, col_end
    return 0, 0


def read_xls(path: str | os.PathLike[str]) -> tuple[str, list[list[str]]]:
    """Return the name and the rows of the first sheet of the `.xls` workbook at *path*.

    The rows reach the last cell that holds text. If the workbook has a defined name equal to
    the sheet name, the rows also cover that name's range, as Jet reads it. Every row has the
    same number of cells, and an empty cell reads as "". So the rows that `write_xls` wrote
    read back unchanged when they all have the same length.

    Raises:
        ValueError: A cell holds something other than text, such as a number.
    """
    # xlrd prints warnings about C-more's files (an unused mini-stream table) to stdout.
    book = xlrd.open_workbook(os.fspath(path), on_demand=True, logfile=io.StringIO())
    try:
        sh = book.sheet_by_index(0)
        name_rows, name_cols = _name_extent(book, sh.name)
        rows: list[list[str]] = []
        for r in range(max(sh.nrows, name_rows)):
            row: list[str] = []
            for c in range(max(sh.ncols, name_cols)):
                cell = sh.cell(r, c) if r < sh.nrows and c < sh.ncols else None
                if cell is None or cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                    row.append("")
                elif cell.ctype == xlrd.XL_CELL_TEXT:
                    row.append(cell.value)
                else:
                    raise ValueError(
                        f"Cell {xlrd.cellname(r, c)} of sheet {sh.name!r} in {path} holds "
                        f"{cell.value!r}, not text. C-more writes only text cells. "
                        "Enter the value as text."
                    )
            rows.append(row)
        return sh.name, rows
    finally:
        book.release_resources()
