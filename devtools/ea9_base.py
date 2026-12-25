"""Make the base project that `pycmore.ea9.project.write_ea9` starts from.

    uv run python devtools/new_project.py blank --out tmp/blank
    uv run python devtools/ea9_base.py tmp/blank/blank.eap9

The first command makes a blank project for a 7 inch panel and a CLICK in the hidden EA9 editor
6.80. The second one writes `src/pycmore/ea9/base_t7cl.eap9.gz`, which has the layout of version
6.52. It starts no EA-PGM.

`make_base` changes four things:

- It drops the sections that only 6.80 has, and the 64 bytes at the end of the file.
- It writes 6.52 in each part that names its version.
- It replaces the user's backup folder with a public one.
- It cuts two things out of the network section that no 6.52 sample has: the text "Web Server"
  with the four bytes after it, and three records of 11 bytes at the end.

It refuses a file that differs from a blank project in any place that it cuts or changes. It also
refuses a result that names the user, the computer or a user's folder.
"""

from __future__ import annotations

import argparse
import gzip
import os
import re
import struct
import sys
from collections.abc import Iterable
from pathlib import Path

from pycmore.ea9._container import (
    SLOTS,
    V6_52,
    V6_80,
    Container,
    format_container,
    parse_container,
)
from pycmore.ea9._fonts import _read_list
from pycmore.ea9._records import _Cursor, _encode_text, parse_screen

BASE = Path(__file__).resolve().parents[1] / "src" / "pycmore" / "ea9" / "base_t7cl.eap9.gz"
BACKUP_FOLDER = "C:\\Users\\Public\\Documents\\AutomationDirect\\C-more\\Backup\\"

# The first section. After the fonts come the list of screens, the list of keypads, a word that is 1, the
# protocol of the PLC, 14 bytes that nobody has decoded, and the width and height of the panel. The backup
# folder is 90 bytes after the two lists, and six bytes follow it.
_LISTS = struct.pack("<HHH", 1, 1, 0)  # One screen, number 1, and no keypads.
_PLC = struct.pack("<HH", 1, 113)  # 113 is a CLICK on Ethernet.
_SIZE_AT, _SIZE = 18, struct.pack("<II", 800, 480)
_FOLDER_AT, _FOLDER_END = 90, bytes.fromhex("02000000fffe")

# The network section. The names of the panel and of the computer and the MAC address are empty
# texts. The rest has a fixed layout then.
_NAMES_AT, _NAMES = 61, bytes(3)
_NET_SIZE, _NET_SIZE_6_52 = 599, 540
_WEB_AT, _WEB = 384, _encode_text("Web Server") + bytes(4)
_NET_END = (b"\x01" + bytes(10)) * 3

# The sections of 6.80 that 6.52 does not have.
_ONLY_6_80 = (None, None, None, b"\0", b"\x01\0" + _encode_text("SM.txt") + bytes(4))


def _expect(found: object, expected: object, what: str) -> None:
    if found != expected:
        raise ValueError(f"This is not the blank project that is expected: {what}.")


def _neutral_folder(section: bytes) -> bytes:
    """Return the first section with the public backup folder."""
    _, at = _read_list(section)
    _expect(section[at : at + len(_LISTS)], _LISTS, "it does not have one screen, number 1")
    at += len(_LISTS)
    _expect(section[at : at + len(_PLC)], _PLC, "the PLC is not a CLICK on Ethernet")
    size = section[at + _SIZE_AT : at + _SIZE_AT + len(_SIZE)]
    _expect(size, _SIZE, "the panel does not have 800 x 480 pixels")
    at += _FOLDER_AT
    cursor = _Cursor(section, at)
    folder = cursor.text()
    _expect(folder[1:3] + folder[-1:], ":\\\\", "the backup folder is not where it should be")
    _expect(section[cursor.pos :], _FOLDER_END, "other bytes follow the backup folder")
    return section[:at] + _encode_text(BACKUP_FOLDER) + _FOLDER_END


def _cut_network(section: bytes) -> bytes:
    """Return the network section without what 6.80 added to it."""
    _expect(section[:8], b"EA-NET  ", "the third section is not the network section")
    _expect(len(section), _NET_SIZE, "the network section has another size")
    names = section[_NAMES_AT : _NAMES_AT + len(_NAMES)]
    _expect(names, _NAMES, "the network section names a panel or a computer")
    end = _WEB_AT + len(_WEB)
    _expect(section[_WEB_AT:end], _WEB, "the web server is not at byte 384")
    _expect(section[-len(_NET_END) :], _NET_END, "the network section ends in another way")
    cut = section[:_WEB_AT] + section[end : -len(_NET_END)]
    assert len(cut) == _NET_SIZE_6_52
    return cut


def _older(part: bytes | None) -> bytes | None:
    """Return *part* with the version 6.52, if it names a version."""
    if part is None or not part.startswith(b"EA-"):
        return part
    _expect(struct.unpack_from("<H", part, 10)[0], V6_80, "a part is not of version 6.80")
    return part[:10] + struct.pack("<H", V6_52) + part[12:]


def private_texts(data: bytes, names: Iterable[str]) -> list[str]:
    """Return what *data* tells about a user: each name of *names*, and each user's folder.

    The search ignores case. It finds a text with one or with two bytes for each character.
    """
    found = []
    for text in (
        data.decode("latin-1"),
        data.decode("utf-16le", "replace"),
        data[1:].decode("utf-16le", "replace"),
    ):
        lower = text.casefold()
        found += [name for name in names if name and name.casefold() in lower]
        found += re.findall(r"[\\/]users[\\/](?!public[\\/])[^\\/\0]{0,40}", lower)
    return sorted(set(found))


def make_base(data: bytes, names: Iterable[str] = ()) -> bytes:
    """Return the 6.52 base project from the blank 6.80 project *data*.

    Raises:
        ValueError: *data* is not a blank project for an EA9-T7CL, or the result would hold a
            name of *names* or the folder of a user.
    """
    blank = parse_container(data)
    _expect(blank.version, V6_80, "the editor 6.80 did not save it")
    _expect(len(blank.screens), 1, "it does not have one screen")
    slots = SLOTS[V6_52]
    _expect(blank.sections[slots:], _ONLY_6_80, "a section of 6.80 is not blank")
    screen = parse_screen(blank.screens[0])
    _expect((screen.number, screen.objects), (1, ()), "screen 1 is not blank")
    sections = list(blank.sections[:slots])
    project, network = sections[0], sections[2]
    if project is None or network is None:
        raise ValueError("This is not the blank project that is expected: a section is missing.")
    # The checksum bytes are zero in a 6.52 container. format_container sets them.
    sections[0] = _neutral_folder(project[:30] + bytes(2) + project[32:])
    sections[2] = _cut_network(network)
    older = [_older(part) for part in (*sections, *blank.screens)]
    screens = tuple(part for part in older[slots:] if part is not None)
    base = format_container(Container(tuple(older[:slots]), screens))
    if found := private_texts(base, names):
        raise ValueError(f"The base project would hold these private texts: {found}.")
    return base


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the base project of pycmore.ea9.")
    parser.add_argument("blank", type=Path, help="a blank project that the EA9 editor 6.80 saved")
    parser.add_argument("--out", type=Path, default=BASE, help="the file to write")
    args = parser.parse_args(argv)
    names = {os.environ.get(name, "") for name in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    base = make_base(args.blank.read_bytes(), sorted(names | {Path.home().name}))
    # The time in the gzip header is 0, so the same project gives the same file.
    args.out.write_bytes(gzip.compress(base, 9, mtime=0))
    print(f"Wrote {args.out.name}: {len(base)} bytes, {args.out.stat().st_size} compressed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
