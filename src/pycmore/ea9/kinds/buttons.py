"""The buttons that change a tag."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import KW_ONLY, dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Unpack

from .._calls import Call, Common, adds
from .._draw import Face, text_lines
from .._object import Caption, Label, ProjectContents, StyledObject, colored
from .._schema import (
    DELAY_TIMES,
    DISCRETE,
    END,
    FLAG,
    FRAME_TYPE,
    LABEL,
    LIBRARY_SOUND,
    NAME,
    OFF,
    ON,
    PASSWORD,
    STYLE,
    VISIBILITY,
    ButtonAction,
    Choice,
    ObjectStyle,
    Prop,
    SoundType,
    choice,
    rows,
    tag_row,
)

if TYPE_CHECKING:
    from ..themes import Theme

__all__ = ["PushButton", "button"]


@dataclass(frozen=True)
class PushButton(StyledObject):
    """A button that changes a discrete tag.

    `write_ea9` refuses the sound `SoundType.SOUND_LIBRARY`, because pycmore cannot check its name.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE),
        *rows(("action", 0x2673, choice(ButtonAction))),
        *STYLE,
        *ON,
        *OFF,
        *LABEL,
        *rows(
            ("press_delay", 0x13B9, FLAG),
            ("press_delay_time", 0x23BA, Choice(DELAY_TIMES)),
            ("release_delay", 0x13BB, FLAG),
            ("release_delay_time", 0x23BC, Choice(DELAY_TIMES)),
            ("sound", 0x23BD, choice(SoundType)),
        ),
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("neutral", "start", "stop", "reset", "run")
    PRESSABLE: ClassVar[bool] = True
    # What a press does and how long it takes, and the sound. SOUNDNAME, PASSWORDMASTER and
    # PASSWORDGROUP have no field.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"action", "press_delay", "press_delay_time", "release_delay", "release_delay_time"}
        | {"sound", 0x13B9, 0x23BA, 0x13BB, 0x23BC, 0x23BD, 0x63BE, 0x141C, 0x241D}
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"PUSH BUTTON", "PUSHBUTTON", "On", "Off"})

    _: KW_ONLY
    tag: str | None = None
    action: ButtonAction | None = None
    object_style: ObjectStyle | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    press_delay: bool = False
    press_delay_time: int | None = None
    release_delay: bool = False
    release_delay_time: int | None = None
    sound: SoundType | None = None
    password: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            "frame": theme.frame,
            **colored("on", theme.pressed or colors, theme.button_font),
            **colored("off", colors, theme.button_font),
        }

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.sound == SoundType.SOUND_LIBRARY:
            yield (
                f"sound is SOUND_LIBRARY. {LIBRARY_SOUND} Pass SoundType.BEEP, or leave sound out."
            )

    def face(self, state: str) -> Face:
        shown, other = (self.on, "off") if state == "on" else (self.off, "on")
        return Face(
            text_lines(shown.text, shown.font), shown, shown.alignment, unused=frozenset({other})
        )


@adds(PushButton, size=(160, 80), prefix="PB")
def button(
    text: str,
    *,
    tag: object,
    on: str | None = None,
    role: str = "neutral",
    action: ButtonAction = ButtonAction.MOMENTARY_ON,
    **common: Unpack[Common],
) -> None:
    """Add a push button that changes a discrete tag.

    The panel shows *text* while the tag is off, and *on* while the tag is on. Without *on*, it
    shows *text* in both states.

    By default, the tag is on while the operator presses the button. The editor's own default
    is Toggle. Pass ``action=ButtonAction.TOGGLE`` for it. *tag* is the name of a tag, or an
    object with a `name`. *role* is ``neutral``, ``start``, ``stop``, ``reset`` or ``run``.
    """
    call = Call("button", text, common)
    call.text("text", text, "off.text", "on.text")
    if on is None:
        call.decide("text", "on.text", instead="on")
    else:
        call.text("on", on, "on.text")
    if isinstance(action, ButtonAction):
        call.set("action", action, {"action": action})
    else:
        call.wrong("action", action, "Pass a ButtonAction.")
    call.tag(tag)
    call.place(role)
