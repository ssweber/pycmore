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

#: System nicknames that CLICK wrote in an export and that pyclickplc 0.13.1 does not list.
#: The export is `tests/fixtures/click/NicknameExportTxtSpecials.csv`.
_MORE_SYSTEM_NICKNAMES: Mapping[tuple[str, int], str] = MappingProxyType(
    {
        ("SC", 160): "_S0_P1_Full_Send_Ready",
        ("SC", 161): "_S0_P1_Full_Rcv_Ready",
        ("SC", 162): "_S0_P1_Full_Rcv_Buff_CLR",
        ("SC", 163): "_S0_P2_Full_Send_Ready",
        ("SC", 164): "_S0_P2_Full_Rcv_Ready",
        ("SC", 165): "_S0_P2_Full_Rcv_Buff_CLR",
        ("SC", 166): "_S1_P1_Full_Send_Ready",
        ("SC", 167): "_S1_P1_Full_Rcv_Ready",
        ("SC", 168): "_S1_P1_Full_Rcv_Buff_CLR",
        ("SC", 169): "_S1_P2_Full_Send_Ready",
        ("SC", 170): "_S1_P2_Full_Rcv_Ready",
        ("SC", 171): "_S1_P2_Full_Rcv_Buff_CLR",
        ("SD", 150): "_RemotePLC_Connect_Cnt",
        ("SD", 160): "_S0_P1_Full_Rcv_Buff",
        ("SD", 161): "_S0_P2_Full_Rcv_Buff",
        ("SD", 162): "_S1_P1_Full_Rcv_Buff",
        ("SD", 163): "_S1_P2_Full_Rcv_Buff",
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


def is_system_nickname(record: AddressRecord) -> bool:
    """Return whether the nickname of *record* is one that CLICK itself gives the address.

    CLICK exports these nicknames with the user's own. An old name that pyclickplc lists for
    the address counts too, because a CLICK project can keep it after an update of CLICK.

    Raises:
        ImportError: pyclickplc is not installed. Install `pycmore[click]`.
    """
    bank, number, nickname = record.memory_type, record.address, record.nickname
    if _MORE_SYSTEM_NICKNAMES.get((bank, number)) == nickname:
        return True
    try:
        from pyclickplc import canonicalize_system_nickname, is_canonical_system_nickname
    except ImportError as err:
        raise ImportError(
            f"tags_from_nicknames needs pyclickplc. Install pycmore[click]. {err}"
        ) from err
    current = canonicalize_system_nickname(bank, number, nickname)
    return is_canonical_system_nickname(bank, number, current)


def tags_from_nicknames(
    records: Mapping[int, AddressRecord] | Iterable[AddressRecord],
    *,
    device_name: str = _DEVICE_NAME,
    protocol_id: int = _PROTOCOL_ID,
) -> list[Tag]:
    """Return the tags that C-more's CLICK preset creates from *records*.

    *records* is a pyclickplc `AddressRecordMap`, or any iterable of its `AddressRecord`
    objects. A record with an empty nickname is skipped, because a tag needs a name. A
    record with one of CLICK's own system nicknames, such as `_Always_ON` at SC1, is skipped
    too. CLICK puts them in every full export. Each other record becomes the tag that
    `click_tag` returns for its nickname and address, with
    *device_name* and *protocol_id*. The comment, the initial value and the record's own
    retentive flag are dropped. The tags are in bank order and then address order, the order
    that pyclickplc writes its CSV in.

    Raises:
        ValueError: If a record with any other nickname is in a bank that no C-more file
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
        if record.nickname and not is_system_nickname(record)
    ]
    pairs.sort(key=lambda pair: (_BANK_ORDER[pair[0].memory_type], pair[0].address))
    return [tag for _, tag in pairs]
