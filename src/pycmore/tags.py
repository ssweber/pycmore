"""Read and write the Tag Name Database CSV that C-more exports and imports.

The file is C-more's own CSV ("C-more (Default)" in the Import dialog), not a CLICK nickname
file. The format note is in `docs/formats/tags.md`. `read_tags_csv` also reads the CSV that
C-more Micro exports. The writers write the CSV of C-more 9.03, and C-more Micro imports it.

    tags = read_tags_csv("fixture_tags.CSV")
    text = format_tags_csv(tags)  # the text of the file that C-more wrote
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ._common import (
    BYTE_ORDER_MARKS,
    OPT_OUT,
    check_bool,
    check_int,
    check_length,
    check_str,
    shown,
    to_enum,
    unique_records,
)

__all__ = [
    "Tag",
    "TagDataType",
    "format_tags_csv",
    "read_tags_csv",
    "write_tags_csv",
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


class TagDataType(StrEnum):
    """A `DataType` name that C-more writes in the tag CSV.

    The members are the nine data types that the Tag Add dialog of C-more 9.03 offers. The
    fixture `fixture_tags.CSV` holds one tag of each.
    """

    DISCRETE = "Discrete"
    SIGNED_INT_16 = "Signed_int_16"
    SIGNED_INT_32 = "Signed_int_32"
    UNSIGNED_INT_16 = "Unsigned_int_16"
    UNSIGNED_INT_32 = "Unsigned_int_32"
    BCD_INT_16 = "BCD_int_16"
    BCD_INT_32 = "BCD_int_32"
    FLOATING_PT_32 = "Floating_PT_32"
    ASCII_STRING = "Ascii_String"


@dataclass(frozen=True)
class Tag:
    """One row of the Tag Name Database export.

    `data_type` accepts a `TagDataType` or its text, and the tag stores the member. An
    internal tag has `protocol_id` 0, `device_name` `<INTERNAL>` and an empty `address`.
    `data_count` is the number of characters of an `Ascii_String` tag and 1 for any other
    type in the fixtures. `array_start` and `array_end` are 0 in every fixture row.

    Raises:
        TypeError: A field has the wrong type.
        ValueError: `data_type` is not the text of a `TagDataType` member.
    """

    tag_name: str
    data_type: TagDataType | str
    address: str = ""
    device_name: str = INTERNAL_DEVICE
    protocol_id: int = 0
    data_count: int = 1
    retentive: bool = False
    array_start: int = 0
    array_end: int = 0

    def __post_init__(self) -> None:
        check_str("Tag", "tag_name", self.tag_name)
        owner = f"Tag {self.tag_name!r}"
        data_type = to_enum(owner, "data_type", self.data_type, TagDataType)
        object.__setattr__(self, "data_type", data_type)
        for name in ("address", "device_name"):
            check_str(owner, name, getattr(self, name))
        for name in ("protocol_id", "data_count", "array_start", "array_end"):
            check_int(owner, name, getattr(self, name))
        check_bool(owner, "retentive", self.retentive)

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
        _quote(TagDataType(tag.data_type).value),
        str(tag.data_count),
        "1" if tag.retentive else "0",
        _quote(tag.address),
        str(tag.array_start),
        str(tag.array_end),
    )
    return ",".join(cells) + "\r\n"


def _unique_tags(tags: Mapping[str, Tag] | Iterable[Tag]) -> dict[str, Tag]:
    return unique_records(tags, Tag, lambda tag: tag.tag_name, "tag name")


#: The longest tag name that C-more imports.
MAX_TAG_NAME = 128

#: The fewest and the most characters that C-more imports for an `Ascii_String` tag.
MIN_STRING_CHARS = 2
MAX_STRING_CHARS = 128


def lacks_device(tag: Tag) -> bool:
    """Return whether *tag* has an address but no PLC that the address belongs to.

    Its device is the internal one, or its protocol is 0, the protocol of the internal device.
    No fixture that C-more wrote holds such a tag.
    """
    return bool(tag.address) and (tag.is_internal or tag.protocol_id == 0)


def _check_limits(tag: Tag) -> None:
    owner = f"Tag {tag.tag_name!r}"
    if lacks_device(tag):
        missing = [
            name
            for name, is_missing in (
                ("device_name", tag.is_internal),
                ("protocol_id", tag.protocol_id == 0),
            )
            if is_missing
        ]
        raise ValueError(
            f"{owner} has the address {tag.address!r} but no {' and no '.join(missing)} of a PLC. "
            "Pass both, such as device_name='DEV001' and protocol_id=113 for a CLICK. For an "
            "internal tag, leave the address empty. " + OPT_OUT
        )
    check_length(owner, "tag_name", tag.tag_name, MAX_TAG_NAME)
    count = tag.data_count
    if tag.data_type == TagDataType.ASCII_STRING and (
        count % 2 or not MIN_STRING_CHARS <= count <= MAX_STRING_CHARS
    ):
        raise ValueError(
            f"{owner}: data_count is {shown(count)}. C-more accepts an even number of characters "
            f"from {MIN_STRING_CHARS} to {MAX_STRING_CHARS} for an Ascii_String tag. " + OPT_OUT
        )


def _format(tags: dict[str, Tag], check_limits: bool) -> str:
    lines = ['"' + '","'.join(TAG_COLUMNS) + '"\r\n']
    for tag in tags.values():
        if check_limits:
            _check_limits(tag)
        for cell in (tag.device_name, tag.tag_name, tag.address):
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
    return "".join(lines)


def format_tags_csv(tags: Mapping[str, Tag] | Iterable[Tag], *, check_limits: bool = True) -> str:
    """Return the text of the tag CSV that C-more writes for *tags*.

    *tags* is the dict that `read_tags_csv` returns, or any iterable of `Tag` objects. The
    rows keep the order of *tags*. The header row is always written, so no tags give the
    file of an empty project. Text cells are quoted and number cells are not. Lines end in
    CRLF. To write the file yourself, encode the text as cp1252 and write the bytes
    unchanged. `write_tags_csv` does that.

    A tag that C-more refused to import in a round trip is refused: a tag name longer than
    128 characters, and an `Ascii_String` tag whose `data_count` is odd or outside 2 to 128.
    A tag that has an address is refused too if its `device_name` is `<INTERNAL>` or its
    `protocol_id` is 0, because an internal tag has no address. Pass *check_limits* False to
    write such a tag anyway.

    Raises:
        TypeError: An item is not a `Tag`.
        ValueError: Two tags share a name, a tag has a character that cp1252 does not have,
            a text cell holds a line break, or a tag is past a limit that *check_limits*
            checks. The message names the tag.
    """
    return _format(_unique_tags(tags), check_limits)


def write_tags_csv(
    path: str | Path, tags: Mapping[str, Tag] | Iterable[Tag], *, check_limits: bool = True
) -> int:
    """Write the tag CSV for *tags* to *path* and return the number of tags written.

    The file holds the text of `format_tags_csv`, encoded as cp1252. That function says what
    *check_limits* refuses. Nothing is written if that function raises.
    """
    unique = _unique_tags(tags)
    data = _format(unique, check_limits).encode(CSV_ENCODING)
    Path(path).write_bytes(data)
    return len(unique)


#: The start, the tag name and the end of a row that C-more Micro wrote. It quotes only the name,
#: and it does not double a quote inside it. Its Retentive is True or False.
_MICRO_ROW = re.compile(r'(\d+,[^",]*,")(.*)("(?:,[^",]*){2},(?:True|False)(?:,[^",]*){3})')
_MICRO_RETENTIVE = {"False": False, "True": True}


def _csv_lines(text: str) -> tuple[list[str], set[int]]:
    """Return the lines of *text* for the `csv` module, and the numbers of C-more Micro's rows.

    In a row of C-more Micro, each quote inside the name is doubled, as the `csv` module needs it.
    """
    lines, micro = [], set()
    for number, line in enumerate(io.StringIO(text, newline=""), 1):
        row = line.rstrip("\r\n")
        if match := _MICRO_ROW.fullmatch(row):
            start, name, end = match.groups()
            line = start + name.replace('"', '""') + end + line[len(row) :]
            micro.add(number)
        lines.append(line)
    return lines, micro


def _to_int(value: str, column: str, where: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{where}: {column} {value!r} is not a whole number.") from None


def _parse_row(row: list[str], where: str, is_micro: bool) -> Tag:
    if not row:
        raise ValueError(f"{where}: the line is blank.")
    if len(row) != len(TAG_COLUMNS):
        raise ValueError(f"{where}: expected {len(TAG_COLUMNS)} cells, found {len(row)}.")
    if any("\r" in cell or "\n" in cell for cell in row):
        raise ValueError(f"{where}: a cell holds a line break. A quote may be missing.")
    if row[5] in _MICRO_RETENTIVE and not is_micro:
        raise ValueError(
            f"{where}: Retentive is {row[5]}, as in a file of C-more Micro, but the rest of the line "
            "is not as C-more Micro writes it."
        )
    numbers = {
        column: _to_int(row[index], column, where)
        for index, column in enumerate(TAG_COLUMNS)
        if column in ("ProtocolID", "DataCount", "ArrayStart", "ArrayEnd")
    }
    retentive = _MICRO_RETENTIVE.get(row[5])
    if retentive is None:
        number = _to_int(row[5], "Retentive", where)
        if number not in (0, 1):
            raise ValueError(f"{where}: Retentive {row[5]!r} is not 0 or 1.")
        retentive = bool(number)
    try:
        return Tag(
            protocol_id=numbers["ProtocolID"],
            device_name=row[1],
            tag_name=row[2],
            data_type=row[3],
            data_count=numbers["DataCount"],
            retentive=retentive,
            address=row[6],
            array_start=numbers["ArrayStart"],
            array_end=numbers["ArrayEnd"],
        )
    except ValueError as err:
        raise ValueError(f"{where}: {err}") from None


def read_tags_csv(path: str | Path) -> dict[str, Tag]:
    """Read a tag CSV that C-more or C-more Micro wrote and return its tags by name, in file order.

    The file is read as cp1252. A header-only file gives an empty dict. Retentive is 1 or 0 in a
    file of C-more 9.03, and True or False in a file of C-more Micro 4.51. C-more Micro does not
    double a quote inside a tag name. This function reads such a name as it is in the project, if
    no other program has saved the file.

    Raises:
        ValueError: If the file starts with a byte-order mark, the file is not cp1252 text,
            the header is not C-more's, a row does not have nine cells, a number cell is not
            a whole number, a line is blank, a cell holds a line break, Retentive is not 0 or 1,
            a row with True or False is not as C-more Micro writes it, a DataType is not a
            `TagDataType`, or two rows have the same TagName. The message names the file and, for
            a row, its line.
    """
    name = Path(path).name
    data = Path(path).read_bytes()
    if data.startswith(BYTE_ORDER_MARKS):
        raise ValueError(
            f"{name} starts with a byte-order mark, so it is in UTF-8 or UTF-16. C-more's tag CSV "
            "is in Windows-1252. Save the file in Windows-1252, which some editors call ANSI."
        )
    try:
        text = data.decode(CSV_ENCODING)
    except UnicodeDecodeError as exc:
        raise ValueError(f"{name} is not cp1252 text: {exc}") from None
    lines, micro = _csv_lines(text)
    reader = csv.reader(lines)
    tags: dict[str, Tag] = {}
    try:
        header = next(reader, None)
        if header is None or tuple(header) != TAG_COLUMNS:
            raise ValueError(f"{name} does not start with the header row of a tag CSV.")
        for row in reader:
            where = f"{name} line {reader.line_num}"
            tag = _parse_row(row, where, reader.line_num in micro)
            if tag.tag_name in tags:
                raise ValueError(f"{where}: the tag name {tag.tag_name!r} is on an earlier line.")
            tags[tag.tag_name] = tag
    except csv.Error as exc:
        raise ValueError(f"{name} line {reader.line_num}: {exc}") from None
    return tags
