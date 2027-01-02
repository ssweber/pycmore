"""Write the Python script that makes the screens of a project from `read_micro` or `read_ea9`.

`made_script` works in these steps:

1. `_Writer.item` finds the call for each object, such as ``button("Start", tag="Start")``. It runs the call and
   compares the result with the old object. What differs goes into ``style=`` and ``settings=``. So this module
   has no list of the defaults of the functions.
2. `pycmore.ea9._rows` guesses the rows and columns from the places of the objects. If the guess does not work,
   `_Writer.place` gives each object of that screen its old place with ``at=``. `pycmore.ea9._guesses` guesses the
   title and the buttons beside it. `_Writer.bars` tries a title bar with them, and `_Writer.arrange` says how well
   the objects fit below it.
3. `_Writer.check` runs the whole panel and compares each object with the old one. A comment names what still
   differs. So everything that the reader read is in the script, or the script says that it is missing.
4. `_Writer.write_problems` does what the last line of the script does, and the top of the script says why
   `write_micro` or `write_ea9` refuses it.

An object of a type that has no row in `CALLS` is a comment. `_Target` has what differs between a script for a
C-more Micro and one for the other panels. `_Writer.target` is the one for the project.
"""

from __future__ import annotations

import ast
import inspect
import itertools
import os
import re
import sys
import warnings
from bisect import bisect_left
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import astuple, dataclass, field, fields, replace
from itertools import combinations, islice, zip_longest
from pathlib import Path
from statistics import median_low
from tempfile import TemporaryDirectory
from textwrap import indent, wrap
from typing import Any, NamedTuple

from ..tags import Device, Tag, TagDataType
from ._blocks import gives_advice
from ._calls import COMPARISONS, KINDS, NAME_LENGTH, When, name_words
from ._checks import nearest, one_project, with_bit_values
from ._code import (
    HERE,
    WIDTH,
    Beside,
    broken,
    call,
    code,
    comment,
    filled,
    flat,
    named,
    with_block,
)
from ._drawings import check_settings
from ._fonts import LAST_SIZE, Font, PanelFonts, koyo_font
from ._guesses import heading_of, links, start_or_stop
from ._images import PictureFile, decode_file, held_files, png_of
from ._micro import (
    FUNCTION_KEYS,
    NOT_USED,
    SCRIPT_ADDS,
    TYPES,
    _other_target,
    background,
    blinks,
    function_keys,
    groups_off,
    missing,
)
from ._micro_alarms import MicroAlarm, alarm_tags, problems_of
from ._micro_messages import MicroMessage, message_problems
from ._object import (
    ProjectContents,
    StyledObject,
    ValueStyle,
    Visibility,
    colored,
    get_field,
    reason_for,
    with_fields,
)
from ._overlaps import pairs_of, press_both
from ._palette import hue
from ._panel_manager import START_SCREEN
from ._panels import (
    CM5_PANELS,
    EA9_MODELS,
    EA9_PANELS,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PanelSize,
)
from ._passwords import NO_PASSWORD, NO_WINDOW_PASSWORD, NOT_FROM_START, PasswordGroups
from ._program import PROGRAMS, Program
from ._protections import protecting, protection_of, protections, unknown_settings
from ._records import Property
from ._rect import Rect
from ._rows import (
    BY_HAND,
    SLACK,
    Block,
    arranged,
    body_code,
    by_hand,
    cut,
    has_middle,
    in_rows,
    leaves,
    lie_apart,
    one_place,
    rows_of,
)
from ._schema import LAST_SCREEN, OPTIONS, Condition, Each, Frame, LanguageText
from ._sizes import SMALL_GAP, TITLE_HEIGHT
from ._tag_code import TagCode, tag_code
from ._values import first_text, shown, some_of, word_list
from .build import _PAGE_NAME
from .kinds._scales import Scale
from .kinds.messages import AlarmView
from .kinds.numbers import TYPE_DIGITS, WHOLE_NUMBERS, lost_digits
from .kinds.pictures import AnimationBitmap, MultiStateBitmap, StaticBitmap
from .kinds.popup_windows import ShowPopupWindow
from .kinds.recipe_buttons import Recipe, RecipeSource, RecipeType
from .kinds.recipe_table_buttons import CallRecipe, RecipeAccess
from .kinds.screen_buttons import ScreenListType, ScreenSelector
from .kinds.selectors import TagOption
from .kinds.shapes import Circle, Line, Rectangle
from .kinds.states import MultiStateIndicator
from .kinds.strings import DynamicText, TextEntry
from .kinds.texts import StaticText
from .kinds.trends import LineTrendGraph
from .kinds.up_downs import IncDecValue, StepOperation, UpDownStyle
from .micro import NOT_VALID, Loss, ScreenProject, blank_head, write_micro
from .objects import ChangeScreen, RawObject, Screen, ScreenObject
from .project import _count_uses, write_ea9
from .themes import PLANT_LIGHT, STATES, Colors, Theme

__all__ = ["Script", "made_script", "write_script"]

LARGE = 1.5
"""A text or a number that is this many times as large as the usual one keeps its font in every look."""
MOST = 20
"""How many problems of `write_micro` or `write_ea9` the top of the script lists."""


def _named(names: Iterable[str], sizes: Iterable[PanelSize]) -> dict[str, PanelSize]:
    """Return the code for each of *sizes* and for its portrait form."""
    return {
        f"{name}{turned}": size.portrait if turned else size
        for name, size in zip(names, sizes, strict=True)
        for turned in ("", ".portrait")
    }


@dataclass(frozen=True)
class _Target:
    """What differs between the scripts for the two programs."""

    program: Program
    #: The code for each panel that has a name.
    panels: Mapping[str, PanelSize]
    #: Whether each screen gets another number, because an import into the old project needs a free one.
    renumbered: bool
    #: What to do with the passwords of the old project.
    passwords: str
    #: The fonts for the text of a tag that does not fit, the largest first.
    text_fonts: tuple[Font, ...]


_TARGETS = {
    True: _Target(
        PROGRAMS[True],
        _named(("PANEL_EA3_4IN", "PANEL_EA3_6IN"), (PANEL_EA3_4IN, PANEL_EA3_6IN)),
        True,
        "Set the passwords again in C-more Micro after the import. It has them only for a whole screen.",
        tuple(koyo_font(Font("Arial", size)) for size in (48, 24, 12, 6)),
    ),
    False: _Target(
        PROGRAMS[False],
        _named(
            (f"PANEL_{size}" for size in ("4IN", "7IN", "10IN", "12IN", "15IN", "22IN", "RHMI")),
            CM5_PANELS,
        )
        | _named(EA9_PANELS, EA9_PANELS.values()),
        False,
        "Set the passwords again in C-more after the import.",
        tuple(Font("Arial", size) for size in range(48, 5, -1)),
    ),
}
# The settings that a theme decides, by the last part of the path. Unless the script is exact, it leaves them
# out and says so at its top. A blink, leading zeros and the form of a shape are not among them.
_THEMED = {"frame", "font", "text_color", "back_color", "back_effect", "alignment", "position"}
_THEMED |= {"on_color", "off_color", "line_color", "INNERLINE"}
# It helps to draw a line in the editor. In the simulator of C-more Micro, a line with it looked the same.
_THEMED |= {"fixed"}
# What an old object looks like if it turns off a setting that pycmore cannot write, by the name of the setting. On is
# the default.
_TURNED_OFF = {
    "INNERLINE": "had no line around the value inside the frame",
    "OUTLINE": "had no line around the bar",
}
# `bar` sets these itself, if the call has another setting of the target line.
_FOLLOWS = {"target.enabled", "target.source"}
_FILE = "<script>"
# The setting whose color says what the object means, and the role for each color.
_LIT = dict.fromkeys(("IndicatorButton", "IndicatorLight"), "on.back_color")
_LIT |= dict.fromkeys(("Rectangle", "Circle"), "on_color")
_ROLES = {"red": "danger", "yellow": "warning", "green": "success"}
_RECIPE = ("tags", "numbers", "texts", "data_types", "sources", "source_tags")
_SIGNS = {condition: sign for sign, condition in COMPARISONS.items()}
_BUTTONS = ("PushButton", "IndicatorButton")
_READABLE = 12
"""The smallest font that the text of a tag gets, unless the old one was smaller."""


class Script(NamedTuple):
    """What `made_script` returns."""

    text: str
    #: How many objects are only a comment that starts with ``Missing:``.
    missing: int
    #: Why `write_micro` or `write_ea9` refuses the screens and the tags of the script.
    problems: tuple[str, ...]
    #: The bytes of each PNG that the script names, by its path.
    pictures: Mapping[Path, bytes]

    def save_pictures(self) -> None:
        """Save `pictures`. A file that is there already stays.

        Raises:
            OSError: A file cannot be written, or another program has just made one with other bytes.
        """
        for path, data in self.pictures.items():
            try:
                with path.open("xb") as file:
                    file.write(data)
            except FileExistsError:
                if path.read_bytes() != data:
                    raise


# What an object does and shows


def meaning(obj: StyledObject, *, micro: bool = True) -> _Values:
    """Return the value of each setting of *obj* that has an effect, by its path.

    A setting that the file does not have gets the default of EA1-PGM, or of the EA9 editor if *micro* is False.
    The name is left out.
    """
    # Some rules of `ignored` need `given`, which only an object from a call has.
    full = replace(with_fields(obj, PROGRAMS[micro].defaults(obj)), given=frozenset())
    found, unused, off = _Values(), full.ignored(), groups_off(full)
    paths = {prop.path for prop in obj.SETTINGS}
    # Such as the seconds of a delay that is off.
    pairs = [pair for pair in OPTIONS.values() if len(pair) == 2 and paths.issuperset(pair)]
    idle = {value for flag, value in pairs if not get_field(full, flag)}
    for prop in obj.SETTINGS:
        group, _, last = prop.path.rpartition(".")
        value = get_field(full, prop.path)
        if prop.path in idle or last in obj.FROM_FILES:
            continue
        # C-more Micro has one keypad, and the file does not name it.
        if prop.path in ("name", "advanced") or (micro and prop.path == "keypad"):
            continue
        if group in off and last not in ("enabled", "shown"):
            continue
        if micro and value is None and missing(type(obj), prop.path):
            continue
        # A password without an effect still says what somebody wanted.
        if reason_for(prop.path, unused) and not (value and protection_of(prop.path)):
            continue
        if isinstance(prop.rule, LanguageText):
            value = _text(obj, value)
        elif isinstance(prop.rule, Each) and isinstance(prop.rule.rule, LanguageText):
            value = value and tuple(_text(obj, each) for each in value)
        found[prop.path] = value
    if found.get("fill") is False:
        # In the editor, the tag and its two colors are options of the fill. Those of a line are options of its color.
        for path in ("tag", "on_color", "off_color"):
            found.pop(path, None)
        if isinstance(full, Line):
            del found["fill"]  # Without a tag, it changes nothing.
    for path in ("target.enabled", "target.colors_above"):
        if found.get(path) is False:
            found[path] = None  # Off, as in a bar without the setting.
    if isinstance(full, IncDecValue) and full.object_style != UpDownStyle.UP_DOWN:
        # One button either adds or subtracts.
        adds = full.operation == StepOperation.ADD
        found.pop("subtract_amount" if adds else "add_amount", None)
    if isinstance(obj, IncDecValue) and obj.data_type is None:
        # Both editors leave it out. The object then counts in the type of its tag, as in the call.
        found.pop("data_type", None)
    return found


def _text(obj: StyledObject, value: Any) -> Any:
    """Return the one text of *value*, or its tuple if another language has a text of its own."""
    if isinstance(value, tuple) and {*value[1:]} <= {value[0], *obj.placeholders()}:
        return value[0]
    return value


# The call for each type


class _Values(dict[str, Any]):
    """The value of each setting by its path. A setting that the object lacks is None."""

    def __missing__(self, path: str) -> None:
        return None


def _tag(has: Mapping[str, Any]) -> Any:
    return has["tag"]


def _label(has: Mapping[str, Any]) -> str:
    return first_text(has["label.text"]) if has["label.shown"] else ""


def _content(has: Mapping[str, Any]) -> str:
    return first_text(has["content.text"])


def _limits(has: Mapping[str, Any], factor: float = 1) -> tuple[float, ...]:
    ends = [has[f"range.{end}"] for end in ("minimum", "maximum")]
    return () if None in ends else tuple(end / factor for end in ends)


def _button_tags(has: Mapping[str, Any]) -> dict[str, str]:
    """Return the text of each button of a selector by its tag."""
    texts = map(first_text, has["off_texts"] or ())
    return {tag: text for tag, text in zip(has["tags"] or (), texts, strict=False) if tag}


def _choices(has: Mapping[str, Any]) -> dict[str, str]:
    # The first text is the one for off, and it has no tag.
    return dict(
        zip((has["tags"] or ())[1:], map(first_text, (has["texts"] or ())[1:]), strict=False)
    )


def _rows(has: Mapping[str, Any]) -> Iterator[tuple[Any, ...]]:
    """Yield the tag of each row of a recipe button, and its settings in the order of `_RECIPE`."""
    yield from zip_longest(*(has[path] or () for path in _RECIPE))


def _written(has: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return the fixed value that a recipe button writes to each tag."""
    found: dict[str, Any] = {}
    for tag, number, text, kind, source, _ in _rows(has):
        if source != RecipeSource.TAG:
            value = number if text is None else text
            found[tag] = bool(value) if kind == RecipeType.DISCRETE and value in (0, 1) else value
    return found or None


def _copied(has: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return the tag that a recipe button copies to each tag."""
    rows = _rows(has)
    return {tag: read for tag, *_, source, read in rows if source == RecipeSource.TAG} or None


def _fixed_first(obj: Recipe) -> Recipe:
    """Return *obj* with its rows in the order of `recipe_button`: first the fixed values, then the copies.

    The order has no effect, because `recipe_button` refuses a tag that it reads and writes.
    """
    rows = [*_rows({path: getattr(obj, path) for path in _RECIPE})]
    if any(row[0] is None for row in rows):
        return obj
    rows.sort(key=lambda row: row[4] == RecipeSource.TAG)
    changes: dict[str, Any] = {}
    for path, values in zip(_RECIPE, zip(*rows, strict=True), strict=False):
        if path == "sources":  # The file can also say that a value is fixed.
            values = [each or None for each in values]
        while values and values[-1] is None:
            values = values[:-1]
        changes[path] = tuple(values) or None
    return replace(obj, **changes)


def _one_state_each(obj: MultiStateBitmap | MultiStateIndicator) -> tuple[StyledObject, list[str]]:
    """Return *obj* with one state for each number, and a comment for each thing that is gone.

    C-more shows the first state of a number. The states of a picture go up, as `picture` sorts them.
    """
    picture = isinstance(obj, MultiStateBitmap)
    numbers = (obj.values if picture else obj.numbers) or ()
    arrays = {p.path: getattr(obj, p.path) or () for p in obj.SETTINGS if isinstance(p.rule, Each)}
    count = min(len(numbers), len(arrays["pictures" if picture else "texts"]))
    first = {number: n for n, number in reversed([*enumerate(numbers[:count])])}
    order = [
        first[number] for number in (sorted(first) if picture else dict.fromkeys(numbers[:count]))
    ]
    if order == [*range(count)]:
        return obj, []
    said = []
    if twice := [str(number) for number, times in Counter(numbers[:count]).items() if times > 1]:
        said.append(
            f"The old object had more than one {'picture' if picture else 'text'} for {some_of(twice)}. C-more shows "
            "the first one, so the others are not here."
        )
    # A damaged file can have more entries in one array than in another. Entries without a state stay at the end.
    order += range(count, max(map(len, arrays.values())))
    changes: dict[str, Any] = {
        path: tuple(entries[n] for n in order if n < len(entries))
        for path, entries in arrays.items()
        if entries
    }
    # An array with too few entries cannot skip a state, so it would move an entry to another state.
    if short := [path for path, entries in arrays.items() if 0 < len(entries) < count]:
        changes |= dict.fromkeys(short)
        said.append(f"The old file has too few values for {some_of(short)}, so they are not here.")
    return replace(obj, **changes), said


_BUTTON: dict[str, Callable] = {
    "tag": _tag,
    "on": lambda has: None if has["on.text"] == has["off.text"] else first_text(has["on.text"]),
    "action": lambda has: shown(has["action"]).strip("'"),
    "label": lambda has: _label(has) or None,
}
_UP_DOWN: dict[str, Callable] = {
    "tag": lambda has: has["write_tag"],
    "step": lambda has: has["add_amount"] or has["subtract_amount"],
    "limits": lambda has: _limits(has) if has["range.enabled"] else None,
}
_LAMP: dict[str, Callable] = {
    "tag": _tag,
    "on": lambda has: first_text(has["on.text"]),
    "off": lambda has: first_text(has["off.text"]),
}


def _of_a_number(has: Mapping[str, Any]) -> bool:
    """Return True if the buttons of a selector change the bits of one tag, and not a tag for each button."""
    return has["tag_option"] != TagOption.DISCRETE_TAGS


_RADIO: dict[str, Callable] = {
    "tag": lambda has: next(iter(has["tags"] or ()), None) if _of_a_number(has) else None,
    # C-more gives each button one bit of the number.
    "states": lambda has: (
        {2**n: first_text(text) for n, text in enumerate(has["off_texts"] or ())}
        if _of_a_number(has)
        else None
    ),
    "tags": lambda has: None if _of_a_number(has) else _button_tags(has),
}
_SELECTOR: dict[str, Callable] = {
    "tags": _choices,
    "off": lambda has: first_text(next(iter(has["texts"] or ()), None)),
}
_METER: dict[str, Callable] = {
    "tag": _tag,
    "limits": _limits,
    # A bar and a gauge of a C-more Micro have no digits.
    "digits": lambda has: has["display.total_digits"],
    "decimals": lambda has: has["display.fractional_digits"] or None,
}


def _numbered_texts(has: Mapping[str, Any]) -> dict[int, str]:
    """Return the text for each number of a text display. C-more ignores its field `used`."""
    rows = zip_longest(has["numbers"] or (), has["texts"] or ())
    return {number: first_text(text) for number, text in rows if number is not None}


def _lines(has: Mapping[str, Any]) -> dict[str, str]:
    """Return the name of each line of a trend by its tag. C-more shows no name for a line without one."""
    rows = zip_longest(has["tags"] or (), has["line_names"] or ())
    return {tag: first_text(name) for tag, name in rows if tag}


_ON_OFF_FILES: dict[str, Callable] = {
    "on": lambda has: has["files"][0],
    "off": lambda has: has["files"][1],
}


def _is_one_file(has: Mapping[str, Any]) -> bool:
    """Return whether one file is enough for a picture button. With a lamp, both pictures have to be in the call."""
    return has["files"][0] == has["files"][1] and has["lamp"] == has["tag"]


def _unless_one_file(find: Callable) -> Callable:
    return lambda has: None if _is_one_file(has) else find(has)


# The function for each type, its first argument, and the others by name. `_Writer.item` leaves out an argument
# that has its default.
CALLS: dict[str, tuple[str, Callable | None, dict[str, Callable]]] = {
    "PushButton": ("button", lambda has: first_text(has["off.text"]), _BUTTON),
    "IndicatorButton": (
        "button",
        lambda has: first_text(has["off.text"]),
        {"tag": _tag, "lamp": lambda has: has["lamp"], **_BUTTON},
    ),
    "IndicatorLight": ("lamp", _label, _LAMP),
    "GraphicIndicatorLight": (
        "lamp",
        _label,
        {"tag": _tag, "look": lambda has: shown(has["object_style"]).strip("'")},
    ),
    "IncDecValue": ("up_down", _label, _UP_DOWN),
    "RadioButton": ("selector", _label, _RADIO),
    "TriStateSwitch": ("selector", _label, _SELECTOR),
    "NumericEntry": ("numeric_entry", _label, {"tag": _tag}),
    "NumericDisplay": ("numeric_display", _label, {"tag": _tag}),
    "BarMeter": ("bar", _label, _METER),
    "AnalogMeter": ("gauge", _label, _METER),
    "ChangeScreen": ("screen_button", _content, {}),
    "LookupText": ("text_lookup", _label, {"tag": _tag}),
    "TextEntry": ("text_entry", _label, {"tag": _tag}),
    "DynamicText": ("text_display", _label, {"tag": _tag}),
    "Recipe": (
        "recipe_button",
        _content,
        {"values": _written, "values_from": _copied, "label": lambda has: _label(has) or None},
    ),
    **dict.fromkeys(
        ("StaticBitmap", "AnimationBitmap"), ("picture", lambda has: has["files"][0], {})
    ),
    "DynamicBitmap": ("picture", None, {"tag": _tag, **_ON_OFF_FILES}),
    "MultiStateBitmap": (
        "picture",
        None,
        {
            "tag": _tag,
            "states": lambda has: dict(zip(has["values"] or (), has["files"], strict=False)),
        },
    ),
    "BitmapButton": (
        "picture_button",
        lambda has: has["files"][0] if _is_one_file(has) else None,
        {
            "tag": _tag,
            "lamp": lambda has: None if has["lamp"] == has["tag"] else has["lamp"],
            **{name: _unless_one_file(find) for name, find in _ON_OFF_FILES.items()},
            "action": _BUTTON["action"],
            "label": _BUTTON["label"],
        },
    ),
    "StaticText": ("text", _content, {}),
    "Rectangle": ("box", None, {}),
    "Circle": ("circle", None, {}),
    "Line": ("line", None, {}),
    "Switch": (
        "switch",
        _label,
        {
            "tag": _tag,
            # A rocker has no texts, and `write_ea9` refuses a call that passes them.
            "on": lambda has: has["on.text"] and first_text(has["on.text"]),
            "off": lambda has: has["off.text"] and first_text(has["off.text"]),
        },
    ),
    "DigitalClock": ("clock", _label, {}),
    "AnalogClock": ("clock", _label, {"look": lambda has: "analog"}),
    "SetLanguage": (
        "language_button",
        _content,
        {
            "language": lambda has: (has["language_index"] or 0) + 1,
            "label": lambda has: _label(has) or None,
        },
    ),
    "AlarmMessage2": (
        "alarm_list",
        None,
        {"history": lambda has: has["view"] == AlarmView.HISTORICAL_ALARM_VIEW},
    ),
    "Slider": ("slider", _label, _METER),
    "QR": ("qr", lambda has: first_text(has["text"]), {"label": lambda has: _label(has) or None}),
    "CallRecipe": (
        "recipe_table_button",
        _content,
        {
            "sheet": lambda has: has["sheet"],
            "edit": lambda has: has["access"] == RecipeAccess.EDIT,
            "label": lambda has: _label(has) or None,
        },
    ),
    "ScreenSelector": ("screen_list", None, {"label": lambda has: _label(has) or None}),
    "MultiStateIndicator": ("text_display", _label, {"tag": _tag, "states": _numbered_texts}),
    "ActiveScreenSaver": (
        "system_button",
        _content,
        {"action": lambda has: "screen_off", "label": lambda has: _label(has) or None},
    ),
    "IncDecHour": (
        "system_button",
        _content,
        {
            "action": lambda has: "hour_down" if has["operation"] else "hour_up",
            "label": lambda has: _label(has) or None,
        },
    ),
    "AdjustContrast": ("brightness", _label, {}),
    "VolumeControl": ("volume", _label, {}),
    "LineTrendGraph": (
        "trend",
        lambda has: _label(has) or None,
        {"tags": _lines, "limits": _limits, "decimals": lambda has: has["decimals"] or None},
    ),
    "Thumbwheel": ("thumbwheel", _label, {"tag": _tag, "digits": lambda has: has["wheels"]}),
    "ValveIndicator": (
        "valve",
        _label,
        {"opened": lambda has: has["opened"], "closed": lambda has: has["closed"]},
    ),
}
_PARTS_OF_A_SCALE = ("display.shown", "divisions.shown", "divisions.tick_numbers")
_ROOM_OF_A_SCALE = (
    *_PARTS_OF_A_SCALE,
    *("object_style", "start_angle", "sweep", "bar_width", "input_type", "frame"),
    *("divisions.major", "divisions.font", "display.font", "label.font"),
)
"""The settings that decide how much room a scale needs. Another font or direction can need more than the panel has."""
_OTHER_WAYS = {
    "ShowPopupWindow": "To open a screen as a window, make that screen with Popup().",
}
"""What to do instead for a type that has no row in `CALLS`."""
# The argument of `Style` for a setting.
_STYLE = {
    **dict.fromkeys(("content.font", "on.font", "off.font", "value.font"), "font"),
    "label.font": "label_font",
    "frame": "frame",
}
_LAST = ("digits", "decimals", "limits", "suffix", "role", "visible", "name", "font")
"""The arguments that come after the others, in this order."""


@dataclass(eq=False)
class Item:
    """An object of the old screen, with the call that makes it."""

    obj: ScreenObject
    rect: Rect
    page: Page
    #: What the script says above the call.
    comments: list[str] = field(default_factory=list)
    #: The name of the function, or "" if pycmore cannot make the object.
    function: str = ""
    text: str | None = None
    arguments: dict[str, Any] = field(default_factory=dict)
    #: What the arguments do not decide, by the path of the setting.
    settings: dict[str, Any] = field(default_factory=dict)
    #: The font of a number, which has to fit in the object.
    font: Font | None = None
    #: The strong colors that the new object does not have, such as "red when on".
    colors: str = ""
    #: Why pycmore refuses the call, so that it is only a comment.
    refused: str = ""
    #: Why pycmore refuses each setting that the call leaves out, by its path.
    left_out: dict[str, str] = field(default_factory=dict)
    #: The value of each setting of the old object, from `meaning`.
    has: Mapping[str, Any] = field(default_factory=lambda: _Values())
    #: What the old object has and the object of the call does not, from `_Writer.lost`.
    lost: Mapping[str, Any] = field(default_factory=dict)
    #: The position on the old screen. The object with the highest one lies on top.
    layer: int = 0

    @property
    def made(self) -> bool:
        """Whether the script makes the object."""
        return bool(self.function) and not self.refused

    @property
    def is_plain(self) -> bool:
        """Whether every setting has its default value, except for the one text, the target, the name and the look.

        ``back=`` and ``next=`` of `Screen` set these. They would lose anything else, such as a password.
        """
        paths = {*self.arguments, *self.settings, *self.lost} - {"to", "name"}
        looks = all(path.rpartition(".")[2] in _THEMED for path in paths)
        return self.made and looks and not self.comments

    @property
    def names(self) -> dict[str, str]:
        """The name in the function of each setting, such as ``look`` for `object_style`, by its path."""
        settings = KINDS[self.function].settings().items()
        names = {prop.path: name for name, each in settings for prop in each.props}
        return {**names, "total_digits": "digits"}

    def named_in(self, problem: str, paths: Iterable[str]) -> list[str]:
        """Return the path of *paths* that *problem* names first, or both paths of a flag and its value."""
        names = {path: (path, self.names.get(path, path)) for path in paths}
        words = "|".join(re.escape(word) for each in names.values() for word in each)
        first = re.search(rf"(?<![\w.])(?:{words})(?!\.?\w)", _reason(problem))
        return [path for path, each in names.items() if first and first[0] in each]

    def code(self, options: Mapping[str, Any]) -> str:
        """Return the call with the *options* for its place, below its comments."""
        said = [comment(each) for each in self.comments]
        if self.refused:
            said.append(comment(f"Missing: {self.refused}"))
        if not self.function:
            return "\n".join(said)
        kind = KINDS[self.function]
        settings, names = kind.settings(), self.names
        given, style, rest = dict(self.arguments), {}, {}
        for path, value in self.settings.items():
            name = names.get(path, path)
            if name in settings and len(props := settings[name].props) == 2:
                # A flag and its value, such as those of `release_delay`, have one name.
                flag, last = (prop.path for prop in props)
                value = self.has[last] if self.has[flag] else None
            if name in kind.arguments:
                given[name] = value
            elif self._is_style(path, value):
                style[_STYLE[path]] = value
            else:
                rest[name if name in settings else path] = value
        if "font" in style:
            given["font"] = style.pop("font")
        order = sorted(given, key=lambda name: _LAST.index(name) + 1 if name in _LAST else 0)
        found = [] if self.text is None else [code(self.text)]
        found += named({name: given[name] for name in order})
        if style:
            found.append(f"style={call('Style', named(style))}")
        if rest:
            found.append(f"settings={code(rest)}")
        line = call(self.function, [*found, *named(options)])
        return "\n".join([*said, f"# {line}" if self.refused else line])

    def _is_style(self, path: str, value: Any) -> bool:
        """Return whether a `Style` can set *path* to *value*, because all settings that it changes have it."""
        name = _STYLE.get(path)
        same = [p for p, each in _STYLE.items() if each == name and p in self.has]
        fonts = self.page.fonts
        values = (self.settings.get(p, _shipped(self.has[p], fonts)) for p in same)
        return name is not None and all(each == value for each in values)


# The script


@dataclass(eq=False)
class Page:
    """A screen of the script, with the number, the title and the title bar that it gets."""

    old: Screen
    number: int
    title: str
    #: The fonts of the panel.
    fonts: PanelFonts
    #: The arguments for the title bar.
    options: dict[str, Any] = field(default_factory=lambda: {"title_bar": False})
    #: The old object for each one that the title bar makes, by the name of the new one. It is None for the color
    #: of the bar, if the old screen had only a text at its top.
    bar: Mapping[str, StyledObject | None] = field(default_factory=dict)
    #: The text at the top of the old screen, if it is the title.
    heading: ScreenObject | None = None
    #: The items that `Screen` makes from its title, ``back=`` and ``next=``, by the name of the new object.
    moved: Mapping[str, Item] = field(default_factory=dict)
    #: The old text without letters that gave the whole page its color.
    area: StyledObject | None = None
    #: What the script says at the top of the screen.
    said: list[str] = field(default_factory=list)
    #: The items in the order of their calls.
    items: list[Item] = field(default_factory=list)
    #: Returns the code of the objects.
    write: Callable[[], str] = str
    #: Whether each object has its old place.
    placed: bool = False
    #: The items of each `stack` with ``at=``. Their own places differed by at most `BY_HAND` pixels.
    stacked: list[list[Item]] = field(default_factory=list)
    #: Whether the screen keeps its old look.
    exact: bool = False
    #: Whether another screen shows this one in a window, which shows only the upper left part of it.
    in_window: bool = False
    #: The code of the theme of the screen, or "" if it has that of the panel.
    theme: str = ""
    #: The password groups that can open the screen.
    groups: PasswordGroups = NO_PASSWORD

    def code(self, body: str = "") -> str:
        more = [f"theme={self.theme}"] if self.theme else []
        if self.groups:
            more.append(self.groups.argument)
        head = call("Screen", [str(self.number), code(self.title), *named(self.options), *more])
        said = [comment(each) for each in dict.fromkeys(self.said)]
        return with_block(head, [*said, body])

    def made_by_screen(self) -> set[int]:
        """Return the `id` of each old object that `Screen` makes itself: the title bar and the color of the page."""
        return {id(obj) for obj in (*self.bar.values(), self.area)}

    def drawn(self) -> dict[int, StyledObject]:
        """Return the other old objects, by their places in the order of drawing."""
        bar = self.made_by_screen()
        return {n: obj for n, obj in enumerate(_styled(self.old)) if id(obj) not in bar}

    def overlaps_outside_stacks(self, *, micro: bool) -> bool:
        """Return whether old objects lie on each other that are not both in the same `stack` with ``at=``."""
        drawn = self.drawn()
        stack = {id(item.obj): n for n, group in enumerate(self.stacked) for item in group}
        for pair in pairs_of(drawn, micro=micro):
            one, other = (stack.get(id(drawn[number])) for number in pair[:2])
            if one is None or one != other:
                return True
        return False

    def takes_turns(self) -> bool:
        """Return whether no two objects in the stacks with ``at=`` can show at a time in one place.

        Two stacks can be in the same place.
        """
        objects = _objects([item for group in self.stacked for item in group])
        return all(
            one.visibility.never_with(other.visibility) or not one.rect.overlaps(other.rect)
            for one, other in combinations(objects, 2)
        )

    def objects(self, new: Screen) -> list[StyledObject]:
        """Return the objects of the screen *new* without the text that `Screen` adds to color the page."""
        found = _styled(new)
        return found[1:] if found and found[0].name == _PAGE_NAME else found

    def made(self, new: Screen) -> list[tuple[Item, StyledObject]]:
        """Return each item with the object on the screen *new* that its call made."""
        items = [item for item in self.items if item.made]
        found = sorted((o for o in self.objects(new) if o.name not in self.bar), key=_line)
        return list(zip(items, found, strict=True))


class _Writer:
    """Writes the code for the screens of *project*."""

    def __init__(
        self,
        project: ScreenProject,
        exact: Collection[int],
        script: Path,
        *,
        has_next: bool = False,
    ) -> None:
        from .. import screens  # It imports this module.

        self.given = project, exact, script
        #: Whether a page has ``next=``. Then Back stands beside the place of Next on every screen of the panel.
        self.has_next = has_next
        #: Whether `run` made a page with only ``back=`` before it knew of a page with ``next=``.
        self.back_at_edge = False
        #: The condition of each text display that had a trigger, by the ID of its object.
        self.triggers: dict[int, When] = {}
        #: What the script says of an object whose states changed, by the ID of the object.
        self.states: dict[int, list[str]] = {}
        project = self.without_unused_tags(self.with_one_state_each(self.without_triggers(project)))
        self.project = project
        #: The path of the script. Its pictures go beside it.
        self.path = script
        #: The old project and the one that the script writes, as `code` needs them.
        self.old_path = _beside(project.path, script)
        #: Whether every screen keeps its old look. The panel then has the theme of the old project.
        self.exact = all(screen.number in exact for screen in project.screens)
        #: The folder of the previews, and the end of the name of the project that the script writes. A script with the
        #: old look and one without it have different ones, so that you can compare the two.
        self.folder, self.word = ("preview", "new") if self.exact else ("preview tidy", "tidy")
        self.target = _TARGETS[project.panel.micro]
        self.fonts = self.target.program.fonts
        #: The path of each picture by its bytes, and what `picture` reads from it.
        self.files: dict[bytes, Path] = {}
        self.held: dict[str, PictureFile] = {}
        self.contents = ProjectContents(project.tags, None, project.panel.micro, project.panel)
        self.names = {name: getattr(screens, name) for name in screens.__all__}
        #: The top of the script lists these.
        self.roles: list[str] = []
        self.colors: list[str] = []
        self.protected: list[str] = []
        #: The messages of the script.
        self.messages: list[MicroMessage] | None = None
        #: The alarms of the script, which are those that `write_micro` accepts.
        self.alarms = [a for a in project.alarms if not [*problems_of(a, project.tags)]]
        self.standard = PLANT_LIGHT.with_fonts(small=project.panel.small)
        #: The theme with the look of the old project.
        self.old = self.standard
        old = [screen.number for screen in project.screens]
        new, self.numbered = old, _SAME_NUMBERS
        if self.target.renumbered:
            new, self.numbered = new_numbers(old)
        self.numbers = dict(zip(old, new, strict=True))
        windows = {
            obj.screen
            for screen in project.screens
            for obj in _styled(screen)
            if isinstance(obj, ShowPopupWindow)
        }
        self.pages = [
            Page(
                s,
                n,
                s.title or "",
                self.fonts,
                exact=s.number in exact,
                in_window=s.number in windows,
            )
            for s, n in zip(project.screens, new, strict=True)
        ]
        self.targets: dict[int, int | str] = {}
        for page in self.pages:
            if self.run((page, ""))[1]:
                page.said.append(f"The title of the old screen was {code(page.title)}.")
                page.title = f"Screen {page.number}"
        self.targets = self.targets_of_pages()
        self.meanings = {
            id(obj): self.meaning(obj)
            for screen in project.screens
            for obj in _styled(screen)
            if type(obj).__name__ in CALLS
        }
        for obj in (obj for screen in project.screens for obj in _styled(screen)):
            if id(obj) not in self.meanings or not obj.FROM_FILES:
                continue
            # The room for a picture depends on the frame and the label, and the file can leave out both.
            usual = self.target.program.defaults(obj).items()
            around = {p: v for p, v in usual if p.rpartition(".")[2] not in obj.FROM_FILES}
            if (found := with_fields(obj, around).picture_files()) is not None:
                self.meanings[id(obj)]["files"] = tuple(map(self.saved, found))
        # The usual size of a number and of a text.
        self.usual: dict[str, int] = {}
        for path in ("value.font", "content.font"):
            shown = (_shipped(has[path], self.fonts) for has in self.meanings.values() if has[path])
            if sizes := [font.size for font in shown]:
                self.usual[path] = median_low(sizes)
        if exact:
            self.old = self.old_theme()
        self.changed = {
            f.name: value
            for f in fields(Theme)
            if (value := getattr(self.old, f.name)) != getattr(self.standard, f.name)
        }
        #: The code of the old theme. Each screen runs with the theme that this code makes, as in the finished script.
        self.old_code = "PLANT_LIGHT"
        if self.changed:
            self.old_code = call("replace", ["PLANT_LIGHT", *named(self.changed)])
        self.old = eval(flat(self.old_code), {**self.names, "replace": replace})
        for page in self.pages:
            if page.exact:
                page.theme = self.theme_of(page)
        self.use_headings()
        self.targets = self.targets_of_pages()

    def targets_of_pages(self) -> dict[int, int | str]:
        """Return the ``to=`` for each screen, by its old number: its title, or its number if two have the title."""
        titles = Counter(page.title.casefold() for page in self.pages)
        return {
            page.old.number: page.number if titles[page.title.casefold()] > 1 else page.title
            for page in self.pages
        }

    def use_headings(self) -> None:
        """Give each screen the title that the operator read at its top, if no other screen has the same."""
        found = {}
        for page in self.pages:
            objects = [obj for obj in page.old.objects if obj is not _page_area(page.old)]
            has_bar = any((obj.name or "").startswith("ST_TitleBar") for obj in objects)
            if page.exact or page.in_window or has_bar:
                continue
            items = [Item(obj, _place(obj), page, has=self.shipped(obj)) for obj in objects]
            if heading := heading_of(items, self.project.panel.height):
                found[page.number] = (
                    heading.obj,
                    " ".join(heading.has["content.text"].split()),
                )
        names = {
            page.number: {
                page.title.casefold(),
                found.get(page.number, ("", page.title))[1].casefold(),
            }
            for page in self.pages
        }
        for page in self.pages:
            if page.number not in found:
                continue
            heading, title = found[page.number]
            if any(title.casefold() in each for n, each in names.items() if n != page.number):
                continue
            if self.run((replace(page, title=title, options={}), ""))[1]:
                continue  # Such as a text that is too long for a title.
            if title.casefold() != page.title.casefold():
                page.said.append(f"The title of the old screen was {code(page.title)}.")
            page.title, page.heading = title, heading

    def shipped(self, obj: ScreenObject) -> Mapping[str, Any]:
        """Return the `meaning` of *obj* with the fonts that the script can have."""
        has = self.meanings.get(id(obj), {})
        return _Values({path: _shipped(value, self.fonts) for path, value in has.items()})

    def saved(self, file: PictureFile) -> str:
        """Return the name that *file* gets beside the script.

        The number in the name is pycmore's. A name from the project could have characters that a file name cannot
        have, or name a file in another folder. If a file of the user has the name, the picture gets the next number.
        """
        data = png_of(file)
        if data not in self.files:
            taken = {*self.files.values()}
            names = (f"{self.path.stem}_picture_{n}.png" for n in itertools.count(1))
            paths = (self.path.with_name(name) for name in names)
            self.files[data] = path = next(
                path
                for path in paths
                if path not in taken and (not path.exists() or _holds(path, data))
            )
            self.held[str(path)] = decode_file(data)
        return Beside(self.files[data].name)

    def without_triggers(self, project: ScreenProject) -> ScreenProject:
        """Return *project* with a ``visible=`` for each trigger of a text display, if one can say the same."""

        def changed(obj: ScreenObject) -> ScreenObject:
            if not isinstance(obj, DynamicText) or obj.visibility.enabled:
                return obj
            tag = next((u.value for u in obj.unread if u.setting == "TRIGGERTAGID"), None)
            shown_while = obj.shown_while(project.tags.get(tag) if isinstance(tag, str) else None)
            if shown_while is None:
                return obj
            sign = COMPARISONS[shown_while.comparison]
            value: Any = shown_while.value
            new = replace(
                obj,
                visibility=Visibility(True, str(shown_while.tag), sign, value),
                extra=tuple(item for item in obj.extra if item.id not in obj.EXTRA_NAMES),
                unread=tuple(u for u in obj.unread if not _is_trigger(u.has)),
            )
            self.triggers[id(new)] = shown_while
            return new

        return _with_objects(project, changed)

    def with_one_state_each(self, project: ScreenProject) -> ScreenProject:
        """Return *project* with the states that C-more shows, because `states=` has each number one time."""

        def changed(obj: ScreenObject) -> ScreenObject:
            if not isinstance(obj, MultiStateBitmap | MultiStateIndicator):
                return obj
            new, said = _one_state_each(obj)
            self.states[id(new)] = said
            return new

        return _with_objects(project, changed)

    def without_unused_tags(self, project: ScreenProject) -> ScreenProject:
        """Return *project* without the tags and conditions of shapes, and the conditions of texts, that C-more ignores."""

        def changed(obj: ScreenObject) -> ScreenObject:
            if isinstance(obj, StaticText) and not obj.advanced and obj.visibility.enabled:
                new = replace(obj, visibility=Visibility())
                self.states[id(new)] = [
                    "The old text had a condition, but its option Advanced was off. C-more then always shows the text, "
                    "so the condition is not here."
                ]
                return new
            if not isinstance(obj, Rectangle | Circle | Line) or obj.advanced:
                return obj
            if obj.tag is None and not obj.visibility.enabled:
                return obj
            new = replace(obj, tag=None, off_color=None, visibility=Visibility())
            if isinstance(new, Line):
                new = replace(new, fill=None, on_color=None)  # It has its `line_color`.
            self.states[id(new)] = [
                "The old shape had a tag or a condition, but its option Advanced was off. C-more then uses neither, "
                "so they are not here."
            ]
            return new

        # EA1-PGM has no such option. There, a shape always uses its condition.
        return project if project.panel.micro else _with_objects(project, changed)

    def meaning(self, obj: StyledObject) -> dict[str, Any]:
        """Return `meaning` of *obj*, with the condition on a bit as `when` writes it."""
        shows = replace(obj.visibility, from_when=True)
        if isinstance(obj, Recipe):
            obj = _fixed_first(obj)
        # `extra` can have two values for a field, and then the field cannot get its default. `lost` names them.
        obj = with_bit_values(replace(obj, visibility=shows, extra=()), self.project.tags)
        return meaning(obj, micro=self.project.panel.micro)

    def old_theme(self) -> Theme:
        """Return a theme with the frame, the fonts and the colors that most objects of the project have."""
        # Two themes tell a color of the theme from a constant of an object, which is the same in both.
        (marked, marks), (other, other_marks) = self.marked_theme(0), self.marked_theme(1)
        votes: dict[tuple[str, str], Counter] = {}
        for screen in self.project.screens:
            if (page := self.page_color(screen)) is not None:
                votes.setdefault(("page", "back"), Counter())[page] += 1
            for obj in _styled(screen):
                has = self.meanings.get(id(obj))
                if has is None:
                    continue
                role = "title" if obj.name.startswith("ST_T") else obj.ROLES[0]
                look, second = obj.look(marked, role), obj.look(other, role)
                if has["label.shown"]:
                    look |= colored("label", marked.label, marked.label_font)
                    second |= colored("label", other.label, other.label_font)
                # Sorted, a color of off comes before that of on, and the first one wins a tie.
                for path, value in sorted(look.items()):
                    key = ("frame", "") if path == "frame" and second[path] != value else None
                    if path.endswith(("color", "font")):
                        key = marks.get(value)
                        if other_marks.get(second[path]) != key:
                            continue
                    if key and has[path] is not None:
                        votes.setdefault(key, Counter())[_shipped(has[path], self.fonts)] += 1
        found: dict[str, Any] = {}
        for (name, part), counts in votes.items():
            value = counts.most_common(1)[0][0]
            if part:
                base = found.get(name, getattr(self.standard, name)) or Colors(0, 0)
                value = replace(base, **{part: value})
            found[name] = value
        return replace(self.standard, **found)

    def marked_theme(self, number: int) -> tuple[Theme, dict[Any, tuple[str, str]]]:
        """Return a theme with a value of its own in each field, and the field and its part for each of these values.

        So the look of an object with this theme says which field it uses. The theme 0 and the theme 1 have no
        color and no font in common.
        """
        first, border = 60 * number, 126 + number
        changes: dict[str, Any] = {"border": border, "frame": ("simple", "raised")[number]}
        marks: dict[Any, tuple[str, str]] = {border: ("border", "")}
        for n, f in enumerate(fields(Theme)):
            value = getattr(self.standard, f.name)
            if isinstance(value, Colors) or f.name == "pressed":
                text, back = first + 2 * n, first + 2 * n + 1
                changes[f.name] = Colors(text, back)
                marks |= {text: (f.name, "text"), back: (f.name, "back")}
            elif isinstance(value, Font):
                changes[f.name] = font = Font("Arial", 100 + 50 * number + n)
                marks[font] = (f.name, "")
        return replace(self.standard, **changes), marks

    @property
    def old_name(self) -> str:
        """The name of `old` in the script."""
        return "theme" if self.exact else "old_theme"

    def theme_of(self, page: Page) -> str:
        """Return the code of the theme for the exact screen *page*, or "" if that of the panel is right."""
        old = self.old_name if self.changed else "PLANT_LIGHT"
        color, usual = self.page_color(page.old), self.old.page
        if color not in (None, usual.back):
            return call("replace", [old, *named({"page": Colors(usual.text, color)})])
        return old if self.changed and not self.exact else ""

    def page_color(self, screen: Screen) -> int | None:
        """Return the color of the whole page of *screen*, or None if it has none."""
        if (area := _page_area(screen)) is not None:
            return self.meaning(area)["content.back_color"]
        return background(screen.settings)

    def role(self, obj: StyledObject) -> str | None:
        """Return the role of an object, or None for the default of its function."""
        kind, has = type(obj).__name__, self.meanings[id(obj)]
        if kind in _BUTTONS and (role := start_or_stop(has)):
            return role
        if isinstance(obj, StaticText):
            if obj.transparent:
                return None
            look = has["content.text_color"], has["content.back_color"]
            role = next((r for r in STATES if look == astuple(self.standard.colors(r))), None)
            # Black on white is also the usual look of a label on a white page.
            return None if role == "light" else role
        color = hue(has[_LIT[kind]]) if kind in _LIT else None
        if color == "green" and _LIT[kind] == "on.back_color":
            return None  # The default.
        return _ROLES.get(color or "")

    def run(
        self, *pages: tuple[Page, str], files: Mapping[str, PictureFile] | None = None
    ) -> tuple[dict[int, Screen], list[str]]:
        """Run the panel with the code of the objects of some screens.

        Return the new screens by number, or the problems. `picture` reads *files* in place of `held`.
        """
        given = {page.number: page.code(body) for page, body in pages}
        whole = "\n".join(given.values())
        # A call that names another screen needs an empty one.
        blocks = [
            with_block(call("Screen", [str(p.number), code(p.title), "title_bar=False"]), [])
            for p in self.pages
            if p.number not in given and code(self.targets.get(p.old.number)) in whole
        ]
        if self.has_next and len(given) < len(self.pages):
            used = {str(x) for page in self.pages for x in (page.number, page.title)}
            free = next(str(n) for n in range(LAST_SCREEN, 0, -1) if str(n) not in used)
            blocks.append(with_block(call("Screen", [free, code(free), f"next={free}"]), []))
        elif not self.has_next:
            alone = ("back" in p.options and "next" not in p.options for p, _ in pages)
            self.back_at_edge = self.back_at_edge or any(alone)
        blocks += given.values()
        head = "Panel(size, look, tags=tags, exponents=size.exponents) as hmi"
        self.ran = flat(with_block(head, blocks))
        names: dict[str, Any] = {
            **self.names,
            "size": self.project.panel,
            "tags": self.project.tags,
            HERE: self.path.parent,
        }
        names |= {"look": self.old if self.exact else self.standard, "replace": replace}
        names[self.old_name] = self.old
        held = held_files.set(self.held if files is None else files)
        advice = gives_advice.set(False)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                exec(compile(self.ran, _FILE, "exec"), names)
        except (TypeError, ValueError) as error:
            # Only a LayoutError has several problems.
            return {}, [*getattr(error, "problems", [str(error)])]
        finally:
            held_files.reset(held)
            gives_advice.reset(advice)
        self.hmi = names["hmi"]
        return {screen.number: screen for screen in self.hmi.screens}, []

    # The objects

    def lost(self, old: StyledObject, new: StyledObject) -> dict[str, Any]:
        """Return each setting of *old* that *new* does not have, by its path or its name in the editor."""
        has, now = self.meaning(old), self.meaning(new.fitted(self.contents))
        if "screen" in has:
            has["screen"] = self.numbers.get(has["screen"])
        if has.get("screens"):
            has["screens"] = tuple(self.numbers.get(number) for number in has["screens"])
        if (
            isinstance(old, CallRecipe)
            and isinstance(new, CallRecipe)
            and old.recipes != new.recipes
        ):
            has["recipes"] = old.recipes
        if has.get("all_screens"):
            has.pop("screens", None)  # The list has every screen, and the call names each of them.
        if old.name != new.name and not _is_automatic(old):
            has["name"] = old.name
        # `picture` chooses between these two types. They look the same.
        one_picture = StaticBitmap | AnimationBitmap
        if type(new) is not type(old) and not (
            isinstance(old, one_picture) and isinstance(new, one_picture)
        ):
            # Such as a button with a lamp, but without the tag of the lamp.
            has["type"] = type(old).__name__
        found = {path: value for path, value in has.items() if now.get(path) != value}
        # An empty text and no text look the same.
        found = {p: v for p, v in found.items() if v is not None or now.get(p) != ""}
        paths = {prop.id: prop.path for prop in old.SETTINGS}
        twice: dict[str, Any] = {}
        for item in Counter(old.extra) - Counter(new.extra):
            value = item.value
            if isinstance(value, str) and "\t" in value:  # The text in nine languages.
                parts = tuple(value.split("\t"))
                value = parts if len({*parts}) > 1 else parts[0]
            name = paths.get(item.id) or old.setting_name(item.id) or f"{item.id:#06x}"
            if name not in _TURNED_OFF or value is False:
                twice[f"{name} (again)" if name in twice else name] = value
        # An entry with another value in the field no longer counts.
        for setting, value, _, held, no_effect in old.unread:
            if not no_effect and (setting not in paths.values() or get_field(old, setting) == held):
                found[setting] = value
        return found | twice

    def is_look(self, page: Page, path: str, value: Any) -> bool:
        """Return True if the theme decides the setting at *path* on *page*, and not the old project.

        *value* can be anything that the file has, such as the number of a font that the project lacks.
        """
        usual = self.usual.get(path)
        large = usual and isinstance(value, Font) and value.size >= LARGE * usual
        last = path.removesuffix(" (again)").rpartition(".")[2]
        return not page.exact and not large and last in _THEMED

    def item(self, obj: ScreenObject, page: Page) -> Item:
        """Return *obj* with its call, for the screen *page*."""
        rect, kind = _place(obj), _kind(obj)
        item = Item(obj, replace(rect, y=rect.y - TITLE_HEIGHT * bool(page.bar)), page)
        has = self.meanings.get(id(obj))
        if has is None or not isinstance(obj, StyledObject):
            what = f"{kind} {obj.name!r}, {rect.width} x {rect.height} at {rect.x}, {rect.y}"
            item.refused = f"pycmore has no call for {what}."
            if kind in _OTHER_WAYS:
                item.refused = f"{what}. {_OTHER_WAYS[kind]}{_uses(obj)}"
            micro = self.project.panel.micro
            if any(kind == each.name for each in TYPES.values()) if micro else kind in CALLS:
                # The type has a call, but the reader could not read this object.
                found = (o for o in self.project.losses if (o.kind, o.name) == (kind, obj.name))
                why = next((o.reason for o in found if o.screen == page.old.number), "")
                if isinstance(obj, RawObject):
                    why = NOT_VALID  # The loss names the function keys too, and so does `fill`.
                item.refused = f"{what}. {why}".strip()
            return item
        item.has = has
        item.comments += self.states.get(id(obj), [])
        if has["files"] == ():
            why = "pycmore cannot read its picture."
            if isinstance(obj, AnimationBitmap) and (obj.count or 1) > 1:
                why = "It shows several pictures in turn, and no call of pycmore does that."
            item.refused = f"{kind} {obj.name!r}. {why}"
            return item
        item.function, first, others = CALLS[kind]
        if kind == "IndicatorLight" and has["on.text"] != has["off.text"]:
            if all(has[f"on.{c}_color"] == has[f"off.{c}_color"] for c in ("text", "back")):
                item.function = "text_display"
        item.text = first(has) if first is not None else None
        given = {name: value(has) for name, value in others.items()}
        if item.function == "screen_button":
            given["to"] = self.targets.get(has["screen"])
            if where := next(filter(None, map(_other_target, obj.extra)), None):
                item.refused, given["to"] = where, None
            elif has["screen"] is None:
                item.refused = "pycmore cannot tell which screen it opens."
            elif given["to"] is None:
                where = f"It opens screen {has['screen']}, and the old project has no such screen."
                item.refused = where
        if isinstance(obj, ScreenSelector):
            given["to"] = [self.targets.get(number) for number in has["screens"] or ()]
            if has["all_screens"] is not False:
                given["to"] = list(self.targets.values())
            if None in given["to"]:
                item.refused = "It opens a screen that the old project does not have."
            if has["object_type"] == ScreenListType.POPUP:
                # Without these, a C-more Micro refuses the first trial of the call.
                item.settings = {path: has[path] for path in ("object_type", "content.text")}
        if isinstance(obj, LineTrendGraph) and self.project.panel.micro and len(obj.tags or ()) > 1:
            # There, the names of the lines are texts of their own. The old project has them, or it has none.
            item.settings = {"legend": False}
        if isinstance(obj, CallRecipe):
            if obj.recipes is None:
                item.refused = f"The old project has no recipes for the sheet {code(obj.sheet)}."
            else:
                tags = obj.recipes.tags
                rows = obj.recipes.recipes
                given["recipes"] = {n: dict(zip(tags, row, strict=False)) for n, row in rows}
        if isinstance(obj, Recipe) and (sources := _sources(obj)):
            item.refused = sources
        if any(_is_trigger(each) for each in obj.extra) and isinstance(obj, DynamicText):
            item.refused = _trigger(obj)
        if isinstance(obj, AnimationBitmap) and obj.moves:
            item.refused = (
                "A tag moves the old picture, turns it or changes its size, and no call of pycmore does that. "
                "This call shows the picture without the animation."
            )
        if item.function in ("numeric_entry", "numeric_display"):
            given |= self.number(has)
        elif item.function in ("gauge", "bar", "slider"):
            given["limits"] = _limits(has, self.factor(has))
        given["role"] = None if page.exact else self.role(obj)
        if has["visibility.enabled"]:
            given["visible"] = self.condition(has)
        if id(obj) in self.triggers:
            given["visible"] = self.triggers[id(obj)]
            item.comments.append(
                "In the old project, only the text disappeared when this condition was false. visible= hides "
                "the frame and the label too."
            )
        names = [i.arguments.get("name", "") for i in page.items]
        names = [name.casefold() for name in (*names, *page.bar)]
        if not _is_automatic(obj) and obj.name.casefold() not in names:
            given["name"] = obj.name
        defaults = inspect.signature(KINDS[item.function].function).parameters
        item.arguments = {
            name: value
            for name, value in given.items()
            if value is not None and (name not in defaults or value != defaults[name].default)
        }
        if not item.refused:
            self.settle(item)
        said = f"{item.function} {self.said_of(item)}"
        if role := item.arguments.get("role"):
            self.roles.append(f"{said}: {role}")
        if item.colors and not page.exact:
            self.colors.append(f"{said}: {item.colors}")
        return item

    def said_of(self, item: Item) -> str:
        """Return the text of *item*, or its name if it has none."""
        return code(" ".join((item.text or "").split()) or item.obj.name or "")

    def shown(self, item: Item, path: str, value: Any) -> Any:
        """Return *value*, which the file has for the field at *path*, as the operator sees it."""
        obj = item.obj
        if isinstance(obj, StyledObject) and path in obj.IN_TAG and isinstance(value, int | float):
            return value / self.factor(item.has)
        return value

    def factor(self, has: Mapping[str, Any]) -> int:
        """Return by what the limits in the file differ from those that the operator sees.

        The operator sees 50.5, and the file has 505.
        """
        places = has.get("fractional_digits") or has.get("display.fractional_digits") or 0
        tag = self.project.tags.get(has.get("tag") or "")
        whole = tag is not None and tag.data_type in WHOLE_NUMBERS
        return 10**places if whole and not has.get("scaling.enabled") else 1

    def number(self, has: Mapping[str, Any]) -> dict[str, Any]:
        """Return the decimals, the limits and the suffix of a number."""
        found: dict[str, Any] = {"suffix": has["suffix"]}
        found["decimals"] = has["fractional_digits"] or None
        if has["range.enabled"]:
            found["limits"] = _limits(has, self.factor(has))
        return found

    def condition(self, has: Mapping[str, Any]) -> Any:
        """Return the ``visible=`` for the condition of an object."""
        tag, value = has["visibility.tag"], has["visibility.value"]
        condition = Condition(has["visibility.condition"])
        known = self.project.tags.get(tag)
        bit = known is not None and known.data_type == TagDataType.DISCRETE
        if bit and condition == Condition.EQUAL and value == 1:
            return tag
        return When(tag, _SIGNS[condition], value)

    def trial(self, item: Item, more: Mapping[str, Any]) -> tuple[StyledObject | None, list[str]]:
        """Run the call of *item* with *more* settings, alone on its screen, where every font has room."""
        # A button that opens its own screen has other colors than one that opens another screen.
        own = item.page
        page = Page(own.old, own.number, own.title, self.fonts, exact=own.exact, theme=own.theme)
        size = (0, 0, self.project.panel.width, self.project.panel.height)
        if item.function == "line":
            size = (0, 0, 100, 1)
        tried = replace(item, settings={**item.settings, **more})
        options: dict[str, Any] = {"at": size}
        if isinstance(item.obj, DynamicText | TextEntry):
            options["longest_text"] = 1  # `fitted` finds out how many characters fit.
        # Nothing looks at the pictures of a trial, and to change the size of a large one takes seconds.
        files = dict.fromkeys(self.held, PictureFile(1, 1, bytes(3)))
        made, problems = self.run((page, tried.code(options)), files=files)
        return (page.objects(made[page.number])[0] if made else None), problems

    def settle(self, item: Item) -> None:
        """Compare what the call of *item* makes with the old object, and set what differs."""
        assert isinstance(item.obj, StyledObject)
        made, problems = self.trial(item, {})
        if made is None and item.arguments.keys() & {"name", "role"}:
            item.arguments = {k: v for k, v in item.arguments.items() if k not in ("name", "role")}
            made, problems = self.trial(item, {})
        perhaps = set(_FOLLOWS)
        if made is None and "display.shown" in item.has:
            made = self.scale(item)
            # `scale` adds all of these, also the ones that change nothing.
            perhaps.update(_ROOM_OF_A_SCALE)
        if made is None:
            item.refused = (
                f"pycmore refuses this call: {self.too_many_places(item) or _reason(problems[0])}"
            )
            return
        tried: set[str] = set()
        while True:
            now = self.meaning(made.fitted(self.contents))
            new = {
                path: self.shown(item, path, _shipped(value, self.fonts))
                for path, value in self.lost(item.obj, made).items()
                if path in item.has
                and path not in tried
                and not self.is_look(item.page, path, value)
                if _shipped(value, self.fonts) != now.get(path)
            }
            if not new:
                break
            tried |= new.keys()
            made = self.add(item, new) or made
        for path in sorted(perhaps & item.settings.keys()):
            rest = {p: v for p, v in item.settings.items() if p != path}
            other, _ = self.trial(replace(item, settings=rest), {})
            if other and self.lost(item.obj, other) == self.lost(item.obj, made):
                item.settings, made = rest, other
        if isinstance(value := getattr(made, "value", None), ValueStyle):
            item.font = value.font
        item.lost = self.lost(item.obj, made)
        item.colors = _lost_colors(item, self.meaning(made))

    def too_many_places(self, item: Item) -> str | None:
        """Return why *item* is refused if its number has more decimals than its tag has digits, or None.

        The error of pycmore advises fewer decimals. Here, the operator would then see another number than before.
        """
        places = item.arguments.get("decimals") or 0
        tag = self.project.tags.get(item.has.get("tag") or "")
        if not places or tag is None or tag.data_type not in WHOLE_NUMBERS:
            return None
        if places <= (most := TYPE_DIGITS[TagDataType(tag.data_type)]):
            return None
        return (
            f"its number has {places} decimals, and one of the type {tag.data_type} has at most "
            f"{most} digits. With one decimal less, the operator sees 10 times the number. "
            "Scale the number in the PLC, or make this object in C-more."
        )

    def scale(self, item: Item) -> StyledObject | None:
        """Return what the call of a slider, a bar or a gauge makes with more of the old settings, or None.

        *item* then has these settings. `settle` takes out the ones that change nothing.
        """
        hidden = {path: False for path in _PARTS_OF_A_SCALE if item.has.get(path) is False}
        room = {
            path: _shipped(value, self.fonts)
            for path in _ROOM_OF_A_SCALE
            if (value := item.has.get(path)) is not None
        }
        digits, arguments = "display.total_digits", item.arguments
        calls = [arguments]
        if "digits" in arguments:
            longer = {name: value for name, value in arguments.items() if name != "digits"}
            calls.append(longer)
            # The old object can have too little room for all digits of the type, but enough for those of the limits.
            # These must be more than it had, because the PLC can also send a number outside the limits.
            old, needed = item.has.get(digits), None
            if isinstance(item.obj, Scale):
                needed = item.obj.range_digits(self.contents)
            if old is not None and needed is not None and needed > old:
                if not any(self.has_room(item, longer, more) for more in (hidden, room)):
                    calls = [arguments, {**arguments, "digits": needed}, longer]
        for given in calls:
            item.arguments = given
            for more in (hidden, room):
                made, problems = self.trial(item, more)
                if made is not None:
                    item.settings |= more
                    return made
            if given is arguments:
                refused = problems[0]
                # With more digits, the object shows each number that the old one showed.
                item.left_out[digits] = _reason(refused)
        item.arguments = arguments
        item.left_out.pop(digits, None)
        return None

    def has_room(self, item: Item, arguments: dict[str, Any], more: Mapping[str, Any]) -> bool:
        """Return whether the call of *item* with these *arguments* and *more* settings fits in the old rectangle."""
        made, _ = self.trial(replace(item, arguments=arguments), more)
        assert isinstance(item.obj, StyledObject)
        old = item.obj.rect
        return made is not None and not made.size_problem(old, touch=0, project=self.contents)

    def add(self, item: Item, new: dict[str, Any]) -> StyledObject | None:
        """Give *item* the settings of *new* that pycmore accepts together, and say why it refuses the others.

        Return the object with the settings, or None if pycmore refuses all of them.
        """
        made, more, refused = None, new, dict[str, str]()
        while more:
            made, problems = self.trial(item, more)
            if made:
                item.settings |= more
                break
            # The other problems can be only consequences of the first one.
            first = problems[0]
            named = item.named_in(first, more) or [self.cause(item, more, first)]
            refused |= dict.fromkeys(named, first)
            more = {path: value for path, value in more.items() if path not in refused}
        for path, problem in refused.items():
            item.left_out.setdefault(path, _reason(problem))
        for path in refused if len(refused) > 1 else ():
            # pycmore can accept a setting without the others that it refused.
            made = self.add(item, {path: new[path]}) or made
        return made

    def cause(self, item: Item, new: Mapping[str, Any], problem: str) -> str:
        """Return the path of a setting of *new* that causes *problem*, which names none of them.

        pycmore reports *problem* for the settings up to this one, and does not report it without this one.
        """

        def reported(count: int) -> bool:
            return problem in self.trial(item, dict(islice(new.items(), count)))[1]

        return [*new][bisect_left(range(len(new)), True, lo=1, key=reported) - 1]

    # The screens

    def describe(self, page: Page) -> None:
        """Say what pycmore cannot write of the screen itself, and find its title bar."""
        screen, said = page.old, page.said
        if screen.note:
            said.append(f"The description of the old screen was {code(screen.note)}.")
        if number := int.from_bytes((screen.settings or b"")[2:4], "little"):
            said.append(
                f"Screen {number} was the background of the old screen. Its objects are not on this one."
            )
        page.groups = PasswordGroups.of(screen.settings)
        micro = self.project.panel.micro
        if unknown_settings(screen.settings, micro=micro):
            said.append(
                "The old screen had a setting that pycmore cannot read. It may be a password. The new one has none."
            )
            self.protected.append(
                f"screen {page.number} {code(page.title)}: maybe a password of the screen"
            )
        if not blank_head(screen.head, micro=micro):
            said.append(
                "The old screen had bytes that pycmore cannot read. They are not in the new one."
            )
        names = {(_kind(o), o.name) for o in screen.objects}
        for loss in self.project.losses:
            if loss.screen == screen.number and (loss.kind, loss.name) not in names:
                said.append(str(replace(loss, screen=None)))
        if any((o.name or "").startswith("ST_TitleBar") for o in screen.objects):
            self.find_title_bar(page)

    def find_title_bar(self, page: Page) -> None:
        """Let `Screen` make the title bar of *page*, if it makes the objects that the old screen has."""

        def seen(obj: StyledObject) -> tuple[Any, ...]:
            text = first_text(get_field(obj, "content.text")) if hasattr(obj, "content") else None
            return type(obj), obj.rect, text and text.strip()

        # An object further down can have the name of a part of the title bar.
        objects = [obj for obj in page.old.objects if obj is not page.area]
        old = [o for o in objects if isinstance(o, StyledObject) and o.rect.y < TITLE_HEIGHT]
        options: dict[str, Any] = {
            name.lower(): self.targets[link.screen]
            for name in ("Back", "Next")
            for link in old
            if link.name == f"SB_{name}" and isinstance(link, ChangeScreen)
            if link.screen in self.targets
        }
        made, _ = self.run((replace(page, options=options), ""))
        new = page.objects(made[page.number]) if made else []
        bar = {
            each.name: obj
            for each in new
            for obj in old
            if (obj.name, seen(obj)) == (each.name, seen(each))
        }
        # Everything else has to lie below the title bar.
        if made and len(bar) == len(new) == sum(_place(o).y < TITLE_HEIGHT for o in objects):
            page.options, page.bar = options, bar
        else:
            page.said.append(
                "The parts of the old title bar are single objects here, because Screen() makes another one."
            )

    def fitted(self, page: Page) -> tuple[Screen | None, list[str]]:
        """Run *page* and make each number and each text of a tag fit.

        Return the screen, or the problems that are left.
        """
        while True:
            made, problems = self.run((page, page.write()))
            if made:
                return made[page.number], []
            wide = {self.blamed(page, each) for each in problems if "for the number" in each}
            shrunk = {i: replace(i.font, size=i.font.size - 1) for i in wide if i and i.font}
            if any(font.size < 8 for font in shrunk.values()):
                return None, problems
            for item, font in shrunk.items():
                item.font = item.settings["value.font"] = font
            shortened = [each for each in problems if self.shorten(self.blamed(page, each), each)]
            if not shrunk and not shortened:
                return None, problems

    def shorten(self, item: Item | None, problem: str) -> bool:
        """Give *item* a smaller font or a ``longest_text=``, if *problem* says that the text of its tag does not fit."""
        found = re.search(r"(?:About (\d+)|No) characters fit in", problem)
        if not found or item is None or not isinstance(item.obj, DynamicText | TextEntry):
            return False
        fitting, before = int(found[1] or 0), self.characters(item.obj)
        if fitting < before and item.font:
            old = item.obj.value.font
            # An object without room for one character needs any font that fits.
            least = min(_READABLE, old.size if old else _READABLE) if fitting else 0
            sizes = range(least, item.font.size)
            if smaller := next((f for f in self.target.text_fonts if f.size in sizes), None):
                item.font = item.settings["value.font"] = smaller
                return True
        if fitting:
            item.arguments = {**item.arguments, "longest_text": min(fitting, before)}
        return fitting > 0

    def may_be_ea9(self) -> bool:
        """Return whether the script has the size of a CM5, and the old project can be for an EA9 panel."""
        panel = self.project.panel
        same = [size for size in self.target.panels.values() if size == panel]
        return not panel.ea9 and (not same or any(size.ea9 for size in same))

    def characters(self, obj: DynamicText | TextEntry) -> int:
        """Return about how many characters of its tag the old object *obj* could show."""
        tag = self.project.tags.get(obj.tag or "")
        # `as_read` finds the number. The height of the label depends on its font, which the file can leave out.
        defaults = self.target.program.defaults(obj)
        whole = with_fields(replace(obj, longest_text=None, extra=()), defaults)
        read, _ = whole.as_read(self.contents)
        return read.longest_text or (tag.data_count if tag else 0)

    def blamed(self, page: Page, problem: str) -> Item | None:
        """Return the item of *page*, the last screen that ran, whose line *problem* names first."""
        lines = self.ran.split("\n")
        start = max(n for n, line in enumerate(lines) if line.startswith("    with Screen("))
        no_calls = ("#", "with ", "spacer(", "pass")
        calls = [
            n
            for n, line in enumerate(lines)
            if n > start and not line.lstrip().startswith(no_calls)
        ]
        found = re.search(rf"{_FILE}:(\d+)", problem)
        made = [item for item in page.items if item.made]
        return dict(zip(calls, made, strict=True)).get(int(found[1]) - 1) if found else None

    def place(self, page: Page) -> None:
        """Give each object of *page* its old place, and leave out those that pycmore refuses there."""
        page.placed = True
        page.items.sort(key=lambda item: item.layer)
        page.write = lambda: "\n".join(map(_at, page.items))
        while problems := self.fitted(page)[1]:
            made = [item for item in page.items if item.made]
            blamed = self.blamed(page, problems[0]) or made[-1]
            blamed.refused = f"pycmore refuses this call: {_reason(problems[0])}"
        self.stack(page)

    def stack(self, page: Page) -> None:
        """Write the objects of *page* in one place as a `stack` with the place that most of them have.

        *page* has the code of `place`. The objects keep their own places if pycmore refuses the stack, or if it
        `_hides_a_press`.
        """
        stacks: list[tuple[Rect, list[Item]]] = []
        for group in one_place([item for item in page.items if item.made]):
            rect = Counter(item.rect for item in group).most_common(1)[0][0]
            stacks.append((rect, group))
            items, write, before = page.items, page.write, [_copy(item) for item in page.items]
            self.write_stacks(page, stacks)
            new, _ = self.fitted(page)
            if new is None or _hides_a_press(new):
                stacks.pop()
                page.items, page.write = items, write
                _restore(items, before)
        page.stacked = [group for _, group in stacks]

    def write_stacks(self, page: Page, stacks: Sequence[tuple[Rect, list[Item]]]) -> None:
        """Give *page* the code with *stacks*. Each has its place and its objects, with the lowest one first."""
        groups = {id(group[0]): (rect, group) for rect, group in stacks}
        others = {id(item) for _, group in stacks for item in group[1:]}
        parts = [
            groups.get(id(item), item)
            for item in sorted(page.items, key=lambda item: item.layer)
            if id(item) not in others
        ]

        def code_of(part: Item | tuple[Rect, list[Item]]) -> str:
            if isinstance(part, Item):
                return _at(part)
            rect, group = part
            place = named({"at": (rect.x, rect.y, rect.width, rect.height)})
            # The first object of a stack lies on top.
            return with_block(call("stack", place), [item.code({}) for item in reversed(group)])

        page.items = [
            item
            for part in parts
            for item in ([part] if isinstance(part, Item) else reversed(part[1]))
        ]
        page.write = lambda: "\n".join(map(code_of, parts))

    def tidy(self, page: Page) -> bool:
        """Give *page* a title bar, if it fits, and rows and columns. Return False if rows and columns do not work."""
        best: tuple[tuple[int, ...], Page] | None = None
        for tried, room, wide, count in self.bars(page):
            cost = self.arrange(tried, room, wide, count)
            # Without a title bar the objects have more room. So the bar is there only if it does no harm.
            if cost is not None and (best is None or cost < best[0]):
                best = cost, tried
        # If the old objects were all on the panel, the new ones are too.
        size = self.project.panel
        places = [_place(obj) for obj in page.old.objects]
        fitted = all(rect.right <= size.width and rect.bottom <= size.height for rect in places)
        if best is None or (fitted and best[0][0]):
            return False
        for name in ("options", "bar", "moved", "items", "write"):
            setattr(page, name, getattr(best[1], name))
        return True

    def bars(self, page: Page) -> Iterator[tuple[Page, Rect, bool, int]]:
        """Yield a copy of *page* for each way to make its title bar, the best way first.

        Each comes with the room for its items on the old screen. The number at the end says how many of these are in
        the bar. They are the first items of the copy, and they have their old widths if the value before it is True.
        """
        panel = self.project.panel
        whole = Rect(0, 0, panel.width, panel.height - TITLE_HEIGHT * bool(page.bar))
        plain = replace(page, items=[_copy(item) for item in page.items]), whole, False, 0
        heading = next((item for item in page.items if item.obj is page.heading), None)
        if heading is None:
            yield plain
            return
        found, others = links(page.items, heading)
        gone = [heading, *found.values(), *others]
        if not (rest := [item for item in page.items if item not in gone]):
            yield plain
            return
        # The heading and its row are gone. So is a row that had only a Back button.
        row = cut(page.items, 1)[0]
        top = min(max(item.rect.bottom for item in row), min(item.rect.y for item in rest))
        low = max(item.rect.bottom for item in rest)
        lower = [item.rect.y for item in gone if item.rect.y >= low - SLACK]
        room = replace(whole, height=min([panel.height, *lower]) - top)
        options = {name: self.targets[item.has["screen"]] for name, item in found.items()}
        for wide in (False, True) if others else (False,):
            made, _ = self.run((replace(page, options=options), _bar_code(others, wide)))
            if not made:
                continue
            # The items of the bar are in the lines below that of the screen.
            objects = page.objects(made[page.number])
            first = min(filter(None, map(_line, objects)))
            moved = {"ST_Title": heading}
            moved |= {f"SB_{name.title()}": item for name, item in found.items()}
            names = [obj.name for obj in objects if _line(obj) <= first]
            bar = {name: moved[name].obj if name in moved else None for name in names}
            items = [_copy(i) for i in others]
            items += [replace(_copy(i), rect=replace(i.rect, y=i.rect.y - top)) for i in rest]
            tried = replace(page, options=options, bar=bar, moved=moved, items=items)
            yield tried, room, wide, len(others)
        yield plain

    def arrange(self, page: Page, room: Rect, wide: bool, count: int) -> tuple[int, ...] | None:
        """Give the objects of *page* rows and columns, or return None if that does not work.

        `bars` describes the arguments. Return how bad the result is: the pixels outside the screen, the objects with
        a smaller font or fewer characters, and the warnings.
        """
        size = self.project.panel
        bar_items, rest = page.items[:count], page.items[count:]
        behind = [item for item in rest if _lies_behind(item, rest)]
        node = arranged([item for item in rest if item not in behind])
        if node is None:
            return None
        # A screen places its objects as a column does.
        if not isinstance(node, Block) or node.kind != "column":
            node = Block("column", [node], node.rect)
        # An old project can come from a smaller panel. Then all objects are in the left part of the screen.
        places = [_place(obj) for obj in page.old.objects if obj is not page.area]
        edge = max(rect.right for rect in places) + max(0, min(rect.x for rect in places))
        edge = edge if size.width / 2 <= edge < size.width else size.width
        node = column = in_rows(node, replace(room, width=edge))

        def write() -> str:
            # `check` adds comments to the items later, also to those in the bar.
            in_bar = _bar_code(bar_items, wide)
            lines = [*map(_at, behind), *body_code(column, room, edge)]
            return "\n".join([in_bar, *lines] if in_bar else lines)

        page.write = write
        page.items = [*bar_items, *behind, *leaves(node)]
        before = [_copy(item) for item in page.items]

        def tried() -> tuple[int, ...] | None:
            _restore(page.items, before)
            old = {id(item): item.rect for item in page.items}
            new, _ = self.fitted(page)
            if new is not None and behind:
                _fit_frames(behind, old, page.made(new), TITLE_HEIGHT * bool(page.bar))
                new, _ = self.fitted(page)
            if new is None or _hides_a_press(new):
                return None
            made = page.made(new)
            drawn = {id(obj): n for n, obj in enumerate(new.objects)}
            # The items below a new title bar have moved up in `old`, and those in the bar have not.
            places = [(_place(item.obj), item, obj.rect, drawn[id(obj)]) for item, obj in made]
            if not _overlaps_hold(places):
                return None
            rects = [obj.rect for _, obj in made]
            outside = sum(max(0, rect.right - size.width) for rect in rects)
            outside += sum(max(0, rect.bottom - size.height) for rect in rects)
            changed = sum(
                (item.font, item.arguments) != (first.font, first.arguments)
                for item, first in zip(page.items, before, strict=True)
            )
            return outside, changed, len(self.hmi._warnings)

        best = tried()
        # The rows can need the free space below them, and a long text the width that it had.
        for block in (column, *rows_of(column)):
            code_before = page.write()
            block.keeps_sizes = True
            if (best is not None and not any(best)) or page.write() == code_before:
                block.keeps_sizes = False
                continue
            now = tried()
            if now is not None and (best is None or now < best):
                best = now
            else:
                block.keeps_sizes = False
        return tried()

    def fill(self, page: Page) -> None:
        """Add the objects of the old screen to *page*."""
        if not self.project.panel.micro:
            page.area = _page_area(page.old)
        self.describe(page)
        bar = page.made_by_screen()
        for layer, obj in enumerate(page.old.objects):
            said, name = page.said, f"the old {obj.name!r}"
            if id(obj) not in bar:
                page.items.append(self.item(obj, page))
                page.items[-1].layer = layer
                said, name = page.items[-1].comments, "this object"
            # The script names each key here, whether it makes the object or not.
            has = obj if isinstance(obj, StyledObject) else obj.record
            if self.project.panel.micro and (
                keys := function_keys(has, screen=page.old.number, name=name)
            ):
                said.append(keys)
        if not page.items:
            page.said.append("The old screen has no objects.")
        elif page.exact:
            self.place(page)
        elif page.in_window:
            page.said.append(
                "Another screen shows this one in a window. So each object has its old place."
            )
            self.place(page)
        elif not self.tidy(page):
            page.said.append(
                "Rows and columns do not work for this screen, so each object has its old place."
            )
            self.place(page)

    def check(self) -> None:
        """Compare the objects that the script makes with the old ones, and add a comment for what differs."""
        screens, problems = self.run(*((page, page.write()) for page in self.pages))
        assert screens, problems  # `fill` ran each screen.
        for page in self.pages:
            new, color = screens[page.number], self.page_color(page.old)
            if page.exact and color not in (None, self.page_color(new)):
                page.said.append(f"The page had the color {color}.")
            pairs: list[tuple[ScreenObject, StyledObject, Item | None]] = [
                *((item.obj, obj, item) for item, obj in page.made(new)),
                *((old, o, None) for o in _styled(new) if (old := page.bar.get(o.name))),
            ]
            if page.area is not None and (area := _page_area(new)) is not None:
                pairs.append((page.area, area, None))
            told: dict[str, list[str]] = {}
            for old, obj, item in pairs:
                assert isinstance(old, StyledObject)
                found = self.lost(old, obj)
                if old is page.area:
                    # Its text is empty, so nobody sees these.
                    unseen = ("text", "text_color", "font", "alignment", "text_blink")
                    found = {
                        p: v for p, v in found.items() if p.removeprefix("content.") not in unseen
                    }
                keys = {f"{key:#06x}" for key in FUNCTION_KEYS}  # `fill` names them.
                found = {p: v for p, v in found.items() if p.removesuffix(" (again)") not in keys}
                if item is None and page.heading:
                    found.pop("content.text", None)  # The title, or an arrow in place of Back.
                if item and found.pop("all_screens", False):
                    item.comments.append(
                        "The old list showed every screen, also one that you add later."
                    )
                if page.placed and old.rect != obj.rect:
                    if not any(item in group for group in page.stacked) or not by_hand(
                        old.rect, obj.rect
                    ):
                        found["rect"] = old.rect
                before_bar = None if item else page.moved.get(obj.name)
                odd = {**each.left_out} if (each := item or before_bar) else {}
                still = blinks(old) if self.project.panel.micro else {}
                found = {p: v for p, v in found.items() if p not in still}
                # No field holds these, so the theme does not decide them.
                odd |= {each.setting: each.reason for each in old.unread if not each.no_effect}
                there = {p: v for p, v in found.items() if p in odd or not self.is_look(page, p, v)}
                # The number or the name of such a setting says nothing to the reader.
                for path in [p for p in there if p.startswith("0x") or p in _TURNED_OFF]:
                    del there[path]
                    who = f"{item.function} {self.said_of(item)}" if item else None
                    names = told.setdefault(_TURNED_OFF.get(path, ""), [])
                    if (who := who or _BAR_PARTS.get(obj.name, "the page")) not in names:
                        names.append(who)
                if "target.tag" in there or "target.value" in there:
                    there = {p: v for p, v in there.items() if p not in _FOLLOWS}
                if there:
                    said = [_difference(there)]
                    # Without this, a password of Back looks like one of the screen.
                    unclear = page.heading or any(map(protection_of, there))
                    if item is None and unclear and obj.name in _BAR_PARTS:
                        said.insert(0, f"This is about {_BAR_PARTS[obj.name]}.")
                    reasons = _without_consequences(
                        {path: why for path, why in odd.items() if path in there}
                    )
                    for n, (path, why) in enumerate(reasons.items()):
                        # If the reason is that an earlier setting of these is missing, it does not help.
                        states = (
                            f"{p} is {how}"
                            for p in islice(reasons, n)
                            for how in ("None", "not on")
                        )
                        if not any(state in why for state in states):
                            said.append(f"About {path}: {why}")
                    (item.comments if item else page.said).append(" ".join(said))
                if self.project.panel.micro and (idle := " ".join(_unused(old, still))):
                    if item:
                        item.comments.append(idle)
                    else:
                        about = _BAR_PARTS.get(obj.name, "the page")
                        page.said.append(f"This is about {about}. {idle}")
                if before_bar:
                    about = f"This is about {_BAR_PARTS[obj.name]}."
                    page.said += [f"{about} {each}" for each in before_bar.comments]
                if item and isinstance(old, DynamicText | TextEntry):
                    before, after = self.characters(old), getattr(obj, "longest_text", None)
                    if after and after < before:
                        item.comments.append(
                            f"The old object had room for about {before} characters. This one has "
                            f"room for about {after}."
                        )
                if item and (
                    sees := lost_digits(old, obj, self.contents, unknown=self.may_be_ea9())
                ):
                    item.comments.append(sees)
                has = protections(old)
                gone = [
                    f"{p} was {flat(code(v))}" for p, v in there.items() if protection_of(p) in has
                ]
                if gone:
                    where = f"screen {page.number} {code(page.title)}"
                    what = _BAR_PARTS.get(obj.name, "the page")
                    if item:
                        what = f"{item.function} {self.said_of(item)}"
                    self.protected.append(f"{where}, {what}: {', '.join(gone)}")
            for item in page.items:
                if not item.made and (on := protecting(item.obj)):
                    where = f"screen {page.number} {code(page.title)}"
                    what = f"{item.function or _kind(item.obj)} {self.said_of(item)}"
                    had = ", ".join(f"{name} was True" for name in on)
                    if isinstance(item.obj, RawObject):
                        # The reader knows the editor's name of no setting.
                        had = f"it had {word_list(sorted(protections(item.obj)))}"
                    self.protected.append(
                        f"{where}, {what}, which this script does not make: {had}"
                    )
            page.said += [_told(what, names) for what, names in told.items()]

    def tag_code(self, rest: str) -> TagCode:
        """Return the code for the tags that the script needs. *rest* is the other code of the script."""
        project = self.project
        assert project.path is not None  # `made_script` checked it.
        objects = [obj for screen in project.screens for obj in screen.objects]
        used = {*_count_uses(project.screens), *alarm_tags(project.alarms)}
        used |= {
            u.value
            for obj in objects
            for u in getattr(obj, "unread", ())
            if isinstance(u.value, str)
        }
        # A call that is a comment has its tags too, because the user can change the call.
        used |= {name for name in project.tags if f'"{name}"' in rest or f"'{name}'" in rest}
        source = f"{self.target.program.reader}({code(self.old_path)}).tags"
        taken = {
            *self.names,
            "replace",
            "Device",
            "Path",
            HERE,
            "hmi",
            "messages",
            "alarms",
            "font",
        }
        return tag_code(project.tags, used, source, taken | {self.old_name})

    def write_problems(self, made: TagCode) -> list[str]:
        """Do what the last line of the script does, in a temporary folder. Return why the writer refuses it.

        *made* has the tags of the script.
        """
        if sys.platform != "win32":
            return []  # The writer needs Windows.
        old = self.project.path
        assert old is not None  # `made_script` checked it.
        names: dict[str, Any] = {"Device": Device, "Tag": Tag, "replace": replace}
        names[HERE] = self.path.parent
        names[self.target.program.reader] = lambda path: self.project
        exec(compile(flat(made.text), _FILE, "exec"), names)
        tags, workspace = names["tags"], old if old.is_file() else None
        with TemporaryDirectory(prefix="pycmore-") as folder, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                path = Path(folder) / f"new{self.target.program.form.suffix}"
                if self.project.panel.micro:
                    write_micro(
                        path,
                        self.hmi,
                        tags,
                        messages=self.messages,
                        alarms=self.alarms,
                        workspace=workspace,
                    )
                else:
                    write_ea9(path, self.hmi, tags, workspace=workspace)
            except (ValueError, RuntimeError) as error:
                return str(error).split("\n")
        return []

    def script(self) -> Script:
        """Return the whole script."""
        for page in self.pages:
            self.fill(page)
            self.has_next = self.has_next or "next" in page.options
        if self.has_next and self.back_at_edge:
            return _Writer(*self.given, has_next=True).script()
        project = self.project
        self.check()
        items = [item for page in self.pages for item in page.items]
        shown = any(item.made and item.function == "text_lookup" for item in items)
        if project.panel.micro:
            if shown:
                good = (m for m in project.messages.values() if not [*message_problems([m])])
                self.messages = [*good]
            shown = shown and bool(project.messages)
            texts, options = _micro_code(project, messages=shown)
        else:
            texts, options = [], []
        write = self.write_code(options)
        main = []
        if self.changed:
            main += ["# The look that most objects of the old project have"]
            main += [f"{self.old_name} = {self.old_code}", ""]
        size, note = panel_code(project, self.target.panels)
        main += [f"# {line}" for line in wrap(note, WIDTH - 2)]
        given = [size, *(["theme"] if self.changed and self.exact else []), "tags=tags"]
        if not project.panel.exponents:
            given.append("exponents=False")
        head = call("Panel", given)
        pages = "\n\n".join(page.code(page.write()) for page in self.pages)
        main += [with_block(f"{head} as hmi", [pages])]
        main += ["", *texts, f"hmi.save_preview({code(Beside(self.folder))})", "", write, ""]
        rest = "\n".join(main)
        tags = self.tag_code(flat(rest))
        here = f"# The pictures and the new project go into the folder of this script.\n{HERE} = Path(__file__).parent"
        body = "\n".join(map(broken, f"{here}\n\n{tags.text}\n\n{rest}".split("\n")))
        used = {node.id for node in ast.walk(ast.parse(body)) if isinstance(node, ast.Name)}
        names = sorted(self.names.keys() & used, key=lambda name: (not name.isupper(), name))
        listed = indent("\n".join(wrap(", ".join(names) + ",", WIDTH - 4)), "    ")
        imports = f"from pycmore.screens import (\n{listed}\n)"
        if records := ", ".join(sorted({"Device", "Tag"} & used)):
            imports = f"from pycmore import {records}\n{imports}"
        standard = "from dataclasses import replace\n" * ("replace" in used)
        imports = f"{standard}from pathlib import Path\n\n{imports}"
        lost = sum(not item.made for item in items)
        problems = tuple(self.write_problems(tags))
        text = f'"""{self.head(lost, problems, tags.others)}"""\n\n{imports}\n\n{body}'
        # A call that is only a comment has its picture too, because the user can change the call.
        pictures = {path: data for data, path in self.files.items()}
        return Script(text, lost, problems, pictures)

    def write_code(self, options: Sequence[str]) -> str:
        """Return what writes the new project, with *options* between the panel and ``workspace=``."""
        program = self.target.program
        said = (
            "workspace= names the project that you import the screens into. For a project of C-more 9.03, run "
            "pycmore pull and pass the folder that it wrote."
        )
        if self.project.panel.micro:
            said = (
                "workspace= names the project that you import the screens into. For another one, pass its .mgp file "
                "or the folder that pycmore pull wrote. If you change this script for a CM5, use write_ea9 and pass "
                "the folder of pycmore pull for the CM5 project."
            )
        if self.protected:
            said += (
                " Only with the old project file does a run name the protections that the new screens lack. So keep the "
                "list at the top of this script until you have replaced them."
            )
        old = self.project.path
        assert old is not None  # `made_script` checked it.
        new = Beside(f"{old.stem} {self.word}{program.form.suffix}")
        made = call(
            program.writer, [code(new), "hmi", *options, f"workspace={code(self.old_path)}"]
        )
        return f"{comment(said)}\n{made}"

    def setting(self, loss: Loss) -> object:
        """Return the value of a setting of the Panel Manager as the top of the script shows it.

        For the start screen, it is the number that the screen has in this script.
        """
        if isinstance(loss.value, bool):
            return "on" if loss.value else "off"
        if loss.setting != START_SCREEN:
            return loss.value
        assert isinstance(loss.value, int)
        new = self.numbers.get(loss.value)
        if new is None:
            return f"{loss.value} (this script has no such screen)"
        return new if new == loss.value else f"{new} ({loss.value} in the old project)"

    def head(self, lost: int, problems: Sequence[str], others: int) -> str:
        """Return the docstring of the script, with what it lacks and what pycmore guessed.

        *others* is the number of tags that are only in the old project.
        """
        assert self.project.path is not None  # `made_script` checked it.
        writer, micro = self.target.program.writer, self.project.panel.micro
        lines = [filled(f"The screens of {self.project.path.name}.")]

        def say(text: str, points: Iterable[str] = ()) -> None:
            listed = [filled(each, "- ") for each in dict.fromkeys(points)]
            lines.extend(["", filled(text), *([""] if listed else []), *listed])

        if problems:
            more = [f"{len(problems) - MOST} more. Run the script to see all."]
            say(
                f"{writer} refuses this project, so the last line of the script ends with an error. The "
                f"pictures in the folder {self.folder} work. The reasons:",
                [*problems[:MOST], *(more if len(problems) > MOST else [])],
            )
            if any(each.startswith("Tag ") for each in problems):
                say(
                    "Correct such a tag, or take it out of tags and give the objects that use it another one."
                )
        if others:
            tag = f'{self.target.program.reader}({code(self.old_path)}).tags["NAME"],'
            more = "1 more tag" if others == 1 else f"{others} more tags"
            say(
                f"The old project has {more}, which no object here uses. An import of the screens changes no tag "
                f"there. To use one here, import {self.target.program.reader} from pycmore.screens. Then add this line "
                "to the list `tags`, and write the name of the tag in place of NAME:"
            )
            lines.extend(["", f"    {tag}"])
        say(self.numbered)
        exact = [f"screen {page.number} {code(page.title)}" for page in self.pages if page.exact]
        if exact and not self.exact:
            say(
                "These screens look as they were, because --exact names them. Each object has its old place, size, "
                "colors, font and frame:",
                exact,
            )
        if not self.exact:
            theme = (
                "The colors, the fonts, the frames, the alignments and the places of the labels are those of "
                "the standard theme of pycmore. For the old ones, pass --exact to pycmore write-script."
            )
            if any(page.items and not page.placed for page in self.pages if not page.exact):
                theme = (
                    "The places and the sizes of the objects differ from the old ones, because rows and "
                    f"columns place them. {theme}"
                )
            say(f"The other screens have another look. {theme}" if exact else theme)
            if any(page.heading and page.bar for page in self.pages):
                buttons = any(name.startswith("SB_") for page in self.pages for name in page.bar)
                say(
                    "The text at the top of an old screen is the title of the screen here."
                    + " Its button Back or Next is in the title bar." * buttons
                )
        shared = [
            f"screen {page.number} {code(page.title)}"
            for page in self.pages
            if page.overlaps_outside_stacks(micro=self.project.panel.micro)
        ]
        if shared:
            apart = (
                " Where only their edges overlapped, rows and columns can put them side by side."
            )
            say(
                "On these screens of the old project, objects lie on each other. The one on top is on top here too."
                + apart * (not self.exact),
                shared,
            )
        if any(page.stacked for page in self.pages):
            what = "Objects that lie in one place"
            each = " Each has a condition of its own, and more than one of them can show at a time."
            if all(page.takes_turns() for page in self.pages):
                what, each = "Objects that take turns in one place", ""
            say(
                f"{what} are in a stack() with one at=.{each} Their old places and sizes differed by at most {BY_HAND} "
                "pixels."
            )
        if lost:
            say(f'Objects that this script cannot make: {lost}. Search for "Missing:".')
        if self.protected:
            say(
                "The old project had these. The new screens do not have them, so anyone at the panel can use the "
                "screens and the objects:",
                # Two buttons of a screen can have the same text.
                [
                    f"{each}, {times} times" if times > 1 else each
                    for each, times in Counter(self.protected).items()
                ],
            )
        if any("password" in each.casefold() for each in self.protected):
            say(self.target.passwords)
        if any(page.groups for page in self.pages):
            say(
                "password= names the groups that can open a screen, as in the old project. The passwords are not in this "
                "script, because they belong to a project. Check them in the project that you import the screens into."
            )
        if windows := [page for page in self.pages if page.in_window and page.groups]:
            say(
                f"The old project opened these screens as windows. {NO_WINDOW_PASSWORD} So pass password= to each "
                f"Screen that opens such a window. {NOT_FROM_START} The windows:",
                [
                    f"screen {page.number} {code(page.title)}: {page.groups.argument}"
                    for page in windows
                ],
            )
        texts = self.project.messages
        if self.messages is not None and (refused := len(texts) - len(self.messages)):
            say(
                f"Messages that write_micro refuses: {refused}. A comment at the messages of the script names "
                "each one."
            )
        elif micro and texts and self.messages is None:
            say(
                f"The number of messages in the old project is {len(texts)}. No object of this script shows "
                "one, so the script does not have them."
            )
        if refused := len(self.project.alarms) - len(self.alarms):
            say(
                f"Alarms that write_micro refuses: {refused}. A comment at the alarms of the script names each one."
            )
        # A value that a blank project has as "" is no loss. The script has the losses of a message and of an
        # alarm. An alarm without its tag is only here.
        file = [
            str(loss)
            for loss in self.project.losses
            if loss.screen is None and not (loss.setting and loss.value is None)
            if loss.kind != "Message" or loss.name is None
            if loss.kind != "Alarm" or loss.setting == "TagID"
            if loss.kind != "Panel Manager"
        ]
        settings = [
            f"{loss.setting}: {self.setting(loss)}"
            for loss in self.project.losses
            if loss.kind == "Panel Manager"
        ]
        old_fonts = {
            value.name
            for page in self.pages
            for obj in _styled(page.old)
            if obj is not page.area
            for value in self.meanings.get(id(obj), {}).values()
            if isinstance(value, Font) and _shipped(value, self.fonts).name != value.name
        }
        for text, points in (
            (
                "The old project has these settings in the Panel Manager, and a new project has others. Check them in "
                "the project that you import the screens into. Open Home > Panel Manager in C-more 9.03, or Setup > "
                "Panel Manager in the other programs:",
                settings,
            ),
            ("These parts of the project are only in the old file:", file),
            (
                "pycmore cannot write these fonts. The texts have Arial or the font of the theme instead:",
                sorted(old_fonts),
            ),
            (
                "pycmore guessed these roles from the texts, the tags, the colors and the places:",
                self.roles,
            ),
            ("These objects had a color that the theme leaves out:", self.colors),
        ):
            if points:
                say(text, points)
        return "\n".join([*lines, ""]).replace("\\", "\\\\").replace('"""', "'''")


def panel_code(project: ScreenProject, panels: Mapping[str, PanelSize]) -> tuple[str, str]:
    """Return the code for the panel of *project*, and a comment if other panels have the same size.

    *panels* has the code for each panel that has a name. If the file says which panel it is for, there is no comment.
    """
    names = [name for name, size in panels.items() if size == project.panel]
    own = [name for model, name in EA9_MODELS.values() if model == project.model]
    for name in names:
        if name.removesuffix(".portrait") in own:
            return name, ""
    if not names:
        return code(project.panel), ""
    first, *others = names
    if not others:
        return first, ""
    same = "has" if len(others) == 1 else "have"
    note = f"The old file does not say which panel it is for. {word_list(others)} {same} the same size."
    if not panels[first].ea9 and any(panels[name].ea9 for name in others):
        note += " For an EA9 panel, pass that one, because pycmore then warns about what an EA9 panel shows differently."
    return first, note


_SAME_NUMBERS = (
    "Each screen has its old number. If that number is taken in the project that you import the screens into, C-more "
    "gives the screen another one. C-more 9.03 then also changes the buttons to that screen, but the EA9 editor does "
    "not. If you import the screens into the old EA9 project, delete the old screens first."
)


def new_numbers(old: Sequence[int]) -> tuple[list[int], str]:
    """Return a new number for each screen of *old*, and what the top of the script says about them.

    Both screens can be in one project.
    """
    free = [n for n in range(1, LAST_SCREEN + 1) if n not in old]
    higher = [n + SCRIPT_ADDS for n in old]
    if {*higher} <= {*free}:
        return higher, f"Each screen number is {SCRIPT_ADDS} higher than in the old project."
    if len(free) < len(old):
        raise ValueError(
            f"The project has {len(old)} screens, and only {len(free)} numbers are free. So the old and the new "
            "screens do not fit in one project. Delete some screens in a copy of the project."
        )
    new = free[: len(old)]
    changed = ", ".join(f"{a} is {b}" for a, b in zip(old, new, strict=True))
    return new, f"These screens have another number than in the old project: {changed}."


def _holds(path: Path, data: bytes) -> bool:
    """Return whether the file at *path* has the bytes *data*."""
    try:
        return path.read_bytes() == data
    except OSError:
        return False


def _at(item: Item) -> str:
    """Return the code of *item* with its old place."""
    rect = item.rect
    return item.code({"at": (rect.x, rect.y, rect.width, rect.height)})


def _bar_code(items: Iterable[Item], wide: bool) -> str:
    """Return the block ``title_bar()`` with *items*, or "" if there are none. With *wide*, they keep their widths."""
    calls = [item.code({"width": item.rect.width} if wide else {}) for item in items]
    return with_block("title_bar()", calls) if calls else ""


def _copy(item: Item) -> Item:
    return replace(item, settings={**item.settings})


def _restore(items: Iterable[Item], before: Iterable[Item]) -> None:
    """Undo what `_Writer.fitted` and `_fit_frames` changed in each of *items*. *before* has the copies from before."""
    for item, first in zip(items, before, strict=True):
        item.rect, item.font, item.arguments = first.rect, first.font, first.arguments
        item.settings = {**first.settings}


def _uses(obj: ScreenObject) -> str:
    """Return the sentences that name the tags of *obj* and the screen that it opens."""
    if not isinstance(obj, StyledObject):
        return ""
    names = [*dict.fromkeys(name for _, name, _ in obj.used_tags())]
    found = (
        f" Its tag{'s are' if len(names) > 1 else ' is'} {', '.join(map(code, names))}."
        if names
        else ""
    )
    screen = getattr(obj, "screen", None)
    return found if screen is None else f"{found} It opens screen {screen}."


def _page_area(screen: Screen) -> StaticText | None:
    """Return the lowest object of *screen* if it only gives the page a color, as that of `Screen` does."""
    first, panel = next(iter(screen.objects), None), screen.panel
    if panel is None or panel.micro or not isinstance(first, StaticText):
        return None
    # The page of a popup window is smaller than the panel.
    whole = first.rect == Rect(0, 0, panel.width, panel.height) or first.name == _PAGE_NAME
    plain = first.frame in (None, Frame.NONE, Frame.DEFAULT) and not first.visibility.enabled
    texts = first.content.text or ""
    blank = not "".join([texts] if isinstance(texts, str) else texts).strip()
    return first if whole and plain and blank else None


def _styled(screen: Screen) -> list[StyledObject]:
    return [obj for obj in screen.objects if isinstance(obj, StyledObject)]


def _with_objects(
    project: ScreenProject, change: Callable[[ScreenObject], ScreenObject]
) -> ScreenProject:
    """Return *project* with the result of *change* for each object."""
    screens = (
        replace(screen, objects=tuple(map(change, screen.objects))) for screen in project.screens
    )
    return replace(project, screens=tuple(screens))


def _objects(items: Iterable[Item]) -> list[StyledObject]:
    """Return the old objects of *items*, with the lowest one first."""
    found = [item.obj for item in sorted(items, key=lambda item: item.layer) if item.made]
    return [obj for obj in found if isinstance(obj, StyledObject)]


def _hides_a_press(screen: Screen) -> bool:
    """Return whether a `stack` of *screen* can hide that a press works another object than the operator expects.

    `Panel` warns about each two objects with places of their own that an operator can press in the same spot. In a
    `stack`, it says nothing about most of them, and it has one warning for the whole stack and another object. On a
    C-more Micro, it names the objects of a stack too.
    """
    assert screen.panel is not None  # `Panel` sets it.
    # Only the lowest object of a stack has a number in `above`.
    return not screen.panel.micro and any(
        (one.in_stack or one.above or other.in_stack or other.above)
        and press_both(one, other, micro=False)
        and not one.visibility.never_with(other.visibility)
        for one, other in combinations(_styled(screen), 2)
    )


def _line(obj: StyledObject) -> int:
    """Return the line of the script that made *obj*, or 0."""
    found = re.search(rf"{_FILE}:(\d+)", obj.added_by or "")
    return int(found[1]) if found else 0


def _told(what: str, names: Sequence[str]) -> str:
    """Return the comment of a screen for the objects *names*, which *what* describes in the old project.

    If *what* is "", they have a setting that pycmore does not know.
    """
    listed = word_list(names)
    if what:
        return f"In the old project, {listed} {what}."
    it = "it" if len(names) == 1 else "them"
    return f"pycmore does not know a setting of {listed}. Compare {it} with the old screen."


def _without_consequences(reasons: Mapping[str, str]) -> dict[str, str]:
    """Return *reasons* with one reason if pycmore refuses a whole target line, or else as they are.

    Without its tag or its number, pycmore refuses each other setting of the line too, and those reasons do not help.
    """
    line = [path for path in reasons if path.startswith("target.")]
    if not {"target.enabled", "target.tag", "target.value"}.intersection(line):
        return {**reasons}
    main = next((path for path in ("target.tag", "target.value") if path in line), line[0])
    return {path: why for path, why in reasons.items() if path == main or path not in line}


def _difference(found: Mapping[str, Any]) -> str:
    """Return the comment for the settings of an old object that the new one does not have."""
    had = [f"{path} was {flat(code(value))}" for path, value in found.items() if value is not None]
    lacked = [f"no {path}" for path, value in found.items() if value is None]
    said = [f"Different in the old project: {', '.join(had)}."] if had else []
    if lacked:
        said.append(f"The old file has {' and '.join(lacked)}.")
    return " ".join(said)


_NO_EFFECT = (NOT_USED, "It has no effect", "A part of it has no effect", "There is no picture.")
"""How the reason of an `Unread` starts if C-more Micro does not use the setting."""


def _unused(old: StyledObject, still: Mapping[str, Any]) -> list[str]:
    """Return the sentences about the settings of *old* that had no effect on the C-more Micro.

    `read_micro` took them out of the object, so nothing in the script has them. What EA1-PGM itself gives a new object
    is left out here. *still* has the settings of *old* for a blink, which the object keeps.
    """
    not_used: dict[str, list[str]] = {}
    if still:
        not_used[""] = [f"{path} was {flat(code(value))}" for path, value in still.items()]
    said = []
    for path, value, reason, held, _ in old.unread:
        if isinstance(value, tuple) and value and isinstance(value[0], str):
            value = _text(old, value)
        if (isinstance(value, str) and value in old.placeholders()) or value == held:
            continue
        if path in _TURNED_OFF and value is not False:
            continue
        if not reason.startswith(_NO_EFFECT):
            continue
        had = f"{path} was {flat(code(value))}"
        if reason.startswith(NOT_USED):
            not_used.setdefault(reason.removeprefix(NOT_USED), []).append(had)
        else:
            said.append(f"In the old project, {had}. {reason}")
    if not_used:
        had = [each for group in not_used.values() for each in group]
        what = "this setting, so it is" if len(had) == 1 else "these settings, so they are"
        more = "".join(not_used)
        said.insert(0, f"C-more Micro did not use {what} missing here: {', '.join(had)}.{more}")
    return said


def _lost_colors(item: Item, now: Mapping[str, Any]) -> str:
    """Return the strong colors of the old object that the new one, with the settings *now*, does not have."""
    states = {"on": " when on", "off": "" if item.function == "button" else " when off"}
    found: dict[str, list[str]] = {}
    for path, value in item.has.items():
        group, _, last = path.rpartition(".")
        text = f"{group}.text"
        if not last.endswith("_color") or not (color := hue(value)) or color == hue(now.get(path)):
            continue
        if color in _ROLES and path == _LIT.get(_kind(item.obj)):
            continue  # The object has the role for it.
        # A color that the file does not have is the default of the editor, so nobody chose it.
        if get_field(item.obj, path) is None or (last == "text_color" and item.has.get(text) == ""):
            continue
        part = " label" * (group == "label") + " text" * (last == "text_color")
        found.setdefault(f"{color}{part}", []).append(states.get(group, ""))
    named_ = ", ".join(f"{what}{each[0] if len(each) == 1 else ''}" for what, each in found.items())
    changes = any(
        item.has[f"on.{last}"] != item.has[f"off.{last}"]
        and now.get(f"on.{last}") == now.get(f"off.{last}")
        for last in ("back_color", "text_color")
    )
    return named_ or "another color when on" * changes


def _sources(obj: Recipe) -> str:
    """Return why no call can make *obj*, if its fields do not say which values it writes, or ""."""
    if any(item.value for item in obj.extra if item.id in obj.EXTRA_NAMES):
        return "It writes the values of a recipe sheet, and pycmore cannot write such a button."
    odd = {each.setting for each in obj.unread if not each.no_effect}
    if odd & {"sources", "source_tags"}:
        return "pycmore cannot read which values come from other tags."
    return ""


def _is_trigger(item: object) -> bool:
    """Return whether *item* is a setting of the trigger of a text display."""
    return isinstance(item, Property) and item.id in DynamicText.EXTRA_NAMES


def _trigger(obj: DynamicText) -> str:
    """Return why no call can make *obj*, whose text shows only while its trigger is true."""
    if obj.visibility.enabled:
        return (
            "The text shows only while a trigger is true, and the object has a condition too. pycmore can write "
            "only one of the two. Let your PLC write one bit for both, and use that bit in visible=."
        )
    return (
        "The text shows only while a trigger is true, and pycmore cannot tell which condition that is. With "
        "this call, the text always shows. To hide it, add a visible=."
    )


def _reason(problem: str) -> str:
    """Return *problem* without the place in the script."""
    return re.sub(rf"^.*?{_FILE}:\d+:? | at {_FILE}:\d+", "", problem)


def _kind(obj: ScreenObject) -> str:
    if isinstance(obj, StyledObject):
        return type(obj).__name__
    return obj.record.type_name.removeprefix("Tx")


def _place(obj: ScreenObject) -> Rect:
    """Return the rectangle of *obj*."""
    if isinstance(obj, StyledObject):
        return obj.rect
    left, up, right, down = obj.record.rect
    return Rect(left, up, max(right - left, 1), max(down - up, 1))


def _lies_behind(item: Item, items: Sequence[Item]) -> bool:
    """Return True if *item* is a shape, or an object without a call, around the middle of a smaller one."""
    if item.function not in ("", "box", "circle"):
        return False
    own = item.rect
    return any(
        has_middle(own, other.rect)
        and other.rect.width * other.rect.height < own.width * own.height
        and (item.layer < other.layer or not item.function)
        for other in items
        if other is not item
    )


def _fit_frames(
    behind: Sequence[Item],
    old: Mapping[int, Rect],
    made: Sequence[tuple[Item, StyledObject]],
    top: int,
) -> None:
    """Put each box of *behind* around the new places of the objects that were inside it.

    *old* has the old rectangle of each item by its `id`, and *top* is the height of the title bar.
    """
    new = {id(item): obj.rect for item, obj in made}
    boxes = {id(item) for item in behind if item.function == "box" and item.made}
    # A box can have another box inside it.
    for box in sorted(boxes, key=lambda each: old[each].width * old[each].height):
        inside = [new[n] for n in new if n != box and has_middle(old[box], old[n])]
        if inside:
            x, y = min(rect.x for rect in inside), min(rect.y for rect in inside)
            right, bottom = max(rect.right for rect in inside), max(rect.bottom for rect in inside)
            # Two boxes beside each other then touch, and do not overlap.
            edge = SMALL_GAP // 2
            new[box] = Rect(x - edge, y - edge, right - x + 2 * edge, bottom - y + 2 * edge)
    for item, _ in made:
        if id(item) in boxes:
            item.rect = replace(new[id(item)], y=new[id(item)].y - top)


def _overlaps_hold(places: Sequence[tuple[Rect, Item, Rect, int]]) -> bool:
    """Return True if the same objects overlap at the new places, with the same one on top.

    Each shape also has the same objects inside it. *places* has the old rectangle, the item, the new rectangle and the
    new position in the order of drawing of each object.
    """

    def around(outer: Rect, inner: Rect) -> tuple[bool, bool, bool]:
        """Return whether *outer* has all of *inner*, its middle, and any part of it."""
        across = min(outer.right, inner.right) - max(outer.x, inner.x)
        along = min(outer.bottom, inner.bottom) - max(outer.y, inner.y)
        whole = (across, along) == (inner.width, inner.height)
        return whole, has_middle(outer, inner), min(across, along) > 0

    for old, item, new, drawn in places:
        for old_other, other, new_other, drawn_other in places:
            if other is item:
                continue
            if new.overlaps(new_other) and (item.layer < other.layer) != (drawn < drawn_other):
                return False
            if item.function not in ("box", "circle"):
                shape = other.function in ("box", "circle")
                if not shape and new.overlaps(new_other) == lie_apart(old, old_other):
                    return False
                continue
            whole, middle, some = around(old, old_other)
            now = around(new, new_other)
            if middle != now[1] or whole > now[0] or some < now[2]:
                return False
            # A shape on top of a part of an object can hide it. One below only decorates.
            covers = item.layer > other.layer and not lie_apart(old, old_other)
            if covers and not now[2]:
                return False
    return True


def _shipped(value: Any, fonts: PanelFonts) -> Any:
    """Return Arial in place of a font that the script cannot have, and any other *value* as it is.

    These are the fonts that the panel of *fonts* does not have, and those that a `Font` refuses, such as Classic.
    Arial gets the size of the old font, or the largest one that a `Font` can have. Classic has no size in points,
    because the file stores a number from 0 to 9 for it. Its texts get 12 points, the standard size of pycmore.
    """
    if not isinstance(value, Font):
        return value
    size = 12 if value.name == "Classic" else min(value.size, LAST_SIZE)
    with suppress(ValueError):
        font = Font(value.name, size, value.bold, value.italic)
        if not fonts.missing(font):
            return font
    return Font("Arial", size, value.bold, value.italic)


# The names that EA1-PGM gives an object, without the number. pycmore's own start with the prefix of a kind.
_EDITOR_NAMES = {
    *(name.casefold() for name in (*CALLS, *(function for function, *_ in CALLS.values()))),
    *("screenchangepushbutton", "tristateswitch", "3-stateswitch", "text", "indicatorlight"),
}
_BAR_PARTS = {
    "ST_TitleBar": "the title bar",
    "ST_Title": "the title",
    "SB_Back": "the button Back",
    "SB_Next": "the button Next",
}
"""What the script calls each object of a title bar."""


def _is_automatic(obj: StyledObject) -> bool:
    """Return True if a program made the name of *obj*: C-more, such as Pushbutton1, or pycmore, such as PB_Start."""
    stem = obj.name.rstrip("0123456789")
    if stem.replace(" ", "").casefold() in _EDITOR_NAMES or stem in _BAR_PARTS:
        return True
    prefix, _, words = obj.name.partition("_")
    if prefix not in {kind.prefix for kind in KINDS.values()} | {"GR"}:
        return False
    # The words of pycmore are those of a tag or a text of the object. Another object can have the same ones.
    texts = [getattr(obj, group) for group in ("content", "off", "label") if hasattr(obj, group)]
    known = [name for _, name, _ in obj.used_tags()] + [
        first_text(getattr(each, "text", "")) for each in texts
    ]
    made = {name_words(each).casefold() for each in ("", *known)}
    own = {words.casefold(), re.sub(r"_?\d+$", "", words).casefold()}
    long = NAME_LENGTH - len("PB_") - len("_999")
    return any(
        each in own or (len(each) > long and words.casefold().startswith(each[:long]))
        for each in made
    )


def _beside(path: Path | None, script: Path) -> str:
    """Return *path* as *script* names it: from the folder of the script if the file is in there, or whole."""
    assert path is not None  # `made_script` checked it.
    whole = Path(os.path.abspath(path))
    folder = Path(os.path.abspath(script)).parent
    if whole.is_relative_to(folder):
        return Beside(whole.relative_to(folder).as_posix())
    return whole.as_posix()


def _message_code(message: MicroMessage, losses: Iterable[Loss], font: Font | None) -> str:
    """Return the item of *message* in the list, or a comment if `write_micro` refuses it.

    The script has *font* in the variable `font`.
    """
    if problems := [*message_problems([message])]:
        said = " ".join(problems)
        return comment(f"{code(message.text)} is not here, because write_micro refuses it. {said}")
    found = {str(loss.setting): loss.value for loss in losses if loss.name == str(message.number)}
    usual = MicroMessage(message.number, message.text)
    named_ = {f.name: getattr(message, f.name) for f in fields(message)[2:]}
    others = {name: each for name, each in named_.items() if each != getattr(usual, name)}
    options = named(others)
    if font and message.font == font:
        options = ["font=font" if each.startswith("font=") else each for each in options]
    said = f"{comment(_difference(found))}\n" if found else ""
    return f"{said}{call('MicroMessage', [str(message.number), code(message.text), *options])},"


def _alarm_code(alarm: MicroAlarm, project: ScreenProject, losses: Iterable[Loss]) -> str:
    """Return the item of *alarm* in the list, or a comment if `write_micro` refuses it.

    *losses* are those of the settings of *alarm*.
    """
    options = {f.name: getattr(alarm, f.name) for f in fields(alarm)[2:] if f.repr}
    options = {name: each for name, each in options.items() if each not in (None, False)}
    made = call("MicroAlarm", [code(alarm.text), code(alarm.condition), *named(options)])
    said = [
        comment(f"In the old project, {loss.setting} was {flat(code(loss.value))}. {loss.reason}")
        for loss in losses
    ]
    if problems := [*problems_of(alarm, project.tags)]:
        why = " ".join(f"{each[0].upper()}{each[1:]}" for each in problems)
        refused = f"{flat(made)} is not here, because write_micro refuses it. {why}"
        return "\n".join([comment(refused), *said])
    return "\n".join([*said, f"{made},"])


def _alarms_code(project: ScreenProject) -> list[str]:
    """Return the code for the alarms of *project*, the most important one first."""
    lost = [
        loss
        for loss in project.losses
        if loss.kind == "Alarm" and loss.setting not in (None, "TagID")
    ]
    items = [
        _alarm_code(alarm, project, [loss for loss in lost if loss.name == str(number)])
        for number, alarm in enumerate(project.alarms, 1)
    ]
    return [
        comment(
            "The old project has these alarms, and the first one is the most important. An import of the screens "
            "leaves the alarms of this script behind, and the old project keeps its own. To change one there, "
            "use pycmore push --alarms or Setup > Alarm Control Setup."
        ),
        f"alarms = [\n{indent(chr(10).join(items), '    ')}\n]",
        "",
    ]


def _micro_code(project: ScreenProject, *, messages: bool) -> tuple[list[str], list[str]]:
    """Return the code for the messages and the alarms, and the arguments of `write_micro` for them.

    There is no code for the messages unless *messages* is True.
    """
    options: list[str] = []
    texts: list[str] = []
    if messages:
        losses = [loss for loss in project.losses if loss.kind == "Message"]
        good = [m for m in project.messages.values() if not [*message_problems([m])]]
        shared = {m.font for m in good}
        # One name for the font of all messages, if it is not the default.
        font = good[0].font if len(shared) == 1 and len(good) > 1 else None
        if font == MicroMessage(1, "").font:
            font = None
        items = [_message_code(m, losses, font) for _, m in sorted(project.messages.items())]
        texts = [
            comment(
                "The old project has these messages. Do not tick Message Database when you import the screens "
                "into it. Otherwise C-more Micro adds each message again, with another number. If you change or "
                "add one, run pycmore add-screens and pycmore push before the import. The guide of pycmore has the "
                'steps, in "Messages of an old Micro project".'
            ),
            *([f"font = {code(font)}"] if font else []),
            f"messages = [\n{indent(chr(10).join(items), '    ')}\n]",
            "",
        ]
        options.append("messages=messages")
    if project.alarms:
        texts += _alarms_code(project)
        options.append("alarms=alarms")
    return texts, options


def _exact_screens(project: ScreenProject, exact: bool | Iterable[int | str]) -> set[int]:
    """Return the old numbers of the screens that *exact* names.

    Raises:
        ValueError: *exact* names a screen that *project* does not have, or a title that two screens have.
    """
    numbers = [screen.number for screen in project.screens]
    if isinstance(exact, bool):
        return set(numbers) if exact else set()
    if isinstance(exact, str) or not isinstance(exact, Iterable):
        raise ValueError(
            f"exact is {shown(exact)}. Pass True, or a list such as [{code('Main')}, 5]."
        )
    titles = [(screen.title or "").replace("\r\n", "\n") for screen in project.screens]
    found: set[int] = set()
    problems = []
    for name in exact:
        if isinstance(name, bool) or not isinstance(name, int | str):
            problems.append(f"exact has {shown(name)}. Pass the title or the number of a screen.")
            continue
        number = (
            int(name) if not isinstance(name, str) or re.fullmatch("[0-9]{1,9}", name) else None
        )
        if number in numbers:
            found.add(number)
            continue
        same = [n for n, title in zip(numbers, titles, strict=True) if title == name]
        if len(same) == 1:
            found.add(same[0])
        elif same:
            listed = ", ".join(map(str, same))
            problems.append(f"The screens {listed} have the title {code(name)}. Pass the number.")
        else:
            close = nearest(name, titles) if isinstance(name, str) else []
            guess = f" Did you mean {code(close[0])}?" if close else ""
            problems.append(f"The old project has no screen {code(name)}.{guess}")
    if problems:
        known = ", ".join(f"{n} {code(t)}" for n, t in sorted(zip(numbers, titles, strict=True)))
        raise ValueError(" ".join([*problems, f"Its screens are: {known}."]))
    return found


def made_script(
    project: ScreenProject,
    *,
    exact: bool | Iterable[int | str] = False,
    target: str | Path = "screens.py",
) -> Script:
    """Return the script that `write_script` writes to *target*, its pictures, and what is wrong with it."""
    if project.path is None:
        raise ValueError("The project has no path. Pass what read_micro or read_ea9 returned.")
    if not project.screens:
        raise ValueError("The project has no screens, so there is no script to write.")
    if project.panel.micro and project.panel not in _TARGETS[True].panels.values():
        size = f"{project.panel.width} x {project.panel.height}"
        raise ValueError(f"The project is for a panel of {size}. pycmore writes no such panel.")
    one_project(project.screens, project.tags.values(), project.alarms)
    check_settings(project.screens)
    return _Writer(project, _exact_screens(project, exact), Path(target)).script()


def write_script(
    path: str | Path, project: ScreenProject, *, exact: bool | Iterable[int | str] = False
) -> None:
    """Write a Python script to *path* that makes the screens of *project*:

        write_script("line3.py", read_ea9("line3.eap9"))

    *project* is the result of `read_ea9` or `read_micro`. Change the script as you like. If you run it, it writes a
    project with the screens.

    The script makes the tags that its screens use, with a `Device` for each CLICK, Productivity and Do-more. pycmore
    can only copy the tags of another PLC, so the script reads those from the old project. Its last line names the
    old project as `workspace`, so each PLC keeps its number. The path is the one that you passed to the reader.

    pycmore guesses rows and columns from the places of the objects, so the places and the sizes change. If the
    guess does not work for a screen, each object of it keeps its place with ``at=``. A text alone at the top of a
    screen becomes the title in a title bar, if it cannot be the name of an object and the objects still fit below
    it. The buttons Back and Next then become ``back=`` and ``next=``. Such a button with another text, or with more
    settings, goes into a `title_bar` block.

    If an object of a C-more Micro shows messages, the script has the messages of the old project. That project
    has them too, so do not tick Message Database when you import the new screens into it. If you change or add
    one, run ``pycmore add-screens`` and ``pycmore push`` before the import.

    The script of a C-more Micro project also has its alarms. An import leaves them behind, and the old project
    keeps its own.

    The script has a comment for each object that pycmore cannot make, and for each setting of an object that
    differs from the old one. If pycmore refuses the setting, the comment says why. The top of the script lists
    what pycmore guessed, each password or interlock that is gone, and the settings of the Panel Manager that differ
    from those of a new project. If `write_ea9` or `write_micro` refuses the project, the top says why. The script can
    still save its previews.

    The screens have the standard theme of pycmore, but a number or a text that was much larger than the others
    stays larger. With ``exact=True``, each object has its old place, size, colors, font and frame, and each
    screen has its old page color. ``exact=["Main", 5]`` keeps only these screens as they were, by the title or by
    the number in the old project. If a title has only digits, a screen with that number comes first.

    A screen of an `.eap9` project keeps its number. One of an `.mgp` project gets a new number, so that one project
    can have the old screens and the new ones. It is 100 higher, if those numbers are free. The top of the script
    says it.

    If objects of the project show pictures, the script reads them from PNG files. This function saves them in the
    folder of *path*, with names such as ``line3_picture_1.png``.

    The script writes its previews and the new project into its own folder, and finds the pictures there. So you can
    run it from any folder, and move its folder. It finds the old project there too, if that is in the same folder.
    Otherwise the script has the whole path of the old project.

    This function replaces a script that is already at *path* without asking. It never replaces a picture. If another
    file has the name, the picture gets the next number.

    Raises:
        ValueError: *project* has no path, because no reader returned it. Or it has no screens, or it
            is for a panel that pycmore does not write for, or it has too many screens for new numbers.
            Or *project* has parts of two old projects. Or *exact* names no screen of *project*, or a title that
            several screens have. Or a lamp has a drawing of C-more Micro, and `pycmore.toml` sets a folder without that program.
        OSError: A file cannot be written.
    """
    script = made_script(project, exact=exact, target=path)
    script.save_pictures()
    Path(path).write_text(script.text, encoding="utf-8", newline="\n")
