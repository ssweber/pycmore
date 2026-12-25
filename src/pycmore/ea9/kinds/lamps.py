"""The lamps that show a tag."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field, replace
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from .. import _blocks
from .._calls import NAME_LENGTH, Call, Common, adds, panel_context
from .._draw import (
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    add_text,
    draw_control,
    hex_color,
    image_element,
    micro_inside,
    rect_element,
    stroke_element,
    text_lines,
)
from .._drawings import (
    FIRST_IN_COLOR,
    Drawing,
    installed_drawing,
    lamp_pictures,
    smallest,
    why_missing,
    wrong_setting,
)
from .._fonts import Font
from .._object import Caption, Label, ProjectContents, StyledObject, ValueStyle, colored
from .._rect import Rect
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
    Alignment,
    Frame,
    LabelAlignment,
    LabelPosition,
    LanguageText,
    Looks,
    ObjectStyle,
    Prop,
    choice,
    rows,
    tag_row,
)
from .._sizes import BUTTON, LABELED_BUTTON, SMALL_BUTTON
from .._values import shown
from .pictures import NO_COLOR, DynamicBitmap, Image, Source
from .texts import StaticText

if TYPE_CHECKING:
    from collections.abc import Iterator

    from .._settings import LampSettings
    from ..themes import Theme

__all__ = ["GraphicIndicatorLight", "IndicatorLight", "LampLook", "lamp"]

LAMP_ROLES = ("run", "warning", "fault")
"""The roles of a lamp, which give it a color while its tag is on."""
# The EA9 editor allows 40 characters. C-more 9.03 kept 600, and showed 500 in its simulator.
_TEXT = LanguageText(500)

_Shape = Literal["rectangle", "round"]
_Black = Literal["power", "power_dark", "pilot", "indicator", "led"]
_Black2 = Literal["lock", "contact", "face", "sun", "chicken"]
_Lamp = Literal["blue_lamp", "green_lamp", "red_lamp", "white_lamp", "yellow_lamp"]
_Dome = Literal["blue_dome", "green_dome", "red_dome", "white_dome", "yellow_dome"]
_Square = Literal["blue_square", "green_square", "red_square", "white_square", "yellow_square"]
_Framed = Literal["blue_framed_square", "green_framed_square", "red_framed_square"]
_Framed2 = Literal["white_framed_square", "yellow_framed_square"]
_Led = Literal["blue_led", "green_led", "red_led", "white_led", "yellow_led"]
_Shiny = Literal["blue_shiny_led", "green_shiny_led", "red_shiny_led"]
_Shiny2 = Literal["white_shiny_led", "yellow_shiny_led"]
LampWord = Literal[
    _Shape, _Black, _Black2, _Lamp, _Dome, _Square, _Framed, _Framed2, _Led, _Shiny, _Shiny2
]
_NUMBERS: Any = {
    **{style.name: style.value for style in ObjectStyle},
    # These numbers are not those of the file, because 0 and 1 are there twice.
    **{drawing.name: 1000 + drawing for drawing in Drawing},
}
LampLook = IntEnum("LampLook", _NUMBERS)
LampLook.__doc__ = """How C-more draws a lamp. `rectangle` and `round` show a text, and each other word is a
drawing of C-more Micro."""
_FIELDS: dict[IntEnum, dict[str, Any]] = {
    LampLook[style.name]: {"object_style": style} for style in (*ObjectStyle, *Drawing)
}
_NAME_FONT = Font("Arial", 9)  # Of the word that the preview shows in place of a drawing.
# A smaller drawing on a CM5 gets a warning. The smallest lock of C-more Micro has this size.
_SEEN = 16
_ALIGNMENTS = {
    LabelAlignment.LEFT: Alignment.LEFT,
    LabelAlignment.CENTER: Alignment.CENTER,
    LabelAlignment.RIGHT: Alignment.RIGHT,
}
_OWN_FILES = (
    'Pass two files of your own to picture(tag=, on=, off=), such as "locked.png" and "open.png".'
)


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


@dataclass(frozen=True)
class GraphicIndicatorLight(StyledObject):
    """A drawing of C-more Micro for each state of a Discrete tag. Only a C-more Micro has this type.

    `object_style` chooses the drawings. C-more Micro draws one as large as its files allow, in the middle of
    the object and in its own shape. The area around it is white. Around a drawing with colors, the screen
    shows if the object has no frame and no label.

    `write_ea9` refuses the type. For another panel, `parts` has the objects that `lamp` and `move_screens` use:
    a `DynamicBitmap` with the two drawings of the installed C-more Micro, and a `StaticText` for the label.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE, writes=False),
        *rows(("object_style", 0x2674, choice(Drawing))),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    DRAWN: ClassVar[frozenset[str]] = frozenset({"object_style"})
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"GraphicIndicatorLight"})

    _: KW_ONLY
    tag: str | None = None
    object_style: Drawing | None = None
    label: Label = field(default_factory=Label)
    #: The file whose folder the search for `pycmore.toml` starts at, as for `program_folder`.
    script: str = field(default="", compare=False, repr=False)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"frame": theme.frame}

    def setting_problem(self) -> str | None:
        return wrong_setting(self.script)

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if not project.micro:
            yield _missing(self.object_style or Drawing.POWER, self.script) or (
                f"only a C-more Micro has this type. Use `lamp` for it. {_OWN_FILES}"
            )

    def _label_height(self) -> int:
        """Return the height that the text for the label needs on a CM5, or 0 without a label."""
        if (label := self.shown_label()) is None:
            return 0
        lines = text_lines(label.text, label.font, kerned=False)
        return lines.line_height * len(lines.lines) + 4

    def _split(self, rect: Rect) -> tuple[Rect, Rect | None]:
        """Return the rectangles that the picture and the text for the label get on a CM5, both inside *rect*."""
        if (label := self.shown_label()) is None:
            return rect, None
        high = max(1, min(self._label_height(), rect.height - 1))
        rest = max(1, rect.height - high)
        upper, lower = (rest, high) if label.position == LabelPosition.BOTTOM else (high, rest)
        first = Rect(rect.x, rect.y, rect.width, upper)
        second = Rect(rect.x, rect.bottom - lower, rect.width, lower)
        return (first, second) if label.position == LabelPosition.BOTTOM else (second, first)

    def part_areas(self, rect: Rect) -> tuple[tuple[Rect, bool], ...]:
        if self.micro:
            return super().part_areas(rect)
        picture, text = self._split(rect)
        areas = ((picture, DynamicBitmap.SHAPE),)
        return areas if text is None else (*areas, (text, StaticText.SHAPE))

    def parts(self) -> tuple[StyledObject, ...]:
        """Return a picture and the text of the label, or the object itself if pycmore has no drawing for it."""
        style = self.object_style or Drawing.POWER
        if self.micro or (files := lamp_pictures(style, self.script)) is None:
            return (self,)
        kept = ("locked", "visibility", "added_by", "known_tags", "in_stack")
        both: dict[str, Any] = {name: getattr(self, name) for name in kept}
        (rect, strip), label, text = self._split(self.rect), self.shown_label(), None
        if label is not None and strip is not None:
            end = "_Label"
            text = StaticText(
                self.name[: NAME_LENGTH - len(end)] + end,
                strip,
                is_label=True,
                frame=Frame.NONE,
                content=Caption(
                    label.text,
                    label.text_color,
                    label.back_color,
                    label.back_effect,
                    label.font,
                    _ALIGNMENTS.get(label.alignment, Alignment.CENTER),
                ),
                **both,
            )
        # In a stack, the upper objects must hide those below them.
        clear = style >= FIRST_IN_COLOR and not self.in_stack and not self.above
        back = Image(back_color=NO_COLOR if clear else WHITE)
        picture = DynamicBitmap(
            self.name,
            rect,
            frame=self.frame,
            tag=self.tag,
            on=back,
            off=back,
            description=self.description,
            source=Source(files, enlarge=True),
            above=self.above,
            from_call=self.from_call,
            given=self.given,
            **both,
        ).with_pictures()
        return (picture,) if text is None else (picture, text)

    def _room(self, rect: Rect) -> Box:
        """Return the part of *rect* that C-more Micro gives the drawing."""
        return micro_inside(rect, self.shown_frame(), self.shown_label())

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        if self.micro or not self.shown_frame():
            return None
        picture = DynamicBitmap(self.name, rect, frame=self.frame)
        return picture.frame_problem(rect, text=self._label_height())

    def _part_warning(self, rect: Rect) -> str | None:
        """Return the `size_warning` for the picture of a CM5, which C-more reduces to any size."""
        inside, _ = self._split(rect)
        width, height = DynamicBitmap(self.name, inside, frame=self.frame).room(inside)
        if min(width, height) >= _SEEN or min(width, height) < 1:
            return None  # `size_problem` reports a frame that leaves no room.
        parts = [
            f"its {name}"
            for name, takes in (("label", self.shown_label()), ("frame", self.shown_frame()))
            if takes
        ]
        what = f"The drawing has {width} x {height} pixels"
        if parts:
            what = " and ".join(parts) + (" leaves" if len(parts) == 1 else " leave")
            what = f"{what[0].upper()}{what[1:]} {width} x {height} pixels for the drawing"
        high = rect.height
        if height < _SEEN:
            high = self._label_height() + inside.height - height + _SEEN
        return (
            f"{what}, so the operator can hardly see it. Make it at least "
            f"{rect.width + max(0, _SEEN - width)} x {high} pixels{self.or_thinner_frame()}."
        )

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        if not self.micro:
            return self._part_warning(rect)
        room, least = self._room(rect), smallest(self.object_style or Drawing.POWER)
        if min(room.width, room.height) >= least:
            return None
        width, height = (
            side + max(0, least - inside)
            for side, inside in ((rect.width, room.width), (rect.height, room.height))
        )
        return (
            f"C-more has no drawing that is small enough for the {room.width} x {room.height} pixels inside it, so "
            f"it can cut a part off. Make it at least {width} x {height} pixels{self.or_thinner_frame()}."
        )

    def draw(self, canvas: Canvas, state: str) -> None:
        drawing, frame, label = (
            self.object_style or Drawing.POWER,
            self.shown_frame(),
            self.shown_label(),
        )
        room = self._room(self.rect)
        side = min(room.width, room.height)
        found = installed_drawing(drawing, side, on=state == "on", script=self.script)
        clear = found and drawing >= FIRST_IN_COLOR and not frame and label is None
        face = Face(Lines((), _NAME_FONT), ValueStyle(), empty=None if clear else WHITE)
        draw_control(canvas, self.rect, frame, label, face)
        if min(room.width, room.height) < 1:
            return
        if not clear:  # `draw_control` shades the inside of a frame, and C-more Micro does not.
            canvas.out.append(rect_element(room, hex_color(WHITE)))
        if found is None:
            canvas.out.append(stroke_element(room, "#808080"))
            name = Lines((drawing.name.lower().replace("_", " "),), _NAME_FONT)
            add_text(canvas, name, room, 0, checked=True)
            return
        picture, scaled = found
        width, height = picture.width, picture.height
        if scaled and room.width * height <= room.height * width:
            width, height = room.width, max(1, room.width * height // width)
        elif scaled:
            width, height = max(1, room.height * width // height), room.height
        # C-more Micro rounds each half down before it subtracts them.
        x, y = room.width // 2 - width // 2, room.height // 2 - height // 2
        canvas.out.append(image_element(room, picture, Box(x, y, width, height)))


def _missing(style: Drawing, script: str) -> str | None:
    """Return why pycmore cannot use the drawings of *style* for a CM5 or an EA9 panel, or None.

    *script* is that of `micro_folder`.
    """
    if (why := wrong_setting(script)) or (why := why_missing(style, script)) is None:
        return why
    return f"{why} Or p{_OWN_FILES[1:]}"


@adds(
    IndicatorLight,
    GraphicIndicatorLight,
    size=BUTTON,
    small=SMALL_BUTTON,
    prefix="IL",
    looks=Looks(frozenset(LampLook), LampLook, _FIELDS),
)
def lamp(
    label: str,
    *,
    tag: object,
    on: str = "ON",
    off: str = "OFF",
    role: str = "run",
    look: LampWord | None = None,
    **common: Unpack[Common[LampSettings]],
) -> None:
    """Add a lamp that shows a discrete tag, with *label* above it.

    The lamp shows *on* or *off*. *role* is ``run``, ``warning`` or ``fault``. It sets the
    color of the lamp while the tag is on.

    Each text has at most 500 characters, or 40 on a C-more Micro. C-more continues a long text on the next
    line, and cuts off what does not fit. pycmore gives a warning about such a text. Pass ``width=`` and
    ``height=`` for it. For a text without a color, use `text_display`.

    *look* can also be the word for one of the drawings of C-more Micro:

        lamp("Clamp", tag="Clamp closed", look="lock")

    It shows a closed lock while the tag is on, and an open lock while it is off. Such a lamp has no text besides
    its label, and no *role*. The guide has the list of the drawings. For a CM5 or an EA9 panel, pycmore takes the
    drawing from the installed C-more Micro 4.51. The guide says where pycmore looks for it.
    """
    call = Call("lamp", label, common, look=look)
    call.label(label)
    call.tag(tag)
    if isinstance(drawn := call.setting("look"), IntEnum) and drawn.name in Drawing.__members__:
        call.cls = GraphicIndicatorLight
        call.other_type = f"look={shown(drawn)} does not have it. Leave it out."
        for name, value, usual in (("on", on, "ON"), ("off", off, "OFF"), ("role", role, "run")):
            if value != usual:
                call.wrong(
                    name, value, f"look={shown(drawn)} is a drawing without it. Leave it out."
                )
        script = panel_context().script
        call.default("script", script)
        if _blocks.is_micro():
            why = wrong_setting(script)  # Without the program, the preview shows the word.
        else:
            call.default("frame", Frame.NONE)  # As `picture` has it.
            why = _missing(Drawing[drawn.name], script)
        if why:
            call.refuse("look", why)
        size, small = LABELED_BUTTON
        call.place("reading", size=size, small=small)
        return
    call.other_type = "Only a lamp with a text has it."
    call.text("on", on, "on.text")
    call.text("off", off, "off.text")
    if role not in LAMP_ROLES:
        call.wrong("role", role, f"Pass one of {', '.join(LAMP_ROLES)}.")
        role = LAMP_ROLES[0]
    call.place(role)
