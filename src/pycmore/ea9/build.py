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

Every function that adds an object also accepts ``visible=``, ``name=`` and ``settings=``::

    lamp("Fault", tag="Fault", role="fault", visible="Fault")
    button("Next", tag="Step_Next", visible=when("Step", "<", 5))
    button("Reset", tag="Reset", settings={"press_delay": True, "on.text_blink": True})

``visible=`` says when the object shows: while the bit of a Discrete tag is on, or while a
condition of `when` is true. ``settings=`` sets a field of the object's dataclass that no
argument decides, by its path. The dataclasses are in `pycmore.ea9.kinds`.

Each screen gets the page color of the theme behind all objects, and a title bar across its
top. You place your objects in the area below the bar. On a screen with a title bar, ``at=``
counts from the lower edge of the bar.

In every text you can write ``\\n`` for a new line. The project file holds it as ``\\r\\n``,
so it counts as two characters toward the limit of the text.

Each object gets a name from its kind and its text, such as ``PB_Start``. Pass ``name=`` to
choose it.

A screen with a problem raises `LayoutError` when its block closes. The error lists every
problem, with the line of your code.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from . import _layout
from ._calls import (
    NAME_LENGTH,
    NO_RECT,
    Make,
    apply,
    current_theme,
    held_text,
    when,
    wrong,
)
from ._layout import PANEL_4IN, PANEL_7IN, LayoutError, PanelSize, column, grid, row, spacer
from ._object import Caption
from ._rect import Rect
from ._schema import LAST_SCREEN, ButtonAction
from ._values import character_problem, shown
from .kinds import *
from .kinds import FUNCTIONS
from .kinds.texts import StaticText
from .objects import Screen, ScreenObject
from .themes import CLASSIC, PLANT_DARK, PLANT_LIGHT, PLANT_LIGHT_PLAIN_BUTTONS, Theme

__all__ = [
    "CLASSIC",
    "PANEL_4IN",
    "PANEL_7IN",
    "PLANT_DARK",
    "PLANT_LIGHT",
    "PLANT_LIGHT_PLAIN_BUTTONS",
    "ButtonAction",
    "LayoutError",
    "PanelSize",
    "Theme",
    "column",
    "grid",
    "panel",
    "row",
    "screen",
    "spacer",
    "when",
    *FUNCTIONS,
]

#: The height of the title bar of a screen, in pixels.
TITLE_HEIGHT = 52
_PAGE_NAME = "ST_Page"
_TITLE_NAME = "ST_Title"
# The editor may show a text of its own for a text that is not set.
_BLANK = " "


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
        problems.append(wrong("title_bar", title_bar, "Pass True or False."))
        title_bar = True
    title = _check_screen(number, title, title_bar, problems)

    def finish(
        number: int, title: str, placed: tuple[_layout.Placed, ...], size: PanelSize
    ) -> Screen:
        theme = current_theme()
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


def _check_screen(number: object, title: object, title_bar: bool, problems: list[str]) -> str:
    """Add to *problems* what a screen of the project cannot hold. Return the title to write."""
    held = held_text("title", title, problems)
    screen = Screen(1, "")
    # `_layout` reports a number that is below 1 or is not a whole number.
    if type(number) is int and number > LAST_SCREEN:
        problems.append(wrong("number", number, f"It must be 1 to {LAST_SCREEN}."))
    if held is None:
        return ""
    if reason := character_problem(held):
        problems.append(wrong("title", title, reason))
        return held
    before = len(problems)
    apply(screen, "title", title, lambda old: replace(old, title=held), problems)
    if title_bar and len(problems) == before:
        bar = StaticText(_TITLE_NAME, NO_RECT)
        content = Caption(text=held or _BLANK)
        apply(bar, "title", title, lambda old: replace(old, content=content), problems)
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
        assert isinstance(item.node, _layout.Leaf) and isinstance(item.node.make, Make)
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
        name = stem[: NAME_LENGTH - len(end)].rstrip("_") + end
    taken.add(name.casefold())
    return name
