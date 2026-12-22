"""The pictures of a project, in the fourth section of an `.eap9` file, and files with pictures.

The section starts with `EA-IMG  `. At byte 60 is the number of pictures, as a 16-bit number. Each
picture is a 16-bit number, a 32-bit size and that many bytes. The bytes are a Windows bitmap
without its file header, a "DIB": a header of 40 bytes, then masks or a palette, then the rows from
the bottom to the top. Four zero bytes follow the last picture.

The samples of the EA9 editor have these four forms. None is compressed.

- 24 bits: 12 zero bytes, then blue, green and red for each pixel. pycmore writes only this form.
- 32 bits: three masks of 4 bytes, then blue, green, red and 255 for each pixel.
- 8 bits and 4 bits: a palette of 256 or 16 colors, then the number of a color for each pixel.

The section has no names of files. An object refers to a picture with a text such as `<4>`, the
number of the picture. Objects that show the same picture have the same number. A picture has no
transparent color. An object has one, as a 32-bit number that `color_number` returns.
"""

from __future__ import annotations

import struct
import zlib
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from ._values import shown

Color = tuple[int, int, int]
"""Red, green and blue, each 0 to 255."""

MAX_SIDE = 2048
"""The most pixels of a side of a picture. The limit is pycmore's. The panel has 800 x 480."""

_SECTION = b"EA-IMG  "
_COUNT = 60  # The offset of the number of pictures.
_END = bytes(4)
# C-more 9.03 leaves out a picture with the number 1 without a message, and its objects show
# nothing. The lowest number in the samples is 2.
_FIRST = 2
_HEADER = 40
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
        width, height, bits, colors, compression = _read_header(self.dib)
        gap = 4 * colors if bits <= 8 else len(_MASKS)
        needed = _HEADER + gap + _row_size(width, bits) * abs(height)
        if len(self.dib) != needed:
            raise ValueError(
                f"Picture {self.number} has {len(self.dib)} bytes. Its header says {needed}."
            )
        masks = _MASKS if compression == _BITFIELDS else bytes(len(_MASKS))
        if bits > 8 and self.dib[_HEADER : _HEADER + len(_MASKS)] != masks:
            raise ValueError(f"Picture {self.number} has masks that pycmore does not know.")

    @property
    def name(self) -> str:
        """The text that an object refers to the picture with, such as `<4>`."""
        return f"<{self.number}>"

    def picture(self) -> Picture:
        """Return the size and the pixels of the picture.

        Raises:
            ValueError: A side has more than 2048 pixels.
        """
        _, _, bits, colors, _ = _read_header(self.dib)
        gap = 4 * colors if bits <= 8 else len(_MASKS)
        width, height, pixels, _ = _decode_dib(self.dib, _HEADER + gap)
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


def parse_images(data: bytes) -> ImageSection:
    """Return the pictures of the section *data*.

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
        pictures.append(StoredPicture(number, data[pos : pos + size]))
        pos += size
    if data[pos:] != _END:
        raise ValueError(
            f"byte {pos}: {len(data) - pos} bytes follow the last picture. pycmore knows only "
            "four zero bytes there."
        )
    return ImageSection(data[:_COUNT], tuple(pictures))


def format_images(section: ImageSection) -> bytes:
    """Return the bytes of *section*."""
    parts = [section.head, struct.pack("<H", len(section.pictures))]
    for item in section.pictures:
        parts += [struct.pack("<HI", item.number, len(item.dib)), item.dib]
    return b"".join([*parts, _END])


def add_pictures(data: bytes, pictures: Iterable[Picture]) -> tuple[bytes, dict[Picture, int]]:
    """Return the section *data* with each picture of *pictures*, and the number of each.

    If two pictures have the same size and the same pixels, the section has them one time. This
    is also true of a 24-bit picture that is in *data* already. The lowest number is 2, because
    C-more 9.03 drops the picture 1.

    Raises:
        TypeError: *data* is not bytes, or an item of *pictures* is not a `Picture`.
        ValueError: *data* is not a section that pycmore can read, or the section is full.
    """
    section = parse_images(data)
    stored = list(section.pictures)
    known = {item.dib: item.number for item in reversed(stored) if item.number >= _FIRST}
    number = max((_FIRST - 1, *(item.number for item in stored)))
    numbers: dict[Picture, int] = {}
    for picture in pictures:
        if not isinstance(picture, Picture):
            raise TypeError(f"Expected a Picture, got {shown(picture)}.")
        dib = _format_dib(picture)
        if dib not in known:
            number += 1
            stored.append(StoredPicture(number, dib))
            known[dib] = number
        numbers[picture] = known[dib]
    return format_images(ImageSection(section.head, tuple(stored))), numbers


def color_number(color: Color) -> int:
    """Return the number that a setting such as ONTRANSPARENTCOLOR (0x473C) has for *color*.

    Red is its lowest byte and blue its third.
    """
    _check_color("The color", color)
    return color[0] | color[1] << 8 | color[2] << 16


def drawn_size(
    picture: Picture, width: int, height: int, *, stretch: bool, keep_ratio: bool
) -> tuple[int, int]:
    """Return the size that *picture* is drawn with in an object of *width* x *height* pixels.

    The editor stores it in BITMAPSIZECX (0x3458) and BITMAPSIZECY (0x3459). *stretch* is
    "Stretch to Fit" (0x92D5) and *keep_ratio* is "Lock Aspect Ratio" (0x92D4). Without *stretch*,
    the picture has its own size, and *keep_ratio* has no effect.
    """
    if not stretch:
        return picture.width, picture.height
    if not keep_ratio:
        return width, height
    scale = min(width / picture.width, height / picture.height)
    return max(1, round(picture.width * scale)), max(1, round(picture.height * scale))


# ---------------------------------------------------------------- DIB and BMP


def _read_header(dib: bytes) -> tuple[int, int, int, int, int]:
    """Return width, height, bits, colors of the palette and compression of a DIB.

    The height is negative if the first row is at the top.
    """
    if len(dib) < _HEADER:
        raise ValueError("The picture ends inside its header.")
    size, width, height, planes, bits, compression, _, _, _, used, _ = _FIELDS.unpack_from(dib)
    if size < _HEADER or size > len(dib):
        raise ValueError(f"The picture has a header of {size} bytes. {_SAVE_AS}")
    if width < 1 or not height:
        raise ValueError(f"The picture has {width} x {abs(height)} pixels.")
    if bits not in (1, 4, 8, 24, 32) or planes != 1:
        raise ValueError(f"The picture has {bits} bits for a pixel. {_SAVE_AS}")
    if compression != _RGB and not (compression == _BITFIELDS and bits == 32):
        raise ValueError(f"The picture has the compression {compression}. {_SAVE_AS}")
    if bits > 8:
        return width, height, bits, 0, compression
    colors = used or 1 << bits
    if colors > 1 << bits:
        raise ValueError(f"The picture has {colors} colors. With {bits} bits it has fewer.")
    return width, height, bits, colors, compression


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
    """Return width, height, pixels and alpha of a DIB whose rows start at the byte *start*.

    Alpha has one byte for each pixel. It is None if the picture has no alpha.
    """
    width, height, bits, colors, compression = _read_header(dib)
    _check_size(width, abs(height))
    size, rows = _row_size(width, bits), abs(height)
    if start < _FIELDS.unpack_from(dib)[0]:
        raise ValueError("The picture says that its pixels start inside its header.")
    if start + size * rows > len(dib):
        raise ValueError("The picture ends inside its pixels.")
    order = range(rows) if height < 0 else range(rows - 1, -1, -1)
    used = (width * bits + 7) // 8
    data = b"".join(dib[start + n * size : start + n * size + used] for n in order)
    if bits <= 8:
        at = _FIELDS.unpack_from(dib)[0]
        table = [
            (dib[n + 2], dib[n + 1], dib[n]) for n in range(at, min(at + 4 * colors, start), 4)
        ]
        return width, rows, _apply_palette(_unpack(data, width, rows, bits), table), None
    step = bits // 8
    pixels = bytearray(3 * width * rows)
    for part in range(3):
        pixels[part::3] = data[2 - part :: step]
    if bits == 24:
        return width, rows, bytes(pixels), None
    alpha = _alpha_of(dib, data[3::4], compression)
    return width, rows, bytes(pixels), alpha


def _alpha_of(dib: bytes, fourth: bytes, compression: int) -> bytes | None:
    """Return *fourth*, the fourth bytes of the pixels of a 32-bit DIB, if they are its alpha."""
    if compression == _BITFIELDS:
        if dib[_HEADER : _HEADER + len(_MASKS)] != _MASKS:
            raise ValueError(f"The picture has unusual masks for its colors. {_SAVE_AS}")
        header = _FIELDS.unpack_from(dib)[0]
        if header >= 56:
            mask = struct.unpack_from("<I", dib, 52)[0]
            if mask == _ALPHA_MASK:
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
    if len(data) < 14:
        raise ValueError("The BMP is cut off.")
    return _decode_dib(data[14:], struct.unpack_from("<I", data, 10)[0] - 14)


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
    """Return the contents of the chunks of a PNG by their type. Join those of one type."""
    chunks: dict[bytes, bytearray] = {}
    pos = len(_PNG)
    while b"IEND" not in chunks:
        if pos + 12 > len(data):
            raise ValueError("The PNG is cut off.")
        size = struct.unpack_from(">I", data, pos)[0]
        kind, end = data[pos + 4 : pos + 8], pos + 8 + size
        if end + 4 > len(data):
            raise ValueError("The PNG is cut off.")
        if zlib.crc32(data[pos + 4 : end]) != struct.unpack_from(">I", data, end)[0]:
            raise ValueError(f"The PNG is damaged. The checksum at byte {end} is wrong.")
        # The first letter of a chunk that a reader must know is a capital.
        if kind == b"acTL" or (kind[:1].isupper() and kind not in _PNG_KINDS):
            raise ValueError(
                f"The PNG has a {kind.decode('latin-1')} part. Save it as a plain PNG."
            )
        chunks.setdefault(kind, bytearray()).extend(data[pos + 8 : end])
        pos = end + 4
    return {kind: bytes(content) for kind, content in chunks.items()}


_PNG_KINDS = (b"IHDR", b"PLTE", b"IDAT", b"IEND")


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


def _decode_png(data: bytes) -> tuple[int, int, bytes, bytes | None]:
    """Return width, height, pixels and alpha of a PNG. Alpha is None if the PNG has none."""
    chunks = _png_chunks(data)
    header = chunks.get(b"IHDR", b"")
    if len(header) != 13:
        raise ValueError("The PNG has no valid header.")
    width, height, bits, kind, _, _, interlaced = struct.unpack(">IIBBBBB", header)
    _check_size(width, height)
    if bits == 16:
        raise ValueError("The PNG has 16 bits for each color. Save it with 8 bits.")
    if kind not in _CHANNELS or bits not in ((1, 2, 4, 8) if kind in (0, 3) else (8,)):
        raise ValueError(f"The PNG is damaged. It has the color type {kind} with {bits} bits.")
    if interlaced:
        raise ValueError("The PNG is interlaced. Save it without interlacing.")
    channels = _CHANNELS[kind]
    size = (width * channels * bits + 7) // 8
    needed = (size + 1) * height
    try:
        # The limit protects against a small file that expands to a very large one.
        raw = zlib.decompressobj().decompress(chunks.get(b"IDAT", b""), needed)
    except zlib.error as error:
        raise ValueError(f"The PNG is damaged. {error}") from None
    if len(raw) != needed:
        raise ValueError("The PNG ends inside its pixels.")
    samples = _unpack(
        _unfilter(raw, size, height, max(1, channels * bits // 8)), width * channels, height, bits
    )
    clear = chunks.get(b"tRNS")
    if kind == 3:
        colors = chunks.get(b"PLTE", b"")
        table = [(colors[n], colors[n + 1], colors[n + 2]) for n in range(0, len(colors) - 2, 3)]
        alpha = None if clear is None else samples.translate(clear[:256].ljust(256, b"\xff"))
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
    # One color is transparent. It has 16 bits for each part, also in a file with fewer.
    if len(clear) != 2 * channels:
        raise ValueError("The PNG is damaged. Its transparent color is not valid.")
    parts = struct.unpack(f">{channels}H", clear)
    if channels == 1:
        mark = bytes(0 if n == parts[0] else 255 for n in range(256))
        return width, height, bytes(pixels), samples.translate(mark)
    found = zip(pixels[0::3], pixels[1::3], pixels[2::3], strict=True)
    return width, height, bytes(pixels), bytes(0 if color == parts else 255 for color in found)


# ---------------------------------------------------------------- files


def _unused_color(pixels: bytes) -> Color:
    """Return a color that no pixel has. Prefer a strong pink, which few pictures have."""
    used = set(zip(pixels[0::3], pixels[1::3], pixels[2::3], strict=True))
    # A picture has at most MAX_SIDE * MAX_SIDE colors, which is a quarter of these.
    return next(
        (red, green, blue)
        for green, red, blue in product(range(256), range(255, -1, -1), range(255, -1, -1))
        if (red, green, blue) not in used
    )


def decode_picture(data: bytes, *, background: Color | None = None) -> Picture:
    """Return the picture in *data*, the bytes of a PNG or BMP file.

    This function never changes the size, and it changes a color only if you pass *background*.
    It accepts:

    - A PNG with up to 8 bits for each color, not interlaced and not animated.
    - A BMP with 1, 4, 8, 24 or 32 bits for each pixel, not compressed.

    Each side has 1 to 2048 pixels.

    An object of C-more either draws a pixel or leaves it out. If each pixel of the file is
    either opaque or fully transparent, the transparent ones get a color that no other pixel has,
    and `Picture.transparent` is that color. If a pixel is partly transparent, pass *background*,
    the color behind the picture. Then the picture is mixed with that color and nothing of it is
    transparent.

    The color profile and the gamma value of a file are ignored.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The file is not one of those above, or it is damaged, or a pixel is partly
            transparent and *background* is None.
    """
    if not isinstance(data, bytes):
        raise TypeError(f"Pass the file as bytes, not as {type(data).__name__}.")
    if background is not None:
        _check_color("background", background)
    if data.startswith(_PNG):
        width, height, pixels, alpha = _decode_png(data)
    elif data.startswith(_BMP):
        width, height, pixels, alpha = _decode_bmp(data)
    else:
        raise ValueError("The file is not a PNG and not a BMP. Save the picture as a PNG.")
    levels = {255} if alpha is None else set(alpha)
    if alpha is None or levels == {255}:
        return Picture(width, height, pixels)
    result = bytearray(pixels)
    if background is not None:
        for part, behind in enumerate(background):
            result[part::3] = bytes(
                (color * a + behind * (255 - a) + 127) // 255
                for color, a in zip(pixels[part::3], alpha, strict=True)
            )
        return Picture(width, height, bytes(result))
    if not levels <= {0, 255}:
        raise ValueError(
            "Some pixels of the picture are partly transparent, and C-more cannot draw them. "
            "Pass background=(red, green, blue), the color behind the picture."
        )
    clear = _unused_color(pixels)
    for part, value in enumerate(clear):
        result[part::3] = bytes(
            color if a else value for color, a in zip(pixels[part::3], alpha, strict=True)
        )
    return Picture(width, height, bytes(result), clear)


def read_picture(path: str | Path, *, background: Color | None = None) -> Picture:
    """Return the picture in the PNG or BMP file *path*, as `decode_picture` does.

    Raises:
        OSError: The file cannot be read.
        ValueError: `decode_picture` refuses the file. The message names the file.
    """
    path = Path(path)
    data = path.read_bytes()
    try:
        return decode_picture(data, background=background)
    except ValueError as error:
        raise ValueError(f"{path.name!r}: {error}") from None
