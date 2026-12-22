"""Build the screens of a panel with ``with`` blocks and one line for each object::

    with panel(PANEL_7IN) as hmi:
        for n in (1, 2):
            with screen(n, f"Pump {n}"):
                with row():
                    button("Start", tag=f"Pump{n}_Start", role="start")
                    lamp("Running", tag=f"Pump{n}_Run")
                    numeric_display("Flow, l/min", tag=f"Pump{n}_Flow")
                numeric_entry("Speed, rpm", tag=f"Pump{n}_Speed", limits=(0, 1800))
                with row():
                    screen_button("Pump 1", to=1)
                    screen_button("Pump 2", to=2)

    hmi.screens  # a tuple of `pycmore.ea9.objects.Screen`

You choose no color, font or position. The theme of the panel sets the colors and fonts of
each role. `row`, `column`, `grid` and `spacer` place the objects. `pycmore.ea9._layout`
describes the rules. The functions that add an object, and `row`, `column` and `grid`, also
accept these options: ``width=``, ``height=``, ``grow=``, ``at=``, ``horizontal=``,
``vertical=`` and ``on_top=``.

Each screen gets the page color of the theme behind all objects, and a title bar across its
top. You place your objects in the area below the bar. On a screen with a title bar, ``at=``
counts from the lower edge of the bar.

In every text you can write ``\\n`` for a new line. The project file holds it as ``\\r\\n``,
so it counts as two characters toward the limit of the text.

Each object gets a name from its kind and its text, such as ``PB_Start``. Pass ``name=`` to
choose it. To change another setting of an object, use `dataclasses.replace` on
``hmi.screens``.

A screen with a problem raises `LayoutError` when its block closes. The error lists every
problem, with the line of your code.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, TypedDict, TypeVar, Unpack

from . import _layout
from ._layout import PANEL_7IN, LayoutError, PanelSize, column, grid, row, spacer
from ._rect import Rect
from ._schema import LAST_SCREEN, MAX_DIGITS, ButtonAction
from ._values import shown, surrogate_problem
from .objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    Label,
    LabelPosition,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    Screen,
    ScreenObject,
    StaticText,
    StyledObject,
)
from .themes import CLASSIC, PLANT_DARK, PLANT_LIGHT, PLANT_LIGHT_PLAIN_BUTTONS, Theme

__all__ = [
    "CLASSIC",
    "PANEL_7IN",
    "PLANT_DARK",
    "PLANT_LIGHT",
    "PLANT_LIGHT_PLAIN_BUTTONS",
    "ButtonAction",
    "LayoutError",
    "PanelSize",
    "Theme",
    "button",
    "column",
    "grid",
    "lamp",
    "numeric_display",
    "numeric_entry",
    "panel",
    "row",
    "screen",
    "screen_button",
    "spacer",
    "text",
]

#: The standard width and height of each kind of object. A text has no standard width.
SIZES: dict[str, tuple[int | None, int]] = {
    "button": (160, 80),
    "lamp": (160, 80),
    "numeric_display": (200, 96),
    "numeric_entry": (200, 96),
    "screen_button": (160, 80),
    "text": (None, 32),
}
#: The height of the title bar of a screen, in pixels.
TITLE_HEIGHT = 52
_NAME_LENGTH = 40  # The longest name that the editor allows.
_PREFIXES = {
    "button": "PB",
    "lamp": "IL",
    "numeric_display": "ND",
    "numeric_entry": "NE",
    "screen_button": "SB",
    "text": "ST",
}
_WITHOUT_TAG = ("screen_button", "text")
_PAGE_NAME = "ST_Page"
_TITLE_NAME = "ST_Title"
# The editor may show a text of its own for a text that is not set.
_BLANK = " "
_NO_RECT = Rect(0, 0, 1, 1)
# An argument as the caller wrote it, and the fields of the dataclass that it sets.
_Argument = tuple[str, object, dict[str, Any]]


class _Options(TypedDict, total=False):
    """The options that place an object. `pycmore.ea9._layout` describes them."""

    width: int | None
    height: int | None
    grow: int | None
    at: tuple[int, int, int, int] | None
    horizontal: str | None
    vertical: str | None
    on_top: bool


@dataclass(frozen=True)
class _Make:
    """An object that waits for its rectangle and its name."""

    obj: ScreenObject | None  # None if the arguments have a problem.
    stem: str

    def __call__(self, rect: Rect) -> ScreenObject:
        assert isinstance(self.obj, StyledObject)
        return replace(self.obj, rect=rect)


class _Panel:
    """The block of a panel."""

    def __init__(self, block: Any) -> None:
        self._block = block

    @property
    def screens(self) -> tuple[Screen, ...]:
        """The screens whose `screen` block closed without an error."""
        return self._block.screens

    def __enter__(self) -> _Panel:
        self._block.__enter__()
        return self

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._block.__exit__(kind, error, traceback)


def panel(
    size: PanelSize,
    theme: Theme = PLANT_LIGHT,
    *,
    gap: int = _layout.GAP,
    padding: int | tuple[int, int] = _layout.SCREEN_PADDING,
) -> _Panel:
    """Collect the screens of a panel of *size* with the colors and fonts of *theme*.

    *gap* is the space between two neighbors. *padding* is the space inside the edges of the
    area below the title bar.

    Raises:
        LayoutError: a value is not allowed.
    """
    if not isinstance(theme, Theme):
        source = _layout._source(1, "panel")
        raise LayoutError([f"panel() at {source} has theme={shown(theme)}. Pass a Theme."])
    return _Panel(_layout.panel(size, gap=gap, padding=padding, context=theme, depth=2))


def _theme() -> Theme:
    found = _layout.context()
    # Outside a panel, the layout function that follows raises.
    return found if isinstance(found, Theme) else PLANT_LIGHT


def _static(name: str, value: str, role: str, theme: Theme, width: int, height: int) -> StaticText:
    """Return a text of the screen itself, at the top of the panel."""
    rect = Rect(0, 0, width, height)
    return theme.style(StaticText(name, rect, content=Caption(text=value)), role)


def screen(
    number: int,
    title: str = "",
    *,
    title_bar: bool = True,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
) -> _layout._Screen:
    """Collect the objects of one screen.

    The title bar shows *title* across the top of the screen. ``title_bar=False`` leaves the
    bar out. *gap* and *padding* replace those of the panel for this screen.

    Raises:
        LayoutError: when the block closes, if the screen has a problem.
    """
    problems: list[str] = []
    if type(title_bar) is not bool:
        problems.append(_wrong("title_bar", title_bar, "Pass True or False."))
        title_bar = True
    title = _check_screen(number, title, title_bar, problems)

    def finish(
        number: int, title: str, placed: tuple[_layout.Placed, ...], size: PanelSize
    ) -> Screen:
        theme = _theme()
        behind = [_static(_PAGE_NAME, _BLANK, "page", theme, size.width, size.height)]
        if title_bar:
            bar = _static(_TITLE_NAME, title or _BLANK, "title", theme, size.width, TITLE_HEIGHT)
            behind.append(bar)
        return Screen(number, title, (*behind, *_objects(placed, [o.name for o in behind])))

    return _layout.screen(
        number,
        title,
        gap=gap,
        padding=padding,
        top=TITLE_HEIGHT if title_bar else 0,
        reserved=(_PAGE_NAME, _TITLE_NAME) if title_bar else (_PAGE_NAME,),
        problems=problems,
        finish=finish,
        depth=2,
    )


_Held = TypeVar(
    "_Held",
    Screen,
    PushButton,
    IndicatorLight,
    NumericEntry,
    NumericDisplay,
    ChangeScreen,
    StaticText,
)


# Every error about an argument goes through `_wrong`, and every error of a dataclass goes
# through `_apply`. Both name the argument as the caller wrote it.


def _cut(value: object) -> str:
    text = shown(value)
    return text if len(text) <= 40 else text[:40] + "..."


def _wrong(argument: str, value: object, reason: str) -> str:
    return f"{argument} is {_cut(value)}. {reason}"


def _apply(obj: _Held, argument: _Argument, problems: list[str]) -> _Held:
    """Return *obj* with the fields of *argument*, or add why they do not fit to *problems*."""
    name, value, fields = argument
    try:
        return replace(obj, **fields)
    except (TypeError, ValueError, OverflowError) as error:
        reason = getattr(error, "problem", str(error))
        if "characters" in reason and isinstance(value, str) and "\n" in value:
            reason += " A line break counts as two characters."
        problems.append(_wrong(name, value, reason))
        return obj


def _written(value: str) -> str:
    """Return *value* with each line break as the editor writes it."""
    return re.sub(r"\r\n|\r|\n", "\r\n", value)


def _string(argument: str, value: object, problems: list[str]) -> str | None:
    """Return the text of *argument* as the project holds it, or None if it is not a string."""
    if isinstance(value, str):
        return _written(value)
    problems.append(_wrong(argument, value, "Pass a string."))
    return None


def _check_screen(number: object, title: object, title_bar: bool, problems: list[str]) -> str:
    """Add to *problems* what a screen of the project cannot hold. Return the title to write."""
    held = _string("title", title, problems)
    screen = Screen(1, "")
    # `_layout` reports a number that is below 1 or is not a whole number.
    if type(number) is int and number > LAST_SCREEN:
        problems.append(_wrong("number", number, f"It must be 1 to {LAST_SCREEN}."))
    if held is None:
        return ""
    if reason := surrogate_problem(held):
        problems.append(_wrong("title", title, reason))
        return held
    before = len(problems)
    _apply(screen, ("title", title, {"title": held}), problems)
    if title_bar and len(problems) == before:
        bar = StaticText(_TITLE_NAME, _NO_RECT)
        content = Caption(text=held or _BLANK)
        _apply(bar, ("title", title, {"content": content}), problems)
    return held


def _objects(placed: tuple[_layout.Placed, ...], behind: list[str]) -> list[ScreenObject]:
    """Return the named objects of *placed*, in the order that C-more draws them.

    *behind* is the names that the screen has already used.
    """
    taken = {name.casefold() for name in behind}
    leaves = [item for item in placed if isinstance(item.node, _layout.Leaf)]
    for item in leaves:
        assert isinstance(item.node, _layout.Leaf)
        if item.node.name is not None:
            taken.add(item.node.name.casefold())
    made: dict[int, ScreenObject] = {}
    # The names follow the order of the calls, so that the same code gives the same names.
    for item in leaves:
        assert isinstance(item.node, _layout.Leaf) and isinstance(item.node.make, _Make)
        obj = item.node.make(item.rect)
        if item.node.name is None:
            obj = replace(obj, name=_free_name(item.node.make.stem, taken))
        made[id(item)] = obj
    return [made[id(item)] for item in _layout.drawing_order(placed) if id(item) in made]


def _free_name(stem: str, taken: set[str]) -> str:
    """Return *stem*, or *stem* with a number, that *taken* does not have, and add it."""
    name, number = stem, 1
    while name.casefold() in taken:
        number += 1
        end = f"_{number}"
        name = stem[: _NAME_LENGTH - len(end)].rstrip("_") + end
    taken.add(name.casefold())
    return name


def _stem(kind: str, value: object) -> str:
    words = re.sub(r"[^A-Za-z0-9]+", "_", value if isinstance(value, str) else "").strip("_")
    return f"{_PREFIXES[kind]}_{words}"[:_NAME_LENGTH].rstrip("_")


def _tag_name(tag: object, problems: list[str]) -> str | None:
    if isinstance(tag, str):
        return tag
    name = getattr(tag, "name", None)
    if isinstance(name, str):
        return name
    problems.append(_wrong("tag", tag, "Pass the name of a tag, or an object with a name."))
    return None


def _add(
    kind: str,
    cls: type[StyledObject],
    shown: object,
    role: str,
    name: str | None,
    options: _Options,
    tag: object,
    arguments: list[_Argument],
    problems: list[str],
) -> None:
    """Add the object of one call to the open block, or the problems of its arguments.

    *tag* is None for a kind of `_WITHOUT_TAG`.
    """
    unknown = sorted(set(options) - set(_Options.__annotations__))
    if unknown:
        raise TypeError(f"{kind}() got an unexpected keyword argument {unknown[0]!r}.")
    tag_name = None if kind in _WITHOUT_TAG else _tag_name(tag, problems)
    if tag_name is not None:
        arguments = [*arguments, ("tag", tag, {"tag": tag_name})]
    if name is not None:
        arguments = [*arguments, ("name", name, {"name": name})]
    obj: Any = cls("?", _NO_RECT)
    for argument in arguments:
        obj = _apply(obj, argument, problems)
    if role in cls.ROLES:
        obj = _theme().style(obj, role)
    else:
        problems.append(_wrong("role", role, f"Pass one of {', '.join(cls.ROLES)}."))
    _layout.place(
        _Make(None if problems else obj, _stem(kind, shown)),
        kind=kind,
        size=SIZES[kind],
        pressable=cls in (PushButton, NumericEntry, ChangeScreen),
        text=shown if isinstance(shown, str) else None,
        tag=tag_name,
        name=name,
        problems=tuple(problems),
        depth=2,
        **options,
    )


def _label(value: object, problems: list[str]) -> list[_Argument]:
    """Return the argument that sets the label above a control to *value*."""
    held = _string("label", value, problems)
    if held is None:
        return []
    return [("label", value, {"label": Label(shown=True, text=held, position=LabelPosition.TOP)})]


def button(
    text: str,
    *,
    tag: object,
    on: str | None = None,
    role: str = "neutral",
    action: ButtonAction = ButtonAction.MOMENTARY_ON,
    name: str | None = None,
    **options: Unpack[_Options],
) -> None:
    """Add a push button that changes a discrete tag.

    The panel shows *text* while the tag is off, and *on* while the tag is on. Without *on*, it
    shows *text* in both states.

    By default, the tag is on while the operator presses the button. The editor's own default
    is Toggle. Pass ``action=ButtonAction.TOGGLE`` for it. *tag* is the name of a tag, or an
    object with a `name`. *role* is ``neutral``, ``start``, ``stop``, ``reset`` or ``run``.
    """
    problems: list[str] = []
    arguments: list[_Argument] = []
    held = _string("text", text, problems)
    if held is not None:
        caption = Caption(text=held)
        arguments.append(("text", text, {"off": caption, "on": caption}))
    if on is not None and (held := _string("on", on, problems)) is not None:
        arguments.append(("on", on, {"on": Caption(text=held)}))
    if isinstance(action, ButtonAction):
        arguments.append(("action", action, {"action": action}))
    else:
        problems.append(_wrong("action", action, "Pass a ButtonAction."))
    _add("button", PushButton, text, role, name, options, tag, arguments, problems)


def lamp(
    label: str,
    *,
    tag: object,
    on: str = "ON",
    off: str = "OFF",
    role: str = "run",
    name: str | None = None,
    **options: Unpack[_Options],
) -> None:
    """Add a lamp that shows a discrete tag, with *label* above it.

    The lamp shows *on* or *off*. *role* is ``run``, ``warning`` or ``fault``. It sets the
    color of the lamp while the tag is on.
    """
    problems: list[str] = []
    arguments = _label(label, problems)
    for argument, value in (("on", on), ("off", off)):
        if (held := _string(argument, value, problems)) is not None:
            arguments.append((argument, value, {argument: Caption(text=held)}))
    _add("lamp", IndicatorLight, label, role, name, options, tag, arguments, problems)


def _is_number(value: object) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, int) and not isinstance(value, bool)


def _number_arguments(
    limits: object, digits: object, decimals: object, problems: list[str]
) -> list[_Argument]:
    """Return the arguments that set the digits of a number, and the limits of an entry."""
    most = f"The most is {MAX_DIGITS}."
    if not (isinstance(decimals, int) and not isinstance(decimals, bool) and decimals >= 0):
        problems.append(_wrong("decimals", decimals, "Use a whole number of 0 or more."))
        return []
    if digits is not None and not (
        isinstance(digits, int) and not isinstance(digits, bool) and digits >= 1
    ):
        problems.append(_wrong("digits", digits, "Use a whole number of 1 or more."))
        return []
    for argument, value in (("digits", digits), ("decimals", decimals)):
        if value is not None and value > MAX_DIGITS:
            problems.append(_wrong(argument, value, most))
            return []
    if digits is not None and decimals > digits:
        reason = f"It must be at most digits, which is {digits}."
        problems.append(_wrong("decimals", decimals, reason))
        return []
    needed, bounds = None, None
    if limits is not None:
        if not (
            isinstance(limits, Sequence)
            and len(limits) == 2
            and all(_is_number(limit) for limit in limits)
            and limits[0] < limits[1]
        ):
            reason = "Pass (lowest, highest), two numbers with the lowest first."
            problems.append(_wrong("limits", limits, reason))
            return []
        if any(abs(limit) >= 10**MAX_DIGITS for limit in limits):
            problems.append(
                _wrong(
                    "limits",
                    limits,
                    f"These limits need more digits than an entry can have. {most}",
                )
            )
            return []
        for limit in limits:
            if round(limit, decimals) != limit:
                problems.append(
                    f"limits has {limit!r}, and decimals is {decimals}. Raise decimals, or "
                    "round the limit."
                )
                return []
        bounds = Range(enabled=True, minimum=limits[0], maximum=limits[1])
        needed = max(len(str(int(abs(limit)))) for limit in limits) + decimals
        if needed > MAX_DIGITS:
            reason = f"With decimals={decimals}, the entry needs {needed} digits. {most}"
            problems.append(_wrong("limits", limits, reason))
            return []
        if digits is not None and digits < needed:
            problems.append(f"digits is {digits}. The limits need {needed} digits.")
    total = digits if digits is not None else needed
    if total is None and decimals >= (NumericEntry.total_digits or 0):
        total = decimals + 1
        if total > MAX_DIGITS:
            reason = f"The number then needs {total} digits. {most}"
            problems.append(_wrong("decimals", decimals, reason))
            return []
    arguments: list[_Argument] = []
    # The total comes first, because a dataclass holds no more decimals than digits.
    if total is not None:
        arguments.append(("digits", digits, {"total_digits": total}))
    if decimals:
        arguments.append(("decimals", decimals, {"fractional_digits": decimals}))
    if bounds is not None:
        arguments.append(("limits", limits, {"range": bounds}))
    return arguments


def _suffix(value: object, problems: list[str]) -> list[_Argument]:
    """Return the argument that sets the text after a number to *value*."""
    if value == "":
        problems.append('suffix is "", which shows nothing. Leave suffix out.')
    elif value is not None and (held := _string("suffix", value, problems)) is not None:
        return [("suffix", value, {"suffix": held})]
    return []


def numeric_entry(
    label: str,
    *,
    tag: object,
    limits: tuple[float, float] | None = None,
    digits: int | None = None,
    decimals: int = 0,
    suffix: str | None = None,
    name: str | None = None,
    **options: Unpack[_Options],
) -> None:
    """Add a number that the operator can change, with *label* above it.

    *limits* is the lowest and the highest number that the operator can enter. *decimals* is
    the number of digits after the point, and *digits* the number of all digits. If you give
    no *digits*, the entry has as many as the limits and the decimals need. Without limits it
    has 4, or one more than *decimals* if that is larger. An entry has at most 11 digits.
    *suffix* follows the number, such as a unit. The data type of the tag can allow fewer
    digits, and then `write_ea9` refuses the project.
    """
    problems: list[str] = []
    arguments = _number_arguments(limits, digits, decimals, problems)
    arguments += _label(label, problems)
    arguments += _suffix(suffix, problems)
    _add("numeric_entry", NumericEntry, label, "setpoint", name, options, tag, arguments, problems)


def numeric_display(
    label: str,
    *,
    tag: object,
    digits: int | None = None,
    decimals: int = 0,
    suffix: str | None = None,
    name: str | None = None,
    **options: Unpack[_Options],
) -> None:
    """Add a number that the operator can only read, with *label* above it.

    *decimals* is the number of digits after the point, and *digits* the number of all digits. If
    you give no *digits*, the number has 4, or one more than *decimals* if that is larger. A
    number has at most 11 digits. *suffix* follows the number, such as a unit. The data type of
    the tag can allow fewer digits, and then `write_ea9` refuses the project.
    """
    problems: list[str] = []
    arguments = _number_arguments(None, digits, decimals, problems)
    arguments += _label(label, problems)
    arguments += _suffix(suffix, problems)
    _add(
        "numeric_display", NumericDisplay, label, "reading", name, options, tag, arguments, problems
    )


def screen_button(
    text: str,
    *,
    to: int,
    role: str | None = None,
    name: str | None = None,
    **options: Unpack[_Options],
) -> None:
    """Add a push button that shows the screen with the number *to*.

    `write_ea9` refuses the project if it has no screen with that number.

    *role* is ``neutral`` or ``current``. Without *role*, a button whose *to* is its own screen
    gets ``current``, which has the colors of the title bar, or the colors that the theme has
    for it, as `PLANT_DARK` does. Any other button gets ``neutral``.
    If each screen has the same row of buttons, the row therefore shows which screen is open.
    """
    problems: list[str] = []
    arguments: list[_Argument] = []
    if (held := _string("text", text, problems)) is not None:
        arguments.append(("text", text, {"content": Caption(text=held)}))
    if to is None:
        problems.append(_wrong("to", to, "Pass the number of a screen."))
    else:
        arguments.append(("to", to, {"screen": to}))
    if role is None:
        role = "current" if to == _layout.screen_number() else "neutral"
    _add("screen_button", ChangeScreen, text, role, name, options, None, arguments, problems)


def text(
    text: str,
    *,
    role: str = "label",
    name: str | None = None,
    **options: Unpack[_Options],
) -> None:
    """Add a text that does not change.

    It has no standard width, so it is as wide as its container unless you give it
    ``width=``. *role* is ``label``, ``title`` or ``page``.
    """
    problems: list[str] = []
    arguments: list[_Argument] = []
    if (held := _string("text", text, problems)) is not None:
        arguments.append(("text", text, {"content": Caption(text=held)}))
    _add("text", StaticText, text, role, name, options, None, arguments, problems)
