"""Draw a preview of a `Screen` as SVG.

The preview is an approximation of what the editor draws. Use it to check the layout, the texts
and the colors without C-more. `to_svg` describes what the preview does not show.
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
from ._schema import SCHEMA, Alignment, LabelAlignment, LabelPosition
from .objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    Label,
    NumericDisplay,
    NumericEntry,
    PushButton,
    RawObject,
    Screen,
    StaticText,
    StyledObject,
    ValueStyle,
    _get,
)

__all__ = ["to_svg"]


# An object gets a mark for each setting that it has, unless the preview draws the setting or the
# setting is proven not to change the look. So a setting that is in neither list is marked, also
# one that pycmore does not know. CM278 below is a topic of the help of C-more EA9 V6.

# The groups of fields that hold a text, its colors and its font.
_STYLES = ("on", "off", "content", "value", "label")
_DRAWN = {"name", "frame", "label.shown", "label.position"}
_DRAWN |= {"total_digits", "fractional_digits", "comma_separator", "prefix", "suffix"}
_DRAWN |= {
    f"{group}.{name}"
    for group in _STYLES
    for name in ("text", "text_color", "back_color", "font", "alignment")
}
# The preview fills with one color. That is the fill effect 0, which the editor calls Solid.
_SOLID = {f"{group}.back_effect" for group in _STYLES}

# The fields that are proven not to change the look.
_NO_LOOK = {
    # These are not drawing settings by definition: the description, the tags that the object
    # reads and writes, what a press does and how long it takes, the sound and the password.
    "description",
    "tag",
    "display_tag",
    "use_display_tag",
    "decimal_point_tag",
    "action",
    "screen",
    "press_delay",
    "press_delay_time",
    "release_delay",
    "release_delay_time",
    "sound",
    "password",
    # The lock stops the user of the editor from moving the object.
    "locked",
    # The limits of what the operator can enter.
    "range.enabled",
    "range.minimum",
    "range.maximum",
    # CM278: scaling changes the number, not how it is drawn. The preview shows digits.
    "scaling.enabled",
    "scaling.plc1",
    "scaling.plc2",
    "scaling.display1",
    "scaling.display2",
    # CM278: the keypad opens when the operator presses the entry. Focus lets an input device
    # enter data. Notification tells the PLC about an entry.
    "keypad",
    "focus.enabled",
    "focus.tag",
    "focus.condition",
    "focus.value",
    "notification.enabled",
    "notification.tag",
    "notification.handshake_tag",
    "notification.timeout",
    # These are the parts of the condition of `visibility.enabled`, which has its own mark.
    "visibility.tag",
    "visibility.condition",
    "visibility.value",
}
# CM278: the style of a numeric entry chooses a popup keypad or an external input device.
_NO_LOOK_OF_TYPE = {"NumericEntry": {"object_style"}}

_TRANSPARENT = 0x16A9
_DISPLAYFRAME = 0x11F9
# The editor's names of the settings that have no field in a dataclass.
_NAMES = {
    _TRANSPARENT: "TRANSPARENT",
    _DISPLAYFRAME: "DISPLAYFRAME",
    0x11FF: "HIDE",
    0x1259: "LABEL",
    0x13B9: "ONDELAY",
    0x13BB: "OFFDELAY",
    0x13ED: "INTERLOCK",
    0x141B: "PASSWORD",
    0x141C: "PASSWORDMASTER",
    0x16F0: "FORMAT",
    0x1742: "AUTO_DECIMAL",
    0x1748: "CALCSTR",
    0x17E3: "SCROLL",
    0x17E4: "HORIZONTAL",
    0x225C: "LABELALIGNMENT",
    0x225D: "LABELPOSITION",
    0x23BA: "ONDELAYTIME",
    0x23BC: "OFFDELAYTIME",
    0x23BD: "SOUNDLIBRARY",
    0x23EA: "VISIBLEEDGE",
    0x23EF: "INTERLOCKCONDITION",
    0x241D: "PASSWORDGROUP",
    0x2674: "OBJECTSTYLE",
    0x267D: "DATATYPE",
    0x26A4: "GOTOSCREEN",
    0x2787: "KEYPADPOSITION",
    0x307B: "INTERLOCKTAGID",
    0x307C: "SOUNDTAGID",
    0x30EE: "LABELFORECOLOR",
    0x30EF: "LABELBACKCOLOR",
    0x3132: "LABELFONTID",
    0x325B: "LABELBACKEFFECT",
    0x3786: "TABINDEX",
    0x37E5: "UPDATEINTERVAL",
    0x37E6: "UPDATETIME",
    0x53F0: "INTERLOCKVALUE",
    0x625A: "LABELTEXT",
    0x63BE: "SOUNDNAME",
    0x66A6: "SCREENNAME",
    0x66F1: "FORMATTEXT",
    0x6747: "EXPRSTRING",
}
# The settings of each type that have no field and say what a press does, or are delays, sounds or
# passwords.
_NO_LOOK_IDS = {
    "PushButton": {0x13B9, 0x23BA, 0x13BB, 0x23BC, 0x23BD, 0x63BE, 0x141C, 0x241D},
    "NumericEntry": {0x13B9, 0x23BA, 0x13BB, 0x23BC, 0x23BD, 0x307C, 0x141C, 0x241D},
    # GOTOSCREEN and SCREENNAME also say which screen a press shows.
    "ChangeScreen": {0x141B, 0x141C, 0x241D, 0x26A4, 0x66A6},
}

# The texts that the editor puts in the languages that the user did not write.
_PLACEHOLDERS = {
    "",
    "STATIC TEXT",
    "On",
    "Off",
    "PUSH BUTTON",
    "PUSHBUTTON",
    "INDICATOR LIGHT",
    "NUMERIC ENTRY",
    "NUMERIC DISPLAY",
    "Screen",
}

_FRAME_NONE, _FRAME_SIMPLE, _FRAME_3D = 0, 16, 25

# The preview uses these for a color or a font that is None. The editor's defaults are not known.
_TEXT = 0  # black
_BACK = 13  # light gray, for a button, a lamp and a label
_VALUE_BACK = 15  # white, for a numeric entry and a numeric display
_FONT = Font("Arial", 12)

_LINE = 1.15  # A line of text is this many times as high as its font size in pixels.
_PAD = 3  # The pixels between a text and the side of its box that it is aligned with.
_STRIP = 16  # The smallest height of a label strip.
_MARK = "#ff00ff"  # The color of the marks for what the preview does not draw.
_NAME_FONT = Font("Arial", 9)  # The font of a type and name on a mark.

# These are the widths of the Arial characters 32 to 126, in thousandths of the font size.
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

# XML 1.0 does not allow these characters, or advises against them.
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
        """Return the box with each side moved inward. It stays inside this box."""
        return _Box(
            min(self.x + left, self.right),
            min(self.y + top, self.bottom),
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


# A side of a bevel is made of bands, listed from the outer edge inward. Each band is a width in
# pixels and a factor for `_shade`.
_Bands = tuple[tuple[int, float], ...]
_RAISED_TOP: _Bands = ((1, -0.5), (4, 2 / 3), (1, 1 / 3), (1, 0.2), (1, 0.1))
_RAISED_SIDE: _Bands = ((2, -0.5), (3, -0.2), (1, -0.125), (2, -0.05))
# The groove around the face of a lamp. One list is for the top, one for the left and right
# sides and one for the bottom.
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


def _simple_face(box: _Box, color: int) -> list[str]:
    """Return the face of the Simple frame: a dark edge, and a shade along the bottom."""
    result = [_rect(box, _color(color))]
    edge = _shade(color, -0.5)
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

    A text that is too wide or too tall for the box is not cut. It also gets a red dashed
    rectangle in *marks*, which is drawn on top of all objects.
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
    widest = 0.0
    for index, line in enumerate(content.lines):
        if not line.strip():
            continue
        width, exact = content.width(line)
        widest = max(widest, width)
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
    # A centered text fills its box. A text at a side starts `_PAD` pixels inside it.
    too_wide = widest > box.width - (0 if column == 1 else _PAD)
    too_tall = height > box.height - (0 if row == 1 else _PAD)
    if widest and (too_wide or too_tall):
        marks.append(
            f'<rect x="{_n(x - widest * column / 2)}" y="{_n(top)}" width="{_n(widest)}" '
            f'height="{height}" fill="none" stroke="#ff0000" stroke-dasharray="3 2"/>'
        )


def _digits(entry: NumericEntry | NumericDisplay) -> str:
    """Return the digits that the preview shows: 12.34 for 4 digits, 2 after the point."""
    part = entry.fractional_digits or 0
    total = max(4, part) if entry.total_digits is None else entry.total_digits
    digits = "".join(str((index + 1) % 10) for index in range(total))
    whole, fraction = digits[: total - part], digits[total - part :]
    if entry.comma_separator:
        head = len(whole) % 3
        groups = [whole[:head]] + [whole[i : i + 3] for i in range(head, len(whole), 3)]
        whole = ",".join(filter(None, groups))
    number = f"{whole}.{fraction}" if fraction else whole
    return f"{entry.prefix or ''}{number}{entry.suffix or ''}"


def _label_of(obj: StyledObject) -> Label | None:
    """Return the label that *obj* shows, or None."""
    if isinstance(obj, StaticText | ChangeScreen) or not obj.label.shown:
        return None
    return obj.label


def _frame_of(obj: StyledObject) -> int | None:
    """Return the frame number of *obj* from its field or its `extra`, or None."""
    if obj.frame is not None:
        return obj.frame
    ids = {prop.path: prop.id for prop in SCHEMA[type(obj).__name__]}
    for item in obj.extra:
        if item.id == ids["frame"] and isinstance(item.value, int):
            return item.value
    return None


def _transparent(obj: StyledObject) -> bool:
    return isinstance(obj, StaticText) and any(
        item.id == _TRANSPARENT and item.value for item in obj.extra
    )


def _unused_groups(obj: StyledObject, state: str) -> set[str]:
    """Return the groups of fields that the picture of *state* does not use."""
    unused = set()
    if isinstance(obj, PushButton | IndicatorLight):
        unused.add("on" if state == "off" else "off")
    if _label_of(obj) is None:
        unused.add("label")
    return unused


def _used(path: str, unused: set[str]) -> bool:
    return path == "label.shown" or path.partition(".")[0] not in unused


def _differences(obj: StyledObject, state: str) -> list[str]:
    """Return the settings of *obj* that the picture of *state* may not show."""
    kind = type(obj).__name__
    unused = _unused_groups(obj, state)
    no_look = _NO_LOOK | _NO_LOOK_OF_TYPE.get(kind, set())
    paths = {prop.id: prop.path for prop in SCHEMA[kind]}
    frame = _frame_of(obj)

    found = []
    for prop in SCHEMA[kind]:
        value = _get(obj, prop.path)
        # A field that is None, or a flag that is False, is not a setting of the object.
        if value is None or value is False or not _used(prop.path, unused):
            continue
        if prop.path in _DRAWN or prop.path in no_look or (prop.path in _SOLID and value == 0):
            continue
        found.append(prop.path)
    for item in obj.extra:
        name = paths.get(item.id) or _NAMES.get(item.id, f"property {item.id:#06x}")
        if not _used(name, unused):
            continue
        if name in _DRAWN or name in _SOLID:
            # The preview draws this setting, but no field has the value.
            found.append(f"{name} (not read)")
        elif name in no_look or item.id in _NO_LOOK_IDS.get(kind, set()):
            continue
        elif item.id == _TRANSPARENT and kind == "StaticText":
            continue
        # The frame type says which frame to draw. DISPLAYFRAME matters only without one.
        elif item.id == _DISPLAYFRAME and frame is not None:
            continue
        else:
            found.append(name)

    if frame not in (None, _FRAME_NONE, _FRAME_SIMPLE, _FRAME_3D):
        found.append(f"frame type {frame}")
    elif isinstance(obj, StaticText) and frame in (_FRAME_SIMPLE, _FRAME_3D):
        # Without a back color, the preview draws a thin border in place of the frame.
        if obj.content.back_color is None or _transparent(obj):
            found.append(f"frame type {frame}")
    return list(dict.fromkeys(found))


def _languages_differ(obj: StyledObject, state: str) -> bool:
    """Return True if a text of the picture has another text in another language.

    A text that the editor put there, such as ``STATIC TEXT``, does not count.
    """
    unused = _unused_groups(obj, state)
    for prop in SCHEMA[type(obj).__name__]:
        if not prop.path.endswith(".text") or not _used(prop.path, unused):
            continue
        value = _get(obj, prop.path)
        if isinstance(value, tuple) and not set(value[1:]) <= _PLACEHOLDERS | {value[0]}:
            return True
    return False


def _nothing_to_show(obj: StyledObject) -> bool:
    """Return True if *obj* is a static text with no text, no background and no border."""
    if not isinstance(obj, StaticText) or _frame_of(obj) != _FRAME_NONE:
        return False
    if any(line.strip() for line in _lines(obj.content.text, obj.content.font).lines):
        return False
    return obj.content.back_color is None or _transparent(obj)


def _outline(box: _Box) -> str:
    """Return a thin dashed outline of *box*, at least 8 pixels wide and tall."""
    box = _Box(box.x, box.y, max(box.width, 8), max(box.height, 8))
    return _stroke(box, _MARK, ' stroke-dasharray="4 2"')


def _name_mark(what: str, box: _Box, size: PanelSize, taken: list[_Box]) -> str:
    """Return *what* as a text at the top left of *box*, moved inside the panel.

    The text also moves up or down until it does not cover a text of *taken*. Add it to *taken*.
    """
    width = int(_Lines((what,), _NAME_FONT).width(what)[0]) + 1
    x = max(0, min(box.x + _PAD, size.width - width - _PAD))
    y = max(11, min(box.y + 12, size.height - _PAD))
    step = 12 if y < size.height / 2 else -12
    while 11 <= y + step <= size.height - _PAD and any(
        x < other.right and other.x < x + width and abs(y - other.y) < 12 for other in taken
    ):
        y += step
    taken.append(_Box(x, y, width, 12))
    return (
        f'<text x="{x}" y="{y}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="11" fill="{_MARK}" stroke="#ffffff" stroke-width="3" '
        f'paint-order="stroke">{_clean(what)}</text>'
    )


def _outside(box: _Box, size: PanelSize) -> bool:
    return box.x >= size.width or box.y >= size.height or box.right <= 0 or box.bottom <= 0


def _edge_mark(what: str, box: _Box, size: PanelSize, taken: list[_Box]) -> list[str]:
    """Return a mark at the edge of the panel that is nearest to *box*, with *what*."""
    x = max(0, min(box.x, size.width - 8))
    y = max(0, min(box.y, size.height - 8))
    mark = _Box(x, y, 8, 8)
    return [_outline(mark), _name_mark(what, mark, size, taken)]


def _raw(record: ObjectRecord) -> tuple[_Box, str]:
    left, top, right, bottom = record.rect
    box = _Box(min(left, right), min(top, bottom), abs(right - left), abs(bottom - top))
    name = record.name
    what = record.type_name if name is None else f"{record.type_name} {name}"
    if record.children is not None:
        count = len(record.children)
        what += f" with {count} {'child' if count == 1 else 'children'}"
    return box, what


def _control(out: list[str], marks: list[str], obj: StyledObject, state: str) -> None:
    """Add the frame, the label and the text of *obj*."""
    rect: Rect = obj.rect
    box = _Box(rect.x, rect.y, rect.width, rect.height)
    frame = _frame_of(obj)

    style: Caption | ValueStyle
    if isinstance(obj, StaticText | ChangeScreen):
        style, content = obj.content, _lines(obj.content.text, obj.content.font)
        alignment = obj.content.alignment
    elif isinstance(obj, NumericEntry | NumericDisplay):
        style, content = obj.value, _Lines((_digits(obj),), obj.value.font or _FONT)
        alignment = None
    else:
        style = obj.on if state == "on" else obj.off
        content, alignment = _lines(style.text, style.font), style.alignment
    if isinstance(obj, NumericEntry | NumericDisplay):
        back = _VALUE_BACK if style.back_color is None else style.back_color
    elif isinstance(obj, StaticText):
        back = style.back_color
    else:
        back = _BACK if style.back_color is None else style.back_color
    if _transparent(obj):
        back = None

    label = _label_of(obj)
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
        if frame in (_FRAME_SIMPLE, _FRAME_3D) and face.height:
            black = face.bottom + 1 if below else face.y - 2
            white = face.bottom if below else face.y - 1
            # In the Simple frame, the black line is one pixel short on each side.
            line = face if frame == _FRAME_3D else face.inset(1, 0, 1, 0)
            out.append(_rect(_Box(line.x, black, line.width, 1), "#000000"))
            out.append(_rect(_Box(face.x, white, face.width, 1), "#ffffff"))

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

    The picture shows the layout, the texts and the colors. The editor and the panel draw some
    pixels differently. *state* is ``off`` or ``on``, and it chooses the texts and the
    colors of the buttons and the lamps.

    An object gets a magenta dashed outline on top of all objects if it has a setting that the
    preview does not draw and that may change the look. The `<title>` of the object names the
    settings. The preview draws the texts, the colors, the fonts, the alignment, the label, the
    digits and the frame types 0 (no frame), 16 (Simple) and 25 (the 3D frame of `CLASSIC`).
    These settings have no mark, because they do not change the look: the name, the description,
    the tags, the action, the screen that a button shows, the delays, the sound, the password, the
    lock, the keypad, the range, scaling, focus, notification, the parts of a visibility condition
    and the style of a numeric entry. Every other setting that an object has is marked, also if its
    value is 0. Examples are:

    - a fill effect other than Solid, blinking, visibility or interlock
    - `justify`, DATATYPE, `advanced` or a decimal point that comes from a tag
    - `object_style` of a button or a lamp
    - a frame type that the preview does not draw, and the Simple or the 3D frame of a static
      text without a back color
    - DISPLAYFRAME on an object with no frame type
    - a value in `extra` that the field cannot hold, such as a font number that was not in
      the font map

    Other marks:

    - A `RawObject` is an outline with its type and name. A group does not show its children.
    - A static text with no text, no background and no frame is an outline.
    - An object outside the panel is a small outline at the nearest edge, with its type and name.
    - A text that is too wide or too tall for its box is not cut. A red dashed rectangle marks
      it. The preview does not wrap a long text, and the editor probably wraps a static text.

    These have no mark:

    - The picture shows the first of the nine languages of a text. The `<title>` says so if
      another language has a text of its own. A text that the editor puts there itself, such as
      `On` or `STATIC TEXT`, does not count.
    - A color, a font or a frame that is None is a guess: black text, a light gray button,
      lamp and label, a white numeric entry or display, no background for a static text, Arial 12
      and a thin border. The white behind all objects is also a guess. A screen of
      `pycmore.ea9.build` sets these on each object.
    - A number shows digits, such as 1234, and not the value of a tag. A `total_digits`
      of None counts as 4, or as `fractional_digits` if that is larger. A `total_digits` of 0
      shows no digits. How the editor writes more than four digits, the comma separator and a
      number with no digit before the point is an assumption.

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
    taken: list[_Box] = []  # The names on the marks.
    for obj in screen.objects:
        if isinstance(obj, RawObject):
            box, what = _raw(obj.record)
            out.append(f"<g><title>{_clean(what)}</title></g>")
            if _outside(box, size):
                marks += _edge_mark(what, box, size, taken)
            else:
                marks += [_outline(box), _name_mark(what, box, size, taken)]
            continue
        rect = obj.rect
        box = _Box(rect.x, rect.y, rect.width, rect.height)
        what = f"{type(obj).__name__} {obj.name}"
        notes = []
        if differences := _differences(obj, state):
            notes.append(f"Not shown: {', '.join(differences)}.")
        if _nothing_to_show(obj):
            notes.append("Nothing to show.")
        outlined = bool(notes)
        if _languages_differ(obj, state):
            notes.append("The other languages differ from the first.")
        title = f"{what}. {' '.join(notes)}" if notes else what
        out.append(f"<g><title>{_clean(title)}</title>")
        outside = _outside(box, size)
        # An object outside the panel has its edge mark, and no mark for its texts.
        _control(out, [] if outside else marks, obj, state)
        out.append("</g>")
        if outside:
            marks += _edge_mark(what, box, size, taken)
        elif outlined:
            marks.append(_outline(box))
    out += marks
    out.append("</svg>")
    return "\n".join(out) + "\n"
