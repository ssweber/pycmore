"""Read and set the check box "Disable Exponent Notation" of the Panel Manager in an `.eap9` file.

The second section of the file starts with ``EA-ATR``. Its byte 67 has eight flags of the Panel Manager, and the
bit 0x20 is this box. The bit is 0 in the base of pycmore and in the nine samples of the EA9 editor.

    python spike/exponent/box.py FILE.eap9 [on|off]
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

from pycmore.ea9._container import format_container, parse_container

SECTION, BYTE, BIT = 1, 67, 0x20


def is_set(path: Path) -> bool:
    """Return whether the box is checked in the `.eap9` file *path*, which 6.52 or 6.80 wrote."""
    section = parse_container(path.read_bytes()).sections[SECTION]
    assert section is not None and section.startswith(b"EA-ATR")
    return bool(section[BYTE] & BIT)


def set_box(path: Path, on: bool) -> Path:
    """Check or clear the box in the `.eap9` file *path*, which pycmore wrote. Return *path*."""
    project = parse_container(path.read_bytes())
    section = bytearray(project.sections[SECTION] or b"")
    assert section.startswith(b"EA-ATR")
    section[BYTE] = section[BYTE] & ~BIT | (BIT if on else 0)
    sections = (*project.sections[:SECTION], bytes(section), *project.sections[SECTION + 1 :])
    path.write_bytes(format_container(replace(project, sections=sections)))
    assert is_set(path) == on
    return path


if __name__ == "__main__":
    file = Path(sys.argv[1])
    if len(sys.argv) > 2:
        set_box(file, {"on": True, "off": False}[sys.argv[2]])
    print("checked" if is_set(file) else "not checked")
