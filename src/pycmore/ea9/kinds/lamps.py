"""The lamps that show a tag."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from .._calls import Call, Common, adds
from .._draw import Face, text_lines
from .._object import Caption, Label, StyledObject, colored
from .._schema import (
    DISCRETE,
    END,
    FRAME_TYPE,
    LABEL,
    NAME,
    OFF,
    ON,
    STYLE,
    VISIBILITY,
    ObjectStyle,
    Prop,
    tag_row,
)
from .._sizes import BUTTON, SMALL_BUTTON

if TYPE_CHECKING:
    from .._settings import LampSettings
    from ..themes import Theme

__all__ = ["IndicatorLight", "lamp"]


@dataclass(frozen=True)
class IndicatorLight(StyledObject):
    """A lamp that shows a discrete tag."""

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE, writes=False),
        *STYLE,
        *ON,
        *OFF,
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("run", "warning", "fault")
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"INDICATOR LIGHT", "On", "Off"})

    _: KW_ONLY
    tag: str | None = None
    object_style: ObjectStyle | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("on", theme.colors(role), theme.button_font),
            **colored("off", theme.idle, theme.button_font),
        }

    def face(self, state: str) -> Face:
        shown, other = (self.on, "off") if state == "on" else (self.off, "on")
        lines = text_lines(shown.text, shown.font)
        return Face(lines, shown, shown.alignment, sunken=True, unused=frozenset({other}))


@adds(IndicatorLight, size=BUTTON, small=SMALL_BUTTON, prefix="IL")
def lamp(
    label: str,
    *,
    tag: object,
    on: str = "ON",
    off: str = "OFF",
    role: str = "run",
    look: Literal["style_1", "style_2"] | None = None,
    **common: Unpack[Common[LampSettings]],
) -> None:
    """Add a lamp that shows a discrete tag, with *label* above it.

    The lamp shows *on* or *off*. *role* is ``run``, ``warning`` or ``fault``. It sets the
    color of the lamp while the tag is on.
    """
    call = Call("lamp", label, common, look=look)
    call.label(label)
    call.text("on", on, "on.text")
    call.text("off", off, "off.text")
    call.tag(tag)
    call.place(role)
