"""Put the windows of `pycmore.ea9.build.popup` on the screens that they open over.

A popup is a screen with the contents of the window, and a `ShowPopupWindow` on each screen that the
window can open over. The panel calls `add_windows` when it closes, because a popup can name a later screen.

In C-more's simulator, a window inside another window never opened. So a popup that opens from another
popup gets its window on the screen below both.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from typing import Any

from . import _layout
from ._calls import PanelContext, wrong
from ._object import StyledObject, Visibility
from ._rect import Rect
from ._schema import ButtonAction
from ._values import shown
from .kinds.buttons import PushButton, _Button
from .kinds.popup_windows import ShowPopupWindow, WindowType
from .kinds.recipe_buttons import Recipe
from .kinds.screen_buttons import ChangeScreen, ScreenSelector
from .objects import Screen


@dataclass(frozen=True)
class Window:
    """One call of `popup`. `frame` has everything except its name, its place and its screen."""

    block: Any  # The `_layout._Screen` with the contents.
    frame: ShowPopupWindow
    over: tuple[object, ...] | None
    at: tuple[int, int] | None

    @property
    def number(self) -> int:
        return self.block.number

    @property
    def modal(self) -> bool:
        return self.frame.window_type == WindowType.MODAL


def _effect(obj: object, closes: str | None = None) -> object:
    """Return what a press of *obj* does, or None if it is no button.

    Two buttons that do the same have equal results. A recipe may also turn the bit *closes* off.
    """
    if isinstance(obj, Recipe):
        return frozenset(obj._values()) - {(closes, False)}
    if not isinstance(obj, _Button):
        return None
    if obj.action in (ButtonAction.SET_ON, ButtonAction.SET_OFF):
        return frozenset({(obj.tag, obj.action == ButtonAction.SET_ON)})
    return obj.tag, ButtonAction.TOGGLE if obj.action is None else obj.action


def _delay(obj: object) -> float:
    """Return for how many seconds an operator must press *obj* before it does something."""
    return (obj.press_delay_seconds or 0) if isinstance(obj, _Button) and obj.press_delay else 0


def _opens(obj: StyledObject, tag: str | None) -> bool:
    """Return whether a press of *obj* can turn the bit *tag* on."""
    if isinstance(obj, Recipe):
        return (tag, True) in obj._values()
    if isinstance(obj, _Button):
        return obj.tag == tag and obj.action != ButtonAction.SET_OFF
    used = (name for path, name, _ in obj.used_tags() if not path.startswith("visibility"))
    return obj.PRESSABLE and tag in used


def _closes(obj: object, tag: str | None) -> bool:
    """Return whether the operator can always see *obj*, and turn the bit *tag* off with it."""
    if isinstance(obj, StyledObject) and obj.visibility.enabled:
        return False
    if isinstance(obj, Recipe):
        return (tag, False) in obj._values()
    stay_on = (ButtonAction.SET_ON, ButtonAction.MOMENTARY_OFF)
    return isinstance(obj, _Button) and obj.tag == tag and obj.action not in stay_on


class _Windows:
    def __init__(self, context: PanelContext, screens: Iterable[Screen], find: Callable) -> None:
        self.context = context
        self.windows: dict[int, Window] = {window.number: window for window in context.windows}
        self.screens = {screen.number: screen for screen in screens}
        self.find = find
        self.problems: list[str] = []
        self.warnings: list[_layout.Warned] = []
        #: What each window opens from: screens and other popups, by number.
        self.origins: dict[int, list[int]] = {}
        #: The screens that have each window.
        self.over: dict[int, list[int]] = {}

    def report(self, window: Window, problem: str) -> None:
        block = window.block
        self.problems.append(f"{block.said}: popup() at {block.source}: {problem}")

    def warn(self, window: Window, text: str) -> None:
        self.warnings.append((window.block.source, f"{window.block.said}: {text}"))

    def link(self) -> None:
        """Turn each `screen_button` to a popup into a button that opens the window."""
        for number, screen in self.screens.items():
            objects = tuple(self._linked(screen, obj) for obj in screen.objects)
            self.screens[number] = replace(screen, objects=objects)

    def _linked(self, screen: Screen, obj: Any) -> Any:
        if isinstance(obj, ScreenSelector):
            for number in sorted(set(obj.screens or ()) & self.windows.keys()):
                self.problems.append(
                    f"Screen {screen.number}: {obj.added_by}: to has the popup {number}, and a screen_list "
                    f"cannot open a window. Remove it, and add a screen_button with to={number}."
                )
        if not isinstance(obj, ChangeScreen) or obj.screen not in self.windows:
            return obj
        kept = (
            "rect",
            "frame",
            "visibility",
            "locked",
            "description",
            "added_by",
            "known_tags",
            "from_call",
        )
        return PushButton(
            obj.name,
            **{name: getattr(obj, name) for name in (*kept, "in_stack")},
            tag=self.windows[obj.screen].frame.tag,
            action=ButtonAction.SET_ON,
            on=obj.content,
            off=obj.content,
        )

    def openers(self, window: Window) -> Iterator[tuple[int, StyledObject]]:
        """Yield each object that can open *window*, with the number of its screen."""
        for number, screen in self.screens.items():
            for obj in screen.objects if number != window.number else ():
                if isinstance(obj, StyledObject) and _opens(obj, window.frame.tag):
                    yield number, obj

    def find_screens(self) -> None:
        """Fill `origins` and `over`, or report why a window cannot open."""
        for window in self.windows.values():
            found = (number for number, _ in self.openers(window))
            if window.over is not None:
                found = self._named(window, window.over)
            self.origins[window.number] = list(dict.fromkeys(found))
        if self.problems:
            return
        taken: dict[tuple[int, str | None], int] = {}
        for window in self.windows.values():
            tag = shown(window.frame.tag)
            below = self._below(self.origins[window.number])
            numbers = self.over[window.number] = [n for n in below if n not in self.windows]
            if not numbers:
                self.report(
                    window,
                    f"The window could never open, because no button on a screen turns {tag} on. Add one, or "
                    "pass over= with the screens that the window opens over if the PLC turns the bit on.",
                )
            for number in numbers:
                other = taken.setdefault((number, window.frame.tag), window.number)
                if other != window.number:
                    self.report(
                        window,
                        f"tag is {tag}, and the popup {other} opens over screen {number} with the same bit. "
                        "Give each window its own bit.",
                    )

    def _named(self, window: Window, names: tuple[object, ...]) -> Iterator[int]:
        """Yield the numbers of ``over=``, and report the names that are wrong."""
        for to in names:
            number = self.find(to, self.context.screens, len(names) > 1)
            if number == window.number:
                number = "That is the popup itself. Pass a screen that it opens over."
            elif not isinstance(number, str) and number not in self.screens:
                number = "Pass the title or the number of a screen of this panel."
            if isinstance(number, str):
                self.report(window, wrong("over", to, number))
            else:
                yield number

    def _below(self, numbers: Iterable[int]) -> list[int]:
        """Return *numbers* with the screens and the popups that each popup of them opens from."""
        found, left = dict[int, None](), list(numbers)
        while left:
            number = left.pop(0)
            if number not in found:
                found[number] = None
                left += self.origins.get(number, ())
        return list(found)

    def place(self) -> None:
        """Add the window of each popup to the screens that it opens over.

        When the operator comes back to a screen with open windows, the later object lies on top. So a
        window that only another one opens comes after it.
        """
        left = dict(self.windows)
        while left:
            ready = [w for w in left.values() if not left.keys() >= set(self.origins[w.number])]
            for window in ready:
                del left[window.number]
                for number in self.over[window.number]:
                    self._add(window, number)

    def _add(self, window: Window, number: int) -> None:
        screen, name = self.screens[number], f"PW_{window.number}"
        rect = self.rect(window, number)
        frame = replace(window.frame, name=name, rect=rect, screen=window.number)
        self.screens[number] = replace(screen, objects=(*screen.objects, frame))

    def rect(self, window: Window, number: int) -> Rect:
        """Return the place of *window* on the screen *number*."""
        # `rooms` has the area below the title bar.
        room, inside = self.context.rooms[number], self.context.rooms[window.number]
        width, height = (side + 2 * _layout.WINDOW_EDGE for side in (inside.right, inside.bottom))
        if window.at:
            return Rect(room.x + window.at[0], room.y + window.at[1], width, height)
        x, y = (room.width - width) // 2, room.y + (room.height - height) // 2
        # A high window covers the title bar.
        return Rect(max(x, 0), y if y >= room.y else max(room.bottom - height, 0), width, height)

    def check(self) -> None:
        """Warn about each window that does something else than the operator expects."""
        for window in self.windows.values():
            over, held = self.over[window.number], []
            for number, obj in self.openers(window):
                held.append(isinstance(obj, _Button) and obj.action == ButtonAction.MOMENTARY_ON)
                if held[-1]:
                    self.warn(
                        window,
                        f"the window closes when the operator lets go of {obj.added_by}, because the action "
                        'of that button is "momentary_on". Pass action="set_on" to it.',
                    )
                if missing := set(self._below([number])) - self.windows.keys() - set(over):
                    self.warn(
                        window,
                        f"{obj.added_by} is on screen {number}, and the window does not open there. Add "
                        f"{', '.join(map(str, sorted(missing)))} to over=.",
                    )
            # If only momentary buttons open the window, it closes when the operator lets go.
            stays = (
                [] if held and all(held) else [n for n in over if not self._has_closer(window, n)]
            )
            if stays:
                tag, until = shown(window.frame.tag), "the window covers a part of the screen"
                if window.modal:
                    until = "no button of the screen below works"
                self.warn(
                    window,
                    f"while the window is open over screen {' or '.join(map(str, stays))}, there is no button "
                    f"that the operator can always press to turn {tag} off. Until the PLC turns it off, "
                    f"{until}. Leave out close=None, or add a button with tag={tag} and "
                    'action="set_off", and without visible=, to the window. If the PLC always turns it off, you can ignore this.',
                )
            for number in over:
                self._check_place(window, number)

    def _has_closer(self, window: Window, number: int) -> bool:
        """Return whether the operator can always close *window* while it is open over screen *number*."""
        tag, rect = window.frame.tag, self.rect(window, number)
        if any(_closes(obj, tag) for obj in self.screens[window.number].objects):
            return True
        return not window.modal and any(
            isinstance(obj, StyledObject) and _closes(obj, tag) and not _overlap(rect, obj.rect)
            for obj in self.screens[number].objects
        )

    def _check_place(self, window: Window, number: int) -> None:
        """Warn about what the operator cannot see or press while *window* is open over screen *number*."""
        rect, room = self.rect(window, number), self.context.rooms[number]
        if rect.right > room.right or rect.bottom > room.bottom:
            self.warn(
                window,
                f"the window ends at x = {rect.right} and y = {rect.bottom} on screen {number}, and the panel "
                f"has {room.right} x {room.bottom} pixels. Make the window smaller, or move it with at=.",
            )
        lost = [
            obj.added_by or obj.name
            for obj, place in self.stops(window, number)
            if (window.modal or _overlap(rect, place)) and not self._has(window, obj)
        ]
        if not lost:
            return
        names = " and ".join(dict.fromkeys(lost))
        same = (
            'a button that does the same into the window, with role="stop" and the same tag, action, values, '
            "press_delay= and visible="
        )
        if window.modal:
            text = (
                f"while the window is open over screen {number}, the operator cannot press {names}. Put "
                f"{same}. Or pass modal=False."
            )
        else:
            text = (
                f"the window covers {names} on screen {number}, so the operator cannot press it. Move the "
                f"window with at=, or put {same}."
            )
        self.warn(window, text)

    def _has(self, window: Window, stop: StyledObject) -> bool:
        """Return whether a Stop in *window* does what *stop* does, as fast, and shows whenever *stop* shows."""
        shows = (Visibility(), stop.visibility)
        return any(
            obj.visibility in shows
            and _effect(stop) in (_effect(obj), _effect(obj, window.frame.tag))
            and _delay(obj) <= _delay(stop)
            for obj in self._stops_on(window.number)
        )

    def stops(self, window: Window, number: int) -> Iterator[tuple[StyledObject, Rect]]:
        """Yield each Stop on screen *number*, or in a window that can be open when *window* opens.

        With each comes its place on the screen.
        """
        for obj in self._stops_on(number):
            yield obj, obj.rect
        below = self._below([window.number])
        # With `over=`, the PLC may open *window*, or one that it opens from, at any time.
        by_plc = any(w.over is not None for n, w in self.windows.items() if n in below)
        for other in self.windows.values():
            if other is window or number not in self.over[other.number]:
                continue
            # While a modal window is open, the operator can open another one only from that window, or with the
            # press that opened both.
            alone = not by_plc and other.number not in below and not self._one_press(other, below)
            if other.modal and alone:
                continue
            corner = self.rect(other, number)
            for obj in self._stops_on(other.number):
                edge = _layout.WINDOW_EDGE
                x, y = obj.rect.x + corner.x + edge, obj.rect.y + corner.y + edge
                yield obj, replace(obj.rect, x=x, y=y)

    def _one_press(self, window: Window, others: Iterable[int]) -> bool:
        """Return whether one object can open *window* and a window of *others*, as a recipe can."""
        tags = [self.windows[number].frame.tag for number in others if number in self.windows]
        return any(_opens(obj, tag) for _, obj in self.openers(window) for tag in tags)

    def _stops_on(self, number: int) -> Iterator[StyledObject]:
        for obj in self.screens[number].objects:
            if isinstance(obj, StyledObject) and (number, obj.name) in self.context.stops:
                yield obj


def _overlap(one: Rect, two: Rect) -> bool:
    return one.x < two.right and two.x < one.right and one.y < two.bottom and two.y < one.bottom


def add_windows(
    context: PanelContext, screens: Iterable[Screen], find: Callable[..., Any]
) -> tuple[list[Screen], list[str], list[_layout.Warned]]:
    """Return *screens* with the windows of *context*, the problems and the warnings.

    *find* returns the number of a screen for its number or title, or a text that says why there is none.
    """
    work = _Windows(context, screens, find)
    work.link()
    work.find_screens()
    if not work.problems:
        work.place()
        work.check()
    return list(work.screens.values()), work.problems, work.warnings


def screen_below(screens: Iterable[Screen], number: int) -> tuple[Screen, ShowPopupWindow] | None:
    """Return the first screen that the popup *number* opens over, and its window there."""
    found = (
        (screen, obj)
        for screen in screens
        for obj in screen.objects
        if isinstance(obj, ShowPopupWindow) and obj.screen == number
    )
    return next(found, None)
