"""The pictures of a project, in the fourth section of an `.eap9` or `.mgp` file, and files with pictures.

The section starts with `EA-IMG  `. At byte 60 is the number of pictures, as a 16-bit number. Each
picture is a 16-bit number, a 32-bit size and that many bytes. The bytes are a Windows bitmap
without its file header, a "DIB": a header of 40 bytes, then masks or a palette, then the rows from
the bottom to the top. In an `.eap9` file, four zero bytes follow the last picture. In an `.mgp` file of C-more
Micro, nothing does.

The samples of the EA9 editor have these four forms. None is compressed.

- 24 bits: 12 zero bytes, then blue, green and red for each pixel. pycmore writes only this form.
- 32 bits: three masks of 4 bytes, then blue, green, red and 255 for each pixel.
- 8 bits and 4 bits: a palette of 256 or 16 colors, then the number of a color for each pixel.

The samples of C-more Micro have the first form, and one with 1 bit and a palette of 2 colors.

The section has no names of files. An object refers to a picture with a text such as `<4>`, the
number of the picture. Objects that show the same picture have the same number. A picture has no
transparent color. An object has one, as a 32-bit number that `color_number` returns.
"""

from __future__ import annotations

import base64
import struct
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate, chain, pairwise
from typing import NamedTuple

from ._container import EA9, Format
from ._values import shown

Color = tuple[int, int, int]
"""Red, green and blue, each 0 to 255."""

held_files: ContextVar[Mapping[str, PictureFile] | None] = ContextVar("held_files", default=None)
"""The files that `picture` finds here by their path, before it looks on the disk.

`write_script` runs its calls with the pictures of a project, and has not saved their files yet.
"""

MAX_SIDE = 2048
"""The most pixels of a side of a picture. The limit is pycmore's. The largest panel has 1920 x 1080."""

_SECTION = b"EA-IMG  "
_COUNT = 60  # The offset of the number of pictures.
# C-more 9.03 leaves out a picture with the number 1 without a message, and its objects show
# nothing. The lowest number in the samples is 2.
_FIRST = 2
_HEADER = 40
# The header sizes of a BMP that starts with the same 40 bytes. A longer one has the masks at byte
# 40. The headers of OS/2, with 12 and 64 bytes, have other fields there or are shorter.
_HEADERS = (_HEADER, 52, 56, 108, 124)
_FIELDS = struct.Struct("<IiiHHIIiiII")
_MASKS = struct.pack("<III", 0xFF0000, 0xFF00, 0xFF)  # Red, green and blue of 32 bits.
_ALPHA_MASK = 0xFF000000
_RGB, _BITFIELDS = 0, 3  # The two values of the compression field that pycmore reads.
_BMP, _PNG = b"BM", b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # The samples of a pixel, by the color type of a PNG.
_SAVE_AS = "Save it as a PNG, or as a BMP with 24 bits."


def _row_size(width: int, bits: int) -> int:
    """Return the bytes of a row of a DIB. A row is filled up to a multiple of 4 bytes."""
    return (width * bits + 31) // 32 * 4


def _check_size(width: int, height: int) -> None:
    if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
        raise ValueError(
            f"The picture has {width} x {height} pixels. A side must have 1 to {MAX_SIDE}."
        )


def _check_color(what: str, color: object) -> None:
    if (
        not isinstance(color, tuple)
        or len(color) != 3
        or not all(type(part) is int and 0 <= part <= 255 for part in color)
    ):
        raise ValueError(f"{what} is {shown(color)}. Pass (red, green, blue), each 0 to 255.")


@dataclass(frozen=True)
class Picture:
    """A picture with 24 bits for each pixel.

    `pixels` has red, green and blue for each pixel, row by row from the top. `transparent` is a
    color that an object must not draw, or None. The section does not hold it, so it has to go
    into the settings of each object that shows the picture.
    """

    width: int
    height: int
    pixels: bytes
    transparent: Color | None = None

    def __post_init__(self) -> None:
        if type(self.width) is not int or type(self.height) is not int:
            raise TypeError("Pass the width and the height of a Picture as integers.")
        _check_size(self.width, self.height)
        if not isinstance(self.pixels, bytes):
            raise TypeError("Pass the pixels of a Picture as bytes.")
        if len(self.pixels) != 3 * self.width * self.height:
            raise ValueError(
                f"A picture of {self.width} x {self.height} pixels has "
                f"{3 * self.width * self.height} bytes, not {len(self.pixels)}."
            )
        if self.transparent is not None:
            _check_color("The transparent color", self.transparent)

    def __repr__(self) -> str:
        return f"Picture({self.width} x {self.height}, transparent={self.transparent})"


@dataclass(frozen=True)
class StoredPicture:
    """A picture of the section: its number and its DIB."""

    number: int
    dib: bytes

    def __post_init__(self) -> None:
        if type(self.number) is not int or not 0 <= self.number <= 0xFFFF:
            raise ValueError(
                f"The number of a picture is {shown(self.number)}. It must be 0 to 65535."
            )
        if not isinstance(self.dib, bytes):
            raise TypeError("Pass the DIB of a StoredPicture as bytes.")
        header = _read_header(self.dib)
        if header.size != _HEADER:
            raise ValueError(
                f"Picture {self.number} has a header of {header.size} bytes. It must have {_HEADER}."
            )
        if header.bits > 8 and header.colors:
            raise ValueError(f"Picture {self.number} has {header.bits} bits and a palette.")
        pixels = _row_size(header.width, header.bits) * abs(header.height)
        if len(self.dib) != (needed := self._start + pixels):
            raise ValueError(
                f"Picture {self.number} has {len(self.dib)} bytes. Its header says {needed}."
            )
        masks = _MASKS if header.compression == _BITFIELDS else bytes(len(_MASKS))
        if header.bits > 8 and self.dib[_HEADER : self._start] != masks:
            raise ValueError(f"Picture {self.number} has masks that pycmore does not know.")

    @property
    def _start(self) -> int:
        """The first byte of the pixels. A picture with 24 bits has 12 zero bytes before them."""
        header = _read_header(self.dib)
        return header.end if header.bits <= 8 else _HEADER + len(_MASKS)

    @property
    def name(self) -> str:
        """The text that an object refers to the picture with, such as `<4>`."""
        return f"<{self.number}>"

    def picture(self) -> Picture:
        """Return the size and the pixels of the picture.

        This method ignores the fourth byte of a 32-bit pixel. C-more 9.03 ignores it too and
        draws the pixel opaque.

        Raises:
            ValueError: A side has more than 2048 pixels, or a pixel has a color that is not in
                the palette.
        """
        width, height, pixels, _ = _decode_dib(self.dib, self._start)
        return Picture(width, height, pixels)


@dataclass(frozen=True)
class ImageSection:
    """The section with the pictures. `head` is the bytes before the number of pictures."""

    head: bytes
    pictures: tuple[StoredPicture, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.head, bytes) or not self.head.startswith(_SECTION):
            raise ValueError("byte 0: the section with the pictures starts with 'EA-IMG  '.")
        if len(self.head) != _COUNT:
            raise ValueError(
                f"The head of the section with the pictures has {len(self.head)} bytes. It must "
                f"have {_COUNT}."
            )
        if len(self.pictures) > 0xFFFF:
            raise ValueError("The project has more than 65535 pictures.")
        for number, count in Counter(item.number for item in self.pictures).items():
            if count > 1:
                raise ValueError(f"Two pictures have the number {number}.")


def parse_images(
    data: bytes, form: Format = EA9, unread: dict[int, str] | None = None
) -> ImageSection:
    """Return the pictures of the section *data* of a file with the format *form*.

    If *unread* is a dictionary, a picture that pycmore cannot read goes there: its number, and the reason. The
    result then does not have it.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The section is cut off, or it has a form that no sample has. The message
            names the byte or the picture.
    """
    if not isinstance(data, bytes):
        raise TypeError(f"Pass the section as bytes, not as {type(data).__name__}.")
    if len(data) < _COUNT + 2:
        raise ValueError(f"byte {len(data)}: the section with the pictures is cut off.")
    pictures = []
    pos = _COUNT + 2
    for _ in range(struct.unpack_from("<H", data, _COUNT)[0]):
        if pos + 6 > len(data):
            raise ValueError(f"byte {len(data)}: the section with the pictures is cut off.")
        number, size = struct.unpack_from("<HI", data, pos)
        pos += 6
        if size > len(data) - pos:
            raise ValueError(f"byte {pos}: picture {number} ends past the end of the section.")
        try:
            pictures.append(StoredPicture(number, data[pos : pos + size]))
        except ValueError as error:
            if unread is None:
                raise
            unread[number] = str(error)
        pos += size
    if data[pos:] != form.after_pictures:
        known = "four zero bytes there" if form.after_pictures else "a file with nothing there"
        raise ValueError(
            f"byte {pos}: {len(data) - pos} bytes follow the last picture. pycmore knows only {known}."
        )
    return ImageSection(data[:_COUNT], tuple(pictures))


def read_images(data: bytes, form: Format) -> tuple[bytes, dict[int, Picture], dict[int, str]]:
    """Return the head of the section *data*, its pictures by number, and why pycmore cannot read the others.

    Raises:
        ValueError: As for `parse_images`, but not for a single picture.
    """
    unread: dict[int, str] = {}
    section, pictures = parse_images(data, form, unread), {}
    for item in section.pictures:
        try:
            pictures[item.number] = item.picture()
        except ValueError as error:
            unread[item.number] = str(error)
    return section.head, pictures, unread


def format_images(section: ImageSection, form: Format = EA9) -> bytes:
    """Return the bytes of *section* for a file with the format *form*."""
    parts = [section.head, struct.pack("<H", len(section.pictures))]
    for item in section.pictures:
        parts += [struct.pack("<HI", item.number, len(item.dib)), item.dib]
    return b"".join([*parts, form.after_pictures])


def add_pictures(
    data: bytes, pictures: Iterable[Picture], form: Format = EA9
) -> tuple[bytes, dict[Picture, int]]:
    """Return the section *data* with each picture of *pictures*, and the number of each.

    *form* is the format of the file that has the section.

    If two pictures have the same size and the same pixels, the section has them one time. This
    is also true of a picture that is in *data* already, if its bytes are those that pycmore
    writes.

    A picture that is added gets the number after the highest one. If 65535 is taken, it gets a
    free lower number. The lowest number is 2, because C-more 9.03 drops the picture 1.

    Raises:
        TypeError: *data* is not bytes, or an item of *pictures* is not a `Picture`.
        ValueError: *data* is not a section that pycmore can read, or no number is free.
    """
    section = parse_images(data, form)
    stored = list(section.pictures)
    known = {item.dib: item.number for item in reversed(stored) if item.number >= _FIRST}
    used = {item.number for item in stored}
    after = max((_FIRST - 1, *used)) + 1
    free = (n for n in chain(range(after, 0x10000), range(_FIRST, after)) if n not in used)
    numbers: dict[Picture, int] = {}
    for picture in pictures:
        if not isinstance(picture, Picture):
            raise TypeError(f"Expected a Picture, got {shown(picture)}.")
        dib = _format_dib(picture)
        if dib not in known:
            if (number := next(free, None)) is None:
                raise ValueError(
                    "The project has no free number for another picture. The numbers 2 to 65535 "
                    "are taken."
                )
            stored.append(StoredPicture(number, dib))
            known[dib] = number
        numbers[picture] = known[dib]
    return format_images(ImageSection(section.head, tuple(stored)), form), numbers


def color_number(color: Color) -> int:
    """Return the number that a setting such as ONTRANSPARENTCOLOR (0x473C) has for *color*.

    Red is its lowest byte and blue its third.
    """
    _check_color("The color", color)
    return color[0] | color[1] << 8 | color[2] << 16


@lru_cache(maxsize=32)
def data_address(picture: Picture) -> str:
    """Return *picture* as a PNG in a data address, for the preview.

    The pixels with the color `Picture.transparent` are clear.
    """
    width, height, pixels = picture.width, picture.height, picture.pixels
    colors = [pixels[at : at + 3] for at in range(0, len(pixels), 3)]
    clear = None if picture.transparent is None else bytes(picture.transparent)
    rows = (colors[at : at + width] for at in range(0, len(colors), width))
    lines = (
        b"\0" + b"".join(color + (b"\0" if color == clear else b"\xff") for color in row)
        for row in rows
    )
    data = _png(width, height, 6, b"".join(lines))
    return f"data:image/png;base64,{base64.b64encode(data).decode('ascii')}"


def _png(width: int, height: int, kind: int, lines: bytes) -> bytes:
    """Return a PNG of the color type *kind*. *lines* has a zero byte before the pixels of each row."""
    chunks = (
        (b"IHDR", struct.pack(">IIBBBBB", width, height, 8, kind, 0, 0, 0)),
        (b"IDAT", zlib.compress(lines)),
        (b"IEND", b""),
    )
    return _PNG + b"".join(
        struct.pack(">I", len(content))
        + name
        + content
        + struct.pack(">I", zlib.crc32(name + content))
        for name, content in chunks
    )


def png_of(file: PictureFile) -> bytes:
    """Return the bytes of a PNG file with the pixels of *file*. `decode_file` does the reverse."""
    pixels, step = file.pixels, 3
    if file.alpha is not None:
        mixed, step = bytearray(4 * file.width * file.height), 4
        for part in range(3):
            mixed[part::4] = pixels[part::3]
        mixed[3::4] = file.alpha
        pixels = bytes(mixed)
    size = step * file.width
    lines = b"".join(b"\0" + pixels[at : at + size] for at in range(0, len(pixels), size))
    return _png(file.width, file.height, 6 if step == 4 else 2, lines)


def drawn_size(
    picture: Picture | PictureFile,
    width: int,
    height: int,
    *,
    stretch: bool,
    keep_ratio: bool,
    cut: bool = False,
) -> tuple[int, int]:
    """Return the size of *picture* in an object of *width* x *height* pixels.

    *stretch* is "Stretch to Fit" (0x92D5) and *keep_ratio* is "Lock Aspect Ratio" (0x92D4). Without
    *stretch*, the picture has its own size, and *keep_ratio* has no effect.

    With *keep_ratio*, a side can have a part of a pixel. The EA9 editor rounds it and stores the size
    in BITMAPSIZECX (0x3458) and BITMAPSIZECY (0x3459). C-more 9.03 ignores those and cuts the part
    off. Pass *cut* for the size that C-more draws.
    """
    if not stretch:
        return picture.width, picture.height
    if not keep_ratio:
        return width, height
    if cut:
        across, down = picture.width, picture.height
        if width * down <= height * across:
            return width, max(1, width * down // across)
        return max(1, height * across // down), height
    scale = min(width / picture.width, height / picture.height)
    return max(1, round(picture.width * scale)), max(1, round(picture.height * scale))


def resampled(picture: Picture, width: int, height: int) -> Picture:
    """Return *picture* at the size *width* x *height*. Each pixel keeps a color of *picture*, as in C-more Micro."""
    if (width, height) == (picture.width, picture.height):
        return picture
    columns = [3 * (x * picture.width // width) for x in range(width)]
    size, rows = 3 * picture.width, []
    for y in range(height):
        start = y * picture.height // height * size
        row = picture.pixels[start : start + size]
        rows.append(b"".join([row[at : at + 3] for at in columns]))
    return Picture(width, height, b"".join(rows), picture.transparent)


def placed(picture: Picture, width: int, height: int, at: tuple[int, int]) -> PictureFile:
    """Return an area of *width* x *height* pixels with *picture* at the point *at*, which can be negative.

    The rest of the area is clear, and so are the pixels with the color `Picture.transparent`.
    """
    left, top = at
    clear = None if picture.transparent is None else bytes(picture.transparent)
    pixels, alpha = bytearray(3 * width * height), bytearray(width * height)
    for y in range(max(0, top), min(height, top + picture.height)):
        for x in range(max(0, left), min(width, left + picture.width)):
            start = 3 * ((y - top) * picture.width + x - left)
            color = picture.pixels[start : start + 3]
            if color != clear:
                here = y * width + x
                pixels[3 * here : 3 * here + 3], alpha[here] = color, 255
    return PictureFile(width, height, bytes(pixels), None if 0 not in alpha else bytes(alpha))


# ---------------------------------------------------------------- DIB and BMP


class _Header(NamedTuple):
    """The fields of the header of a DIB that say how to read its pixels."""

    size: int
    width: int
    height: int
    """Negative if the first row is at the top."""
    bits: int
    compression: int
    colors: int
    """The colors of the palette. A picture with 24 or 32 bits can have a palette without a use."""

    @property
    def end(self) -> int:
        """The first byte after the header, the masks and the palette."""
        # A header of more than 40 bytes has the masks inside it.
        masks = self.compression == _BITFIELDS and self.size == _HEADER
        return self.size + (len(_MASKS) if masks else 0) + 4 * self.colors


def _read_header(dib: bytes) -> _Header:
    """Return the header of a DIB, or raise ValueError if pycmore cannot follow a field of it.

    Three fields are not checked, because they do not change a pixel: the resolution, the number
    of important colors and the size of the pixels. The pixels have no compression, so their
    size follows from the other fields. Some programs write a wrong one.
    """
    if len(dib) < _HEADER:
        raise ValueError("The picture ends inside its header.")
    size, width, height, planes, bits, compression, _, _, _, used, _ = _FIELDS.unpack_from(dib)
    if size not in _HEADERS:
        raise ValueError(f"The picture has a header of {size} bytes. {_SAVE_AS}")
    if size > len(dib):
        raise ValueError("The picture ends inside its header.")
    if width < 1 or not height:
        raise ValueError(f"The picture has {width} x {abs(height)} pixels.")
    if planes != 1:
        raise ValueError(f"The picture has {planes} color planes. {_SAVE_AS}")
    if bits not in (1, 4, 8, 24, 32):
        raise ValueError(f"The picture has {bits} bits for a pixel. {_SAVE_AS}")
    if compression != _RGB and not (compression == _BITFIELDS and bits == 32):
        raise ValueError(f"The picture has the compression {compression}. {_SAVE_AS}")
    if bits > 8:
        return _Header(size, width, height, bits, compression, used)
    colors = used or 1 << bits
    if colors > 1 << bits:
        raise ValueError(
            f"The picture has {colors} colors. With {bits} bits it can have at most {1 << bits}."
        )
    return _Header(size, width, height, bits, compression, colors)


def _format_dib(picture: Picture) -> bytes:
    """Return the 24-bit DIB of *picture*, as the editor stores one."""
    width, height, pixels = picture.width, picture.height, picture.pixels
    size = _row_size(width, 24)
    swapped = bytearray(pixels)
    swapped[0::3], swapped[2::3] = pixels[2::3], pixels[0::3]
    fill = bytes(size - 3 * width)
    rows = [swapped[at : at + 3 * width] + fill for at in range(0, len(pixels), 3 * width)]
    fields = (_HEADER, width, height, 1, 24, _RGB, size * height, 0, 0, 0, 0)
    return _FIELDS.pack(*fields) + bytes(len(_MASKS)) + b"".join(reversed(rows))


def _decode_dib(dib: bytes, start: int) -> tuple[int, int, bytes, bytes | None]:
    """Return width, height, pixels and fourth bytes of a DIB whose rows start at byte *start*.

    A pixel of 32 bits has a fourth byte after its color. The result is None instead of the
    fourth bytes if the DIB has fewer bits.
    """
    header = _read_header(dib)
    width, bits, rows = header.width, header.bits, abs(header.height)
    _check_size(width, rows)
    size = _row_size(width, bits)
    if start < header.end:
        raise ValueError(
            "The picture says that its pixels start inside its header, its masks or its palette. "
            f"The file is damaged. {_SAVE_AS}"
        )
    if start + size * rows > len(dib):
        raise ValueError("The picture ends inside its pixels.")
    order = range(rows) if header.height < 0 else range(rows - 1, -1, -1)
    used = (width * bits + 7) // 8
    data = b"".join(dib[start + n * size : start + n * size + used] for n in order)
    if bits <= 8:
        table = [(dib[n + 2], dib[n + 1], dib[n]) for n in range(header.size, header.end, 4)]
        return width, rows, _apply_palette(_unpack(data, width, rows, bits), table), None
    step = bits // 8
    pixels = bytearray(3 * width * rows)
    for part in range(3):
        pixels[part::3] = data[2 - part :: step]
    return width, rows, bytes(pixels), data[3::4] if bits == 32 else None


def _alpha_of(dib: bytes, fourth: bytes) -> bytes | None:
    """Return *fourth*, the fourth bytes of the pixels of a 32-bit BMP, if they are its alpha."""
    header = _read_header(dib)
    if header.compression == _BITFIELDS:
        masks = dib[_HEADER : _HEADER + len(_MASKS)]
        # A header of 56 bytes or more has a mask for alpha after the three for the colors.
        mask = struct.unpack_from("<I", dib, 52)[0] if header.size >= 56 else 0
        if masks != _MASKS or mask not in (0, _ALPHA_MASK):
            raise ValueError(f"The picture has unusual masks for its colors. {_SAVE_AS}")
        if mask:
            return fourth
    # Without a mask, the format says that these bytes mean nothing. Some programs write alpha
    # there anyway.
    if len(set(fourth)) > 1:
        raise ValueError(
            "The BMP has 32 bits for a pixel and does not say whether the last 8 are its "
            "transparency. Save it as a PNG."
        )
    return None


def _decode_bmp(data: bytes) -> tuple[int, int, bytes, bytes | None]:
    """Return width, height, pixels and alpha of a BMP. Alpha is None if the BMP has none."""
    if len(data) < 14:
        raise ValueError("The BMP is cut off.")
    dib = data[14:]
    width, height, pixels, fourth = _decode_dib(dib, struct.unpack_from("<I", data, 10)[0] - 14)
    return width, height, pixels, None if fourth is None else _alpha_of(dib, fourth)


def _unpack(data: bytes, width: int, rows: int, bits: int) -> bytes:
    """Return one byte for each number of *bits* bits. Each row starts at a new byte."""
    if bits == 8:
        return data
    last = (1 << bits) - 1
    shifts = range(8 - bits, -1, -bits)
    table = [bytes(byte >> shift & last for shift in shifts) for byte in range(256)]
    size = (width * bits + 7) // 8
    return b"".join(
        b"".join([table[byte] for byte in data[n * size : (n + 1) * size]])[:width]
        for n in range(rows)
    )


def _apply_palette(indexes: bytes, table: list[Color]) -> bytes:
    if max(indexes) >= len(table):
        raise ValueError("A pixel has a color that is not in the palette. The file is damaged.")
    result = bytearray(3 * len(indexes))
    for part in range(3):
        colors = bytes(color[part] for color in table).ljust(256, b"\0")
        result[part::3] = indexes.translate(colors)
    return bytes(result)


# ---------------------------------------------------------------- PNG


def _png_chunks(data: bytes) -> dict[bytes, bytes]:
    """Return the contents of the chunks of `_PNG_KINDS` by their type.

    Join the IDAT chunks. The PNG standard allows only one of each other type, in the order of
    `_PNG_KINDS`, and nothing between the IDAT chunks.
    """
    chunks: dict[bytes, bytearray] = {}
    pos = len(_PNG)
    last = previous = b""
    while last != b"IEND":
        if pos + 12 > len(data):
            raise ValueError("The PNG is cut off.")
        size = struct.unpack_from(">I", data, pos)[0]
        kind, end = data[pos + 4 : pos + 8], pos + 8 + size
        if end + 4 > len(data):
            raise ValueError("The PNG is cut off.")
        if zlib.crc32(data[pos + 4 : end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError(f"The PNG is damaged. The checksum at byte {end} is wrong.")
        if kind == b"acTL":
            raise ValueError("The PNG is animated. Save it as a plain PNG.")
        if kind in _PNG_KINDS:
            follows = _PNG_KINDS.index(kind) > _PNG_KINDS.index(last) if last else kind == b"IHDR"
            if not follows and not kind == last == previous == b"IDAT":
                raise ValueError(
                    f"The PNG is damaged. Its {kind.decode()} chunk at byte {pos} is repeated or "
                    "in the wrong place."
                )
            chunks.setdefault(kind, bytearray()).extend(data[pos + 8 : end])
            last = kind
        elif not kind[:1].islower():
            # The first letter of a chunk that a reader must know is a capital.
            raise ValueError(
                f"The PNG has a chunk {kind.decode('latin-1')!r} that pycmore does not know. Save "
                "it as a plain PNG."
            )
        previous = kind
        pos = end + 4
    return {kind: bytes(content) for kind, content in chunks.items()}


_PNG_KINDS = (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND")


def _unfilter(data: bytes, size: int, rows: int, step: int) -> bytes:
    """Undo the filters of the rows of a PNG. *step* is the bytes of a pixel, at least 1."""
    out = bytearray()
    above = bytes(size)
    for n in range(rows):
        start = n * (size + 1)
        kind, row = data[start], bytearray(data[start + 1 : start + 1 + size])
        if kind == 1:
            for i in range(step, size):
                row[i] = (row[i] + row[i - step]) & 0xFF
        elif kind == 2:
            row = bytearray((a + b) & 0xFF for a, b in zip(row, above, strict=True))
        elif kind == 3:
            for i in range(size):
                left = row[i - step] if i >= step else 0
                row[i] = (row[i] + (left + above[i]) // 2) & 0xFF
        elif kind == 4:
            for i in range(size):
                a, c = (row[i - step], above[i - step]) if i >= step else (0, 0)
                b = above[i]
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                near = a if pa <= pb and pa <= pc else b if pb <= pc else c
                row[i] = (row[i] + near) & 0xFF
        elif kind:
            raise ValueError(f"The PNG is damaged. Row {n + 1} has the filter {kind}.")
        out += row
        above = row
    return bytes(out)


def _check_png_colors(kind: int, bits: int, colors: bytes | None, clear: bytes | None) -> None:
    """Raise ValueError if the palette or the transparency does not fit the color type *kind*.

    *colors* is the content of the PLTE chunk and *clear* that of the tRNS chunk.
    """
    if colors is None:
        if kind == 3:
            raise ValueError("The PNG is damaged. It has no palette.")
    elif kind in (0, 4):
        raise ValueError("The PNG is damaged. It has a palette, but its colors are gray.")
    else:
        # A PNG with 24 or 32 bits can suggest a palette for a screen with few colors.
        most = 1 << bits if kind == 3 else 256
        if len(colors) % 3 or not 1 <= len(colors) // 3 <= most:
            raise ValueError(
                f"The PNG is damaged. Its palette has {len(colors)} bytes. It must have 3 for "
                f"each color, and 1 to {most} colors."
            )
    if clear is None:
        return
    if kind == 3:
        assert colors is not None
        valid = len(clear) <= len(colors) // 3
    elif kind in (4, 6):
        valid = False  # These have alpha for each pixel.
    else:
        # One color is transparent. It has 16 bits for each part, also in a file with fewer.
        valid = len(clear) == 2 * _CHANNELS[kind] and all(
            part < 1 << bits for part in struct.unpack(f">{len(clear) // 2}H", clear)
        )
    if not valid:
        raise ValueError("The PNG is damaged. Its transparent color is not valid.")


def _decode_png(data: bytes) -> tuple[int, int, bytes, bytes | None]:
    """Return width, height, pixels and alpha of a PNG. Alpha is None if the PNG has none."""
    chunks = _png_chunks(data)
    header = chunks.get(b"IHDR", b"")
    if len(header) != 13:
        raise ValueError("The PNG has no valid header.")
    width, height, bits, kind, packed, filters, interlaced = struct.unpack(">IIBBBBB", header)
    _check_size(width, height)
    if packed or filters:
        raise ValueError(
            f"The PNG has the compression method {packed} and the filter method {filters}. The "
            "standard has only 0 for both. Save it as a plain PNG."
        )
    if bits == 16:
        raise ValueError("The PNG has 16 bits for each color. Save it with 8 bits.")
    if kind not in _CHANNELS or bits not in ((1, 2, 4, 8) if kind in (0, 3) else (8,)):
        raise ValueError(f"The PNG is damaged. It has the color type {kind} with {bits} bits.")
    if interlaced:
        raise ValueError("The PNG is interlaced. Save it without interlacing.")
    channels = _CHANNELS[kind]
    size = (width * channels * bits + 7) // 8
    needed = (size + 1) * height
    unpacker = zlib.decompressobj()
    try:
        # The limit protects against a small file that expands to a very large one. The one byte
        # more shows whether the file has more pixels than its header says.
        raw = unpacker.decompress(chunks.get(b"IDAT", b""), needed + 1)
    except zlib.error as error:
        raise ValueError(f"The PNG is damaged. {error}") from None
    if len(raw) < needed:
        raise ValueError("The PNG ends inside its pixels.")
    if len(raw) > needed or not unpacker.eof:
        raise ValueError(
            f"The PNG is damaged. Its pixels do not end after {width} x {height} pixels."
        )
    clear, colors = chunks.get(b"tRNS"), chunks.get(b"PLTE")
    _check_png_colors(kind, bits, colors, clear)
    samples = _unpack(
        _unfilter(raw, size, height, max(1, channels * bits // 8)), width * channels, height, bits
    )
    if kind == 3:
        assert colors is not None  # _check_png_colors checked it.
        table = [(colors[n], colors[n + 1], colors[n + 2]) for n in range(0, len(colors), 3)]
        alpha = None if clear is None else samples.translate(clear.ljust(256, b"\xff"))
        return width, height, _apply_palette(samples, table), alpha
    if kind in (0, 4):
        gray = samples[::channels]
        if bits < 8:
            scale = 255 // ((1 << bits) - 1)
            gray = gray.translate(bytes(n * scale & 0xFF for n in range(256)))
        pixels = bytearray(3 * len(gray))
        pixels[0::3] = pixels[1::3] = pixels[2::3] = gray
    else:
        pixels = bytearray(3 * width * height)
        for part in range(3):
            pixels[part::3] = samples[part::channels]
    if kind in (4, 6):
        return width, height, bytes(pixels), samples[channels - 1 :: channels]
    if clear is None:
        return width, height, bytes(pixels), None
    parts = struct.unpack(f">{channels}H", clear)
    if channels == 1:
        mark = bytes(0 if n == parts[0] else 255 for n in range(256))
        return width, height, bytes(pixels), samples.translate(mark)
    found = zip(pixels[0::3], pixels[1::3], pixels[2::3], strict=True)
    return width, height, bytes(pixels), bytes(0 if color == parts else 255 for color in found)


# ---------------------------------------------------------------- files


def _unused_color(pixels: bytes) -> Color:
    """Return a color that no pixel has. Prefer a strong pink, which few pictures have."""
    # One byte for each color, with the pink first. A set of the colors of a large picture
    # needs about 500 MB.
    used = bytearray(1 << 24)
    for red, green, blue in zip(pixels[0::3], pixels[1::3], pixels[2::3], strict=True):
        used[green << 16 | (255 - red) << 8 | 255 - blue] = 1
    # A picture has at most MAX_SIDE * MAX_SIDE colors, a quarter of all, so one is free.
    first = used.index(0)
    return 255 - (first >> 8 & 0xFF), first >> 16, 255 - (first & 0xFF)


@dataclass(frozen=True)
class PictureFile:
    """The pixels of a PNG or BMP file, and how opaque each one is.

    `pixels` has red, green and blue for each pixel, row by row from the top. `alpha` has 0 for a
    clear pixel and 255 for an opaque one. It is None if every pixel is opaque.
    """

    width: int
    height: int
    pixels: bytes
    alpha: bytes | None = None

    def __repr__(self) -> str:
        return f"PictureFile({self.width} x {self.height})"

    def on(self, background: Color, size: tuple[int, int] | None = None) -> Picture:
        """Return the picture as an object can show it on an area with the color *background*.

        A partly clear pixel is mixed with *background*. If there are clear pixels, they get a color
        that no other pixel has, and `Picture.transparent` is that color. With *size*, a width and a
        height, the result has that size, and each of its pixels is the mean of the area that it
        covers.
        """
        width, height, pixels, alpha = self.width, self.height, self.pixels, self.alpha
        if size is not None and size != (width, height):
            pixels, alpha = _resized(self, *size)
            width, height = size
        if alpha is None:
            return Picture(width, height, pixels)
        mixed = _mixed(pixels, alpha, background)
        if 0 not in alpha:
            return Picture(width, height, mixed)
        clear = _unused_color(mixed)
        planes = (
            bytes(color if a else value for color, a in zip(mixed[part::3], alpha, strict=True))
            for part, value in enumerate(clear)
        )
        return Picture(width, height, _joined(*planes), clear)

    def resized(self, width: int, height: int) -> PictureFile:
        """Return the file at another size. Each pixel is the mean of the area that it covers."""
        if (width, height) == (self.width, self.height):
            return self
        return PictureFile(width, height, *_resized(self, width, height))


def enlarged(file: PictureFile, times: int) -> PictureFile:
    """Return *file* with each pixel as a square of *times* x *times* pixels."""

    def grown(data: bytes, step: int) -> bytes:
        across = file.width * step
        rows = (data[at : at + across] for at in range(0, len(data), across))
        return b"".join(
            b"".join(row[at : at + step] * times for at in range(0, across, step)) * times
            for row in rows
        )

    alpha = None if file.alpha is None else grown(file.alpha, 1)
    return PictureFile(file.width * times, file.height * times, grown(file.pixels, 3), alpha)


def _joined(red: bytes, green: bytes, blue: bytes) -> bytes:
    """Return the pixels whose parts are *red*, *green* and *blue*."""
    pixels = bytearray(3 * len(red))
    pixels[0::3], pixels[1::3], pixels[2::3] = red, green, blue
    return bytes(pixels)


def _mixed(pixels: bytes, alpha: bytes, background: Color) -> bytes:
    """Return *pixels* mixed with *background* as *alpha* says."""
    return _joined(
        *(
            bytes(
                (color * a + behind * (255 - a) + 127) // 255
                for color, a in zip(pixels[part::3], alpha, strict=True)
            )
            for part, behind in enumerate(background)
        )
    )


def _resized(file: PictureFile, width: int, height: int) -> tuple[bytes, bytes | None]:
    """Return the pixels and the alpha of *file* at the size *width* x *height*.

    A clear pixel has no part in the color of the result.
    """
    planes: list[Sequence[int]] = [file.pixels[part::3] for part in range(3)]
    if file.alpha is not None:
        alpha = file.alpha
        planes = [[c * a for c, a in zip(plane, alpha, strict=True)] for plane in planes]
        planes.append(alpha)
    # Each sum is that of whole numbers: the part of a pixel that is in an area counts in units of
    # 1 / width across and 1 / height down.
    red, green, blue, *rest = (_sums(plane, file.width, width, height) for plane in planes)
    area = file.width * file.height
    if not rest:
        return _joined(*(_means(sums, area) for sums in (red, green, blue))), None
    (opaque,) = rest
    colors = (
        bytes(
            (c + total // 2) // total if total else 0
            for c, total in zip(plane, opaque, strict=True)
        )
        for plane in (red, green, blue)
    )
    return _joined(*colors), _means(opaque, area)


def _means(sums: Sequence[int], area: int) -> bytes:
    return bytes((total + area // 2) // area for total in sums)


def _sums(plane: Sequence[int], across: int, width: int, height: int) -> list[int]:
    """Return the weighted sum of *plane* for each pixel of a picture of *width* x *height*.

    *plane* has a number for each pixel of a picture that is *across* pixels wide.
    """
    down = len(plane) // across
    result: list[int] = []
    for y in range(height):
        start, end = y * down, (y + 1) * down
        row = [0] * across
        for n in range(start // height, -(-end // height)):
            weight = min(end, (n + 1) * height) - max(start, n * height)
            source = plane[n * across : (n + 1) * across]
            row = [total + weight * value for total, value in zip(row, source, strict=True)]
        before = [0, *accumulate(row)]
        row.append(0)
        # The sum of everything to the left of each edge between two pixels of the result.
        edges = [divmod(x * across, width) for x in range(width + 1)]
        left = [width * before[n] + part * row[n] for n, part in edges]
        result += [b - a for a, b in pairwise(left)]
    return result


def decode_file(data: bytes) -> PictureFile:
    """Return the pixels in *data*, the bytes of a PNG or BMP file.

    `decode_picture` lists the files that this function accepts.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The file is not one of those, or it is damaged.
    """
    if not isinstance(data, bytes):
        raise TypeError(f"Pass the file as bytes, not as {type(data).__name__}.")
    return _decoded(data)


# A logo can be on every screen, and a large PNG takes seconds.
@lru_cache(maxsize=8)
def _decoded(data: bytes) -> PictureFile:
    if data.startswith(_PNG):
        width, height, pixels, alpha = _decode_png(data)
    elif data.startswith(_BMP):
        width, height, pixels, alpha = _decode_bmp(data)
    else:
        raise ValueError("The file is not a PNG and not a BMP. Save the picture as a PNG.")
    if alpha is not None and min(alpha) == 255:
        alpha = None
    return PictureFile(width, height, pixels, alpha)


def decode_picture(data: bytes, *, background: Color | None = None) -> Picture:
    """Return the picture in *data*, the bytes of a PNG or BMP file.

    This function never changes the size. It never changes the color of an opaque pixel, and it
    changes the color of a partly transparent pixel only if you pass *background*. It accepts:

    - A PNG with up to 8 bits for each color, not interlaced and not animated.
    - A BMP with 1, 4, 8, 24 or 32 bits for each pixel, not compressed.

    Each side has 1 to 2048 pixels.

    An object of C-more either draws a pixel or leaves it out. If each pixel of the file is
    either opaque or fully transparent, the transparent ones get a color that no other pixel has,
    and `Picture.transparent` is that color. If a pixel is partly transparent, pass *background*,
    the color behind the picture. Then the picture is mixed with that color and nothing of it is
    transparent.

    This function reads only the pixels and their transparency. It ignores what else a file can
    have, such as a color profile, a gamma value, a resolution or a rotation.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The file is not one of those above, or it is damaged, or a pixel is partly
            transparent and *background* is None.
    """
    if background is not None:
        _check_color("background", background)
    file = decode_file(data)
    if file.alpha is None:
        return Picture(file.width, file.height, file.pixels)
    if background is not None:
        return Picture(file.width, file.height, _mixed(file.pixels, file.alpha, background))
    if not set(file.alpha) <= {0, 255}:
        raise ValueError(
            "Some pixels of the picture are partly transparent, and C-more cannot draw them. "
            "Pass background=(red, green, blue), the color behind the picture."
        )
    return file.on((0, 0, 0))  # No pixel is mixed with this color.
