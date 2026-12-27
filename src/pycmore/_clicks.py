"""The addresses of a CLICK: the banks that C-more knows, and the tags of its nicknames.

C-more's Tag Name Database import has a CLICK preset. It reads the nickname CSV that CLICK and pyclickplc
write. `click_tag` and `nickname_tags` do the work of `Device.tag` and `Device.read_nicknames`, and return the
tags that the preset creates. The format note is in `docs/formats/click.md`.

Both functions need pyclickplc (`pip install pycmore[click]`). `import pycmore` works without it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from ._common import too_long
from .tags import CLICK_KINDS, Cells, Device, Place, Tag, TagDataType

if TYPE_CHECKING:
    from pyclickplc import AddressRecord

#: The `DataCount` that C-more gave the one `TXT` tag that a file shows.
_TEXT_DATA_COUNT = 40

#: The C-more `DataType` for each CLICK bank, for the banks that the CLICK preset has shown in a
#: C-more-written file. The order is the order that pyclickplc writes the rows in.
PRESET_TYPES: Mapping[str, TagDataType] = MappingProxyType(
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
_BANK_ORDER = MappingProxyType({bank: index for index, bank in enumerate(PRESET_TYPES)})

# The CLICK banks that a C-more file has shown, the data types that each one held, and
# CLICK's address ranges (pyclickplc's BANKS).
_XY_RANGES = ((1, 16), (21, 36), *((100 * slot + 1, 100 * slot + 16) for slot in range(1, 9)))
CLICK_BANKS: dict[str, tuple[frozenset[TagDataType], tuple[tuple[int, int], ...]]] = {
    "X": (frozenset({TagDataType.DISCRETE}), _XY_RANGES),
    "Y": (frozenset({TagDataType.DISCRETE}), _XY_RANGES),
    "C": (frozenset({TagDataType.DISCRETE}), ((1, 2000),)),
    "T": (frozenset({TagDataType.DISCRETE}), ((1, 500),)),
    "CT": (frozenset({TagDataType.DISCRETE}), ((1, 250),)),
    "DS": (frozenset({TagDataType.SIGNED_INT_16, TagDataType.BCD_INT_16}), ((1, 4500),)),
    "DD": (
        frozenset({TagDataType.SIGNED_INT_32, TagDataType.UNSIGNED_INT_32, TagDataType.BCD_INT_32}),
        ((1, 1000),),
    ),
    "DH": (frozenset({TagDataType.UNSIGNED_INT_16}), ((1, 500),)),
    "DF": (frozenset({TagDataType.FLOATING_PT_32}), ((1, 500),)),
    "TD": (frozenset({TagDataType.SIGNED_INT_16}), ((1, 500),)),
    "CTD": (frozenset({TagDataType.SIGNED_INT_32}), ((1, 250),)),
    "TXT": (frozenset({TagDataType.ASCII_STRING}), ((1, 1000),)),
}
#: The bank and the number of a CLICK address.
CLICK_ADDRESS = re.compile(r"([A-Z]+)([0-9]+)\Z")
_PLACE = re.compile("([A-Z]+)([0-9]{1,9})", re.IGNORECASE)
# The banks of a CLICK that the help of C-more 9.03 calls Read Only ("AutomationDirect CLICK Modbus
# Addressing"). A CLICK lets other devices write to a few of the SC and SD addresses. No one has tested
# whether C-more can. `write_ea9` refuses each tag in XD, SC and SD anyway.
_READ_ONLY = ("X", "XD", "SC", "SD")
# What `pycmore pull` writes for a tag on a bit, such as DS9/03, or on a part of an address, such as T4.2.
_BIT_ADDRESS = re.compile(r"[A-Z]+[0-9]+([./][0-9]+)+")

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


def check_address(tag: Tag) -> str | None:
    """Return why C-more's CLICK driver would not take the address of *tag*, or None."""
    if _BIT_ADDRESS.fullmatch(tag.address):
        return (
            f"{tag.address} is a bit or a part of an address. pycmore cannot write a tag there. If the project has "
            "the tag, write its address as pycmore pull shows it. Otherwise add or change the tag in C-more"
        )
    match = CLICK_ADDRESS.match(tag.address)
    if match is None:
        return f"the address {tag.address!r} is not a CLICK address such as C100 or DS5"
    bank, digits = match.groups()
    known = CLICK_BANKS.get(bank)
    if known is None:
        return (
            f"pycmore writes only the CLICK banks that a C-more file has shown "
            f"({', '.join(CLICK_BANKS)}), not {tag.address}"
        )
    types, ranges = known
    if tag.data_type not in types:
        names = ", ".join(sorted(t.value for t in types))
        return f"a {bank} address holds {names}, not {TagDataType(tag.data_type).value}"
    number = int(digits)
    if not any(low <= number <= high for low, high in ranges):
        return f"{tag.address} is outside CLICK's {bank} addresses"
    return None


def address_cells(tag: Tag) -> Cells:
    """Return how a project stores the address of *tag*, which `check_address` accepts."""
    match = CLICK_ADDRESS.match(tag.address)
    assert match is not None
    return Cells(match[1], match[2])


def place(tag: Tag) -> Place | None:
    """Return the bank and the number of *tag*, or None if its address has another form."""
    found = _PLACE.fullmatch(tag.address)
    if found is None or tag.device is None:
        return None
    bank, number = found[1].upper(), int(found[2])
    # A TXT address holds one character, and there are 1000.
    count = min(tag.data_count, 1000) if bank == "TXT" else 1
    return Place(tag.device.name, bank, number, True, count)


def is_read_only(tag: Tag) -> bool:
    """Return whether the help of C-more says that a panel cannot write the address of *tag*."""
    found = place(tag)
    return found is not None and found.bank in _READ_ONLY


def click_tag(
    device: Device,
    name: str,
    address: str,
    data_type: TagDataType | str | None = None,
    data_count: int | None = None,
) -> Tag:
    """Return what ``device.tag(name, address, data_type, data_count=data_count)`` returns."""
    try:
        from pyclickplc import format_address_display, parse_address
    except ImportError as err:
        raise ImportError(f"Device.tag needs pyclickplc. Install pycmore[click]. {err}") from err
    if not isinstance(address, str):
        raise TypeError(f"Tag {name!r}: address is {address!r}. Pass a string, such as 'C1'.")
    if why := too_long(address):
        raise ValueError(f"Tag {name!r}: {why}.")
    try:
        bank, number = parse_address(address)
    except ValueError as error:
        advice = f"{error}."
        try:
            parse_address(str(name))
        except ValueError:
            pass
        else:
            advice = f'The name comes first: plc.tag("{address}", "{name}").'
        raise ValueError(
            f"Tag {name!r}: {address!r} is not a CLICK address, such as C1 or DS100. {advice}"
        ) from None
    display = format_address_display(bank, number)
    if data_type is None and (data_type := PRESET_TYPES.get(bank)) is None:
        types = " or ".join(f'"{each}"' for each in sorted(CLICK_BANKS.get(bank, ((), ()))[0]))
        advice = f"Pass data_type={types}." if types else "pycmore cannot write a tag there."
        raise ValueError(
            f"Tag {name!r}: {display} is in bank {bank}. No C-more file shows what the CLICK preset makes "
            f"of that bank. {advice}"
        )
    is_text = data_type == TagDataType.ASCII_STRING
    if data_count is None:
        data_count = _TEXT_DATA_COUNT if is_text else 1
    elif not is_text:
        raise ValueError(f"Tag {name!r}: data_count is only for a string, and {display} is none.")
    tag = Tag(name, data_type, display, device, data_count)
    if why := check_address(tag):
        raise ValueError(f"Tag {name!r}: {why}.")
    return tag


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
        raise _no_pyclickplc(err) from err
    current = canonicalize_system_nickname(bank, number, nickname)
    return is_canonical_system_nickname(bank, number, current)


def _no_pyclickplc(err: ImportError) -> ImportError:
    return ImportError(f"Device.read_nicknames needs pyclickplc. Install pycmore[click]. {err}")


def nickname_tags(
    device: Device,
    nicknames: str | Path | Mapping[int, AddressRecord] | Iterable[AddressRecord],
    prefix: str = "",
) -> list[Tag]:
    """Return what ``device.read_nicknames(nicknames, prefix)`` returns."""
    if device.kind not in CLICK_KINDS:
        raise ValueError(
            f"read_nicknames works only for a CLICK, and {device} is another PLC. For a Productivity, use "
            'read_tags("line_Basic.csv"), and for a Do-more read_tags("line.csv"). For the others, take the tags '
            'from your project, with read_tags_csv("plant/tags.csv").'
        )
    if not isinstance(prefix, str):
        raise TypeError(f"prefix is {prefix!r}. Pass a string, such as 'LINE1_'.")
    if isinstance(nicknames, str | Path):
        try:
            from pyclickplc import read_csv
        except ImportError as err:
            raise _no_pyclickplc(err) from err
        nicknames = read_csv(nicknames)
    records = nicknames.values() if isinstance(nicknames, Mapping) else nicknames
    pairs = []
    for record in records:
        name, address, bank = record.nickname, record.display_address, record.memory_type
        if not name or is_system_nickname(record):
            continue
        if bank not in PRESET_TYPES:
            advice = "Delete the nickname from the file"
            if bank in CLICK_BANKS:
                kind = min(CLICK_BANKS[bank][0])
                advice += (
                    f', and make the tag with plc.tag("{prefix}{name}", "{address}", "{kind}")'
                )
            raise ValueError(
                f"Nickname {name!r}: {address} is in bank {bank}. No C-more file shows what the CLICK preset "
                f"makes of that bank. {advice}."
            )
        pairs.append((record, click_tag(device, name, address)))
    pairs.sort(key=lambda pair: (_BANK_ORDER[pair[0].memory_type], pair[0].address))
    return [replace(tag, tag_name=prefix + tag.tag_name) if prefix else tag for _, tag in pairs]
