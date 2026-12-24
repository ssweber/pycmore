"""The selectors, which let the operator choose one of several states."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from ...tags import TagDataType
from .._calls import Call, Common, adds
from .._draw import (
    Box,
    Canvas,
    Face,
    add_text,
    between_sides,
    draw_control,
    fit_text,
    hex_color,
    text_edges,
    text_lines,
)
from .._object import Caption, Label, ProjectContents, StyledObject, ValueStyle, colored
from .._rect import Rect
from .._schema import (
    COLOR,
    DELAYED_PASSWORD,
    DISCRETE,
    EFFECT,
    END,
    FLAG,
    FONT,
    FRAME_TYPE,
    LABEL,
    LIBRARY_SOUND,
    NAME,
    NO_INTERLOCK,
    PASSWORD,
    VISIBILITY,
    WHOLE_NUMBERS,
    Alignment,
    Each,
    Int,
    LanguageText,
    Prop,
    Seconds,
    SoundType,
    TagRef,
    TagTypes,
    choice,
    group,
    rows,
)
from .._sizes import TOUCH, Size

if TYPE_CHECKING:
    from .._settings import SelectorSettings
    from ..themes import Theme

__all__ = ["RadioButton", "SelectorStyle", "TagOption", "selector"]


class TagOption(IntEnum):
    """What a `RadioButton` changes: a tag for each button, or one bit of a number for each.

    A tag is Discrete, and a number is an integer.
    """

    DISCRETE_TAGS = 0
    WORD_TAG = 1


class SelectorStyle(IntEnum):
    """The direction of the buttons of a `selector`. They are round or rectangular."""

    ROW = 0
    COLUMN = 1
    ROUND_ROW = 2
    ROUND_COLUMN = 3


_MOST_TAGS, _MOST_BITS = 8, 16  # The most buttons with a tag each, and with a bit each.
_COLUMNS = (SelectorStyle.COLUMN, SelectorStyle.ROUND_COLUMN)
_ROUND = (SelectorStyle.ROUND_ROW, SelectorStyle.ROUND_COLUMN)
# In the 3D frame, the label and both frames take 54 pixels of the height. That is the most of all
# themes. So each button has 60 pixels or more in every theme.
_HEIGHT = 116  # The standard height of a row, with its label.
_STRIP = 56  # What the label and the frames add to the height of a column.

# The editor's group BT_SIGN_UNSIGN.
WORD = TagTypes(
    frozenset(
        {
            TagDataType.SIGNED_INT_16,
            TagDataType.SIGNED_INT_32,
            TagDataType.UNSIGNED_INT_16,
            TagDataType.UNSIGNED_INT_32,
        }
    ),
    "Pass a tag that holds a signed or an unsigned integer.",
)
_EITHER = TagTypes(DISCRETE.types | WORD.types, "Pass a Discrete tag, or a tag with an integer.")


def _state(prefix: str, *ids: int) -> tuple[Prop, ...]:
    """Return the rows of the look of the buttons in one state. The texts are in arrays."""
    names = ("text_color", "back_color", "back_effect", "font", "alignment")
    rules = (COLOR, COLOR, EFFECT, FONT, choice(Alignment), FLAG, FLAG)
    paths = (*names, "text_blink", "back_blink")
    return group(prefix, *zip(paths, ids, rules, strict=True))


@dataclass(frozen=True)
class RadioButton(StyledObject):
    """Several buttons of which one is on. A press turns that button on and the others off.

    With the `tag_option` `"discrete_tags"`, the button n has the tag n of `tags`, and there are 2 to 8
    buttons. With `"word_tag"`, `tags` has one tag that holds an integer, and each button has
    one bit of it. The buttons then write 1, 2, 4, 8 and so on, and there are 2 to 16. C-more uses
    `"word_tag"` if `tag_option` is None.

    `on_texts` and `off_texts` have a text for each button. `on` and `off` have the look that all
    buttons share.

    `write_ea9` refuses these:

    - a number of `tags` that does not fit `button_count` and `tag_option`
    - the same tag for two buttons
    - 16 buttons on a Signed_int_16 tag, because the last button writes 32768
    - a button with no text in `on_texts` or `off_texts`, because C-more then shows "Off #2"
    - more texts than buttons
    - a tag that is not there
    - every `password`, because pycmore cannot set the password group yet
    - the sound `"sound_library"`, because pycmore cannot check its name
    - an interlock in `extra`, because C-more drops it
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("tag_option", 0x2676, choice(TagOption)),
            ("button_count", 0x2675, Int(2, _MOST_BITS)),
            # `problems` compares the number of tags with that of the buttons.
            ("tags", 0xB08D, Each(TagRef(_EITHER, needed=False, writes=True), _MOST_BITS)),
            ("object_style", 0x2674, choice(SelectorStyle)),
            ("back_color", 0x30C9, COLOR),
            ("back_effect", 0x3686, EFFECT),
            ("on_texts", 0xE2A3, Each(LanguageText(40), _MOST_BITS)),
            ("off_texts", 0xE2A8, Each(LanguageText(40), _MOST_BITS)),
        ),
        *_state("on", 0x30DB, 0x30DC, 0x3292, 0x312E, 0x2294, 0x1291, 0x1293),
        *_state("off", 0x30DD, 0x30DE, 0x3297, 0x312F, 0x2299, 0x1296, 0x1298),
        *LABEL,
        *rows(
            ("press_delay", 0x13B9, FLAG),
            ("press_delay_seconds", 0x23BA, Seconds()),
            ("sound", 0x23BD, choice(SoundType)),
        ),
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("neutral",)
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"button_count", "object_style", "back_color", "on_texts", "off_texts"}
    )
    # What a press does, and SOUNDNAME, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {
            "tag_option",
            "tags",
            "press_delay",
            "press_delay_seconds",
            "sound",
            0x63BE,
            0x141C,
            0x241D,
        }
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"RADIO BUTTON", "On", "Off"})

    _: KW_ONLY
    tag_option: TagOption | None = None
    button_count: int | None = None
    tags: tuple[str | None, ...] | None = None
    object_style: SelectorStyle | None = None
    back_color: int | None = None
    back_effect: int | None = None
    on_texts: tuple[str | tuple[str, ...] | None, ...] | None = None
    off_texts: tuple[str | tuple[str, ...] | None, ...] | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    press_delay: bool = False
    press_delay_seconds: float | None = None
    sound: SoundType | None = None
    password: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            "back_color": theme.label.back,
            **colored("on", theme.colors("current"), theme.button_font),
            **colored("off", theme.colors(role), theme.button_font),
        }

    def tag_types(self, path: str, types: TagTypes) -> TagTypes:
        if path == "tags":
            return DISCRETE if self.tag_option == TagOption.DISCRETE_TAGS else WORD
        return super().tag_types(path, types)

    def ignored(self) -> dict[str, str]:
        return {"password": DELAYED_PASSWORD} if self.press_delay else {}

    def pressed_box(self, rect: Rect) -> Box:
        return between_sides(super().pressed_box(rect), self.shown_frame())

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.sound == SoundType.SOUND_LIBRARY:
            yield f"sound is 'sound_library'. {LIBRARY_SOUND} Pass 'beep', or leave sound out."
        if self.press_delay_seconds is not None and not self.press_delay:
            yield (
                f"press_delay_seconds is {self.press_delay_seconds}. It has no effect, because "
                "press_delay is not on. Set press_delay to True."
            )
        count, tags = self.button_count, self.tags or ()
        if count is None:
            yield "button_count is None. Pass the number of buttons."
            return
        for path, texts in (("on_texts", self.on_texts), ("off_texts", self.off_texts)):
            if len(texts or ()) > count:
                yield (
                    f"{path} has {len(texts or ())} texts, and button_count is {count}. Remove the "
                    "texts that have no button."
                )
                continue
            found = len([text for text in texts or () if text is not None])
            if found < count:
                yield (
                    f"{path} has {found} texts, and button_count is {count}. Pass a text for "
                    "each button."
                )
        if self.tag_option != TagOption.DISCRETE_TAGS:
            if len(tags) != 1:
                yield (
                    f"tags has {len(tags)} entries. Pass one tag that holds an integer. For a "
                    "Discrete tag for each button, set tag_option to 'discrete_tags'."
                )
                return
            tag = self.known_tag(project, "tags[0]")
            highest = 2 ** (count - 1)
            if tag is not None and tag.data_type in WORD.types:
                most = WHOLE_NUMBERS[tag.data_type][1]
                if highest > most:
                    yield (
                        f"button_count is {count}. The last button writes {highest}, and the tag "
                        f"{tags[0]!r} is of the type {tag.data_type}, which holds at most {most}. "
                        "Use fewer buttons, or an unsigned tag."
                    )
            return
        if count > _MOST_TAGS:
            yield f"button_count is {count}. With a tag for each button, the most is {_MOST_TAGS}."
        if len(tags) != count or None in tags:
            found = len([name for name in tags if name is not None])
            yield f"tags has {found} tags, and button_count is {count}. Pass a tag for each button."
        elif len(set(tags)) < count:
            yield "tags has a tag two times. Pass another tag for each button."

    def states(self) -> dict[str, str]:
        others = range(2, (self.button_count or 3) + 1)
        return {
            "off": "while no button is on",
            "on": "while button 1 is on",
            **{f"on {n}": f"while button {n} is on" for n in others},
        }

    def draw(self, canvas: Canvas, state: str) -> None:
        frame = self.shown_frame()
        back = Face(text_lines("", None), ValueStyle(back_color=self.back_color))
        box = draw_control(canvas, self.rect, frame, self.shown_label(), back)
        count = self.button_count or 3
        size = self.rect.width, self.rect.height
        columns, lines = (1, count) if self.object_style in _COLUMNS else (count, 1)
        # Each button has the frame again.
        across, down = text_edges(frame, self.shown_label(), groove=False)
        side = text_edges(frame, None, groove=False)[0]
        room = (size[0] - across) // columns - side, (size[1] - down) // lines - side
        for n in range(count):
            left, top, right, bottom = box.x, box.y, box.right, box.bottom
            if self.object_style in _COLUMNS:
                top, bottom = (box.y + box.height * k // count for k in (n, n + 1))
            else:
                left, right = (box.x + box.width * k // count for k in (n, n + 1))
            # A button without any room still has its text, which then gets a mark.
            right, bottom = max(right, left + 1), max(bottom, top + 1)
            on = state == ("on" if n == 0 else f"on {n + 1}")
            style, texts = (self.on, self.on_texts) if on else (self.off, self.off_texts)
            text = texts[n] if texts is not None and n < len(texts) else None
            face = Face(text_lines(text, style.font), style, style.alignment)
            cell = Box(left, top, right - left, bottom - top)
            if self.object_style in _ROUND:
                radius = max(min(cell.width, cell.height) // 2 - 2, 0)
                fill = "none" if style.back_color is None else hex_color(style.back_color)
                canvas.out.append(
                    f'<circle cx="{(left + right) // 2}" cy="{(top + bottom) // 2}" '
                    f'r="{radius}" fill="{fill}" stroke="#525152" stroke-width="4"/>'
                )
                color = style.text_color or 0
                # C-more 9.03 keeps the text in a square inside the circle.
                square = int(1.4 * radius)
                shown, flaw = fit_text(canvas, face.lines, (square, square), size, share=(0, 0))
                inset = (cell.width - square) // 2, (cell.height - square) // 2
                cell = cell.inset(*inset, *inset)
                alignment = Alignment.CENTER if style.alignment is None else style.alignment
                add_text(canvas, shown, cell, color, alignment, flaw, checked=True)
                continue
            share = 1 / columns, 1 / lines
            fitted = fit_text(canvas, face.lines, room, size, share=share)
            rect = Rect(left, top, right - left, bottom - top)
            draw_control(canvas, rect, frame, None, face, fitted)


def _set_states(call: Call, states: object) -> int | None:
    """Set the texts of ``states=`` and return the number of buttons, or report a problem."""
    if not isinstance(states, Mapping) or not states:
        reason = 'Pass a mapping from 1, 2, 4 and so on to a text, as {1: "Hand", 2: "Auto"}.'
        call.wrong("states", states, reason)
        return None
    keys, count = list(states), len(states)
    if not 2 <= count <= _MOST_BITS:
        call.wrong("states", states, f"It has {count} states. Pass 2 to {_MOST_BITS}.")
        return None
    expected = [2**n for n in range(count)]
    if keys != expected or any(type(key) is not int for key in keys):
        call.wrong(
            "states",
            states,
            "C-more gives each button one bit of the number. So the numbers must be "
            f"{', '.join(map(str, expected))}, in this order.",
        )
        return None
    call.texts("states", tuple(states.values()), "on_texts", "off_texts")
    return count


@adds(
    RadioButton,
    size=(240, _HEIGHT),
    small=(152, 94),
    prefix="SE",
    forms=(("tag", "states"), ("tags",)),
)
def selector(
    label: str,
    *,
    tag: object | None = None,
    states: Mapping[int, str] | None = None,
    tags: Mapping[Any, str] | None = None,
    look: Literal["row", "column", "round_row", "round_column"] | None = None,
    press_delay: float | None = None,
    **common: Unpack[Common[SelectorSettings]],
) -> None:
    """Add a row of buttons with *label* above it. The operator chooses one of them.

    Pass one of these:

    - *tag* and *states*, for a tag that holds an integer. *states* has the text of each button by
      the number that it writes: ``states={1: "Hand", 2: "Off", 4: "Auto"}``. C-more gives each
      button one bit of the number. So the numbers are 1, 2, 4, 8 and so on, in this order. There are
      2 to 16 buttons. In C-more's simulator, the first four buttons wrote 1, 2, 4 and 8.
    - *tags*, for a Discrete tag for each button: ``tags={"Hand": "Hand", "Auto": "Auto"}``. A press
      turns the tag of the button on and the other tags off. There are 2 to 8 buttons. In C-more's simulator,
      a second press on the same button left its tag on.

    The button whose bit is on has the look of the role ``current``. If no bit is on, no button has
    it. Pass ``look="column"`` for a column of buttons.
    """
    call = Call("selector", label, common, look=look, press_delay=press_delay)
    call.label(label)
    form = call.form(tag=tag, states=states, tags=tags)
    count = None
    if form == ("tag", "states"):
        call.tag(tag, path="tags", array=True)
        count = _set_states(call, states)
        call.set("tag", tag, {"tag_option": TagOption.WORD_TAG})
    elif form == ("tags",):
        names = call.tags(tags, "tags", "on_texts", "off_texts")
        call.set("tags", tags, {"tag_option": TagOption.DISCRETE_TAGS})
        if names is not None:
            count = len(names)
            if not 2 <= count <= _MOST_TAGS:
                reason = f"It has {count} tags. Pass 2 to {_MOST_TAGS}."
                call.wrong("tags", tags, reason)
                count = None
            elif len(set(names)) < count:
                call.wrong(
                    "tags", tags, "It has a tag two times. Pass another tag for each button."
                )
    size: Size | None = None
    small: Size | None = None
    parts = (1, 1)
    if count is not None:
        call.set("states" if tags is None else "tags", tags or states, {"button_count": count})
        if call.setting("look") in _COLUMNS:
            size, small = (160, count * 64 + _STRIP), (110, count * TOUCH + 24)
            parts = (1, count)
        else:
            # Many buttons share the width that there is.
            many = count > 6
            size = (None if many else count * 120, _HEIGHT)
            small = (None if many else count * 76, 94)
            parts = (count, 1)
    call.place("neutral", size=size, small=small, parts=parts)
