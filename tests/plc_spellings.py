"""Small changes of each address in the fixtures, to find a spelling that `push` accepts and no program has shown.

`accepted` returns the changed addresses that pycmore accepts, with the cells that it would write.
`tests/test_plcs_live.py` imports them into the programs, and writes those of C-more 9.03 to `plcs_spellings.json`.
`tests/test_plcs.py` compares the two without a program.
"""

from __future__ import annotations

import re
from pathlib import Path

from pycmore._addresses import check_address
from pycmore._clicks import CLICK_BANKS
from pycmore._plcs import PLCS
from pycmore._productivity import MEMORY
from pycmore.tags import Device, Tag, TagDataType, read_tags_csv

FOLDER = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "plcs"
SPELLINGS = FOLDER / "plcs_spellings.json"

PARTS = (
    *"EN TT DN CU CD OV UN EU EM ER UL IN FD ACC PRE LEN POS".split(),
    *"Done Acc Zero Reset Date Year".split(),
    *("dn", "acc", "0", "2", "5", "13", "255"),
)
BITS = (
    *("/0", "/3", "/7", "/9", "/10", "/15", "/16", "/31", "/32", "/127", "/128"),
    *("/03", "/08", "/003", "/010", "/0003", "/3(3)", "/03(03)", "/3(03)", "/03(3)"),
    *("/08(10)", "/8(10)", "/10(12)", "/010(012)", "/15(17)", "/03(05)", ".3", ":3", "/", "/DN"),
)


def kinds(protocol: int) -> list[str]:
    """Return the memory types that pycmore knows for the PLC, and some that the PLC does not have."""
    if protocol in PLCS:
        return [*PLCS[protocol].memories, "Z", "SC"]
    if protocol in (212, 201):
        return [*MEMORY, "Z"]
    return [*CLICK_BANKS, "SC", "SD", "XD", "YD", "Z"]


def changes(protocol: int, text: str) -> set[str]:
    """Return *text* with one small change, for many changes."""
    found = {text, text.lower(), text.upper(), text.swapcase(), f"'{text}", f" {text}", f"{text} "}
    for at in range(len(text) + 1):
        found |= {text[:at] + "0" + text[at:], text[:at] + "00" + text[at:]}
        if at < len(text):
            found.add(text[:at] + text[at + 1 :])
            if text[at].isdigit():
                found |= {text[:at] + digit + text[at + 1 :] for digit in "89"}
    whole = re.sub(r"/.*", "", text)
    bit = text[len(whole) :]
    found |= {f"{whole}{each}" for each in BITS}
    found |= {f"{whole}.{part}{each}" for part in PARTS for each in {"", bit, "/3", "/03"}}
    start = re.match(r"DB\.[A-Za-z.]+|[A-Za-z]+(?:[12](?=[A-Z])|16|32|8(?=0))?|[0-9]", whole)
    assert start is not None, text
    rest = whole[start.end() :]
    for kind in kinds(protocol):
        name, dot, part = kind.partition(".")
        for each in {"", bit, "/3", "/03", "/03(03)", "/08(10)"}:
            found.add(kind + rest + each)
            if dot:  # The part of a Do-more is behind the number.
                number = re.sub(r"\..*", "", rest)
                found |= {f"{name}{number}.{part}{each}", f"{kind}{number}{each}"}
    # People write the output file of a MicroLogix with its number, 0.
    return found | {f"O0:{each[2:]}" for each in found if each.startswith("O:")}


def addresses() -> dict[int, list[str]]:
    """Return the addresses in the export of C-more 9.03, by the protocol."""
    found: dict[int, list[str]] = {}
    for tag in read_tags_csv(FOLDER / "plcs_tags.CSV").values():
        assert tag.device is not None
        found.setdefault(tag.device.protocol, []).append(tag.address)
    return found


def tag_for(protocol: int, name: str, text: str) -> Tag | None:
    """Return a tag at the address *text* with the first data type that `push` accepts there, or None."""
    for data_type in TagDataType:
        count = 20 if data_type == TagDataType.ASCII_STRING else 1
        tag = Tag(name, data_type, text, Device(protocol, f"P{protocol}"), data_count=count)
        if check_address(tag) is None:
            return tag
    return None


def accepted(protocol: int) -> list[Tag]:
    """Return a tag for each changed address of the PLC that `push` accepts."""
    texts = {each for text in addresses()[protocol] for each in changes(protocol, text) if each}
    found = [tag_for(protocol, f"S{protocol}_{n:04}", text) for n, text in enumerate(sorted(texts))]
    return [tag for tag in found if tag is not None]
