"""Draw a preview of a `Screen` as SVG.

The preview is an approximation of what the editor draws. Use it to check the layout, the texts
and the colors without C-more. Do not rely on it for the exact pixels, the exact font or the look
of a setting that the preview ignores, such as `object_style` or blinking.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from ._fonts import Font
from ._layout import PanelSize
from ._palette import PALETTE
from ._records import ObjectRecord
from ._rect import Rect
from ._schema import FRAMES, SCHEMA, Alignment, LabelAlignment, LabelPosition
from .objects import (
    Caption,
    IndicatorLight,
    Label,
    NumericEntry,
    PushButton,
    RawObject,
    Screen,
    StaticText,
    ValueStyle,
    _get,
)

__all__ = ["to_svg"]

_Object = PushButton | IndicatorLight | NumericEntry | StaticText

_FRAME_NONE, _FRAME_SIMPLE, _FRAME_3D = 0, 16, 25

# The preview uses these for a color or a font that is None. The editor's defaults are not known.
_TEXT = 0  # black
_BACK = 13  # light gray, for a button, a lamp and a label
_VALUE_BACK = 15  # white, for a numeric entry
_FONT = Font("Arial", 12)

_LINE = 1.15  # The height of a line of text, as a part of its font size in pixels.
_PAD = 3  # The pixels between a text and the side of its box that it is aligned with.
_STRIP = 16  # The smallest height of a label strip.

# The advance widths of Arial for the characters 32 to 126, in thousandths of the font size.
_REGULAR_WIDTHS = tuple(
    map(
        int,
        "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 "
        "556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 "
        "1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 "
        "667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 "
        "333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 "
        "556 556 333 500 278 556 500 722 500 500 500 334 260 334 584".split(),
    )
)
_BOLD_WIDTHS = tuple(
    map(
        int,
        "278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 "
        "556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 "
        "975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 "
        "667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 "
        "333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 "
        "611 611 389 556 333 611 556 778 556 556 500 389 280 389 584".split(),
    )
)

# The characters that XML 1.0 does not allow, or discourages.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]")
_NEW_LINE = re.compile("\r\n|\r|\n")


def _clean(text: str) -> str:
    """Return *text* as XML content or as an attribute value in double quotes."""
    text = _NOT_XML.sub("\ufffd", text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return text.replace('"', "&quot;").replace("\r", " ").replace("\n", " ")


def _n(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class _Box:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def inset(self, left: int, top: int, right: int, bottom: int) -> _Box:
        """Return the box with each side moved inward. The size is never below zero."""
        return _Box(
            self.x + left,
            self.y + top,
            max(0, self.width - left - right),
            max(0, self.height - top - bottom),
        )


def _color(number: int) -> str:
    return "#" + PALETTE[number]


def _shade(number: int, factor: float) -> str:
    """Return color *number* mixed with black if *factor* < 0, or with white if it is > 0.

    A factor of -0.5 halves each channel. A factor of 0.5 moves each channel half way to 255.
    """
    parts = []
    for start in (0, 2, 4):
        part = int(PALETTE[number][start : start + 2], 16)
        part = part * (1 + factor) if factor < 0 else part + (255 - part) * factor
        parts.append(f"{int(part):02x}")
    return "#" + "".join(parts)


def _rect(box: _Box, fill: str) -> str:
    return (
        f'<rect x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}" fill="{fill}"/>'
    )


def _stroke(box: _Box, color: str, extra: str = "") -> str:
    """Return a line one pixel wide on the outermost pixels of *box*."""
    return (
        f'<rect x="{_n(box.x + 0.5)}" y="{_n(box.y + 0.5)}" width="{max(0, box.width - 1)}" '
        f'height="{max(0, box.height - 1)}" fill="none" stroke="{color}"{extra}/>'
    )


# A bevel is a list of bands from its outer edge inward. A band is a width and a `_shade` factor.
_Bands = tuple[tuple[int, float], ...]
_RAISED_TOP: _Bands = ((1, -0.5), (4, 2 / 3), (1, 1 / 3), (1, 0.2), (1, 0.1))
_RAISED_SIDE: _Bands = ((2, -0.5), (3, -0.2), (1, -0.125), (2, -0.05))
# The groove around the face of a lamp. Its parts are top, left and right, and bottom.
_LAMP_TOP: _Bands = ((1, -0.86), (4, -0.5), (1, -0.57), (1, -0.72), (1, -0.86), (1, -0.2))
_LAMP_TOP += ((1, -0.125),)
_LAMP_SIDE: _Bands = ((2, -0.86), (3, -0.72), (1, -0.57), (2, -0.5), (1, -0.2), (1, -0.125))
_LAMP_BOTTOM: _Bands = ((2, -0.86), (3, -0.72), (1, -0.57), (2, -0.5), (2, 2 / 3))


def _bevel(box: _Box, color: int, top: _Bands, side: _Bands, bottom: _Bands) -> list[str]:
    """Return *box* filled with *color*, with mitered bands along its sides."""
    result = [_rect(box, _color(color))]
    depth = sum(width for width, _ in top)
    if min(box.width, box.height) < 2 * depth:
        result.append(_stroke(box, _shade(color, -0.5)))
        return result
    x, y, r, b = box.x, box.y, box.right, box.bottom
    corners = {
        "top": lambda d, e: ((x + d, y + d), (r - d, y + d), (r - e, y + e), (x + e, y + e)),
        "bottom": lambda d, e: ((x + d, b - d), (r - d, b - d), (r - e, b - e), (x + e, b - e)),
        "left": lambda d, e: ((x + d, y + d), (x + d, b - d), (x + e, b - e), (x + e, y + e)),
        "right": lambda d, e: ((r - d, y + d), (r - d, b - d), (r - e, b - e), (r - e, y + e)),
    }
    for where, bands in (("top", top), ("bottom", bottom), ("left", side), ("right", side)):
        at = 0
        for width, factor in bands:
            points = " ".join(f"{px},{py}" for px, py in corners[where](at, at + width))
            result.append(f'<polygon points="{points}" fill="{_shade(color, factor)}"/>')
            at += width
    return result


def _simple_face(box: _Box, color: int, *, top: bool = True) -> list[str]:
    """Return the face of the Simple frame: a dark edge, and a shade along the bottom."""
    result = [_rect(box, _color(color))]
    edge = _shade(color, -0.5)
    if top:
        result.append(_rect(_Box(box.x, box.y, box.width, min(1, box.height)), edge))
    result.append(_rect(_Box(box.x, box.y, min(1, box.width), box.height), edge))
    result.append(_rect(_Box(box.right - 1, box.y, min(1, box.width), box.height), edge))
    factors = (-0.05, -0.125, -0.2, -0.25, -1 / 3)
    if box.height >= 4 * len(factors):
        for index, factor in enumerate(factors):
            y = box.bottom - 2 * (len(factors) - index)
            result.append(_rect(_Box(box.x, y, box.width, 2), _shade(color, factor)))
    return result


@dataclass(frozen=True)
class _Lines:
    """The lines of a text with the font that they are in."""

    lines: tuple[str, ...]
    font: Font

    @property
    def size(self) -> int:
        """The font size in pixels. C-more draws a point as 1.25 pixels."""
        return max(1, self.font.size * 5 // 4)

    @property
    def line_height(self) -> int:
        return int(self.size * _LINE + 0.5)

    def width(self, line: str) -> tuple[float, bool]:
        """Return the estimated width of *line*, and True if the table has every character."""
        table = _BOLD_WIDTHS if self.font.bold else _REGULAR_WIDTHS
        total, exact = 0, True
        for char in line:
            code = ord(char)
            if 32 <= code <= 126:
                total += table[code - 32]
                continue
            exact = False
            if unicodedata.combining(char):
                continue
            total += 1000 if unicodedata.east_asian_width(char) in "WF" else 600
        return total * self.size / 1000, exact


def _lines(text: str | tuple[str, ...] | None, font: Font | None) -> _Lines:
    """Return the lines of *text*. For a text in nine languages, return those of the first."""
    if isinstance(text, tuple):
        text = text[0]
    return _Lines(tuple(_NEW_LINE.split(text or "")), font or _FONT)


def _text(
    out: list[str],
    marks: list[str],
    content: _Lines,
    box: _Box,
    color: int,
    alignment: int = Alignment.MIDDLE,
) -> None:
    """Add *content* to *out*, placed in *box* as *alignment* says.

    A line that is wider than the box is not cut. It also gets a red dashed rectangle in
    *marks*, which is drawn on top of all objects.
    """
    column, row = alignment % 3, alignment // 3
    height = content.line_height * len(content.lines)
    top = (box.y + _PAD, box.y + (box.height - height) / 2, box.bottom - _PAD - height)[row]
    x = (box.x + _PAD, box.x + box.width / 2, box.right - _PAD)[column]
    anchor = ("start", "middle", "end")[column]
    font = content.font
    family = "".join(c for c in font.name if c not in "'\\")
    style = (' font-weight="bold"' if font.bold else "") + (
        ' font-style="italic"' if font.italic else ""
    )
    for index, line in enumerate(content.lines):
        if not line.strip():
            continue
        width, exact = content.width(line)
        baseline = top + index * content.line_height + content.line_height / 2
        baseline += 0.36 * content.size
        # Only for Arial: a viewer without it draws the line at the width of the estimate.
        length = ""
        if exact and font.name == "Arial":
            length = f' textLength="{_n(width)}" lengthAdjust="spacingAndGlyphs"'
        out.append(
            f'<text x="{_n(x)}" y="{_n(baseline)}" text-anchor="{anchor}" style="white-space:pre" '
            f"font-family=\"'{_clean(family)}', Arial, Helvetica, sans-serif\" "
            f'font-size="{content.size}"{style} fill="{_color(color)}"{length}>{_clean(line)}</text>'
        )
        if width > box.width:
            left = x - width * column / 2
            marks.append(
                f'<rect x="{_n(left)}" y="{_n(baseline - 0.8 * content.size)}" '
                f'width="{_n(width)}" height="{content.line_height}" fill="none" '
                'stroke="#ff0000" stroke-dasharray="3 2"/>'
            )


def _digits(entry: NumericEntry) -> str:
    """Return the number that the editor shows for *entry*, such as 12.34 for 4 and 2 digits."""
    total = 4 if entry.total_digits is None else entry.total_digits
    part = entry.fractional_digits or 0
    digits = "".join(str((index + 1) % 10) for index in range(total))
    whole, fraction = digits[: total - part], digits[total - part :]
    if entry.comma_separator:
        head = len(whole) % 3
        groups = [whole[:head]] + [whole[i : i + 3] for i in range(head, len(whole), 3)]
        whole = ",".join(filter(None, groups))
    number = f"{whole}.{fraction}" if fraction else whole
    return f"{entry.prefix or ''}{number}{entry.suffix or ''}"


def _frame_of(obj: _Object) -> int | None:
    """Return the frame of *obj*, also if it is a number that the `frame` field cannot hold."""
    if obj.frame is not None:
        return obj.frame
    ids = {prop.path: prop.id for prop in SCHEMA[type(obj).__name__]}
    for item in obj.extra:
        if item.id == ids["frame"] and isinstance(item.value, int):
            return item.value
    return None


def _cannot_draw(obj: _Object, state: str) -> bool:
    """Return True if *obj* has a fill effect or a frame type that the preview cannot draw."""
    frame = _frame_of(obj)
    if frame is not None and frame not in FRAMES:
        return True
    if isinstance(obj, StaticText):
        groups = ["content"]
    elif isinstance(obj, NumericEntry):
        groups = ["value"]
    else:
        groups = [state]
    if not isinstance(obj, StaticText) and obj.label.shown:
        groups.append("label")
    paths = {f"{group}.back_effect" for group in groups}
    for prop in SCHEMA[type(obj).__name__]:
        if prop.path not in paths:
            continue
        if _get(obj, prop.path):
            return True
        if any(item.id == prop.id and item.value != 0 for item in obj.extra):
            return True
    return False


def _outline(box: _Box, what: str) -> list[str]:
    box = _Box(box.x, box.y, max(box.width, 8), max(box.height, 8))
    return [
        _stroke(box, "#ff00ff", ' stroke-dasharray="4 2"'),
        f'<text x="{box.x + _PAD}" y="{box.y + 12}" font-family="Arial, Helvetica, sans-serif" '
        'font-size="11" fill="#ff00ff" stroke="#ffffff" stroke-width="3" '
        f'paint-order="stroke">{_clean(what)}</text>',
    ]


def _raw(record: ObjectRecord) -> tuple[_Box, str]:
    left, top, right, bottom = record.rect
    box = _Box(min(left, right), min(top, bottom), abs(right - left), abs(bottom - top))
    name = record.name
    return box, record.type_name if name is None else f"{record.type_name} {name}"


def _control(out: list[str], marks: list[str], obj: _Object, state: str) -> None:
    """Add the frame, the label and the text of *obj*."""
    rect: Rect = obj.rect
    box = _Box(rect.x, rect.y, rect.width, rect.height)
    frame = _frame_of(obj)

    style: Caption | ValueStyle
    if isinstance(obj, StaticText):
        style, content = obj.content, _lines(obj.content.text, obj.content.font)
        alignment = obj.content.alignment
    elif isinstance(obj, NumericEntry):
        style, content = obj.value, _Lines((_digits(obj),), obj.value.font or _FONT)
        alignment = None
    else:
        style = obj.on if state == "on" else obj.off
        content, alignment = _lines(style.text, style.font), style.alignment
    if isinstance(obj, NumericEntry):
        back = _VALUE_BACK if style.back_color is None else style.back_color
    elif isinstance(obj, StaticText):
        back = style.back_color
    else:
        back = _BACK if style.back_color is None else style.back_color

    label: Label | None = None
    if not isinstance(obj, StaticText) and obj.label.shown:
        label = obj.label

    face = box
    strip = label_box = None
    if label is not None:
        caption = _lines(label.text, label.font)
        strip = max(_STRIP, caption.line_height * len(caption.lines))
        below = label.position == LabelPosition.BOTTOM
        label_back = _BACK if label.back_color is None else label.back_color
        margin = {_FRAME_SIMPLE: 1, _FRAME_3D: 8}.get(frame if frame is not None else -1, 0)
        # The strip, a black line and a white line. The 3D frame has one more row of strip.
        used = strip + 2 + (1 if frame == _FRAME_3D else 0)
        inner = box.inset(margin, margin, margin, margin)
        if frame == _FRAME_SIMPLE:
            face = inner.inset(0, 0 if below else used, 0, used if below else 0)
        elif frame == _FRAME_3D:
            face = box.inset(9, 9 if below else 8 + used, 9, 8 + used if below else 9)
        else:
            face = inner.inset(0, 0 if below else strip, 0, strip if below else 0)
        height = used - 2 if frame in (_FRAME_SIMPLE, _FRAME_3D) else strip
        height = min(height, inner.height)
        y = inner.bottom - height if below else inner.y
        # The editor draws the text of a top label one pixel lower in the 3D frame.
        y += 1 if frame == _FRAME_3D and not below else 0
        label_box = _Box(inner.x, y, inner.width, height)

        if frame == _FRAME_3D:
            out += _bevel(box, label_back, _RAISED_TOP, _RAISED_SIDE, _RAISED_SIDE)
        else:
            out.append(_rect(box, _color(label_back)))
        line_x, line_width = face.x + 1, max(0, face.width - 2)
        if frame == _FRAME_3D:
            line_x, line_width = face.x, face.width
        if frame in (_FRAME_SIMPLE, _FRAME_3D) and face.height:
            black = face.bottom + 1 if below else face.y - 2
            white = face.bottom if below else face.y - 1
            out.append(_rect(_Box(line_x, black, line_width, 1), "#000000"))
            white_x = face.x if frame == _FRAME_SIMPLE else line_x
            white_width = face.width if frame == _FRAME_SIMPLE else line_width
            out.append(_rect(_Box(white_x, white, white_width, 1), "#ffffff"))

    if frame == _FRAME_SIMPLE and back is not None:
        out += _simple_face(face, back)
    elif frame == _FRAME_3D and back is not None:
        if isinstance(obj, IndicatorLight):
            out += _bevel(face, back, _LAMP_TOP, _LAMP_SIDE, _LAMP_BOTTOM)
        else:
            out += _bevel(face, back, _RAISED_TOP, _RAISED_SIDE, _RAISED_SIDE)
    else:
        if back is not None:
            out.append(_rect(face, _color(back)))
        if frame != _FRAME_NONE:
            out.append(_stroke(box, "#808080"))
    if frame == _FRAME_SIMPLE and label is not None:
        edge = _BACK if label.back_color is None else label.back_color
        out.append(_stroke(box, _shade(edge, -0.5)))
        out.append(_rect(_Box(box.x, box.bottom - 1, box.width, 1), _shade(edge, -1 / 3)))

    color = _TEXT if style.text_color is None else style.text_color
    _text(out, marks, content, face, color, Alignment.MIDDLE if alignment is None else alignment)
    if label is not None and label_box is not None:
        color = _TEXT if label.text_color is None else label.text_color
        side = LabelAlignment.MIDDLE if label.alignment is None else label.alignment
        _text(out, marks, _lines(label.text, label.font), label_box, color, side)


def to_svg(screen: Screen, size: PanelSize, *, state: str = "off") -> str:
    """Return an approximate picture of *screen* on a panel of *size* as SVG.

    The picture shows the layout, the texts and the colors. It is not what the editor or the
    panel draws pixel for pixel. *state* is ``off`` or ``on``, and it chooses the texts and the
    colors of the buttons and the lamps. A numeric entry shows digits, such as 1234.

    A `RawObject`, an object with a fill effect and an object with an unknown frame type are
    dashed outlines with their type and name. A line of text that is wider than its box is not
    cut, and a red dashed rectangle marks it.

    Raises:
        TypeError: *screen* is not a `Screen`, or *size* is not a `PanelSize`.
        ValueError: *state* is not ``off`` or ``on``, or a side of *size* is not at least 1.
    """
    if not isinstance(screen, Screen):
        raise TypeError(f"Pass a Screen, not {type(screen).__name__}.")
    if not isinstance(size, PanelSize):
        raise TypeError(f"Pass size as a PanelSize, not {type(size).__name__}.")
    if not all(type(side) is int and side >= 1 for side in (size.width, size.height)):
        raise ValueError(f"The size {size.width!r} x {size.height!r} must be at least 1 x 1.")
    if state not in ("off", "on"):
        raise ValueError(f"state is {state!r}. Pass 'off' or 'on'.")

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size.width}" height="{size.height}" '
        f'viewBox="0 0 {size.width} {size.height}" xml:space="preserve">',
        _rect(_Box(0, 0, size.width, size.height), "#ffffff"),
    ]
    marks: list[str] = []
    for obj in screen.objects:
        if isinstance(obj, RawObject):
            box, what = _raw(obj.record)
            out += [f"<g><title>{_clean(what)}</title>", *_outline(box, what), "</g>"]
            continue
        what = f"{type(obj).__name__} {obj.name}"
        out.append(f"<g><title>{_clean(what)}</title>")
        if _cannot_draw(obj, state):
            rect = obj.rect
            out += _outline(_Box(rect.x, rect.y, rect.width, rect.height), what)
        else:
            _control(out, marks, obj, state)
        out.append("</g>")
    out += marks
    out.append("</svg>")
    return "\n".join(out) + "\n"
