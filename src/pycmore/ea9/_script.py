"""Write the Python script that makes the screens of a project from `read_micro`.

`made_script` works in these steps:

1. `_Writer.item` finds the call for each object, such as ``button("Start", tag="Start")``. It runs the call and
   compares the result with the old object. What differs goes into ``style=`` and ``settings=``. So this module
   has no list of the defaults of the functions.
2. `pycmore.ea9._rows` guesses the rows and columns from the places of the objects. If the guess does not work,
   `_Writer.place` gives each object of that screen its old place with ``at=``.
3. `_Writer.check` runs the whole panel and compares each object with the old one. A comment names what still
   differs. So everything that `read_micro` read is in the script, or the script says that it is missing.
4. `_Writer.write_problems` does what the last line of the script does, and the top of the script says why
   `write_micro` refuses it.

An object of a type that has no row in `CALLS` is a comment. Everything that is only for a C-more Micro is in
`_PANELS` and `_micro_code`, and in the functions that this module takes from `_micro`.
"""

from __future__ import annotations

import ast
import colorsys
import inspect
import re
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from itertools import zip_longest
from pathlib import Path
from statistics import median_low
from tempfile import TemporaryDirectory
from textwrap import indent, wrap
from typing import Any, NamedTuple

from ..live._project import CLICK_PROTOCOL
from ..tags import TagDataType
from ._calls import COMPARISONS, KINDS, NAME_LENGTH, When
from ._checks import with_bit_values
from ._code import WIDTH, broken, call, code, comment, filled, flat, named, with_block
from ._drawings import check_settings
from ._fonts import MICRO_FONTS, Font, koyo_font
from ._micro import (
    TYPES,
    _other_target,
    background,
    groups_off,
    micro_defaults,
    missing,
    page_settings,
)
from ._micro_alarms import MicroAlarm, problems_of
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
from ._palette import PALETTE
from ._panels import PANEL_EA3_4IN, PANEL_EA3_6IN
from ._records import Property
from ._rect import Rect
from ._rows import Block, arranged, body_code, leaves
from ._schema import LAST_SCREEN, Condition, Each, LanguageText
from ._sizes import SMALL_GAP, TITLE_HEIGHT
from ._values import shown
from .kinds.numbers import WHOLE_NUMBERS
from .kinds.recipe_buttons import Recipe, RecipeSource, RecipeType
from .kinds.strings import DynamicText, TextEntry
from .kinds.up_downs import IncDecValue, StepOperation, UpDownStyle
from .micro import Loss, ScreenProject, blank_head, write_micro
from .objects import ChangeScreen, Screen, ScreenObject
from .themes import PLANT_LIGHT, Colors, Theme

__all__ = ["Script", "made_script", "write_script"]

LARGE = 1.5
"""A text or a number that is this many times as large as the usual one keeps its font in every look."""
MOST = 20
"""How many problems of `write_micro` the top of the script lists."""

_PANELS = {
    f"{name}{turned}": size.portrait if turned else size
    for name, size in (("PANEL_EA3_4IN", PANEL_EA3_4IN), ("PANEL_EA3_6IN", PANEL_EA3_6IN))
    for turned in ("", ".portrait")
}
# The settings that a theme decides, by the last part of the path. Unless the script is exact, it leaves them
# out and says so at its top. A blink, leading zeros and the form of a shape are not among them.
_THEMED = {"frame", "font", "text_color", "back_color", "back_effect", "alignment", "position"}
_THEMED |= {"on_color", "off_color", "line_color"}
_PROTECTIONS = ("password", "interlock", "delay")
"""What keeps an operator from a press, as a part of the name of a setting."""
_FILE = "<script>"
# The setting whose color says what the object means, and the role for each color.
_LIT = dict.fromkeys(("IndicatorButton", "IndicatorLight"), "on.back_color")
_LIT |= dict.fromkeys(("Rectangle", "Circle"), "on_color")
_ROLES = {"red": "fault", "yellow": "warning", "green": "run"}
_RECIPE = ("tags", "numbers", "texts", "data_types", "sources", "source_tags")
_SIGNS = {condition: sign for sign, condition in COMPARISONS.items()}
_KOYO = tuple(koyo_font(Font("Arial", size)) for size in (48, 24, 12, 6))
"""The fonts for the text of a tag, the largest first."""
_READABLE = 12
"""The smallest font that the text of a tag gets, unless the old one was smaller."""


class Script(NamedTuple):
    """What `made_script` returns."""

    text: str
    #: How many objects are only a comment that starts with ``Missing:``.
    missing: int
    #: Why `write_micro` refuses the screens and the tags of the script.
    problems: tuple[str, ...]


# What an object does and shows


def meaning(obj: StyledObject) -> _Values:
    """Return the value of each setting of *obj* that has an effect, by its path.

    A setting that the file does not have gets the default of EA1-PGM. The name is left out.
    """
    # Some rules of `ignored` need `given`, which only an object from a call has.
    full = replace(with_fields(obj, micro_defaults(obj)), given=frozenset())
    found, unused, off = _Values(), full.ignored(), groups_off(full)
    for prop in obj.SETTINGS:
        group, _, last = prop.path.rpartition(".")
        value = get_field(full, prop.path)
        # C-more Micro has one keypad, and the file does not name it.
        if prop.path in ("name", "advanced", "keypad") or not (
            group not in off or last in ("enabled", "shown")
        ):
            continue
        if value is None and missing(type(obj), prop.path):
            continue
        # A password without an effect still says what somebody wanted.
        if reason_for(prop.path, unused) and not (value and _protects(prop.path)):
            continue
        if isinstance(prop.rule, LanguageText):
            value = _text(obj, value)
        elif isinstance(prop.rule, Each) and isinstance(prop.rule.rule, LanguageText):
            value = value and tuple(_text(obj, each) for each in value)
        found[prop.path] = value
    if found.get("fill") is False:
        found.pop("on_color", None)
    if isinstance(full, IncDecValue) and full.object_style != UpDownStyle.UP_DOWN:
        # One button either adds or subtracts.
        adds = full.operation == StepOperation.ADD
        found.pop("subtract_amount" if adds else "add_amount", None)
    return found


def _text(obj: StyledObject, value: Any) -> Any:
    """Return the one text of *value*, or its tuple if another language has a text of its own."""
    if isinstance(value, tuple) and {*value[1:]} <= {value[0], *obj.placeholders()}:
        return value[0]
    return value


def _first(value: Any) -> str:
    return (value[0] if isinstance(value, tuple) else value) or ""


def _protects(path: str) -> bool:
    return any(word in path.lower() for word in _PROTECTIONS)


def _hue(color: int | None) -> str | None:
    """Return the name of a strong color of the palette, or None for a gray or a pale one."""
    if color is None:
        return None
    red, green, blue = (int(PALETTE[color][at : at + 2], 16) / 255 for at in (0, 2, 4))
    hue, saturation, _ = colorsys.rgb_to_hsv(red, green, blue)
    if saturation < 0.5:
        return None
    ends = ((0.04, "red"), (0.19, "yellow"), (0.45, "green"), (0.75, "blue"), (0.94, "purple"))
    return next((name for end, name in ends if hue < end), "red")


# The call for each type


class _Values(dict[str, Any]):
    """The value of each setting by its path. A setting that the object lacks is None."""

    def __missing__(self, path: str) -> None:
        return None


def _tag(has: Mapping[str, Any]) -> Any:
    return has["tag"]


def _label(has: Mapping[str, Any]) -> str:
    return _first(has["label.text"]) if has["label.shown"] else ""


def _content(has: Mapping[str, Any]) -> str:
    return _first(has["content.text"])


def _limits(has: Mapping[str, Any], factor: float = 1) -> tuple[float, ...]:
    return tuple(has[f"range.{end}"] / factor for end in ("minimum", "maximum"))


def _choices(has: Mapping[str, Any]) -> dict[str, str]:
    # The first text is the one for off, and it has no tag.
    return dict(zip((has["tags"] or ())[1:], map(_first, (has["texts"] or ())[1:]), strict=False))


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


_BUTTON: dict[str, Callable] = {
    "tag": _tag,
    "on": lambda has: None if has["on.text"] == has["off.text"] else _first(has["on.text"]),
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
    "on": lambda has: _first(has["on.text"]),
    "off": lambda has: _first(has["off.text"]),
}
_RADIO: dict[str, Callable] = {
    "tag": lambda has: next(iter(has["tags"] or ()), None),
    # C-more gives each button one bit of the number.
    "states": lambda has: {2**n: _first(text) for n, text in enumerate(has["off_texts"] or ())},
}
_SELECTOR: dict[str, Callable] = {
    "tags": _choices,
    "off": lambda has: _first(next(iter(has["texts"] or ()), None)),
}
_METER: dict[str, Callable] = {"tag": _tag, "limits": _limits}
# The function for each type, its first argument, and the others by name. `_Writer.item` leaves out an argument
# that has its default.
CALLS: dict[str, tuple[str, Callable | None, dict[str, Callable]]] = {
    "PushButton": ("button", lambda has: _first(has["off.text"]), _BUTTON),
    "IndicatorButton": (
        "button",
        lambda has: _first(has["off.text"]),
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
    "StaticText": ("text", _content, {}),
    "Rectangle": ("box", None, {}),
    "Circle": ("circle", None, {}),
    "Line": ("line", None, {}),
}
# The argument of `Style` for a setting.
_STYLE = {
    **dict.fromkeys(("on.font", "off.font", "value.font"), "font"),
    "label.font": "label_font",
    "frame": "frame",
}
_LAST = ("digits", "decimals", "limits", "suffix", "role", "visible", "name")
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
    #: The value of each setting of the old object, from `meaning`.
    has: Mapping[str, Any] = field(default_factory=dict)
    #: The position on the old screen. The object with the highest one lies on top.
    layer: int = 0

    @property
    def made(self) -> bool:
        """Whether the script makes the object."""
        return bool(self.function) and not self.refused

    def code(self, options: Mapping[str, Any]) -> str:
        """Return the call with the *options* for its place, below its comments."""
        said = [comment(each) for each in self.comments]
        if self.refused:
            said.append(comment(f"Missing: {self.refused}"))
        if not self.function:
            return "\n".join(said)
        kind = KINDS[self.function]
        # A setting such as `object_style` has another name in the function, and can be an argument.
        names = {prop.path: name for name, each in kind.settings().items() for prop in each.props}
        names["total_digits"] = "digits"
        given, style, rest = dict(self.arguments), {}, {}
        for path, value in self.settings.items():
            name = names.get(path, path)
            if name in kind.arguments:
                given[name] = value
            elif self._is_style(path, value):
                style[_STYLE[path]] = value
            else:
                rest[path] = value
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
        values = (self.settings.get(p, _shipped(self.has[p])) for p in same)
        return name is not None and all(each == value for each in values)


# The script


@dataclass(eq=False)
class Page:
    """A screen of the script, with the number, the title and the title bar that it gets."""

    old: Screen
    number: int
    title: str
    #: The arguments for the title bar.
    options: dict[str, Any] = field(default_factory=lambda: {"title_bar": False})
    #: The old object for each one that the title bar makes, by the name of the new one.
    bar: Mapping[str, StyledObject] = field(default_factory=dict)
    #: What the script says at the top of the screen.
    said: list[str] = field(default_factory=list)
    #: The items in the order of their calls.
    items: list[Item] = field(default_factory=list)
    #: Returns the code of the objects.
    write: Callable[[], str] = str
    #: Whether each object has its old place.
    placed: bool = False

    def code(self, body: str = "") -> str:
        head = call("screen", [str(self.number), code(self.title), *named(self.options)])
        said = [comment(each) for each in dict.fromkeys(self.said)]
        return with_block(head, [*said, body])

    def made(self, new: Screen) -> list[tuple[Item, StyledObject]]:
        """Return each item with the object on the screen *new* that its call made."""
        items = [item for item in self.items if item.made]
        found = sorted((obj for obj in _styled(new) if obj.name not in self.bar), key=_line)
        return list(zip(items, found, strict=True))


class _Writer:
    """Writes the code for the screens of *project*."""

    def __init__(self, project: ScreenProject, exact: bool) -> None:
        from .. import screens  # It imports this module.

        #: The condition of each text display that had a trigger, by the ID of its object.
        self.triggers: dict[int, When] = {}
        project = self.without_triggers(project)
        self.project, self.exact = project, exact
        self.contents = ProjectContents(project.tags, None, True, project.panel)
        self.names = {name: getattr(screens, name) for name in screens.__all__}
        #: The top of the script lists these.
        self.roles: list[str] = []
        self.colors: list[str] = []
        self.protected: list[str] = []
        #: The messages of the script.
        self.messages: list[MicroMessage] | None = None
        #: The alarms of the script, which are those that `write_micro` accepts.
        self.alarms = [a for a in project.alarms if not [*problems_of(a, project.tags)]]
        self.standard = self.theme = PLANT_LIGHT.with_fonts(small=project.panel.small)
        old = [screen.number for screen in project.screens]
        new, self.numbered = new_numbers(old)
        self.numbers = dict(zip(old, new, strict=True))
        self.pages = [Page(s, n, s.title or "") for s, n in zip(project.screens, new, strict=True)]
        self.targets: dict[int, int | str] = {}
        for page in self.pages:
            if self.run((page, ""))[1]:
                page.said.append(f"The title of the old screen was {code(page.title)}.")
                page.title = f"Screen {page.number}"
        titles = Counter(page.title.casefold() for page in self.pages)
        self.targets = {
            page.old.number: page.number if titles[page.title.casefold()] > 1 else page.title
            for page in self.pages
        }
        self.meanings = {
            id(obj): self.meaning(obj)
            for screen in project.screens
            for obj in _styled(screen)
            if type(obj).__name__ in CALLS
        }
        # The usual size of a number and of a text.
        self.usual: dict[str, int] = {}
        for path in ("value.font", "content.font"):
            if sizes := [has[path].size for has in self.meanings.values() if has[path]]:
                self.usual[path] = median_low(sizes)
        if exact:
            self.theme = self.old_theme()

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
            new = replace(
                obj,
                visibility=Visibility(True, str(shown_while.tag), sign, shown_while.value),
                extra=tuple(item for item in obj.extra if item.id not in obj.EXTRA_NAMES),
                unread=tuple(u for u in obj.unread if not _is_trigger(u.has)),
            )
            self.triggers[id(new)] = shown_while
            return new

        screens = (
            replace(screen, objects=tuple(map(changed, screen.objects)))
            for screen in project.screens
        )
        return replace(project, screens=tuple(screens))

    def meaning(self, obj: StyledObject) -> dict[str, Any]:
        """Return `meaning` of *obj*, with the condition on a bit as `when` writes it."""
        shows = replace(obj.visibility, from_when=True)
        if isinstance(obj, Recipe):
            obj = _fixed_first(obj)
        # `extra` can have two values for a field, and then the field cannot get its default. `lost` names them.
        return meaning(with_bit_values(replace(obj, visibility=shows, extra=()), self.project.tags))

    def old_theme(self) -> Theme:
        """Return a theme with the frame, the fonts and the colors that most objects of the project have."""
        # Each field of the theme gets a value of its own. So the look of an object says which field it uses.
        changes: dict[str, Any] = {"border": 126}
        marks: dict[Any, tuple[str, str]] = {126: ("border", "")}
        for number, f in enumerate(fields(Theme)):
            value = getattr(self.standard, f.name)
            if isinstance(value, Colors) or f.name == "pressed":
                changes[f.name] = Colors(2 * number, 2 * number + 1)
                marks |= {2 * number: (f.name, "text"), 2 * number + 1: (f.name, "back")}
            elif isinstance(value, Font):
                changes[f.name] = font = Font("Arial", 100 + number)
                marks[font] = (f.name, "")
        marked = replace(self.standard, **changes)
        votes: dict[tuple[str, str], Counter] = {}
        for screen in self.project.screens:
            if (page := background(screen.settings)) is not None:
                votes.setdefault(("page", "back"), Counter())[page] += 1
            for obj in _styled(screen):
                has = self.meanings.get(id(obj))
                if has is None:
                    continue
                look = obj.look(marked, "title" if obj.name.startswith("ST_T") else obj.ROLES[0])
                if has["label.shown"]:
                    look |= colored("label", marked.label, marked.label_font)
                # Sorted, a color of off comes before that of on, and the first one wins a tie.
                for path, value in sorted(look.items()):
                    key = ("frame", "") if path == "frame" else None
                    if path.endswith(("color", "font")):
                        key = marks.get(value)
                    if key and has[path] is not None:
                        votes.setdefault(key, Counter())[_shipped(has[path])] += 1
        found: dict[str, Any] = {}
        for (name, part), counts in votes.items():
            value = counts.most_common(1)[0][0]
            if part:
                base = found.get(name, getattr(self.standard, name)) or Colors(0, 0)
                value = replace(base, **{part: value})
            found[name] = value
        return replace(self.standard, **found)

    def role(self, obj: StyledObject, has: Mapping[str, Any]) -> str | None:
        """Return the role of an object, or None for the default of its function."""
        kind = type(obj).__name__
        if self.exact:
            return None
        if kind in ("PushButton", "IndicatorButton"):
            word = _first(has["off.text"]).strip().casefold()
            if word in ("start", "stop"):
                return word
        color = _hue(has[_LIT[kind]]) if kind in _LIT else None
        if color == "green" and _LIT[kind] == "on.back_color":
            return None  # The default.
        return _ROLES.get(color or "")

    def run(self, *pages: tuple[Page, str]) -> tuple[dict[int, Screen], list[str]]:
        """Run the panel with the code of the objects of some screens.

        Return the new screens by number, or the problems.
        """
        given = {page.number: page.code(body) for page, body in pages}
        whole = "\n".join(given.values())
        # A call that names another screen needs an empty one.
        blocks = [
            with_block(call("screen", [str(p.number), code(p.title), "title_bar=False"]), [])
            for p in self.pages
            if p.number not in given and code(self.targets.get(p.old.number)) in whole
        ]
        blocks += given.values()
        self.ran = flat(with_block("panel(size, theme, tags=tags) as hmi", blocks))
        names: dict[str, Any] = {**self.names, "size": self.project.panel, "theme": self.theme}
        names["tags"] = self.project.tags
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                exec(compile(self.ran, _FILE, "exec"), names)
            except (TypeError, ValueError) as error:
                # Only a LayoutError has several problems.
                return {}, [*getattr(error, "problems", [str(error)])]
        self.hmi = names["hmi"]
        return {screen.number: screen for screen in self.hmi.screens}, []

    # The objects

    def lost(self, old: StyledObject, new: StyledObject) -> dict[str, Any]:
        """Return each setting of *old* that *new* does not have, by its path or its name in EA1-PGM."""
        has, now = self.meaning(old), self.meaning(new.fitted(self.contents))
        if "screen" in has:
            has["screen"] = self.numbers.get(has["screen"])
        if old.name != new.name and not _is_automatic(old):
            has["name"] = old.name
        if type(new) is not type(old):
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
            twice[f"{name} (again)" if name in twice else name] = value
        # An entry with another value in the field no longer counts.
        for setting, value, _, held, no_effect in old.unread:
            if not no_effect and (setting not in paths.values() or get_field(old, setting) == held):
                found[setting] = value
        return found | twice

    def is_look(self, path: str, value: Any) -> bool:
        """Return True if the theme decides the setting at *path*, and not the old project.

        *value* can be anything that the file has, such as the number of a font that the project lacks.
        """
        usual = self.usual.get(path)
        large = usual and isinstance(value, Font) and value.size >= LARGE * usual
        last = path.removesuffix(" (again)").rpartition(".")[2]
        return not self.exact and not large and last in _THEMED

    def item(self, obj: ScreenObject, page: Page) -> Item:
        """Return *obj* with its call, for the screen *page*."""
        rect, kind = _place(obj), _kind(obj)
        item = Item(obj, replace(rect, y=rect.y - TITLE_HEIGHT * bool(page.bar)), page)
        has = self.meanings.get(id(obj))
        if has is None or not isinstance(obj, StyledObject):
            what = f"{kind} {obj.name!r}, {rect.width} x {rect.height} at {rect.x}, {rect.y}"
            item.refused = f"pycmore has no call for {what}."
            if any(kind == each.name for each in TYPES.values()):
                # The type has a call, but `read_micro` could not read this object.
                found = (o for o in self.project.losses if (o.kind, o.name) == (kind, obj.name))
                why = next((o.reason for o in found if o.screen == page.old.number), "")
                item.refused = f"{what}. {why}".strip()
            return item
        item.has = has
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
        if isinstance(obj, Recipe) and (sources := _sources(obj)):
            item.refused = sources
        if any(_is_trigger(each) for each in obj.extra) and isinstance(obj, DynamicText):
            item.refused = _trigger(obj)
        if item.function in ("numeric_entry", "numeric_display"):
            given |= self.number(has)
        given["role"] = self.role(obj, has)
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
        if item.colors and not self.exact:
            self.colors.append(f"{said}: {item.colors}")
        return item

    def said_of(self, item: Item) -> str:
        """Return the text of *item*, or its name if it has none."""
        return code(" ".join((item.text or "").split()) or item.obj.name or "")

    def number(self, has: Mapping[str, Any]) -> dict[str, Any]:
        """Return the decimals, the limits and the suffix of a number."""
        places = has["fractional_digits"] or 0
        tag = self.project.tags.get(has["tag"])
        whole = tag is not None and tag.data_type in WHOLE_NUMBERS
        found: dict[str, Any] = {"suffix": has["suffix"], "decimals": places or None}
        if has["range.enabled"]:
            # The operator sees 50.5, and the file has 505.
            factor = 10**places if whole and not has["scaling.enabled"] else 1
            found["limits"] = _limits(has, factor)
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
        page = Page(item.page.old, item.page.number, item.page.title)
        size = (0, 0, self.project.panel.width, self.project.panel.height)
        if item.function == "line":
            size = (0, 0, 100, 1)
        tried = replace(item, settings={**item.settings, **more})
        options: dict[str, Any] = {"at": size}
        if isinstance(item.obj, DynamicText | TextEntry):
            options["longest_text"] = 1  # `fitted` finds out how many characters fit.
        made, problems = self.run((page, tried.code(options)))
        return (_styled(made[page.number])[0] if made else None), problems

    def settle(self, item: Item) -> None:
        """Compare what the call of *item* makes with the old object, and set what differs."""
        assert isinstance(item.obj, StyledObject)
        made, problems = self.trial(item, {})
        if made is None and item.arguments.keys() & {"name", "role"}:
            item.arguments = {k: v for k, v in item.arguments.items() if k not in ("name", "role")}
            made, problems = self.trial(item, {})
        if made is None:
            item.refused = _reason(problems)
            return
        tried: set[str] = set()
        while True:
            now = self.meaning(made)
            new = {
                path: _shipped(value)
                for path, value in self.lost(item.obj, made).items()
                if path in item.has and path not in tried and not self.is_look(path, value)
                if _shipped(value) != now.get(path)
            }
            tried |= new.keys()
            after = self.trial(item, new)[0] if new else None
            while new and after is None:
                # Leave out the setting without which the fewest problems are left.
                left = {p: {k: v for k, v in new.items() if k != p} for p in new}
                new = min(left.values(), key=lambda some: len(self.trial(item, some)[1]))
                after = self.trial(item, new)[0]
            if after is None or not new:
                break
            item.settings |= new
            made = after
        if isinstance(value := getattr(made, "value", None), ValueStyle):
            item.font = value.font
        item.colors = _lost_colors(item, self.meaning(made))

    # The screens

    def describe(self, page: Page) -> None:
        """Say what pycmore cannot write of the screen itself, and find its title bar."""
        screen, said = page.old, page.said
        if screen.note:
            said.append(f"The description of the old screen was {code(screen.note)}.")
        # Byte 1 is the page color, bytes 2 and 3 the background screen, and byte 5 counts the numeric entries.
        settings, blank = screen.settings or page_settings(0), page_settings(0)
        if number := int.from_bytes(settings[2:4], "little"):
            said.append(
                f"Screen {number} was the background of the old screen. Its objects are not on this one."
            )
        pairs = enumerate(zip(settings, blank, strict=True))
        if any(a != b for n, (a, b) in pairs if n not in (1, 2, 3, 5)):
            said.append(
                "The old screen had a setting that pycmore cannot read. It may be a password. The new one has none."
            )
            self.protected.append(
                f"screen {page.number} {code(page.title)}: maybe a password of the screen"
            )
        if not blank_head(screen.head):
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
        """Let `screen` make the title bar of *page*, if it makes the objects that the old screen has."""

        def seen(obj: StyledObject) -> tuple[Any, ...]:
            text = _first(get_field(obj, "content.text")) if hasattr(obj, "content") else None
            return type(obj), obj.rect, text and text.strip()

        # An object further down can have the name of a part of the title bar.
        old = [obj for obj in _styled(page.old) if obj.rect.y < TITLE_HEIGHT]
        options: dict[str, Any] = {
            name.lower(): self.targets[link.screen]
            for name in ("Back", "Next")
            for link in old
            if link.name == f"SB_{name}" and isinstance(link, ChangeScreen)
            if link.screen in self.targets
        }
        made, _ = self.run((replace(page, options=options), ""))
        new = _styled(made[page.number]) if made else []
        bar = {
            each.name: obj
            for each in new
            for obj in old
            if (obj.name, seen(obj)) == (each.name, seen(each))
        }
        # Everything else has to lie below the title bar.
        if made and len(bar) == len(new) == sum(
            _place(o).y < TITLE_HEIGHT for o in page.old.objects
        ):
            page.options, page.bar = options, bar
        else:
            page.said.append(
                "The parts of the old title bar are single objects here, because screen() makes another one."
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
            if smaller := next((font for font in _KOYO if font.size in sizes), None):
                item.font = item.settings["value.font"] = smaller
                return True
        if fitting:
            item.arguments = {**item.arguments, "longest_text": min(fitting, before)}
        return fitting > 0

    def characters(self, obj: DynamicText | TextEntry) -> int:
        """Return about how many characters of its tag the old object *obj* could show."""
        tag = self.project.tags.get(obj.tag or "")
        # `as_read` finds the number. The height of the label depends on its font, which the file can leave out.
        whole = with_fields(replace(obj, longest_text=None, extra=()), micro_defaults(obj))
        read, _ = whole.as_read(self.contents)
        return read.longest_text or (tag.data_count if tag else 0)

    def blamed(self, page: Page, problem: str) -> Item | None:
        """Return the item of *page*, the last screen that ran, whose line *problem* names first."""
        lines = self.ran.split("\n")
        start = max(n for n, line in enumerate(lines) if line.startswith("    with screen("))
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
            (self.blamed(page, problems[0]) or made[-1]).refused = _reason(problems)

    def arrange(self, page: Page) -> bool:
        """Give the objects of *page* rows and columns. Return False if that does not work."""
        behind = [item for item in page.items if _lies_behind(item, page.items)]
        node = arranged([item for item in page.items if item not in behind])
        if node is None:
            return False
        # A screen places its objects as a column does.
        if not isinstance(node, Block) or node.kind != "column":
            node = Block("column", [node], node.rect)
        top = TITLE_HEIGHT * bool(page.bar)
        room = Rect(0, 0, self.project.panel.width, self.project.panel.height - top)
        page.write = lambda: "\n".join([*map(_at, behind), *body_code(node, room)])
        page.items = [*behind, *leaves(node)]
        old = {id(item): item.rect for item in page.items}
        new, _ = self.fitted(page)
        if new is not None and behind:
            _fit_frames(behind, old, page.made(new), top)
            new, _ = self.fitted(page)
        return new is not None and _shapes_hold(
            [(old[id(item)], item, obj.rect) for item, obj in page.made(new)]
        )

    def fill(self, page: Page) -> None:
        """Add the objects of the old screen to *page*."""
        self.describe(page)
        bar = {id(obj) for obj in page.bar.values()}
        for layer, obj in enumerate(page.old.objects):
            if id(obj) not in bar:
                page.items.append(self.item(obj, page))
                page.items[-1].layer = layer
        if not page.items:
            page.said.append("The old screen has no objects.")
        elif self.exact:
            self.place(page)
        else:
            before = [replace(item, settings={**item.settings}) for item in page.items]
            if not self.arrange(page):
                page.items = before
                page.said.append(
                    "Rows and columns do not work for this screen, so each object has its old place."
                )
                self.place(page)

    def check(self) -> None:
        """Compare the objects that the script makes with the old ones, and add a comment for what differs."""
        screens, problems = self.run(*((page, page.write()) for page in self.pages))
        assert screens, problems  # `fill` ran each screen.
        for page in self.pages:
            new, color = screens[page.number], background(page.old.settings)
            if self.exact and color not in (None, background(new.settings)):
                page.said.append(f"The page had the color {color}.")
            pairs: list[tuple[ScreenObject, StyledObject, Item | None]] = [
                *((item.obj, obj, item) for item, obj in page.made(new)),
                *((page.bar[o.name], o, None) for o in _styled(new) if o.name in page.bar),
            ]
            for old, obj, item in pairs:
                assert isinstance(old, StyledObject)
                found = self.lost(old, obj)
                if page.placed and old.rect != obj.rect:
                    found["rect"] = old.rect
                # No field holds these, so the theme does not decide them.
                odd = {each.setting: each.reason for each in old.unread if not each.no_effect}
                there = {p: v for p, v in found.items() if p in odd or not self.is_look(p, v)}
                if there:
                    said = [_difference(there)]
                    said += [f"About {p}: {why}" for p, why in odd.items() if p in there]
                    (item.comments if item else page.said).append(" ".join(said))
                if item and isinstance(old, DynamicText | TextEntry):
                    before, after = self.characters(old), getattr(obj, "longest_text", None)
                    if after and after < before:
                        item.comments.append(
                            f"The old object had room for about {before} characters. This one has "
                            f"room for about {after}."
                        )
                gone = [f"{p} was {flat(code(v))}" for p, v in there.items() if _protects(p)]
                if gone and item:
                    where = f"screen {page.number} {code(page.title)}"
                    what = f"{item.function} {self.said_of(item)}"
                    self.protected.append(f"{where}, {what}: {', '.join(gone)}")

    def write_problems(self) -> list[str]:
        """Do what the last line of the script does, in a temporary folder. Return why `write_micro` refuses it."""
        if sys.platform != "win32":
            return []  # `write_micro` needs Windows.
        with TemporaryDirectory(prefix="pycmore-") as folder, warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                write_micro(
                    Path(folder) / "new.mgp",
                    self.hmi,
                    click=_click(self.project),
                    messages=self.messages,
                    alarms=self.alarms,
                )
            except (ValueError, RuntimeError) as error:
                return str(error).split("\n")
        return []

    def script(self) -> Script:
        """Return the whole script."""
        project = self.project
        for page in self.pages:
            self.fill(page)
        self.check()
        changed = {
            f.name: value
            for f in fields(Theme)
            if (value := getattr(self.theme, f.name)) != getattr(self.standard, f.name)
        }
        items = [item for page in self.pages for item in page.items]
        shown = any(item.made and item.function == "text_lookup" for item in items)
        if shown:
            self.messages = [m for m in project.messages.values() if not [*message_problems([m])]]
        read, texts, write = _micro_code(project, messages=shown and bool(project.messages))
        main = [read, ""]
        if changed:
            theme = call("replace", ["PLANT_LIGHT", *named(changed)])
            main += ["# The look that most objects of the old project have", f"theme = {theme}", ""]
        size = next(name for name, size in _PANELS.items() if size == project.panel)
        head = call("panel", [size, *(["theme"] if changed else []), "tags=tags"])
        pages = "\n\n".join(page.code(page.write()) for page in self.pages)
        main += [with_block(f"{head} as hmi", [pages])]
        main += ["", *texts, 'hmi.save_preview("preview")', write, ""]
        body = "\n".join(map(broken, "\n".join(main).split("\n")))
        used = {node.id for node in ast.walk(ast.parse(body)) if isinstance(node, ast.Name)}
        names = sorted(self.names.keys() & used, key=lambda name: (not name.isupper(), name))
        listed = indent("\n".join(wrap(", ".join(names) + ",", WIDTH - 4)), "    ")
        imports = f"from pycmore.screens import (\n{listed}\n)"
        if "replace" in used:
            imports = f"from dataclasses import replace\n\n{imports}"
        lost = sum(not item.made for item in items)
        problems = tuple(self.write_problems())
        text = f'"""{self.head(lost, problems)}"""\n\n{imports}\n\n{body}'
        return Script(text, lost, problems)

    def head(self, lost: int, problems: Sequence[str]) -> str:
        """Return the docstring of the script, with what it lacks and what pycmore guessed."""
        assert self.project.path is not None  # `made_script` checked it.
        lines = [filled(f"The screens of {self.project.path.name}.")]

        def say(text: str, points: Iterable[str] = ()) -> None:
            listed = [filled(each, "- ") for each in dict.fromkeys(points)]
            lines.extend(["", filled(text), *([""] if listed else []), *listed])

        if problems:
            more = [f"{len(problems) - MOST} more. Run the script to see all."]
            say(
                "write_micro refuses this project, so the last line of the script ends with an error. The "
                "pictures in the folder preview work. The reasons:",
                [*problems[:MOST], *(more if len(problems) > MOST else [])],
            )
            if any(each.startswith("Tag ") for each in problems):
                say(
                    'If no object needs such a tag, write del tags["NAME"] below the line that reads the tags. '
                    "Otherwise, give the object another tag."
                )
        say(self.numbered)
        if not self.exact:
            theme = (
                "The colors, the fonts, the frames, the alignments and the places of the labels are those of "
                "the standard theme of pycmore. For the old ones, pass --exact to pycmore write-script."
            )
            if any(page.items and not page.placed for page in self.pages):
                theme = (
                    "The places and the sizes of the objects differ from the old ones, because rows and "
                    f"columns place them. {theme}"
                )
            say(theme)
        if lost:
            say(f'Objects that this script cannot make: {lost}. Search for "Missing:".')
        if self.protected:
            say(
                "The old project had these. The new screens do not have them, so anyone at the panel can use the "
                "screens and the objects:",
                self.protected,
            )
        if any("password" in each for each in self.protected):
            say(
                "Set the passwords again in C-more Micro after the import. It has them only for a whole screen."
            )
        texts = self.project.messages
        if self.messages is not None and (refused := len(texts) - len(self.messages)):
            say(
                f"Messages that write_micro refuses: {refused}. A comment at the messages of the script names "
                "each one."
            )
        elif texts and self.messages is None:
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
        ]
        for text, points in (
            ("These parts of the project are only in the old file:", file),
            ("pycmore guessed these roles from the texts and the colors:", self.roles),
            ("These objects had a color that the theme leaves out:", self.colors),
        ):
            if points:
                say(text, points)
        return "\n".join([*lines, ""]).replace("\\", "\\\\").replace('"""', "'''")


def new_numbers(old: Sequence[int]) -> tuple[list[int], str]:
    """Return a new number for each screen of *old*, and what the top of the script says about them.

    Both screens can be in one project.
    """
    free = [n for n in range(1, LAST_SCREEN + 1) if n not in old]
    if {n + 100 for n in old} <= {*free}:
        return [n + 100 for n in old], "Each screen number is 100 higher than in the old project."
    if len(free) < len(old):
        raise ValueError(
            f"The project has {len(old)} screens, and only {len(free)} numbers are free. So the old and the new "
            "screens do not fit in one project. Delete some screens in a copy of the project."
        )
    new = free[: len(old)]
    changed = ", ".join(f"{a} is {b}" for a, b in zip(old, new, strict=True))
    return new, f"These screens have another number than in the old project: {changed}."


def _at(item: Item) -> str:
    """Return the code of *item* with its old place."""
    rect = item.rect
    return item.code({"at": (rect.x, rect.y, rect.width, rect.height)})


def _styled(screen: Screen) -> list[StyledObject]:
    return [obj for obj in screen.objects if isinstance(obj, StyledObject)]


def _line(obj: StyledObject) -> int:
    """Return the line of the script that made *obj*, or 0."""
    found = re.search(rf"{_FILE}:(\d+)", obj.added_by or "")
    return int(found[1]) if found else 0


def _difference(found: Mapping[str, Any]) -> str:
    """Return the comment for the settings of an old object that the new one does not have."""
    had = [f"{path} was {flat(code(value))}" for path, value in found.items() if value is not None]
    lacked = [f"no {path}" for path, value in found.items() if value is None]
    said = [f"Different in the old project: {', '.join(had)}."] if had else []
    if lacked:
        said.append(f"The old file has {' and '.join(lacked)}.")
    return " ".join(said)


def _lost_colors(item: Item, now: Mapping[str, Any]) -> str:
    """Return the strong colors of the old object that the new one, with the settings *now*, does not have."""
    states = {"on": " when on", "off": "" if item.function == "button" else " when off"}
    found: dict[str, list[str]] = {}
    for path, value in item.has.items():
        group, _, last = path.rpartition(".")
        text = f"{group}.text"
        if not last.endswith("_color") or not (hue := _hue(value)) or hue == _hue(now.get(path)):
            continue
        if hue in _ROLES and path == _LIT.get(_kind(item.obj)):
            continue  # The object has the role for it.
        # A color that the file does not have is the default of EA1-PGM, so nobody chose it.
        if get_field(item.obj, path) is None or (last == "text_color" and item.has.get(text) == ""):
            continue
        part = " label" * (group == "label") + " text" * (last == "text_color")
        found.setdefault(f"{hue}{part}", []).append(states.get(group, ""))
    return ", ".join(f"{what}{each[0] if len(each) == 1 else ''}" for what, each in found.items())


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


def _reason(problems: Sequence[str]) -> str:
    """Return the first of *problems* without the place in the script."""
    first = re.sub(rf"^.*?{_FILE}:\d+:? ", "", problems[0], count=1)
    first = re.sub(rf" at {_FILE}:\d+", "", first)
    return f"pycmore refuses this call: {first}"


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


def _has_middle(outer: Rect, inner: Rect) -> bool:
    """Return True if the middle of *inner* lies in *outer*."""
    x, y = inner.x + inner.width / 2, inner.y + inner.height / 2
    return outer.x < x < outer.right and outer.y < y < outer.bottom


def _lies_behind(item: Item, items: Sequence[Item]) -> bool:
    """Return True if *item* is a shape, or an object without a call, around the middle of a smaller one."""
    if item.function not in ("", "box", "circle"):
        return False
    own = item.rect
    return any(
        _has_middle(own, other.rect)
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
        inside = [new[n] for n in new if n != box and _has_middle(old[box], old[n])]
        if inside:
            x, y = min(rect.x for rect in inside), min(rect.y for rect in inside)
            right, bottom = max(rect.right for rect in inside), max(rect.bottom for rect in inside)
            # Two boxes beside each other then touch, and do not overlap.
            edge = SMALL_GAP // 2
            new[box] = Rect(x - edge, y - edge, right - x + 2 * edge, bottom - y + 2 * edge)
    for item, _ in made:
        if id(item) in boxes:
            item.rect = replace(new[id(item)], y=new[id(item)].y - top)


def _shapes_hold(places: Sequence[tuple[Rect, Item, Rect]]) -> bool:
    """Return True if each shape has the same objects inside it at the old and at the new places.

    *places* has the old rectangle, the item and the new rectangle of each object.
    """

    def around(outer: Rect, inner: Rect) -> tuple[bool, bool, bool]:
        """Return whether *outer* has all of *inner*, its middle, and any part of it."""
        across = min(outer.right, inner.right) - max(outer.x, inner.x)
        along = min(outer.bottom, inner.bottom) - max(outer.y, inner.y)
        whole = (across, along) == (inner.width, inner.height)
        return whole, _has_middle(outer, inner), min(across, along) > 0

    for old, item, new in places:
        for old_other, other, new_other in places:
            if other is item or item.function not in ("box", "circle"):
                continue
            whole, middle, some = around(old, old_other)
            now = around(new, new_other)
            if middle != now[1] or whole > now[0] or some < now[2]:
                return False
    return True


def _shipped(value: Any) -> Any:
    """Return Arial in place of a font that a C-more Micro does not ship, and any other *value* as it is."""
    if isinstance(value, Font) and MICRO_FONTS.missing(value):
        return replace(value, name="Arial")
    return value


# The names that EA1-PGM gives an object, without the number. pycmore's own start with the prefix of a kind.
_EDITOR_NAMES = {
    *(name.casefold() for name in (*CALLS, *(function for function, *_ in CALLS.values()))),
    *("screenchangepushbutton", "tristateswitch", "3-stateswitch", "text", "indicatorlight"),
}
_BAR_NAMES = ("ST_TitleBar", "ST_Title", "SB_Back", "SB_Next")


def _is_automatic(obj: StyledObject) -> bool:
    """Return True if a program made the name of *obj*: C-more, such as Pushbutton1, or pycmore, such as PB_Start."""
    stem = obj.name.rstrip("0123456789")
    if stem.replace(" ", "").casefold() in _EDITOR_NAMES or stem in _BAR_NAMES:
        return True
    prefix, _, words = obj.name.partition("_")
    if prefix not in {kind.prefix for kind in KINDS.values()} | {"GR"}:
        return False
    # The words of pycmore are those of a tag or a text of the object. Another object can have the same ones.
    texts = [getattr(obj, group) for group in ("content", "off", "label") if hasattr(obj, group)]
    known = [name for _, name, _ in obj.used_tags()] + [
        _first(getattr(each, "text", "")) for each in texts
    ]
    made = {re.sub(r"[^A-Za-z0-9]+", "_", each).strip("_").casefold() for each in ("", *known)}
    own = {words.casefold(), re.sub(r"_?\d+$", "", words).casefold()}
    long = NAME_LENGTH - len("PB_") - len("_999")
    return any(
        each in own or (len(each) > long and words.casefold().startswith(each[:long]))
        for each in made
    )


def _click(project: ScreenProject) -> Any:
    """Return the ``click=`` of `write_micro` for *project*. Its PLC may be no CLICK."""
    ethernet = any(tag.protocol_id == CLICK_PROTOCOL for tag in project.tags.values())
    return project.click or ("ethernet" if ethernet else "serial")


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
    options = {f.name: getattr(alarm, f.name) for f in fields(alarm)[2:]}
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
            "use Setup > Alarm Control Setup."
        ),
        f"alarms = [\n{indent(chr(10).join(items), '    ')}\n]",
        "",
    ]


def _micro_code(project: ScreenProject, *, messages: bool) -> tuple[str, list[str], str]:
    """Return the code that gets the tags from the old project, the messages and the alarms, and what writes
    the new project.

    There is no code for the messages unless *messages* is True.
    """
    old = project.path
    assert old is not None  # `made_script` checked it.
    new = old.with_name(f"{old.stem} new.mgp")
    read = f"tags = read_micro({code(old.as_posix())}).tags"
    options = [code(new.as_posix()), "hmi", f"click={code(_click(project))}"]
    texts = []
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
                "The old project has these messages. If you change none of them, do not tick Message Database "
                "when you import the screens into it. Otherwise C-more Micro adds each message again, with "
                "another number. If you change or add one, first delete these messages in a copy of the old "
                "project. Then import with Message Database ticked."
            ),
            *([f"font = {code(font)}"] if font else []),
            f"messages = [\n{indent(chr(10).join(items), '    ')}\n]",
            "",
        ]
        options.append("messages=messages")
    if project.alarms:
        texts += _alarms_code(project)
        options.append("alarms=alarms")
    return read, texts, call("write_micro", options)


def made_script(project: ScreenProject, *, exact: bool = False) -> Script:
    """Return the script that `write_script` writes, and what is wrong with it."""
    if project.path is None:
        raise ValueError("The project has no path. Pass what read_micro returned.")
    if not project.screens:
        raise ValueError("The project has no screens, so there is no script to write.")
    if project.panel not in _PANELS.values():
        size = f"{project.panel.width} x {project.panel.height}"
        raise ValueError(f"The project is for a panel of {size}. pycmore writes no such panel.")
    check_settings(project.screens)
    return _Writer(project, exact).script()


def write_script(path: str | Path, project: ScreenProject, *, exact: bool = False) -> None:
    """Write a Python script to *path* that makes the screens of *project*, the result of `read_micro`:

        write_script("line3.py", read_micro("line3.mgp"))

    Change the script as you like. If you run it, it writes a project with the screens. It reads the tags from the
    old project, whose path it has as you passed it to `read_micro`.

    pycmore guesses rows and columns from the places of the objects, so the places and the sizes change. If the
    guess does not work for a screen, each object of it keeps its place with ``at=``.

    If an object shows messages, the script has the messages of the old project. That project has them too. If
    you change none of them, do not tick Message Database when you import the new screens into it. If you change
    or add one, first delete these messages in a copy of the old project. Then import with Message Database ticked.

    The script has the alarms of the old project too. An import leaves them behind, and the old project keeps its
    own.

    The script has a comment for each object that pycmore cannot make, and for each setting of an object that
    differs from the old one. Its top lists what pycmore guessed, and each password or interlock that is gone.
    If `write_micro` refuses the project, the top says why. An example is a PLC that is not a CLICK. The script
    can still save the pictures.

    The screens have the standard theme of pycmore, but a number or a text that was much larger than the others
    stays larger. With *exact*, each object has its old place, size, colors, font and frame.

    Each screen gets a new number, so that one project can have the old screens and the new ones. It is 100
    higher, if those numbers are free. The top of the script says it.

    This function replaces a file that is already at *path* without asking.

    Raises:
        ValueError: *project* has no path, because `read_micro` did not return it. Or it has no screens, or it
            is for a panel that pycmore does not write for, or it has too many screens for new numbers. Or a
            lamp has a drawing of C-more Micro, and `pycmore.toml` sets a folder without that program.
        OSError: The file cannot be written.
    """
    text = made_script(project, exact=exact).text
    Path(path).write_text(text, encoding="utf-8", newline="\n")
