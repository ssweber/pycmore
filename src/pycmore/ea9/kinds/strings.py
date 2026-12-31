"""The texts that a tag holds, or that depend on a tag."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from ...tags import Tag, TagDataType
from .._calls import COMPARISONS, Call, Common, When, adds, current_theme
from .._draw import DEFAULT_FONT, WHITE, Face, Lines, between_sides, micro_text_edges, text_edges
from .._object import Caption, Label, ProjectContents, StyledObject, ValueStyle, colored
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
from .._values import plain_keys, shown, word_list
from .._warned import NAME as OBJECT
from .._warned import Flaw
from ..themes import STATES, role_advice
from .lamps import IndicatorLight
from .numbers import (
    ENTRY_STYLE,
    FOCUS,
    FOCUS_NEEDS_NO_KEYPAD,
    UNUSED_KEYPAD,
    VALUE,
    EntryStyle,
    Focus,
)
from .states import MOST_STATES, NUMBER_TYPE, MultiStateIndicator, StateNumber
from .texts import font_as_read

if TYPE_CHECKING:
    from .._settings import TextDisplaySettings, TextEntrySettings
    from ..themes import Theme

__all__ = ["DynamicText", "TextEntry", "text_display", "text_entry"]

STRING = TagTypes(
    frozenset({TagDataType.ASCII_STRING}), f"Pass a tag of the type {TagDataType.ASCII_STRING}."
)
# `text_display` has another form for each of the other types.
_READ = replace(
    STRING,
    choose=f"{STRING.choose} For a bit, pass on= and off= too. For a number, pass states= too.",
)


def _string_tag(types: TagTypes, *, writes: bool) -> tuple[Prop, ...]:
    return rows(
        ("tag", 0x3075, TagRef(types, needed=True, writes=writes)), ("byte_swap", 0x16AC, FLAG)
    )


_ALIGNMENT = rows(("alignment", 0x228F, choice(Alignment)))
_LENGTH = Int(1, 0x7FFF)
_CAPITALS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_WORD = 8  # The characters that a line can lose, because the next word does not fit in it.
_LONG_WORD = (
    16  # The letters of a long word, such as RECIRCULATION. Few words of an operator are longer.
)
# The trigger of a text display: the number of the system tag SYS Bit On, and 1 for ON. The EA9
# editor writes -1 for ON. C-more 9.03 drops that and leaves the value of the trigger empty.
_ALWAYS = (Property(0x3074, 30001), Property(0x26A0, 1))
# In C-more Micro, 30001 is SYS DISABLE SYSTEM SCREEN. 30002 is SYS GO TO SETUP MENU, and 0 is OFF. No tag is
# always on there, and a user has a reason to turn on 30001.
_MICRO_ALWAYS = (Property(0x3074, 30002), Property(0x26A0, 0))
_TRIGGER = "pycmore sets the trigger itself, so that the text always shows. For a condition, use visibility."
_NAMES = {
    0x3074: "TRIGGERTAGID",
    0x26A0: "TRIGGEREDGE",
    0x26AA: "TRIGGERCONDITION",
    0x56AB: "TRIGGERVALUE",
}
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

    def guess(self) -> str | None:
        text = self.seen.get(self.tag, "")
        if text.isascii() and text.isprintable():
            return None
        return "pycmore does not know how C-more shows some characters of this text."

    def face(self, state: str) -> Face:
        text, own, sunken = self.seen.get(self.tag), self.value, not self.PRESSABLE
        if text and self.byte_swap:  # The last one of an odd number of characters is gone.
            pairs = zip(text[::2], f"{text}\0"[1::2], strict=False)
            text = "".join(b + a for a, b in pairs).partition("\0")[0]
        lines = Lines(("Text" if text is None else text,), own.font or DEFAULT_FONT)
        if text is not None:  # C-more breaks its lines as those of a `Caption`.
            own = Caption(text, own.text_color, own.back_color)
        example = lines.font if text is None else None
        return Face(lines, own, self.alignment, empty=WHITE, sunken=sunken, example=example)

    def standard_height(self, height: int, project: ProjectContents) -> int:
        # `problems` refuses an object with no room for one line.
        return max(height, self._edges(project)[1] + self._height_of(1, project))

    def _height_of(self, count: int, project: ProjectContents) -> int:
        """Return the height that *count* lines of the text need."""
        lines = self._lines()
        return max(count * lines.line_height, lines.ea9_height if project.panel.ea9 else 0)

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
        fitting = self._fitting(project)
        if longest <= fitting:
            return
        in_line, more, lines = self.room(project)
        sides, edges = self._edges(project)
        # In an object that is too low for one line, more width does not help.
        options = ["make it wider"] if lines else []
        if in_line:
            needed = 1 + -(-max(longest - in_line, 0) // more)
            height = edges + self._height_of(needed, project)
            if height <= project.panel.height:
                options.insert(0, f"make the object about {height} pixels high")
        if not options:
            options = ["make it higher and wider"]
        if self.rect.width > sides and self.rect.height > edges:
            options.append("set value.font to a smaller font")
        advice = word_list(options, ", or ")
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

    def keeps_font(self, project: ProjectContents) -> str | None:
        if self.known_tag(project, "tag") is not None:
            return None
        return f"pycmore does not know how many characters the tag {self.tag!r} can have."

    def longest_word(self, project: ProjectContents) -> int:
        tag = self.known_tag(project, "tag")
        if tag is None:
            return 0
        return min(self.room(project)[0], self.longest_text or tag.data_count, _LONG_WORD)

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        """Yield that the tag can have a longer text than *longest_text*, if C-more would cut it off."""
        yield from super().number_warnings(project)
        tag, fitting = self.known_tag(project, "tag"), self._fitting(project)
        if tag is None or self.longest_text is None or not self.placed:
            return
        # `problems` reports a `longest_text` that does not fit.
        if self.longest_text <= fitting < tag.data_count:
            text = (
                f"shows about {fitting} of the {tag.data_count} characters that {tag.tag_name} can "
                "have. C-more cuts off the rest of a longer text without a sign. Make the object "
                f"larger, or make sure that the PLC never has more than {fitting} characters."
            )
            short = f"{OBJECT} shows about {fitting} of the {tag.data_count} characters that its tag can hold"
            advice = ("Fine if the PLC never sends a longer text. Otherwise make it larger.",)
            yield Flaw(text, kind="text", short=short, advice=advice)

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        font = font_as_read(self, self.value.font, project)
        obj = replace(obj, value=replace(self.value, font=font))
        fitting, tag = obj._fitting(project), self.known_tag(project, "tag")
        if tag is None or not fitting or not obj.cuts_text(project):
            return obj, notes
        # Without `longest_text`, the writer refuses the object.
        reason = (
            f"{self.tag!r} can hold {tag.data_count} characters, and about {fitting} fit in the object. The "
            "panel cuts off the rest without a sign."
        )
        return replace(obj, longest_text=fitting), [*notes, ("longest_text", fitting, reason)]

    def cuts_text(self, project: ProjectContents) -> bool:
        tag = self.known_tag(project, "tag")
        if tag is None or tag.data_type != TagDataType.ASCII_STRING:
            return False
        return self._fitting(project) < (self.longest_text or tag.data_count)

    def _fitting(self, project: ProjectContents) -> int:
        """Return about how many characters the object shows."""
        in_line, more, lines = self.room(project)
        return in_line + more * (lines - 1) if in_line and lines else 0

    def room(self, project: ProjectContents) -> tuple[int, int, int]:
        """Return the characters that fit in the first line and in each other one, and the lines.

        This is an estimate for a text in capital letters. C-more goes to the next line at a space,
        so a line can end before it is full. The numbers are low rather than high, because C-more
        cuts off a text that does not fit without a sign.
        """
        lines = self._lines()
        sides, edges = self._edges(project)
        in_line = int(max(self.rect.width - sides, 0) / (lines.width(_CAPITALS)[0] / 26))
        more = in_line - min(_WORD, in_line // 2)
        return in_line, more, max(self.rect.height - edges, 0) // lines.line_height

    def _lines(self) -> Lines:
        return Lines(("",), self.value.font or DEFAULT_FONT)

    def _edges(self, project: ProjectContents) -> tuple[int, int]:
        """Return the width and the height that the label, the frame and its groove take."""
        if project.micro:
            groove, height = not self.PRESSABLE, self.rect.height
            return micro_text_edges(
                self.shown_frame(), self.shown_label(), groove=groove, height=height
            )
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

    C-more Micro has no tag that is always on. So `write_micro` sets SYS GO TO SETUP MENU with the state OFF,
    and the box is empty while that tag is on. In the simulator, the panel then showed its setup menu and no
    screen. Nobody has tried it on a panel. If the tag stays on after the menu, or if SYS DISABLE SYSTEM SCREEN
    blocks the menu, the screen can show empty boxes.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *_string_tag(_READ, writes=False),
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
    MICRO_FIXED: ClassVar[tuple[Property, ...]] = _MICRO_ALWAYS
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = _NAMES
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = dict.fromkeys(EXTRA_NAMES, _TRIGGER)

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        trigger = [item for item in self.extra if item.id in _NAMES]
        if not project.micro and trigger == [_ALWAYS[0]]:
            # The EA9 editor 6.80 leaves out the 1, because it is the default.
            self = replace(self, extra=(*self.extra, _ALWAYS[1]))
        obj, notes = super().as_read(project)
        if not trigger:
            wrong = " In the simulator of C-more Micro, such an object showed two wrong characters."
            reason = (
                f"The object has no trigger.{wrong if project.micro else ''} pycmore writes a trigger that always "
                "shows the text."
            )
            notes = [*notes, ("TRIGGERTAGID", None, reason)]
        return obj, notes

    def extra_reason(
        self, item: Property, names: Mapping[int, str], project: ProjectContents
    ) -> tuple[object, str] | None:
        if item.id not in _NAMES:
            return None
        if item.id != 0x3074:
            return item.value, "It is a part of the trigger of the text."
        number: Any = item.value
        name = names.get(number)
        start = "The text shows only while this trigger is true, and pycmore cannot write that."
        if (condition := self.shown_while(project.tags.get(name or ""))) is None:
            return (
                name or number,
                f"{start} Without the trigger settings in extra, the text always shows.",
            )
        way = (
            f"Remove the trigger settings from extra and use visible={condition}. In the object, that is "
            "the field visibility. It hides the whole object, not only the text."
        )
        if self.visibility.enabled:
            way = (
                "The object has a condition too, and it can have only one. Let your PLC write one bit for both. "
                "Remove the trigger settings from extra and use that bit in visibility."
            )
        return name, f"{start} {way}"

    def shown_while(self, tag: Tag | None) -> When | None:
        """Return the condition of the trigger in `extra`, whose tag is *tag*, or None if it is not clear."""
        found: dict[int, Any] = {item.id: item.value for item in self.extra if item.id in _NAMES}
        if tag is None or len(found) != sum(item.id in _NAMES for item in self.extra):
            return None
        if tag.data_type == TagDataType.DISCRETE:
            # Without the setting, the simulator showed the text while the bit was on.
            state = found.get(0x26A0, 1)
            return When(tag.tag_name, "==", state) if state in (0, 1) else None
        words = {int(condition): word for word, condition in COMPARISONS.items()}
        word, value = words.get(found.get(0x26AA, -1)), found.get(0x56AB)
        if word is None or value is None:
            return None
        # The file holds 3 as 3.0.
        return When(tag.tag_name, word, int(value) if value.is_integer() else value)


@dataclass(frozen=True)
class TextEntry(_String):
    """A text in a tag that the operator can change.

    With `"no_keypad"` as `object_style`, the operator enters the text with an external
    device, such as a bar code reader, and a press opens no keypad.

    `write_ea9` refuses these:

    - a `keypad` other than 11005 and 11405, the editor's keypads for a text
    - a `focus` without `"no_keypad"`, because it has no effect
    - a `keypad` other than the default with `"no_keypad"`, because it has no effect
    - every `password`, because pycmore cannot set the password group of an object yet
    - an interlock in `extra`, because C-more drops it
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *_string_tag(STRING, writes=True),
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
    SETS_VALUE: ClassVar[bool] = True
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


def _set_states(call: Call, states: object, roles: object) -> None:
    """Set the texts of ``states=`` and the colors of ``roles=``, or report a problem."""
    states, roles = plain_keys(states), plain_keys(roles)
    if not isinstance(states, Mapping) or not states:
        reason = 'Pass a mapping from each number to a text, as {1: "Filling", 2: "Heating"}.'
        call.wrong("states", states, reason)
        return
    rule = StateNumber()
    if reasons := [
        f"It has the number {shown(n)}. {why}" for n in states if (why := rule.check(n))
    ]:
        call.wrong("states", states, reasons[0])
        return
    count = len(states)
    if count > MOST_STATES:
        call.wrong("states", states, f"It has {count} numbers. The most is {MOST_STATES}.")
        return
    call.texts("states", states, "texts")
    fields = {"numbers": tuple(states), "used": (True,) * count, "number_type": NUMBER_TYPE}
    call.set("states", states, fields)
    if roles is None:
        return
    if not isinstance(roles, Mapping):
        reason = 'Pass a mapping from a number of states to a role, as {3: "danger"}.'
        call.wrong("roles", roles, reason)
        return
    theme = current_theme()
    known = theme.known_roles(STATES)
    for number, role in roles.items():
        if type(number) is not int or number not in states:
            reason = f"It has {shown(number)}, which is not a number of states."
            call.wrong("roles", roles, reason)
            return
        if role not in known:
            reason = f"It has the role {shown(role)}. {role_advice(role, known)}"
            call.wrong("roles", roles, reason)
            return
    colors = [theme.colors(roles.get(number, "reading")) for number in states]
    call.default("text_colors", tuple(color.text for color in colors))
    call.default("back_colors", tuple(color.back for color in colors))


@adds(
    DynamicText,
    IndicatorLight,
    MultiStateIndicator,
    size=(360, 96),
    small=(228, TOUCH),
    prefix="TD",
    forms=(("tag",), ("tag", "on", "off"), ("tag", "states")),
)
def text_display(
    label: str,
    *,
    tag: object = None,
    on: str | None = None,
    off: str | None = None,
    states: Mapping[int, str] | None = None,
    roles: Mapping[int, str] | None = None,
    longest_text: int | None = None,
    **common: Unpack[Common[TextDisplaySettings]],
) -> None:
    """Add a text that the operator can only read, with *label* above it.

    Pass one of these:

    - *tag*, for a tag of the type Ascii_String that holds the text:
      ``text_display("Recipe", tag="Recipe_Name")``.
    - *tag*, *on* and *off*, for a Discrete tag:
      ``text_display("Guard", tag="Guard_Open", on="Guard open", off="Guard closed")``.
    - *tag* and *states*, for a tag that holds a whole number:
      ``text_display("Step", tag="Step", states={1: "Filling", 2: "Heating"})``.

    About 16 capital letters fit in the standard size in every theme, and about 12 on a 4 inch panel. Pass
    ``width=`` and ``height=`` for a longer text. C-more continues a long text on the next line, and cuts
    off what does not fit.

    **A tag with the text.** The `data_count` of the tag is the most characters that it can hold.
    `write_ea9` refuses a tag that can hold more characters than fit. If its texts are always shorter, pass
    the number of characters of the longest one as *longest_text*. C-more then cuts off a longer text without
    a sign, and pycmore gives a warning about that.

    **A bit.** Both texts have the same colors, and at most 500 characters. For a color that depends on the
    bit, use `lamp`.

    **A number.** *states* has the text of 1 to 255 numbers, and each text has at most 500 characters. A
    number can be negative if the tag can hold it. *roles* gives some of the numbers a color of `lamp`:
    ``roles={2: "warning", 3: "danger"}``. The roles are those of `lamp`. A member of an
    `IntEnum` counts as its number.

    **While the tag has a number that is not in** *states*, **the object is empty and gray.** To the
    operator, that can look like a fault of the panel. So give each number that the PLC can write a text, also
    the 0 that a tag can have after a start. ``settings={"other_number": "error_message"}`` shows a message
    such as MESSAGE 7 NOT PROGRAMMED instead. ``settings={"other_number": "last_text"}`` keeps the last
    text, which is then wrong. All of this was seen in C-more's simulator, and not on a panel.

    **A C-more Micro** shows the text of a tag only in a KOYO font, so pycmore replaces the font of the theme there.
    With *states*, pycmore adds a `text` for each number, and ``visible=`` can use only *tag*. For a number that
    is not in *states*, a C-more Micro shows only the label. A CM5 also shows an empty gray box. A screen of a
    C-more Micro can have at most 255 texts and shapes. Each number counts as one, and so do the label and each
    part of the title bar.

    For the texts of the message database, use `text_lookup`.
    """
    call = Call("text_display", label, common)
    for name in call.given & {"look", "object_style"}:
        # Only the type for a bit has it, and a round text looks like a lamp.
        call.refuse(name, "A text_display is always a rectangle. For a round lamp, use lamp().")
    call.label(label)
    form = call.form(tag=tag, on=on, off=off, states=states)
    call.other_type = "Only a text_display with on= and off=, or with states=, has it."
    if form == ("tag", "on", "off"):
        call.cls = IndicatorLight
        call.other_type = (
            "A text_display with on= and off= does not have it. Its settings for the texts start with "
            "'on.' and 'off.', such as 'on.text_color'."
        )
        call.text("on", on, "on.text")
        call.text("off", off, "off.text")
        if isinstance(on, str) and isinstance(off, str) and on.strip() == off.strip():
            reason = "It looks the same as on, so nothing would show the state of tag."
            call.wrong("off", off, reason)
    elif form == ("tag", "states"):
        call.cls = MultiStateIndicator
        call.other_type = (
            "A text_display with states= does not have it. Some of its settings have a value for each "
            "text, such as 'text_colors' and 'fonts'."
        )
        _set_states(call, states, roles)
    if form is not None:
        call.tag(tag)
        if longest_text is not None and form != ("tag",):
            reason = "It is only for a tag that holds the text. Leave it out."
            call.wrong("longest_text", longest_text, reason)
        elif longest_text is not None:
            _set_longest(call, longest_text)
        if roles is not None and form != ("tag", "states"):
            call.wrong("roles", roles, "It is only for states=. Leave it out.")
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
    code reader. `write_micro` refuses this setting. A C-more Micro shows the text only in a KOYO font, so pycmore
    replaces the font of the theme there.
    """
    call = Call("text_entry", label, common)
    call.label(label)
    call.tag(tag)
    _set_longest(call, longest_text)
    call.place("setpoint")
