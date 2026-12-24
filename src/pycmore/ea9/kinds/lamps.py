"""The lamps that show a tag."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field, replace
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
    LanguageText,
    ObjectStyle,
    Prop,
    tag_row,
)
from .._sizes import BUTTON, SMALL_BUTTON

if TYPE_CHECKING:
    from .._settings import LampSettings
    from ..themes import Theme

__all__ = ["IndicatorLight", "lamp"]

LAMP_ROLES = ("run", "warning", "fault")
"""The roles of a lamp, which give it a color while its tag is on."""
# The EA9 editor allows 40 characters. C-more 9.03 kept 600, and showed 500 in its simulator.
_TEXT = LanguageText(500)


@dataclass(frozen=True)
class IndicatorLight(StyledObject):
    """A text for each state of a discrete tag, as a lamp or as a text to read.

    With the role `reading`, both texts have the same colors. The other roles are those of a lamp.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE, writes=False),
        *STYLE,
        *(replace(prop, rule=_TEXT) if prop.path.endswith(".text") else prop for prop in ON + OFF),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = (*LAMP_ROLES, "reading")
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"INDICATOR LIGHT", "On", "Off"})

    _: KW_ONLY
    tag: str | None = None
    object_style: ObjectStyle | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        reading = role == "reading"
        font = theme.value_font if reading else theme.button_font
        return {
            "frame": theme.frame,
            **colored("on", theme.colors(role), font),
            **colored("off", theme.reading if reading else theme.idle, font),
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
    look: Literal["rectangle", "round"] | None = None,
    **common: Unpack[Common[LampSettings]],
) -> None:
    """Add a lamp that shows a discrete tag, with *label* above it.

    The lamp shows *on* or *off*. *role* is ``run``, ``warning`` or ``fault``. It sets the
    color of the lamp while the tag is on.

    Each text has at most 500 characters, or 40 on a C-more Micro. C-more continues a long text on the next
    line, and cuts off what does not fit. pycmore gives a warning about such a text. Pass ``width=`` and
    ``height=`` for it. For a text without a color, use `text_display`.
    """
    call = Call("lamp", label, common, look=look)
    call.label(label)
    call.text("on", on, "on.text")
    call.text("off", off, "off.text")
    call.tag(tag)
    if role not in LAMP_ROLES:
        call.wrong("role", role, f"Pass one of {', '.join(LAMP_ROLES)}.")
        role = LAMP_ROLES[0]
    call.place(role)
