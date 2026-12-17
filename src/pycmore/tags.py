"""Read and write the Tag Name Database CSV that C-more exports and imports.

The file is C-more's own CSV ("C-more (Default)" in the Import dialog), not a CLICK nickname
file. The format note is in `docs/formats/tags.md`.

    tags = read_tag_csv("fixture_tags.CSV")
    data = format_tag_csv(tags)  # the bytes that C-more wrote
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "Tag",
    "format_tag_csv",
    "read_tag_csv",
    "write_tag_csv",
]

CSV_ENCODING = "cp1252"

TAG_COLUMNS = (
    "ProtocolID",
    "DeviceName",
    "TagName",
    "DataType",
    "DataCount",
    "Retentive",
    "Address",
    "ArrayStart",
    "ArrayEnd",
)

#: The device name that C-more gives an internal tag.
INTERNAL_DEVICE = "<INTERNAL>"

#: The `DataType` values that C-more 9.03 wrote in the fixtures, one per data type that the
#: Tag Add dialog offers.
DATA_TYPES = (
    "Discrete",
    "Signed_int_16",
    "Signed_int_32",
    "Unsigned_int_16",
    "Unsigned_int_32",
    "BCD_int_16",
    "BCD_int_32",
    "Floating_PT_32",
    "Ascii_String",
)


@dataclass(frozen=True)
class Tag:
    """One row of the Tag Name Database export.

    An internal tag has `protocol_id` 0, `device_name` `<INTERNAL>` and an empty `address`.
    `data_count` is the number of characters of an `Ascii_String` tag and 1 for any other
    type in the fixtures. `array_start` and `array_end` are 0 in every fixture row.
    """

    tag_name: str
    data_type: str
    address: str = ""
    device_name: str = INTERNAL_DEVICE
    protocol_id: int = 0
    data_count: int = 1
    retentive: bool = False
    array_start: int = 0
    array_end: int = 0

    @property
    def is_internal(self) -> bool:
        """True if the tag belongs to the internal device, not to a PLC."""
        return self.device_name == INTERNAL_DEVICE


def _quote(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def _format_row(tag: Tag) -> str:
    cells = (
        str(tag.protocol_id),
        _quote(tag.device_name),
        _quote(tag.tag_name),
        _quote(tag.data_type),
        str(tag.data_count),
        "1" if tag.retentive else "0",
        _quote(tag.address),
        str(tag.array_start),
        str(tag.array_end),
    )
    return ",".join(cells) + "\r\n"


def format_tag_csv(tags: Iterable[Tag]) -> bytes:
    """Return the bytes of the tag CSV that C-more writes for *tags*.

    The file is cp1252 without a byte order mark. Lines end in CRLF. Text cells are quoted
    and number cells are not. The header row is always written, so no tags give the file of
    an empty project. The rows keep the order of *tags*.

    Raises:
        ValueError: If a tag has a character that cp1252 does not have, or a line break in
            a text cell. The message names the tag.
    """
    lines = ['"' + '","'.join(TAG_COLUMNS) + '"\r\n']
    for tag in tags:
        for cell in (tag.device_name, tag.tag_name, tag.data_type, tag.address):
            if "\r" in cell or "\n" in cell:
                raise ValueError(
                    f"Tag {tag.tag_name!r} has a line break in {cell!r}. No C-more file holds one."
                )
        line = _format_row(tag)
        try:
            line.encode(CSV_ENCODING)
        except UnicodeEncodeError as exc:
            raise ValueError(
                f"Tag {tag.tag_name!r} has the character {line[exc.start]!r}, "
                "which cp1252 does not have."
            ) from None
        lines.append(line)
    return "".join(lines).encode(CSV_ENCODING)


def write_tag_csv(path: str | Path, tags: Iterable[Tag]) -> int:
    """Write the tag CSV for *tags* to *path* and return the number of tags written.

    The file has the bytes of `format_tag_csv`. Nothing is written if that function raises.
    """
    tag_list = list(tags)
    data = format_tag_csv(tag_list)
    Path(path).write_bytes(data)
    return len(tag_list)


def _to_int(value: str, column: str, where: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{where}: {column} {value!r} is not a whole number.") from None


def read_tag_csv(path: str | Path) -> list[Tag]:
    """Read a tag CSV that C-more wrote and return its tags in file order.

    The file is read as cp1252. A header-only file gives an empty list. Retentive is 1 or 0.

    Raises:
        ValueError: If the file is not cp1252 text, the header is not C-more's, a row does
            not have nine cells, a number cell is not a whole number, a line is blank or Retentive is not 0
            or 1. The message names the file and, for a row, its line.
    """
    name = Path(path).name
    try:
        text = Path(path).read_bytes().decode(CSV_ENCODING)
    except UnicodeDecodeError as exc:
        raise ValueError(f"{name} is not cp1252 text: {exc}") from None
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader, None)
        if header is None or tuple(header) != TAG_COLUMNS:
            raise ValueError(f"{name} does not start with the header row of a tag CSV.")
        tags = []
        for row in reader:
            where = f"{name} line {reader.line_num}"
            if not row:
                raise ValueError(f"{where}: the line is blank.")
            if len(row) != len(TAG_COLUMNS):
                raise ValueError(f"{where}: expected {len(TAG_COLUMNS)} cells, found {len(row)}.")
            retentive = _to_int(row[5], "Retentive", where)
            if retentive not in (0, 1):
                raise ValueError(f"{where}: Retentive {row[5]!r} is not 0 or 1.")
            tags.append(
                Tag(
                    protocol_id=_to_int(row[0], "ProtocolID", where),
                    device_name=row[1],
                    tag_name=row[2],
                    data_type=row[3],
                    data_count=_to_int(row[4], "DataCount", where),
                    retentive=bool(retentive),
                    address=row[6],
                    array_start=_to_int(row[7], "ArrayStart", where),
                    array_end=_to_int(row[8], "ArrayEnd", where),
                )
            )
    except csv.Error as exc:
        raise ValueError(f"{name} line {reader.line_num}: {exc}") from None
    return tags
