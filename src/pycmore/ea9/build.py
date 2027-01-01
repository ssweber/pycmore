"""The functions of `pycmore.screens` that open a block, and those that link the screens of a panel.

`docs/guides/screens.md` and the pages that it lists describe them for an author. `_layout` has the rules for places and sizes,
`_blocks` those for the `with` blocks, and `_calls` turns the arguments of a call into an object. The
functions that add an object are in `kinds`.
"""

from __future__ import annotations

import warnings
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import fields, replace
from decimal import Decimal
from functools import partial
from html import escape
from itertools import combinations, count, pairwise
from pathlib import Path
from typing import Any, Literal, NamedTuple, TypeVar

from .._common import screen_file_name, unique_records
from ..tags import Tag, TagDataType, _unique_tags, projects_of
from . import _blocks, _layout, objects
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
    object_name,
    panel_context,
    screen_field,
    tag_name,
    when,
    wrong,
)
from ._checks import (
    PanelTags,
    address_warnings,
    held_problem,
    hides_stop,
    nearest,
    press_warnings,
    same_tag_warnings,
    tag_problems,
)
from ._decimals import number_in
from ._draw import Canvas, FontFlaw, TextFlaw, size_flaws, text_lines
from ._drawings import look_again
from ._fonts import Font, FontName, font_problem, panel_fonts
from ._grow import Said, with_grown_fonts
from ._micro import BLANK_COLOR, nearest_frame, page_settings, refusals, title_problem
from ._object import Caption, ProjectContents, StyledObject, with_fields
from ._overlaps import PASSES_PRESS, STOPS_PRESS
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
from ._passwords import (
    NO_PASSWORD,
    NO_WINDOW_PASSWORD,
    NOT_FROM_START,
    PasswordGroup,
    PasswordGroups,
    password_groups,
)
from ._rect import NO_PLACE, Rect
from ._schema import FRAME, LAST_SCREEN, ActionName, Alignment, ButtonAction, FrameName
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
from ._tag_numbers import Readings, number_warnings, point_problem
from ._theme_file import ThemeFile, read_theme
from ._values import character_problem, is_whole, one_line, plain, shown
from ._warned import (
    NAME,
    NOWHERE,
    OTHERS,
    AddedBy,
    Flaw,
    Site,
    Source,
    Table,
    Warned,
    warning_messages,
)
from ._windows import Window, add_windows, screen_below
from .kinds import *
from .kinds import FUNCTIONS
from .kinds.buttons import PushButton
from .kinds.numbers import TYPE_DIGITS
from .kinds.popup_windows import ShowPopupWindow, WindowType
from .kinds.screen_buttons import ChangeScreen
from .kinds.shapes import Rectangle
from .kinds.texts import StaticText
from .svg import popup_svg, to_svg
from .themes import (
    CLASSIC,
    LIMITS,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Style,
    Theme,
    least_size,
)

__all__ = [
    "CLASSIC",
    "MATERIAL_DARK",
    "MATERIAL_LIGHT",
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
    "Panel",
    "PanelSize",
    "PasswordGroup",
    "Popup",
    "Screen",
    "Style",
    "Theme",
    "column",
    "grid",
    "group",
    "pages",
    "row",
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


class Panel(_blocks.PanelBlock):
    """The screens of a panel of *size*, with the colors and fonts of *theme*:

        with Panel(PANEL_7IN, tags=tags) as hmi:
            with Screen(1, "Conveyor"):
                numeric_display("Speed, rpm", tag="Speed")

        hmi.save_preview("preview")
        write_ea9("conveyor.eap9", hmi)

    *tags* is the tags of the project: a list of `Tag`, or a dict from `read_tags_csv`. The name of a tag
    in a call then counts as that `Tag`: a number gets the digits and the width for its data type, and an
    error about the tag names the line of the call. A name that the panel does not know is such an error too.

    The panel also gets each `Tag` that you pass to an object. It is an error if the panel has another tag
    with that name, for example with another address. If two names on the screens have the same address, you
    get a `LayoutWarning`. You also get one if two objects show one tag as different numbers, such as 505
    and 50.5, or if two objects with different labels write one tag in the same way.

    Without *theme*, the theme is that of the file ``pycmore.toml``, or of ``[tool.pycmore]`` in
    ``pyproject.toml``. pycmore looks in the folder of the Python file that contains the `Panel` call, and then
    in each folder above it. It reads the first file that it finds. A file that has only ``[programs]`` does
    not count. The last folder is the one that has
    ``.git`` or ``.hg``, or your home folder. If the Python file is below neither of them, pycmore looks only
    in the folder of that file. Code without a file, as in a notebook, starts in the current folder. If pycmore
    finds nothing, the theme is `PLANT_LIGHT`. If you pass *theme*, pycmore reads no file.

    *gap* is the space between two neighbors. *padding* is the space inside the edges of the
    area below the title bar. Without them, both are 16 pixels, or 8 on a 4 inch panel. *font* is that of
    `Screen`, for each screen of the panel. With ``font="grow"``, each screen finds its own sizes.

    C-more shows a very small or a very large number of a Floating_PT_32 tag with an exponent, such as 0.02 as
    ``2e-02``. With ``exponents=False``, it shows 0, and the numbers need less width. A number with more digits than
    its object then shows as ``####`` on a CM5, and **without its first digits on an EA9 panel**. This is the box
    Disable Exponent Notation in the Panel Manager of C-more. `write_ea9` checks it in the file, but an import does
    not bring it into your project. A C-more Micro never shows an exponent, so nothing changes there. If you leave
    *exponents* out, *size* decides: `PANEL_7IN` and the others show exponents, and the `panel` of an old project keeps
    its setting.

    `Panel` is also the type of `hmi` for the annotations of your functions:

        def save(hmi: Panel, name: str) -> None:
            hmi.save_preview(name)
            write_ea9(f"{name}.eap9", hmi)

    After the block, `hmi` has these:

    - `hmi.save_preview(folder, state="off", values=None)` saves a picture of each screen in *folder* and
      returns the paths. ``index.html`` there has all pictures and the warnings on one page. `save_preview`
      makes the folder if it is missing. It replaces files with the same names, but leaves an ``index.html``
      that pycmore did not write. The names are like ``1 - Conveyor.svg``, with at most 60 characters of the
      title. With ``state="on"``, the lamps and the buttons look as they do while their tags are on.
      *values* is a dict from a tag, or its name, to the number or the text in it, so 725 shows as 72.5 with
      ``decimals=1``. ``Decimal("72.5")`` is the same number. The objects then show these values, and an object
      whose ``visible=`` is false is not
      in the picture. If pycmore does not know how C-more shows a value, the object has a dashed magenta
      outline. So has an object with a value for only some of the tags that decide its look, such as a
      valve. A `text_lookup` and a `trend` with a value always have one. An `alarm_list` shows example
      alarms. A tag for one bit of a word needs its own value. A picture is a drawing by pycmore, and C-more
      draws some pixels differently. If a setting can change the look and pycmore does not draw it, the
      object has a dashed magenta outline too. Point at the object in a browser to read why. A text that is
      too long for its object has a dashed red outline. A `stack` has a dotted blue outline if the
      picture shows only its last object.
    - `hmi.warnings` is a tuple with the whole text of each warning. Python prints one `LayoutWarning` for the
      panel, with a short line for each place in your code. The numbers that can be too long for their objects, the
      objects that are small for a finger, and the numbers that you have to check each have one text with a row for
      each of them.
    - `hmi.screens`, `hmi.tags` and `hmi.size` are what `write_ea9` and `write_micro` read.
    - `hmi.theme_file` is the path of the file that pycmore read the theme from, or None.

    When the block closes, it raises one `LayoutError` with the problems of all screens. After you
    correct these, the next run can report more. pycmore cannot check an object completely if one of its
    arguments was refused.

    The block also issues one `LayoutWarning` for everything that does not fit, is hard to use or has no
    effect. It has a line for each font below the smallest size of the theme too, and for a frame that a
    C-more Micro does not have. If there is an error too, the warning comes first.

    Raises:
        LayoutError: a value is not allowed, the file of the theme has a mistake, or the panel does not have
            a font of the theme. Or, when the block closes, a screen has a problem.
    """

    _complete = False

    def __init__(
        self,
        size: PanelSize,
        theme: Theme | None = None,
        *,
        tags: Mapping[str, Tag] | Iterable[Tag] | None = None,
        gap: int | None = None,
        padding: int | tuple[int, int] | None = None,
        font: Font | Literal["grow"] | None = None,
        exponents: bool | None = None,
    ) -> None:
        source = _blocks.call_source(1, "Panel")
        problems: list[str] = []
        if exponents is not None and not isinstance(exponents, bool):
            problems.append(
                f"Panel() at {source} has exponents={shown(exponents)}. Pass True or False."
            )
        elif exponents is not None and isinstance(size, PanelSize):
            size = replace(size, exponents=exponents)
        warnings: list[Flaw] = []
        known = None
        if tags is not None:
            try:
                known = _unique_tags(tags)
            except (TypeError, ValueError) as error:
                problems.append(f"Panel() at {source}: tags is not valid. {error}")
        file = ThemeFile()
        if theme is None:
            file = read_theme(source.file, small=isinstance(size, PanelSize) and size.small)
            theme = file.theme
            problems += file.problems
        if not isinstance(theme, Theme):
            problems.append(f"Panel() at {source} has theme={shown(theme)}. Pass a Theme.")
        elif isinstance(size, PanelSize):
            problems += [
                f"Panel() at {source}: {each}" for each in _font_problems(theme, size, file)
            ]
            theme = theme.with_fonts(small=size.small)
            warnings += _theme_warnings(theme, size, file)
        if isinstance(size, PanelSize) and (problem := font_problem(font, micro=size.micro)):
            problems.append(f"Panel() at {source}: {problem}")
        context = PanelContext(theme, PanelTags(known), file, script=source.file)
        look_again()
        try:
            super().__init__(
                size, gap=gap, padding=padding, context=context, source=source, font=font
            )
        except LayoutError as error:
            raise LayoutError([*error.problems, *problems]) from None
        if problems:
            raise LayoutError(problems)
        for warning in warnings:
            self._warn(warning)

    @property
    def theme_file(self) -> Path | None:
        """The file that the theme is from, or None."""
        return self._context.file.path

    @property
    def screens(self) -> tuple[objects.Screen, ...]:
        """The screens whose `Screen` block closed without an error."""
        return super().screens

    @property
    def tags(self) -> dict[str, Tag]:
        """The tags of ``Panel(tags=...)`` and each `Tag` that an object got, by name."""
        return dict(self._context.tags.known)

    def _tags_with(self, tags: Mapping[str, Tag] | Iterable[Tag] | None) -> dict[str, Tag]:
        """Return the tags of the panel, with *tags*, the ``tags=`` of a writer, in place of ``Panel(tags=...)``.

        A `Tag` that the panel has only from an object stays, unless *tags* has one with its name.
        """
        if tags is None:
            return self.tags
        listed = self._context.tags.listed or {}
        return {n: tag for n, tag in self.tags.items() if n not in listed} | _unique_tags(tags)

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        # If the block lost a screen, its title would be reported as wrong. Do not look up titles then.
        if kind is None and not self._lost(None):
            assert self._open is not None
            try:
                self._move_back(self._open)
                self._find_titles(self._open.problems)
                if not self._open.problems:
                    self._add_windows(self._open.problems)
            except BaseException as fault:
                # Without this, the block would stay open, and every later Panel() would fail.
                super().__exit__(type(fault), fault, fault.__traceback__)
                raise
        super().__exit__(kind, error, traceback)
        self._complete = kind is None

    def _move_back(self, opened: _blocks._Open) -> None:
        """Move Back to the right end of the title bars, unless a screen has Next there."""
        blocks = [b for b in opened.opened if isinstance(b, _blocks.ScreenBlock) and b.closed]
        nodes = [node for block in blocks for node in block.bar[1]]
        leaves = [node for node in nodes if isinstance(node, _layout.Leaf)]
        if len(leaves) == len(nodes) or any(leaf.kind == "the next= button" for leaf in leaves):
            return
        # Only the screens have added to these.
        a, b = opened, self._context
        for held in (a.layouts, a.screens, a.problems, b.screens, b.targets):
            held.clear()
        self._warnings[:] = [each for each in self._warnings if each.screen is None]
        for block in blocks:
            block.bar = block.bar[0], [n for n in block.bar[1] if isinstance(n, _layout.Leaf)]
            block.lay_out()

    def _find_titles(self, problems: list[str]) -> None:
        """Set the number of each screen that a call named by its title, or add to *problems*."""
        context = self._context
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
        for n, screen in enumerate(self._screens if found and not problems else ()):
            new = [with_fields(o, found.get((screen.number, o.name), {})) for o in screen.objects]
            self._screens[n] = replace(screen, objects=tuple(new))

    def _add_windows(self, problems: list[str]) -> None:
        """Put the window of each `Popup` on the screens that it opens over, or add to *problems*.

        Also add the warnings about objects that do not fit together, and give each object all tags of the
        panel. A later call can have passed one of them.
        """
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
            _, found, warned, covered = add_windows(self._context, screens, _number)
            return {*found, *(each.text for each in warned), *covered}

        self._more = more
        screens, found, warnings, covered = add_windows(self._context, before, _number)
        tags = self.tags
        numbers, to_check, wrong_points, shown = number_warnings(
            screens, tags, file=self._source.file
        )
        problems += wrong_points
        addresses = [*address_warnings(screens, tags)]
        told = (*numbers, *([to_check] if to_check else []))
        warned = (*(about for each in told for about in each.about), *addresses)
        self._screens[:] = [
            replace(
                screen,
                objects=tuple(
                    replace(obj, known_tags=tags, project=_project_on(obj, tags))
                    if isinstance(obj, StyledObject)
                    else obj
                    for obj in screen.objects
                ),
                warned=warned,
                shown=shown,
            )
            for screen in screens
        ]
        problems += found
        self._warnings += warnings
        for text in (*(each.text for each in numbers), *addresses, *covered):
            self._warn(text)
        self._warnings += press_warnings(screens, self._context)
        # These can all be right, so they must not count when `pycmore.ea9._script` compares layouts.
        if to_check and _blocks.gives_advice.get():
            self._warn(to_check.text)
        if _blocks.gives_advice.get():
            for text in same_tag_warnings(screens, self._context):
                self._warn(text)

    def _all_screens(self, caller: str) -> tuple[objects.Screen, ...]:
        """Return the screens for *caller*, or raise `LayoutError` if some of them can be missing."""
        if not self._complete:
            raise LayoutError(
                [
                    "The Panel block is still open, or an error ended it, so screens can be missing. "
                    f"Call {caller} after the block."
                ]
            )
        return self.screens

    def save_preview(
        self,
        folder: str | Path,
        *,
        state: str = "off",
        values: Mapping[str | Tag, float | Decimal | str] | None = None,
    ) -> list[Path]:
        """Save an SVG picture of each screen in *folder*, and return the paths.

        The help of `Panel` describes it.
        """
        screens = self._all_screens("save_preview()")
        seen = self._checked_values(screens, values or {})
        pictures = {
            screen_file_name(screen.number, screen.title[:60], ".svg"): (
                popup_svg(*below, screen, self.size, state=state, values=seen)
                if (below := screen_below(screens, screen.number))
                else to_svg(screen, self.size, state=state, values=seen)
            )
            for screen in screens
        }
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        index = folder / "index.html"
        if index.exists() and _GENERATOR.encode() not in index.read_bytes():
            text = f"{index} is not from pycmore, so save_preview left it as it is. Pass another folder."
            warnings.warn(text, stacklevel=2)
        else:
            page = [_PAGE_HEAD]
            if general := self._warned(None):
                page += ["<h2>All screens</h2>", *general]
            for screen, picture in zip(screens, pictures.values(), strict=True):
                title = f"{screen.number} {one_line(screen.title)}".strip()
                page.append(f"<h2>{escape(title)}</h2>")
                if groups := PasswordGroups.of(screen.settings):
                    page.append(f"<p>Password groups: {', '.join(groups.names)}</p>")
                page += [picture, *self._warned(screen.number)]
            index.write_text("\n".join(page), encoding="utf-8", newline="\n")
        for name, picture in pictures.items():
            (folder / name).write_text(picture, encoding="utf-8", newline="\n")
        return [folder / name for name in pictures]

    def _warned(self, number: int | None) -> list[str]:
        """Return the list of the warnings about the screen *number* for the page, or of those about no single screen.

        The heading of the page names the screen, so a warning does not. A file has only its name, without the folder.
        """
        found = warning_messages([each for each in self._warnings if each.screen == number])
        if not found:
            return []
        files = {each.source.file for each in self._warnings} - {NOWHERE.file}
        items = []
        for source, _, text, has_lines, table in found:
            if table:
                items.append(f"<li>{_html_table(table)}</li>")
                continue
            style = ' style="white-space: pre-wrap"' if "\n" in text else ""
            for file in sorted(files, key=len, reverse=True):
                text = text.replace(file, Path(file).name)
            place = Path(source.file).name
            if not has_lines:
                place += f":{source.line}"
            items.append(f"<li{style}>{escape(text)} <small>{escape(place)}</small></li>")
        found = "1 warning" if len(items) == 1 else f"{len(items)} warnings"
        return [f"<p>{found}:</p>", "<ul>", *items, "</ul>"]

    def _checked_values(
        self, screens: Iterable[objects.Screen], values: Mapping[str | Tag, float | Decimal | str]
    ) -> dict[str, float | str]:
        """Return *values* by the names of the tags, or raise `ValueError` with everything that is wrong."""
        if not isinstance(values, Mapping):
            raise ValueError(f"values is {shown(values)}. Pass a dict with the value of each tag.")
        # A C-more Micro has one tag for all capitals of a name.
        fold = str.upper if self.size.micro else str
        used: dict[str, list[tuple[str, frozenset[str], str]]] = {}
        for obj in (o for s in screens for o in s.objects if isinstance(o, StyledObject)):
            for path, name, types in obj.used_tags():
                use = name, types.types, f"{path} of {type(obj).__name__} {obj.name}"
                used.setdefault(fold(name), []).append(use)
        names = {name for uses in used.values() for name, _, _ in uses}
        found, problems, readings = {}, [], Readings(screens, self.tags)
        for key, value in values.items():
            name, value = key.tag_name if isinstance(key, Tag) else str(key), plain(value)
            if isinstance(value, float) and abs(value) < 2**53 and value % 1 == 0:
                value = int(value)
            uses = used.get(fold(name), [])
            if not uses:
                more = "".join(f" Did you mean {each!r}?" for each in nearest(name, names)[:1])
                problems.append(f"values has {name!r}. No object uses that tag.{more}")
                continue
            tag = next((self.tags[each] for each, *_ in uses if each in self.tags), None)
            given: Any = value
            value, problem = number_in(given, tag)
            if isinstance(given, Decimal) and tag and not problem:
                problem = point_problem(given, value, [tag.tag_name], readings)
            if problem:
                problems.append(f"values has {shown(given)} for {name!r}. {problem}")
                continue
            if uses[0][0] in found and found[uses[0][0]] != value:
                problems.append(f"values has two values for {name!r}. Pass one.")
            if two := next((p for p in combinations(uses, 2) if not p[0][1] & p[1][1]), None):
                both = f"{two[0][2]} and {two[1][2]}. Use another tag for one of them."
                problems.append(f"values has {name!r}, and no type of tag fits both {both}")
                continue
            types = {tag.data_type} if tag else frozenset.intersection(*(each[1] for each in uses))
            if problem := held_problem(value, types, tag.data_count if tag else None):
                problems.append(f"values has {shown(value)} for {name!r}. {problem}")
            found |= {each: value for each, *_ in uses}
        if problems:
            raise ValueError("\n".join(dict.fromkeys(problems)))
        return found


def screens_by_number(
    screens: Panel | Iterable[objects.Screen], caller: str
) -> dict[int, objects.Screen]:
    """Return the finished screens of *screens* by number, in the order given.

    *caller* is the function that the error about an open panel names.

    Raises:
        LayoutError: The block of the panel is still open.
        TypeError: *screens* is not a panel or a list of finished screens.
        ValueError: Two screens have the same number.
    """
    expected = "one hmi, or a list of screens such as [*hmi.screens, *other.screens]"
    if isinstance(screens, Panel):
        screens = screens._all_screens(caller)
    return unique_records(
        screens, objects.Screen, lambda screen: screen.number, "number", expected=expected
    )


_GENERATOR = '<meta name="generator" content="pycmore save_preview">'
"""The mark of an ``index.html`` that `Panel.save_preview` may replace."""
_PAGE_HEAD = f"""<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
{_GENERATOR}
<meta name="viewport" content="width=device-width">
<title>Screens</title>
<style>body {{ font-family: sans-serif }} body > svg {{ max-width: 100%; height: auto }}
li {{ overflow-wrap: anywhere; margin-bottom: 0.4em }} small {{ color: #555 }}
table {{ border-collapse: collapse; margin: 0.4em 0 }} td, th {{ border: 1px solid #bbb; padding: 0.2em 0.6em }}
th {{ background: #eee; text-align: left }} p {{ margin: 0.4em 0 }}</style>"""


def _html_table(table: Table) -> str:
    """Return *table* with its title and its advice for the page. A file has only its name, without the folder."""
    places = table.places(lambda file: Path(file).name)
    lines = [("line", *table.columns)]
    lines += [(place, *cells) for place, (_, cells) in zip(places, table.rows, strict=True)]
    rows = []
    for line in lines:
        kind = "td" if rows else "th"
        cells = "".join(f"<{kind}>{escape(cell)}</{kind}>" for cell in line)
        rows.append(f"<tr>{cells}</tr>")
    advice = f"<p>{escape(' '.join(table.advice))}</p>"
    return f"<p>{escape(table.title)}</p><table>{''.join(rows)}</table>{advice}"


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


def _font_problems(theme: Theme, size: PanelSize, file: ThemeFile) -> list[str]:
    """Return a problem for each font of *theme* that a panel of *size* does not have."""
    return [
        f"{item.name} of the theme{file.place(item.name)} is not valid. {problem}"
        for item in fields(theme)
        if isinstance(font := getattr(theme, item.name), Font)
        and (problem := panel_fonts(size.micro).missing(font))
    ]


def _theme_warnings(theme: Theme, size: PanelSize, file: ThemeFile) -> list[Flaw]:
    """Return the warnings about the frame and the fonts of *theme*."""
    return [*(_frame_warning(theme, file) if size.micro else ()), *_small_fonts(theme, file)]


def _small_fonts(theme: Theme, file: ThemeFile) -> list[Flaw]:
    """Return a warning for each font of *theme* that is smaller than the theme allows."""
    advice = ("Use a larger font, or a lower limit in the theme.",)
    found = []
    for name, limit in LIMITS.items():
        font = getattr(theme, name)
        if font is None or font.size >= least_size(theme, name):
            continue
        short = (
            f"The {name} of the theme has {font.size} points{file.place(name)}, below the {limit} of "
            f"{getattr(theme, limit)}{file.place(limit)}"
        )
        text = f"{short}. Set {name} to a larger font, or {limit} to {font.size}."
        found.append(Flaw(text, kind="text", short=short, advice=advice))
    return found


def _frame_warning(theme: Theme, file: ThemeFile) -> list[Flaw]:
    """Return a warning if a C-more Micro does not have the frame of *theme*.

    There is no warning for the frame ``none``, although a button then gets ``simple``. `MATERIAL_LIGHT` has that frame,
    and its user did not choose it.
    """
    frame = FRAME.held(theme.frame)
    near = nearest_frame(frame)
    if near == frame:
        return []
    end = f"A C-more Micro does not have it, so the objects get the nearest one, {shown(near)}."
    text = f"The frame of the theme is {shown(frame)}{file.place('frame')}. {end}"
    # Both sentences are the short line.
    return [Flaw(text, kind="look")]


def _area(name: str, rect: Rect, role: str, theme: Theme) -> StaticText:
    """Return an area of the screen itself with the back color of *role*."""
    return theme.style(StaticText(name, rect, content=Caption(text=_BLANK)), role)


class _Page(_blocks.ScreenBlock):
    """The block of `Screen`, `Popup` and `pages`. The errors name the line that called them."""

    def __init__(
        self,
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
        font: Font | Literal["grow"] | None = None,
        password: PasswordGroups = NO_PASSWORD,
    ) -> None:
        problems, flaws = [*problems], []
        size = _blocks.open_size()
        if isinstance(theme, Theme):
            problems += _font_problems(theme, size, ThemeFile())
            theme = theme.with_fonts(small=size.small)
            flaws += _theme_warnings(theme, size, ThemeFile())
        elif theme is not None:
            problems.append(wrong("theme", theme, "Pass a Theme."))
            theme = None
        if problem := font_problem(font, micro=size.micro):
            problems.append(problem)
            font = None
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
            warned: list[Warned],
        ) -> _Built:
            placed = with_grown_fonts(placed, partial(_said, size=size))
            taken: set[str] = {name.casefold() for name in reserved}
            added = _objects(placed, taken, TITLE_HEIGHT if title_bar else 0)
            problems += _object_problems(added)
            for n, (node, obj) in enumerate(added):
                # `write_ea9` refuses None. So nobody can write the screen before `Panel` sets the number.
                obj = with_fields(obj, {path: None for _, path, _ in _targets(node)})
                obj, texts = obj.with_placed_warnings()
                warned += [_layout.warning(node, text) for text in texts]
                added[n] = node, obj
            for node, obj in () if problems else added:
                flaws = _text_flaws(node, obj, micro=size.micro)
                if size.ea9 and any(each.can_be_gray() for each in obj.for_each_label()):
                    # That warning names a size at which the texts have room too.
                    flaws = [each for each in flaws if isinstance(each[1], FontFlaw)]
                if flaws:
                    rect = obj.whole.rect if obj.whole else obj.rect
                    what = f"is {rect.width} x {rect.height} pixels."
                    if all(isinstance(flaw, FontFlaw) for _, flaw in flaws):
                        what = "has characters that its font does not have."
                    elif node.kind == "group":
                        what = "has too little room for its label."
                    text = " ".join([what, *map("".join, flaws)])
                    # The text says the others too.
                    start, flaw = flaws[0]
                    short = f"{NAME}: {start}{flaw.short}"
                    advice = ("Make it larger, or use a shorter text or a smaller font.",)
                    if all(isinstance(flaw, FontFlaw) for _, flaw in flaws):
                        advice = ("Use other characters, or a font that has them.",)
                    said = Flaw(text, kind="text", short=short, advice=advice)
                    warned.append(_layout.warning(node, obj.about_room(said)))
            return _Built(placed, added, taken)

        def finish(
            number: int,
            title: str,
            built: _Built,
            size: PanelSize,
            problems: list[str],
        ) -> objects.Screen | None:
            look = theme or current_theme()
            behind: list[StyledObject] = [
                _area(_PAGE_NAME, Rect(0, 0, size.width, size.height), "page", look)
            ]
            # Without settings, the screen gets those of the blank screen in the base project.
            settings = page_settings(BLANK_COLOR, password) if password else None
            areas = [Rect(0, 0, size.width, TITLE_HEIGHT)] if title_bar else []
            if size.micro:
                # EA1-PGM warns about objects that overlap, and every object would overlap the page.
                behind, settings = [], page_settings(look.page.back, password)
                if title_bar:
                    areas = _uncovered(areas[0], built.placed)
            for n, area in enumerate(areas):
                name = _free_name(_BAR_NAME, built.taken) if n else _BAR_NAME
                behind.append(_area(name, area, "title", look))
            context = panel_context()
            context.screens.append(self.known_as)
            for node, obj in built.added:
                said = f"{self.said}: {obj.added_by}"
                context.targets.extend(
                    (number, obj.name, said, target) for target in _targets(node)
                )
            if problems:
                return None
            top = TITLE_HEIGHT if title_bar else 0
            context.rooms[number] = Rect(0, top, size.width, size.height - top)
            for node, obj in built.added:
                assert isinstance(node.make, Make)
                context.roles[number, obj.name] = _role_of(obj, node.make)
                context.leaves[number, obj.name] = node
            every = (*behind, *(obj for _, obj in built.added))
            return objects.Screen(number, title, every, settings=settings, panel=whole)

        super().__init__(
            number,
            title,
            gap=gap,
            padding=padding,
            source=_blocks.call_source(2, "Screen"),
            top=TITLE_HEIGHT if title_bar else 0,
            reserved=reserved,
            problems=problems,
            finish=finish,
            bar=(first, (*last, *end)),
            build=build,
        )
        self.known_as = (number if isinstance(number, int) else None, *filter(None, (title, also)))
        self.theme, self.font = theme, font
        self.flaws += flaws
        for argument, to in (("back", back), ("next", next)):
            if type(to) in (int, str) and finds(to, self.known_as):
                short, advice = f"{argument}= is the screen itself", "Pass another screen."
                flaw = Flaw(f"{short}. {advice}", kind="unused", short=short, advice=(advice,))
                self.flaws.append(flaw)


class Screen(_Page):
    """The objects of one screen.

    The title bar shows *title* at the left. ``title_bar=False`` leaves the bar out. *gap*, *padding* and
    *theme* replace those of the panel for this screen.

    *font* is that of `row`, for all objects of the screen. So with ``font="grow"``, all buttons of the screen have
    one size. The title bar and the objects of a `title_bar` block keep the fonts of the theme. To change the font of
    such an object, pass ``font=`` to it, or to a `row` in the `title_bar` block.

    *back* and *next* are the numbers or the titles of other screens. The title bar then has a
    `screen_button` with the text "Back" or "Next" at its right end. If a screen of the panel has *next*, the
    place of Next stays empty on the others, so that Back does not move when the operator changes screens. For
    a button with another text, use `title_bar`.

    A title, as in ``back="Overview"``, finds a screen of the same `Panel` block, also a later one. These
    rules hold for every argument that accepts a title:

    - Capitals, spaces and line breaks must match exactly. If two screens have the title, pass the number.
    - A string is always a title. So ``"2"`` finds a screen with the title "2", and not screen 2.
    - The title that you pass to `pages` finds the first of its screens. "Pumps 2 of 3" finds the second.
      There is one exception. If the ``next=`` of those `pages` leads to this screen, ``back=`` with their
      title finds the last of them.
    - A screen has one title for all languages.
    - A title that no screen has is an error when the `Panel` block closes. `write_ea9` checks a number.

    *password* names the password groups that can open the screen, such as ``password="Managers"`` or
    ``password=["Managers", "Engineers"]``. The groups are Managers, Engineers, Supervisors, Maintenance, Shift 1
    Operators, Shift 2 Operators, Shift 3 Operators and General. Capitals do not matter. pycmore does not write the
    passwords of the groups, because they belong to the project. Set them in C-more.

    If the screen has a problem, the `Panel` block raises `LayoutError` when it closes. If something on
    it only does not fit, the `LayoutWarning` of the block has a line about it.
    """

    def __init__(
        self,
        number: int,
        title: str = "",
        *,
        back: int | str | None = None,
        next: int | str | None = None,
        title_bar: bool = True,
        gap: int | None = None,
        padding: int | tuple[int, int] | None = None,
        theme: Theme | None = None,
        font: Font | Literal["grow"] | None = None,
        password: PasswordGroup | Sequence[PasswordGroup] | None = None,
    ) -> None:
        problems: list[str] = []
        groups = password_groups(password, problems)
        super().__init__(
            number,
            title,
            back,
            next,
            title_bar,
            gap,
            padding,
            problems=problems,
            theme=theme,
            font=font,
            password=groups,
        )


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
    font: Font | Literal["grow"] | None = None,
    password: PasswordGroup | Sequence[PasswordGroup] | None = None,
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

    The body of the loop is like that of a `Screen` block, and *gap*, *padding*, *font* and *password* are those of
    `Screen`. With ``font="grow"``, each screen finds its own sizes. Each screen has the groups of *password*.
    Do not leave the loop with ``break``, ``return`` or an exception.

    Raises:
        LayoutError: *title*, *items*, *per_screen*, *start*, *font* or *password* is not allowed.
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
    if problem := font_problem(font, micro=_blocks.is_micro()):
        problems.append(problem)
    groups = password_groups(password, problems)
    if problems:
        raise LayoutError([f"pages() at {source}: {problem}" for problem in problems])
    rest = list(items)
    parts = [rest[n : n + per_screen] for n in range(0, len(rest), per_screen)]
    call = _blocks.Loop("pages", source)
    return _page_loop(call, title, parts, start, back, next, gap, padding, font, groups)


def _page_loop(
    call: _blocks.Loop,
    title: str,
    parts: list[list[_Item]],
    start: int,
    back: int | str | None,
    next: int | str | None,
    gap: int | None,
    padding: int | tuple[int, int] | None,
    font: Font | Literal["grow"] | None,
    password: PasswordGroups,
) -> Iterator[list[_Item]]:
    """Open a screen for each of *parts*. This is a generator, so nothing here runs without a loop."""
    call.begin()
    last = start + len(parts) - 1
    panel_context().pages.append((start, last, title, plain(next)))
    for number, part in enumerate(parts, start):
        shown_title = f"{number - start + 1} of {len(parts)}"
        if title.strip():
            shown_title = title if len(parts) == 1 else f"{title} {shown_title}"
        block = _Page(
            number,
            shown_title,
            back=number - 1 if number > start else back,
            next=number + 1 if number < last else next,
            title_bar=True,
            gap=gap,
            padding=padding,
            also="" if number > start else title,
            font=font,
            password=password,
        )
        block._name = "pages"  # `_blocks` then finds the body of the screen in the loop.
        with block:
            yield part


class Popup(_Page):
    """The objects of a window that opens over a screen while the bit *tag* is on:

        with Screen(1, "Pumps"):
            screen_button("Pump 1", to="Pump 1")
        with Popup(101, "Pump 1", tag="Show_Pump1"):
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
    edge of the title bar. *gap*, *padding* and *font* are those of `Screen`. The button that closes the
    window keeps the font of the theme.

    A window opens without a password, so *password* accepts only None. Pass ``password=`` to each `Screen` that opens
    the window. The start screen opens without one too, so open the window from another screen.

    In C-more, the contents are a screen of the project, with the number *number*. In C-more's simulator:

    - The window that opened last lies on top. A keypad opens over it.
    - A touch on an empty part of a window presses nothing below it.
    - A `screen_button` in a window changes the whole panel to the other screen. The bit stays on, so the
      window is open again when the operator comes back.

    A C-more Micro has no such window. Use a screen with ``back=`` there.
    """

    def __init__(
        self,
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
        font: Font | Literal["grow"] | None = None,
        password: None = None,
    ) -> None:
        problems: list[str] = []
        context, source = panel_context(), _blocks.call_source(1, "Popup")
        theme = context.theme
        if password is not None:
            # The value is left out, because it can be a password.
            problems.append(
                f"password= has no effect on a Popup. {NO_WINDOW_PASSWORD} Pass password= to each Screen that opens "
                f"the window. {NOT_FROM_START}"
            )
        if type(modal) is not bool:
            problems.append(wrong("modal", modal, "Pass True or False."))
        if isinstance(tag, Tag) and (problem := context.tags.add(tag, f"Popup() at {source}")):
            problems.append(problem)
        window = ShowPopupWindow(
            "?",
            NO_RECT,
            window_type=WindowType.MODAL if modal else WindowType.MODELESS,
            hidden=True,
            added_by=AddedBy(f"Popup() at {source}", Site("Popup()", source)),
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
        super().__init__(
            number, title, None, None, True, gap, padding, end=end, problems=problems, font=font
        )
        self._name = "Popup"
        self.window = width, height
        screens = tuple(over) if several and isinstance(over, Sequence) else (over,)
        screens = tuple(map(plain, screens))
        context.windows.append(
            Window(
                self,
                theme.style(window, "title"),
                None if over is None else screens,
                None if at is None else at[:2],
            )
        )


def _bar_make(button: StyledObject | None, name: str, theme: Theme, **more: Any) -> Make:
    way = "Use a theme with a smaller button_font"
    return Make(button, name, theme, "secondary", way=way, **more)


def _bar_button(make: Make, argument: str, source: Source, width: int = 0) -> _layout.Leaf:
    """Return the button of *argument* in the title bar. It is at least *width* pixels wide."""
    size = SMALL_TITLE_BUTTON if _blocks.is_small() else TITLE_BUTTON
    size = max(size[0] or 0, width), size[1]
    return _layout.Leaf(make, f"the {argument}= button", size, pressable=True, source=source)


def _title_bar(
    title: str,
    back: object,
    next: object,
    source: Source,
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
    font: Font | Literal["grow"] | None = None,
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
    a 4 inch panel. *font* is that of `row`. The label of the group keeps the `button_font` of the theme.

    C-more gets a Rectangle for the panel and a StaticText for the label. The panel comes before the
    objects, so C-more draws it behind them. A group has no ``visible=``, because that would hide
    the panel and leave the objects. On a C-more Micro, the panel is a frame without a fill.
    """
    source = _blocks.call_source(1, "group")
    theme = current_theme()
    label_font = theme.button_font
    problems: list[str] = []
    held = held_text("label", label, problems) if label is not None else None
    if held is None and not problems or held and not held.strip():
        problems.append(wrong("label", label, 'Pass a text, or "" for a panel without a label.'))
    caption = Caption(text=held, font=label_font, alignment=Alignment.LEFT)
    title = apply(
        StaticText("?", NO_RECT),
        "label",
        label,
        lambda old: replace(old, content=caption),
        problems,
    )
    lines = text_lines(held, label_font, kerned=False)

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
        return _layout.Leaf(
            Make(
                obj,
                object_name(prefix, held or ""),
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
        # The samples of AutomationDirect have only rectangles without a fill behind other objects.
        panel = replace(panel, fill=False)
    return _blocks.ContainerBlock(
        "group",
        _layout.Options(width, height, grow, at, horizontal, vertical, on_top),
        source,
        gap,
        padding,
        backdrop=leaf((panel, "GR", "panel"), None, []),
        first=() if held == "" else (leaf((title, "ST", "label"), label_height, problems, *inset),),
        font=font,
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
    font: Font | Literal["grow"] | None = None,
) -> _blocks.ContainerBlock:
    """Place the objects of the block in one spot, one above the other:

        with stack():
            lamp("Pump 1", tag="Pump1_Fault", role="danger", on="FAULT", visible="Pump1_Fault")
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

    On a C-more Micro, you get a warning if more than one can show at a time, because EA1-PGM warns that
    overlapping objects may not work on the panel. There is no warning if only one shows at a time. For two
    objects, pass ``visible="Fault"`` to one and ``visible=when("Fault", "==", 0)`` to the other. For more,
    compare one number with another value in each ``visible=``.
    """
    options = _layout.Options(width, height, grow, at, horizontal, vertical, on_top)
    source = _blocks.call_source(1, "stack")
    return _blocks.ContainerBlock("stack", options, source, None, 0, finish=_stacked, font=font)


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
        return node  # The layout warns about all objects of the stack at once.
    warnings = list(node.warnings)
    if node.condition is None:
        text = (
            f"has no visible=, so it always lies above {_layout.name_of(lower[-1])}. Give it a visible=, "
            "or write it last."
        )
        short = f"{NAME} has no visible=, so it always hides {OTHERS}"
        advice = "In a stack, give each object but the last one a visible=."
        # It hides them all, and each Stop of them is in the line.
        others = tuple(map(_layout.site_of, reversed(lower)))
        warnings.append(Flaw(text, kind="overlap", short=short, others=others, advice=advice))
    own = _area_to_press(node)
    make: Any = node.make
    kind = type(make.obj).__name__
    if own is not None and kind in STOPS_PRESS:
        return replace(node, warnings=tuple(warnings))
    goes = "goes" if kind in PASSES_PRESS else "may go"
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
        text = (
            f"can lie above {_layout.name_of(each)}. A touch {goes} through {'its label' if own else 'it'}, so it may press "
            "the object that the operator does not see. Give the lower one a visible= that is false while this "
            "one shows."
        )
        short = f"a touch {goes} through {NAME}, so it may press {OTHERS} below it"
        advice = "Give the lower object a visible= that is false while the upper one shows."
        others = (_layout.site_of(each),)
        warnings.append(Flaw(text, kind="overlap", short=short, others=others, advice=advice))
        break
    return replace(node, warnings=tuple(warnings))


def _area_to_press(node: _layout.Leaf) -> tuple[float, float, float, float] | None:
    """Return the edges of what an operator can press, in a rectangle with room for every label."""
    # `node.pressable` is about the size of a finger, so it is False for an alarm list.
    made: Any = node.make(Rect(0, 0, 1000, 1000))
    return made.area_to_press()


def _check_screen(number: object, title: object, title_bar: bool, problems: list[str]) -> str:
    """Add to *problems* what a screen of the project cannot hold. Return the title to write."""
    held = held_text("title", title, problems)
    screen = objects.Screen(1, "")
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


def _text_flaws(
    node: _layout.Leaf, obj: StyledObject, *, micro: bool
) -> list[tuple[str, TextFlaw]]:
    """Return the `StyledObject.text_flaws` of *obj*, an object of *node*, for one warning about its call."""
    assert isinstance(node.make, Make)
    # The preview calls this for the same objects, so it marks each text that gets a warning.
    way, circle_way = node.make.way, node.make.circle_way
    flaws = obj.text_flaws(micro=micro, way=way, circle_way=circle_way)
    if (whole := obj.whole) is None:
        return flaws
    # The first part says what does not fit in the others.
    more = [("", flaw) for flaw in whole.flaws]
    if obj.is_label:
        flaws = [
            each for each in flaws if isinstance(each[1], FontFlaw) and each[1] not in whole.flaws
        ]
        more = []
    advice = f" {whole.way}."
    flaws = [(start, flaw.but(flaw.removesuffix(advice))) for start, flaw in flaws] + more
    if any(not isinstance(flaw, FontFlaw) for _, flaw in flaws) and whole.way:
        flaws.append(("", TextFlaw(advice.strip())))
    return flaws


def _said(node: _layout.Leaf, rect: Rect, size: PanelSize, *, grown: bool) -> Said:
    """Return everything that a panel of *size* says about the object of *node* in *rect*.

    With *grown*, `Said.types` counts only the types whose number leaves the margin, and `Said.word` leaves it too.
    """
    make: Any = node.make
    refused, warned = _layout.size_messages(
        node, rect.width, rect.height, touch=size.touch, micro=size.micro
    )
    styled = replace(make(rect), ea9=size.ea9, exponents=size.exponents)
    margin, cut = styled.grow_margin(), bool(refused)
    found, tight = [*refused, *warned], []
    for obj in styled.parts():
        problems = _object_problems([(node, obj)])
        _, texts = obj.with_placed_warnings()
        flaws = _text_flaws(node, obj, micro=size.micro)
        cut = cut or bool(problems or size_flaws(flaw for _, flaw in flaws))
        found += [*problems, *texts, *map("".join, flaws)]
        if margin and not cut:
            canvas = Canvas(micro=size.micro, margin=margin)
            for _, each in obj.languages():
                for state in each.states():
                    each.draw(canvas, state)
            tight += size_flaws(canvas.flaws)
    if cut:
        return Said(frozenset(found), cut)
    # The checks of a number and of a text from a tag have no canvas. A number has one line, so it has the same line
    # in a smaller object.
    less = 2 * margin if grown else 0
    least = make(replace(rect, width=max(rect.width - less, 1), height=max(rect.height - less, 1)))
    known = make.obj.from_call[1]
    types = [
        name
        for name, project in _projects_of_each_type(styled, known).items()
        if not least.size_problem(least.rect, touch=size.touch, project=project)
        and not any(obj.all_problems(project) for obj in least.parts())
    ]
    word = max(obj.longest_word(known) for obj in least.parts())
    return Said(frozenset(found), cut, frozenset(tight), frozenset(types), word)


def _projects_of_each_type(
    obj: StyledObject, project: ProjectContents
) -> dict[str, ProjectContents]:
    """Return *project* with each data type that the unknown tags of *obj* can have, by the name of the type.

    If it has no unknown tag with a number, return only *project*, with the name "".
    """
    unknown = {
        name: types.types
        for _, name, types in obj.used_tags()
        if name not in project.tags and types.types <= TYPE_DIGITS.keys()
    }
    found = {}
    for each in sorted(frozenset().union(*unknown.values())):
        tags = {name: Tag(name, each) for name, types in unknown.items() if each in types}
        found[each] = replace(project, tags={**project.tags, **tags})
    return found or {"": project}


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
        call = _added_by(item.node)
        size = _blocks.open_size()
        obj = replace(obj, name=name, added_by=call, known_tags=make.tags)
        obj = replace(obj, ea9=size.ea9, exponents=size.exponents)
        for part in with_free_names(obj.parts(), taken):
            drawn.append((part, _role_of(part, make)))
            found.append((item.node, part))
    return found


_NUMBERS = count(1)


def _added_by(node: _layout.Leaf) -> AddedBy:
    site = _layout.site_of(node)._replace(number=next(_NUMBERS))
    return AddedBy(_layout.name_of(node), site)


def with_free_names(parts: Iterable[StyledObject], taken: set[str]) -> Iterator[StyledObject]:
    """Yield the objects of `StyledObject.parts`, each after the first with a name that *taken* does not have.

    *taken* must have the names of all calls of the screen. A name that the user wrote then stays as it is.
    """
    for n, part in enumerate(parts):
        yield replace(part, name=_free_name(part.name, taken)) if n else part


def _role_of(obj: StyledObject, make: Make) -> str:
    """Return the role of *obj*, the object of *make* or one of its `parts`."""
    return make.role if make.role in make.theme.known_roles(obj.ROLES) else obj.ROLES[0]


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
