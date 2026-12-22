"""The buttons that show another screen."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Unpack

from .. import _layout
from .._calls import Call, Common, adds
from .._draw import Face, text_lines
from .._object import Caption, ProjectContents, StyledObject, colored
from .._schema import END, FRAME_TYPE, LAST_SCREEN, NAME, VISIBILITY, Int, Prop, content_rows, rows

if TYPE_CHECKING:
    from ..themes import Theme

__all__ = ["ChangeScreen", "screen_button"]

_GOTOSCREEN, _SCREENNAME = 0x26A4, 0x66A6
_OTHER_TARGET = "With it, the button can show another screen than `screen`."


@dataclass(frozen=True)
class ChangeScreen(StyledObject):
    """A button that shows another screen.

    `screen` is the number of that screen. It is None for an object that was read from a file
    without the number. The editor leaves out the number 1. So such a button shows screen 1,
    unless its `extra` has GOTOSCREEN or SCREENNAME. With one of them, the button can go to
    another target, such as the previous screen or a screen by its name. `write_ea9` refuses
    both settings. It also refuses a `screen` that is not in the project.
    """

    # The table has only the IDs of this type. Each rule is that of the same ID in PushButton,
    # NumericEntry or StaticText, with two exceptions. SCREENNUMBER is in none of them. The limit of
    # the text is not known, so pycmore uses the 40 characters of a push button.
    # The EA9 editor 6.80 opened and saved a button with all of these settings, and it changed none.
    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(("screen", 0x36A5, Int(1, LAST_SCREEN))),
        *content_rows(40),
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("neutral", "current")
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = {
        _GOTOSCREEN: _OTHER_TARGET,
        _SCREENNAME: _OTHER_TARGET,
    }
    # Which screen a press shows, and PASSWORD, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"screen", _GOTOSCREEN, _SCREENNAME, 0x141B, 0x141C, 0x241D}
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"Screen"})

    _: KW_ONLY
    screen: int | None = None
    content: Caption = field(default_factory=Caption)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("content", theme.colors(role), theme.button_font),
        }

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.screen is None:
            yield "screen is None. Pass the number of a screen."
        elif self.screen not in project.screens:
            yield f"screen is {self.screen}. There is no screen with that number in screens."

    def face(self, state: str) -> Face:
        content = self.content
        return Face(text_lines(content.text, content.font), content, content.alignment)


@adds(ChangeScreen, size=(160, 80), prefix="SB")
def screen_button(
    text: str,
    *,
    to: int,
    role: str | None = None,
    **common: Unpack[Common],
) -> None:
    """Add a push button that shows the screen with the number *to*.

    `write_ea9` refuses the project if it has no screen with that number.

    *role* is ``neutral`` or ``current``. Without *role*, a button whose *to* is its own screen
    gets ``current``. Any other button gets ``neutral``. ``current`` has the colors of the title
    bar, unless the theme sets its own. `PLANT_DARK` does.
    If each screen has the same row of buttons, the row therefore shows which screen is open.
    """
    call = Call("screen_button", text, common)
    call.text("text", text, "content.text")
    if to is None:
        call.wrong("to", to, "Pass the number of a screen.")
    else:
        call.set("to", to, {"screen": to})
    if role is None:
        role = "current" if to == _layout.screen_number() else "neutral"
    call.place(role)
