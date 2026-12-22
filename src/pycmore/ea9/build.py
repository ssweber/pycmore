"""Build the screens of a panel with ``with`` blocks and one line for each object::

    with panel(PANEL_7IN) as hmi:
        with screen(1, "Pump 1"):
            with row():
                button("Start", tag="Pump1_Start", role="start")
                lamp("Running", tag="Pump1_Run")
            numeric_entry("Speed, rpm", tag="Pump1_Speed", limits=(0, 1800))

    hmi.screens  # a tuple of `pycmore.ea9.objects.Screen`

You choose no color, font or position. The theme of the panel gives each role its colors and
fonts. `row`, `column`, `grid` and `spacer` place the objects. `pycmore.ea9._layout`
describes how, and the options that each function here also accepts: ``width=``,
``height=``, ``grow=``, ``at=``, ``horizontal=``, ``vertical=`` and ``on_top=``.

Each screen gets the page color of the theme behind all objects, and a title bar across its
top. You place your objects in the area below the bar.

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
from typing import Any, TypedDict, Unpack

from . import _layout
from ._layout import PANEL_7IN, LayoutError, PanelSize, column, grid, row, spacer
from ._rect import Rect
from ._schema import ButtonAction
from .objects import (
    Caption,
    IndicatorLight,
    Label,
    LabelPosition,
    NumericEntry,
    PushButton,
    Range,
    Screen,
    ScreenObject,
    StaticText,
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
    "numeric_entry",
    "panel",
    "row",
    "screen",
    "spacer",
    "text",
]

#: The standard width and height of each kind of object. A text has no standard width.
SIZES: dict[str, tuple[int | None, int]] = {
    "button": (160, 80),
    "lamp": (160, 80),
    "numeric_entry": (200, 96),
    "text": (None, 32),
}
#: The height of the title bar of a screen, in pixels.
TITLE_HEIGHT = 52
_NAME_LENGTH = 40  # The longest name that the editor allows.
_PREFIXES = {"button": "PB", "lamp": "IL", "numeric_entry": "NE", "text": "ST"}
_PAGE_NAME = "ST_Page"
_TITLE_NAME = "ST_Title"
# The editor may show a text of its own for a text that is not set.
_BLANK = " "
_NO_RECT = Rect(0, 0, 1, 1)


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
        assert isinstance(self.obj, PushButton | IndicatorLight | NumericEntry | StaticText)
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
        source = _layout._source(1)
        raise LayoutError([f"panel() at {source} has theme={theme!r}. Pass a Theme."])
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
        problems.append(f"title_bar is {title_bar!r}. Pass True or False.")
        title_bar = True
    _check_title(number, title, title_bar, problems)

    def finish(
        number: int, title: str, placed: tuple[_layout.Placed, ...], size: PanelSize
    ) -> Screen:
        theme = _theme()
        behind = [_static(_PAGE_NAME, _BLANK, "page", theme, size.width, size.height)]
        if title_bar:
            bar = _static(_TITLE_NAME, title or _BLANK, "title", theme, size.width, TITLE_HEIGHT)
            behind.append(bar)
        return Screen(number, title, (*behind, *_objects(placed)))

    return _layout.screen(
        number,
        title,
        gap=gap,
        padding=padding,
        top=TITLE_HEIGHT if title_bar else 0,
        reserved=(_PAGE_NAME, _TITLE_NAME),
        problems=problems,
        finish=finish,
        depth=2,
    )


def _check_title(number: object, title: str, title_bar: bool, problems: list[str]) -> None:
    """Add to *problems* what a screen of the project cannot hold."""
    # `_layout` reports a number that is below 1 or is not a whole number.
    checked = number if type(number) is int and number >= 1 else 1
    try:
        Screen(checked, title)
        if title_bar:
            StaticText(_TITLE_NAME, _NO_RECT, content=Caption(text=title or _BLANK))
    except (TypeError, ValueError) as error:
        problems.append(str(error).partition(": ")[2])


def _objects(placed: tuple[_layout.Placed, ...]) -> list[ScreenObject]:
    """Return the named objects of *placed*, in the order that C-more draws them."""
    taken = {_PAGE_NAME.casefold(), _TITLE_NAME.casefold()}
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
    problems.append(f"tag is {tag!r}. Pass the name of a tag, or an object with a name.")
    return None


def _add(
    kind: str,
    cls: type[PushButton | IndicatorLight | NumericEntry | StaticText],
    shown: object,
    role: str,
    name: str | None,
    options: _Options,
    fields: dict[str, Any],
    problems: list[str],
) -> None:
    """Add the object of one call to the open block, or the problems of its arguments."""
    unknown = sorted(set(options) - set(_Options.__annotations__))
    if unknown:
        raise TypeError(f"{kind}() got an unexpected keyword argument {unknown[0]!r}.")
    if role not in cls.ROLES:
        problems.append(f"role is {role!r}. Pass one of {', '.join(cls.ROLES)}.")
    obj = None
    if not problems:
        given = "?" if name is None else name
        try:
            plain: Any = cls(given, _NO_RECT, **fields)
            obj = _theme().style(plain, role)
        except (TypeError, ValueError) as error:
            problems.append(str(error).removeprefix(f"{cls.__name__} {given!r}: "))
    _layout.place(
        _Make(obj, _stem(kind, shown)),
        kind=kind,
        size=SIZES[kind],
        pressable=cls in (PushButton, NumericEntry),
        text=shown if isinstance(shown, str) else None,
        tag=fields.get("tag"),
        name=name,
        problems=tuple(problems),
        depth=2,
        **options,
    )


def button(
    text: str | tuple[str, str],
    *,
    tag: object,
    role: str = "neutral",
    action: ButtonAction = ButtonAction.MOMENTARY_ON,
    name: str | None = None,
    **options: Unpack[_Options],
) -> None:
    """Add a push button that changes a discrete tag.

    The tag is on while the operator presses the button, because a push button does that. The
    editor's own default is Toggle. Pass ``action=ButtonAction.TOGGLE`` for it.

    *text* is one string, or a pair: the text while the button is pressed, then the text
    while it is released. *tag* is the name of a tag, or an object with a `name`. *role* is
    ``neutral``, ``start``, ``stop``, ``reset`` or ``run``.
    """
    problems: list[str] = []
    pressed: object = text
    released: object = text
    if isinstance(text, tuple) and len(text) == 2:
        pressed, released = text
    if not isinstance(pressed, str) or not isinstance(released, str):
        problems.append(f"text is {text!r}. Pass a string, or a pair (pressed, released).")
        pressed = released = None
    if not isinstance(action, ButtonAction):
        problems.append(f"action is {action!r}. Pass a ButtonAction.")
    fields: dict[str, Any] = {
        "tag": _tag_name(tag, problems),
        "action": action,
        "on": Caption(text=pressed),
        "off": Caption(text=released),
    }
    _add("button", PushButton, released, role, name, options, fields, problems)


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

    The lamp shows *on* or *off*. *role* is ``run``, ``warning`` or ``fault``. It gives the
    color of the lamp while the tag is on.
    """
    problems: list[str] = []
    fields = {
        "tag": _tag_name(tag, problems),
        "label": Label(shown=True, text=label, position=LabelPosition.TOP),
        "on": Caption(text=on),
        "off": Caption(text=off),
    }
    for argument, value in (("label", label), ("on", on), ("off", off)):
        if value is None:
            problems.append(f"{argument} is None. Pass a string.")
    _add("lamp", IndicatorLight, label, role, name, options, fields, problems)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _number_fields(
    limits: object, digits: int | None, decimals: int, problems: list[str]
) -> dict[str, Any]:
    """Return the fields of a numeric entry for its limits and digits."""
    fields: dict[str, Any] = {}
    if type(decimals) is not int or decimals < 0:
        problems.append(f"decimals is {decimals!r}. Use a whole number of 0 or more.")
        return fields
    if digits is not None and (type(digits) is not int or digits < 1):
        problems.append(f"digits is {digits!r}. Use a whole number of 1 or more.")
        return fields
    if decimals:
        fields["fractional_digits"] = decimals
    needed = None
    if limits is not None:
        if not (
            isinstance(limits, Sequence)
            and len(limits) == 2
            and all(_is_number(limit) for limit in limits)
            and limits[0] < limits[1]
        ):
            problems.append(
                f"limits is {limits!r}. Pass (lowest, highest), two numbers with the lowest first."
            )
            return fields
        lowest, highest = limits
        for limit in limits:
            if round(limit, decimals) != limit:
                problems.append(
                    f"limits has {limit!r}, and the entry has {decimals} decimals. Raise "
                    "decimals, or round the limit."
                )
                return fields
        fields["range"] = Range(enabled=True, minimum=lowest, maximum=highest)
        needed = max(len(str(int(abs(limit)))) for limit in limits) + decimals
        if digits is not None and digits < needed:
            problems.append(f"digits is {digits}. The limits need {needed} digits.")
    if digits is not None:
        fields["total_digits"] = digits
    elif needed is not None:
        fields["total_digits"] = needed
    elif decimals >= (NumericEntry.total_digits or 0):
        fields["total_digits"] = decimals + 1
    return fields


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
    has 4, or one more than *decimals* if that is larger. *suffix* follows the number, such as
    a unit.
    """
    problems: list[str] = []
    fields = _number_fields(limits, digits, decimals, problems)
    fields["label"] = Label(shown=True, text=label, position=LabelPosition.TOP)
    if label is None:
        problems.append("label is None. Pass a string.")
    if suffix == "":
        problems.append('suffix is "", which shows nothing. Leave suffix out.')
    fields["suffix"] = suffix
    fields["tag"] = _tag_name(tag, problems)
    _add("numeric_entry", NumericEntry, label, "setpoint", name, options, fields, problems)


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
    if not isinstance(text, str):
        problems.append(f"text is {text!r}. Pass a string.")
    fields = {"content": Caption(text=text)}
    _add("text", StaticText, text, role, name, options, fields, problems)
