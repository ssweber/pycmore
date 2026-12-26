"""Split an `.eap9` or `.mgp` file into its parts and join the parts again.

`EA9` is the format of an `.eap9` file, and `MICRO` is that of an `.mgp` file of C-more Micro.
They differ only in what `Format` lists.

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
from collections.abc import Mapping
from dataclasses import dataclass

V6_52, V6_80 = 0x0634, 0x0650
SLOTS = {V6_52: 11, V6_80: 16}
"""The number of section slots in an `.eap9` file of each version."""


@dataclass(frozen=True)
class Format:
    """What differs between the files of two editors.

    `slots` is the number of section slots in a file of each version that pycmore reads. It
    writes a version unless the version is in `signed`. A signed file ends with 64 more bytes,
    and pycmore does not check its checksum.

    `array_bit` is the bit of a property ID that marks an array. If `wide_index` is True, the
    array of key 0x731 has 16-bit indexes. `prefix` starts the name of each object type but
    `Group`. `after_pictures` is the bytes that follow the last picture.
    """

    suffix: str
    slots: Mapping[int, int]
    signed: tuple[int, ...]
    array_bit: int
    wide_index: bool
    prefix: str
    after_pictures: bytes = b""

    def versions(self, *, written: bool = False) -> str:
        """Return the versions that pycmore reads, or those that it writes, as a text."""
        names = [version_text(v) for v in self.slots if not (written and v in self.signed)]
        return " and ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0]


EA9 = Format(".eap9", SLOTS, (V6_80,), 0x8000, True, "", bytes(4))
MICRO = Format(".mgp", {0x041F: 9, 0x0428: 9, 0x0433: 9}, (), 0x0800, False, "Tx")

_PREFIX = b"EA-"
_PROJECT = b"EA-PRJ  "
_VERSION = 10  # Offset of the version word in a part that starts with `EA-`.
_CHECKSUM = 30  # Offset of the checksum in the first section.
_SUMMED = 34  # Offset in the first section where the checksummed words start.
_SIGNATURE = 64  # The number of bytes that follow the last part of a 6.80 file.
_PAIR = 8


@dataclass(frozen=True)
class Container:
    """The parts of an `.eap9` or `.mgp` file.

    A section is None if its slot is not used. If pycmore can write the version of the file,
    `parse_container` sets the two checksum bytes of the first section to zero.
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
    value, words = int.from_bytes(data, "little"), (len(data) + 1) // 2
    while words > 1:  # XOR the upper half into the lower half. A loop over the words is slow.
        words = (words + 1) // 2
        value = (value >> 16 * words) ^ (value & ((1 << 16 * words) - 1))
    return value


def first_difference(a: bytes, b: bytes) -> int:
    """Return the offset of the first byte where *a* and *b* differ."""
    for pos, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            return pos
    return min(len(a), len(b))


def parse_container(data: bytes, form: Format = EA9) -> Container:
    """Return the parts of the file in *data*, which has the format *form*.

    Check the checksum and set its two bytes in the first section to zero. For an `.eap9` file
    of version 6.80, check only that 64 bytes follow the last part, and drop them.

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
            "starts with 'EA-PRJ  ' is there. The file is cut off or is not an "
            f"{form.suffix} file."
        )
    version = struct.unpack_from("<H", data, first + _VERSION)[0]
    if version not in form.slots:
        raise ValueError(
            f"byte {first + _VERSION}: version {version_text(version)} saved the file. "
            f"pycmore reads {form.versions()}."
        )
    slots = form.slots[version]
    signed = version in form.signed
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
    if signed:
        if rest != _SIGNATURE:
            raise ValueError(
                f"byte {pos}: {rest} bytes follow the last part. A {version_text(version)} file "
                f"has {_SIGNATURE}."
            )
    elif rest:
        raise ValueError(f"byte {pos}: {rest} bytes follow the last part.")

    if not signed:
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
    if not signed:
        written = _assemble(container)
        if written != data:
            raise ValueError(
                f"byte {first_difference(written, data)}: pycmore would not write this file back "
                "as it is."
            )
    return container


def format_container(container: Container, form: Format = EA9) -> bytes:
    """Return the file that holds the parts of *container*, with its checksum.

    The file has the format *form* and the version of the container.

    Raises:
        ValueError: pycmore does not write files of the container's version, the container does
            not have the number of section slots of that version, it holds a part that a newer
            editor or the editor of the other format saved, or it is too large for the header.
    """
    version = container.version
    name = version_text(version)
    if version not in form.slots or version in form.signed:
        raise ValueError(
            f"The first section is of version {name}. pycmore writes only "
            f"{form.versions(written=True)} files."
        )
    if len(container.sections) != form.slots[version]:
        raise ValueError(
            f"A {name} file has {form.slots[version]} section slots, and the container has "
            f"{len(container.sections)}."
        )
    # Sections count from 0, as in `container.sections`. Screens count from 1.
    named = [(f"Section {n}", part) for n, part in enumerate(container.sections)]
    named += [(f"Screen {n}", part) for n, part in enumerate(container.screens, 1)]
    for part_name, part in named:
        if part is None or not part.startswith(_PREFIX) or len(part) < _VERSION + 2:
            continue
        saved = struct.unpack_from("<H", part, _VERSION)[0]
        other = next((f for f in (EA9, MICRO) if f != form and saved in f.slots), None)
        if other is not None:
            raise ValueError(
                f"{part_name} is of version {version_text(saved)}, which is a part of an "
                f"{other.suffix} file. pycmore cannot put it into an {form.suffix} file."
            )
        if saved > version:
            raise ValueError(
                f"{part_name} was saved by version {version_text(saved)}. pycmore cannot put it "
                f"into a {name} file."
            )
    return _assemble(container)


def _assemble(container: Container) -> bytes:
    """Return the header and the parts of *container*, and set the checksum."""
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
