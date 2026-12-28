"""The texts that do not change."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from .._calls import NAME_LENGTH, Call, Common, adds
from .._draw import Face, text_lines
from .._fonts import Font, FontName
from .._object import Caption, Label, ProjectContents, StyledObject, colored
from .._rect import Rect
from .._schema import (
    END,
    FLAG,
    FRAME_TYPE,
    NAME,
    VISIBILITY,
    Alignment,
    Frame,
    LabelAlignment,
    LabelPosition,
    Prop,
    content_rows,
    rows,
)
from ..themes import STATES

if TYPE_CHECKING:
    from .._settings import TextSettings
    from ..themes import Theme

__all__ = ["StaticText", "text"]


@dataclass(frozen=True)
class StaticText(StyledObject):
    """A text that does not change.

    With `transparent`, the text has no background, and `content.back_color` has no effect.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *content_rows(500),
        *rows(("advanced", 0x11FA, FLAG), ("transparent", 0x16A9, FLAG)),
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("label", "title", "page", *STATES)
    DRAWN: ClassVar[frozenset[str]] = frozenset({"transparent"})
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"advanced"})
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"STATIC TEXT"})

    _: KW_ONLY
    content: Caption = field(default_factory=Caption)
    advanced: bool = False
    transparent: bool = False

    def fitted(self, project: ProjectContents) -> Self:
        # Without `advanced`, C-more turns the condition off when it converts the text.
        return replace(self, advanced=True) if self.visibility.enabled else self

    def standard_width(self, width: int, project: ProjectContents) -> int:
        lines = text_lines(self.content.text, self.content.font, kerned=False)
        return max(width, lines.free_width(micro=project.micro))

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        font = theme.title_font if role == "title" else theme.label_font
        return {"frame": 0, **colored("content", theme.colors(role), font)}

    def face(self, state: str) -> Face:
        content = self.content
        if self.transparent:
            content = replace(content, back_color=None)
        lines = text_lines(content.text, content.font, kerned=False)
        return Face(lines, content, content.alignment, empty=None, sunken=True)


#: EA1-PGM leaves out this font of a number or of the text in a tag when it saves.
LEFT_OUT = Font(FontName.KOYO6X8LO, 6)
_FONT = next(prop.id for prop in StaticText.SETTINGS if prop.path == "content.font")


def font_as_read(obj: StyledObject, font: Font | None, project: ProjectContents) -> Font | None:
    """Return *font*, which `read_micro` found for the value of *obj*, or the font that EA1-PGM left out."""
    if project.micro and font is None and all(item.id != _FONT for item in obj.extra):
        return LEFT_OUT
    return font


_ALIGNMENTS = {
    LabelAlignment.LEFT: Alignment.LEFT,
    LabelAlignment.CENTER: Alignment.CENTER,
    LabelAlignment.RIGHT: Alignment.RIGHT,
}
#: The fields that a text for the label of an object takes from the object.
KEPT = ("locked", "visibility", "added_by", "known_tags", "in_stack")

LABEL_SPACE = 4
"""The pixels that `label_height` adds to the lines of a label."""


def label_height(label: Label | None, *, micro: bool = False) -> int:
    """Return the height that a `StaticText` for *label* needs, or 0 without a label."""
    if label is None:
        return 0
    lines = text_lines(label.text, label.font, kerned=False)
    return (lines.micro_height if micro else lines.line_height) * len(lines.lines) + LABEL_SPACE


def without_label(
    rect: Rect, label: Label | None, *, micro: bool = False, edges: int = 0
) -> tuple[Rect, Rect | None]:
    """Return the rectangles for an object and for a `StaticText` with its *label*, both inside *rect*.

    *edges* is the height that the `StaticText` needs for a frame, besides `LABEL_SPACE`.
    """
    if label is None:
        return rect, None
    high = max(1, min(label_height(label, micro=micro) + edges, rect.height - 1))
    rest = max(1, rect.height - high)
    upper, lower = (rest, high) if label.position == LabelPosition.BOTTOM else (high, rest)
    first = Rect(rect.x, rect.y, rect.width, upper)
    second = Rect(rect.x, rect.bottom - lower, rect.width, lower)
    return (first, second) if label.position == LabelPosition.BOTTOM else (second, first)


def label_text(obj: StyledObject, label: Label, rect: Rect) -> StaticText:
    """Return a text in *rect* that shows *label*, the label of *obj*."""
    end = "_Label"
    kept: dict[str, Any] = {name: getattr(obj, name) for name in KEPT}
    return StaticText(
        obj.name[: NAME_LENGTH - len(end)] + end,
        rect,
        is_label=True,
        micro=obj.micro,
        frame=Frame.NONE,
        content=Caption(
            label.text,
            label.text_color,
            label.back_color,
            label.back_effect,
            label.font,
            _ALIGNMENTS.get(label.alignment, Alignment.CENTER),
        ),
        **kept,
    )


@adds(StaticText, size=(None, 32), small=(None, 24), prefix="ST")
def text(
    text: str,
    *,
    role: str = "label",
    **common: Unpack[Common[TextSettings]],
) -> None:
    """Add a text that does not change.

    It has no standard width, so it is as wide as its container unless you give it
    ``width=``. In a row that is too long, it is as wide as its longest line. Its standard height has
    room for one line, or for as many as the line breaks in the text make. For a text that C-more breaks at a
    space, pass ``height=``. ``font=`` replaces the font of the theme.

    *role* is ``label``, ``title`` or ``page``, or a role of `lamp` for a text that stands for a state:
    ``text("Too hot", role="danger", visible=when("Temperature", ">", 90))``.

    The background has the color of the area below the text. Pass
    ``settings={"transparent": True}`` to show what is behind the text, such as a picture.
    """
    call = Call("text", text, common)
    call.text("text", text, "content.text")
    call.place(role)
