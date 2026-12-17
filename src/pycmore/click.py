"""Build the tags that C-more creates from a CLICK nickname file.

C-more's Tag Name Database import has a CLICK preset. It reads the nickname CSV that CLICK
and pyclickplc write. `tags_from_nicknames` returns the `Tag` objects that the preset creates
from the same records. The format note is in `docs/formats/click.md`.

    from pyclickplc import read_csv
    from pycmore.click import tags_from_nicknames
    from pycmore.tags import format_tag_csv

    tags = tags_from_nicknames(read_csv("nicknames.csv"))
    data = format_tag_csv(tags)

You need pyclickplc to build the records (`pip install pycmore[click]`). This module itself
does not import it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import TYPE_CHECKING

from .tags import Tag

if TYPE_CHECKING:
    from pyclickplc import AddressRecord

__all__ = [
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
_DATA_TYPES: Mapping[str, str] = MappingProxyType(
    {
        "X": "Discrete",
        "Y": "Discrete",
        "C": "Discrete",
        "T": "Discrete",
        "DS": "Signed_int_16",
        "DD": "Signed_int_32",
        "DF": "Floating_PT_32",
        "TXT": "Ascii_String",
    }
)

_BANK_ORDER = MappingProxyType({bank: index for index, bank in enumerate(_DATA_TYPES)})


def tags_from_nicknames(
    records: Mapping[int, AddressRecord] | Iterable[AddressRecord],
) -> list[Tag]:
    """Return the tags that C-more's CLICK preset creates from *records*.

    *records* is a pyclickplc `AddressRecordMap`, or any iterable of its `AddressRecord`
    objects. A record with an empty nickname is skipped, because a tag needs a name. Each
    other record becomes one tag on DEV001 with the nickname as the tag name, the same
    address, the data type of its bank and Retentive False. The comment, the initial value
    and the record's own retentive flag are dropped. The tags are in bank order and then
    address order, the order that pyclickplc writes its CSV in.

    Raises:
        ValueError: If a record with a nickname is in a bank that no C-more-written file
            shows (CT, SC, DH, XD, YD, TD, CTD and SD). The message names the address.
    """
    record_iter = records.values() if isinstance(records, Mapping) else records
    named = [record for record in record_iter if record.nickname]
    for record in named:
        if record.memory_type not in _DATA_TYPES:
            raise ValueError(
                f"{record.display_address} is in bank {record.memory_type}. No C-more file "
                "shows what the CLICK preset makes of that bank."
            )
    named.sort(key=lambda record: (_BANK_ORDER[record.memory_type], record.address))
    return [
        Tag(
            tag_name=record.nickname,
            data_type=_DATA_TYPES[record.memory_type],
            address=record.display_address,
            device_name=_DEVICE_NAME,
            protocol_id=_PROTOCOL_ID,
            data_count=_TEXT_DATA_COUNT if record.memory_type == "TXT" else 1,
        )
        for record in named
    ]
