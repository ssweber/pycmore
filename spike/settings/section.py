"""Change bytes of the Panel Manager section of an `.eap9` or `.mgp` file that pycmore wrote.

The second section of both starts with ``EA-ATR``. The places up to byte 75 are the same in every file of a program.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

from pycmore.ea9._container import EA9, MICRO, format_container, parse_container

SECTION = 1


def changed(path: Path, to: Path, change: Mapping[int, int] | Callable[[bytes], bytes]) -> Path:
    """Write *path* as *to* with *change* in the section, and return *to*.

    *change* has the new value of each byte, or it is a function that returns the new section.
    """
    form = MICRO if path.suffix == ".mgp" else EA9
    project = parse_container(path.read_bytes(), form)
    section = project.sections[SECTION] or b""
    assert section.startswith(b"EA-ATR")
    if callable(change):
        section = change(section)
    else:
        new = bytearray(section)
        for at, value in change.items():
            new[at] = value
        section = bytes(new)
    sections = (*project.sections[:SECTION], section, *project.sections[SECTION + 1 :])
    to.write_bytes(format_container(replace(project, sections=sections), form))
    return to


def text(value: str) -> bytes:
    """Return *value* as both programs write a text of a section."""
    data = value.encode("utf-16-le")
    return bytes([len(data) + 1]) + data + b"\0"


def micro_frame(name: str, write: tuple[int, str], read: tuple[int, str]) -> Callable[[bytes], bytes]:
    """Return the change that gives a C-more Micro project another Frame Style."""

    def change(section: bytes) -> bytes:
        at = 75
        for size in (0, 2, 2):  # The name, and a picture with a word after it, two times.
            at += 1 + section[at] + size
        new = text(name)
        for width, picture in (write, read):
            new += text(picture) + width.to_bytes(2, "little")
        return section[:75] + new + section[at:]

    return change


def ea9_frame(name: str) -> Callable[[bytes], bytes]:
    """Return the change that gives an EA9 project another Default Frame Style."""
    return lambda section: section[:76] + text(name) + section[77 + section[76] :]
