"""Put the windows of `pycmore.ea9.build.popup` on the screens that they open over.

A popup is a screen with the contents of the window, and a `ShowPopupWindow` on each screen that the
window can open over. The panel calls `add_windows` when it closes, because a popup can name a later screen.

In C-more's simulator, a window inside another window never opened. So a popup that opens from another
popup gets its window on the screen below both.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, fields, replace
from typing import Any

from . import _layout
from ._calls import PanelContext, wrong
from ._checks import call_of, does_the_same, hides_stop
from ._object import StyledObject, Visibility
from ._overlaps import is_outline
from ._rect import Rect, shared_size
from ._schema import ButtonAction, Press
from ._values import one_line, shown
from ._warned import NAME, OTHERS, Flaw, Site, Warned, site_of
from .kinds.buttons import PushButton
from .kinds.popup_windows import ShowPopupWindow, WindowType
from .kinds.screen_buttons import ChangeScreen, ScreenSelector
from .objects import Screen


@dataclass(frozen=True)
class Window:
    """One call of `popup`. `frame` has everything except its name, its place and its screen."""

    block: Any  # The `_blocks.ScreenBlock` with the contents.
    frame: ShowPopupWindow
    over: tuple[object, ...] | None
    at: tuple[int, int] | None

    @property
    def number(self) -> int:
        return self.block.number

    @property
    def modal(self) -> bool:
        return self.frame.window_type == WindowType.MODAL


def _opens(obj: StyledObject, tag: str | None) -> bool:
    """Return whether a press of *obj* can turn the bit *tag* on."""
    return bool(obj.press_effect().get(tag or ""))


def _turns_off(obj: StyledObject, tag: str | None) -> bool:
    """Return whether a press of *obj* turns the bit *tag* off, or can do so while the bit is on."""
    return obj.press_effect().get(tag or "") in (False, Press.TOGGLE, Press.MOMENTARY_ON)


class _Windows:
    def __init__(self, context: PanelContext, screens: Iterable[Screen], find: Callable) -> None:
        self.context = context
        self.windows: dict[int, Window] = {window.number: window for window in context.windows}
        self.screens = {screen.number: screen for screen in screens}
        self.find = find
        self.problems: list[str] = []
        self.warnings: list[Warned] = []
        #: The covered Stops that a warning about a window names, by screen and name.
        self.named: set[tuple[int, str]] = set()
        #: What each window opens from: screens and other popups, by number.
        self.origins: dict[int, list[int]] = {}
        #: The screens that have each window.
        self.over: dict[int, list[int]] = {}

    def report(self, window: Window, problem: str) -> None:
        block = window.block
        self.problems.append(f"{block.said}: popup() at {block._source}: {problem}")

    def warn(
        self,
        window: Window,
        text: str,
        *,
        kind: str = "window",
        short: str,
        others: Iterable[StyledObject] = (),
        advice: str = "",
    ) -> None:
        """Add a warning about *window*. *short*, *kind* and *advice* are those of a `Flaw`.

        *others* are the objects that the short line names.
        """
        block = window.block
        title = f'popup "{one_line(block.title)}"' if block.title else f"popup {window.number}"
        flaw = Flaw(
            f"{block.said}: {text}",
            kind=kind,
            short=f"{title}: {short}",
            others=_sites(others),
            advice=advice or (),
        )
        self.warnings.append(Warned(block._source, flaw))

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
        # These three are about the settings of a ChangeScreen.
        own = {"extra", "given", "unread"}
        kept = {each.name for each in fields(StyledObject)} - own
        return PushButton(
            **{name: getattr(obj, name) for name in kept},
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
                effect = obj.press_effect().get(window.frame.tag or "")
                held.append(effect is Press.MOMENTARY_ON)
                if held[-1]:
                    self.warn(
                        window,
                        f"the window closes when the operator lets go of {obj.added_by}, because the action "
                        'of that button is "momentary_on". Pass action="set_on" to it.',
                        short=f"the window closes when the operator lets go of {OTHERS}",
                        others=[obj],
                        advice='Pass action="set_on" to a button that opens a window.',
                    )
                if missing := set(self._below([number])) - self.windows.keys() - set(over):
                    self.warn(
                        window,
                        f"{obj.added_by} is on screen {number}, and the window does not open there. Add "
                        f"{', '.join(map(str, sorted(missing)))} to over=.",
                        short=f"{OTHERS} is on screen {number}, and the window does not open there",
                        others=[obj],
                        advice="Add the number of that screen to over= of the popup.",
                    )
            # If only momentary buttons open the window, it closes when the operator lets go.
            stays = (
                [] if held and all(held) else [n for n in over if not self._has_closer(window, n)]
            )
            if stays:
                advice = (
                    f'Leave out close=None, or add a button with tag={shown(window.frame.tag)} and action="set_off", '
                    "and without visible=, to the window."
                )
                if covered := [each for each in self._closers(window, window.number) if each[1]]:
                    advice = f"The window has {_found(covered)}. {_uncover(covered, 'button')}"
                tag, until = shown(window.frame.tag), "the window covers a part of the screen"
                if window.modal:
                    until = "no button of the screen below works"
                self.warn(
                    window,
                    f"while the window is open over screen {' or '.join(map(str, stays))}, there is no button "
                    f"that the operator can always press to turn {tag} off. Until the PLC turns it off, "
                    f"{until}. {advice} If the PLC always turns it off, you can ignore this.",
                    short=f"no button can always turn {tag} off, and until the PLC does, {until}",
                    advice="Fine if the PLC always closes the window. Otherwise give the window a button that always "
                    "shows and turns its bit off.",
                )
            for number in over:
                self._check_place(window, number)

    def covered_stops(self) -> Iterator[Flaw]:
        """Yield a warning for each Stop that another object can cover, if no other warning names it."""
        for number in self.screens:
            for stop in self._stops_on(number):
                covers = self._stop_covers(number, stop, stop.visibility)
                if not covers or (number, stop.name) in self.named or self._free_copy(number, stop):
                    continue
                what = "popup" if number in self.windows else "screen"
                advice = _uncover([(stop, covers)], "Stop")
                if not stop.visibility.enabled:
                    advice += (
                        " If the operator needs no Stop while the upper one shows, give the Stop a visible= "
                        "that is false then."
                    )
                yield Flaw(
                    f"{_calls(covers)} can lie above {call_of(stop)} on {what} {number}. The "
                    f"operator may then not see or press the Stop. {advice}",
                    kind="stop",
                    short=f"{OTHERS} can lie above the Stop {NAME}, and the operator may not see or press it",
                    others=_sites(covers),
                    advice="Place a Stop where nothing can lie above it, or give the upper object a visible= that "
                    "is false while the Stop shows.",
                    place=site_of(stop, number),
                )

    def _free_copy(self, number: int, stop: StyledObject) -> bool:
        """Return whether screen *number* has a second Stop like *stop* that nothing hides.

        A Start above it counts too, also one with a condition, because it can hide both.
        """
        window = self.windows.get(number)
        closes = window.frame.tag if window else None
        return any(
            not each.visibility.enabled
            and does_the_same(each, stop, closes)
            and all(
                does_the_same(cover, each, closes)
                for cover in self._covers(number, each, each.visibility)
            )
            for each in self._stops_on(number)
            if each is not stop
        )

    def _has_closer(self, window: Window, number: int) -> bool:
        """Return whether the operator can always close *window* while it is open over screen *number*."""
        rect = self.rect(window, number)
        if any(not covers for _, covers in self._closers(window, window.number)):
            return True
        return not window.modal and any(
            not covers and not _overlap(rect, obj.rect)
            for obj, covers in self._closers(window, number)
        )

    def _closers(self, window: Window, number: int) -> Iterator[_Covered]:
        """Yield each object on screen *number* that always shows and turns the bit of *window* off.

        With each come the objects that can lie above it and do not turn the bit off.
        """
        tag = window.frame.tag
        for obj in self.screens[number].objects:
            if not isinstance(obj, StyledObject) or obj.visibility.enabled:
                continue
            if _turns_off(obj, tag):
                covers = self._covers(number, obj, obj.visibility)
                yield obj, [each for each in covers if not _turns_off(each, tag)]

    def _stop_covers(
        self, number: int, stop: StyledObject, while_: Visibility
    ) -> list[StyledObject]:
        """Return each object on screen *number* that can take *stop* away while *while_* is true."""
        window = self.windows.get(number)
        closes = window.frame.tag if window else None
        return [
            each
            for each in self._covers(number, stop, while_)
            if hides_stop(each, self._role(number, each), stop, closes)
        ]

    def _covers(self, number: int, obj: StyledObject, while_: Visibility) -> Iterator[StyledObject]:
        """Yield each object on screen *number* that can lie above *obj* while the condition *while_* is true.

        That can be an object that covers only a part, or one that lets a touch through. The operator may
        then not find *obj*. A line or a shape without a fill does not count. Neither does a window, because
        `check` compares each window itself.
        """
        objects = self.screens[number].objects
        for other in objects[next(n for n, each in enumerate(objects) if each is obj) + 1 :]:
            if (
                isinstance(other, StyledObject)
                and not isinstance(other, ShowPopupWindow)
                and not is_outline(other)
                and _overlap(other.rect, obj.rect)
                and not other.visibility.never_with(while_)
            ):
                yield other

    def _check_place(self, window: Window, number: int) -> None:
        """Warn about what the operator cannot see or press while *window* is open over screen *number*."""
        rect, room = self.rect(window, number), self.context.rooms[number]
        if rect.right > room.right or rect.bottom > room.bottom:
            self.warn(
                window,
                f"the window ends at x = {rect.right} and y = {rect.bottom} on screen {number}, and the panel "
                f"has {room.right} x {room.bottom} pixels. Make the window smaller, or move it with at=.",
                short=f"the window ends at {rect.right}, {rect.bottom}, and the panel has {room.right} x "
                f"{room.bottom} pixels",
                advice="Make the window smaller, or move it with at=.",
            )
        lost, stops, covered, absent = [], [], list[_Covered](), False
        for obj, place in self.stops(window, number):
            if not (window.modal or _overlap(rect, place)):
                continue
            copies = [
                (copy, self._stop_covers(window.number, copy, obj.visibility))
                for copy in self._copies(window, obj)
            ]
            if any(not covers for _, covers in copies):
                continue
            lost.append(call_of(obj))
            stops.append(obj)
            covered += copies
            absent |= not copies
        if not lost:
            return
        names = " and ".join(dict.fromkeys(lost))
        steps = []
        if absent:
            steps.append(
                'Put a button that does the same into the window, with role="stop" and the same tag, action, '
                "values, press_delay= and visible=."
            )
        if covered:
            self.named |= {(window.number, copy.name) for copy, _ in covered}
            steps.append(f"The window has {_found(covered)}. {_uncover(covered, 'Stop')}")
        if window.modal:
            text = (
                f"while the window is open over screen {number}, the operator cannot press {names}. "
                f"{' '.join(steps)} Or pass modal=False."
            )
            short = f"while the window is open over screen {number}, nobody can press {OTHERS}"
        else:
            text = (
                f"the window covers {names} on screen {number}, so the operator cannot press it. Move the "
                f"window with at=, or change what is in it. {' '.join(steps)}"
            )
            short = f"the window covers {OTHERS} on screen {number}, so nobody can press it"
        advice = "Put the same Stop into the window, where nothing can lie above it."
        self.warn(window, text, kind="stop", short=short, others=stops, advice=advice)

    def _copies(self, window: Window, stop: StyledObject) -> Iterator[StyledObject]:
        """Yield each Stop in *window* that does what *stop* does, as fast, and shows whenever *stop* shows."""
        for obj in self._stops_on(window.number):
            if obj.visibility in (Visibility(), stop.visibility) and does_the_same(
                obj, stop, window.frame.tag
            ):
                yield obj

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
            if isinstance(obj, StyledObject) and self._role(number, obj) == "stop":
                yield obj

    def _role(self, number: int, obj: StyledObject) -> str | None:
        return self.context.roles.get((number, obj.name))


_Covered = tuple[StyledObject, list[StyledObject]]
"""An object and those that can lie above it."""


def _calls(objects: Iterable[StyledObject]) -> str:
    """Return the call of each of *objects*, for a sentence. Two objects can be from one call."""
    return " and ".join(dict.fromkeys(map(call_of, objects)))


def _sites(objects: Iterable[StyledObject]) -> tuple[Site, ...]:
    """Return each of *objects* as a short line names it. The title bar and the page have no call, so they are not there."""
    return tuple(site_of(obj, None) for obj in objects if obj.added_by)


def _found(covered: Iterable[_Covered]) -> str:
    """Return each object of *covered* and what can lie above it, for a sentence."""
    found = (f"{call_of(obj)}, but {_calls(covers)} can lie above it" for obj, covers in covered)
    return ", and ".join(dict.fromkeys(found))


def _uncover(covered: Iterable[_Covered], what: str) -> str:
    """Return what to do about the objects of *covered*, each a *what*, such as a Stop."""
    advice = f"Place the {what} where nothing can lie above it"
    if all(obj.visibility.enabled for obj, _ in covered):
        advice += f", or give the upper object a visible= that is false while the {what} shows"
    return f"{advice}."


def _overlap(one: Rect, two: Rect) -> bool:
    return shared_size(one.edges, two.edges) is not None


def add_windows(
    context: PanelContext, screens: Iterable[Screen], find: Callable[..., Any]
) -> tuple[list[Screen], list[str], list[Warned], list[Flaw]]:
    """Return *screens* with the windows of *context*, the problems and the warnings about the windows.

    The last list has the warnings about each Stop that another object can cover. *find* returns the number
    of a screen for its number or title, or a text that says why there is none.
    """
    work = _Windows(context, screens, find)
    work.link()
    work.find_screens()
    if not work.problems:
        work.place()
        work.check()
    covered = [] if work.problems else [*work.covered_stops()]
    return list(work.screens.values()), work.problems, work.warnings, covered


def screen_below(screens: Iterable[Screen], number: int) -> tuple[Screen, ShowPopupWindow] | None:
    """Return the first screen that the popup *number* opens over, and its window there."""
    found = (
        (screen, obj)
        for screen in screens
        for obj in screen.objects
        if isinstance(obj, ShowPopupWindow) and obj.screen == number
    )
    return next(found, None)
