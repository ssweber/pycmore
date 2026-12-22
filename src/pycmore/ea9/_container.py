"""Split an `.eap9` file into its parts and join the parts again.

The file starts with a header. It has one pair of 32-bit offset and size for each section slot,
then a 16-bit screen count and one pair for each screen. A section slot that is not used holds
two zeros. The parts follow the header with no gaps, first the sections and then the screens.

The first section starts with `EA-PRJ  `. The 16-bit word at its byte 10 is the version of the
editor that saved the file, and the version sets the number of section slots. Bytes 30 and 31
of the first section hold a checksum. It is the XOR of the 16-bit words from byte 34 of that
section to the end of the file.

A file of version 6.80 ends with 64 more bytes. pycmore checks only that there are 64, and it
cannot write such a file.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

V6_52, V6_80 = 0x0634, 0x0650
SLOTS = {V6_52: 11, V6_80: 16}
"""The number of section slots in a file of each version."""

_PREFIX = b"EA-"
_PROJECT = b"EA-PRJ  "
_VERSION = 10  # Offset of the version word in a part that starts with `EA-`.
_CHECKSUM = 30  # Offset of the checksum in the first section.
_SUMMED = 34  # Offset in the first section where the checksummed words start.
_SIGNATURE = 64  # The number of bytes that follow the last part of a 6.80 file.
_PAIR = 8


@dataclass(frozen=True)
class Container:
    """The parts of an `.eap9` file.

    A section is None if its slot is not used. In a container that `parse_container` read
    from a 6.52 file, the two checksum bytes of the first section are zero.
    """

    sections: tuple[bytes | None, ...]
    screens: tuple[bytes, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.sections, tuple) or not isinstance(self.screens, tuple):
            raise TypeError("Pass the sections and the screens of a Container as tuples.")
        for part in self.sections:
            if part is not None and not isinstance(part, bytes):
                raise TypeError("Pass each section of a Container as bytes or None.")
        for part in self.screens:
            if not isinstance(part, bytes):
                raise TypeError("Pass each screen of a Container as bytes.")
        first = self.sections[0] if self.sections else None
        if first is None or not first.startswith(_PROJECT) or len(first) < _SUMMED:
            raise ValueError(
                f"The first section of a Container starts with 'EA-PRJ  ' and has at least "
                f"{_SUMMED} bytes."
            )

    @property
    def version(self) -> int:
        """The version word of the editor that saved the file, such as 0x0634 for 6.52."""
        first = self.sections[0]
        assert first is not None  # __post_init__ checked it.
        return struct.unpack_from("<H", first, _VERSION)[0]


def version_text(version: int) -> str:
    """Return a version word as the editor writes it, such as "6.52" for 0x0634."""
    return f"{version >> 8}.{version & 0xFF:02d}"


def checksum(data: bytes | bytearray) -> int:
    """Return the XOR of the little-endian 16-bit words of *data*.

    A last odd byte is the low byte of a word.
    """
    result = 0
    for (word,) in struct.iter_unpack("<H", data + b"\0" * (len(data) % 2)):
        result ^= word
    return result


def first_difference(a: bytes, b: bytes) -> int:
    """Return the offset of the first byte where *a* and *b* differ."""
    for pos, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            return pos
    return min(len(a), len(b))


def parse_container(data: bytes) -> Container:
    """Return the parts of the `.eap9` file in *data*.

    For a 6.52 file, check the checksum and set its two bytes in the first section to zero.
    For a 6.80 file, check only that 64 bytes follow the last part, and drop them.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The file is not one that pycmore understands. The message names the byte.
    """
    if not isinstance(data, bytes):
        raise TypeError(f"Pass the file as bytes, not as {type(data).__name__}.")
    if len(data) < _PAIR:
        raise ValueError(f"byte {len(data)}: the file ends inside its header.")
    first = struct.unpack_from("<I", data)[0]
    if first + _SUMMED > len(data) or data[first : first + len(_PROJECT)] != _PROJECT:
        raise ValueError(
            f"byte 0: the first section should start at byte {first}, and no section that "
            "starts with 'EA-PRJ  ' is there. The file is cut off or is not an .eap9 file."
        )
    version = struct.unpack_from("<H", data, first + _VERSION)[0]
    if version not in SLOTS:
        raise ValueError(
            f"byte {first + _VERSION}: version {version_text(version)} saved the file. "
            "pycmore reads 6.52 and 6.80."
        )
    slots = SLOTS[version]
    count_at = _PAIR * slots
    if count_at + 2 > len(data):
        raise ValueError(f"byte {len(data)}: the file ends inside its header.")
    size = struct.unpack_from("<I", data, 4)[0]
    if size < _SUMMED:
        raise ValueError(
            f"byte 4: the first section has {size} bytes. It must have at least {_SUMMED}."
        )
    count = struct.unpack_from("<H", data, count_at)[0]
    header = count_at + 2 + _PAIR * count
    if first != header:
        raise ValueError(
            f"byte {count_at}: a {version_text(version)} header with {count} screens has "
            f"{header} bytes, but the first section starts at byte {first}."
        )

    starts = [_PAIR * i for i in range(slots)] + [count_at + 2 + _PAIR * i for i in range(count)]
    parts: list[bytes | None] = []
    pos = header
    for number, start in enumerate(starts):
        offset, size = struct.unpack_from("<II", data, start)
        if (offset, size) == (0, 0):
            if number >= slots:
                raise ValueError(f"byte {start}: screen slot {number - slots + 1} is empty.")
            parts.append(None)
            continue
        if offset != pos:
            raise ValueError(
                f"byte {start}: a part should start at byte {pos}, where the last one ended, "
                f"not at byte {offset}."
            )
        if size > len(data) - pos:
            raise ValueError(
                f"byte {start}: the part at byte {pos} has {size} bytes and ends past the end "
                "of the file."
            )
        parts.append(data[pos : pos + size])
        pos += size

    rest = len(data) - pos
    if version == V6_80:
        if rest != _SIGNATURE:
            raise ValueError(
                f"byte {pos}: {rest} bytes follow the last part. A 6.80 file has {_SIGNATURE}."
            )
    elif rest:
        raise ValueError(f"byte {pos}: {rest} bytes follow the last part.")

    if version == V6_52:
        at = header + _CHECKSUM
        stored = struct.unpack_from("<H", data, at)[0]
        computed = checksum(data[header + _SUMMED :])
        if stored != computed:
            raise ValueError(
                f"byte {at}: the checksum is {stored:#06x}, but the checksum of the file's "
                f"contents is {computed:#06x}. The file is damaged."
            )
        section = parts[0]
        assert section is not None
        parts[0] = section[:_CHECKSUM] + b"\0\0" + section[_CHECKSUM + 2 :]

    screens = tuple(part for part in parts[slots:] if part is not None)
    container = Container(tuple(parts[:slots]), screens)
    if version == V6_52:
        written = _assemble(container)
        if written != data:
            raise ValueError(
                f"byte {first_difference(written, data)}: pycmore would not write this file back "
                "as it is."
            )
    return container


def format_container(container: Container) -> bytes:
    """Return the 6.52 file that holds the parts of *container*, with its checksum.

    Raises:
        ValueError: The container is not of version 6.52, does not have 11 section slots,
            holds a part that a newer editor saved, or is too large for the header.
    """
    version = container.version
    if version != V6_52:
        raise ValueError(
            f"The first section is of version {version_text(version)}. pycmore writes only "
            "6.52 files."
        )
    if len(container.sections) != SLOTS[V6_52]:
        raise ValueError(
            f"A 6.52 file has {SLOTS[V6_52]} section slots, and the container has "
            f"{len(container.sections)}."
        )
    # Sections count from 0, as in `container.sections`. Screens count from 1.
    named = [(f"Section {n}", part) for n, part in enumerate(container.sections)]
    named += [(f"Screen {n}", part) for n, part in enumerate(container.screens, 1)]
    for name, part in named:
        if part is None or not part.startswith(_PREFIX) or len(part) < _VERSION + 2:
            continue
        saved = struct.unpack_from("<H", part, _VERSION)[0]
        if saved > V6_52:
            raise ValueError(
                f"{name} was saved by version {version_text(saved)}. pycmore cannot put it into "
                "a 6.52 file."
            )
    return _assemble(container)


def _assemble(container: Container) -> bytes:
    """Return the header and the parts of a 6.52 *container*, and set the checksum."""
    slots, count = len(container.sections), len(container.screens)
    if count > 0xFFFF:
        raise ValueError(f"The container has {count} screens. A file holds at most 65535.")
    header = _PAIR * slots + 2 + _PAIR * count
    pos = header
    pairs = []
    parts = [*container.sections, *container.screens]
    for part in parts:
        if part is None:
            pairs.append(bytes(_PAIR))
            continue
        if pos + len(part) > 0xFFFFFFFF:
            raise ValueError("The file would have more than 4294967295 bytes.")
        pairs.append(struct.pack("<II", pos, len(part)))
        pos += len(part)
    data = bytearray(
        b"".join(
            [
                *pairs[:slots],
                struct.pack("<H", count),
                *pairs[slots:],
                *(part for part in parts if part is not None),
            ]
        )
    )
    struct.pack_into("<H", data, header + _CHECKSUM, checksum(data[header + _SUMMED :]))
    return bytes(data)
