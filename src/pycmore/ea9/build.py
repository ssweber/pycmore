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
                    screen_button("Pump 1", to="Pump 1")
                    screen_button("Pump 2", to="Pump 2")

    hmi.screens  # a tuple of `pycmore.ea9.objects.Screen`

You choose no color, font or position. The theme of the panel sets the colors and fonts of
each role. `row`, `column`, `grid` and `spacer` place the objects. `group` is a column with a
panel behind its objects and a label. `stack` puts objects in one spot. `popup` makes a window over a
screen. `pycmore.ea9._layout` describes the rules for places and sizes, and `pycmore.ea9._blocks` those
for the `with` blocks. The functions that add an object, and `row`, `column`, `grid`, `group` and
`stack`, also accept these options: ``width=``, ``height=``, ``grow=``, ``at=``, ``horizontal=``,
``vertical=`` and ``on_top=``.

Each panel has a constant, such as `PANEL_10IN`. ``PANEL_10IN.portrait`` is the same panel in portrait. On a
4 inch panel, `PANEL_4IN` or `PANEL_EA3_4IN`, the standard sizes, the gaps and the fonts are smaller than on
a larger panel. Three rows of four buttons fit there below the title bar. The EA3-T6CL, `PANEL_EA3_6IN`, and
the EA9-T6CL, `PANEL_EA9_6IN`, have the same sizes, and two rows of two buttons fit in landscape.

The label above an object is the first argument of its function. With ``""``, the object has no label. Its
standard height is then lower, but never below 60 pixels.

Every function that adds an object also accepts ``visible=``, ``name=``, ``settings=`` and ``style=``::

    lamp("Fault", tag="Fault", role="fault", visible="Fault")
    button("Next", tag="Step_Next", visible=when("Step", "<", 5))
    button("Reset", tag="Reset", press_delay=2, settings={"on.text_blink": True})

``visible=`` says when the object shows: while the bit of a Discrete tag is on, or while a
condition of `when` is true. ``settings=`` sets a field of the object's dataclass that no
argument decides, by its path. The dataclasses are in `pycmore.ea9.kinds`. A font is such a field,
and its path ends in ``font``. A `text` has the argument ``font=`` for it::

    text("Line 3", height=40, font=Font("Verdana", 24))

To change a font or the frame on every screen, change the theme. `FrameName` lists the frames::

    panel(PANEL_7IN, replace(PLANT_LIGHT, frame="raised", label_font=Font("Verdana", 12)))

The size of the panel decides each font that the theme does not set. To give some objects another frame or
font, pass them a `Style`. A value in ``settings=`` replaces the one of the style::

    flat = Style(frame="none")
    button("Start", tag="Start", style=flat)
    button("Stop", tag="Stop", style=replace(flat, font=Font("Verdana", 14)))

pycmore warns about a font with less than 12 points, and uses it all the same. To change that size, set the
limits of the theme. 0 turns the warnings off. `Theme` says which texts each limit is for::

    panel(PANEL_7IN, replace(PLANT_LIGHT, smallest_label=10, smallest_text=16))

The look of a whole project can stand in the file ``pycmore.toml``. Put it beside the Python file that
contains the `panel` call, or in a folder above it. A `panel` without a theme reads it. You can also put the
keys below ``[tool.pycmore]`` in ``pyproject.toml``::

    theme = "plant_light"
    frame = "raised"
    smallest_text = 16
    button_font = { name = "Verdana", size = 16, bold = true }
    run = { text = 0, back = 90 }

    [panel_4in]
    smallest_text = 12
    button_font = { name = "Verdana", size = 12, bold = true }

``theme`` is ``plant_light``, ``plant_light_plain_buttons``, ``plant_dark`` or ``classic``. Every other key is
a field of `Theme`. The keys below ``[panel_4in]`` are only for a 4 inch panel. In
``pyproject.toml``, that table is ``[tool.pycmore.panel_4in]``.

A text or a label that lies on a `group`, a `box` or a `circle` gets the color of that area. It must
lie on it with its whole object.

Each screen gets the page color of the theme behind all objects, and a title bar across its
top. You place your objects in the area below the bar. On a screen with a title bar, ``at=``
counts from the lower edge of the bar.

``back=`` and ``next=`` put buttons to other screens at the right end of the title bar. `title_bar` adds
your own objects between the title and these buttons. `pages` puts a long list on several screens and
links them.

In every text you can write ``\\n`` for a new line. The project file holds it as ``\\r\\n``,
so it counts as two characters toward the limit of the text. C-more breaks a long text at its
spaces, but not a label. A text that does not fit gets a warning. pycmore does not know the names of
the screens on the buttons of a `screen_list`, the messages of `text_lookup` and `alarm_list`, or the texts in
a tag. It warns only if one line of them has no room.

Each object has a name in C-more, and Language Edit finds a text by it:

1. ``name=`` is the name.
2. Without it, a call with ``tag=``, ``tags=`` or ``opened=`` gets the kind and the first tag there:
   ``button("Start", tag="P1_Start")`` is ``PB_P1_Start``.
3. Any other call gets the kind and the text: ``text("Hello")`` is ``ST_Hello``.
4. If a name is taken on the screen, the next object gets ``_2``, or the next free number.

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
    write_ea9("pumps.eap9", hmi)

The number then has the digits and the width for the data type of `Speed`. An error about a tag names the
line of your code. A `Tag` that you pass to an object also belongs to the panel, and goes into the file. If
the panel does not know a name, and you did not pass ``tags=``, `write_ea9` checks the tag.

The panels `PANEL_EA3_4IN` and `PANEL_EA3_6IN` are the EA3-T4CL and the EA3-T6CL, two C-more Micro panels.
Write their screens with `pycmore.ea9.micro.write_micro`. The code of a screen is the same
as for the other panels. A type, a setting, a value or a font that C-more Micro does not have is a problem
of the screen. So is an object that lies over a control or a text, also with ``on_top=True``, unless their
conditions never show both. A screen needs a title of 1 to 32 characters.

On a C-more Micro, pycmore refuses a filled shape behind other objects. So `group` draws only a frame there,
and the texts and labels in it have the colors of the page. To place a `box` behind objects, remove its
fill::

    box(at=(0, 0, 200, 100), settings={"fill": False})
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import fields, replace
from itertools import pairwise
from pathlib import Path
from typing import Any, NamedTuple, TypeVar

from .._common import screen_file_name
from ..tags import Tag, TagDataType, _unique_tags, projects_of
from . import _blocks, _layout
from ._blocks import LayoutError, LayoutWarning, column, grid, row, spacer, title_bar
from ._calls import (
    NAME_LENGTH,
    NO_RECT,
    Make,
    PanelContext,
    Target,
    apply,
    current_theme,
    finds,
    held_text,
    panel_context,
    screen_field,
    tag_name,
    when,
    wrong,
)
from ._checks import (
    PanelTags,
    address_warnings,
    hides_stop,
    nearest,
    press_warnings,
    tag_problems,
)
from ._draw import FontFlaw, text_lines
from ._drawings import look_again
from ._fonts import Font, FontName, panel_fonts
from ._micro import has_own_condition, nearest_frame, page_settings, refusals, title_problem
from ._object import Caption, ProjectContents, StyledObject, with_fields
from ._panels import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_10IN,
    PANEL_12IN,
    PANEL_15IN,
    PANEL_22IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PANEL_EA9_6IN,
    PANEL_EA9_7IN,
    PANEL_EA9_8IN,
    PANEL_EA9_10IN,
    PANEL_EA9_10IN_WIDE,
    PANEL_EA9_12IN,
    PANEL_EA9_15IN,
    PANEL_EA9_RHMI,
    PANEL_RHMI,
    PanelSize,
)
from ._rect import NO_PLACE, Rect
from ._schema import FRAME, LAST_SCREEN, ActionName, Alignment, ButtonAction, Frame, FrameName
from ._sizes import (
    GAP,
    GROUP_PADDING,
    SMALL_GAP,
    SMALL_GROUP_PADDING,
    SMALL_TITLE_BUTTON,
    TITLE_BUTTON,
    TITLE_GAP,
    TITLE_HEIGHT,
)
from ._tag_numbers import number_warnings
from ._theme_file import ThemeFile, read_theme
from ._values import character_problem, is_whole, plain, shown
from ._windows import Window, add_windows, screen_below
from .kinds import *
from .kinds import FUNCTIONS
from .kinds.buttons import PushButton
from .kinds.numbers import TYPE_DIGITS
from .kinds.popup_windows import ShowPopupWindow, WindowType
from .kinds.screen_buttons import ChangeScreen
from .kinds.shapes import Rectangle
from .kinds.texts import StaticText
from .objects import Screen
from .svg import popup_svg, to_svg
from .themes import (
    CLASSIC,
    LIMITS,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Style,
    Theme,
    least_size,
)

__all__ = [
    "CLASSIC",
    "PANEL_10IN",
    "PANEL_12IN",
    "PANEL_15IN",
    "PANEL_22IN",
    "PANEL_4IN",
    "PANEL_7IN",
    "PANEL_EA3_4IN",
    "PANEL_EA3_6IN",
    "PANEL_EA9_10IN",
    "PANEL_EA9_10IN_WIDE",
    "PANEL_EA9_12IN",
    "PANEL_EA9_15IN",
    "PANEL_EA9_6IN",
    "PANEL_EA9_7IN",
    "PANEL_EA9_8IN",
    "PANEL_EA9_RHMI",
    "PANEL_RHMI",
    "PLANT_DARK",
    "PLANT_LIGHT",
    "PLANT_LIGHT_PLAIN_BUTTONS",
    "ActionName",
    "ButtonAction",
    "Font",
    "FontName",
    "FrameName",
    "LayoutError",
    "LayoutWarning",
    "PanelSize",
    "Style",
    "Theme",
    "column",
    "grid",
    "group",
    "pages",
    "panel",
    "popup",
    "row",
    "screen",
    "spacer",
    "stack",
    "title_bar",
    "when",
    *FUNCTIONS,
]

_PAGE_NAME = "ST_Page"
_BAR_NAME = "ST_TitleBar"
_TITLE_NAME = "ST_Title"
# The editor may show a text of its own for a text that is not set.
_BLANK = " "
_Item = TypeVar("_Item")


class _Built(NamedTuple):
    """The objects of a screen before the page and the title bar are added."""

    placed: tuple[_layout.Placed, ...]
    #: Each object with its leaf.
    added: list[tuple[_layout.Leaf, StyledObject]]
    #: The names of the objects and those that no object may have, in small letters.
    taken: set[str]


def _targets(node: _layout.Leaf) -> tuple[Target, ...]:
    return node.make.targets if isinstance(node.make, Make) else ()


def _project_on(obj: StyledObject, tags: Mapping[str, Tag]) -> Any:
    """Return the old project of the tags of *obj*, or None."""
    found = projects_of(tags[n] for _, n, _ in obj.used_tags() if n in tags)
    return next((project for project, _ in found), None)


class _Panel:
    """The block of a panel."""

    def __init__(self, block: Any, theme_file: Path | None) -> None:
        self._block = block
        self._complete = False
        self.theme_file = theme_file
        """The file that the theme is from, or None."""

    @property
    def size(self) -> PanelSize:
        """The size of the panel."""
        return self._block.size

    @property
    def tags(self) -> dict[str, Tag]:
        """The tags of ``panel(tags=...)`` and each `Tag` that an object got, by name."""
        return dict(self._block.context.tags.known)

    def tags_with(self, tags: Mapping[str, Tag] | Iterable[Tag] | None) -> dict[str, Tag]:
        """Return the tags of the panel, with *tags*, the ``tags=`` of a writer, in place of ``panel(tags=...)``.

        A `Tag` that the panel has only from an object stays, unless *tags* has one with its name.
        """
        if tags is None:
            return self.tags
        listed = self._block.context.tags.listed or {}
        return {n: tag for n, tag in self.tags.items() if n not in listed} | _unique_tags(tags)

    @property
    def screens(self) -> tuple[Screen, ...]:
        """The screens whose `screen` block closed without an error."""
        return self._block.screens

    @property
    def warnings(self) -> tuple[str, ...]:
        """The text of each `LayoutWarning` so far: about the theme, and about each closed screen."""
        return self._block.warnings

    def __enter__(self) -> _Panel:
        self._block.__enter__()
        return self

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        # If the block lost a screen, its title would be reported as wrong. Do not look up titles then.
        if kind is None and not self._block._lost(None):
            try:
                self._find_titles()
                self._add_windows()
            except BaseException as fault:
                # Without this, the block would stay open, and every later panel() would fail.
                self._block.__exit__(type(fault), fault, fault.__traceback__)
                raise
        self._block.__exit__(kind, error, traceback)
        self._complete = kind is None

    def _find_titles(self) -> None:
        """Set the number of each screen that a call named by its title, or report the problem."""
        context, problems = self._block.context, self._block._open.problems
        found: dict[tuple[int, str], dict[str, Any]] = {}
        for number, name, said, (argument, path, to) in context.targets:
            several = isinstance(to, tuple)
            parts = to if several else (to,)
            numbers = tuple(_number(part, context.screens, several) for part in parts)
            if argument == "back":
                numbers = (_last_page(to, numbers[0], number, context),)
            reasons = [each for each in numbers if isinstance(each, str)]
            if not reasons and len(set(map(shown, numbers))) < len(numbers):
                reasons = ["It has a screen two times. Pass each screen one time."]
            problems += [f"{said}: {wrong(argument, to, why)}" for why in reasons]
            if not problems:  # A number that is not valid may not fit into a dict.
                found.setdefault((number, name), {})[path] = numbers if several else numbers[0]
        for n, screen in enumerate(self._block._screens if found and not problems else ()):
            new = [with_fields(o, found.get((screen.number, o.name), {})) for o in screen.objects]
            self._block._screens[n] = replace(screen, objects=tuple(new))

    def _add_windows(self) -> None:
        """Put the window of each `popup` on the screens that it opens over, or report the problem.

        Also add the warnings about objects that do not fit together, and give each object all tags of the
        panel. A later call can have passed one of them.
        """
        if self._block._open.problems:
            return
        before = self.screens

        def more(built: Mapping[object, _Built]) -> set[str]:
            """Return the messages about windows and covered Stops with the places of the objects in *built*."""
            screens = []
            for screen in before:
                added = built[screen.number].added if screen.number in built else ()
                places = {obj.name: obj.rect for _, obj in added}
                objects = (
                    replace(o, rect=places[o.name]) if o.name in places else o
                    for o in screen.objects
                )
                screens.append(replace(screen, objects=tuple(objects)))
            _, problems, warned, covered = add_windows(self._block.context, screens, _number)
            return {*problems, *(each.text for each in warned), *covered}

        self._block.more = more
        screens, problems, warnings, covered = add_windows(self._block.context, before, _number)
        tags = self.tags
        numbers, addresses = [*number_warnings(screens, tags)], [*address_warnings(screens, tags)]
        warned = (*(about for each in numbers for about in each.about), *addresses)
        self._block._screens[:] = [
            replace(
                screen,
                objects=tuple(
                    replace(obj, known_tags=tags, project=_project_on(obj, tags))
                    if isinstance(obj, StyledObject)
                    else obj
                    for obj in screen.objects
                ),
                warned=warned,
            )
            for screen in screens
        ]
        self._block._open.problems += problems
        self._block._warnings += warnings
        presses = press_warnings(screens, self._block.context)
        for text in (*(each.text for each in numbers), *addresses, *covered, *presses):
            self._block.warn(text)

    def all_screens(self, caller: str) -> tuple[Screen, ...]:
        """Return the screens for *caller*, or raise `LayoutError` if some of them can be missing."""
        if not self._complete:
            raise LayoutError(
                [
                    "The panel block is still open, or an error ended it, so screens can be missing. "
                    f"Call {caller} after the block."
                ]
            )
        return self.screens

    def save_preview(self, folder: str | Path, *, state: str = "off") -> list[Path]:
        """Save an SVG picture of each screen in *folder*, and return the paths.

        `panel` describes it.
        """
        screens = self.all_screens("save_preview()")
        pictures = {
            screen_file_name(screen.number, screen.title[:60], ".svg"): (
                popup_svg(*below, screen, self.size, state)
                if (below := screen_below(screens, screen.number))
                else to_svg(screen, self.size, state=state)
            )
            for screen in screens
        }
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        for name, picture in pictures.items():
            (folder / name).write_text(picture, encoding="utf-8", newline="\n")
        return [folder / name for name in pictures]


def _number(to: Any, screens: list[tuple[Any, ...]], several: bool) -> Any:
    """Return the number of the screen *to*, or a text that says why there is none."""
    if not isinstance(to, str):
        return to
    found = {shown(known[0]): known[0] for known in screens if finds(to, known)}
    what = f"the title {shown(to)}" if several else "that title"
    if len(found) > 1:
        return f"These screens have {what}: {', '.join(found)}. Pass the number."
    if found:
        return found.popitem()[1]
    more = " Pass the title of a screen of this panel, or its number."
    titles = [title.replace("\r\n", "\n") for known in screens for title in known[1:]]
    if to in [shown(known[0]) for known in screens]:
        more = f" For the screen with the number {to}, pass {to} without quotes."
    elif close := nearest(to, titles):
        more = f" Did you mean {shown(close[0])}?"
    return f"There is no screen with {what}.{more}"


def _last_page(to: Any, first: Any, number: int, context: PanelContext) -> Any:
    """Return the last screen of the `pages` with the title *to* if its `next` is screen *number*.

    Otherwise return *first*, the number that *to* finds.
    """
    for start, last, title, after in context.pages:
        if (
            start == first
            and finds(to, (title,))
            and number == _number(after, context.screens, False)
        ):
            return last
    return first


def panel(
    size: PanelSize,
    theme: Theme | None = None,
    *,
    tags: Mapping[str, Tag] | Iterable[Tag] | None = None,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
) -> _Panel:
    """Collect the screens of a panel of *size* with the colors and fonts of *theme*:

        with panel(PANEL_7IN, tags=tags) as hmi:
            with screen(1, "Conveyor"):
                numeric_display("Speed, rpm", tag="Speed")

        hmi.save_preview("preview")
        write_ea9("conveyor.eap9", hmi)

    *tags* is the tags of the project: a list of `Tag`, or a dict from `read_tags_csv`. The name of a tag
    in a call then counts as that `Tag`: a number gets the digits and the width for its data type, and an
    error about the tag names the line of the call. A name that the panel does not know is such an error too.

    The panel also gets each `Tag` that you pass to an object. It is an error if the panel has another tag
    with that name, for example with another address. If two names on the screens have the same address, you
    get a `LayoutWarning`. You also get one if two objects show one tag as different numbers, such as 505
    and 50.5.

    Without *theme*, the theme is that of the file ``pycmore.toml``, or of ``[tool.pycmore]`` in
    ``pyproject.toml``. pycmore looks in the folder of the Python file that contains the `panel` call, and then
    in each folder above it. It reads the first file that it finds. A file that has only ``[programs]`` does
    not count. The last folder is the one that has
    ``.git`` or ``.hg``, or your home folder. If the Python file is below neither of them, pycmore looks only
    in the folder of that file. Code without a file, as in a notebook, starts in the current folder. If pycmore
    finds nothing, the theme is `PLANT_LIGHT`. If you pass *theme*, pycmore reads no file.

    *gap* is the space between two neighbors. *padding* is the space inside the edges of the
    area below the title bar. Without them, both are 16 pixels, or 8 on a 4 inch panel.

    After the block, `hmi` has these:

    - `hmi.save_preview(folder, state="off")` saves a picture of each screen in *folder* and returns the
      paths. It makes the folder if it is missing, and replaces a file that has the same name. The names
      are like ``1 - Conveyor.svg``, with at most 60 characters of the title. With ``state="on"``, the
      lamps and the buttons look as they do while their tags are on. A picture is a drawing by pycmore, and
      C-more draws some pixels differently. If a setting can change the look and pycmore does not draw it,
      the object has a dashed magenta outline. Point at the object in a browser to read which setting that
      is. A text that is too long for its object has a dashed red outline. A `stack` has a dotted
      blue outline. The picture shows only its last object.
    - `hmi.warnings` is a tuple with the text of each `LayoutWarning`.
    - `hmi.screens`, `hmi.tags` and `hmi.size` are what `write_ea9` and `write_micro` read.
    - `hmi.theme_file` is the path of the file that pycmore read the theme from, or None.

    When the block closes, it raises one `LayoutError` with the problems of all screens. After you
    correct these, the next run can report more. pycmore cannot check an object completely if one of its
    arguments was refused.

    The block also issues a `LayoutWarning` for each thing that does not fit, is hard to use or has no
    effect. It issues one for each font below the smallest size of the theme, and for each frame that a
    C-more Micro does not have. If there is an error too, the warnings come first.

    Raises:
        LayoutError: a value is not allowed, the file of the theme has a mistake, or the panel does not have
            a font of the theme. Or, when the block closes, a screen has a problem.
    """
    source = _blocks.call_source(1, "panel")
    problems: list[str] = []
    warnings: list[str] = []
    known = None
    if tags is not None:
        try:
            known = _unique_tags(tags)
        except (TypeError, ValueError) as error:
            problems.append(f"panel() at {source}: tags is not valid. {error}")
    file = ThemeFile()
    if theme is None:
        file = read_theme(source.file, small=isinstance(size, PanelSize) and size.small)
        theme = file.theme
        problems += file.problems
    if not isinstance(theme, Theme):
        problems.append(f"panel() at {source} has theme={shown(theme)}. Pass a Theme.")
    elif isinstance(size, PanelSize):
        problems += [f"panel() at {source}: {each}" for each in _font_problems(theme, size, file)]
        theme = theme.with_fonts(small=size.small)
        warnings += _theme_warnings(theme, size, file)
    context = PanelContext(theme, PanelTags(known), file, script=source.file)
    look_again()
    try:
        block = _blocks.panel(size, gap=gap, padding=padding, context=context, depth=2)
    except LayoutError as error:
        raise LayoutError([*error.problems, *problems]) from None
    if problems:
        raise LayoutError(problems)
    for warning in warnings:
        block.warn(warning)
    return _Panel(block, file.path)


def _font_problems(theme: Theme, size: PanelSize, file: ThemeFile) -> list[str]:
    """Return a problem for each font of *theme* that a panel of *size* does not have."""
    return [
        f"{item.name} of the theme{file.place(item.name)} is not valid. {problem}"
        for item in fields(theme)
        if isinstance(font := getattr(theme, item.name), Font)
        and (problem := panel_fonts(size.micro).missing(font))
    ]


def _theme_warnings(theme: Theme, size: PanelSize, file: ThemeFile) -> list[str]:
    """Return the warnings about the frame and the fonts of *theme*."""
    return [*(_frame_warning(theme, file) if size.micro else ()), *_small_fonts(theme, file)]


def _small_fonts(theme: Theme, file: ThemeFile) -> list[str]:
    """Return a warning for each font of *theme* that is smaller than the theme allows."""
    return [
        f"The {name} of the theme has {font.size} points{file.place(name)}, below the {limit} of "
        f"{getattr(theme, limit)}{file.place(limit)}. Set {name} to a larger font, or {limit} to {font.size}."
        for name, limit in LIMITS.items()
        if (font := getattr(theme, name)) and font.size < least_size(theme, name)
    ]


def _frame_warning(theme: Theme, file: ThemeFile) -> list[str]:
    """Return a warning if some objects of a C-more Micro cannot have the frame of *theme*."""
    frame = FRAME.held(theme.frame)
    near = nearest_frame(frame)
    if near != frame:
        end = f"A C-more Micro does not have it, so the objects get the nearest one, {shown(near)}."
    elif frame == Frame.NONE:
        end = (
            f"On a C-more Micro, a button cannot have that frame, so it gets {shown(Frame.SIMPLE)}."
        )
    else:
        return []
    return [f"The frame of the theme is {shown(frame)}{file.place('frame')}. {end}"]


def _area(name: str, rect: Rect, role: str, theme: Theme) -> StaticText:
    """Return an area of the screen itself with the back color of *role*."""
    return theme.style(StaticText(name, rect, content=Caption(text=_BLANK)), role)


def screen(
    number: int,
    title: str = "",
    *,
    back: int | str | None = None,
    next: int | str | None = None,
    title_bar: bool = True,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
    theme: Theme | None = None,
) -> _blocks.ScreenBlock:
    """Collect the objects of one screen.

    The title bar shows *title* at the left. ``title_bar=False`` leaves the bar out. *gap*, *padding* and
    *theme* replace those of the panel for this screen.

    *back* and *next* are the numbers or the titles of other screens. The title bar then has a
    `screen_button` with the text "Back" or "Next" at its right end. If you pass only one of them, the place
    of the other button stays empty, so that no button moves when the operator changes screens. For a button
    with another text, use `title_bar`.

    A title, as in ``back="Overview"``, finds a screen of the same `panel` block, also a later one. These
    rules hold for every argument that accepts a title:

    - Capitals, spaces and line breaks must match exactly. If two screens have the title, pass the number.
    - A string is always a title. So ``"2"`` finds a screen with the title "2", and not screen 2.
    - The title that you pass to `pages` finds the first of its screens. "Pumps 2 of 3" finds the second.
      There is one exception. If the ``next=`` of those `pages` leads to this screen, ``back=`` with their
      title finds the last of them.
    - A screen has one title for all languages.
    - A title that no screen has is an error when the `panel` block closes. `write_ea9` checks a number.

    If the screen has a problem, the `panel` block raises `LayoutError` when it closes. If something on
    it only does not fit, the block issues a `LayoutWarning`.
    """
    return _screen(number, title, back, next, title_bar, gap, padding, theme=theme)


def pages(
    title: str,
    items: Iterable[_Item],
    *,
    per_screen: int,
    start: int,
    back: int | str | None = None,
    next: int | str | None = None,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
) -> Iterator[list[_Item]]:
    """Put *items* on several screens, with *per_screen* of them on each:

        pumps = [f"Pump{n}" for n in range(1, 11)]
        for part in pages("Pumps", pumps, per_screen=4, start=10):
            with grid(4):
                for pump in part:
                    lamp(pump, tag=f"{pump}_Run")

    The loop opens one screen after the other and gets the items of that screen as a list. The screens
    here are 10, 11 and 12, with the titles "Pumps 1 of 3" to "Pumps 3 of 3". Back and Next link the
    screens. Pass *back* to give the first screen a Back button, and *next* to give the last screen a Next
    button. Each is the number or the title of a screen. ``to="Pumps"`` leads to the first screen, here 10.
    On the screen that *next* names, ``back="Pumps"`` leads to the last screen, here 12.
    A single screen has the title "Pumps". Without items there is no screen.

    The body of the loop is like that of a `screen` block, and *gap* and *padding* are those of `screen`.
    Do not leave the loop with ``break``, ``return`` or an exception.

    Raises:
        LayoutError: *title*, *items*, *per_screen* or *start* is not allowed.
    """
    source = _blocks.call_source(1, "pages")
    problems: list[str] = []
    start = plain(start)
    title = held_text("title", title, problems) or ""
    if isinstance(items, str) or not isinstance(items, Iterable):
        problems.append(wrong("items", items, "Pass a list with what the screens show."))
    for name, value in (("per_screen", per_screen), ("start", start)):
        if not is_whole(value, 1):
            problems.append(wrong(name, value, "Use a whole number of 1 or more."))
    if problems:
        raise LayoutError([f"pages() at {source}: {problem}" for problem in problems])
    rest = list(items)
    parts = [rest[n : n + per_screen] for n in range(0, len(rest), per_screen)]
    last = start + len(parts) - 1
    panel_context().pages.append((start, last, title, plain(next)))
    for number, part in enumerate(parts, start):
        shown_title = f"{number - start + 1} of {len(parts)}"
        if title.strip():
            shown_title = title if len(parts) == 1 else f"{title} {shown_title}"
        block = _screen(
            number,
            shown_title,
            back=number - 1 if number > start else back,
            next=number + 1 if number < last else next,
            title_bar=True,
            gap=gap,
            padding=padding,
            also="" if number > start else title,
        )
        block.name = "pages"  # `_blocks` then finds the body of the screen in the loop.
        with block:
            yield part


def _screen(
    number: int,
    title: str,
    back: int | str | None,
    next: int | str | None,
    title_bar: bool,
    gap: int | None,
    padding: int | tuple[int, int] | None,
    also: str = "",  # A second title that finds the screen.
    end: Sequence[_layout.Node] = (),  # More at the end of the title bar.
    problems: Sequence[str] = (),
    theme: Theme | None = None,
) -> _blocks.ScreenBlock:
    """Return the block for `screen`, `pages` or `popup`. The errors name the line that called them."""
    problems, flaws = [*problems], []
    size = _blocks.open_size()
    if isinstance(theme, Theme):
        problems += _font_problems(theme, size, ThemeFile())
        theme = theme.with_fonts(small=size.small)
        flaws += _theme_warnings(theme, size, ThemeFile())
    elif theme is not None:
        problems.append(wrong("theme", theme, "Pass a Theme."))
        theme = None
    number, back, next = plain(number), plain(back), plain(next)
    if type(title_bar) is not bool:
        problems.append(wrong("title_bar", title_bar, "Pass True or False."))
        title_bar = True
    title = _check_screen(number, title, title_bar, problems)
    # A title with a problem may not fit into a text.
    source = _blocks.call_source(2, "title bar")
    first, last = _title_bar("" if problems else title, back, next, source, problems, theme)
    if not title_bar and (back, next) != (None, None):
        problems.append("back= and next= need the title bar. Remove title_bar=False.")
    reserved = (_PAGE_NAME, _BAR_NAME) if title_bar else (_PAGE_NAME,)
    whole = _blocks.open_size()  # `finish` gets the size of the window for a popup.

    def build(
        placed: tuple[_layout.Placed, ...],
        size: PanelSize,
        problems: list[str],
        warned: list[_layout.Warned],
    ) -> _Built:
        taken: set[str] = {name.casefold() for name in reserved}
        added = _objects(placed, taken, TITLE_HEIGHT if title_bar else 0)
        problems += _object_problems(added)
        for n, (node, obj) in enumerate(added):
            # `write_ea9` refuses None. So nobody can write the screen before `panel` sets the number.
            obj = with_fields(obj, {path: None for _, path, _ in _targets(node)})
            obj, texts = obj.with_placed_warnings()
            warned += [_layout.warning(node, text) for text in texts]
            added[n] = node, obj
        for node, obj in () if problems else added:
            assert isinstance(node.make, Make)
            # The preview calls this for the same objects, so it marks each text that gets a warning.
            way, circle_way = node.make.way, node.make.circle_way
            flaws = obj.text_flaws(micro=size.micro, way=way, circle_way=circle_way)
            rect = obj.rect
            if (whole := obj.whole) is not None:
                # The first part says what does not fit in the others.
                rect, more = whole.rect, [("", flaw) for flaw in whole.flaws]
                if obj.is_label:
                    flaws, more = [each for each in flaws if isinstance(each[1], FontFlaw)], []
                advice = f" {whole.way}."
                flaws = [(start, flaw.removesuffix(advice)) for start, flaw in flaws] + more
                if any(not isinstance(flaw, FontFlaw) for _, flaw in flaws) and whole.way:
                    flaws.append(("", advice.strip()))
            if flaws:
                what = f"is {rect.width} x {rect.height} pixels."
                if all(isinstance(flaw, FontFlaw) for _, flaw in flaws):
                    what = "has characters that its font does not have."
                elif node.kind == "group":
                    what = "has too little room for its label."
                warned.append(_layout.warning(node, " ".join([what, *map("".join, flaws)])))
        return _Built(placed, added, taken)

    def finish(
        number: int,
        title: str,
        built: _Built,
        size: PanelSize,
        problems: list[str],
    ) -> Screen | None:
        look = theme or current_theme()
        behind: list[StyledObject] = [
            _area(_PAGE_NAME, Rect(0, 0, size.width, size.height), "page", look)
        ]
        settings = None
        areas = [Rect(0, 0, size.width, TITLE_HEIGHT)] if title_bar else []
        if size.micro:
            # EA1-PGM warns about objects that overlap, and every object would overlap the page.
            behind, settings = [], page_settings(look.page.back)
            if title_bar:
                areas = _uncovered(areas[0], built.placed)
        for n, area in enumerate(areas):
            name = _free_name(_BAR_NAME, built.taken) if n else _BAR_NAME
            behind.append(_area(name, area, "title", look))
        context = panel_context()
        context.screens.append(block.known_as)
        for node, obj in built.added:
            said = f"{block.said}: {obj.added_by}"
            context.targets.extend((number, obj.name, said, target) for target in _targets(node))
        if problems:
            return None
        top = TITLE_HEIGHT if title_bar else 0
        context.rooms[number] = Rect(0, top, size.width, size.height - top)
        for node, obj in built.added:
            assert isinstance(node.make, Make)
            context.roles[number, obj.name] = _role_of(obj, node.make)
        objects = (*behind, *(obj for _, obj in built.added))
        return Screen(number, title, objects, settings=settings, panel=whole)

    block = _blocks.screen(
        number,
        title,
        gap=gap,
        padding=padding,
        top=TITLE_HEIGHT if title_bar else 0,
        reserved=reserved,
        problems=problems,
        finish=finish,
        bar=(first, (*last, *end)),
        build=build,
        depth=3,
    )
    block.known_as = (number if isinstance(number, int) else None, *filter(None, (title, also)))
    block.theme = theme
    block.flaws += flaws
    for argument, to in (("back", back), ("next", next)):
        if type(to) in (int, str) and finds(to, block.known_as):
            block.flaws.append(f"{argument}= is the screen itself. Pass another screen.")
    return block


def popup(
    number: int,
    title: str = "",
    *,
    tag: object,
    over: int | str | Sequence[int | str] | None = None,
    modal: bool = True,
    close: str | None = "Close",
    at: tuple[int, int, int, int] | None = None,
    width: int | None = None,
    height: int | None = None,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
) -> _blocks.ScreenBlock:
    """Collect the objects of a window that opens over a screen while the bit *tag* is on:

        with screen(1, "Pumps"):
            screen_button("Pump 1", to="Pump 1")
        with popup(101, "Pump 1", tag="Show_Pump1"):
            numeric_display("Speed, rpm", tag="Pump1_Speed")

    **While the window is open, no button of the screen below works, not even Stop.** Put a Stop into the
    window, or pass ``modal=False``. The operator can then use what the window does not cover.

    pycmore gives a warning if a window keeps the operator from a Stop. pycmore knows a Stop only by
    ``role="stop"``. The warning ends if the window has a button with ``role="stop"`` that does the same: one
    with the same *tag*, *action* and ``visible=``, or a `recipe_button` with the same *values*. That button
    does not count if another object of the window can cover it, as `stack` describes. pycmore does not find
    every case. After a change of screens, open windows can lie in another order, so one can cover the Stop
    in another.

    A `screen_button` with the title or the number of the popup turns the bit *tag* on. A
    ``button(tag="Show_Pump1", action="set_on")`` does the same, and so can the PLC. *tag* is a `Tag` or the
    name of a tag. An internal tag is enough. Each window needs its own bit.

    The window has a title bar with *title* and a button that turns the bit off. *close* is the text of that
    button. Pass ``close=None`` to leave it out. pycmore then gives a warning if the operator has no other
    button that always closes the window.

    *over* is the screen that the window opens over, by its title or its number, or a list of screens. Without
    it, the window opens over each screen that has a button for *tag*. Pass it if only the PLC turns the bit
    on. A popup can also open over another popup.

    The window is as large as its objects need, and opens in the middle of the area below the title bar. An
    `alarm_list` has no width of its own, so pass ``width=`` to it or to the popup. *width* and *height* set the
    size of the window in pixels. ``at=(x, y, width, height)`` sets its place too, and counts from the lower
    edge of the title bar. *gap* and *padding* are those of `screen`.

    In C-more, the contents are a screen of the project, with the number *number*. In C-more's simulator:

    - The window that opened last lies on top. A keypad opens over it.
    - A touch on an empty part of a window presses nothing below it.
    - A `screen_button` in a window changes the whole panel to the other screen. The bit stays on, so the
      window is open again when the operator comes back.

    A C-more Micro has no such window. Use a screen with ``back=`` there.
    """
    problems: list[str] = []
    context, source = panel_context(), _blocks.call_source(1, "popup")
    theme = context.theme
    if type(modal) is not bool:
        problems.append(wrong("modal", modal, "Pass True or False."))
    if isinstance(tag, Tag) and (problem := context.tags.add(tag, f"popup() at {source}")):
        problems.append(problem)
    window = ShowPopupWindow(
        "?",
        NO_RECT,
        window_type=WindowType.MODAL if modal else WindowType.MODELESS,
        hidden=True,
        added_by=f"popup() at {source}",
        known_tags=context.tags.known,
    )
    if (name := tag_name(tag)) is None:
        problems.append(wrong("tag", tag, "Pass a Tag, or the name of a tag."))
    else:
        window = apply(window, "tag", tag, lambda old: replace(old, tag=name), problems)
        whole = context.tags.listed is not None
        problems += tag_problems(window, window.known_tags, whole=whole)
    if _blocks.is_micro():
        problems = [str(next(refusals(window)))]
    several = isinstance(over, Sequence) and not isinstance(over, str)
    if over is not None:
        screen_field("over", over, "over", problems, several=several)
    least, most = TITLE_HEIGHT + 2 * _layout.WINDOW_EDGE + 1, _layout.MAX_SIDE - TITLE_HEIGHT
    for argument, value in (("width", width), ("height", height)):
        if value is not None and not (is_whole(value, least) and value <= most):
            problems.append(wrong(argument, value, f"Use a whole number of {least} to {most}."))
            width = height = None
    if at is not None:
        reason = ""
        if not _layout.is_at(at) or min(at[:2]) < 0:
            reason = "Pass (x, y, width, height) in whole pixels."
        elif (width, height) != (None, None):
            reason = "It has the size of the window too. Remove width= and height=."
        elif min(at[2:]) < least or max(at[0] + at[2], at[1] + at[3]) > most:
            reason = f"Use a width and a height of {least} or more. The window can end at {most} at most."
        if reason:
            problems.append(wrong("at", at, reason))
            at = None
        else:
            width, height = at[2:]

    end = []
    if close is not None:
        held = held_text("close", close, problems) or "?"
        if not held.strip():
            reason = "Pass a text, or None for a window without this button."
            problems.append(wrong("close", close, reason))
        text = Caption(text=held)
        button = apply(
            PushButton("?", NO_RECT, tag=window.tag, action=ButtonAction.SET_OFF),
            "close",
            close,
            lambda old: replace(old, on=text, off=text),
            problems,
        )
        wide = text_lines(held, theme.button_font).free_width(micro=_blocks.is_micro()) + 16
        make = _bar_make(button, "PB_Close", theme, tags=window.known_tags)
        end = [_bar_button(make, "close", source, wide)]
    block = _screen(number, title, None, None, True, gap, padding, end=end, problems=problems)
    block.name = "popup"
    block.window = width, height
    screens = tuple(over) if several and isinstance(over, Sequence) else (over,)
    screens = tuple(map(plain, screens))
    context.windows.append(
        Window(
            block,
            theme.style(window, "title"),
            None if over is None else screens,
            None if at is None else at[:2],
        )
    )
    return block


def _bar_make(button: StyledObject | None, name: str, theme: Theme, **more: Any) -> Make:
    way = "Use a theme with a smaller button_font"
    return Make(button, name, theme, "neutral", way=way, **more)


def _bar_button(make: Make, argument: str, source: _layout.Source, width: int = 0) -> _layout.Leaf:
    """Return the button of *argument* in the title bar. It is at least *width* pixels wide."""
    size = SMALL_TITLE_BUTTON if _blocks.is_small() else TITLE_BUTTON
    size = max(size[0] or 0, width), size[1]
    return _layout.Leaf(make, f"the {argument}= button", size, pressable=True, source=source)


def _title_bar(
    title: str,
    back: object,
    next: object,
    source: _layout.Source,
    problems: list[str],
    theme: Theme | None,
) -> tuple[Sequence[_layout.Node], Sequence[_layout.Node]]:
    """Return what the title bar has before and after the objects of the `title_bar` blocks."""
    theme, small = theme or current_theme(), _blocks.is_small()

    def space(width: int | None) -> _layout.Spacer:
        return _layout.Spacer(_layout.Options(width=width))

    # The title starts above the left edge of the objects.
    first = [space((SMALL_GAP if small else GAP) - TITLE_GAP), space(None)]
    if title.strip():
        content = Caption(text=title, alignment=Alignment.LEFT)
        first[1] = _layout.Leaf(
            Make(
                StaticText(_TITLE_NAME, NO_RECT, content=content),
                _TITLE_NAME,
                theme,
                "title",
                way="Use a shorter title, or a theme with a smaller title_font",
            ),
            "the title",
            (None, None),
            pressable=False,
            source=source,
            name=_TITLE_NAME,
            least=text_lines(title, theme.title_font, kerned=False).free_width(
                micro=_blocks.is_micro()
            ),
        )
    if back is None and next is None:
        return first, ()
    size = SMALL_TITLE_BUTTON if small else TITLE_BUTTON
    last: list[_layout.Node] = []
    for argument, text, to in (("back", "Back", back), ("next", "Next", next)):
        if to is None:
            last.append(space(size[0]))
            continue
        field, targets = screen_field(argument, to, "screen", problems)
        button = ChangeScreen("?", NO_RECT, content=Caption(text=text), **field) if field else None
        make = _bar_make(button, f"SB_{text}", theme, targets=targets)
        last.append(_bar_button(make, argument, source))
    return first, last


def _uncovered(bar: Rect, placed: tuple[_layout.Placed, ...]) -> list[Rect]:
    """Return the parts of *bar* that no object of *placed* covers, from left to right."""
    rects = [item.rect for item in placed if isinstance(item.node, _layout.Leaf)]
    rects = sorted((rect for rect in rects if rect.y < bar.bottom), key=lambda rect: rect.y)
    edges = {x for rect in rects for x in (rect.x, rect.right) if bar.x < x < bar.right}
    found = []
    for left, right in pairwise(sorted({bar.x, bar.right, *edges})):
        y = bar.y
        for rect in (*rects, Rect(left, bar.bottom, 1, 1)):
            if rect.x < right and left < rect.right:
                if rect.y > y:
                    found.append(Rect(left, y, right - left, rect.y - y))
                y = max(y, rect.bottom)
    return found


GROUP_WAY = "Make the group {more} pixels wider, or use a shorter text or a smaller font"
"""`Canvas.way` for the label of a group."""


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
) -> _blocks.ContainerBlock:
    """Place the objects of the block from top to bottom on a panel, with *label* above them:

        with row():
            for n in (1, 2):
                with group(f"Pump {n}", grow=1):
                    lamp("Running", tag=f"Pump{n}_Run")
                    button("Start", tag=f"Pump{n}_Start")

    With the label "", the group is only the panel and the objects.

    A group accepts the options of `column`. In a row it is as wide as its widest object or its
    label. A group can be in another group. Without *padding*, it leaves 12 pixels inside its edge, or 8 on
    a 4 inch panel.

    C-more gets a Rectangle for the panel and a StaticText for the label. The panel comes before the
    objects, so C-more draws it behind them. A group has no ``visible=``, because that would hide
    the panel and leave the objects. On a C-more Micro, the panel is a frame without a fill.
    """
    source = _blocks.call_source(1, "group")
    theme = current_theme()
    font = theme.button_font
    problems: list[str] = []
    held = held_text("label", label, problems) if label is not None else None
    if held is None and not problems or held and not held.strip():
        problems.append(wrong("label", label, 'Pass a text, or "" for a panel without a label.'))
    caption = Caption(text=held, font=font, alignment=Alignment.LEFT)
    title = apply(
        StaticText("?", NO_RECT),
        "label",
        label,
        lambda old: replace(old, content=caption),
        problems,
    )
    lines = text_lines(held, font, kerned=False)

    if padding is None:
        padding = SMALL_GROUP_PADDING if _blocks.is_small() else GROUP_PADDING
    # With a padding of 0, the label would cover the edge of the panel.
    across, down = _layout.pair_of(padding) or (GROUP_PADDING, GROUP_PADDING)
    inset = (int(across == 0), int(down == 0))
    wide = lines.free_width(micro=_blocks.is_micro()) + 2 * inset[0] if held != "" else 0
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
                way=GROUP_WAY,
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
    if _blocks.is_micro():
        # A shape with a fill may not lie behind other objects there.
        panel = replace(panel, fill=False)
    return _blocks.ContainerBlock(
        "group",
        _layout.Options(width, height, grow, at, horizontal, vertical, on_top),
        source,
        gap,
        padding,
        backdrop=leaf((panel, "GR", "panel"), None, []),
        first=() if held == "" else (leaf((title, "ST", "label"), label_height, problems, *inset),),
    )


def stack(
    *,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
) -> _blocks.ContainerBlock:
    """Place the objects of the block in one spot, one above the other:

        with stack():
            lamp("Pump 1", tag="Pump1_Fault", role="fault", on="FAULT", visible="Pump1_Fault")
            lamp("Pump 1", tag="Pump1_Manual", role="warning", on="MANUAL", visible="Pump1_Manual")
            lamp("Pump 1", tag="Pump1_Run", on="RUN", off="STOP")

    The first object lies on top, and covers the others while its ``visible=`` is true. So the code reads like
    ``if``, ``elif`` and ``else``: write the most important object first, and the one without a ``visible=``
    last. Outside a stack it is the other way round: with ``at=`` and ``on_top=True``, a later object lies
    above an earlier one. A `circle`, or a `picture` with clear parts, covers only a part.

    All objects get the size of the largest one, also a `text`, which fills the width elsewhere. The options
    are those of `column`. A stack holds only objects, and no block such as `row`. In C-more, all of them lie in
    one place, so select one by its name.

    pycmore gives a warning if another object can lie above a button with ``role="stop"``, in a stack or
    anywhere else. There is no warning in these cases:

    - The two never show at the same time.
    - The upper one has ``role="start"`` and a ``visible=`` that is not the one of the Stop. The Stop shows as
      soon as that Start is hidden.
    - The upper one does the same as the Stop, and does not need a longer press.
    - The screen has the same Stop a second time, always visible and with nothing above it.

    On a C-more Micro, each object needs a ``visible=`` of its own, except the last one. If more than one can
    show at a time, you get a warning, because EA1-PGM warns that overlapping objects may not work on the
    panel. There is no warning if only one shows at a time. For two objects, pass ``visible="Fault"`` to one and
    ``visible=when("Fault", "==", 0)`` to the other. For more, compare one number with another value in each
    ``visible=``.
    """
    options = _layout.Options(width, height, grow, at, horizontal, vertical, on_top)
    source = _blocks.call_source(1, "stack")
    return _blocks.ContainerBlock("stack", options, source, None, 0, finish=_stacked)


def _stacked(nodes: tuple[_layout.Node, ...]) -> tuple[_layout.Node, ...]:
    """Return the objects of a stack with their places in the drawing order, and with what is wrong."""
    found: list[_layout.Leaf] = []  # The lowest first, so the last call first.
    for node in reversed(nodes):
        if not (isinstance(node, _layout.Leaf) and isinstance(node.make, Make) and node.make.obj):
            return nodes  # The layout reports the problem of this one.
        above = 0 if found else len(nodes) - 1
        obj = replace(node.make.obj, in_stack=bool(found), above=above)
        node = replace(
            node, make=replace(node.make, obj=obj), moved=2 * len(found) + 1 - len(nodes)
        )
        found.append(_above(node, found))
    return tuple(reversed(found))


def _above(node: _layout.Leaf, lower: list[_layout.Leaf]) -> _layout.Leaf:
    """Return *node* with what is wrong because it lies above *lower* in a stack."""
    lower = [each for each in lower if not _layout.never_both(node, each)]
    if not lower:
        return node
    if _blocks.is_micro():
        hidden = [each for each in lower if not has_own_condition(node.condition, each.condition)]
        if not hidden:
            return node  # The layout warns about all objects of the stack at once.
        problem = (
            f"It always covers {_layout.name_of(hidden[-1])}. On a C-more Micro, give each object of a stack a "
            "visible= of its own, or write the one without visible= last."
        )
        return replace(node, problems=(*node.problems, problem))
    warnings = list(node.warnings)
    if node.condition is None:
        warnings.append(
            f"has no visible=, so it always lies above {_layout.name_of(lower[-1])}. Give it a visible=, "
            "or write it last."
        )
    # A touch goes through a lamp, and through the label of a control.
    own = _area_to_press(node)
    make: Any = node.make
    for each in reversed(lower):
        if (area := _area_to_press(each)) is None:
            continue
        below: Any = each.make
        if below.role == "stop" and hides_stop(make.obj, make.role, below.obj):
            continue  # `add_windows` warns about each Stop that something can cover.
        if (
            own
            and own[0] <= area[0]
            and own[1] <= area[1]
            and own[2] >= area[2]
            and own[3] >= area[3]
        ):
            continue
        warnings.append(
            f"can lie above {_layout.name_of(each)}{', and its label takes no touch' if own else ''}. A touch "
            "may then press the object that the operator does not see. Give the lower one a visible= that is "
            "false while this one shows."
        )
        break
    return replace(node, warnings=tuple(warnings))


def _area_to_press(node: _layout.Leaf) -> tuple[float, float, float, float] | None:
    """Return the edges of what an operator can press, in a rectangle with room for every label."""
    rect = Rect(0, 0, 1000, 1000)
    made: Any = node.make(rect)
    # `node.pressable` is about the size of a finger, so it is False for an alarm list. `PRESSABLE` is False
    # for a slider, but the operator changes its tag.
    if not (made.PRESSABLE or made.press_effect()):
        return None
    box = made.pressed_box(rect)
    return box.x, box.y, box.right, box.bottom


def _check_screen(number: object, title: object, title_bar: bool, problems: list[str]) -> str:
    """Add to *problems* what a screen of the project cannot hold. Return the title to write."""
    held = held_text("title", title, problems)
    screen = Screen(1, "")
    # `_blocks` reports a number that is below 1 or is not a whole number.
    if type(number) is int and number > LAST_SCREEN:
        problems.append(wrong("number", number, f"It must be 1 to {LAST_SCREEN}."))
    if held is None:
        return ""
    if reason := character_problem(held):
        problems.append(wrong("title", title, reason))
        return held
    before = len(problems)
    if _blocks.is_micro() and (reason := title_problem(held)):
        problems.append(wrong("title", title, reason))
        return held
    apply(screen, "title", title, lambda old: replace(old, title=held), problems)
    if title_bar and len(problems) == before:
        bar = StaticText(_TITLE_NAME, NO_RECT)
        content = Caption(text=held or _BLANK)
        apply(bar, "title", title, lambda old: replace(old, content=content), problems)
    return held


def _object_problems(objects: list[tuple[_layout.Leaf, StyledObject]]) -> list[str]:
    """Return what the types refuse in their objects, as far as the tags are known."""
    problems = []
    for node, obj in objects:
        assert isinstance(node.make, Make)
        project = ProjectContents(node.make.tags, None, _blocks.is_micro(), _blocks.open_size())
        for problem in obj.all_problems(project) or _problems_of_each_type(obj, project):
            problems.append(f"{_layout.name_of(node)}: {problem}")
    return list(dict.fromkeys(problems))  # A call can add two objects with the same problem.


def _problems_of_each_type(obj: StyledObject, project: ProjectContents) -> list[str]:
    """Return a problem if the tag of *obj* is not known, and its numbers are wrong for every data type."""
    for path, name, types in obj.used_tags():
        if path != "tag" or name in project.tags or not types.types <= TYPE_DIGITS.keys():
            continue
        found = {}
        for each in sorted(types.types):
            tags = {**project.tags, name: Tag(name, each)}
            # The layout has checked the size, also for a type that is not known.
            found[each] = replace(obj, rect=NO_PLACE).all_problems(replace(project, tags=tags))
        if found and all(found.values()):
            floating = TagDataType.FLOATING_PT_32
            # A fault that most types have is more likely what the user has to change.
            texts = list(found.values())
            example = max(found, key=lambda each: (texts.count(found[each]), each == floating))
            return [
                f"pycmore does not know the data type of {name!r}, but the numbers are wrong for every type. "
                f"For {example}: {' '.join(found[example])}"
            ]
    return []


def _objects(
    placed: tuple[_layout.Placed, ...], taken: set[str], bar_height: int
) -> list[tuple[_layout.Leaf, StyledObject]]:
    """Return the named objects of *placed* with their leaves, in the order that C-more draws them.

    An object whose own argument or setting has a problem is left out, because it is not complete.
    *taken* is the names that the screen has already used. The names of the objects are added to it.
    """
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
    # The names follow the order of the calls, so that the same code gives the same names. The names
    # without a number come first. Otherwise a second button of the tag Mode could get the name of the
    # tag Mode_2.
    repeated: list[tuple[int, str]] = []
    for item in leaves:
        assert isinstance(item.node, _layout.Leaf) and isinstance(item.node.make, Make)
        if item.node.name is not None:
            continue
        stem = item.node.make.stem
        if stem.casefold() in taken:
            repeated.append((id(item), stem))
        else:
            taken.add(stem.casefold())
            names[id(item)] = stem
    names |= {key: _free_name(stem, taken) for key, stem in repeated}
    drawn: list[tuple[StyledObject, str]] = []  # Each object with its role.
    found: list[tuple[_layout.Leaf, StyledObject]] = []
    for item in _layout.drawing_order(leaves):
        assert isinstance(item.node, _layout.Leaf) and isinstance(item.node.make, Make)
        make = item.node.make
        below = _theme_below(make, item.rect, drawn)
        if below is None and item.rect.bottom <= bar_height:
            below = make.theme.on(make.theme.title.back, "title")
        obj = make(item.rect, below)
        name = names.get(id(item), obj.name)
        call = _layout.name_of(item.node)
        obj = replace(obj, name=name, added_by=call, known_tags=make.tags)
        for part in with_free_names(obj.parts(), taken):
            drawn.append((part, _role_of(part, make)))
            found.append((item.node, part))
    return found


def with_free_names(parts: Iterable[StyledObject], taken: set[str]) -> Iterator[StyledObject]:
    """Yield the objects of `StyledObject.parts`, each after the first with a name that *taken* does not have.

    *taken* must have the names of all calls of the screen. A name that the user wrote then stays as it is.
    """
    for n, part in enumerate(parts):
        yield replace(part, name=_free_name(part.name, taken)) if n else part


def _role_of(obj: StyledObject, make: Make) -> str:
    """Return the role of *obj*, the object of *make* or one of its `parts`."""
    return make.role if make.role in obj.ROLES else obj.ROLES[0]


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
        and not below.visibility.never_with(make.obj.visibility)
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
