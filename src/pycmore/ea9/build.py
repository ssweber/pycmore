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
each role. `row`, `column`, `grid` and `spacer` place the objects. `group` is a column with a
panel behind its objects and a label. `pycmore.ea9._layout` describes the rules. The functions that
add an object, and `row`, `column`, `grid` and `group`, also accept these options: ``width=``,
``height=``, ``grow=``, ``at=``, ``horizontal=``, ``vertical=`` and ``on_top=``.

On a 4 inch panel, `PANEL_4IN` or `PANEL_EA3_4IN`, the standard sizes, the gaps and the fonts are smaller
than on a larger panel. Three rows of four buttons fit there below the title bar.

Every function that adds an object also accepts ``visible=``, ``name=`` and ``settings=``::

    lamp("Fault", tag="Fault", role="fault", visible="Fault")
    button("Next", tag="Step_Next", visible=when("Step", "<", 5))
    button("Reset", tag="Reset", settings={"press_delay": True, "on.text_blink": True})

``visible=`` says when the object shows: while the bit of a Discrete tag is on, or while a
condition of `when` is true. ``settings=`` sets a field of the object's dataclass that no
argument decides, by its path. The dataclasses are in `pycmore.ea9.kinds`. A font is such a field,
and its path ends in ``font``. `FontName` lists the fonts of each kind of panel::

    text("Line 3", height=40, settings={"content.font": Font(FontName.VERDANA, 24)})

To change a font on every screen, change the theme::

    panel(PANEL_7IN, replace(PLANT_LIGHT, label_font=Font(FontName.VERDANA, 11)))

The size of the panel decides each font that the theme does not set.

A text or a label that lies on a `group`, a `box` or a `circle` gets the color of that area. It must
lie on it with its whole object.

Each screen gets the page color of the theme behind all objects, and a title bar across its
top. You place your objects in the area below the bar. On a screen with a title bar, ``at=``
counts from the lower edge of the bar.

In every text you can write ``\\n`` for a new line. The project file holds it as ``\\r\\n``,
so it counts as two characters toward the limit of the text.

Each object gets a name from its kind and its text, such as ``PB_Start``. Pass ``name=`` to
choose it.

If a screen has a problem, the `panel` block raises `LayoutError` when it closes. The error lists the
problems of all screens, with the lines of your code. A problem is a value that is not allowed, or
something that the panel would show wrong.

If something only does not fit or is hard to use, the panel is built, and Python prints a
`LayoutWarning` with the line of your code. Each object keeps its size, and what does not fit extends
past the right or the lower edge. The preview of `pycmore.ea9.svg.to_svg` shows it there.
``hmi.warnings`` has the texts of the warnings. To get an error instead, call
``warnings.simplefilter("error", LayoutWarning)`` first.

You can pass a tag as its name or as a `Tag`. Give the tags of the project to the panel, and each name
stands for its `Tag`::

    with panel(PANEL_7IN, tags=tags) as hmi:
        with screen(1, "Pumps"):
            numeric_display("Speed", tag="Speed")
    write_ea9("pumps.eap9", hmi.screens, tags)

The number then has the digits and the width for the data type of `Speed`. An error about a tag names the
line of your code. Without ``tags=``, pycmore knows only the data type of a `Tag` that you pass. For a
name, `write_ea9` then checks the tag.

The panel `PANEL_EA3_4IN` is the EA3-T4CL, a C-more Micro in landscape. Write its screens with
`pycmore.ea9.micro.write_micro`. The code of a screen is the same as for the other panels. A type, a
setting, a value or a font that C-more Micro does not have is a problem of the screen. So is an object
that lies over a control or a text, also with ``on_top=True``. A screen needs a title of 1 to 32
characters.

On a C-more Micro, pycmore refuses a filled shape behind other objects. So `group` draws only a frame there,
and the texts and labels in it have the colors of the page. To place a `box` behind objects, remove its
fill::

    box(at=(0, 0, 200, 100), settings={"fill": False})
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import fields, replace
from typing import Any

from ..tags import Tag, _unique_tags
from . import _layout
from ._calls import (
    NAME_LENGTH,
    NO_RECT,
    Make,
    PanelContext,
    apply,
    current_theme,
    held_text,
    when,
    wrong,
)
from ._draw import text_lines
from ._fonts import Font, FontName, panel_fonts
from ._layout import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    LayoutWarning,
    PanelSize,
    column,
    grid,
    row,
    spacer,
)
from ._micro import page_settings, refusals, title_problem
from ._object import Caption, ProjectContents, StyledObject
from ._rect import Rect
from ._schema import LAST_SCREEN, Alignment, ButtonAction
from ._sizes import GROUP_PADDING, SMALL_GROUP_PADDING
from ._values import character_problem, shown
from .kinds import *
from .kinds import FUNCTIONS
from .kinds.shapes import Rectangle
from .kinds.texts import StaticText
from .objects import Screen
from .themes import CLASSIC, PLANT_DARK, PLANT_LIGHT, PLANT_LIGHT_PLAIN_BUTTONS, Theme

__all__ = [
    "CLASSIC",
    "PANEL_4IN",
    "PANEL_7IN",
    "PANEL_EA3_4IN",
    "PLANT_DARK",
    "PLANT_LIGHT",
    "PLANT_LIGHT_PLAIN_BUTTONS",
    "ButtonAction",
    "Font",
    "FontName",
    "LayoutError",
    "LayoutWarning",
    "PanelSize",
    "Theme",
    "column",
    "grid",
    "group",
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

    @property
    def warnings(self) -> tuple[str, ...]:
        """The text of each `LayoutWarning` about the screens that have closed."""
        return self._block.warnings

    def __enter__(self) -> _Panel:
        self._block.__enter__()
        return self

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._block.__exit__(kind, error, traceback)


def panel(
    size: PanelSize,
    theme: Theme = PLANT_LIGHT,
    *,
    tags: Mapping[str, Tag] | Iterable[Tag] | None = None,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
) -> _Panel:
    """Collect the screens of a panel of *size* with the colors and fonts of *theme*.

    *tags* is the tags of the project, as `write_ea9` accepts them. The name of a tag in a call then
    counts as that `Tag`: a number gets the digits and the width for its data type, and an error about the
    tag names the line of the call. A name that is not in *tags* is such an error too. So is a `Tag` whose
    data type or `data_count` differs from the one in *tags*. `write_ea9` checks everything again with the
    tags that you pass to it. Pass a list if you use the tags again, because `panel` reads an iterator to
    its end.

    *gap* is the space between two neighbors. *padding* is the space inside the edges of the
    area below the title bar. Without them, both are 16 pixels, or 8 on a 4 inch panel.

    All problems of a panel come in one round, each once. Two things wait: the later checks of an object
    whose own argument or setting was refused or that got no place, and, if a call stands in the wrong
    place or has no ``with``, whatever pycmore could not check because the blocks were not closed. That
    error always names the cause.

    When the block closes, it also issues a `LayoutWarning` for each thing that does not fit, is hard to
    use or has no effect. If there is an error too, the warnings come first.

    Raises:
        LayoutError: a value is not allowed, or the panel does not have a font of *theme*. Or, when
            the block closes, a screen has a problem.
    """
    source = _layout._source(1, "panel")
    problems: list[str] = []
    known = None
    if tags is not None:
        try:
            known = _unique_tags(tags)
        except (TypeError, ValueError) as error:
            problems.append(f"panel() at {source}: tags is not valid. {error}")
    if not isinstance(theme, Theme):
        problems.append(f"panel() at {source} has theme={shown(theme)}. Pass a Theme.")
    elif isinstance(size, PanelSize):
        problems += [
            f"panel() at {source}: {item.name} of the theme is not valid. {problem}"
            for item in fields(theme)
            if isinstance(font := getattr(theme, item.name), Font)
            and (problem := panel_fonts(size.micro).missing(font))
        ]
        theme = theme.with_fonts(small=size.small)
    context = PanelContext(theme, known)
    try:
        block = _layout.panel(size, gap=gap, padding=padding, context=context, depth=2)
    except LayoutError as error:
        raise LayoutError([*error.problems, *problems]) from None
    if problems:
        raise LayoutError(problems)
    return _Panel(block)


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

    If the screen has a problem, the `panel` block raises `LayoutError` when it closes. If something on
    it only does not fit, the block issues a `LayoutWarning`.
    """
    problems: list[str] = []
    if type(title_bar) is not bool:
        problems.append(wrong("title_bar", title_bar, "Pass True or False."))
        title_bar = True
    title = _check_screen(number, title, title_bar, problems)

    def finish(
        number: int,
        title: str,
        placed: tuple[_layout.Placed, ...],
        size: PanelSize,
        problems: list[str],
    ) -> Screen | None:
        theme = current_theme()
        behind: list[StyledObject] = [
            _static(_PAGE_NAME, _BLANK, "page", theme, size.width, size.height)
        ]
        settings = None
        if size.micro:
            # EA1-PGM warns about objects that overlap, and every object would overlap the page.
            behind, settings = [], page_settings(theme.page.back)
        if title_bar:
            # A title with a problem may not fit into a text.
            shown_title = _BLANK if problems else title or _BLANK
            bar = _static(_TITLE_NAME, shown_title, "title", theme, size.width, TITLE_HEIGHT)
            behind.append(bar)
        added = _objects(placed, [o.name for o in behind])
        problems += _object_problems(added)
        if size.micro:
            named = [("the title bar", obj) for obj in behind]
            problems += _look_problems([*named, *((_layout._name(n), obj) for n, obj in added)])
        if problems:
            return None
        objects = (obj for _, obj in added)
        return Screen(number, title, (*behind, *objects), settings=settings)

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


def group(
    label: str,
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
) -> _layout._Container:
    """Place the objects of the block from top to bottom on a panel, with *label* above them::

        with row():
            for n in (1, 2):
                with group(f"Pump {n}", grow=1):
                    lamp("Running", tag=f"Pump{n}_Run")
                    button("Start", tag=f"Pump{n}_Start")

    A group accepts the options of `column`. In a row it is as wide as its widest object or its
    label. A group can be in another group. Without *padding*, it leaves 12 pixels inside its edge, or 8 on
    a 4 inch panel.

    C-more gets a Rectangle for the panel and a StaticText for the label. The panel comes before the
    objects, so C-more draws it behind them. A group has no ``visible=``, because that would hide
    the panel and leave the objects. On a C-more Micro, the panel is a frame without a fill.
    """
    source = _layout._source(1, "group")
    theme = current_theme()
    font = theme.button_font
    problems: list[str] = []
    held = held_text("label", label, problems)
    if held is not None and not held.strip():
        reason = (
            "Pass a text. For a panel without a label, place a box() with at= and call it first."
        )
        problems.append(wrong("label", label, reason))
    caption = Caption(text=held, font=font, alignment=Alignment.LEFT)
    title = apply(
        StaticText("?", NO_RECT),
        "label",
        label,
        lambda old: replace(old, content=caption),
        problems,
    )
    lines = text_lines(held, font)

    if padding is None:
        padding = SMALL_GROUP_PADDING if _layout.is_small() else GROUP_PADDING
    # With a padding of 0, the label would cover the edge of the panel.
    across, down = _layout._sides(padding) or (GROUP_PADDING, GROUP_PADDING)
    inset = (int(across == 0), int(down == 0))
    wide = lines.free_width() + 2 * inset[0]
    label_height = lines.line_height * len(lines.lines) + 4 + inset[1]

    def leaf(
        make: tuple[StyledObject, str, str], high: int | None, faults: list[str], *inset: int
    ) -> _layout.Leaf:
        obj, prefix, role = make
        words = re.sub(r"[^A-Za-z0-9]+", "_", held or "").strip("_")
        return _layout.Leaf(
            Make(
                obj,
                f"{prefix}_{words}"[:NAME_LENGTH].rstrip("_"),
                theme,
                role,
                (inset[0], inset[1]) if inset else (0, 0),
            ),
            "group",
            (None, high),
            pressable=False,
            text=held,
            source=source,
            problems=tuple(faults),
            spans=wide,
        )

    panel = Rectangle("?", NO_RECT)
    if _layout.is_micro():
        # A shape with a fill may not lie behind other objects there.
        panel = replace(panel, fill=False)
    return _layout._Container(
        "group",
        _layout.Options(width, height, grow, at, horizontal, vertical, on_top),
        source,
        gap,
        padding,
        backdrop=leaf((panel, "GR", "panel"), None, []),
        first=(leaf((title, "ST", "label"), label_height, problems, *inset),),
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
    if _layout.is_micro() and (reason := title_problem(held)):
        problems.append(wrong("title", title, reason))
        return held
    apply(screen, "title", title, lambda old: replace(old, title=held), problems)
    if title_bar and len(problems) == before:
        bar = StaticText(_TITLE_NAME, NO_RECT)
        content = Caption(text=held or _BLANK)
        apply(bar, "title", title, lambda old: replace(old, content=content), problems)
    return held


def _look_problems(objects: list[tuple[str, StyledObject]]) -> list[str]:
    """Return a problem for each setting of the theme that C-more Micro does not have.

    *objects* has the name of each object for the message. `Call.place` has checked what the caller
    wrote, so only the theme can cause a refusal.
    """
    found: dict[str, list[str]] = {}
    for name, obj in objects:
        for refusal in refusals(obj):
            found.setdefault(str(refusal), []).append(name)
    problems = []
    for refusal, names in found.items():
        more = f" and {len(names) - 1} more" if len(names) > 1 else ""
        problems.append(f"The theme does not fit {names[0]}{more}: {refusal} Change the theme.")
    return problems


def _object_problems(objects: list[tuple[_layout.Leaf, StyledObject]]) -> list[str]:
    """Return what the types refuse in their objects, as far as the tags are known."""
    problems = []
    for node, obj in objects:
        assert isinstance(node.make, Make)
        for problem in obj.problems(ProjectContents(node.make.tags, None, _layout.is_micro())):
            problems.append(f"{_layout._name(node)}: {problem}")
    return problems


def _objects(
    placed: tuple[_layout.Placed, ...], behind: list[str]
) -> list[tuple[_layout.Leaf, StyledObject]]:
    """Return the named objects of *placed* with their leaves, in the order that C-more draws them.

    An object whose own argument or setting has a problem is left out, because it is not complete.
    *behind* is the names that the screen has already used.
    """
    taken = {name.casefold() for name in behind}
    leaves = [
        item
        for item in placed
        if isinstance(item.node, _layout.Leaf)
        and isinstance(item.node.make, Make)
        and item.node.make.obj is not None
    ]
    for item in leaves:
        assert isinstance(item.node, _layout.Leaf)
        if item.node.name is not None:
            taken.add(item.node.name.casefold())
    names: dict[int, str] = {}
    # The names follow the order of the calls, so that the same code gives the same names.
    for item in leaves:
        assert isinstance(item.node, _layout.Leaf) and isinstance(item.node.make, Make)
        if item.node.name is None:
            names[id(item)] = _free_name(item.node.make.stem, taken)
    drawn: list[tuple[StyledObject, str]] = []  # Each object with its role.
    found: list[tuple[_layout.Leaf, StyledObject]] = []
    for item in _layout.drawing_order(leaves):
        assert isinstance(item.node, _layout.Leaf) and isinstance(item.node.make, Make)
        make = item.node.make
        obj = make(item.rect, _theme_below(make, item.rect, drawn))
        name = names.get(id(item), obj.name)
        call = _layout._name(item.node)
        obj = replace(obj, name=name, added_by=call, known_tags=make.tags)
        drawn.append((obj, make.role))
        found.append((item.node, obj))
    return found


def _theme_below(make: Make, rect: Rect, drawn: list[tuple[StyledObject, str]]) -> Theme | None:
    """Return the theme for the object of *make* on the area below *rect*, or None.

    *drawn* is the objects below it, the lowest first. The highest area counts. But one that shows
    under another condition than the object can be hidden while the object shows, so an area below it
    comes first.
    """
    assert make.obj is not None
    areas = [
        (color, role, below.visibility)
        for below, role in reversed(drawn)
        if (color := below.surface(rect)) is not None
    ]
    if not areas:
        return None
    seen = make.obj.visibility
    fitting = (area for area in areas if not area[2].enabled or area[2] == seen)
    color, role, _ = next(fitting, areas[0])
    return make.theme.on(color, role)


def _free_name(stem: str, taken: set[str]) -> str:
    """Return *stem*, or *stem* with a number, that *taken* does not have, and add it."""
    name, number = stem, 1
    while name.casefold() in taken:
        number += 1
        end = f"_{number}"
        name = stem[: NAME_LENGTH - len(end)].rstrip("_") + end
    taken.add(name.casefold())
    return name
