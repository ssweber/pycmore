"""The window that shows a screen over another one."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import KW_ONLY, dataclass
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar

from .._object import ProjectContents, StyledObject
from .._schema import (
    COLOR,
    DISCRETE,
    END,
    FLAG,
    LAST_SCREEN,
    NAME,
    Int,
    Prop,
    TagRef,
    choice,
    rows,
)

if TYPE_CHECKING:
    from .._draw import Canvas
    from ..objects import Screen
    from ..themes import Theme

__all__ = ["ShowPopupWindow", "WindowType"]


class WindowType(IntEnum):
    """Whether the operator can use the screen below the window: `"modal"` no, `"modeless"` yes."""

    MODAL = 0
    MODELESS = 1


@dataclass(frozen=True)
class ShowPopupWindow(StyledObject):
    """The place of a window on a screen. `pycmore.ea9.build.popup` adds it.

    While `tag` is on, the window shows the screen with the number `screen`, from its upper left corner.
    A line of 1 pixel in `frame_color` is around it, so the window shows 2 pixels less of the screen than
    `rect` has. A `window_type` of None is `"modal"`. With `hidden`, C-more's editor does not show the
    window, and the Object Layer List of C-more shows it again. It opens all the same in C-more's simulator.

    `write_ea9` refuses a window without a `tag`, a `screen` that is not in the project, and an
    interlock in `extra`, because C-more drops it.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *rows(
            ("tag", 0x3074, TagRef(DISCRETE, needed=True, writes=False)),
            ("screen", 0x36A5, Int(1, LAST_SCREEN)),
            ("window_type", 0x26CA, choice(WindowType)),
            ("frame_color", 0x311D, COLOR),
            ("hidden", 0x11FF, FLAG),
        ),
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("title",)
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = {
        0x307B: "C-more drops the interlock of a window, so the window would open without it."
    }
    # The preview of a screen shows no window, because each one hides a part of the screen.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"screen", "window_type", "frame_color", "hidden"}
    )
    MICRO_ADVICE: ClassVar[str] = "Use a screen with back= instead."

    _: KW_ONLY
    tag: str | None = None
    screen: int | None = None
    window_type: WindowType | None = None
    frame_color: int | None = None
    hidden: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"frame_color": theme.colors(role).back}

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.screen is None:
            yield "screen is None. Pass the number of the screen that the window shows."
        elif project.screens is not None and self.screen not in project.screens:
            yield f"screen is {self.screen}. There is no screen with that number in screens."

    def guess(self) -> str | None:
        return "This window is open. It has its own picture." if self.seen.get(self.tag) else None

    def draw(self, canvas: Canvas, state: str) -> None:
        pass


def shown_in_windows(screens: Iterable[Screen]) -> set[int]:
    """Return the number of each screen that is the contents of a window on one of *screens*."""
    objects = (obj for screen in screens for obj in screen.objects)
    return {obj.screen for obj in objects if isinstance(obj, ShowPopupWindow) and obj.screen}
