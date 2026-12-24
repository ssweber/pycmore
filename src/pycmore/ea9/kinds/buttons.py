"""The buttons that change a tag."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from .. import _blocks
from .._calls import Call, Common, adds
from .._draw import (
    Box,
    Canvas,
    Face,
    add_text,
    decimal,
    draw_control,
    fit_text,
    rect_element,
    stroke_element,
    text_lines,
)
from .._object import Caption, Label, ProjectContents, StyledObject, ValueStyle, colored
from .._schema import (
    COLOR,
    DELAYED_PASSWORD,
    DISCRETE,
    END,
    FLAG,
    FONT,
    FRAME_TYPE,
    LABEL,
    LIBRARY_SOUND,
    NAME,
    NO_INTERLOCK,
    OFF,
    ON,
    PASSWORD,
    STYLE,
    VISIBILITY,
    ActionName,
    Alignment,
    ButtonAction,
    LanguageText,
    ObjectStyle,
    Press,
    Prop,
    Seconds,
    SoundType,
    TagRef,
    choice,
    group,
    listed,
    rows,
    tag_row,
)
from .._sizes import BUTTON, LABELED_BUTTON, SMALL_BUTTON

if TYPE_CHECKING:
    from .._settings import ButtonSettings, SwitchSettings
    from ..themes import Theme

__all__ = [
    "IndicatorButton",
    "PushButton",
    "Switch",
    "SwitchStyle",
    "button",
    "switch",
]

ACTION = rows(("action", 0x2673, choice(ButtonAction)))
PRESS = rows(
    ("press_delay", 0x13B9, FLAG),
    ("press_delay_seconds", 0x23BA, Seconds()),
    ("release_delay", 0x13BB, FLAG),
    ("release_delay_seconds", 0x23BC, Seconds()),
    ("sound", 0x23BD, choice(SoundType)),
)
_MOMENTARY = (ButtonAction.MOMENTARY_ON, ButtonAction.MOMENTARY_OFF)
_EFFECTS: Mapping[ButtonAction, object] = {
    ButtonAction.TOGGLE: Press.TOGGLE,
    ButtonAction.MOMENTARY_ON: Press.MOMENTARY_ON,
    ButtonAction.MOMENTARY_OFF: Press.MOMENTARY_OFF,
    ButtonAction.SET_ON: True,
    ButtonAction.SET_OFF: False,
}
# The roles of a lamp that only a button with a lamp has.
_LAMP_ROLES = ("warning", "fault")
# SOUNDNAME, PASSWORDMASTER and PASSWORDGROUP. They have no field.
_NO_FIELD = (0x63BE, 0x141C, 0x241D)


@dataclass(frozen=True)
class _Button(StyledObject):
    """The fields that every button that changes a discrete tag has.

    `write_ea9` refuses these, because they have no effect:

    - a release delay with an action that is not momentary
    - the time of a delay that is not on

    It also refuses a button with no `tag`, an interlock in `extra`, because C-more drops it, and
    every `password`.
    """

    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    # What a press does and how long it takes, and the sound.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        item for prop in (*ACTION, *PRESS) for item in (prop.path, prop.id)
    ) | frozenset(_NO_FIELD)

    _: KW_ONLY
    tag: str | None = None
    action: ButtonAction | None = None
    label: Label = field(default_factory=Label)
    press_delay: bool = False
    press_delay_seconds: float | None = None
    release_delay: bool = False
    release_delay_seconds: float | None = None
    sound: SoundType | None = None
    password: bool = False

    def press_effect(self) -> dict[str, object]:
        # Without an action, C-more toggles the tag.
        effect = _EFFECTS[self.action or ButtonAction.TOGGLE]
        return dict.fromkeys(super().press_effect(), effect)

    def looks_same(self) -> bool:
        return getattr(self, "on", None) == getattr(self, "off", None)

    def seen_tags(self) -> set[str]:
        used = {path: name for path, name, _ in self.used_tags()}
        # A button with `lamp` shows that tag, and not the one that it changes.
        state = used.pop("lamp", used.get("tag"))
        used.pop("tag", None)
        return {*used.values(), *([] if state is None or self.looks_same() else [state])}

    def ignored(self) -> dict[str, str]:
        found = {}
        if self.action in _MOMENTARY:
            state = "on" if self.action == ButtonAction.MOMENTARY_ON else "off"
            found["password"] = (
                f"action is 'momentary_{state}'. C-more has no password for a momentary action, so "
                "anyone could press the button. Leave password out. For a password, pass "
                f"'set_{state}' or 'toggle', and set the password in C-more after the import. With "
                f"these actions, the tag stays {state} after the operator lets go."
            )
        else:
            if self.press_delay:
                found["password"] = DELAYED_PASSWORD
            found["release_delay"] = found["release_delay_seconds"] = (
                "only the actions 'momentary_on' and 'momentary_off' have a release delay. Leave it "
                "out, or pass one of these actions. With these, the tag changes back after the "
                "operator lets go."
            )
        return found

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.sound == SoundType.SOUND_LIBRARY:
            yield f"sound is 'sound_library'. {LIBRARY_SOUND} Pass 'beep', or leave sound out."
        ignored = self.ignored()
        for path in ("press_delay", "release_delay"):
            name = f"{path}_seconds"
            time = getattr(self, name)
            if time is not None and not getattr(self, path) and name not in ignored:
                yield (
                    f"{name} is {time}. It has no effect, because {path} is not on. Set "
                    f"{path} to True."
                )


@dataclass(frozen=True)
class _TextButton(_Button):
    """A button with a text for each state of its bit."""

    _: KW_ONLY
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)


@dataclass(frozen=True)
class PushButton(_TextButton):
    """A button that changes a discrete tag and shows it.

    `write_ea9` refuses the sound `"sound_library"`, because pycmore cannot check its name.
    It also refuses a button with no `tag`, every `password`, and these settings, because they have no
    effect:

    - `release_delay` with an action that is not momentary
    - an interlock in `extra`
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE, writes=True),
        *ACTION,
        *STYLE,
        *ON,
        *OFF,
        *LABEL,
        *PRESS,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("neutral", "start", "stop", "reset", "run")
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"PUSH BUTTON", "PUSHBUTTON", "On", "Off"})

    _: KW_ONLY
    object_style: ObjectStyle | None = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            "frame": theme.frame,
            **colored("on", theme.pressed or colors, theme.button_font),
            **colored("off", colors, theme.button_font),
        }

    def face(self, state: str) -> Face:
        shown, other = (self.on, "off") if state == "on" else (self.off, "on")
        return Face(
            text_lines(shown.text, shown.font), shown, shown.alignment, unused=frozenset({other})
        )


def _set_texts(call: Call, text: object, on: object) -> None:
    """Set the texts of a button. Without *on*, both states have *text*."""
    call.text("text", text, "off.text", "on.text")
    if on is None:
        call.decide("text", "on.text", instead="on")
    else:
        call.text("on", on, "on.text")


def _set_action(call: Call, action: object) -> None:
    if action is None:
        call.wrong("action", action, f"Pass one of {listed(ButtonAction)}.")
    else:
        call.set("action", action, {"action": action})


def _set_lamp(call: Call, lamp: object, tag: str | None) -> None:
    """Set the bit *lamp* that lights a button. *tag* is the name of the tag that a press changes."""
    if call.tag(lamp, "lamp", "lamp") == tag and tag is not None:
        call.wrong(
            "lamp", lamp, "It is the same as tag. Leave lamp= out, and the button shows its tag."
        )


@dataclass(frozen=True)
class IndicatorButton(_TextButton):
    """A button that changes the discrete tag `tag`, and shows the discrete tag `lamp`.

    The button has the text and the colors of `on` while `lamp` is on. `write_ea9` refuses a
    button that has only one of the two tags. It also refuses the sound `"sound_library"`,
    because pycmore cannot check its name, and the settings that `PushButton` refuses.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("tag", 0x3067, TagRef(DISCRETE, needed=True, writes=True)),  # BUTTONTAGID
            ("lamp", 0x3066, TagRef(DISCRETE, needed=True, writes=False)),  # INDICATORTAGID
        ),
        *ACTION,
        *STYLE,
        *ON,
        *OFF,
        *LABEL,
        *PRESS,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = (*PushButton.ROLES, *_LAMP_ROLES)
    NO_LOOK: ClassVar[frozenset[str | int]] = _Button.NO_LOOK | {"lamp"}
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"INDICATOR BUTTON", "On", "Off"})
    MICRO_ADVICE: ClassVar[str] = "Leave lamp= out, and add a lamp for that bit."

    _: KW_ONLY
    lamp: str | None = None
    object_style: ObjectStyle | None = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("on", theme.colors(role), theme.button_font),
            # A Stop without a lamp has its color in both states too.
            **colored(
                "off", theme.colors(role) if role == "stop" else theme.neutral, theme.button_font
            ),
        }

    def face(self, state: str) -> Face:
        shown, other = (self.on, "off") if state == "on" else (self.off, "on")
        return Face(
            text_lines(shown.text, shown.font), shown, shown.alignment, unused=frozenset({other})
        )


@adds(
    PushButton,
    IndicatorButton,
    size=BUTTON,
    small=SMALL_BUTTON,
    labeled=LABELED_BUTTON,
    prefix="PB",
)
def button(
    text: str,
    *,
    tag: object,
    lamp: object = None,
    on: str | None = None,
    role: str | None = None,
    action: ActionName = "momentary_on",
    label: str | None = None,
    look: Literal["rectangle", "round"] | None = None,
    press_delay: float | None = None,
    **common: Unpack[Common[ButtonSettings]],
) -> None:
    """Add a push button that changes the discrete tag *tag*.

    The panel shows *text* while the tag is off, and *on* while the tag is on. Without *on*, it
    shows *text* in both states.

    If the PLC decides whether a press has an effect, pass *lamp* too. *tag* is then the command, such as
    ``"Pump1_Start"``, and *lamp* is the bit that lights the button, such as ``"Pump1_Run"``. The button
    then shows *text* and *on* for the state of *lamp*, and nothing on it shows *tag*.

    *role* is ``neutral``, ``start``, ``stop``, ``reset`` or ``run``, and with *lamp* also ``warning`` or
    ``fault``. Without *role*, a button is ``neutral``, and a button with *lamp* is ``run``. With *lamp*, the
    button has the color of its role only while *lamp* is on, and otherwise that of a neutral button. Only a
    Stop has its color in both states. So a Stop or a neutral button shows *lamp* only if you also pass *on*.
    Pass ``role="stop"`` for each Stop, so that pycmore can warn if something covers it.

    By default, *tag* is on while the operator presses the button. The editor's own default
    is Toggle. Pass ``action="toggle"`` for it. `ActionName` has every action. C-more has no password for a
    momentary action. For a password, pass ``"set_on"`` or ``"toggle"``, and set the password
    in C-more after the import. With these actions, the tag stays on after the operator lets go.

    *tag* and *lamp* are each a `Tag` or the name of a tag. With ``press_delay=2``, the button reacts only
    after the operator has pressed it for 2 seconds.
    """
    call = Call("button", text, common, label=label, look=look, press_delay=press_delay)
    if lamp is not None:
        call.cls, call.prefix = IndicatorButton, "LB"
    _set_texts(call, text, on)
    _set_action(call, action)
    name = call.tag(tag)
    if lamp is not None:
        _set_lamp(call, lamp, name)
    else:
        call.decide("lamp", "lamp")
        others = ", ".join(PushButton.ROLES)
        if not _blocks.is_micro():
            advice = f"Pass lamp= with the bit that lights the button, or pass one of {others}."
        else:
            advice = "pycmore cannot write such a button for C-more Micro. "
            if "lamp" in call.given:
                call.refuse("lamp", f"{advice}Leave it out, and add a lamp for that bit.")
            advice += f"Pass one of {others}, and add a lamp with role={role!r} beside the button."
        if role in _LAMP_ROLES:
            call.wrong("role", role, f"Only a button with a lamp has this role. {advice}")
            role = None
    if role is None:
        role = "neutral" if lamp is None else "run"
    call.place(role)


class SwitchStyle(IntEnum):
    """The picture of a `switch`. C-more calls them Switch 1 to Switch 7.

    With `across` in the word, the on position is at the right. With `up`, it is at the top.
    """

    ROTARY = 0
    SLIDE_ACROSS = 1
    SLIDE_UP = 2
    LEVER_ACROSS = 3
    LEVER_UP = 4
    ROCKER_ACROSS = 5
    ROCKER_UP = 6


_ROCKERS = (SwitchStyle.ROCKER_ACROSS, SwitchStyle.ROCKER_UP)
_SIDEWAYS = (SwitchStyle.SLIDE_ACROSS, SwitchStyle.LEVER_ACROSS)
_UPRIGHT = (SwitchStyle.SLIDE_UP, SwitchStyle.LEVER_UP)
# The standard sizes of the pictures that need more than the usual room for "ON" and "OFF". The 3D
# frame leaves the least room of all themes. In a smaller switch, C-more 9.03 breaks "OFF" into two
# lines or draws it over the picture. The second size is that for a 4 inch panel.
_SIZES = {
    SwitchStyle.SLIDE_ACROSS: ((256, 144), (208, 94)),
    SwitchStyle.LEVER_ACROSS: ((240, 144), (208, 94)),
    SwitchStyle.SLIDE_UP: ((160, 168), (110, 128)),
    SwitchStyle.LEVER_UP: ((160, 168), (110, 128)),
}


def _words(prefix: str, text: int, color: int, font: int, blink: int) -> tuple[Prop, ...]:
    """Return the rows of a text of a switch. It has no back color and no alignment."""
    return group(
        prefix,
        ("text", text, LanguageText(40)),
        ("text_color", color, COLOR),
        ("font", font, FONT),
        ("text_blink", blink, FLAG),
    )


def _text_places(box: Box, style: SwitchStyle) -> tuple[tuple[Box, Alignment], ...]:
    """Return where C-more draws the text of the off and of the on position in *box*.

    A rocker shows no text. The boxes are estimates from pictures of C-more 9.03.
    """
    if style == SwitchStyle.ROTARY:
        half = box.width // 2
        off, on = box.inset(0, 0, half, 0), box.inset(half, 0, 0, 0)
        return (off, Alignment.TOP_LEFT), (on, Alignment.TOP_RIGHT)
    if style in _SIDEWAYS:
        rest = box.width - int(box.width * 0.2)
        off, on = box.inset(0, 0, rest, 0), box.inset(rest, 0, 0, 0)
        return (off, Alignment.CENTER), (on, Alignment.CENTER)
    if style in _UPRIGHT:
        rest = box.height - box.height // 4
        off, on = box.inset(0, rest, 0, 0), box.inset(0, 0, 0, rest)
        return (off, Alignment.CENTER), (on, Alignment.CENTER)
    return ()


@dataclass(frozen=True)
class Switch(_TextButton):
    """A picture of a switch that changes a discrete tag and shows it.

    The picture has the texts of both positions, `on` and `off`, except the two rockers. A rocker
    shows no text, and the lamp in it is lit while the tag is on. A text has no back color, because
    `back_color` is behind the whole picture.

    `write_ea9` refuses the sound `"sound_library"`, because pycmore cannot check its name.
    It also refuses the settings that `PushButton` refuses, and any text of a rocker except "ON" and
    "OFF".
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE, writes=True),
        *ACTION,
        *rows(("object_style", 0x2674, choice(SwitchStyle)), ("back_color", 0x30C9, COLOR)),
        *_words("on", 0x6290, 0x30DB, 0x312E, 0x1291),
        *_words("off", 0x6295, 0x30DD, 0x312F, 0x1296),
        *LABEL,
        *PRESS,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("neutral", "stop")
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {0x11FA: "EXTENSION"}
    DRAWN: ClassVar[frozenset[str]] = frozenset({"object_style", "back_color"})
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"SWITCH", "On", "Off"})

    _: KW_ONLY
    action: ButtonAction | None = ButtonAction.TOGGLE
    object_style: SwitchStyle | None = None
    back_color: int | None = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            "frame": theme.frame,
            "back_color": colors.back,
            **{f"{state}.text_color": colors.text for state in ("on", "off")},
            **{f"{state}.font": theme.button_font for state in ("on", "off")},
        }

    def looks_same(self) -> bool:
        return False  # The picture points at the state.

    def ignored(self) -> dict[str, str]:
        found = super().ignored()
        if self.action == ButtonAction.TOGGLE:
            found["release_delay"] = found["release_delay_seconds"] = (
                "only a momentary action has a release delay, and a switch toggles its tag. Leave it out, "
                "or use button()."
            )
        if self.object_style in _ROCKERS:
            for state, standard in (("on", "ON"), ("off", "OFF")):
                paths = ["text_color", "font", "text_blink"]
                # `switch` always sets a text, so its default is not a mistake of the caller.
                if getattr(self, state).text != standard:
                    paths.append("text")
                found |= {
                    f"{state}.{path}": "a rocker shows no text. Pass another look, or leave it out."
                    for path in paths
                }
        return found

    def draw(self, canvas: Canvas, state: str) -> None:
        back = Face(text_lines("", None), ValueStyle(back_color=self.back_color))
        box = draw_control(canvas, self.rect, self.shown_frame(), self.shown_label(), back)
        style = SwitchStyle(self.object_style or 0)
        _draw_switch(canvas, box, style, state == "on")
        places = _text_places(box, style)
        texts = [text_lines(text.text, text.font) for text in (self.off, self.on)]
        colors = self.off.text_color or 0, self.on.text_color or 0
        size = self.rect.width, self.rect.height
        for n, (place, alignment) in enumerate(places):
            room, share = place.width, (0.2 if style in _SIDEWAYS else 1, 0.25)
            if style == SwitchStyle.ROTARY:
                # Both texts are on one line, and the longer one can take more than half of it.
                room = box.width - max(
                    texts[1 - n].text_width(t, micro=canvas.micro)[1] for t in texts[1 - n].lines
                )
            room, breaks = (int(room), place.height), style in _SIDEWAYS
            lines, flaw = fit_text(canvas, texts[n], room, size, share=share, breaks=breaks)
            add_text(canvas, lines, place, colors[n], alignment, flaw, checked=True)


_DARK, _METAL, _LIGHT = "#202020", "#b0b0b0", "#f0f0f0"
_LAMP_ON, _LAMP_OFF = "#90ee20", "#4a7a28"


def _draw_switch(canvas: Canvas, box: Box, style: SwitchStyle, on: bool) -> None:
    """Draw the picture of a switch in the middle of *box*."""
    out = canvas.out
    if style == SwitchStyle.ROTARY:
        x, y = box.x + box.width / 2, box.y + box.height / 2
        across, down = box.width * 0.28, box.height * 0.33
        size = f'cx="{decimal(x)}" cy="{decimal(y)}"'
        for part, color in ((1, _METAL), (0.8, _DARK)):
            radii = f'rx="{decimal(across * part)}" ry="{decimal(down * part)}"'
            out.append(f'<ellipse {size} {radii} fill="{color}"/>')
        # The bar points at the text of the position.
        side = across * 0.5 if on else -across * 0.5
        out.append(
            f'<line x1="{decimal(x - side)}" y1="{decimal(y + down * 0.5)}" '
            f'x2="{decimal(x + side)}" y2="{decimal(y - down * 0.5)}" '
            f'stroke="{_LIGHT}" stroke-width="5"/>'
        )
        return
    upright = style in (*_UPRIGHT, SwitchStyle.ROCKER_UP)
    rocker = style in _ROCKERS
    share = 0.05 if rocker else 0.25
    across, down = int(box.width * share), int(box.height * share)
    body = box.inset(across, down, across, down)
    if body.width < 4 or body.height < 4:
        return
    # The on position is at the right, or at the top.
    first = on == upright
    if upright:
        half = body.height // 2
        part = Box(body.x, body.y if first else body.bottom - half, body.width, half)
    else:
        half = body.width // 2
        part = Box(body.x if first else body.right - half, body.y, half, body.height)
    out.append(rect_element(body, _METAL if rocker else _DARK))
    out.append(rect_element(part, _LIGHT if rocker else _METAL))
    out.append(stroke_element(body, _DARK))
    if rocker:
        x, y = (
            (body.width // 2, body.height * 3 // 4)
            if upright
            else (
                body.width * 3 // 4,
                body.height // 2,
            )
        )
        lamp = Box(body.x + x - 4, body.y + y - 4, 8, 8)
        out.append(rect_element(lamp, _LAMP_ON if on else _LAMP_OFF))


@adds(Switch, size=(160, 144), small=(110, 94), prefix="SW")
def switch(
    label: str,
    *,
    tag: object,
    on: str = "ON",
    off: str = "OFF",
    role: str = "neutral",
    look: Literal[
        "rotary",
        "slide_across",
        "slide_up",
        "lever_across",
        "lever_up",
        "rocker_across",
        "rocker_up",
    ]
    | None = None,
    press_delay: float | None = None,
    **common: Unpack[Common[SwitchSettings]],
) -> None:
    """Add a picture of a switch that changes a discrete tag, with *label* above it.

    Each press changes the tag to its other state. The switch points at *off* or at *on*, so the
    operator sees the state of the tag. Both texts are always visible.

    *role* is ``neutral`` or ``stop``. ``stop`` gives the picture the back color of a Stop in both states.
    Pass it if the switch stops something, so that pycmore can warn if something covers it.

    *look* is another picture, such as ``lever_up``. The standard one is ``rotary``. `write_ea9`
    refuses *on* and *off* for a rocker, because it shows no text. In ``slide_across`` and
    ``lever_across``, C-more breaks a text that is longer than "OFF" into two lines at the standard size.

    With the theme `CLASSIC`, a text of four letters such as "STOP" touches the knob of the standard
    picture. Use shorter texts there.
    """
    call = Call("switch", label, common, look=look, press_delay=press_delay)
    if "action" in call.given:
        call.refuse("action", "A switch always toggles its tag. For another action, use button().")
    call.label(label)
    call.text("on", on, "on.text")
    call.text("off", off, "off.text")
    call.tag(tag)
    style = call.setting("look")
    size, small = next((sizes for known, sizes in _SIZES.items() if known == style), (None, None))
    call.place(role, size=size, small=small)
