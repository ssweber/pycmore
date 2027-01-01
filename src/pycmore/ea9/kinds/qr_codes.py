"""The QR codes."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Unpack
from urllib.parse import quote

from .._calls import Call, Common, adds, held_text
from .._draw import (
    LIGHT_GRAY,
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    add_text,
    draw_control,
    rect_element,
    stroke_element,
    text_edges,
    text_lines,
)
from .._fonts import Font
from .._object import Label, ProjectContents, StyledObject, ValueStyle
from .._palette import contrast
from .._schema import (
    COLOR,
    EFFECT,
    END,
    FRAME_TYPE,
    LABEL,
    LANGUAGES,
    NAME,
    VISIBILITY,
    Alignment,
    Int,
    Prop,
    Text,
    choice,
    rows,
)
from .._values import shown
from .._warned import NAME as OBJECT
from .._warned import Flaw

if TYPE_CHECKING:
    from .._rect import Rect
    from .._settings import QrSettings
    from ..themes import Theme

__all__ = ["QR", "QrCorrection", "qr"]


class QrCorrection(IntEnum):
    """How much of a QR code can be dirty or covered: 7%, 15%, 25% or 30%, in this order."""

    LOW = 0
    MEDIUM = 1
    QUARTILE = 2
    HIGH = 3


# The most characters in each version of a code, from version 1, as the standard of QR codes has them.
_CHARACTERS = {
    QrCorrection.LOW: (
        *(17, 32, 53, 78, 106, 134, 154, 192, 230, 271, 321, 367, 425, 458, 520, 586, 644, 718),
        *(792, 858, 929, 1003, 1091, 1171, 1273, 1367, 1465, 1528, 1628, 1732, 1840, 1952, 2068),
        *(2188, 2303, 2431, 2563, 2699, 2809, 2953),
    ),
    QrCorrection.MEDIUM: (
        *(14, 26, 42, 62, 84, 106, 122, 152, 180, 213, 251, 287, 331, 362, 412, 450, 504, 560, 624),
        *(666, 711, 779, 857, 911, 997, 1059, 1125, 1190, 1264, 1370, 1452, 1538, 1628, 1722, 1809),
        *(1911, 1989, 2099, 2213, 2331),
    ),
    QrCorrection.QUARTILE: (
        *(11, 20, 32, 46, 60, 74, 86, 108, 130, 151, 177, 203, 241, 258, 292, 322, 364, 394, 442),
        *(482, 509, 565, 611, 661, 715, 751, 805, 868, 908, 982, 1030, 1112, 1168, 1228, 1283),
        *(1351, 1423, 1499, 1579, 1663),
    ),
    QrCorrection.HIGH: (
        *(7, 14, 24, 34, 44, 58, 64, 84, 98, 119, 137, 155, 177, 194, 220, 250, 280, 310, 338),
        *(382, 403, 439, 461, 511, 535, 593, 625, 658, 698, 742, 790, 842, 898, 958, 983, 1051),
        *(1093, 1139, 1219, 1273),
    ),
}
#: C-more 9.03 leaves this many pixels free, together at both sides of the code.
_MARGIN = 8
#: The least pixels of a square without a warning, about 0.6 mm on a CM5-T4W. This is a guess. Nobody has
#: scanned a code on a panel.
_PIXELS = 3
#: The empty squares that the standard wants around the code, together at both sides.
_QUIET = 8
#: The least contrast of the color around the code with the black of the code.
_LIGHT = 7
_NOTE = Font("Arial", 9)


def _text_problem(text: str, correction: QrCorrection | None, version: int | None) -> str | None:
    """Return why C-more would show a wrong code or none for *text*, or None."""
    if not text.strip():
        return "Pass the text that the code holds, such as a web address."
    for char in text:
        if char == "\t":
            return "It has a tab. C-more leaves out the tab and what comes after it. Use a space."
        if not char.isascii():
            reason = (
                f"{char!r} is not an ASCII character, and C-more would cut off the end of the text. Write it "
                "without this character."
            )
            with contextlib.suppress(UnicodeEncodeError):  # Half of a surrogate pair has no code.
                reason += f" In a web address, write {quote(char)} for it."
            return reason
    correction = correction or QrCorrection.LOW
    most = _CHARACTERS[correction][(version or 0) - 1]
    if len(text) <= most:
        return None
    limits = [f"error_correction {shown(correction)}"] if correction else []
    limits += [f"version {version}"] if version else []
    breaks = " A line break counts as two characters." if "\r\n" in text else ""
    return (
        f"It has {len(text)} characters, and a QR code holds at most {most}"
        f"{' with ' if limits else ''}{' and '.join(limits)}. Pass a shorter text.{breaks}"
    )


@dataclass(frozen=True)
class _QrText(Text):
    """The text of a code.

    The EA9 editor stores it once for each of the nine languages, with a tab between them. This class reads nine equal
    texts as one. In the simulator of the editor, a code with different texts changed with the language of the panel.
    """

    def decode(self, stored: Any) -> Any:
        if isinstance(stored, str):
            texts = stored.removesuffix("\t").split("\t")
            if len(texts) == LANGUAGES and len(set(texts)) == 1:
                stored = texts[0]
        return super().decode(stored)


@dataclass(frozen=True)
class QR(StyledObject):
    """A QR code with a text.

    C-more draws the code in black on a white square. `back_color` is the color around it. If `version` or
    `mask` is None or 0, C-more chooses it. A `mask` of 1 to 8 is the pattern 0 to 7 of the standard.

    `write_ea9` refuses a text that C-more would cut off or show as an error, and an object that is too small
    for its code. It also refuses an object without a text, because C-more would show the address of its maker.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("text", 0x628B, _QrText(2953)),
            ("back_color", 0x30DA, COLOR),
            ("back_effect", 0x328D, EFFECT),
            ("alignment", 0x2456, choice(Alignment)),
            ("error_correction", 0x2898, choice(QrCorrection)),
            ("version", 0x3899, Int(0, 40)),
            ("mask", 0x289C, Int(0, 8)),
        ),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    DRAWN: ClassVar[frozenset[str]] = frozenset({"text", "back_color", "alignment"})
    PLAIN: ClassVar[Mapping[str, object]] = {"back_effect": 0}
    # They change the squares of the code, which the preview does not show.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"error_correction", "version", "mask"})
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"QR"})

    _: KW_ONLY
    text: str | None = None
    back_color: int | None = None
    back_effect: int | None = None
    alignment: Alignment | None = None
    error_correction: QrCorrection | None = None
    version: int | None = None
    mask: int | None = None
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"frame": theme.frame, "back_color": WHITE}

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if reason := _text_problem(self.text or "", self.error_correction, self.version):
            yield f"text is {shown(self.text)}. {reason}"
        elif reason := self.size_problem(self.rect, touch=0, project=project):
            yield f"rect is {self.rect.width} x {self.rect.height} pixels. {reason}"

    def _squares(self) -> int:
        """Return how many squares each side of the code has, or 0 if there is no code."""
        text = self.text or ""
        if _text_problem(text, self.error_correction, self.version):
            return 0
        most = _CHARACTERS[self.error_correction or QrCorrection.LOW]
        version = self.version or next(n for n, limit in enumerate(most, 1) if len(text) <= limit)
        return 17 + 4 * version

    def _edges(self) -> tuple[int, int]:
        """Return what the label and the frame take from the width and from the height."""
        return text_edges(self.shown_frame(), self.shown_label(), groove=False)

    def _pixels(self, rect: Rect) -> int:
        """Return how many pixels wide C-more 9.03 draws each square of the code."""
        across, down = self._edges()
        room = min(rect.width - across, rect.height - down)
        return max(0, (room - _MARGIN) // max(1, self._squares()))

    def _needs(self, pixels: int, margin: int = _MARGIN) -> tuple[int, int]:
        """Return the least width and height for squares of *pixels*, with *margin* around the code."""
        side = self._squares() * pixels + margin
        across, down = self._edges()
        return side + across, side + down

    def standard_width(self, width: int, project: ProjectContents) -> int:
        if width == 1:
            return self._needs(1)[0]  # The layout asks for the least width.
        return max(width, self._needs(_PIXELS, _QUIET * _PIXELS)[0])

    def standard_height(self, height: int, project: ProjectContents) -> int:
        return max(height, self._needs(_PIXELS, _QUIET * _PIXELS)[1])

    def ways_narrower(self, width: int, project: ProjectContents, fits: int) -> list[str]:
        return ["pass a shorter text"]

    def _larger(self, pixels: int) -> str:
        width, height = self._needs(pixels)
        return f"Make it at least {width} x {height} pixels{self.or_thinner_frame()}, or pass a shorter text."

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        if not self._squares() or self._pixels(rect):
            return None
        return f"C-more would show an error in place of the code. {self._larger(1)}"

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        pixels = self._pixels(rect)
        if not self._squares() or not 0 < pixels < _PIXELS:
            return None
        wide = f"{pixels} pixel{'s' if pixels > 1 else ''}"
        text = f"Each square of its code is {wide} wide, and a phone may not read that. {self._larger(_PIXELS)}"
        short = f"each square of {OBJECT} is {wide} wide, and a phone may not read that"
        return Flaw(text, kind="drawing", short=short, advice=("Make it larger.",))

    def draw(self, canvas: Canvas, state: str) -> None:
        """Draw three corners and the text. A reader must see that this is no real code."""
        back = LIGHT_GRAY if self.back_color is None else self.back_color
        face = Face(Lines((), _NOTE), ValueStyle(back_color=back))
        room = draw_control(canvas, self.rect, self.shown_frame(), self.shown_label(), face)
        pixels = self._pixels(self.rect)
        side = min(self._squares() * pixels, room.width, room.height)
        if side < 1:
            return
        column, row = divmod(Alignment.CENTER if self.alignment is None else self.alignment, 3)[
            ::-1
        ]
        x = room.x + (room.width - side) * column // 2
        y = room.y + (room.height - side) * row // 2
        out, corner = canvas.out, 7 * pixels
        out.append(rect_element(Box(x, y, side, side), "#ffffff"))
        out.append(stroke_element(Box(x, y, side, side), "#808080", ' stroke-dasharray="2 2"'))
        for across, down in ((x, y), (x + side - corner, y), (x, y + side - corner)):
            for inset, color in ((0, "#000000"), (pixels, "#ffffff"), (2 * pixels, "#000000")):
                part = Box(across, down, corner, corner).inset(inset, inset, inset, inset)
                out.append(rect_element(part, color))
        lines = text_lines(self.text, _NOTE)
        # A long text ends at the edge of the code.
        middle = Box(x, y + corner, side, max(0, side - 2 * corner))
        place = " ".join(map(str, (middle.x, middle.y, middle.width, middle.height)))
        out.append(
            f'<svg x="{middle.x}" y="{middle.y}" width="{middle.width}" height="{middle.height}" '
            f'viewBox="{place}">'
        )
        fits = lines.width(max(lines.lines, key=len))[0] <= middle.width - 4
        alignment = Alignment.CENTER if fits else Alignment.LEFT
        add_text(canvas, lines, middle, 0, alignment, checked=True)
        out.append("</svg>")

    def remark(self) -> str | None:
        return "The picture shows the text and three corners, and not the real code."


@adds(QR, size=(160, 160), small=(110, 110), labeled=((160, 184), (110, 128)), prefix="QR")
def qr(text: str, *, label: str | None = None, **common: Unpack[Common[QrSettings]]) -> None:
    """Add a QR code with *text*, such as the web address of a manual.

        qr("https://example.com/manual", label="Manual")

    The text can have only ASCII characters, at most 2953. It is the same in every language of the panel. A
    longer text needs a larger code. pycmore makes the object larger if no size is given, and warns if a
    size leaves less than 3 pixels for each square of the code.

    The code is black on white in every theme. The preview shows the text and three corners, and not the real
    code. A program read the codes in the pictures of C-more and of its simulator. Nobody has scanned one on
    a panel. So scan it with a phone before you rely on it.
    """
    call = Call("qr", text, common, label=label)
    # `place` reports a wrong value of these settings itself.
    rules = {prop.path: prop.rule for prop in QR.SETTINGS}
    given: list[Any] = [
        None if rules[path].check(value := call.setting(path)) else value
        for path in ("error_correction", "version", "back_color")
    ]
    correction, version, back = given
    call.decide("text", "text")
    if (held := held_text("text", text, call.problems)) is not None:
        if reason := _text_problem(held, correction, version):
            call.wrong("text", text, reason)
        else:
            call.set("text", text, {"text": held})
    if back is not None and contrast(0, back) < _LIGHT:
        said = (
            f"has the back_color {back}, which is dark. A phone may not find the code on it. Pass a lighter "
            "color, such as 15."
        )
        short = f"a phone may not find {OBJECT} on the dark back_color {back}"
        advice = ("Pass a lighter back_color, such as 15.",)
        call.warnings.append(Flaw(said, kind="drawing", short=short, advice=advice))
    call.place("reading")
