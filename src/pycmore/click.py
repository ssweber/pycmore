"""Build the tags that C-more creates from CLICK addresses.

C-more's Tag Name Database import has a CLICK preset. It reads the nickname CSV that CLICK
and pyclickplc write. `click_tag` returns the `Tag` that the preset creates for one nickname
and address, and `tags_from_nicknames` returns the tags for the records of a nickname file.
The format note is in `docs/formats/click.md`.

    from pyclickplc import read_csv
    from pycmore import click_tag, format_tags_csv, tags_from_nicknames

    tags = tags_from_nicknames(read_csv("nicknames.csv"))
    tags.append(click_tag("Pump Run", "Y001"))
    text = format_tags_csv(tags)

Both functions need pyclickplc (`pip install pycmore[click]`). `import pycmore` works without
it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING

from .tags import Tag, TagDataType

if TYPE_CHECKING:
    from pyclickplc import AddressRecord

__all__ = [
    "click_tag",
    "tags_from_nicknames",
]

#: The device that the CLICK preset sets.
_DEVICE_NAME = "DEV001"

#: The protocol, AutomationDirect CLICK Ethernet, that the CLICK preset sets.
_PROTOCOL_ID = 113

#: The `DataCount` that C-more gave the one `TXT` tag that a file shows.
_TEXT_DATA_COUNT = 40

#: The C-more `DataType` for each CLICK bank, for the banks that a C-more-written file
#: shows. The order is the order that pyclickplc writes the rows in.
_DATA_TYPES: Mapping[str, TagDataType] = MappingProxyType(
    {
        "X": TagDataType.DISCRETE,
        "Y": TagDataType.DISCRETE,
        "C": TagDataType.DISCRETE,
        "T": TagDataType.DISCRETE,
        "DS": TagDataType.SIGNED_INT_16,
        "DD": TagDataType.SIGNED_INT_32,
        "DF": TagDataType.FLOATING_PT_32,
        "TXT": TagDataType.ASCII_STRING,
    }
)

_BANK_ORDER = MappingProxyType({bank: index for index, bank in enumerate(_DATA_TYPES)})


def click_tag(
    name: str,
    address: str,
    *,
    device_name: str = _DEVICE_NAME,
    protocol_id: int = _PROTOCOL_ID,
) -> Tag:
    """Return the tag that C-more's CLICK preset creates for the CLICK *address* named *name*.

    *address* is a CLICK address in any form that pyclickplc's `parse_address` accepts, such
    as `x1` or `X001`. The tag holds the address as CLICK displays it (`X001`), the data type
    of its bank, *device_name*, *protocol_id* and Retentive False. A `TXT` tag has the
    `DataCount` 40 that the preset gave the one `TXT` tag that a C-more file shows.

    Raises:
        ImportError: pyclickplc is not installed. Install `pycmore[click]`.
        ValueError: *address* is not a CLICK address, or it is in a bank that no C-more file
            shows (CT, SC, DH, XD, YD, TD, CTD and SD). The message names the address.
    """
    try:
        from pyclickplc import format_address_display, parse_address
    except ImportError as err:
        raise ImportError(f"click_tag needs pyclickplc. Install pycmore[click]. {err}") from err
    bank, number = parse_address(address)
    display = format_address_display(bank, number)
    data_type = _DATA_TYPES.get(bank)
    if data_type is None:
        raise ValueError(
            f"{display} is in bank {bank}. No C-more file shows what the CLICK preset makes of "
            "that bank."
        )
    return Tag(
        tag_name=name,
        data_type=data_type,
        address=display,
        device_name=device_name,
        protocol_id=protocol_id,
        data_count=_TEXT_DATA_COUNT if bank == "TXT" else 1,
    )


def tags_from_nicknames(
    records: Mapping[int, AddressRecord] | Iterable[AddressRecord],
    *,
    device_name: str = _DEVICE_NAME,
    protocol_id: int = _PROTOCOL_ID,
) -> list[Tag]:
    """Return the tags that C-more's CLICK preset creates from *records*.

    *records* is a pyclickplc `AddressRecordMap`, or any iterable of its `AddressRecord`
    objects. A record with an empty nickname is skipped, because a tag needs a name. Each
    other record becomes the tag that `click_tag` returns for its nickname and address, with
    *device_name* and *protocol_id*. The comment, the initial value and the record's own
    retentive flag are dropped. The tags are in bank order and then address order, the order
    that pyclickplc writes its CSV in.

    Raises:
        ValueError: If a record with a nickname is in a bank that no C-more-written file
            shows (CT, SC, DH, XD, YD, TD, CTD and SD). The message names the address.
    """
    record_iter = records.values() if isinstance(records, Mapping) else records
    pairs = [
        (
            record,
            click_tag(
                record.nickname,
                record.display_address,
                device_name=device_name,
                protocol_id=protocol_id,
            ),
        )
        for record in record_iter
        if record.nickname
    ]
    pairs.sort(key=lambda pair: (_BANK_ORDER[pair[0].memory_type], pair[0].address))
    return [tag for _, tag in pairs]
