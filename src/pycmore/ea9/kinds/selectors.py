"""The selectors, which let the operator choose one of several states."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from ...tags import TagDataType
from .._calls import Call, Common, adds, held_text
from .._draw import (
    Box,
    Canvas,
    Face,
    add_text,
    between_sides,
    circle_elements,
    circle_room,
    draw_control,
    fit_text,
    frame_depth,
    micro_text_edges,
    narrow_depth,
    several_lines,
    text_edges,
    text_lines,
)
from .._fonts import Font
from .._object import (
    Caption,
    Label,
    ProjectContents,
    StyledObject,
    ValueStyle,
    colored,
    get_field,
)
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
    Choice,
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
from .._values import plain_keys
from .._warned import NAME as OBJECT
from .._warned import Flaw

if TYPE_CHECKING:
    from .._settings import SelectorSettings
    from ..themes import Theme

__all__ = ["RadioButton", "SelectorStyle", "TagOption", "TriStateSwitch", "selector"]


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

# The types of `WORD` with 32 bits.
_LONG = (TagDataType.SIGNED_INT_32, TagDataType.UNSIGNED_INT_32)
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


_TEXT = LanguageText(40)


@dataclass(frozen=True)
class _SquareStyle(Choice):
    """The direction of the buttons of a `TriStateSwitch`."""

    def check(self, value: object) -> str | None:
        problem = super().check(value)
        if problem and value in ("round_row", "round_column", *_ROUND):
            return f"With off=, C-more has no round buttons. Pass {self._choices}."
        return problem


def _state(prefix: str, *ids: int) -> tuple[Prop, ...]:
    """Return the rows of the look of the buttons in one state. The texts are in arrays."""
    names = ("text_color", "back_color", "back_effect", "font", "alignment")
    rules = (COLOR, COLOR, EFFECT, FONT, choice(Alignment), FLAG, FLAG)
    paths = (*names, "text_blink", "back_blink")
    return group(prefix, *zip(paths, ids, rules, strict=True))


class _Buttons(StyledObject):
    """What the two types have in common: buttons in a row or a column."""

    PRESSABLE: ClassVar[bool] = True
    SETS_VALUE: ClassVar[bool] = True
    MICRO_LABEL_PRESSED: ClassVar[bool] = False
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK

    def pressed_box(self, rect: Rect) -> Box:
        return between_sides(super().pressed_box(rect), self.shown_frame())

    def faces(self, state: str) -> list[Face]:
        """Return what each button shows in *state*, one of `states`."""
        raise NotImplementedError

    def look_tags(self) -> tuple[str, ...]:
        return tuple(tag for tag in get_field(self, "tags") or () if tag is not None)

    def lit(self, state: str) -> set[int]:
        """Return the numbers of the lit buttons for the values of `seen`, or in *state*. ``off=`` does not count."""
        lit = {1} if state == "on" else {int(n) for n in state.split()[1:]}
        tags = self.look_tags()
        if not any(tag in self.seen for tag in tags):
            return lit
        if getattr(self, "tag_option", TagOption.DISCRETE_TAGS) != TagOption.DISCRETE_TAGS:
            # C-more uses only the first tag. `write_ea9` refuses more.
            word = self.seen.get(tags[0])
            return lit if word is None else {n + 1 for n in range(_MOST_BITS) if word >> n & 1}
        return {n for n, tag in enumerate(tags, 1) if self.seen.get(tag, n in lit)}

    def guess(self) -> str | None:
        if all(self.seen.get(tag, 0) >= 0 for tag in self.look_tags()):
            return None
        # For -5, the simulator of C-more 9.03 showed every button as pressed.
        return "pycmore does not know which buttons C-more shows as pressed for a negative number."

    def is_round(self) -> bool:
        return get_field(self, "object_style") in _ROUND

    def round_faces(self, state: str) -> list[Face]:
        return self.faces(state)

    def round_parts(self) -> tuple[int, int]:
        count = len(self.faces("off"))
        return (1, count) if get_field(self, "object_style") in _COLUMNS else (count, 1)

    def flat_look(self) -> str:
        column = get_field(self, "object_style") in _COLUMNS
        return f'look="{"column" if column else "row"}"'

    def round_edges(self) -> tuple[int, int]:
        return text_edges(self.shown_frame(), self.shown_label(), groove=False)

    def round_room(self, side: int) -> int:
        return circle_room(side, self._text_depth())

    def _text_depth(self) -> int:
        """Return how far the frame of a button moves its text from the left and from the right side."""
        usual, narrow = frame_depth(self.shown_frame()), narrow_depth(self.shown_frame())
        # C-more 9.03 was observed to use 4 pixels in every colored frame, also in those with thinner sides.
        return max(usual, 4) if usual and narrow == usual else narrow

    def draw(self, canvas: Canvas, state: str) -> None:
        frame = self.shown_frame()
        back = Face(text_lines("", None), ValueStyle(back_color=getattr(self, "back_color", None)))
        box = draw_control(canvas, self.rect, frame, self.shown_label(), back)
        faces, direction = self.faces(state), get_field(self, "object_style")
        count = len(faces)
        size = self.rect.width, self.rect.height
        columns, lines = (1, count) if direction in _COLUMNS else (count, 1)
        # Each button has the frame again.
        across, down = self.round_edges()
        ends = text_edges(frame, None, groove=False)[1]
        # C-more gives the pixels that are left over to the first buttons of a row, one to each.
        wide, left_over = divmod(size[0] - across, columns)
        high, depth = (size[1] - down) // lines, self._text_depth()
        if canvas.micro:
            # Nobody has measured these two on a C-more Micro.
            left_over, depth = 0, frame_depth(frame)
            if several_lines(label := self.shown_label()):
                down = micro_text_edges(frame, label, groove=False, height=size[1])[1]
                high = (size[1] - down) // lines

        def grow(wide: int, high: int) -> tuple[int, int]:
            """Return the size at which the text of each round button has *wide* x *high* pixels."""
            least = next(n for n in itertools.count() if self.round_room(n) >= max(wide, high))
            return max(size[0], across + columns * least), max(size[1], down + lines * least)

        for n, face in enumerate(faces):
            left, top, right, bottom = box.x, box.y, box.right, box.bottom
            if direction in _COLUMNS:
                top, bottom = (box.y + box.height * k // count for k in (n, n + 1))
            else:
                left, right = (box.x + box.width * k // count for k in (n, n + 1))
            # A button without any room still has its text, which then gets a mark.
            right, bottom = max(right, left + 1), max(bottom, top + 1)
            cell = Box(left, top, right - left, bottom - top)
            place = wide + (n < left_over)
            if direction in _ROUND:
                square = max(self.round_room(min(place, high)), 0)
                _draw_round(canvas, face, cell, frame, square, size, grow)
                continue
            share = 1 / columns, 1 / lines
            room = place - 2 * depth, high - ends
            fitted = fit_text(canvas, face.lines, room, size, share=share)
            rect = Rect(left, top, right - left, bottom - top)
            draw_control(canvas, rect, frame, None, face, fitted)


def _draw_round(
    canvas: Canvas,
    face: Face,
    cell: Box,
    frame: int | None,
    square: int,
    size: tuple[int, int],
    grow: Callable[[int, int], tuple[int, int]],
) -> None:
    """Draw a round button in *cell*, for an object of *size*.

    *square* is the width and the height of the room for the text. *grow* is that of `fit_text`.
    """
    if face.back is not None:
        canvas.out.extend(circle_elements(cell, face.back, frame))
    shown, flaw = fit_text(canvas, face.lines, (square, square), size, grow=grow)
    inset = (cell.width - square) // 2, (cell.height - square) // 2
    alignment = Alignment.CENTER if face.alignment is None else face.alignment
    where = cell.inset(*inset, *inset)
    add_text(canvas, shown, where, face.style.text_color or 0, alignment, flaw, checked=True)


def _press_problems(obj: RadioButton | TriStateSwitch) -> Iterator[str]:
    """Yield the problems of the sound and the delay of *obj*."""
    if obj.sound == SoundType.SOUND_LIBRARY:
        yield f"sound is 'sound_library'. {LIBRARY_SOUND} Pass 'beep', or leave sound out."
    if obj.press_delay_seconds is not None and not obj.press_delay:
        yield (
            f"press_delay_seconds is {obj.press_delay_seconds}. It has no effect, because "
            "press_delay is not on. Set press_delay to True."
        )


@dataclass(frozen=True)
class RadioButton(_Buttons):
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
    - every `password`, because pycmore cannot set the password group of an object yet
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
            ("on_texts", 0xE2A3, Each(_TEXT, _MOST_BITS)),
            ("off_texts", 0xE2A8, Each(_TEXT, _MOST_BITS)),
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
    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)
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
    PLAIN: ClassVar[Mapping[str, object]] = {"back_effect": 0}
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

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from _press_problems(self)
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

    def wrong_numbers(self, project: ProjectContents) -> Iterator[Flaw]:
        yield from super().wrong_numbers(project)
        if not project.micro or self.tag_option == TagOption.DISCRETE_TAGS or not self.tags:
            return
        tag = self.known_tag(project, "tags[0]")
        if tag is None or tag.data_type not in _LONG:
            return
        # In the simulators of C-more 9.03 and of the EA9 editor, a press writes the whole tag.
        text = (
            f"has a tag of the type {tag.data_type}, and a press changes only the lower 16 bits of the tag. In "
            "the simulator of an EA3-T4CL, the button for 2 wrote -65534 into a tag that held -1. Use a tag of the "
            "type Signed_int_16 or Unsigned_int_16. Fine if nothing else writes the tag."
        )
        short = f"{OBJECT} changes only the lower 16 bits of its tag, which has 32"
        advice = "Use a tag with 16 bits. Fine if nothing else writes the tag."
        yield Flaw(text, kind="numbers", short=short, advice=advice)

    def states(self) -> dict[str, str]:
        others = range(2, (self.button_count or 3) + 1)
        return {
            "off": "while no button is on",
            "on": "while button 1 is on",
            **{f"on {n}": f"while button {n} is on" for n in others},
        }

    def faces(self, state: str) -> list[Face]:
        found = []
        lit = self.lit(state)
        for n in range(self.button_count or 3):
            on = n + 1 in lit
            style, texts = (self.on, self.on_texts) if on else (self.off, self.off_texts)
            text = texts[n] if texts is not None and n < len(texts) else None
            found.append(Face(text_lines(text, style.font), style, style.alignment))
        return found


def _lit(prefix: str, *ids: int) -> tuple[Prop, ...]:
    """Return the rows of the colors that the buttons have in one state."""
    names = ("text_color", "back_color", "back_effect", "text_blink", "back_blink")
    return group(prefix, *zip(names, ids, (COLOR, COLOR, EFFECT, FLAG, FLAG), strict=True))


@dataclass(frozen=True)
class TriStateSwitch(_Buttons):
    """Three buttons for two Discrete tags. The first button turns both tags off.

    Each other button turns its own tag on and the other tag off. `tags` is (None, tag, tag), and `texts` has
    the text of each button. While both tags are off, the first button has the look of `on`. The three buttons
    share the font.

    `write_ea9` refuses these:

    - `tags` without two different tags, or with a tag for the first button, because C-more drops it
    - a button with no text in `texts`, because C-more then shows "Button #2"
    - a tag that is not there or not Discrete
    - a round `object_style`, because C-more has none
    - every `password`, because pycmore cannot set the password group of an object yet
    - the sound `"sound_library"`, because pycmore cannot check its name
    - an interlock in `extra`, because C-more drops it
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("tags", 0xB08D, Each(TagRef(DISCRETE, needed=False, writes=True), 3)),
            (
                "object_style",
                0x2674,
                _SquareStyle(frozenset({SelectorStyle.ROW, SelectorStyle.COLUMN}), SelectorStyle),
            ),
            ("texts", 0xE29E, Each(_TEXT, 3)),
            ("font", 0x312D, FONT),
            ("alignment", 0x228F, choice(Alignment)),
        ),
        *_lit("on", 0x30DB, 0x30DC, 0x3292, 0x1291, 0x1293),
        *_lit("off", 0x30DD, 0x30DE, 0x3297, 0x1296, 0x1298),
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
    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)
    DRAWN: ClassVar[frozenset[str]] = frozenset({"object_style", "texts", "font", "alignment"})
    # What a press does, and SOUNDNAME, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"tags", "press_delay", "press_delay_seconds", "sound", 0x63BE, 0x141C, 0x241D}
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset(
        {"TRI STATE", "Button #1", "Button #2", "Button #3"}
    )

    _: KW_ONLY
    tags: tuple[str | None, ...] | None = None
    object_style: SelectorStyle | None = None
    texts: tuple[str | tuple[str, ...] | None, ...] | None = None
    font: Font | None = None
    alignment: Alignment | None = None
    on: ValueStyle = field(default_factory=ValueStyle)
    off: ValueStyle = field(default_factory=ValueStyle)
    label: Label = field(default_factory=Label)
    press_delay: bool = False
    press_delay_seconds: float | None = None
    sound: SoundType | None = None
    password: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        on, off = theme.colors("current"), theme.colors(role)
        return {
            "frame": theme.frame,
            "font": theme.button_font,
            "on.text_color": on.text,
            "on.back_color": on.back,
            "off.text_color": off.text,
            "off.back_color": off.back,
        }

    def language_path(self, key3: str, index: int | None = None) -> str | None:
        # C-more has the text of the first button apart from those of the other two.
        if key3 in ("OnText", "OffText"):
            return "texts[0]"
        if key3 in ("OnTextArray", "OffTextArray") and index is not None:
            return f"texts[{index + 1}]"
        return super().language_path(key3, index)

    def ignored(self) -> dict[str, str]:
        return {"password": DELAYED_PASSWORD} if self.press_delay else {}

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from _press_problems(self)
        tags, texts = self.tags or (), self.texts or ()
        if len(tags) != 3 or tags[0] is not None or None in tags[1:]:
            yield "tags must be None and two tags, because the first button turns both tags off."
        elif tags[1] == tags[2]:
            yield "tags has a tag two times. Pass another tag for each button."
        if len(texts) != 3 or None in texts:
            found = len([text for text in texts if text is not None])
            yield f"texts has {found} texts, and there are 3 buttons. Pass a text for each button."

    def states(self) -> dict[str, str]:
        return {
            "off": "while button 1 is on",
            "on": "while button 2 is on",
            "on 2": "while button 3 is on",
        }

    def faces(self, state: str) -> list[Face]:
        lit = self.lit(state) or {0}
        found = []
        for n in range(3):
            text = self.texts[n] if self.texts is not None and n < len(self.texts) else None
            style = self.on if n in lit else self.off
            found.append(Face(text_lines(text, self.font), style, self.alignment))
        return found


def _set_states(call: Call, states: object) -> int | None:
    """Set the texts of ``states=`` and return the number of buttons, or report a problem."""
    states = plain_keys(states)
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
    call.texts("states", states, "off_texts")
    _set_on_texts(call, states)
    return count


def _set_on_texts(call: Call, texts: Mapping[Any, Any]) -> None:
    """Give a pressed button the same text as the others, unless `settings=` has another one.

    *texts* has the text of each button as its values.
    """
    # `call.texts` reports a text that is not right.
    held = [held_text("texts", text, []) for text in texts.values()]
    if not any(text is None or _TEXT.check(text) for text in held):
        call.default("on_texts", tuple(held))


def _set_off(call: Call, tags: Any, off: object) -> int | None:
    """Set the tags and texts of ``tags=`` and ``off=`` and return 3, or report a problem."""
    names = call.tags(tags, "tags", "texts")
    first = held_text("off", off, call.problems)
    if first is not None and (problem := _TEXT.check(first)):
        call.wrong("off", off, problem)
        first = None
    elif first is not None and not first.strip():
        reason = 'Pass the text of the button that turns both tags off, such as "Off".'
        call.wrong("off", off, reason)
        first = None
    if names is None:
        return None
    if len(names) != 2:
        reason = (
            f"It has {len(names)} tag{'s' * (len(names) != 1)}, and off= needs two. Give Off a tag of its own "
            "in tags, and leave out off=."
        )
        call.wrong("tags", tags, reason)
        return None
    if names[0] == names[1]:
        call.wrong("tags", tags, "It has a tag two times. Pass another tag for each button.")
        return None
    call.set("tags", tags, {"tags": (None, *names)})
    # `call.tags` reports a text that is not right.
    texts = [held_text("tags", text, []) for text in tags.values()]
    if first is not None and not any(_TEXT.check(text) for text in texts):
        call.set("tags", tags, {"texts": (first, *texts)})
    return 3


@adds(
    RadioButton,
    TriStateSwitch,
    size=(240, _HEIGHT),
    small=(152, 94),
    prefix="SE",
    forms=(("tag", "states"), ("tags",), ("tags", "off")),
)
def selector(
    label: str,
    *,
    tag: object | None = None,
    states: Mapping[int, str] | None = None,
    tags: Mapping[Any, str] | None = None,
    off: str | None = None,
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
    - *tags* with two tags, and *off*, for a first button that turns both tags off:
      ``tags={"P1_Hand": "Hand", "P1_Auto": "Auto"}, off="Off"``. While both tags are off, that button is
      the lit one. If the PLC needs a tag for Off, or if there are more than two tags, give Off a tag of its
      own in *tags* and leave out *off*. There are no round buttons with *off*.

    **With** *tags*, **two tags can be on at the same time.** The PLC can turn both on, and for a press the panel
    writes one tag after the other. Both buttons are then lit, and the button of *off* is not. So use the tags in
    the PLC in a way that only one of them counts.

    The button whose bit is on has the look of the role ``current``. If no bit is on, no button has
    it, except the button of *off*. Pass ``look="column"`` for a column of buttons. For another text on a button
    that is on, pass a text for each button, such as ``settings={"on_texts": ("Hand on", "Auto on")}``.

    **The button of** *off* **is not a Stop.** It has the color of the other buttons, and `press_delay` delays
    it too. With ``press_delay=1``, the operator must press Off for a second. For a Stop, add a `button` with
    ``role="stop"`` next to the selector.
    """
    call = Call("selector", label, common, look=look, press_delay=press_delay)
    call.label(label)
    form = call.form(tag=tag, states=states, tags=tags, off=off)
    call.other_type = "Only a selector with off= has it."
    count = None
    if form == ("tag", "states"):
        call.tag(tag, path="tags", array=True)
        count = _set_states(call, states)
        call.set("tag", tag, {"tag_option": TagOption.WORD_TAG})
    elif form == ("tags",):
        names = call.tags(tags, "tags", "off_texts")
        if names is not None and tags is not None:
            _set_on_texts(call, tags)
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
    elif form == ("tags", "off"):
        call.cls = TriStateSwitch
        call.other_type = "A selector with off= does not have it. There, 'font' and 'alignment' are for all buttons."
        count = _set_off(call, tags, off)
    elif tag is not None:
        call.tag(tag, path="tags", array=True)  # So the error says that a tag is wrong, too.
    size: Size | None = None
    small: Size | None = None
    parts = (1, 1)
    if count is not None:
        if call.cls is RadioButton:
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
    call.place("secondary", size=size, small=small, parts=parts)
