"""What the functions that add an object to a screen, such as `button`, have in common.

Each function is in the module of its object type in `pycmore.ea9.kinds`. `adds` says what it adds,
and a `Call` collects the arguments and their problems and then places the object. Every function
accepts the arguments of `Common`.
"""

from __future__ import annotations

import contextlib
import difflib
import inspect
import json
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import IntEnum
from functools import partial, wraps
from typing import Any, Generic, Literal, NamedTuple, TypedDict, TypeVar, cast

from ..tags import Tag
from . import _blocks
from ._arguments import OFF_NAMES, Faults, off_problem, replacement, unknown_problems
from ._checks import PanelTags, comparison_problems, tag_problems, with_bit_values
from ._decimals import with_numbers_in_tags
from ._draw import drawn_frame, frame_growth
from ._fonts import GROW, Font, font_problem, panel_fonts
from ._layout import Leaf, Options
from ._micro import (
    IN_PARTS,
    missing,
    nearest_frame,
    refusals,
    visible_font,
    with_micro_look,
    without_refused,
)
from ._object import ProjectContents, StyledObject, get_field, reason_for, with_fields
from ._rect import Rect
from ._schema import (
    FRAME,
    LAST_SCREEN,
    NUMBER,
    OPTION_OF,
    OPTIONS,
    Condition,
    Flag,
    Frame,
    Int,
    LabelPosition,
    LanguageText,
    Looks,
    Rule,
    Setting,
    TagRef,
    Text,
    settings_of,
    single,
    word_problem,
)
from ._sizes import (
    BUTTON,
    LABEL_BAR,
    SMALL_LABEL_BAR,
    SMALL_TITLE_BUTTON,
    TITLE_BUTTON,
    TOUCH,
    Size,
)
from ._theme_file import ThemeFile
from ._values import cut, is_whole, plain, shown, word_list
from ._warned import NAME, Flaw
from .themes import LIMITS, PLANT_LIGHT, Style, Theme, least_size, role_advice

NO_RECT = Rect(0, 0, 1, 1)
"""The rectangle of an object that waits for its place."""
NAME_LENGTH = 40
"""The longest name that the editor allows."""

COMPARISONS = {
    "==": Condition.EQUAL,
    "!=": Condition.NOT_EQUAL,
    "<": Condition.LESS,
    ">": Condition.GREATER,
    "<=": Condition.LESS_OR_EQUAL,
    ">=": Condition.GREATER_OR_EQUAL,
}


_Settings = TypeVar("_Settings")  # The type of `settings=` of one function, from `_settings.py`.


class Common(TypedDict, Generic[_Settings], total=False):
    """The arguments that every function that adds an object accepts.

    `pycmore.ea9._layout` describes those that place the object: ``width``, ``height``, ``grow``,
    ``at``, ``horizontal``, ``vertical`` and ``on_top``.

    ``name`` is the name in C-more. Without it, the object gets a name from its kind and its tag, or from
    its kind and its text. `pycmore.ea9.build` has the rule.

    ``visible`` says when the object shows. Pass a Discrete tag, and the object shows while the
    bit is on. Or pass a condition, such as ``when("Step", ">=", 3)``.

    ``settings`` sets fields of the dataclass that no argument sets, by their path, such as
    ``{"on.text_blink": True}``. The theme does not change them. None is C-more's own default. It also
    accepts the names of `pycmore.ea9._schema.OPTIONS`, such as ``{"press_delay": 2}``.

    ``style`` is a `Style`, which chooses the frame and the fonts in place of the theme. ``font=Font("Arial", 16)`` is
    short for ``style=Style(font=Font("Arial", 16))``. It replaces the font of ``style``. ``font="grow"`` is the
    largest font that fits the object. `row` describes it.
    """

    width: int | None
    height: int | None
    grow: int | None
    at: tuple[int, int, int, int] | None
    horizontal: str | None
    vertical: str | None
    on_top: bool
    name: str | None
    visible: object
    # The mapping is for a dict in a variable. A type checker would reject it as `_Settings`.
    settings: _Settings | Mapping[str, Any] | None
    style: Style | None
    font: Font | Literal["grow"] | None


@dataclass(frozen=True)
class When:
    """A comparison of a tag with a number. `when` makes it."""

    tag: object
    comparison: str
    value: float | Decimal

    def __repr__(self) -> str:
        return f"when({shown(self.tag)}, {shown(self.comparison)}, {shown(self.value)})"


def when(tag: object, comparison: str = "==", value: float | Decimal = 1) -> When:
    """Return a condition that compares *tag* with *value*, for ``visible=`` or for a `MicroAlarm`.

    The object shows, or the alarm acts, while the comparison is true. For a Discrete tag, *value* is 1 for on and 0 for
    off, so ``when("Fault", "==", 0)`` and ``when("Fault", "!=", 1)`` mean the same.
    *comparison* is ``==``, ``!=``, ``<``, ``>``, ``<=`` or ``>=``. *tag* is a `Tag` or the name of
    a tag. The function that gets the condition reports a wrong value.

    *value* is the number in the tag. For a tag that holds whole numbers and shows 50.5, that is 505. Or pass what the
    operator reads, as a `decimal.Decimal`. pycmore then writes 505:

        text("HOT", visible=when("Temp", ">", Decimal("50.5")))

    Write the number in quotes, with as many digits after the point as the operator reads. Another number of digits is
    an error. If C-more scales the number on each object that shows the tag, or a tag sets the point there, pass the
    number in the tag. A button can copy the number to another tag. Then the objects of that tag show it too.
    """
    return When(tag, comparison, plain(value))


@dataclass(frozen=True)
class Kind:
    """What a function that adds an object always uses."""

    function: Callable[..., None]
    cls: type[StyledObject]
    #: Every type that the function can add, with `cls` first.
    classes: tuple[type[StyledObject], ...]
    size: Size
    small: Size
    labeled: tuple[Size, Size] | None
    prefix: str
    forms: tuple[tuple[str, ...], ...]
    arguments: frozenset[str]
    looks: Looks | None = None

    def settings(self, cls: type[StyledObject] | None = None) -> dict[str, Setting]:
        """Return what ``settings=`` accepts for a *cls*, by name. Without *cls*, use `Kind.cls`."""
        return settings_of((cls or self.cls).SETTINGS, self.arguments, self.looks)


KINDS: dict[str, Kind] = {}
"""Each function that adds an object, by its name. `adds` fills it."""

_Function = TypeVar("_Function", bound=Callable[..., None])


def adds(
    cls: type[StyledObject],
    *others: type[StyledObject],
    size: Size,
    small: Size | None = None,
    labeled: tuple[Size, Size] | None = None,
    prefix: str,
    forms: tuple[tuple[str, ...], ...] = (),
    looks: Looks | None = None,
) -> Callable[[_Function], _Function]:
    """Register the function below this decorator as one that adds a *cls* to a screen.

    *others* are the types that it adds instead for some arguments. The function then sets `Call.cls`.

    *size* is the standard width and height, and *small* is that for a 4 inch panel, if it differs. An
    object fills a side that is None. *labeled* has both sizes for a call that adds a label with ``label=``.
    *prefix* starts the name of each object that has no ``name=``.

    *forms* is for a function that takes one of several groups of arguments, such as
    ``(("tag", "states"), ("tags",))``. The default of each of these arguments is None. The function
    passes them to `Call.form`.

    *looks* has the words of ``look=``, if they are not those of `object_style`.

    A call can leave out an argument that has no default, pass one that the function does not have, or pass too
    many without a name. Each of these is a problem of the screen, as a wrong value is.
    """

    def register(function: _Function) -> _Function:
        name = getattr(function, "__name__", "")
        parameters = inspect.signature(function).parameters
        arguments = frozenset(parameters)
        own = {p.name: p for p in parameters.values() if p.kind != p.VAR_KEYWORD}

        @wraps(function)
        def checked(*args: Any, **options: Any) -> None:
            args, options = _without_faults(name, own, args, options)
            function(*args, **_in_tags(options, hasattr(cls, "POINT")))

        KINDS[name] = Kind(
            checked,
            cls,
            (cls, *others),
            size,
            small or size,
            labeled,
            prefix,
            forms,
            arguments,
            looks,
        )
        return cast(_Function, checked)

    return register


_FAULTS = "faults"
"""The key of the `Faults` in what `adds` passes on to a function, and the function passes on to its `Call`."""


def _without_faults(
    function: str,
    own: Mapping[str, inspect.Parameter],
    args: tuple[Any, ...],
    options: dict[str, Any],
) -> tuple[tuple[Any, ...], dict[str, Any]]:
    """Return *args* and *options* so that *function*, which has the arguments *own*, accepts them.

    If something is wrong with them, the options have `Faults`. A missing argument is None.
    """
    first = [name for name, p in own.items() if p.kind is not p.KEYWORD_ONLY]
    given = dict(zip(first, args, strict=False))
    needed = [name for name, p in own.items() if p.default is p.empty]
    missing = [name for name in needed if name not in given and name not in options]
    unknown = [n for n in options if n not in own and n not in Common.__annotations__]
    twice, extra = [name for name in given if name in options], args[len(first) :]
    if not (missing or unknown or twice or extra):
        return args, options
    faults, accepted = Faults(), _accepted(function, {*given, *options})
    # A button has on= and no off=, because its first argument is that text.
    takes_off = "on" in own and "off" not in own
    offs = [name for name in unknown if takes_off and name in OFF_NAMES]
    on = options.get("on", given.get("text"))
    faults.problems += [off_problem(function, name, options[name], on) for name in offs]
    codes = {name: replacement(name, accepted) for name in unknown if name not in offs}
    advised = {code.partition("=")[0] for code in codes.values() if code}
    if offs:
        advised.add("text")
    arguments = {name: kind.arguments for name, kind in KINDS.items()}
    faults.problems += unknown_problems(function, codes, arguments, _listing(function))
    for name in twice:
        values = f"{_cut(given[name])} and {_cut(options[name])}"
        faults.problems.append(f"{name} has two values, {values}. Remove one.")
    if extra:
        takes = f"{len(first) or 'no'} argument{'s' * (len(first) != 1)} without a name"
        others = " and ".join(map(_cut, extra))
        advice = (
            f"Pass {others} by {'its' if len(extra) == 1 else 'their'} name. {_listing(function)}"
        )
        tag = tag_name(extra[0])
        if len(extra) == 1 and "tag" in accepted:
            if isinstance(extra[0], Tag) or tag in panel_context().tags.known:
                advised.add("tag")
                code = [json.dumps(a, ensure_ascii=False) for a in args[:-1] if type(a) is str]
                code.append(f"tag={json.dumps(tag, ensure_ascii=False)}")
                advice = f"Pass the tag by its name, as in {function}({', '.join(code)})."
        faults.problems.append(
            f"{function} accepts {takes}, and this call has {len(args)}. {advice}"
        )
    for name in missing:
        if name == "label":
            faults.problems.append(
                'label is missing. Pass a text, or "" for an object without a label.'
            )
        elif name not in advised:  # The advice about the other argument says it.
            faults.problems.append(f"{name}= is missing.")
    faults.missing = {*missing, *advised}
    known = {k: v for k, v in options.items() if k not in unknown and k not in twice}
    return args[: len(first)], {**known, **dict.fromkeys(missing), _FAULTS: faults}


def _in_tags(options: dict[str, Any], reads: bool) -> dict[str, Any]:
    """Return *options* with the number in the tag for each `Decimal`. `with_numbers_in_tags` describes *reads*."""
    tags = panel_context().tags
    options, numbers = with_numbers_in_tags(
        options, tags.known, listed=tags.listed is not None, reads=reads
    )
    if numbers.meant or numbers.problems or numbers.given:
        faults = options.setdefault(_FAULTS, Faults())
        faults.numbers = numbers
        faults.problems += numbers.problems
    return options


def _own(function: str) -> list[str]:
    return [
        name for name in inspect.signature(KINDS[function].function).parameters if name != "common"
    ]


def _listing(function: str) -> str:
    """Return the sentences that name the arguments of *function* and say where its settings are."""
    kind = KINDS[function]
    own, common = (
        ", ".join(name for name in names if _has(kind, name))
        for names in (_own(function), Common.__annotations__)
    )
    return (
        f"{function} accepts {own}, and also what every object accepts: {common}. "
        '"Screen settings API" in the docs of pycmore lists what settings= accepts.'
    )


def _accepted(function: str, passed: set[str]) -> list[str]:
    """Return the arguments that can still go into a call of *function* that has those in *passed*."""
    kind, closed = KINDS[function], set(passed)
    forms = [set(form) for form in kind.forms]
    of_forms = set().union(*forms)
    used = of_forms & passed
    closed |= {name for name in of_forms if not any({name, *used} <= form for form in forms)}
    if "states" not in passed:
        closed.add("roles")
    if "look" in passed and not all(map(_takes_font, kind.classes)):
        closed.add("font")  # Such as a clock with hands.
    return [
        name
        for name in (*_own(function), *Common.__annotations__)
        if name not in closed and _has(kind, name)
    ]


def _has(kind: Kind, argument: str) -> bool:
    """Return whether a call of *kind* can have *argument* in the open block and on the open panel."""
    lacks = _blocks.is_micro() and _micro_lacks(kind, argument)
    if argument == "font":
        lacks = not _takes_font(kind.cls)
    return not lacks and argument not in _blocks.refused_options()


def _takes_font(cls: type[StyledObject]) -> bool:
    return bool(_font_paths(cls("?", NO_RECT), cls.ROLES[0]))


def _font_paths(obj: StyledObject, role: str) -> list[str]:
    """Return the settings of *obj* that ``font=`` sets on the open panel."""
    theme = current_theme()
    reasons = theme.style(obj, role).ignored()
    # The numbers of a scale keep the font of the theme, because they are smaller than the value. The label has a
    # font of its own.
    return [
        path
        for path in obj.look(theme, role)
        if path.rpartition(".")[2] in ("font", "fonts")
        and path not in ("divisions.font", "label.font")
        and reason_for(path, reasons) is None
        and not (_blocks.is_micro() and missing(type(obj), path))
    ]


def _theme_fonts(obj: StyledObject, role: str) -> dict[str, str]:
    """Return the field of `Theme` that sets each font of *obj*, such as ``button_font``, by the path of the font."""
    marks = {name: Font("Arial", n) for n, name in enumerate(LIMITS, 1)}
    names = {font: name for name, font in marks.items()}
    look = obj.look(replace(current_theme(), **marks), role)
    # All entries of an array of fonts have the same mark.
    found = {path: next(iter(_fonts(value)), None) for path, value in look.items()}
    return {path: names[mark] for path, mark in found.items() if mark in names}


def _micro_lacks(kind: Kind, argument: str) -> bool:
    """Return whether C-more Micro has no field for *argument* in one of the types of *kind*."""
    paths = OPTIONS.get(argument, (argument,))
    return any(missing(cls, path) for cls in kind.classes for path in paths)


# Every error about an argument goes through `wrong`, and every error of a dataclass goes through
# `apply`. Both name the argument as the caller wrote it.


def _cut(value: object) -> str:
    return cut(shown(value))


def wrong(argument: str, value: object, reason: str) -> str:
    """Return the problem that *argument* has the value *value*, because of *reason*."""
    return f"{argument} is {_cut(value)}. {reason}"


_Held = TypeVar("_Held")


def apply(
    obj: _Held, argument: str, value: object, change: Callable[[_Held], _Held], problems: list[str]
) -> _Held:
    """Return *change* of *obj*, or add why *value* of *argument* does not fit to *problems*."""
    try:
        return change(obj)
    except (TypeError, ValueError, OverflowError) as error:
        problems.append(_refused(argument, value, getattr(error, "problem", str(error))))
        return obj


def _refused(argument: str, value: object, reason: str) -> str:
    return wrong(argument, value, _with_line_break_note(value, reason))


def _with_line_break_note(value: object, reason: str) -> str:
    if "characters" in reason and isinstance(value, str) and "\n" in value:
        reason += " A line break counts as two characters."
    return reason


def _written(value: str) -> str:
    """Return *value* with each line break as the editor writes it."""
    return re.sub(r"\r\n|\r|\n", "\r\n", value)


def held_text(argument: str, value: object, problems: list[str]) -> str | None:
    """Return the text of *argument* as the project holds it, or None if it is not a string."""
    if isinstance(value, str):
        return _written(value)
    problems.append(wrong(argument, value, "Pass a string."))
    return None


#: An argument that names a screen by its title, the path of the field for the number, and the value of the
#: argument: a title, or a tuple of numbers and titles. The panel sets the field when it closes.
Target = tuple[str, str, Any]


def screen_field(
    argument: str, to: object, path: str, problems: list[str], *, several: bool = False
) -> tuple[dict[str, Any], tuple[Target, ...]]:
    """Return the field at *path* for the screen *to*, and the target if *to* has a title.

    The title can be that of a later screen, so the field has the number 1 in place of it. With *several*,
    *to* is a list of screens. If *to* is not valid, report the problem and return no field.
    """
    to = plain(to)
    parts = tuple(to) if several and isinstance(to, Sequence) and not isinstance(to, str) else (to,)
    parts = tuple(map(plain, parts))
    reason = None
    if several and (parts == (to,) or not parts):
        reason = 'Pass the numbers or titles of the screens, as in (1, "Pumps").'
    for part in () if reason else parts:
        if isinstance(part, bool) or not isinstance(part, int | str):
            reason = "Pass the number or the title of a screen."
        elif isinstance(part, int):
            reason = Int(1, LAST_SCREEN).check(part)
        if reason:
            reason = f"One of its screens is {shown(part)}. {reason}" if several else reason
            break
    if not reason and len(set(parts)) < len(parts):
        reason = "It has a screen two times. Pass each screen one time."
    if reason:
        problems.append(wrong(argument, to, reason))
        return {}, ()
    numbers = tuple(1 if isinstance(part, str) else part for part in parts)
    target = (argument, path, parts if several else to)
    return {path: numbers if several else numbers[0]}, (target,) if numbers != parts else ()


def finds(to: object, known_as: tuple[object, ...]) -> bool:
    """Return True if *to* is the number or a title of the screen with the names *known_as*."""
    return (_written(to) if isinstance(to, str) else to) in known_as


@dataclass(frozen=True)
class PanelContext:
    """What `pycmore.ea9.build.Panel` passes on to the calls inside its block."""

    theme: Theme
    tags: PanelTags = field(default_factory=PanelTags)
    #: The file that the theme is from, for a message about one of its values.
    file: ThemeFile = ThemeFile()
    #: `known_as` of each screen that has closed.
    screens: list[tuple[object, ...]] = field(default_factory=list)
    #: The first number, the last number, the title and `next` of each call of `pages`.
    pages: list[tuple[int, int, str, int | str | None]] = field(default_factory=list)
    #: The number of the screen that has the object, the name of the object, the start of an error message
    #: about it, and its target.
    targets: list[tuple[int, str, str, Target]] = field(default_factory=list)
    #: The area below the title bar of each screen that has closed, by the number of the screen.
    rooms: dict[int, Rect] = field(default_factory=dict)
    #: The role of each object, by the number of its screen and its name.
    roles: dict[tuple[int, str], str] = field(default_factory=dict)
    #: The call that made each object, by the same numbers and names.
    leaves: dict[tuple[int, str], Leaf] = field(default_factory=dict)
    #: A `pycmore.ea9._windows.Window` for each call of `Popup`.
    windows: list[Any] = field(default_factory=list)
    #: The Python file that calls `Panel`. The search for the folder of a C-more program starts there.
    script: str = ""


def panel_context() -> PanelContext:
    """Return the context of the open panel."""
    found = _blocks.context()
    # Outside a panel, the layout function that follows raises.
    return found if isinstance(found, PanelContext) else PanelContext(PLANT_LIGHT)


def current_theme() -> Theme:
    """Return the theme of the open screen, or that of the open panel if the screen has none of its own."""
    return _blocks.open_theme() or panel_context().theme


def tag_name(tag: object) -> str | None:
    """Return the name of *tag*, which is a `Tag` or its name, or None if it is neither."""
    if isinstance(tag, Tag):
        return tag.tag_name
    name = tag if isinstance(tag, str) else getattr(tag, "name", None)
    return name if isinstance(name, str) else None


class Growing(NamedTuple):
    """The fonts of an object that ``font="grow"`` sets.

    `block` is the open block that has it, or None if the call of the object has it. `paths` has the settings of
    each field of the `Theme`, such as ``button_font``.
    """

    block: object
    paths: Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class Make:
    """An object that waits for its rectangle, its name and its look.

    The look waits because a text and a label have the color of the area that they lie on.
    """

    obj: StyledObject | None  # None if the arguments have a problem.
    stem: str
    theme: Theme
    role: str
    #: The pixels to leave free at the left and right, and at the top, of the rectangle.
    inset: tuple[int, int] = (0, 0)
    #: The tags that the call knows, by name.
    tags: Mapping[str, Tag] = field(default_factory=dict)
    #: What the user can do if a text has too little room, as in `Canvas.way`.
    way: str | None = None
    #: The same for a text in a circle, as in `Canvas.circle_way`.
    circle_way: str | None = None
    #: What `screen_field` returned for the arguments with a title.
    targets: tuple[Target, ...] = ()
    #: What ``font="grow"`` sets, or None.
    growing: Growing | None = None

    def __call__(self, rect: Rect, theme: Theme | None = None) -> StyledObject:
        """Return the object in *rect* with the look of *theme*, or of its own theme."""
        assert self.obj is not None
        side, top = self.inset
        # A label can get only 1 pixel, in a group that is too narrow for it.
        width, height = max(1, rect.width - 2 * side), max(1, rect.height - top)
        rect = Rect(rect.x + side, rect.y + top, width, height)
        return _styled(replace(self.obj, rect=rect), theme or self.theme, self.role)


def _styled(obj: StyledObject, theme: Theme, role: str) -> StyledObject:
    """Return *obj* with the look of *theme*.

    On a C-more Micro, a button cannot have the frame ``none``, so it gets ``simple``. `Panel` warns if the call sets
    that frame, and not if the theme does. A text from a tag gets a KOYO font there. The theme sets nothing that the
    type does not have there.
    """
    if not _blocks.is_micro():
        return theme.style(obj, role)
    obj = replace(obj, micro=True)
    styled = with_micro_look(theme.style(obj, role), obj)
    if styled.frame is None:
        return styled
    return replace(styled, frame=nearest_frame(FRAME.held(styled.frame), type(styled)))


def with_set(leaf: Leaf, fields: Mapping[str, Any]) -> Leaf:
    """Return *leaf*, which a `Call` placed, with *fields* set in its object. It has its old standard size."""
    make: Any = leaf.make
    obj = with_fields(make.obj, fields)
    styled, project = _styled(obj, make.theme, make.role), obj.from_call[1]
    return replace(
        leaf,
        make=replace(make, obj=obj),
        inside=leaf.inside and inside_of(styled),
        fault=partial(_fault, styled, project),
    )


class _Measured(NamedTuple):
    """The size of the object of a call. `Leaf` and `Make` describe the fields."""

    size: Size
    least: int
    any_type: bool
    narrower: Callable[[int], list[str]] | None
    usual: int
    inside: Callable[[int, int], tuple[int, int]] | None
    circle_way: str | None


class Call:
    """One call of a function that adds an object.

    The function first passes each argument to `set`, `text`, `label`, `tag` or a similar method, or
    adds what is wrong with it to `problems`. Then it calls `place`. The panel reports the problems
    when the screen closes.
    """

    def __init__(
        self, function: str, shown: object, common: Common[Any], **options: object
    ) -> None:
        """Start a call of *function*, whose first argument is *shown*, or None if it has none.

        *options* are the arguments of `OPTIONS` that the function has, such as ``look=look``. None is
        an argument that the caller did not pass.
        """
        self.function = function
        #: The dataclass of the object. A function that adds one of several types can change it.
        self.cls = KINDS[function].cls
        #: The start of the name of an object without ``name=``. Such a function can change it too.
        self.prefix = KINDS[function].prefix
        #: What to say about a setting that only another one of `Kind.classes` has. A function that changes
        #: `cls` can also set this.
        self.other_type: str | None = None
        self.problems: list[str] = []
        self.warnings: list[str] = []
        self._targets: tuple[Target, ...] = ()
        self._growing: Growing | None = None
        self._shown = shown
        faults: Any = cast(dict[str, Any], common).pop(_FAULTS, Faults())
        self._faults: Faults = faults
        self._common = common
        #: Whether the caller passed "" as the label, so the object has no bar for it.
        self._no_label = False
        self._options = {name: value for name, value in options.items() if value is not None}
        # What the caller wrote for a field, such as `settings['locked']`, by its path.
        self._names: dict[str, str] = {}
        self._defaults: dict[str, Any] = {}
        # Each path that `settings` cannot set, with the argument that decides its value and the
        # argument that the caller uses to change it.
        self._decided: dict[str, tuple[str, str]] = {}
        # Each argument as the caller wrote it, and the paths of the fields that it sets.
        self._arguments: list[tuple[str, object, dict[str, Any]]] = []
        self._tag: str | None = None
        # The tag in the name of an object without `name=`: the first one of `tag=`, `tags=` or `opened=`.
        self._first_tag: str | None = None
        self._panel_tags = panel_context().tags
        # The line that called *function*. The function of `adds` is between them.
        self._place = f"{function}() at {_blocks.line_of(sys._getframe(3))}"
        # Each `Tag` that the panel refused, because it knows another one with that name.
        self._refused_tags: dict[str, Tag] = {}
        # Each setting that `refuse` reported.
        self._refused_settings: set[str] = set()
        looks, look = KINDS[function].looks, self.setting("look")
        if looks is not None and isinstance(look, IntEnum):
            fields = looks.fields.get(look, {})
            self.decide("look", *(path for path in fields if path not in OPTIONS["look"]))

    @property
    def _tags(self) -> Mapping[str, Tag]:
        """The tags that the checks know, by name."""
        known = self._panel_tags.known
        return {**known, **self._refused_tags} if self._refused_tags else known

    def _name_of(self, tag: object) -> str | None:
        """Return the name of *tag*, or None if it is not a tag. Add a `Tag` to those of the panel."""
        if isinstance(tag, Tag) and (problem := self._panel_tags.add(tag, self._place)):
            self._refused_tags[tag.tag_name] = tag
            if problem not in self.problems:
                self.problems.append(problem)
        return tag_name(tag)

    def setting(self, name: str, default: object = None) -> object:
        """Return the value that the caller gave the setting *name*, or *default*.

        The caller can pass one of `OPTIONS` as an argument too. For a word, return the member of the
        enum. `place` reports a wrong value, so return that as it is.
        """
        settings = self._common.get("settings")
        given = {**(settings if isinstance(settings, Mapping) else {}), **self._options}
        if name not in given:
            return default
        value, setting = given[name], KINDS[self.function].settings(self.cls).get(name)
        return value if setting is None or setting.rule.check(value) else setting.rule.held(value)

    @property
    def given(self) -> frozenset[str]:
        """The names of the settings that the caller set in `settings=`."""
        settings = self._common.get("settings")
        return frozenset(settings) if isinstance(settings, Mapping) else frozenset()

    def default(self, path: str, value: object) -> None:
        """Set the field at *path* to *value*, unless an argument or `settings=` sets it."""
        self._defaults[path] = value

    @property
    def shows_label(self) -> bool:
        """Whether `label=` adds a label. The object then needs a larger standard size."""
        return self.setting("label") not in (None, "")

    def wrong(self, argument: str, value: object, reason: str) -> None:
        """Report that *argument* has the value *value*, because of *reason*."""
        self.problems.append(wrong(argument, self.as_given(argument, value), reason))

    def as_given(self, argument: str, value: object) -> object:
        """Return what the caller wrote for *argument*, if `_in_tags` changed it to *value*."""
        return self._faults.numbers.given.get(argument, value)

    def refuse(self, name: str, reason: str) -> None:
        """Report that the caller cannot set *name*, because of *reason*.

        *name* is a setting, or one of `OPTIONS` that the caller passed as an argument. Its value gets no other
        error. That one could advise a value that is refused here too.
        """
        where = name if name in self._options else f"settings[{name!r}]"
        self.wrong(where, self.setting(name), reason)
        self._refused_settings.add(name)

    def set(
        self, argument: str, value: object, fields: dict[str, Any], *, instead: str | None = None
    ) -> None:
        """Set *fields*, by their paths, for *argument*, which has the value *value*.

        `settings` then cannot set them. *instead* is the argument that is meant for them, if that
        is not *argument*.
        """
        self._arguments.append((argument, value, fields))
        self.decide(argument, *fields, instead=instead)

    def decide(self, argument: str, *paths: str, instead: str | None = None) -> None:
        """Keep `settings` from setting the fields at *paths*, because *argument* decides them.

        Call this for a value that the function uses in a calculation and does not set, such as a
        default. *instead* is the argument that is meant for the fields, if that is not *argument*.
        """
        for path in paths:
            self._decided[path] = (argument, instead or argument)

    def text(self, argument: str, value: object, *paths: str) -> None:
        """Set the text fields at *paths* to *value*."""
        if (held := held_text(argument, value, self.problems)) is not None:
            self.set(argument, value, dict.fromkeys(paths, held))

    def texts(self, argument: str, values: Mapping[Any, object], *paths: str) -> None:
        """Set the arrays at *paths* to the texts of *values*, one for each button or state.

        *values* is the mapping that the caller passed for *argument*. An error about a text names its key.
        """
        rule = next(single(prop.rule) for prop in self.cls.SETTINGS if prop.path in paths)
        held, count = [], len(self.problems)
        for key, value in values.items():
            text = _written(value) if isinstance(value, str) else value
            if reason := rule.check(text) if isinstance(text, str) else "Pass a string.":
                reason = _with_line_break_note(value, reason)
                self.problems.append(f"{argument} has {_cut(value)} for {shown(key)}. {reason}")
            held.append(text)
        if len(self.problems) == count:
            self.set(argument, values, dict.fromkeys(paths, tuple(held)))

    def label(self, value: object) -> None:
        """Set the label above the object to *value*. An object with the label "" has no bar for it."""
        if value is None:
            self.wrong("label", value, 'Pass a text, or "" for an object without a label.')
            return
        if value == "":
            self._no_label = True
            self.set("label", value, {"label.shown": False, "label.text": None})
            return
        # `settings` can move the label, because no argument says where it is.
        self.default("label.position", LabelPosition.TOP)
        if (held := held_text("label", value, self.problems)) is not None:
            self.set("label", value, {"label.shown": True, "label.text": held})

    def tag(
        self, value: object, argument: str = "tag", path: str = "tag", *, array: bool = False
    ) -> str | None:
        """Set the field at *path* to the name of the tag *value*, and return the name.

        With *array*, the field is an array, and the tag is its only one. Return None if *value* is
        not a tag.
        """
        name = self._name_of(value)
        if name is None:
            self.wrong(argument, value, "Pass a Tag, or the name of a tag.")
            return None
        if argument in ("tag", "opened"):
            self._first_tag = name
        if argument == "tag":
            self._tag = name
        self.set(argument, value, {path: (name,) if array else name})
        return name

    def screen(self, argument: str, value: object, path: str, *, several: bool = False) -> Any:
        """Set the field at *path* to what `screen_field` returns for *value*. Return it, or None."""
        fields, targets = screen_field(argument, value, path, self.problems, several=several)
        self._targets += targets
        self.set(argument, value, fields)
        return fields.get(path)

    def tags(
        self, value: object, path: str = "tags", *texts: str, argument: str = "tags"
    ) -> tuple[str, ...] | None:
        """Set the array at *path* to the names of the tags of *argument*, and return the names.

        With *texts*, *value* must be a mapping from each tag to its text, and the texts go into the
        arrays at those paths. Return None if *value* is not right.
        """
        pairs = isinstance(value, Mapping)
        items = tuple(value) if isinstance(value, Mapping | Sequence) else ()
        if isinstance(value, str) or not items or (texts and not pairs):
            what = "a mapping from each tag to its text" if texts else "a sequence of tags"
            self.wrong(argument, value, f"Pass {what}, with at least one.")
            return None
        if (found := self.names(argument, items)) is None:
            return None
        if argument == "tags":
            self._first_tag = found[0]
            self._tag = ", ".join(found)
        self.set(argument, value, {path: found})
        if texts and isinstance(value, Mapping):
            self.texts(argument, value, *texts)
        return found

    def names(
        self, argument: str, items: Sequence[object], hint: str = ""
    ) -> tuple[str, ...] | None:
        """Return the names of the tags *items* of *argument*, or report each that is no tag and return None.

        *hint* goes after such a problem.
        """
        names = [self._name_of(item) for item in items]
        for item, name in zip(items, names, strict=True):
            if not name:
                reason = f"is not a Tag or the name of a tag.{hint}"
                self.problems.append(f"{argument} has {_cut(item)}, which {reason}")
        found = tuple(name for name in names if name)
        return found if len(found) == len(items) else None

    def reported(self, *arguments: str) -> bool:
        """Return whether a problem already tells the caller to pass one of *arguments*.

        That is so for a wrong name of an argument, such as ``value=`` for ``values=``.
        """
        return any(name in self._faults.missing for name in arguments)

    def form(self, **values: object) -> tuple[str, ...] | None:
        """Return the arguments of the form that the caller used, one of `Kind.forms`.

        *values* has each argument of the forms, with None for one that the caller did not pass.
        If the arguments are not those of one form, report the problem and return None.
        """
        forms = KINDS[self.function].forms
        passed = [name for name, value in values.items() if value is not None]
        for form in forms:
            if set(form) == set(passed):
                return form
        if self.reported(*(name for form in forms for name in form)):
            return None
        choices = ", or ".join(word_list(f"{name}=" for name in form) for form in forms)
        got = f"has {word_list(f'{name}=' for name in passed)}" if passed else "has none of them"
        self.problems.append(f"Pass {choices}. This call {got}.")
        return None

    def place(
        self,
        role: object,
        *,
        size: Size | None = None,
        small: Size | None = None,
        parts: tuple[int, int] | None = (1, 1),
        spans: int | None = None,
    ) -> None:
        """Add the object with the look of *role* to the open block.

        *size* is the standard size of this call, if it depends on the arguments, such as on the
        number of states. *small* is that for a 4 inch panel and for the title bar of every panel.
        Without it, *size* is for all of them.
        `StyledObject.standard_height` and `text_height` add room for more lines. *parts* is the number of columns
        and rows of buttons in the object. The layout checks that each button is large enough for a
        finger. Pass None if the `size_warning` of the type checks that. *spans* is for an object, such
        as a line, that fills the space across its row or column. `_layout.Leaf` describes it.
        """
        common: dict[str, Any] = dict(self._common)
        name, visible = common.pop("name", None), common.pop("visible", None)
        settings, style = common.pop("settings", None), common.pop("style", None)
        font = common.pop("font", None)
        if name is not None:
            self.set("name", name, {"name": name})
        if visible is not None:
            self._visible(visible)
        if role not in (known := current_theme().known_roles(self.cls.ROLES)):
            self.wrong("role", role, role_advice(role, known))
        meant = tuple(self._faults.numbers.meant)
        obj = with_fields(self.cls("?", NO_RECT, given=self.given, meant=meant), self._defaults)
        rules = {prop.path: prop.rule for prop in self.cls.SETTINGS}
        for argument, value, fields in self._arguments:
            reasons = (word_problem(rules[p], v) for p, v in fields.items() if p in rules)
            if reason := next(filter(None, reasons), None):
                self.wrong(argument, value, reason)
            given = self.as_given(argument, value)
            obj = apply(
                obj, argument, given, lambda old, new=fields: with_fields(old, new), self.problems
            )
        if settings is not None or self._options:
            obj = self._with_settings(obj, settings)
        if (style, font, _blocks.open_font()[0]) != (None, None, None):
            obj = self._with_style(obj, style, font, str(role))
        if faults := self._faults.problems:
            # The function got None for a missing argument, and one of the faults says that it is missing.
            none = tuple(f"{name} is None. " for name in self._faults.missing)
            self.problems[:] = [
                *faults,
                *(each for each in self.problems if not each.startswith(none)),
            ]
        project = ProjectContents(self._tags, None, _blocks.is_micro(), _blocks.open_size())
        warnings: Sequence[str] = ()
        if not self.problems:
            obj = replace(obj, from_call=(obj, project))
            _, wrong_numbers, warnings = obj.in_file(project)
            self.problems += wrong_numbers
            self._check_sizes(obj, str(role))
        shapes = [is_shape for _, is_shape in obj.part_areas(NO_RECT)]
        shape, refused = any(shapes), False
        if _blocks.is_micro():
            # *obj* has only what the call sets. `Panel` checks the fonts of the theme, and `_styled`
            # replaces a frame that C-more Micro does not have.
            refused = self._check_micro(obj)
        # `Make` sets the look later, because the colors depend on the area below the object. The
        # frame and the fonts do not depend on it, so measure a copy with the look. `look` can fail
        # if an argument has a problem. Then measure the object without the look.
        styled = obj if self.problems else _styled(obj, current_theme(), str(role))
        if _blocks.is_micro() and type(obj).__name__ in IN_PARTS and not self.problems:
            # The panel checks only the parts, and they do not know the whole.
            if found := [*styled.problems(project)]:
                self.problems += found
                styled = obj
        if not refused:
            self._check_tags(obj)
        if not self.problems:
            self.warnings += warnings
        measured = self._measured(styled, project, size, small, parts or (1, 1))
        # `write_micro` compares the conditions of these objects too, so it finds what the panel finds.
        obj = with_bit_values(obj, self._tags)
        text = self._shown if isinstance(self._shown, str) else None
        if self._growing and not self.problems and (why := obj.keeps_font(project)):
            if self._growing.block is None:
                said = (
                    f'has font="grow", which changes nothing. {why} Pass a Font to change the size.'
                )
                short = f'{NAME} has font="grow", which changes nothing'
                advice = ("Remove what has no effect.",)
                self.warnings.append(Flaw(said, kind="unused", short=short, advice=advice))
            self._growing = None
        make = Make(
            None if self.problems else obj,
            object_name(self.prefix, self._first_tag or text or ""),
            current_theme(),
            str(role),
            tags=self._tags,
            circle_way=measured.circle_way,
            targets=self._targets,
            growing=self._growing,
        )
        leaf = Leaf(
            make,
            self.function,
            size=measured.size,
            least=measured.least,
            any_type=measured.any_type,
            narrower=measured.narrower,
            usual=measured.usual,
            parts=parts or (1, 1),
            inside=measured.inside,
            fault=None if self.problems else partial(_fault, styled, project),
            pressable=self.cls.PRESSABLE and parts is not None,
            text=text,
            tag=self._tag,
            name=name,
            problems=tuple(self.problems),
            spans=spans,
            shape=shape,
            refused=refused,
            warnings=tuple(self.warnings),
            condition=obj.visibility if obj.visibility.enabled else None,
            areas=None if len(shapes) == 1 or _blocks.is_micro() else styled.part_areas,
            note=styled.label_note(),
            options=Options(**common),
            # The function of `adds` and the one that calls this are between here and the user's line.
            source=_blocks.call_source(3, self.function),
        )
        _blocks.place(leaf)

    def _measured(
        self,
        styled: StyledObject,
        project: ProjectContents,
        size: Size | None,
        small: Size | None,
        parts: tuple[int, int],
    ) -> _Measured:
        """Return the size of the object *styled* on the open panel. `place` describes the arguments."""
        kind = KINDS[self.function]
        if kind.labeled and self.shows_label:
            size, small = kind.labeled
        width, height = size or kind.size
        more = 0
        in_title_bar = _blocks.in_title_bar()
        if _blocks.is_small() or in_title_bar:
            width, height = small or size or kind.small
            if in_title_bar and (size or kind.size) == BUTTON:
                width, height = SMALL_TITLE_BUTTON if _blocks.is_small() else TITLE_BUTTON
            if styled.shown_label() and not styled.COUNTS_FRAME and not _blocks.is_micro():
                # The sizes for 4 inch have the height for a thin frame only, so that more objects fit.
                more = frame_growth(styled.shown_frame())
                height = height and height + more
        columns, rows = parts
        if self._no_label and height is not None:
            bar = SMALL_LABEL_BAR if _blocks.is_small() or in_title_bar else LABEL_BAR
            height = max(height - bar, rows * TOUCH)
        checked_inside = styled.PRESSABLE and styled.PRESSED_INSIDE
        pressed, each_label = inside_of(styled), styled.for_each_label()
        if height is not None:
            height = max(each.standard_height(height, project) for each in each_label)
            if self._no_label and checked_inside and not in_title_bar:
                # On a 4 inch panel, the frame can leave too little of the lower object to press.
                height += max(0, rows * TOUCH - pressed(width or 1000, height)[1])
        ways, usual = None, 0
        circle_way = None
        least, any_type = styled.standard_width(1, project), False
        if width is not None:
            usual, width = width, styled.standard_width(width, project)
            if width > usual and not self.problems:
                ways = partial(styled.ways_narrower, usual, project)
            if more and height:
                # A frame with thick sides can leave too little width too.
                buttons = pressed(width, height)[0] if checked_inside else width
                fault = _fault(styled, project, width, height, TOUCH, gray=False)
                if buttons < columns * TOUCH or any(fault):
                    width += more // 2
            # With a known type or number of digits, the object cannot be narrower.
            narrower = Rect(0, 0, max(least - styled.spare_width(project) - 1, 1), 1000)
            any_type = least > 1 and not styled.size_problem(narrower, touch=1, project=project)
        if height is not None and not in_title_bar:
            height = max(each.text_height(height, width, project) for each in each_label)
        if styled.is_round() and height is not None and not self.problems:
            # The layout reports a size that is not allowed.
            sides = (self._common.get("width"), self._common.get("height"))
            wide, high = (side if is_whole(side, 1) else None for side in sides)
            if in_title_bar:
                high = height
                if not _blocks.is_micro():
                    # The title bar decides the height, so the circle cannot become larger.
                    circle_way = (
                        f"Use a shorter text or a smaller font, or pass {styled.flat_look()}"
                    )
            standard, asked = (width, height), (wide, high)
            width, height = styled.round_size(standard, asked, project, fixed=in_title_bar)
        inside = pressed if checked_inside and not self.problems else None
        return _Measured((width, height), least, any_type, ways, usual, inside, circle_way)

    def _check_tags(self, obj: StyledObject) -> None:
        """Report each tag that is wrong, and each tag that *obj* needs and does not have.

        `tag_problems` says which tags are wrong. If the panel has no ``tags=``, a name that it does not know
        is not wrong, because `write_ea9` can get the tag.

        If this call has another problem, *obj* is not complete. Then only the tags that it has are checked,
        because no other setting changes them. `pycmore.ea9.build` calls `StyledObject.problems` for a
        complete object when the screen closes.
        """
        complete = not self.problems
        if not complete and _blocks.is_micro():
            # The caller has to remove these settings, so their tags do not matter.
            obj = without_refused(obj, refusals(obj, in_call=True))
        whole = self._panel_tags.listed is not None

        def said(path: str) -> str:
            return obj.argument_at(path) or self._said(path)

        self.problems.extend(tag_problems(obj, self._tags, said, whole=whole))
        if not complete:
            return
        for path, switch, types in obj.missing_tags():
            what, add = f"{path} is None.", types.choose
            if switch is not None:
                what = f"settings[{switch!r}] is {_cut(self.setting(switch))}. It needs a tag."
                add = f"Add {path!r} to settings. {types.choose}"
            if path == "visibility.tag":
                add = "Leave it out, and pass visible= instead."
            self.problems.append(f"{what} {add}")
        self.problems.extend(comparison_problems(obj, self._tags, self._said))

    def _said(self, path: str) -> str:
        """Return what the caller wrote for the field at *path*, such as `lamp`."""
        path = path.partition("[")[0]
        if path not in self._decided:
            return self._names.get(path, f"settings[{path!r}]")
        argument, _ = self._decided[path]
        last = path.rpartition(".")[2]
        return f"{argument}.{last}" if last in ("condition", "value") else argument

    def _check_micro(self, obj: StyledObject) -> bool:
        """Report what C-more Micro does not have, with the argument that sets it.

        Return True if it does not have the type.
        """
        for refusal in refusals(obj, in_call=True):
            path = refusal.path
            if path is None:
                # The caller has to remove the object, so its other problems do not matter.
                self.problems[:] = [str(refusal)]
                return True
            if path in self._decided:
                refusal = replace(refusal, path=self._decided[path][1])
            elif path in self._names:
                value = self.setting(OPTION_OF.get(path, path), refusal.value)
                refusal = replace(refusal, path=self._names[path], value=value)
            # An option with two fields, such as `press_delay`, gives the same sentence twice.
            if str(refusal) not in self.problems:
                self.problems.append(str(refusal))
        return False

    def _visible(self, visible: object) -> None:
        """Set the condition of `visible=`."""
        condition = visible if isinstance(visible, When) else When(visible, "==", 1)
        name = self._name_of(condition.tag)
        comparison = condition.comparison
        reasons = []
        if name is None:
            reasons.append("Pass a tag, or a condition such as when('Step', '>=', 3).")
        if not isinstance(comparison, str) or comparison not in COMPARISONS:
            reasons.append(f"The comparison must be one of {', '.join(COMPARISONS)}.")
        value: Any = condition.value
        if problem := NUMBER.check(value):
            reasons.append(f"The value is {_cut(value)}. {problem}")
        for reason in reasons:
            self.wrong("visible", visible, reason)
        if reasons:
            return
        fields: dict[str, Any] = {
            "visibility.enabled": True,
            "visibility.tag": name,
            "visibility.condition": COMPARISONS[comparison],
            "visibility.value": condition.value,
            "visibility.bit": condition is not visible,
            "visibility.from_when": condition is visible,
        }
        self.set("visible", visible, fields)

    def _with_settings(self, obj: StyledObject, settings: object) -> StyledObject:
        """Return *obj* with the options and the fields of `settings=`, or report why they do not fit."""
        given = [(name, name, value) for name, value in self._options.items()]
        if isinstance(settings, Mapping):
            given += [(f"settings[{_cut(name)}]", name, value) for name, value in settings.items()]
        elif settings is not None:
            example = '{"locked": True}'
            self.wrong("settings", settings, f"Pass a mapping of paths to values, as {example}.")
        props = {prop.path: prop for prop in self.cls.SETTINGS}
        rules = {path: prop.rule for path, prop in props.items()}
        known = KINDS[self.function].settings(self.cls)
        fields: dict[str, Any] = {}
        for where, name, value in given:
            if name in self._refused_settings:
                continue
            count, passed = len(self.problems), value
            paths = [prop.path for prop in known[name].props] if name in known else [name]
            decided = next((self._decided[path] for path in paths if path in self._decided), None)
            if where != name and name in self._options:
                decided = (name, name)
            if name == "name":
                self.problems.append(f"{where} has no effect. Pass name= instead.")
            elif decided is not None:
                argument, instead = decided
                if _blocks.is_micro() and (why := missing(self.cls, paths[0])):
                    # C-more Micro can lack *instead* too, such as the tag of a box.
                    self.wrong(where, value, why)
                    continue
                advice = f"Use {instead}= instead."
                if paths == ["label.shown"]:
                    advice = 'Pass "" as the label for an object without a label.'
                self.problems.append(f"{where} sets a field that {argument}= decides. {advice}")
            elif name not in known:
                self.problems.append(f"{where} is not a setting. {self._advice(name)}")
            else:
                rule = known[name].rule
                if _is_text(rule):
                    value = _with_line_breaks(value)
                elif isinstance(single(rule), TagRef):
                    value = self._with_names(value)
                unset = value is None and rule.unset is None
                if not unset and (problem := rule.check(value) or word_problem(rule, value)):
                    self.problems.append(_refused(where, passed, problem))
                for font in _fonts(value) if len(self.problems) == count else ():
                    if problem := panel_fonts(_blocks.is_micro()).missing(font):
                        self.problems.append(f"{where} is not valid. {problem}")
                        break
                if len(self.problems) == count:
                    value = self._frame(value) if name == "frame" and not unset else value
                    fields |= known[name].fields(value)
                    self._names |= dict.fromkeys(paths, where)
        if self.problems:
            # The checks of several values together wait until each value is right.
            with contextlib.suppress(ValueError):
                obj = with_fields(obj, fields)
            return obj
        try:
            changed = with_fields(obj, fields)
        except ValueError as error:
            # The values do not fit together, or not with the arguments.
            path, problem = getattr(error, "path", None), getattr(error, "problem", str(error))
            if path is None:
                self.wrong("settings", settings, problem)
            elif path in fields:
                self.wrong(self._names[path], fields[path], problem)
            else:
                self.problems.append(f"With these settings, {path} does not fit. {problem}")
            return obj
        if _blocks.is_micro() and any(refusals(changed, in_call=True)):
            return changed  # `place` reports what C-more Micro does not have.
        # The theme sets what the caller left open, such as the columns of an alarm list.
        reasons = current_theme().style(changed, self.cls.ROLES[0]).ignored()
        for path, value in fields.items():
            reason = reason_for(path, reasons)
            if reason is not None and changed.asks_for(props[path], value):
                problem = f"{self._names[path]} has no effect, because {reason}"
                if problem not in self.problems:  # The two fields of an option give the same one.
                    self.problems.append(problem)
                continue
            if path == "password" and (problem := changed.password_problem()):
                self.wrong("settings['password']", value, problem)
                continue
            switch = _switch(path, rules)
            if switch is not None and get_field(changed, switch) is not True:
                if _blocks.is_micro() and missing(self.cls, switch):
                    self.wrong(self._names[path], value, missing(self.cls, path) or "Leave it out.")
                    continue
                reason = f"{switch} is not on. Add {switch!r}: True to settings."
                if (option := OPTION_OF.get(switch)) in known:
                    reason = f"{option} is not set. Pass {option}= too."
                self.problems.append(f"{self._names[path]} has no effect, because {reason}")
        return changed

    def _with_style(
        self, obj: StyledObject, style: object, own_font: object, role: str
    ) -> StyledObject:
        """Return *obj* with what `style=` and `font=` set and `settings=` leaves open.

        Without a font of its own, *obj* gets the one of the innermost block that has one.
        """
        given = "font" if style is None else "style"
        if not isinstance(style, Style | None):
            self.wrong("style", style, 'Pass a Style, such as Style(frame="simple").')
            style = None
        if problem := font_problem(own_font, micro=_blocks.is_micro()):
            self.problems.append(problem)
        style = style or Style()
        for name, font in (("style.font", style.font), ("style.label_font", style.label_font)):
            if font and (problem := panel_fonts(_blocks.is_micro()).missing(font)):
                self.problems.append(f"{name} is not valid. {problem}")
        if self.problems:
            return obj
        theme = current_theme()
        reasons, look = theme.style(obj, role).ignored(), obj.look(theme, role)
        paths = [path for path in look if reason_for(path, reasons) is None]
        fonts = _font_paths(obj, role)
        font: Any = own_font or style.font
        found = {
            "frame": (style.frame, [path for path in paths if path == "frame"]),
            "setting for a font": (font, fonts),
            "label": (style.label_font, ["label.font"] if obj.shown_label() else []),
        }
        wanted = {what: places for what, (value, places) in found.items() if value is not None}
        if wanted and not any(wanted.values()):
            lacks = word_list(f"no {what}" for what in wanted)
            text = f"has {given}=, which changes nothing. It has {lacks}."
            short = f"{NAME} has {given}=, which changes nothing, because it has {lacks}"
            advice = ("Remove what has no effect.",)
            self.warnings.append(Flaw(text, kind="unused", short=short, advice=advice))
        block = None
        if font is None:
            font, block = _blocks.open_font()
        if font == GROW:
            names, growing = _theme_fonts(obj, role), {}
            for path in fonts:
                if path in names and get_field(obj, path) is None:
                    growing[names[path]] = (*growing.get(names[path], ()), path)
            self._growing = Growing(block, growing)
            font = None
        found["setting for a font"] = (font, fonts)
        fields: dict[str, Any] = {
            path: self._frame(value) if path == "frame" else value
            for value, places in found.values()
            for path in places
            if value is not None and get_field(obj, path) is None
        }
        # An object with an array of fonts gets the font for each entry.
        fields |= {
            path: (fields[path],) * len(look[path])
            for path in fonts
            if path in fields and isinstance(look[path], tuple)
        }
        if _blocks.is_micro():
            fields = {path: visible_font(self.cls, path, value) for path, value in fields.items()}
        return with_fields(obj, fields)

    def _check_sizes(self, obj: StyledObject, role: str) -> None:
        """Warn about a font of ``settings=`` or ``style=`` that is smaller than the theme allows."""
        theme = current_theme()
        # A text that is not there, such as those in the table of a `recipe_table_button`, counts as a label.
        names = _theme_fonts(obj, role)
        small: dict[str, list[int]] = {}
        for prop in obj.SETTINGS:
            fonts = _fonts(get_field(obj, prop.path))
            if fonts and (prop.path != "label.font" or obj.shown_label()):
                name = names.get(prop.path, "label_font")
                if (size := min(font.size for font in fonts)) < least_size(theme, name):
                    small.setdefault(LIMITS[name], []).append(size)
        found, lower, place = [], [], ""
        for limit, sizes in sorted(small.items()):
            place = panel_context().file.place(limit)
            found.append(
                f"a font of {min(sizes)} points, below the {limit} of {getattr(theme, limit)}{place}"
            )
            lower.append(f"{limit} to {min(sizes)}")
        if not found:
            return
        says = f"has {', and '.join(found)}"
        text = Flaw(
            f"{says}. Use a larger font, or set {' and '.join(lower)} in the theme.",
            kind="text",
            short=f"{NAME} {says}",
            advice=("Use a larger font, or a lower limit in the theme.",),
        )
        if len(small) == 1:
            ((limit, sizes),) = small.items()
            text = text.but(
                text,
                what=f"objects have a font below the {limit} of {getattr(theme, limit)}{place}",
                detail=f"{min(sizes)} points",
                advice=(f"Use a larger font, or a lower {limit} in the theme.",),
            )
        self.warnings.append(text)

    def _frame(self, value: object) -> Frame:
        """Return the frame *value*, or the nearest one that the panel has, with a warning."""
        frame = FRAME.held(value)
        near = nearest_frame(frame, self.cls) if _blocks.is_micro() else frame
        if near != frame:
            text = (
                f"has the frame {shown(frame)}. On a C-more Micro, a {self.function} cannot have that "
                f"frame, so it gets the nearest one, {shown(near)}."
            )
            short = f"{NAME} cannot have the frame {shown(frame)} on a C-more Micro, so it gets {shown(near)}"
            self.warnings.append(Flaw(text, kind="look", short=short))
        return near

    def _with_names(self, value: object) -> object:
        """Return *value* with the name of each `Tag` in it."""
        if isinstance(value, tuple):
            return tuple(self._with_names(part) for part in value)
        return self._name_of(value) if isinstance(value, Tag) else value

    def _advice(self, path: object) -> str:
        """Return what to pass instead of *path*, which is not the path of a setting."""
        kind = KINDS[self.function]
        paths = [name for name in kind.settings(self.cls) if name != "name"]
        if (option := OPTION_OF.get(path)) in paths:
            if option not in kind.arguments:
                return f"Use {option!r} instead."
            return f"Use {option}= instead, or {option!r} in settings."
        if known := [p for p in OPTIONS.get(str(path), ()) if p in paths]:
            return f"Use {known[-1]!r} instead."
        if self.other_type and any(path in kind.settings(cls) for cls in kind.classes):
            return self.other_type
        if path == "rect":
            ways = [f"{way}=" for way in ("width", "height", "at") if _has(kind, way)]
            return f"The layout sets the rectangle. Use {word_list(ways, ' or ')}."
        if isinstance(path, str) and path in self.cls.groups():
            inside = ", ".join(repr(p) for p in paths if p.startswith(f"{path}."))
            return f"It is a group of settings. Set one of {inside}."
        words = path if isinstance(path, str) else ""
        close = difflib.get_close_matches(words, paths, n=3)
        # The last part of the path can be right without its group, as in `text_blink`.
        last = words.rpartition(".")[2]
        ends = {p.rpartition(".")[2] for p in paths}
        for end in difflib.get_close_matches(last, ends, n=1, cutoff=0.8):
            close += [p for p in paths if p.rpartition(".")[2] == end and p not in close]
        if close:
            return f"Did you mean {' or '.join(map(repr, close))}?"
        return (
            f'"Screen settings API" in the docs of pycmore lists the settings of {self.function}.'
        )


def name_words(text: str) -> str:
    """Return *text* with one ``_`` in place of the characters that no name of pycmore has."""
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")


def object_name(prefix: str, text: str) -> str:
    """Return the name of an object without ``name=``. *text* is its text or its tag."""
    return f"{prefix}_{name_words(text)}"[:NAME_LENGTH].rstrip("_")


def _pressed(objects: Sequence[StyledObject], width: int, height: int) -> tuple[int, int]:
    """Return the size that the lowest of *objects* leaves for its buttons if each is *width* x *height* pixels."""
    boxes = (obj.pressed_box(Rect(0, 0, width, height)) for obj in objects)
    box = min(boxes, key=lambda box: box.height)
    return box.width, box.height


def inside_of(styled: StyledObject) -> Callable[[int, int], tuple[int, int]]:
    """Return the function that `Leaf.inside` describes, for the object *styled* on the open panel."""
    # The sides of a frame are thinner on a C-more Micro. A type such as a picture has no frame to replace.
    frame = drawn_frame(styled.shown_frame(), micro=_blocks.is_micro())
    framed = styled if frame == styled.shown_frame() else replace(styled, frame=frame)
    return partial(_pressed, framed.for_each_label())


def _fault(
    obj: StyledObject,
    project: ProjectContents,
    width: int,
    height: int,
    touch: int,
    *,
    gray: bool = True,
) -> tuple[str | None, str | None]:
    """Return the `size_problem` and the `size_warning` of *obj* at *width* x *height* pixels.

    If only the label of a later language causes the problem, the object works in the first one. So that is a warning.
    If *gray* is False, or if there is a problem, leave out the `gray_flaw`.
    """
    rect = Rect(0, 0, width, height)
    problem = obj.size_problem(rect, touch=touch, project=project)
    obj = replace(obj, ea9=project.panel.ea9 and gray and not problem)
    first, *others = obj.for_each_label()
    flaw = first.size_warning(rect, touch=touch)
    for each in () if problem else others:
        if flaw:
            break
        if text := each.size_problem(rect, touch=touch, project=project):
            short = f"{NAME} is {width} x {height}, and that is too small for its label in a later language"
            advice = ("Make it larger, or use a shorter text or a smaller font.",)
            flaw = Flaw(text, kind="text", short=short, advice=advice)
        else:
            flaw = each.size_warning(rect, touch=touch)
    return problem and obj.about_room(problem), flaw and obj.about_room(flaw)


def _switch(path: str, rules: Mapping[str, Rule]) -> str | None:
    """Return the path of the setting that turns the setting at *path* on, or None.

    That is `enabled` or `shown` of its group. For a tag that an option needs it is the option.
    """
    if len(OPTIONS.get(OPTION_OF.get(path, ""), ())) > 1:
        return None  # The entry in `OPTIONS` sets the flag too.
    group, _, _ = path.rpartition(".")
    switches = [f"{group}.enabled", f"{group}.shown"] if group else []
    rule = single(rules[path])
    if isinstance(rule, TagRef) and isinstance(rule.needed, str):
        if isinstance(rules[rule.needed], Flag):
            switches.append(rule.needed)
    return next((s for s in switches if s in rules and s != path), None)


def _fonts(value: object) -> tuple[Font, ...]:
    """Return the fonts in *value*, which is a font, an array of them, or something else."""
    values = value if isinstance(value, tuple) else (value,)
    return tuple(item for item in values if isinstance(item, Font))


def _is_text(rule: Rule) -> bool:
    return isinstance(single(rule), Text | LanguageText)


def _with_line_breaks(value: object) -> object:
    if isinstance(value, tuple):
        return tuple(_with_line_breaks(part) for part in value)
    return _written(value) if isinstance(value, str) else value
