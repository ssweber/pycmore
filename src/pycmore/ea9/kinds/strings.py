"""The texts that a tag holds."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar, Unpack

from ...tags import TagDataType
from .._calls import Call, Common, adds
from .._draw import DEFAULT_FONT, WHITE, Face, Lines, between_sides, text_edges
from .._object import Label, ProjectContents, StyledObject, ValueStyle, colored
from .._records import Property
from .._rect import Rect
from .._schema import (
    END,
    FLAG,
    FRAME_TYPE,
    LABEL,
    NAME,
    NO_INTERLOCK,
    PASSWORD,
    VISIBILITY,
    Alignment,
    Int,
    Prop,
    TagRef,
    TagTypes,
    choice,
    rows,
)
from .._sizes import TOUCH
from .numbers import (
    ENTRY_STYLE,
    FOCUS,
    FOCUS_NEEDS_NO_KEYPAD,
    UNUSED_KEYPAD,
    VALUE,
    EntryStyle,
    Focus,
)

if TYPE_CHECKING:
    from .._settings import TextDisplaySettings, TextEntrySettings
    from ..themes import Theme

__all__ = ["DynamicText", "TextEntry", "text_display", "text_entry"]

STRING = TagTypes(
    frozenset({TagDataType.ASCII_STRING}), f"Pass a tag of the type {TagDataType.ASCII_STRING}."
)


def _string_tag(*, writes: bool) -> tuple[Prop, ...]:
    return rows(
        ("tag", 0x3075, TagRef(STRING, needed=True, writes=writes)), ("byte_swap", 0x16AC, FLAG)
    )


_ALIGNMENT = rows(("alignment", 0x228F, choice(Alignment)))
_LENGTH = Int(1, 0x7FFF)
_CAPITALS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_WORD = 8  # The characters that a line can lose, because the next word does not fit in it.
# The trigger of a text display: the number of the system tag SYS Bit On, and 1 for ON. The EA9
# editor writes -1 for ON. C-more 9.03 drops that and leaves the value of the trigger empty.
_ALWAYS = (Property(0x3074, 30001), Property(0x26A0, 1))
_TRIGGER = "pycmore sets the trigger itself, so that the text always shows."
# The editor's own keypads for a text: the EA9 style and Classic.
_KEYPADS = (11005, 11405)


@dataclass(frozen=True)
class _String(StyledObject):
    """The fields that a text display and a text entry have in common.

    `longest_text` is the number of characters of the longest text that you expect in the tag, or
    None for the `data_count` of the tag. `write_ea9` checks that so many characters fit. The file
    does not hold `longest_text`.
    """

    DRAWN: ClassVar[frozenset[str]] = frozenset({"alignment"})

    _: KW_ONLY
    tag: str | None = None
    byte_swap: bool = False
    value: ValueStyle = field(default_factory=ValueStyle)
    alignment: Alignment | None = None
    label: Label = field(default_factory=Label)
    longest_text: int | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.longest_text is not None and (problem := _LENGTH.check(self.longest_text)):
            raise self.refusal("longest_text", problem)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"frame": theme.frame, **colored("value", theme.colors(role), theme.value_font)}

    def face(self, state: str) -> Face:
        lines = Lines(("Text",), self.value.font or DEFAULT_FONT)
        sunken = not self.PRESSABLE
        return Face(
            lines, self.value, self.alignment, empty=WHITE, sunken=sunken, example=lines.font
        )

    def standard_height(self, height: int, project: ProjectContents) -> int:
        # `problems` refuses an object with no room for one line.
        return max(height, self._edges()[1] + self._lines().line_height)

    def problems(self, project: ProjectContents) -> Iterator[str]:
        tag = self.known_tag(project, "tag")
        if tag is None or tag.data_type != TagDataType.ASCII_STRING:
            return
        longest = tag.data_count if self.longest_text is None else self.longest_text
        if longest > tag.data_count:
            yield (
                f"longest_text is {longest}, but the tag {self.tag!r} holds only {tag.data_count} "
                f"characters. Pass at most {tag.data_count}, or leave longest_text out."
            )
            return
        if not self.placed:
            return
        fitting = self._fitting()
        if longest <= fitting:
            return
        in_line, more, lines = self.room()
        sides, edges = self._edges()
        # In an object that is too low for one line, more width does not help.
        options = ["make it wider"] if lines else []
        if in_line:
            needed = 1 + -(-max(longest - in_line, 0) // more)
            height = edges + needed * self._lines().line_height
            if height <= project.panel.height:
                options.insert(0, f"make the object about {height} pixels high")
        if not options:
            options = ["make it higher and wider"]
        if self.rect.width > sides and self.rect.height > edges:
            options.append("set value.font to a smaller font")
        advice = ", or ".join(filter(None, (", ".join(options[:-1]), options[-1])))
        advice = f"{advice[0].upper()}{advice[1:]}{self.or_thinner_frame()}."
        what = f"longest_text is {longest}."
        if self.longest_text is None:
            what = f"tag is {self.tag!r}, and it holds up to {longest} characters."
            if fitting:
                advice += (
                    " If the texts in the tag are always shorter, pass the length of the longest "
                    "one as longest_text."
                )
        yield (
            f"{what} {f'About {fitting}' if fitting else 'No'} characters fit in "
            f"{self.rect.width} x {self.rect.height} pixels, and C-more cuts off the rest without a "
            f"sign. {advice}"
        )

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        """Yield that the tag can have a longer text than *longest_text*, if C-more would cut it off."""
        tag, fitting = self.known_tag(project, "tag"), self._fitting()
        if tag is None or self.longest_text is None or not self.placed:
            return
        # `problems` reports a `longest_text` that does not fit.
        if self.longest_text <= fitting < tag.data_count:
            yield (
                f"shows about {fitting} of the {tag.data_count} characters that {tag.tag_name} can "
                "have. C-more cuts off the rest of a longer text without a sign. Make the object "
                f"larger, or make sure that the PLC never has more than {fitting} characters."
            )

    def _fitting(self) -> int:
        """Return about how many characters the object shows."""
        in_line, more, lines = self.room()
        return in_line + more * (lines - 1) if in_line and lines else 0

    def room(self) -> tuple[int, int, int]:
        """Return the characters that fit in the first line and in each other one, and the lines.

        This is an estimate for a text in capital letters. C-more goes to the next line at a space,
        so a line can end before it is full. The numbers are low rather than high, because C-more
        cuts off a text that does not fit without a sign.
        """
        lines = self._lines()
        sides, edges = self._edges()
        in_line = int(max(self.rect.width - sides, 0) / (lines.width(_CAPITALS)[0] / 26))
        more = in_line - min(_WORD, in_line // 2)
        return in_line, more, max(self.rect.height - edges, 0) // lines.line_height

    def _lines(self) -> Lines:
        return Lines(("",), self.value.font or DEFAULT_FONT)

    def _edges(self) -> tuple[int, int]:
        """Return the width and the height that the label, the frame and its groove take."""
        # In a large rectangle, because a box that has no room has the size 0.
        large, frame = Rect(0, 0, 1000, 1000), self.shown_frame()
        box = between_sides(self.pressed_box(large), frame)
        sides, edges = text_edges(frame, self.shown_label(), groove=not self.PRESSABLE)
        return max(large.width - box.width, sides), max(large.height - box.height, edges)


@dataclass(frozen=True)
class DynamicText(_String):
    """A text from a tag that the operator can only read.

    C-more shows the text only while a trigger tag has a value. `write_ea9` sets the system tag SYS
    Bit On as the trigger, so the text always shows. Use `visibility` to hide the object.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *_string_tag(writes=False),
        *VALUE,
        *_ALIGNMENT,
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    # The order of the characters. The preview shows a text of its own.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"byte_swap"})
    FIXED: ClassVar[tuple[Property, ...]] = _ALWAYS
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {
        0x3074: "TRIGGERTAGID",
        0x26A0: "TRIGGEREDGE",
        0x26AA: "TRIGGERCONDITION",
        0x56AB: "TRIGGERVALUE",
    }
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = dict.fromkeys(EXTRA_NAMES, _TRIGGER)


@dataclass(frozen=True)
class TextEntry(_String):
    """A text in a tag that the operator can change.

    With `"no_keypad"` as `object_style`, the operator enters the text with an external
    device, such as a bar code reader, and a press opens no keypad.

    `write_ea9` refuses these:

    - a `keypad` other than 11005 and 11405, the editor's keypads for a text
    - a `focus` without `"no_keypad"`, because it has no effect
    - a `keypad` other than the default with `"no_keypad"`, because it has no effect
    - every `password`, because pycmore cannot set the password group yet
    - an interlock in `extra`, because C-more drops it
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *_string_tag(writes=True),
        *ENTRY_STYLE,
        *rows(("keypad", 0x36C9, Int(0, 0xFFFF))),
        *VALUE,
        *_ALIGNMENT,
        *LABEL,
        *FOCUS,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("setpoint",)
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    PRESSABLE: ClassVar[bool] = True
    # The same as for a NumericEntry, so that both have the same height next to each other.
    PRESSED_INSIDE: ClassVar[bool] = False
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {
            "byte_swap",
            # The style chooses a keypad on the screen or an input device, as for a NumericEntry.
            "object_style",
            "keypad",
            *(prop.path for prop in FOCUS),
            # PASSWORDMASTER and PASSWORDGROUP.
            *(0x141C, 0x241D),
        }
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"TEXT ENTRY"})

    _: KW_ONLY
    object_style: EntryStyle | None = None
    keypad: int | None = 11405
    focus: Focus = field(default_factory=Focus)
    password: bool = False

    def ignored(self) -> dict[str, str]:
        if self.object_style != EntryStyle.NO_KEYPAD:
            return {"focus": FOCUS_NEEDS_NO_KEYPAD}
        return {"keypad": UNUSED_KEYPAD}

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        if self.object_style != EntryStyle.NO_KEYPAD and self.keypad not in _KEYPADS:
            yield (
                f"keypad is {self.keypad}. The project has only the editor's keypads. "
                f"Pass one of {', '.join(map(str, _KEYPADS))}."
            )


def _set_longest(call: Call, longest_text: int | None) -> None:
    if longest_text is not None:
        call.set("longest_text", longest_text, {"longest_text": longest_text})


@adds(DynamicText, size=(360, 96), small=(228, TOUCH), prefix="TD")
def text_display(
    label: str,
    *,
    tag: object,
    longest_text: int | None = None,
    **common: Unpack[Common[TextDisplaySettings]],
) -> None:
    """Add a text that the operator can only read, with *label* above it.

    *tag* is a tag of the type Ascii_String. Its `data_count` is the most characters that it can
    hold. C-more continues a long text on the next line, and cuts off what does not fit. About 16
    capital letters fit in the standard size in every theme, and about 12 on a 4 inch panel. Pass
    ``width=`` and ``height=`` for a longer text.

    `write_ea9` refuses a tag that can hold more characters than fit. If its texts are always
    shorter, pass the number of characters of the longest one as *longest_text*. C-more then cuts
    off a longer text without a sign, and pycmore gives a warning about that.
    """
    call = Call("text_display", label, common)
    call.label(label)
    call.tag(tag)
    _set_longest(call, longest_text)
    call.place("reading")


@adds(TextEntry, size=(360, 96), small=(228, TOUCH), prefix="TE")
def text_entry(
    label: str,
    *,
    tag: object,
    longest_text: int | None = None,
    **common: Unpack[Common[TextEntrySettings]],
) -> None:
    """Add a text that the operator can change, with *label* above it.

    A press opens a keypad with letters. *tag* is a tag of the type Ascii_String. `write_ea9` refuses
    a tag that can hold more characters than fit, and *longest_text* changes that as for
    `text_display`. It does not limit what the operator can enter.

    ``settings={"object_style": "no_keypad"}`` takes the keypad away, for an input device such as a bar
    code reader.
    """
    call = Call("text_entry", label, common)
    call.label(label)
    call.tag(tag)
    _set_longest(call, longest_text)
    call.place("setpoint")
