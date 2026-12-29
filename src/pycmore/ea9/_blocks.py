"""Collect the tree of each screen from ``with`` blocks.

A call such as `PanelBlock`, `screen` or `row` returns a block for a ``with`` statement, and `place` adds
an object to the open block. When a screen closes, `_layout.arrange` calculates the rectangles, and the
*finish* function of the screen builds it::

    with PanelBlock(PANEL_7IN) as hmi:
        with screen(1, "Pumps", finish=build_screen):
            with row():
                button("Run", grow=1)  # a function that calls `place`
                spacer()

    hmi.screens  # what `build_screen` returned for each screen

`_layout` describes the rules of rows, columns and grids. `_panels` has the sizes of the panels.

**with.** Use each call to `PanelBlock`, `screen`, `row`, `column`, `group` or `grid` in one ``with``
statement. When a screen or a panel closes, it reports each call in it that had no ``with``
statement. It also reports each block in it that was still open, that ended because its
generator was closed, or that ended before a block that was opened after it. If your own
exception ends a block, the block and everything in it are left out, and nothing is reported.
A call in the wrong place ends the panel. Its error also lists the problems of the calls before it,
except those that pycmore can find only when the blocks are closed, such as an overlap.
`row`, `column`, `group` and `grid` raise at once if no screen is open. If you call `screen` or
`PanelBlock` outside every block and forget ``with``, nothing reports it.
"""

from __future__ import annotations

import contextlib
import inspect
import sys
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from types import FrameType
from typing import Any, Literal, Self

from ._fonts import Font, font_problem
from ._layout import (
    MAX_SIDE,
    REFUSED_OPTIONS,
    Box,
    Layout,
    Leaf,
    Node,
    Options,
    Placed,
    Spacer,
    advise_grow,
    arrange,
    called_of,
    leaves,
    name_of,
    window_size,
)
from ._panels import PANEL_7IN, PanelSize
from ._rect import Rect
from ._sizes import GAP, SMALL_GAP, TITLE_GAP
from ._values import is_whole, one_line, shown
from ._warned import NOWHERE, LayoutWarning, Source, Warned, issue_at, merged, short_text


class LayoutError(ValueError):
    """Raised when pycmore cannot build a screen, or a layout function is called in the wrong place."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("\n".join(self.problems))
        #: The row, column, group or grid that the error ended, for the checks of what is in it.
        self.unfinished: tuple[Box, ...] = ()
        #: The blocks that were open when the error was raised.
        self.inside = _STACK.get()


@dataclass
class _Open:
    """A block that is open. `screens` is for a panel only."""

    kind: str
    size: PanelSize
    gap: int
    padding: int | tuple[int, int]
    children: list[Node] = field(default_factory=list)
    screens: list[Any] = field(default_factory=list)
    #: The problems and the numbers of the screens that have closed. For a panel only.
    problems: list[str] = field(default_factory=list)
    numbers: list[object] = field(default_factory=list)
    #: The warnings about the screens that have closed. For a panel only.
    warnings: list[Warned] = field(default_factory=list)
    #: The layout of each screen that has closed. For a panel only.
    layouts: list[Layout] = field(default_factory=list)
    #: What the function that called `panel` gave it.
    context: object = None
    #: `ScreenBlock.known_as` of the screen. For a screen only.
    known_as: tuple[object, ...] = ()
    #: The theme of the screen, or None for that of the panel. For a screen only.
    theme: Any = None
    #: What the caller passed as ``font=`` for the objects in the block.
    font: Font | Literal["grow"] | None = None
    #: The calls in this block that no `with` statement has used.
    unopened: list[_Block] = field(default_factory=list)
    #: The blocks that a `with` statement opened in this one: the screens of a panel, or the
    #: rows, columns and grids of a screen. The rows, columns and grids of a screen share
    #: both lists with the screen.
    opened: list[_Block] = field(default_factory=list)
    #: The frame that has the body of the screen, while the screen is open.
    frame: FrameType | None = None
    #: The place of the call in the code of the caller.
    source: Source = NOWHERE
    #: How many calls of each kind in the screen had each place in the source.
    calls: Counter[str] = field(default_factory=Counter)


_STACK: ContextVar[tuple[_Open, ...]] = ContextVar("pycmore_layout", default=())
gives_advice: ContextVar[bool] = ContextVar("pycmore_gives_advice", default=True)
"""Whether a panel builds its screens again to find a change after which everything fits.

`pycmore.ea9._script` turns this off, because it builds each screen several times and only counts the warnings.
The panel then has no list of the numbers to check either.
"""


def line_of(frame: FrameType) -> str:
    return f"{frame.f_code.co_filename}:{frame.f_lineno}"


def _body(frame: FrameType) -> FrameType:
    """Return the frame with the body of a `with` statement that *frame* runs.

    A function that `contextlib.contextmanager` decorates runs the `with` statement and then
    yields. The body is in the code that called it.
    """
    while (
        frame.f_code.co_flags & inspect.CO_GENERATOR
        and frame.f_back is not None
        and frame.f_back.f_code.co_filename == contextlib.__file__
        and frame.f_back.f_back is not None
    ):
        frame = frame.f_back.f_back
    return frame


def call_source(up: int, call_name: str) -> Source:
    """Return the line of the frame *up* levels above the caller of this function.

    In an open screen, the result can have notes in parentheses. ``called from`` names the
    line in the body of the screen that led to the call. ``call 2`` says that the screen
    reaches the same lines for a second call to *call_name*, as in a loop.
    """
    call = sys._getframe(up + 1)
    source = Source(call.f_code.co_filename, call.f_lineno)
    screen = next((block for block in _STACK.get() if block.frame is not None), None)
    if screen is None:
        return source
    notes = []
    frame = call
    while frame is not None and frame is not screen.frame:
        frame = frame.f_back
    if frame is not None and frame is not call:
        notes.append(f"called from {line_of(frame)}")
    place_in_source = " ".join([str(source), *notes])
    counted = f"{call_name} {place_in_source}"
    screen.calls[counted] += 1
    if (number := screen.calls[counted]) > 1:
        notes.append(f"call {number}")
    return replace(source, notes=f" ({', '.join(notes)})") if notes else source


def context() -> object:
    """Return the *context* of the open panel, or None."""
    stack = _STACK.get()
    return stack[-1].context if stack else None


def is_small() -> bool:
    """Return True if the open panel is a 4 inch panel."""
    stack = _STACK.get()
    return bool(stack) and stack[-1].size.small


def is_micro() -> bool:
    """Return True if the open panel is a C-more Micro."""
    stack = _STACK.get()
    return bool(stack) and stack[-1].size.micro


def open_screen() -> tuple[object, ...]:
    """Return the number and the titles of the open screen, or () if no screen is open."""
    return next((block.known_as for block in _STACK.get() if block.kind == "screen"), ())


def open_theme() -> Any:
    """Return the theme of the open screen, or None if no screen is open or it has none of its own."""
    return next((block.theme for block in _STACK.get() if block.kind == "screen"), None)


def open_font() -> tuple[Font | Literal["grow"] | None, object]:
    """Return the ``font=`` of the innermost open block that has one, and that block.

    Return None two times if no block has one. The objects in a title bar do not get the font of a block around
    the bar.
    """
    for block in reversed(_STACK.get()):
        if block.font is not None:
            return block.font, block
        if block.kind == "title_bar":
            break
    return None, None


def open_size() -> PanelSize:
    """Return the size of the open panel, or `PANEL_7IN` if no panel is open."""
    stack = _STACK.get()
    return stack[-1].size if stack else PANEL_7IN


def container() -> str | None:
    """Return the kind of the innermost open block, such as "row", or None."""
    stack = _STACK.get()
    return stack[-1].kind if stack else None


def refused_options() -> Collection[str]:
    """Return the options that an object in the innermost open block cannot have, such as "at"."""
    # `container()` returns "title_bar", and the key of `REFUSED_OPTIONS` is "title bar".
    return REFUSED_OPTIONS.get((container() or "").replace("_", " "), ())


def in_title_bar() -> bool:
    """Return True if a `title_bar` block is open."""
    return any(block.kind == "title_bar" for block in _STACK.get())


def _inside() -> str:
    """Return a sentence with the innermost open block, or "" if there is none."""
    stack = _STACK.get()
    return f" It is inside {stack[-1].kind}() at {stack[-1].source}." if stack else ""


def _innermost(call: str, source: Source, *objects: Leaf) -> _Open:
    """Return the block that a call to *call* adds *objects* to."""
    stack = _STACK.get()
    if not stack or stack[-1].kind == "panel":
        own = [f"{name_of(leaf)}: {problem}" for leaf in objects for problem in leaf.problems]
        raise LayoutError([f"{call}() at {source} must be called inside a screen() block.", *own])
    return stack[-1]


class _Block:
    """One call that a `with` statement must use, once.

    The `with` statement pushes an `_Open` on entry and removes it on exit.
    """

    def __init__(self, name: str, source: Source) -> None:
        self._name = name
        self._source = source
        self._open: _Open | None = None
        #: None until the block ends, "" if it ended as a `with` block does, and otherwise
        #: what went wrong.
        self._fault: str | None = None
        stack = _STACK.get()
        # Outside every block, nothing closes that could report a missing `with`.
        self._waiting = stack[-1].unopened if stack else None
        if self._waiting is not None:
            self._waiting.append(self)

    def _claim(self) -> None:
        """Note that a `with` statement uses the call, and refuse a second one."""
        if self._waiting is not None and self in self._waiting:
            self._waiting.remove(self)
        if self._open is not None:
            raise LayoutError(
                [
                    f"{self._name}() at {self._source} was already used in a with statement. Call "
                    f"{self._name}() again for each with statement."
                ]
            )

    def _push(self, block: _Open) -> None:
        self._open = block
        block.source = self._source
        _STACK.set((*_STACK.get(), block))

    def _end(self, kind: object, *, holds_blocks: bool) -> None:
        """Remove the block from the stack, and note how it ended.

        A screen or a panel *holds_blocks*. It also removes the blocks that are still open
        inside it, and it reports them. A row, column or grid removes only itself, so that
        the blocks of other code stay open.
        """
        stack = _STACK.get()
        innermost = bool(stack) and stack[-1] is self._open
        for index, block in enumerate(stack):
            if block is self._open:
                after = () if holds_blocks else stack[index + 1 :]
                _STACK.set((*stack[:index], *after))
        if isinstance(kind, type) and issubclass(kind, GeneratorExit):
            self._fault = "was in a generator that was closed before the block ended"
        elif not holds_blocks and not innermost:
            self._fault = "ended while a block that was opened after it was still open"
        else:
            self._fault = ""

    def _never_used(self) -> str:
        """Return the problem of a call that no `with` statement has used."""
        return f'{self._name}() at {self._source} was never opened. Write "with {self._name}():".'

    def _lost(self, error: LayoutError | None) -> list[str]:
        """Return a problem for each call and block in this one that can lose objects.

        If an *error* ended this block, it can also leave a generator with an open block, or end the loop
        over `pages` that it was raised in. That is no problem then.
        """
        assert self._open is not None
        problems = [call._never_used() for call in self._open.unopened]
        for block in self._open.opened:
            if block._fault == "" or (block._fault is None and error):
                continue
            if block._name == "pages":
                if not (error and any(each is block._open for each in error.inside)):
                    problems.append(
                        f"pages() at {block._source}: the loop did not run to its end, so screens are "
                        "missing. Do not leave it with break, return or an exception."
                    )
                continue
            fault = block._fault or f"was still open when the {self._name} closed"
            problems.append(
                f"{block._name}() at {block._source} {fault}. Open each block with a with "
                "statement, and run a generator that has a with block to its end."
            )
        return problems


class Loop(_Block):
    """A call that a `for` statement must use, such as `pages`. The panel reports one without a loop."""

    def begin(self) -> None:
        """Note that the loop has started."""
        self._claim()

    def _never_used(self) -> str:
        return (
            f"{self._name}() at {self._source} is not in a loop, so it adds no screen. Write "
            f'"for part in {self._name}(...):".'
        )


class PanelBlock(_Block):
    """The screens of a panel.

    *gap* is the gap of each screen, row, column and grid that is given none. *padding* is
    the padding of each screen that is given none. It is one number, or two: left and right,
    then top and bottom. Without them, both are 16 pixels, or 8 on a 4 inch panel. `context`
    returns *context* inside the panel. *source* is the line that made the panel, or None for the line that
    calls this. *font* is what `open_font` returns for its objects.

    Raises:
        LayoutError: a value is not allowed.
    """

    def __init__(
        self,
        size: PanelSize,
        *,
        gap: int | None = None,
        padding: int | tuple[int, int] | None = None,
        context: Any = None,
        source: Source | None = None,
        font: Font | Literal["grow"] | None = None,
    ) -> None:
        source = source or call_source(1, "panel")
        standard = SMALL_GAP if isinstance(size, PanelSize) and size.small else GAP
        gap = standard if gap is None else gap
        padding = standard if padding is None else padding
        if problems := _panel_problems(size, gap, padding):
            raise LayoutError([f"panel() at {source} has {each}" for each in problems])
        super().__init__("panel", source)
        self._context = context
        self._size = size
        self._gap = gap
        self._padding = padding
        self._font: Font | Literal["grow"] | None = font
        self._screens: list[Any] = []
        self._warnings: list[Warned] = []
        #: What `advise_grow` calls for the messages about all screens together.
        self._more: Callable[[Mapping[object, Any]], Collection[str]] = lambda built: ()

    @property
    def size(self) -> PanelSize:
        """The size of the panel."""
        return self._size

    @property
    def warnings(self) -> tuple[str, ...]:
        """The whole text of each warning so far: about the theme, and about each closed screen.

        The `LayoutWarning` of the panel has a short line for each place. Objects on several screens can share one text
        here, with a table that has the line of each.
        """
        return tuple(text for _, text in merged(self._warnings))

    def _warn(self, text: str) -> None:
        """Add a warning about the call of `panel`."""
        self._warnings.append(Warned(self._source, text))

    @property
    def screens(self) -> tuple[Any, ...]:
        """The screens whose `screen` block closed without an error.

        Each is what the *finish* function of its screen returned.
        """
        return tuple(self._screens)

    def __enter__(self) -> Self:
        self._claim()
        if _STACK.get():
            raise LayoutError(
                [f"panel() at {self._source} cannot be inside another block.{_inside()}"]
            )
        self._push(
            _Open(
                "panel",
                self.size,
                self._gap,
                self._padding,
                screens=self._screens,
                warnings=self._warnings,
                context=self._context,
                font=self._font,
            )
        )
        return self

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._end(kind, holds_blocks=True)
        assert self._open is not None
        found = self._open.problems
        if kind is None or isinstance(error, LayoutError):
            # A call without `with` comes first, because it can be the reason for the others.
            ended = error if isinstance(error, LayoutError) else None
            problems = [*self._lost(ended), *found]
            if ended:
                problems += ended.problems
            if not problems and gives_advice.get():
                # `advise_grow` builds screens again, and that asks for the size and the theme of the open panel.
                token = _STACK.set((self._open,))
                try:
                    self._warnings[:] = advise_grow(self._open.layouts, self._warnings, self._more)
                    # This module needs `_calls`, which imports this one.
                    from ._advice import advise_smaller

                    self._warnings[:] = advise_smaller(
                        self._open.layouts, self._warnings, self._more
                    )
                finally:
                    _STACK.reset(token)
            try:
                if self._warnings:
                    end = "The LayoutError says what stops pycmore."
                    if not problems:
                        end = "None of them stops pycmore. save_preview() explains each one in index.html."
                    text = short_text(self._warnings, end)
                    warning = LayoutWarning(text, merged(self._warnings))
                    issue_at(warning, self._source, "panel")
            finally:
                # The error also comes if a filter turns the warnings into errors.
                if problems:
                    raise LayoutError(problems) from ended
        elif found and isinstance(error, Exception):
            error.add_note("\n".join(["The screens before this error have problems too:", *found]))


Build = Callable[[tuple[Placed, ...], PanelSize, list[str], list[Warned]], Any]
"""Return the objects of a screen. Add the problems and the warnings about them to the two lists. The panel
can call this again for another layout of the screen, so it must change nothing else."""

Finish = Callable[[int, str, Any, PanelSize, list[str]], object]
"""Return the screen from what `Build` returned. The list has the problems of the screen. If there is one, return
None."""


class ScreenBlock(_Block):
    def __init__(
        self,
        number: int,
        title: str,
        gap: int | None,
        padding: int | tuple[int, int] | None,
        source: Source,
        top: int,
        reserved: Sequence[str],
        problems: Sequence[str],
        finish: Finish,
        bar: tuple[Sequence[Node], Sequence[Node]],
        build: Build,
    ) -> None:
        super().__init__("screen", source)
        #: The texts of further warnings about the screen.
        self.flaws: list[str] = []
        self.top = top
        self.bar = bar
        self.reserved = reserved
        self.problems = problems
        self.finish = finish
        self.build = build
        self.number = number
        self.title = title
        #: The number of the screen and the titles that find it.
        self.known_as: tuple[object, ...] = (number, title)
        #: The theme of the screen, or None for that of the panel.
        self.theme: Any = None
        #: What `open_font` returns for its objects.
        self.font: Font | Literal["grow"] | None = None
        self.gap = gap
        self.padding = padding
        #: The width and the height of a window, if this is the screen that a window shows. For one that is
        #: None, the objects decide.
        self.window: tuple[int | None, int | None] | None = None
        #: What `lay_out` needs of the block after its end, or None.
        self.closed: Any = None

    def __enter__(self) -> None:
        self._claim()
        stack = _STACK.get()
        if len(stack) != 1:
            forgotten = (
                "" if stack else ' No panel is open. Write "with panel(...):" around the screens.'
            )
            raise LayoutError(
                [
                    f"{self._name}() at {self._source} must be called directly inside a panel() block."
                    f"{_inside()}{forgotten}",
                    *(f"{self._name}() at {self._source}: {problem}" for problem in self.problems),
                ]
            )
        panel = stack[0]
        self._panel = panel
        panel.opened.append(self)
        body = sys._getframe(1)
        # The generator of `pages` runs the `with` statement, and the body is in the loop.
        body = body.f_back if self._name == "pages" else _body(body)
        self._push(
            _Open(
                "screen",
                panel.size,
                panel.gap,
                panel.padding,
                context=panel.context,
                known_as=self.known_as,
                theme=self.theme,
                font=self.font,
                frame=body,
            )
        )

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._end(kind, holds_blocks=True)
        block = self._open
        assert block is not None
        # The frame refers to this block through its local variables.
        block.frame = None
        # After a call in the wrong place, the checks still run for what came before it.
        ended = error if isinstance(error, LayoutError) else None
        if kind is not None and ended is None:
            return
        finished = ended is None
        problems = self._lost(ended)
        if not is_whole(self.number, 1):
            problems.append(
                f"the screen at {self._source} has number={shown(self.number)}. Use a whole number of "
                "1 or more."
            )
        elif self.number in self._panel.numbers:
            problems.append(f"the screen at {self._source} has the number of an earlier screen.")
        self._panel.numbers.append(self.number)
        below: list[Node] = []
        in_bar = list(self.bar[0])
        for child in (*block.children, *(ended.unfinished if ended else ())):
            if not (isinstance(child, Box) and child.kind == "title_bar"):
                below.append(child)
                continue
            if self.top:
                in_bar += child.children
            else:
                # The layout checks the objects all the same, so that one error has all problems.
                below += child.children
                problems.append(
                    f"title_bar() at {child.source} is in a screen without a title bar. Remove "
                    "title_bar=False from the screen."
                )
        self.closed = block, below, in_bar, problems, finished
        self.lay_out()

    def lay_out(self) -> None:
        """Place the objects of the closed block, and add the screen to the panel."""
        block, below, in_bar, (*problems,), finished = self.closed
        bar = Box("title bar", (*in_bar, *self.bar[1]), gap=TITLE_GAP, source=self._source)
        box = Box(
            "screen",
            tuple(below),
            gap=block.gap if self.gap is None else self.gap,
            padding=block.padding if self.padding is None else self.padding,
            source=self._source,
        )
        size, top = block.size, self.top
        if self.window:
            size = window_size(self.window, bar, box, top, size)
        problems += [f"{self._name}() at {self._source}: {problem}" for problem in self.problems]
        if size.height <= top:
            problems.append(
                f"the screen at {self._source} has a title bar of {top} pixels, and the panel is "
                f"{size.height} pixels high. Set title_bar=False."
            )
            top = 0
        before = tuple(problems)

        def again(change: Callable[[Box], Box]) -> tuple[Any, list[str], list[Warned]]:
            placed, found, warned = arrange(
                change(box),
                Rect(0, top, size.width, size.height - top),
                touch=size.touch,
                reserved=self.reserved,
                micro=size.micro,
                finished=finished,
                bar=(change(bar), Rect(0, 0, size.width, top)) if top else None,
            )
            problems = [*before, *found]
            return self.build(placed, size, problems, warned), problems, warned

        built, problems, warned = again(lambda tree: tree)
        objects = (*(leaves(bar) if top else ()), *leaves(box))
        self._panel.layouts.append(Layout(self.number, objects, tuple(warned), again))
        title = f' "{one_line(self.title)}"' if self.title else ""
        # `one_line` cannot take the `str` of a number with too many digits.
        self.said = name = f"Screen {shown(self.number)}{title}"
        screen = self.finish(self.number, self.title, built, size, problems)
        if finished and not problems:
            self._panel.screens.append(screen)
        # The panel reports the problems of all its screens when it closes.
        self._panel.problems += [f"{name}: {problem}" for problem in problems]
        warned += [Warned(self._source, text) for text in self.flaws]
        self._panel.warnings += [
            each._replace(
                start=f"{name}: ",
                screen=self.number,
                whole=name_of(box),
                called=each.called or called_of(box),
                title=one_line(self.title),
            )
            for each in warned
        ]


class ContainerBlock(_Block):
    def __init__(
        self,
        kind: str,
        options: Options,
        source: Source,
        gap: int | tuple[int, int] | None,
        padding: int | tuple[int, int],
        columns: int | Sequence[int | str] = 1,
        rows: int | Sequence[int | str] | None = None,
        *,
        backdrop: Leaf | None = None,
        first: tuple[Leaf, ...] = (),
        finish: Callable[[tuple[Node, ...]], tuple[Node, ...]] | None = None,
        font: Font | Literal["grow"] | None = None,
    ) -> None:
        # A call in the wrong place raises here, as the call for an object does.
        _innermost(kind, source, *first)
        super().__init__(kind, source)
        self.options = options
        self.gap = gap
        self.padding = padding
        self.columns = columns
        self.rows = rows
        self.backdrop = backdrop
        self.first = first
        #: Gets the items when the block closes, and returns those to place.
        self.finish = finish
        self.problem = font_problem(font, micro=is_micro())
        self.font: Font | Literal["grow"] | None = None if self.problem else font

    def __enter__(self) -> None:
        self._claim()
        parent = _innermost(self._name, self._source)
        if self._name == "title_bar" and parent.kind != "screen":
            raise LayoutError(
                [
                    f"title_bar() at {self._source} must be called directly inside a screen() block."
                    f"{_inside()}"
                ]
            )
        self._parent = parent
        parent.opened.append(self)
        self._earlier_calls = list(parent.unopened)
        self._push(
            _Open(
                self._name,
                parent.size,
                parent.gap,
                parent.padding,
                context=parent.context,
                font=self.font,
                unopened=parent.unopened,
                opened=parent.opened,
            )
        )

    def _forget_contents(self) -> None:
        """Remove the calls and the blocks that were made inside this block.

        Only for a block that the caller's exception ends while no block after it is open.
        """
        opened = self._parent.opened
        del opened[opened.index(self) + 1 :]
        self._parent.unopened[:] = [
            call for call in self._parent.unopened if call in self._earlier_calls
        ]

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._end(kind, holds_blocks=False)
        ended = error if isinstance(error, LayoutError) else None
        if kind is not None and ended is None:
            if not self._fault:
                self._forget_contents()
            return
        block = self._open
        assert block is not None
        children = (*self.first, *block.children, *(ended.unfinished if ended else ()))
        if self.finish and not ended:
            children = self.finish(children)
        box = Box(
            self._name,
            children,
            gap=block.gap if self.gap is None else self.gap,
            padding=self.padding,
            columns=self.columns,
            rows=self.rows,
            # Whether these two have an effect depends on all the items.
            options=replace(self.options, horizontal=None, vertical=None)
            if ended
            else self.options,
            source=self._source,
            backdrop=self.backdrop,
            problems=(self.problem,) if self.problem else (),
        )
        if ended:
            ended.unfinished = (box,)
        else:
            self._parent.children.append(box)


def _panel_problems(size: object, gap: object, padding: object) -> list[str]:
    """Return what a `PanelBlock` cannot use, such as "gap=-1. Use a whole number of 0 or more."."""
    if isinstance(size, PanelSize):
        problems = [
            f"size.{name}={shown(value)}. Use a whole number of {least} to {MAX_SIDE}."
            for name, value, least in (
                ("width", size.width, 1),
                ("height", size.height, 1),
                ("touch", size.touch, 0),
            )
            if not (is_whole(value, least) and value <= MAX_SIDE)
        ]
    else:
        problems = [f"size={shown(size)}. Pass a PanelSize, such as PANEL_7IN."]
    if not is_whole(gap, 0):
        problems.append(f"gap={shown(gap)}. Use a whole number of 0 or more.")
    sides = padding if isinstance(padding, tuple) else (padding, padding)
    if len(sides) != 2 or not all(is_whole(side, 0) for side in sides):
        problems.append(
            f"padding={shown(padding)}. Use a whole number of 0 or more, or two of them."
        )
    return problems


def screen(
    number: int,
    title: str = "",
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
    top: int = 0,
    reserved: Sequence[str] = (),
    problems: Sequence[str] = (),
    finish: Finish,
    bar: tuple[Sequence[Node], Sequence[Node]] = ((), ()),
    build: Build = lambda placed, *_: placed,
    depth: int = 1,
) -> ScreenBlock:
    """Collect the objects of one screen, and calculate their rectangles when the block closes.

    *gap* is between the objects that are directly on the screen. A row, column or grid on
    the screen has the gap of the panel unless you give it one. *padding* is the space inside
    the edge of the screen. It is one number, or two: left and right, then top and bottom.

    The objects of the block are placed below the first *top* rows of the panel. *reserved*
    and *problems* are names that no object may have and faults to report with the screen.
    When the block closes without a problem, the panel gets what *finish* returns. `Finish` describes
    *finish*. If the screen has a problem, the panel raises `LayoutError` when its own block closes,
    with the problems of all screens. It also issues the warnings of all screens then. *bar* has the items
    of the title bar that come before those of the `title_bar` blocks, and those that come after them.
    *depth* is the number of calls from the line of the user to this one.
    """
    source = call_source(depth, "screen")
    return ScreenBlock(
        number, title, gap, padding, source, top, reserved, problems, finish, bar, build
    )


def title_bar() -> ContainerBlock:
    """Place the objects of the block in the title bar of the screen, from left to right:

        with screen(3, "Pump details", back="Pumps"):
            with title_bar():
                screen_button("Menu", to="Menu")

    The objects come after the title and before Back and Next, and follow the rules of `row`, but none can
    have ``at=``. Open the block directly in that of the screen.

    A button, a lamp or a box is 88 x 60 pixels, or 64 x 60 on a 4 inch panel. Any other object has its
    standard size for a 4 inch panel. Some of them, such as a switch, are higher than the bar and get a
    warning. So does a lamp with a label and a thick frame, as in the theme `CLASSIC`. It fits with
    ``settings={"frame": "simple"}``.

    On a C-more Micro nothing lies behind the objects. Where an object has no fill, as in the corners of a
    `circle` or inside a `group`, the bar shows the color of the page.
    """
    return ContainerBlock("title_bar", Options(), call_source(1, "title_bar"), None, 0)


def row(
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] = 0,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
    font: Font | Literal["grow"] | None = None,
) -> ContainerBlock:
    """Place the objects of the block from left to right.

    On a screen or in a column, the row is as high as its highest object, unless something in it
    grows in height. In a row, it fills the height and is as wide as its items need, unless
    something in it grows in width. An object that does not fill the height is halfway between top
    and bottom.

    *font* is the font for the text of each object in the row that has no font of its own from ``font=`` or
    ``style=``. The label above an object keeps its font. An object without a setting for a font, such as a `line`,
    ignores *font*. If a block around the row has a *font* too, the one of the row counts.

    ``font="grow"`` is the largest size at which every text in the row fits:

        with row(grow=1, font="grow"):
            button("Start", tag="Start", grow=1)
            button("Stop", tag="Stop", grow=1)

    - pycmore first places the objects with the fonts of the theme. ``"grow"`` never moves or resizes an object.
    - Objects that have the same font of the theme get the same size. So buttons and lamps match, and numbers match.
      `Theme` says which texts have which font.
    - A larger text leaves 4 pixels free inside each edge of its room. The digits of a `bar`, a `gauge` or a `slider`
      leave 3, because C-more draws a box around them. The number of a `brightness` on a C-more Micro leaves 1.
    - Every text counts: the texts for ON and OFF, the texts of ``states=``, and the longest number that the tag can
      have.
    - A translation from Language Edit does not count, because pycmore does not have it yet. Run
      ``pycmore check-languages``, or pass a `Font` that leaves room.
    - The size is never smaller than that of the theme. If a text does not fit at that size, the objects keep the
      font of the theme, and you get the usual warning.
    - An `alarm_list` keeps its font. So does a `screen_list` with the names of screens, and a `text_display` or a
      `text_entry` if pycmore does not know its tag. pycmore cannot tell which texts they show.
    - A `switch` with ``look="rotary"``, the default, keeps its font, because larger texts could cover the knob.
    - For a text from a tag, each line keeps room for the longest text of the tag, or for a word of 16 letters if the
      text can be longer.
    - An object that would get a warning at the size of the others finds its own size, and does not hold them back.
    - The largest size is 72 points.
    """
    options = Options(width, height, grow, at, horizontal, vertical, on_top)
    return ContainerBlock("row", options, call_source(1, "row"), gap, padding, font=font)


def column(
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] = 0,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
    font: Font | Literal["grow"] | None = None,
) -> ContainerBlock:
    """Place the objects of the block from top to bottom.

    In a row, the column is as wide as its widest object, unless something in it grows in width.
    On a screen or in a column, it fills the width and is as high as its items need, unless
    something in it grows in height. *font* is that of `row`.
    """
    options = Options(width, height, grow, at, horizontal, vertical, on_top)
    return ContainerBlock("column", options, call_source(1, "column"), gap, padding, font=font)


def grid(
    columns: int | Sequence[int | str],
    rows: int | Sequence[int | str] | None = None,
    *,
    gap: int | tuple[int, int] | None = None,
    padding: int | tuple[int, int] = 0,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
    font: Font | Literal["grow"] | None = None,
) -> ContainerBlock:
    """Place the objects of the block in cells, from left to right and then down.

    *columns* is a number of equal columns, or a list such as ``["120px", 1, 2]``. A string
    is a width in pixels, and numbers divide the pixels that are left. *rows* has the same
    forms. If *rows* is None, the grid has as many equal rows as its objects need. *gap* can be
    two numbers, between columns and then between rows. An object that does not fill its cell is
    at the left, halfway between top and bottom. *font* is that of `row`.
    """
    options = Options(width, height, grow, at, horizontal, vertical, on_top)
    source = call_source(1, "grid")
    return ContainerBlock("grid", options, source, gap, padding, columns, rows, font=font)


def spacer(*, width: int | None = None, height: int | None = None, grow: int | None = None) -> None:
    """Add empty space to the open block.

    A spacer with no size along its row or column fills like an object with ``grow=1``. With
    ``grow=0`` and no size there, it takes no space.
    """
    source = call_source(1, "spacer")
    options = Options(width=width, height=height, grow=grow)
    _innermost("spacer", source).children.append(Spacer(options, source))


def place(leaf: Leaf) -> None:
    """Add the object *leaf* to the open block.

    Raises:
        LayoutError: no `screen` block is open.
    """
    _innermost(leaf.kind, leaf.source, leaf).children.append(leaf)
