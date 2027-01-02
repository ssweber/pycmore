"""The shapes that the SVG preview of the objects is made of.

`draw_control` draws the frame, the label and the text of a control. A type with another look
overrides `StyledObject.draw` and adds its own elements to the `Canvas`.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import cache, lru_cache, partial
from typing import TYPE_CHECKING, Self

from ._font_widths import UNITS, FontWidths, drawn, font_widths
from ._fonts import SIZES, Font, cell, fonts_for, missing_characters
from ._images import Picture, data_address, drawn_size
from ._rect import Rect
from ._schema import Alignment, Frame, LabelAlignment, LabelPosition
from ._shapes import (
    EA9_FRAMES,
    FRAMES,
    MICRO_FRAMES,
    MICRO_GROOVE,
    Box,
    Sides,
    decimal,
    fill_elements,
    hex_color,
    rect_element,
    shade,
    side_elements,
    stroke_element,
)
from ._values import word_list

if TYPE_CHECKING:
    from ._object import Caption, Label, ValueStyle

FRAME_NONE, FRAME_SIMPLE, FRAME_3D, FRAME_DOUBLE = 0, 16, 25, 18

# How far each frame of C-more 9.03 moves the text away from the side of the object, in pixels. The second
# number counts only for a lamp or a display. Their text is in a groove, which is one pixel wider at the
# right and at the bottom. The third is that of `narrow_depth`. C-more 9.03 was observed to use these depths.
# `text_edges` adds them up.
_DEPTHS = {
    Frame.NONE: (0, 0, 0),
    Frame.SIMPLE: (0, 0, 0),
    Frame.DEFAULT: (4, 1, 3),
    Frame.THREE_D_1: (8, 1, 7),
    Frame.THREE_D_2: (8, 1, 7),
    Frame.THREE_D_3: (4, 4, 3),
    Frame.THREE_D_4: (4, 0, 3),
    Frame.THREE_D_5: (4, 1, 3),
    Frame.THREE_D_6: (4, 1, 3),
    Frame.AQUA: (4, 5, 4),
    Frame.BLACK: (4, 3, 4),
    Frame.CLASSIC: (4, 5, 4),
    Frame.CLASSIC_2: (3, 4, 3),
    Frame.GRAY_1: (3, 3, 3),
    Frame.GRAY_2: (2, 3, 2),
    Frame.GRAY_3: (4, 3, 4),
    Frame.GRAY_4: (4, 3, 4),
    Frame.GRAY_5: (4, 3, 4),
    Frame.GREEN: (4, 3, 4),
}
# What each frame of EA1-PGM 4.51 takes from the width and from the height, for both sides together. In a
# lamp or a display, each frame but None takes `_MICRO_GROOVE` more. EA1-PGM calls these frames None, Theme,
# Line, Button-2 and Button-3. pycmore writes no other frame for C-more Micro.
_MICRO_DEPTHS = {
    Frame.NONE: 0,
    Frame.DEFAULT: 6,
    Frame.SIMPLE: 2,
    Frame.THREE_D_1: 5,
    Frame.THREE_D_3: 8,
}
_MICRO_GROOVE = 4
MICRO_LABEL_REST = 4
"""The *rest* of `micro_label_lines` for most types."""

# The preview uses these for a color or a font that is None. The editor's defaults are not known.
_TEXT = 0  # black
LIGHT_GRAY = 13  # light gray, for a button, a lamp and a label
WHITE = 15  # white, for a numeric entry and a numeric display
DEFAULT_FONT = Font("Arial", 12)

PAD = 3  # The pixels between a text and the side of its box that it is aligned with.
# The same pixels for the text and the label of a control, which `add_text` gets the real room of: at the left and at
# the right, at the top, and at the bottom. They come from pictures of the three simulators. The second ones are for the
# EA9 editor 6.80 and for C-more Micro 4.51.
_PADS, _PADS_OLDER = (0, 1, 2), (1, 2, 1)
_NAMED = 3  # The number of characters, and of other fonts, that `font_flaw` names.
_STRIP = 16  # The smallest height of a label strip.
_STANDARD_STRIP = 17  # The height of the strip of a label with one line in Arial 12.

# The height of a line in each font of C-more 9.03, in font sizes.
_LINES = {
    "Arial": 1.15,
    "Arial Black": 1.41,
    "Comic Sans MS": 1.39,
    "Courier New": 1.13,
    "Georgia": 1.14,
    "Impact": 1.22,
    "Kino MT": 1.13,
    "Tahoma": 1.21,
    "Times New Roman": 1.15,
    "Trebuchet MS": 1.16,
    "Verdana": 1.22,
}
# The parts of a line in font sizes, from the font files: above the baseline, below it, and how far the
# lowest digit goes below it.
_LINE_PARTS = {
    "Arial": (0.9053, 0.2119, 0.013),
    "Arial Black": (1.1006, 0.3096, 0.013),
    "Comic Sans MS": (1.1021, 0.2915, 0.047),
    "Courier New": (0.8325, 0.3003, 0.016),
    "Georgia": (0.917, 0.2192, 0.184),
    "Impact": (1.0088, 0.2109, 0.017),
    "Kino MT": (0.895, 0.2373, 0.004),
    "Tahoma": (1.0005, 0.2065, 0.018),
    "Times New Roman": (0.8911, 0.2163, 0.015),
    "Trebuchet MS": (0.939, 0.2222, 0.015),
    "Verdana": (1.0054, 0.21, 0.017),
}
# The characters whose width pycmore knows for a C-more Micro: those of Latin-1, and some that labels often have.
_MICRO_CHARACTERS = [
    *map(chr, (*range(32, 127), *range(160, 256))),
    *"–—‘’“”„•…€™ΩμΔ≤≥≠≈√∞łŁđıœŒďľť",
]
# In thousandths of the font size, because the Arial of C-more 9.03 does not have them or has another width.
_MICRO_WIDTHS = {"·": 333, "←": 1000, "→": 1000, "↑": 500, "↓": 500}
# The height of a line of Arial in Windows for each of `SIZES`: regular, then bold. EA1-PGM uses it.
_WINDOWS_LINES = (
    (14, 15, 16, 17, 18, 22, 24, 27, 32, 33, 36, 40, 42, 49, 55, 60, 72, 89, 107),
    (14, 15, 16, 18, 19, 22, 24, 29, 32, 34, 37, 41, 44, 51, 56, 62, 75, 93, 111),
)
# The widths of a digit, of "-", of "." or ",", and of "%" in thousandths of the font size, from the font
# files: first in the regular font, then in the bold one. Each includes the italic. For a digit it is the
# widest one. The fonts with equally wide characters are not here, because `Lines.width` has their widths.
_NUMBER_WIDTHS = {
    "Arial": ((556.2, 333.1, 278, 889.2), (556.2, 333.1, 278, 889.2)),
    "Arial Black": ((667, 334, 334, 1000), (667, 334, 334, 1000)),
    "Comic Sans MS": ((611, 417, 277, 821), (611, 611, 434, 821)),
    "Georgia": ((614, 375, 270, 818), (702, 379, 329, 880)),
    "Impact": ((542, 295, 185, 693), (542, 295, 185, 693)),
    "Kino MT": ((594, 219, 250, 834), (594, 219, 250, 834)),
    "Tahoma": ((546, 364, 303, 977), (637, 432, 313, 1199)),
    "Times New Roman": ((500, 334, 250, 834), (500, 334, 250, 1000)),
    "Trebuchet MS": ((525, 368, 368, 601), (586, 368, 368, 733)),
    "Verdana": ((636, 455, 364, 1077), (711, 480, 362, 1272)),
}
# The fonts of `_NUMBER_WIDTHS` that have no file for bold. Windows draws each bold character a pixel wider.
_NO_BOLD_FILE = {"Arial Black", "Impact", "Kino MT"}
# The width of the characters 32 to 126 in the widest of these fonts, and of some characters of units.
_WIDEST = dict(
    zip(
        map(chr, range(32, 127)),
        map(
            int,
            "434 403 588 868 711 1272 890 434 544 544 711 868 434 611 434 690 "
            "711 711 711 711 711 711 711 711 711 711 455 455 868 868 868 617 "
            "1011 778 778 778 834 723 672 834 914 547 667 834 686 1034 847 851 "
            "733 877 798 723 723 834 778 1129 809 778 723 544 690 544 868 711 "
            "711 668 700 667 700 667 509 700 713 366 404 671 355 1059 713 687 "
            "700 700 534 611 472 713 650 980 669 670 597 711 637 711 868".split(),
        ),
        strict=True,
    )
)
_WIDEST |= {"°": 611, "²": 655, "³": 655, "µ": 722, "±": 868, "€": 716, "Ω": 960}


def _fixed_width(name: str, char: str) -> float | None:
    """Return the width of *char* in a font whose characters are equally wide, or None.

    The width is in thousandths of the font size.
    """
    if (pixels := cell(name)) is not None:
        if pixels[1] == 6 and (char == " " or char > "~"):
            # In the three smallest fonts, only the letters with accents, ¡ and ¿ are wide.
            return 1000 if char == "\xa1" or "\xbf" <= char <= "\xff" else 500
        return 1000 * pixels[0] / pixels[1]
    if name.startswith("DSEG"):
        # A point has no width, because it is drawn into the digit before it.
        return {" ": 200, ":": 200, ".": 0}.get(char, 816)
    return None


# XML 1.0 does not allow these characters, or advises against them.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]")
_NEW_LINE = re.compile("\r\n|\r|\n")


def clean(text: str) -> str:
    """Return *text* as XML content or as an attribute value in double quotes."""
    text = _NOT_XML.sub("\ufffd", text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return text.replace('"', "&quot;").replace("\r", " ").replace("\n", " ")


# The ring of a round button and that of a round lamp. C-more 9.03 draws the same ring in every frame but
# None.
_BUTTON_RING = ((1, -0.57), (2, -0.5), (1, -0.57), (1, -0.2), (1, -0.05))
_LAMP_RING = ((1, 0), (1, 2 / 3), (3, 1 / 3), (1, 0.1))


def circle_elements(
    box: Box,
    color: int,
    frame: int | None,
    *,
    lamp: bool = False,
    effect: int | None = None,
    pale: bool = False,
) -> list[str]:
    """Return the largest circle that C-more 9.03 draws in *box*, filled with *color*.

    One pixel around it stays free. *frame* is the frame of the object, and *lamp* is True for a lamp. *effect* and
    *pale* are those of `fill_elements`.
    """
    x, y = decimal(box.x + box.width / 2), decimal(box.y + box.height / 2)
    radius = max(min(box.width, box.height) / 2 - 1, 0)
    rings, extra = (_LAMP_RING if lamp else _BUTTON_RING) if frame else (), ""
    if frame is None:
        extra = ' stroke="#808080"'
    result = []
    for width, factor in (*rings, (0, 0)):
        result.append(
            f'<circle cx="{x}" cy="{y}" r="{decimal(max(radius, 0))}" fill="{shade(color, factor)}"{extra}/>'
        )
        radius -= width
    if effect:
        side = min(box.width, box.height)
        square = Box(box.x + (box.width - side) // 2, box.y + (box.height - side) // 2, side, side)
        # The effect covers the innermost lines of the ring, except on an EA9 panel.
        edge = (6 if pale else 3 if lamp else 4) if frame else 1
        result += fill_elements(square, color, effect, pale=pale, ellipse=edge)
    return result


def _ellipse_elements(
    box: Box, color: int, frame: int | None, *, lamp: bool, effect: int | None
) -> list[str]:
    """Return the ellipse that EA1-PGM 4.51 draws in *box*, filled with *color* and with the fill effect *effect*."""
    lines = [(0.5, "#000000"), (1.5, "#ffffff"), (2.5, "#000000")] if lamp else [(0.5, "#000000")]
    result, lines = [], lines if frame else [(2.5, "#000000")]
    for depth, stroke in lines:
        across, down = (decimal(max(side / 2 - depth, 0)) for side in (box.width, box.height))
        result.append(
            f'<ellipse cx="{decimal(box.x + box.width / 2)}" cy="{decimal(box.y + box.height / 2)}" '
            f'rx="{across}" ry="{down}" fill="{hex_color(color)}" stroke="{stroke}"/>'
        )
    if effect:
        result += fill_elements(box, color, effect, pale=True, ellipse=math.ceil(lines[-1][0]))
    return result


def _simple_face(box: Box, color: int, effect: int | None, *, pale: bool) -> list[str]:
    """Return the face of the Simple frame: a dark edge, and a shade along the bottom.

    *effect* and *pale* are those of `fill_elements`. The edge and the shade lie over the fill effect.
    """
    result = fill_elements(box, color, effect, pale=pale)
    edge = shade(color, -0.5)
    result.append(rect_element(Box(box.x, box.y, box.width, min(1, box.height)), edge))
    result.append(rect_element(Box(box.x, box.y, min(1, box.width), box.height), edge))
    result.append(rect_element(Box(box.right - 1, box.y, min(1, box.width), box.height), edge))
    return result + _bottom_shade(box, color)


def _bottom_shade(box: Box, color: int) -> list[str]:
    """Return the shade along the bottom of a box with *color* in the Simple frame, if it has room for it."""
    factors = (-0.05, -0.125, -0.2, -0.25, -1 / 3)
    if box.height < 4 * len(factors):
        return []
    return [
        rect_element(Box(box.x, box.bottom - 2 * n, box.width, 2), shade(color, factor))
        for n, factor in zip(range(len(factors), 0, -1), factors, strict=True)
    ]


def _framed(
    box: Box, color: int, effect: int | None, sides: Sides, depth: int, *, pale: bool
) -> list[str]:
    """Return *box* filled with *color* and with the fill effect *effect*, with *sides* along its edges.

    *depth* is how far the frame moves a text from the side. An effect with a shape of its own starts there, and the
    innermost lines of some frames lie over it. *pale* is that of `fill_elements`.
    """
    if min(box.width, box.height) < 2 * sides.depth:
        return [rect_element(box, hex_color(color)), stroke_element(box, shade(color, -0.5))]
    inner = box.inset(depth, depth, depth, depth)
    result = fill_elements(box, color, effect, pale=pale, inner=inner)
    return result + side_elements(box, color, sides)


def _micro_sides(box: Box, sides: Sides) -> list[str]:
    """Return *sides* of C-more Micro along the edges of *box*, or a black line if *box* has no room for them."""
    if min(box.width, box.height) < 2 * sides.depth:
        return [stroke_element(box, "#000000")] if min(box.width, box.height) > 0 else []
    return side_elements(box, 0, sides)


@dataclass(frozen=True)
class Lines:
    """The lines of a text with the font that they are in."""

    lines: tuple[str, ...]
    font: Font
    kerned: bool = True
    """False for a static text. C-more 9.03 then does not move letters such as "To" closer together."""

    @property
    def size(self) -> int:
        """The font size in pixels.

        `drawn` has the rule of C-more 9.03. A KOYO font has the height that is in its name.
        """
        if (pixels := cell(self.font.name)) is not None:
            return pixels[1]
        return drawn(self._name, self._style, self.font.size)[0]

    @property
    def line_height(self) -> int:
        name = self.font.name
        if cell(name) is not None:
            return self.size
        line = 1.09 if name.startswith("DSEG") else _LINES[self._name]
        return int(self.size * line + 0.5)

    @property
    def digit_height(self) -> int:
        """The height of a line in C-more 9.03, down to the lowest pixel of its digits.

        It can be too large. It was too small only for Courier New with 9 points, by one faint row. In
        most fonts the lowest row is faint, and a digit with a flat foot, such as 1, does not have it.
        """
        return self._height_of(0, 2)

    @property
    def label_height(self) -> int:
        """The height of a line of a label in C-more 9.03. It can be too large, but not too small."""
        return self._height_of(0, 1)

    def _height_of(self, *parts: int) -> int:
        """Return the height of these *parts* of `_LINE_PARTS`, or of a line in a font that is not there."""
        row = _LINE_PARTS.get(self.font.name)
        if row is None:
            return self.line_height
        # C-more rounds each part up, from 1/64 of a pixel.
        return sum(math.ceil(round(self.size * row[part] * 64) / 64) for part in parts)

    @property
    def micro_height(self) -> int:
        """The height of a line in EA1-PGM 4.51. It can be too large, but not too small.

        EA1-PGM shows no number if the object has less room than a line.
        """
        name, points = self.font.name, self.font.size
        if name != "Arial":
            return self.line_height
        if points in SIZES:
            italic = self.font.italic * (2 if points > 40 else 1)
            return _WINDOWS_LINES[self.font.bold][SIZES.index(points)] + italic
        return math.ceil(round(points * 4 / 3) * 1.15) + 2

    @property
    def ea9_height(self) -> int:
        """The height of a line in the simulator of the EA9 editor 6.80. It can be up to three pixels too large.

        With less room than a line, the simulator shows nothing.
        """
        return self.micro_height + (1 if self.font.name == "Arial" else 2)

    @property
    def _name(self) -> str:
        """The name of the font, or Arial for one that C-more does not ship."""
        name = self.font.name
        return name if name in _LINES or name.startswith("DSEG") else "Arial"

    # `StyledObject.round_size` asks for the same parts of a line again and again.
    @lru_cache(maxsize=4096)  # noqa: B019
    def width(self, line: str, *, micro: bool = False) -> tuple[float, float]:
        """Return the width of *line* in pixels, and that of its characters whose width is only estimated.

        *micro* is for EA1-PGM. It draws with the fonts of Windows, so the width is then an estimate.
        """
        name, size = self.font.name, self.size
        if _fixed_width(name, "0") is not None:
            koyo = cell(name) is not None
            last = "\xff" if koyo else "~"
            # Windows draws each character of a bold KOYO font one pixel wider, because there is no file for bold.
            more = int(koyo and self.font.bold)
            fixed = [
                ((_fixed_width(name, char) or 0) * size / 1000 + more, char <= last)
                for char in line
            ]
            return sum(part for part, _ in fixed), sum(part for part, sure in fixed if not sure)
        if micro:
            return self._micro_width(line)
        table = font_widths(name, self._style) or font_widths("Arial", self._style)
        assert table is not None
        # C-more draws a letter and the accent after it as one letter, if the font has that.
        if any(map(unicodedata.combining, line)):
            line = unicodedata.normalize("NFC", line)
        units = [table.widths.get(char) for char in line]
        spacing = drawn(name, self._style, self.font.size)[1]
        moves = table.moves(line, size) if self.kerned else [0] * len(line)
        parts = []
        for char, n, move in zip(line, units, moves, strict=True):
            # In 1/64 of a pixel. Qt rounds the spacing toward zero.
            part = int(self._estimate(char, table) * 64) if n is None else n * size * 64 // UNITS
            part += move
            parts.append((part + int((spacing - 100) * part / 100)) / 64)
        total = sum(parts)
        if name != self._name:
            return total, total
        return total, sum(part for part, n in zip(parts, units, strict=True) if n is None)

    def _micro_width(self, line: str) -> tuple[float, float]:
        """Return what `width` returns for EA1-PGM. `number_width` uses it for the fonts of C-more 9.03 too."""
        table = _micro_widths(self._name, self.font.bold)
        known = unknown = 0
        for char in line:
            # An accent does not change the width of most letters. A Vietnamese letter with a horn can be wider.
            letter = unicodedata.normalize("NFD", char)[0]
            if part := table.get(char) or table.get(letter):
                known += part
            elif not unicodedata.combining(char):
                unknown += 1000 if unicodedata.east_asian_width(char) in "WF" else 600
        return (known + unknown) * self.size / 1000, unknown * self.size / 1000

    @property
    def _style(self) -> int:
        """The style of the font as `font_widths` accepts it."""
        return self.font.bold + 2 * self.font.italic

    def _estimate(self, char: str, table: FontWidths) -> float:
        """Return about how many pixels wide *char* is, if *table* does not have it."""
        if unicodedata.combining(char):
            return 0
        # Most accents do not change the width of a letter.
        letter = table.widths.get(unicodedata.normalize("NFD", char)[0])
        if letter is not None:
            return letter * self.size / UNITS
        return self.size * (1 if unicodedata.east_asian_width(char) in "WF" else 0.6)

    def free_width(self, *, micro: bool = False) -> int:
        """Return the width of an object that shows each line on one line, with 3 pixels on each side."""
        return max(int(self.width(line, micro=micro)[0]) for line in self.lines) + 7

    def text_width(self, line: str, *, micro: bool, tight: bool = False) -> tuple[float, float]:
        """Return the estimated width of *line*, and the least that C-more can need for it.

        For C-more 9.03, the two are the same whole number if the font has every character of *line*. C-more
        breaks the line in a room with fewer pixels than that.

        *tight* is for a text in a circle on a C-more Micro, which often has just enough room. The least is then
        the estimate.
        """
        width, unknown = self.width(line, micro=micro)
        if micro and cell(self.font.name) is None:
            factor = round(self.font.size * 4 / 3) / self.size
            width, unknown = width * factor, unknown * factor
        known = width - unknown
        if not micro:
            return int(width + 0.5), int(known + unknown / 1.25 + 0.5)
        # EA1-PGM rounds the width of each character. Those of a KOYO font are whole pixels already.
        exact = tight or cell(self.font.name) is not None
        return width, known / (1 if exact else 1.1) + unknown / 1.25

    def text_height(self, *, micro: bool, tight: bool = False, ea9: bool = False) -> int:
        """Return the least height that shows each line whole. The descent of the last can be cut.

        *tight* is that of `text_width`. The result is then at most one pixel too small for C-more 9.03, not
        two. With *ea9*, it is at least `ea9_height`.
        """
        if ea9:
            return max(self.text_height(micro=micro, tight=tight), self.ea9_height)
        # An empty line at the end can be cut too.
        count = max((n for n, line in enumerate(self.lines, 1) if line.strip()), default=1)
        if tight and not micro and count > 1:
            return self.line_height * (count - 1) + self._height_of(0) + 1
        if not micro:
            return self.label_height * (count - 1) + self._height_of(0)
        # EA1-PGM shows the first line also if a part of it has no room, but no other line.
        return self.micro_height * count - (self._height_of(1) + 1 if count == 1 else 0)

    def wrapped(
        self, room: int, *, micro: bool, strict: bool = False, tight: bool = False
    ) -> tuple[Lines, str | None]:
        """Return the lines as C-more breaks them in *room* pixels, and the first word that it breaks.

        C-more 9.03 and EA1-PGM break a line at a space, and leave out the spaces there. They break a
        word only if it is too wide for a line of its own, and then after any letter. A hyphen and a
        no-break space do not count as a space. Spaces at the start can fill a line, and spaces at the end never do. *strict* is
        `Canvas.strict`, and *tight* is that of `text_width`.
        """

        def fits(text: str) -> bool:
            return self.text_width(text, micro=micro, tight=tight)[not strict] <= room

        lines, broken = [], None
        for rest in self.lines:
            while len(rest.strip()) > 1 and not fits(rest.rstrip()):
                end = next((n for n in range(len(rest) - 1, 1, -1) if fits(rest[:n])), 1)
                space, word = rest.rfind(" ", 0, end + 1), rest.lstrip(" ").split(" ")[0]
                if space > 0:
                    end = space
                elif not fits(word) and not _breaks_anywhere(word):
                    broken = broken or word
                lines.append(rest[:end])
                rest = rest[end:].lstrip(" ")
            lines.append(rest)
        return replace(self, lines=tuple(lines)), broken

    def word_width(self, *, micro: bool) -> int:
        """Return the least room in which `wrapped` breaks no word, also if it gets ``strict=True``."""
        parts: list[str] = []
        for line in self.lines:
            for word in line.split(" "):
                parts += word if _breaks_anywhere(word) else [word]
        return max(math.ceil(self.text_width(part, micro=micro)[0]) for part in parts)

    def number_width(self, number: str, *, micro: bool, ea9: bool = False) -> int:
        """Return the pixels that *number*, with its prefix and suffix, needs at most.

        *micro* is for EA1-PGM 4.51. It rounds a font size to the nearest pixel. *ea9* is for an EA9 panel.
        """
        # The result can be too large, but never too small. C-more 9.03 draws some fonts with less space, but
        # that does not count here. A character whose width in this font is not
        # known counts as wide as in the widest font, or as two font sizes if it is not in `_WIDEST`. Only a
        # few characters, such as the Arabic ligatures, are wider than that.
        # Windows draws the characters for EA1-PGM. It gives each one a whole number of pixels, and it can
        # make a letter of Arial some pixels wider than in the font file. It adds a pixel for a bold font
        # that has no file.
        name, bold = self.font.name, self.font.bold
        known, koyo = _NUMBER_WIDTHS.get(name), cell(name) is not None
        size = self.size if koyo or not micro else round(self.font.size * 4 / 3)
        total: float = 0
        # The simulator of the EA9 editor gives each character a whole number of pixels, and drops the last digit
        # of a number that is wider than its room.
        # A letter can be a pixel wider than in the font file.
        rounded = int(any(char not in "0123456789-.," for char in number))
        for char in number:
            key = "0" if "0" <= char <= "9" else char.replace(",", ".")
            if known and key in "0-.%":
                part = known[bold]["0-.%".index(key)]
            elif " " <= char <= ("\xff" if koyo else "~") and (known is None or name == "Arial"):
                part = self.width(char, micro=True)[0] / self.size * 1000 + 0.2
            else:
                part = 2000 if koyo else _WIDEST.get(char, 2000)
            pixels = part * size / 1000
            rounded += int(part * self.font.size * 4 / 3000 + 0.5)
            rounded += self.font.bold and name in _NO_BOLD_FILE
            if micro:
                # `width` has the pixel of a bold KOYO character already. It is not used for other characters.
                counted = koyo and " " <= char <= "\xff"
                pixels = int(pixels + 0.5) + (bold and known is None and not counted)
                pixels += 0 if koyo or key in "0-." else 2 + size // 24
            total += pixels
        if not micro and not koyo:
            total *= max(drawn(name, self._style, self.font.size)[1], 100) / 100
        return max(math.ceil(total - 1e-6), rounded if ea9 else 0)


@cache
def _micro_widths(name: str, bold: bool) -> dict[str, int]:
    """Return the widths of `_MICRO_CHARACTERS` in thousandths of the size of the font *name*, also in italics."""
    table = font_widths(name, int(bold))
    assert table is not None
    known = {char: units for char in _MICRO_CHARACTERS if (units := table.widths.get(char))}
    return {char: round(units * 1000 / UNITS) for char, units in known.items()} | _MICRO_WIDTHS


def _breaks_anywhere(word: str) -> bool:
    """Return whether *word* has a character of an East Asian script.

    Such a script has no spaces. C-more 9.03 was observed to break a Japanese text after any character.
    """
    return any(unicodedata.east_asian_width(char) in "WF" for char in word)


def text_lines(
    text: str | tuple[str, ...] | None, font: Font | None, *, kerned: bool = True
) -> Lines:
    """Return the lines of *text*. For a text in nine languages, return those of the first.

    *kerned* is that of `Lines`.
    """
    if isinstance(text, tuple):
        text = text[0]
    return Lines(tuple(_NEW_LINE.split(text or "")), font or DEFAULT_FONT, kerned)


class TextFlaw(str):
    """What is wrong with a text. `short` says it without the advice, for a short line."""

    short: str

    def __new__(cls, text: str, short: str = "") -> Self:
        made = super().__new__(cls, text)
        made.short = short
        return made

    @classmethod
    def of(cls, short: str, *others: str) -> Self:
        """Return the flaw with the sentence *short*, which has no period, and the sentences *others* after it."""
        return cls(" ".join([f"{short}.", *others]), short)

    def but(self, text: str) -> Self:
        """Return the flaw with another *text* and the same `short`."""
        return type(self)(text, self.short)


class EmptyFlaw(TextFlaw):
    """What is wrong with a text that the simulator of the EA9 editor may not show at all."""


CAN_BE_EMPTY = "In the simulator of the EA9 editor, such an object can be empty."


class FontFlaw(TextFlaw):
    """What is wrong with a text because of its characters. The other flaws are about its size."""


def size_flaws(flaws: Iterable[str]) -> list[str]:
    """Return the *flaws* that more room or a smaller font can remove."""
    return [flaw for flaw in flaws if not isinstance(flaw, FontFlaw)]


def font_flaw(lines: Lines, *, micro: bool) -> FontFlaw | None:
    """Return which characters C-more shows as an empty box in *lines*, and what helps, or None.

    Return None too for a C-more Micro, because pycmore does not know the characters of its fonts.
    """
    text = "".join(lines.lines)
    if micro or not (missing := missing_characters(lines.font, text)):
        return None
    font = lines.font.name + " bold" * lines.font.bold + " italic" * lines.font.italic
    shown = [
        *map(repr, missing[:_NAMED]),
        *[f"{len(missing) - _NAMED} more"] * (len(missing) > _NAMED),
    ]
    these = "this character" if len(missing) == 1 else "these characters"
    way = "No font of pycmore has all of this text. Use other characters."
    if fonts := fonts_for(lines.font, text)[:_NAMED]:
        way = f"Use {' or '.join(fonts)}, or other characters."
    return FontFlaw.of(
        f"C-more shows an empty box in place of {word_list(shown)}, because {font} does not have {these}",
        way,
    )


def add_text(
    canvas: Canvas,
    content: Lines,
    box: Box,
    color: int,
    alignment: int = Alignment.CENTER,
    flaw: TextFlaw | None = None,
    *,
    checked: bool = False,
    other: str = "use a smaller font",
    room: Box | None = None,
    pads: tuple[int, int, int] = (PAD, PAD, PAD),
) -> None:
    """Draw *content* in *box*, placed as *alignment* says.

    A text is never cut. If *flaw* says what is wrong with it, it gets a red dashed rectangle in the marks of
    *canvas*, which are on top of all objects. A text that is not *checked* yet, such as a number, is checked
    here. *other* is what the user can do then besides a larger object. Every text gets the check of
    `font_flaw` here.

    A text that *alignment* moves to a side goes to that side of *room*, or of *box* without a *room*. *pads* are the
    pixels that stay free there: at the left and at the right, at the top, and at the bottom.
    """
    if not checked:
        size = box.width, box.height
        flaw = fit_text(canvas, content, size, size, share=(0, 0), breaks=False, other=other)[1]
    column, row = alignment % 3, alignment // 3
    height = content.line_height * len(content.lines)
    room, (beside, above, below) = room or box, pads
    top = (room.y + above, box.y + (box.height - height) / 2, room.bottom - below - height)[row]
    if flaw and height > box.height:
        top = box.y
    x = (room.x + beside, box.x + box.width / 2, room.right - beside)[column]
    anchor = ("start", "middle", "end")[column]
    font = content.font
    family = "".join(c for c in font.name if c not in "'\\")
    style = (' font-weight="bold"' if font.bold else "") + (
        ' font-style="italic"' if font.italic else ""
    )
    widest = 0.0
    for index, line in enumerate(content.lines):
        if not line.strip():
            continue
        width, unknown = content.width(line, micro=canvas.micro)
        widest = max(widest, width)
        baseline = top + index * content.line_height + content.line_height / 2
        baseline += 0.36 * content.size
        # A viewer without the font then draws the line at the right width.
        length = ""
        if not unknown:
            length = f' textLength="{decimal(width)}" lengthAdjust="spacingAndGlyphs"'
        canvas.out.append(
            f'<text x="{decimal(x)}" y="{decimal(baseline)}" text-anchor="{anchor}" style="white-space:pre" '
            f"font-family=\"'{clean(family)}', Arial, Helvetica, sans-serif\" "
            f'font-size="{content.size}"{style} fill="{hex_color(color)}"{length}>{clean(line)}</text>'
        )
    for each in filter(None, (flaw, font_flaw(content, micro=canvas.micro))):
        canvas.flag(each, x - widest * column / 2, top, widest, height)


@dataclass(frozen=True)
class Canvas:
    """The elements of a picture. `marks` are on top of the elements of all objects.

    `micro` is True for a picture of a C-more Micro, and `ea9` for one of an EA9 panel.

    `flaws` says what is wrong with each text that has a red mark. The warnings are the same sentences. `way` is what
    they tell the user to do. If it is None, that is a larger object or a shorter text. In `way`, ``{more}`` stands for
    the pixels of width that are missing. `circle_way` is the same for a text in a circle, but not for the label of its
    object.

    If `strict`, a text also counts as wrong if only its estimated width is too large, or if the descent of its last
    line is cut. `move_screens` chooses a font with that. With a `margin`, a text also counts as wrong if it leaves
    fewer pixels than that free inside each edge of its room. ``font="grow"`` uses it, and no user sees that sentence.
    """

    out: list[str] = field(default_factory=list)
    marks: list[str] = field(default_factory=list)
    micro: bool = False
    flaws: list[TextFlaw] = field(default_factory=list)
    way: str | None = None
    circle_way: str | None = None
    strict: bool = False
    margin: int = 0
    ea9: bool = False

    def flag(self, flaw: TextFlaw, x: float, y: float, width: float, height: float) -> None:
        """Add the sentence *flaw* and a red mark at the text that it is about."""
        self.flaws.append(flaw)
        self.marks.append(
            f'<rect x="{decimal(x)}" y="{decimal(y)}" width="{decimal(width)}" height="{decimal(height)}" '
            'fill="none" stroke="#ff0000" stroke-dasharray="3 2"/>'
        )


@dataclass(frozen=True)
class ShownPicture:
    """A picture in the face of an object.

    `stretch` and `keep_ratio` are those of `drawn_size`. The pixels with the color
    `Picture.transparent` are clear. `angle` turns the picture clockwise.
    """

    picture: Picture
    stretch: bool = False
    keep_ratio: bool = False
    alignment: Alignment = Alignment.CENTER
    angle: int = 0


def image_element(box: Box, picture: Picture, place: Box, *, sharp: bool = False) -> str:
    """Return *picture* at *place*, which counts from the corner of *box*, without the parts outside *box*.

    With *sharp*, a picture that is smaller or larger than *place* keeps its colors and gets no mixed ones.
    """
    rendering = 'image-rendering="pixelated" ' if sharp else ""
    return (
        f'<svg x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}">'
        f'<image x="{place.x}" y="{place.y}" width="{place.width}" height="{place.height}" '
        f'preserveAspectRatio="none" {rendering}href="{data_address(picture)}"/></svg>'
    )


def picture_element(box: Box, shown: ShownPicture, *, micro: bool = False) -> str:
    """Return *shown* in *box*, without the parts that do not fit."""
    width, height = drawn_size(
        shown.picture,
        box.width,
        box.height,
        stretch=shown.stretch,
        keep_ratio=shown.keep_ratio,
        cut=not micro,
    )
    column, row = shown.alignment % 3, shown.alignment // 3
    # C-more 9.03 rounds half a pixel toward zero. For a picture that is too large, the number is
    # negative, and `//` would round it away from zero.
    x, y = int((box.width - width) * column / 2), int((box.height - height) * row / 2)
    image = image_element(box, shown.picture, Box(x, y, width, height))
    if not shown.angle:
        return image
    middle = f"{decimal(box.x + box.width / 2)} {decimal(box.y + box.height / 2)}"
    return f'<g transform="rotate({shown.angle} {middle})">{image}</g>'


@dataclass(frozen=True)
class Face:
    """What the preview draws inside the frame of an object, for one state of the bits."""

    lines: Lines
    style: Caption | ValueStyle
    alignment: Alignment | None = None
    empty: int | None = LIGHT_GRAY
    """The back color if `style` has none. None draws no background."""
    sunken: bool = False
    """True if `raised` and `double` have a groove around the face, as on a lamp or a display."""
    unused: frozenset[str] = frozenset()
    """The groups of fields that this state does not use, such as `on`."""
    picture: ShownPicture | None = None
    circle: bool = False
    """True if C-more draws the face as a circle. C-more Micro draws an ellipse."""
    narrow: bool = False
    """True if the frame moves the text as far as `narrow_depth` says."""
    advice: str = "use a smaller font"
    """What the user can do for a value that has no room, besides a larger object."""
    example: Font | None = None
    """The smallest font of the text that C-more shows here, if the preview does not know that text.

    The preview then only checks that one line has room.
    """
    ea9: bool = False
    """True on an EA9 panel. Its simulator showed nothing if a line of the text had too little room.

    Nobody has measured a round object, so `draw_control` ignores this for one.
    """
    label_rest: int | None = MICRO_LABEL_REST
    """The *rest* of `micro_label_lines`, or None if a label of several lines takes only its own lines."""

    @property
    def back(self) -> int | None:
        """The color of the background, or None if there is no background."""
        return self.empty if self.style.back_color is None else self.style.back_color


def box_inside(
    rect: Rect,
    frame: int | None,
    label: Label | None,
    *,
    micro: bool = False,
    rest: int | None = MICRO_LABEL_REST,
) -> Box:
    """Return what the label and the frame around it leave of *rect* for the control.

    A control without a label has all of *rect*. Its frame is then its own edge. *rest* is that of `Face`.
    """
    box = Box(rect.x, rect.y, rect.width, rect.height)
    if label is None:
        return box
    edge = side_of(frame)
    # Below the strip are a black line and a white line. C-more Micro has none in the frame None.
    strip = _strip_in(frame, label, rect.height, micro=micro, rest=rest)
    used = edge + strip + (2 if edge or not micro else 0)
    top, bottom = (edge, used) if label.position == LabelPosition.BOTTOM else (used, edge)
    return box.inset(edge, top, edge, bottom)


def between_sides(box: Box, frame: int | None) -> Box:
    """Return *box* without the sides of the frame type *frame*."""
    depth = side_of(frame)
    return box.inset(depth, depth, depth, depth)


def picture_room(
    rect: Rect, frame: int | None, label: Label | None, *, sunken: bool, micro: bool = False
) -> Box:
    """Return the part of *rect* that C-more 9.03 or EA1-PGM 4.51 gives a picture in *frame*, with *label*.

    *sunken* is that of `Face`. It counts only for C-more 9.03. EA1-PGM draws its default frame if *frame* is None.
    """
    if micro:
        return micro_inside(rect, Frame.DEFAULT if frame is None else frame, label)
    depth, groove, _ = _depths(frame)
    if sunken and groove:
        depth += groove + 1
    box = box_inside(rect, frame, label).inset(depth, depth, depth, depth)
    if label is None:
        return box
    more = 0
    if frame:
        # With some sizes of the font, C-more's strip is higher than `strip_height`.
        lines = text_lines(label.text, label.font)
        more = 1 + max(0, lines.label_height * len(lines.lines) - strip_height(label))
    below = label.position == LabelPosition.BOTTOM
    return box.inset(0, 0 if below else more, 0, more if below else 0)


def side_of(frame: int | None) -> int:
    """Return how wide each side of *frame* is in the layout and in the preview.

    That is one pixel more than C-more 9.03 takes from a text without a label.
    """
    return _depths(frame)[0] + 1 if frame else 0


def _depths(frame: int | None) -> tuple[int, int, int]:
    return _DEPTHS.get(frame or FRAME_NONE, _DEPTHS[Frame.THREE_D_1])


def text_edges(frame: int | None, label: Label | None, *, groove: bool) -> tuple[int, int]:
    """Return what *frame* and *label* take from the width and the height of an object in C-more 9.03.

    The rest is the room of its text. *groove* is True for a lamp, a display or a static
    text. `micro_text_edges` is for C-more Micro.
    """
    side, inner, _ = _depths(frame)
    sides = 2 * side + (2 * inner + (inner > 0) if groove else 0)
    if label is None:
        return sides, sides
    caption = text_lines(label.text, label.font)
    # C-more draws the frame twice: around the object, and around the part without the label. Each side is
    # then one pixel wider. Below the strip are a black line and a white line.
    sides += 2 * (side + 1)
    # In the frames None and Simple, a label below the text takes one pixel more.
    lines = 3 if side == 0 and label.position == LabelPosition.BOTTOM else 2
    return sides, sides + lines + caption.label_height * len(caption.lines) + 1


def narrow_depth(frame: int | None) -> int:
    """Return how far *frame* moves the text of a selector or of a `system_button` from each side.

    C-more 9.03 was observed to leave these texts one pixel more on each side than the text of another button.
    It does so only in the frames that are not colored. Except in a circle, pycmore uses this only for the width,
    because nobody has measured the height.
    """
    return _depths(frame)[2]


def several_lines(label: Label | None) -> bool:
    """Return whether *label* has more than one line in the first language."""
    return label is not None and len(text_lines(label.text, label.font).lines) > 1


def in_languages(label: Label | None) -> list[Label]:
    """Return *label* with only the text of each language, without repeats. Without a label, return no item."""
    if label is None:
        return []
    texts = label.text if isinstance(label.text, tuple) else (label.text,)
    return [replace(label, text=text) for text in dict.fromkeys(texts)]


def micro_label_lines(label: Label, height: int, rest: int = MICRO_LABEL_REST) -> int:
    """Return for how many lines of *label* EA1-PGM 4.51 takes room in an object of *height* pixels.

    One line always gets its room. For several lines, EA1-PGM divides the height into lines of the label. It
    leaves one of them and *rest* pixels for the rest of the object, and the label gets all others, also if it has
    fewer lines. If the result is less than the label has, the operator does not see its last lines.

    The rule comes from the simulator of an EA3-T4CL. Two lines get at most 10, and three at most 19. The most for
    more lines is an assumption.
    """
    caption = text_lines(label.text, label.font)
    count = len(caption.lines)
    if count == 1:
        return 1
    return max(0, min(9 * count - 8, (height - rest) // caption.micro_height - 1))


def micro_text_edges(
    frame: int | None, label: Label | None, *, groove: bool, height: int
) -> tuple[int, int]:
    """Return what *frame* and *label* take from the width and the height of an object in EA1-PGM 4.51.

    The arguments are those of `text_edges`. `micro_label_lines` says what a label takes at *height*. With the
    *height* 0, it takes its own lines.

    EA1-PGM draws its default frame if *frame* is None.
    """
    frame = Frame.DEFAULT if frame is None else frame
    sides = _MICRO_DEPTHS.get(frame, _MICRO_DEPTHS[Frame.THREE_D_3])
    if groove and frame != FRAME_NONE:
        sides += _MICRO_GROOVE
    if label is None:
        return sides, sides
    caption = text_lines(label.text, label.font)
    count = micro_label_lines(label, height) if height else len(caption.lines)
    return sides, sides + caption.micro_height * count


def micro_inside(rect: Rect, frame: int | None, label: Label | None) -> Box:
    """Return the part of *rect* inside *frame* and *label* on a C-more Micro. None is no frame.

    It has the size that `micro_text_edges` leaves, and comes from pictures of the simulator of an EA3-T4CL.
    """
    frame = frame or Frame.NONE
    across, down = micro_text_edges(frame, label, groove=False, height=rect.height)
    sides = across
    # The frame Button-2 has a shadow at the right and at the bottom.
    left = 1 if frame == Frame.THREE_D_1 else sides // 2
    top = left
    if label is not None and label.position != LabelPosition.BOTTOM:
        top += down - sides
        if frame == Frame.NONE:
            top, down = top + 1, down + 1
    return Box(rect.x + left, rect.y + top, max(0, rect.width - across), max(0, rect.height - down))


def edges_of(
    frame: int | None, label: Label | None, groove: bool, height: int, *, micro: bool
) -> tuple[int, int]:
    """Return what `micro_text_edges` or `text_edges` returns."""
    if micro:
        return micro_text_edges(frame, label, groove=groove, height=height)
    return text_edges(frame, label, groove=groove)


def circle_edges(frame: int | None, label: Label | None) -> tuple[int, int]:
    """Return what *frame* and *label* take from the width and the height for a circle in C-more 9.03.

    Without a label, the circle has the whole object in every frame.
    """
    if label is None:
        return 0, 0
    across, down = text_edges(frame, label, groove=False)
    # `text_edges` counts the frame twice. C-more draws it only around the object here.
    twice = 2 * _depths(frame)[0]
    return across - twice, down - twice


def _circle_box(size: tuple[int, int], frame: int | None, label: Label | None) -> Box:
    """Return the part of an object of *size* in which C-more 9.03 centers the circle."""
    (width, height), (across, down) = size, circle_edges(frame, label)
    if label is None:
        return Box(0, 0, width, height)
    edge = _depths(frame)[0] + 1
    top = edge if label.position == LabelPosition.BOTTOM else down - edge
    return Box(edge, top, width - across, height - down)


def frame_depth(frame: int | None) -> int:
    """Return how many pixels each side of *frame* has in C-more 9.03."""
    return _depths(frame)[0]


def circle_room(side: int, depth: int, *, lamp: bool = False) -> int:
    """Return the width and the height that a text has in a circle in C-more 9.03.

    *side* is the smaller side of the part that `circle_elements` gets. The room is a square. *depth* is how
    far the frame moves the text away from each side. So a thick frame makes the room smaller, although
    the circle stays the same. *lamp* is True for a lamp.
    """
    side -= 2 * depth
    return side - 2 * (side // (7 if lamp else 6))


def text_room(
    size: tuple[int, int],
    frame: int | None,
    label: Label | None,
    *,
    groove: bool,
    circle: bool,
    micro: bool,
    narrow: bool = False,
    value: bool = False,
) -> tuple[int, int]:
    """Return the width and the height that the text has in an object of *size*.

    *circle* and *narrow* are those of `Face`. *value* is True for a value from the PLC and for the time. The
    other arguments are those of `edges_of`.
    """
    depth = narrow_depth(frame) if narrow else frame_depth(frame)
    if circle and not micro:
        box = _circle_box(size, frame, label)
        side = circle_room(min(box.width, box.height), depth, lamp=groove)
        return side, side
    used, taken = edges_of(frame, label, groove, size[1], micro=micro)
    used -= 2 * (frame_depth(frame) - depth)
    if groove and label is not None and not (micro or value) and _depths(frame)[1]:
        # C-more 9.03 was observed to give the text of a lamp or a display one pixel less if the object has a label.
        # A number, a string and a clock with a label kept that pixel.
        used += 1
    room = size[0] - used, size[1] - taken
    if not circle:
        return room
    # EA1-PGM moves the text inward by a sixth of the height of the ellipse, on all four sides. It draws its
    # default frame if *frame* is None.
    framed = frame != FRAME_NONE
    line = _MICRO_DEPTHS[Frame.SIMPLE] + (_MICRO_GROOVE if groove else 0) if framed else 0
    inset = (room[1] + line) // 6
    return room[0] - 2 * inset, room[1] - 2 * inset


def _larger_size(
    size: tuple[int, int],
    frame: int | None,
    label: Label | None,
    groove: bool,
    micro: bool,
    narrow: bool,
    wide: int,
    high: int,
) -> tuple[int, int]:
    """Return the least size from *size* on at which a round object has *wide* x *high* pixels for its text.

    The others are arguments of `text_room`.
    """

    def room() -> tuple[int, int]:
        kinds = {"groove": groove, "circle": True, "micro": micro, "narrow": narrow}
        return text_room((width, height), frame, label, **kinds)

    width, height = size
    if micro:
        while room()[1] < high:
            height += 1
        # A higher ellipse has less width for the text.
        return width + max(wide - room()[0], 0), height
    while room()[0] < max(wide, high):
        box = _circle_box((width, height), frame, label)
        width += box.width <= box.height
        height += box.height <= box.width
    return width, height


def fit_text(
    canvas: Canvas,
    lines: Lines,
    room: tuple[int, int],
    size: tuple[int, int],
    *,
    share: tuple[float, float] = (1, 1),
    breaks: bool = True,
    label: bool = False,
    other: str = "",
    grow: Callable[[int, int], tuple[int, int]] | None = None,
    ea9: bool = False,
) -> tuple[Lines, TextFlaw | None]:
    """Return *lines* as C-more breaks them, and what is wrong with them.

    Only this function decides whether C-more shows a text whole. *room* is the width and the height that
    the text has in an object of *size*. If the object grows by one pixel, its text gets *share*, or an
    unknown part if that is 0. Without *breaks*, C-more keeps each line. *label* is True for the label of an
    object. *other* is what the user can do besides a larger object, if that is not a shorter text.

    Pass *grow* for the text of a round object. It returns the size that the object needs for a text. Its
    arguments are the width and the height of that text. *ea9* is that of `Face`.

    A text that C-more shows whole should never count as wrong. So a text can go unnoticed if it is a few
    pixels too high, or a few pixels too wide on a C-more Micro.
    """
    micro = canvas.micro

    # The width that shows each line without a break.
    whole = max((lines.text_width(line, micro=micro)[0] for line in lines.lines), default=0)

    def high_at(wide: int) -> int:
        """Return the height that the text needs in *wide* pixels."""
        text = given.wrapped(wide, micro=micro, tight=tight)[0] if breaks else given
        return text.text_height(micro=micro, tight=tight, ea9=ea9)

    def larger_size() -> str:
        """Return the size that shows the whole text, as the rest of a sentence that starts with "Make it"."""
        wide = room[0]
        if word is not None:
            wide = max(wide, given.word_width(micro=micro) if breaks else math.ceil(whole))
        if grow and not micro:
            # A circle with more width for the text has more height for it too.
            while high_at(wide) > wide:
                wide += 1
        high = max(room[1], high_at(wide))
        if grow:
            width, height = grow(wide, high)
        else:
            missing = wide - room[0], high - room[1]
            if any(more > 0 and not part for more, part in zip(missing, share, strict=True)):
                return "larger"
            width, height = (
                side + math.ceil(more / (part or 1))
                for side, more, part in zip(size, missing, share, strict=True)
            )
        if width > size[0] and height > size[1]:
            return f"at least {width} x {height} pixels"
        return (
            f"at least {width} pixels wide" if width > size[0] else f"at least {height} pixels high"
        )

    def flaw(side: int, what: str, needed: int, shorter: str, *, empty: bool = False) -> TextFlaw:
        way = canvas.way or (canvas.circle_way if grow else None)
        # Fewer digits do not help if a line has no room.
        way = way or f"Make it {larger_size()}, or {(not empty and other) or shorter}"
        if "{more}" in way:
            wider = math.ceil(whole - room[0])
            way = way.replace("{more}", str(wider)) if wider > 0 else "Give the label fewer lines"
        count = len(lines.lines)
        of = f"height for {count} line{'s' * (count > 1)}" if side else "width"
        what = "leaves out a part of its label" if label else what
        has = f"{max(room[side], 0)}{' inside the round shape' if grow else ''}"
        short = f"C-more {what}, which needs {needed} pixels of {of} and has {has}"
        return (
            EmptyFlaw.of(short, CAN_BE_EMPTY, f"{way}.") if empty else TextFlaw.of(short, f"{way}.")
        )

    text = " ".join(filter(None, map(str.strip, lines.lines)))
    if not text:
        return lines, None
    given, tight = lines, grow is not None
    if breaks:
        lines, word = lines.wrapped(room[0], micro=micro, strict=canvas.strict, tight=tight)
        what, shorter = f"breaks the word {word!r}", "use a shorter word or a smaller font"
    else:
        part = not canvas.strict
        wide = [n for n in lines.lines if lines.text_width(n, micro=micro)[part] > room[0]]
        word = max(wide, key=lambda line: lines.width(line)[0], default=None)
        what, shorter = f"has no room for the text {word!r}", "use a shorter text or a smaller font"
    if word is not None:
        width = math.ceil(lines.text_width(word, micro=micro)[0])
        if label:
            shorter = "break the label into lines" if " " in word.strip() else shorter
        return lines, flaw(0, what, width, shorter)
    needed = lines.text_height(micro=micro, tight=tight, ea9=ea9)
    if canvas.strict:
        needed = lines.line_height * len(lines.lines)
    if needed <= room[1]:
        # The lines are those that C-more breaks in the whole room, so the margin holds for what it shows. The
        # width is the full estimate, also on a C-more Micro.
        wide = max(lines.text_width(line, micro=micro)[0] for line in lines.lines)
        high = (lines.micro_height if micro else lines.line_height) * len(lines.lines)
        free = min(room[0] - wide, room[1] - high)
        if canvas.margin and free < 2 * canvas.margin:
            short = f"{text!r} in {lines.font} leaves fewer than {canvas.margin} pixels"
            return lines, TextFlaw.of(short)
        return lines, None
    if ea9 and room[1] < lines.ea9_height:
        what = f"may show nothing of the text {text!r}"
        return lines, flaw(1, what, needed, "use a smaller font", empty=True)
    what = f"{'cuts off' if breaks else 'has no room for'} the text {text!r}"
    shorter = "use a shorter text or a smaller font"
    if label:
        shorter = (
            "give the label fewer lines" if len(lines.lines) > 1 else "use a smaller font for it"
        )
    return lines, flaw(1, what, needed, shorter)


# The simulator of the EA9 editor showed the color of an object with a label if each side of the part inside the outer
# frame had this many pixels. The next smaller size in the pictures was 1 to 6 pixels smaller, and the middle was gray.
_COLORED_FROM: Mapping[int, int] = {
    Frame.THREE_D_1: 33,
    Frame.THREE_D_2: 33,
    Frame.THREE_D_4: 17,
    Frame.AQUA: 29,
    Frame.BLACK: 25,
    Frame.CLASSIC: 29,
    Frame.CLASSIC_2: 23,
    Frame.GRAY_1: 23,
    Frame.GRAY_2: 21,
    Frame.GRAY_3: 25,
    Frame.GRAY_4: 25,
    Frame.GRAY_5: 25,
    Frame.GREEN: 25,
}


def colored_size(frame: int | None, label: Label) -> tuple[int, int] | None:
    """Return the smallest size at which an EA9 panel shows the color of an object with *frame* and *label*.

    In a smaller object, the middle can be gray. C-more draws the frame twice: around the object, and around the part
    without the label. Return None for a frame that never had a gray middle.

    The rule comes from pictures of lamps, buttons, switches and text displays. A round lamp kept its color.
    """
    least = None if frame is None else _COLORED_FROM.get(frame)
    if least is None:
        return None
    caption, sides = text_lines(label.text, label.font), 2 * side_of(frame)
    count = len(caption.lines)
    # Each further line of the label takes 2 pixels more than its own height.
    strip = 5 + caption.label_height * count + 2 * (count - 1)
    return least + sides, least + sides + strip


def frame_growth(frame: int | None) -> int:
    """Return how much more height *frame* takes in C-more 9.03 than the simple frame, with a label.

    C-more draws the frame twice: around the object, and around the part without the label.
    """
    return 4 * _depths(frame)[0]


def drawn_frame(frame: int | None, *, micro: bool) -> int | None:
    """Return the frame whose room the layout counts for *frame*.

    On a C-more Micro, every frame but None counts as the simple one, with 1 pixel on each side. The frames there take
    1 to 4 pixels. `_shapes.MICRO_FRAMES` has what the preview draws.
    """
    return FRAME_SIMPLE if micro and frame else frame


def label_growth(label: Label) -> int:
    """Return how many pixels *label* needs besides the room for a label that a standard size has."""
    return max(0, strip_height(label) - _STANDARD_STRIP)


def _strip_in(
    frame: int | None, label: Label, height: int, *, micro: bool, rest: int | None
) -> int:
    """Return the height of the strip of *label* in *frame*, without the lines below it.

    *height* is that of the object, and *rest* is that of `Face`.
    """
    if micro and rest is not None and several_lines(label):
        line = text_lines(label.text, label.font).micro_height
        # In a frame, the black and the white line are the last two pixels of the label.
        return max(0, line * micro_label_lines(label, height, rest) - (2 if frame else 0))
    if frame or micro:
        return strip_height(label)
    # In the frame None, C-more 9.03 was observed to have 2 pixels more than the lines of the label need.
    lines = text_lines(label.text, label.font)
    return lines.label_height * len(lines.lines) + 2


def strip_height(label: Label) -> int:
    """Return the height of the strip of *label* that has only the lines of the label."""
    caption = text_lines(label.text, label.font)
    return max(_STRIP, caption.line_height * len(caption.lines))


def _aligned_rooms(
    rect: Rect, frame: int | None, label: Label | None, inside: Box, *, groove: bool, micro: bool
) -> tuple[Box, Box]:
    """Return where a text and the label lie if their alignment moves them to a side of their room.

    *inside* is what the frame and the label leave of *rect* in the preview, and *groove* is that of `text_edges`. Only
    the left and the right side of the second box count.
    """
    whole = Box(rect.x, rect.y, rect.width, rect.height)
    if micro:
        inner = micro_inside(rect, Frame.DEFAULT if frame is None else frame, label)
        depth = _MICRO_GROOVE // 2 if groove and frame != FRAME_NONE else 0
        return inner.inset(depth, depth, depth, depth), Box(
            inner.x, rect.y, inner.width, rect.height
        )
    side, inner, _ = _depths(frame)
    depth = side + (inner if groove else 0)
    return inside.inset(depth, depth, depth, depth), whole.inset(side, 0, side, 0)


def _draw_round(
    canvas: Canvas,
    rect: Rect,
    frame: int | None,
    label: Label | None,
    face: Face,
    room: tuple[int, int],
) -> Box:
    """Draw the round *face* on *canvas*, and return the box of its text.

    *room* is what `text_room` returns.
    """
    if canvas.micro:
        inside = box_inside(rect, frame, label, micro=True)
        box = inside
        if label is not None:
            canvas.out.append(rect_element(inside, "#ffffff"))
            box = inside.inset(1, 1, 1, 1)
        if face.back is not None:
            effect = face.style.back_effect
            canvas.out.extend(
                _ellipse_elements(box, face.back, frame, lamp=face.sunken, effect=effect)
            )
    else:
        part = _circle_box((rect.width, rect.height), frame, label)
        box = Box(rect.x + part.x, rect.y + part.y, part.width, part.height)
        if face.back is not None:
            look = {"effect": face.style.back_effect, "pale": canvas.ea9}
            canvas.out.extend(circle_elements(box, face.back, frame, lamp=face.sunken, **look))
    width, height = (max(side, 0) for side in room)
    return Box(box.x + (box.width - width) // 2, box.y + (box.height - height) // 2, width, height)


def draw_control(
    canvas: Canvas,
    rect: Rect,
    frame: int | None,
    label: Label | None,
    face: Face,
    fitted: tuple[Lines, TextFlaw | None] | None = None,
) -> Box:
    """Draw *face* in the frame type *frame*, with *label* above or below it.

    Return the box between the sides of the frame, without the label. *fitted* is what `fit_text` returns. Pass
    it if the text has another room than the rest of *rect*.
    """
    micro = canvas.micro
    # A `Caption` is for a text of the screen. A `ValueStyle` is for a value from the PLC.
    size, written = (rect.width, rect.height), hasattr(face.style, "text")
    kinds = {"groove": face.sunken, "circle": face.circle, "micro": micro, "narrow": face.narrow}
    room = text_room(size, frame, label, value=not written, **kinds)
    rest = face.label_rest if micro and several_lines(label) else None
    ea9 = face.ea9 and not face.circle
    if face.example:
        line = Lines(("",), face.example)
        needed = line.text_height(micro=micro, ea9=ea9)
        empty = ea9 and room[1] < line.ea9_height
        way = "Make it larger."
        # On a C-more Micro, a label of several lines can take a part of what you add.
        if room[0] > 0 and not (micro or face.circle):
            way = f"Make it at least {rect.height + needed - room[1]} pixels high."
        flaw = (EmptyFlaw if empty else TextFlaw).of(
            "C-more has no room for one line of its text",
            f"That needs {needed} pixels of height, and the object leaves {max(room[0], 0)} x {max(room[1], 0)} "
            "pixels.",
            *[CAN_BE_EMPTY] * empty,
            way,
        )
        low = room[1] < needed + 2 * canvas.margin
        fitted = face.lines, flaw if room[0] < 1 or low else None
    elif fitted is None:
        other = "" if written else face.advice
        grow = (
            partial(_larger_size, size, frame, label, face.sunken, micro, face.narrow)
            if face.circle
            else None
        )
        fitted = fit_text(
            canvas, face.lines, room, size, breaks=written, other=other, grow=grow, ea9=ea9
        )
    lines, flaw = fitted
    sides, ends = edges_of(frame, None, False, rect.height, micro=micro)
    label_room = rect.width - sides, rect.height - ends
    given, out, frame = frame, canvas.out, drawn_frame(frame, micro=micro)
    box = Box(rect.x, rect.y, rect.width, rect.height)
    back, effect, pale = face.back, face.style.back_effect, micro or canvas.ea9
    inside = box_inside(rect, frame, label, micro=micro, rest=rest)
    between = between_sides(inside, frame)
    look = None if micro or given is None else FRAMES.get(given)
    if canvas.ea9 and given is not None:
        look = EA9_FRAMES.get(given, look)
    framed, lines_around = frame not in (None, FRAME_NONE), None
    shown = box
    if micro and given is not None and (lines_around := MICRO_FRAMES.get(given)):
        # The layout counts one pixel for each side of a frame. The others cover a part of the face and of the label.
        more = [max(sum(width for width, _ in bands) - 1, 0) for bands in lines_around]
        shown, inside = box.inset(*more), inside.inset(*more)
    aligned, beside = _aligned_rooms(rect, given, label, inside, groove=face.sunken, micro=micro)
    pads = _PADS_OLDER if micro or canvas.ea9 else _PADS
    label_box, text_box = None, inside
    if label is not None:
        strip = _strip_in(frame, label, rect.height, micro=micro, rest=rest)
        below = label.position == LabelPosition.BOTTOM
        label_back = LIGHT_GRAY if label.back_color is None else label.back_color
        edge = side_of(frame)
        inner = shown.inset(edge, edge, edge, edge)
        # The editor draws the text of a top label a bit lower in the 3D frame.
        height = min(strip + (frame == FRAME_3D and not below), inner.height)
        y = inner.bottom - height if below else inner.y
        label_box = Box(inner.x, y, inner.width, height)

        filled = partial(fill_elements, effect=label.back_effect, pale=pale)
        if look is not None:
            depth = frame_depth(frame)
            out += _framed(box, label_back, label.back_effect, look.button, depth, pale=pale)
        elif frame == FRAME_SIMPLE and face.circle and not micro:
            out += _simple_face(box, label_back, label.back_effect, pale=pale)
        else:
            out += filled(shown, label_back)
            if below and frame == FRAME_SIMPLE and not micro:
                out += _bottom_shade(box, label_back)
        if inside.height and (framed if micro else face.circle or frame is not None):
            black = inside.bottom if below else inside.y - 2
            # In the frames without a shade of their own, the black line is one pixel short on each side.
            short = not micro and _depths(frame)[0] == _depths(frame)[2]
            line = inside.inset(1, 0, 1, 0) if short else inside
            black += micro and below
            out.append(rect_element(Box(line.x, black, line.width, 1), "#000000"))
            if not micro:
                out.append(rect_element(Box(inside.x, black + 1, inside.width, 1), "#ffffff"))

    if face.circle:
        text_box = _draw_round(canvas, rect, frame, label, face, room)
    elif back is None:
        if frame != FRAME_NONE:
            out.append(stroke_element(box, "#808080"))
    elif lines_around is not None:
        area = shown
        if label is not None:
            # Only one line is between the label and the face.
            over, under = (0, 1) if below else (1, 0)
            area = Box(inside.x, inside.y - over, inside.width, inside.height + over + under)
            area = area if framed else inside
        out += fill_elements(area, back, effect, pale=pale)
        if framed and face.sunken:
            groove = area if label is not None else area.inset(1, 1, 1, 1)
            out += _micro_sides(groove, MICRO_GROOVE)
    elif frame == FRAME_SIMPLE:
        out += _simple_face(inside, back, effect, pale=pale)
    elif look is not None:
        depth = frame_depth(frame) + (_depths(frame)[1] if face.sunken else 0)
        sides = look.lamp if face.sunken else look.button
        out += _framed(inside, back, effect, sides, depth, pale=pale)
    else:
        out += fill_elements(inside, back, effect, pale=pale)
        out.append(stroke_element(box, "#808080"))
    if lines_around is not None and (label is not None or not face.circle) and back is not None:
        out += _micro_sides(box, lines_around)
    if face.picture is not None:
        for_picture = picture_room(rect, given, label, sunken=face.sunken, micro=micro)
        if micro and back is not None:
            out += fill_elements(for_picture, back, effect, pale=pale)
        if min(for_picture.width, for_picture.height) > 0:
            out.append(picture_element(for_picture, face.picture, micro=micro))
    if frame == FRAME_SIMPLE and label is not None and not (micro or face.circle):
        edge_back = LIGHT_GRAY if label.back_color is None else label.back_color
        out.append(stroke_element(box, shade(edge_back, -0.5)))
        out.append(rect_element(Box(box.x, box.bottom - 1, box.width, 1), shade(edge_back, -1 / 3)))

    color = _TEXT if face.style.text_color is None else face.style.text_color
    alignment = Alignment.CENTER if face.alignment is None else face.alignment
    place = text_box if face.circle else aligned
    add_text(canvas, lines, text_box, color, alignment, flaw, checked=True, room=place, pads=pads)
    if label is not None and label_box is not None:
        color = _TEXT if label.text_color is None else label.text_color
        side = LabelAlignment.CENTER if label.alignment is None else label.alignment
        caption = text_lines(label.text, label.font)
        whole = caption
        if rest is not None:
            count = micro_label_lines(label, rect.height, rest)
            label_room = label_room[0], caption.micro_height * count
            caption = replace(caption, lines=caption.lines[:count])
        # C-more does not break a line of a label. It leaves out the words that do not fit.
        flaw = fit_text(canvas, whole, label_room, size, breaks=False, label=True)[1]
        beside = replace(beside, y=label_box.y, height=label_box.height)
        add_text(
            canvas, caption, label_box, color, side, flaw, checked=True, room=beside, pads=pads
        )
    return between
