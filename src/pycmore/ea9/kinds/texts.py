"""The texts that do not change."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from .._calls import Call, Common, adds
from .._draw import Face, text_lines
from .._fonts import Font
from .._object import Caption, ProjectContents, StyledObject, colored
from .._schema import END, FLAG, FRAME_TYPE, NAME, VISIBILITY, Prop, content_rows, rows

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
    ROLES: ClassVar[tuple[str, ...]] = ("label", "title", "page")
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


@adds(StaticText, size=(None, 32), small=(None, 24), prefix="ST")
def text(
    text: str,
    *,
    role: str = "label",
    font: Font | None = None,
    **common: Unpack[Common[TextSettings]],
) -> None:
    """Add a text that does not change.

    It has no standard width, so it is as wide as its container unless you give it
    ``width=``. In a row that is too long, it is as wide as its longest line. Its standard height has
    room for one line, or for as many as the line breaks in the text make. For a text that C-more breaks at a
    space, pass ``height=``. *role* is ``label``, ``title`` or ``page``. *font* replaces the font that the theme has for the role.

    The background has the color of the area below the text. Pass
    ``settings={"transparent": True}`` to show what is behind the text, such as a picture.
    """
    call = Call("text", text, common, font=font)
    call.text("text", text, "content.text")
    call.place(role)
