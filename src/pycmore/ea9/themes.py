"""The themes: the colors, frame and fonts that each role gets.

The code of a screen names a role of an object, such as `run`. `Theme.style` returns a copy of
the object with the colors, fonts and frame of that role. `dataclasses.replace` changes one
role of a theme.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Any, TypeVar

from ._fonts import Font
from ._schema import FRAME, SCHEMA
from ._values import shown
from .objects import (
    ChangeScreen,
    IndicatorLight,
    NumericDisplay,
    NumericEntry,
    PushButton,
    StaticText,
    StyledObject,
)

_Object = TypeVar(
    "_Object",
    PushButton,
    IndicatorLight,
    NumericEntry,
    NumericDisplay,
    ChangeScreen,
    StaticText,
)


@dataclass(frozen=True)
class Colors:
    """A text color and a back color, as numbers 0 to 127 of the palette."""

    text: int
    back: int

    def __post_init__(self) -> None:
        for value in (self.text, self.back):
            if type(value) is not int or not 0 <= value <= 127:
                raise ValueError(f"A color number is {shown(value)}. It must be 0 to 127.")


@dataclass(frozen=True, kw_only=True)
class Theme:
    """The colors of each role, the frame of the controls and the fonts."""

    page: Colors  # The background of a screen.
    title: Colors  # The title bar.
    label: Colors  # A text on the page, and the label of an object.
    idle: Colors  # A lamp that is off.
    neutral: Colors  # A button with no particular job.
    setpoint: Colors  # A value that the operator can change.
    reading: Colors  # A value that the operator can only read.
    run: Colors
    warning: Colors
    fault: Colors
    start: Colors
    stop: Colors
    reset: Colors
    frame: int
    pressed: Colors | None = None  # The ON state of a button, instead of its role's colors.
    # The button of the screen that is shown. None gives it the colors of the title bar.
    current: Colors | None = None
    title_font: Font = Font("Arial", 20, bold=True)
    label_font: Font = Font("Arial", 11)
    value_font: Font = Font("Arial", 22, bold=True)
    button_font: Font = Font("Arial", 16, bold=True)
    note_font: Font = Font("Arial", 10)

    def __post_init__(self) -> None:
        for item in fields(self):
            value = getattr(self, item.name)
            if item.name == "frame":
                if FRAME.check(value):
                    raise ValueError(
                        f"The frame of a theme is {shown(value)}. It is not a frame type."
                    )
            elif item.name.endswith("_font"):
                if not isinstance(value, Font):
                    raise TypeError(f"Pass {item.name} of a theme as a Font.")
            elif not isinstance(value, Colors) and not (
                value is None and item.name in ("pressed", "current")
            ):
                raise TypeError(f"Pass {item.name} of a theme as Colors.")

    def style(self, obj: _Object, role: str) -> _Object:
        """Return *obj* with each unset color, font and frame set to the value of *role*.

        A value that *obj* sets stays. So does a property of `extra`. The label gets colors and
        a font only if it is shown.

        Raises:
            TypeError: *obj* is not an object that has roles.
            ValueError: *role* does not fit the type of *obj*.
        """
        type_name = type(obj).__name__
        if not isinstance(obj, StyledObject):
            raise TypeError(f"A {type_name} has no role.")
        if role not in obj.ROLES:
            raise ValueError(
                f"{type_name} {obj.name!r}: role is {shown(role)}. "
                f"Pass one of {', '.join(obj.ROLES)}."
            )
        ids = {prop.path: prop.id for prop in SCHEMA[type_name]}
        kept = {item.id for item in obj.extra}
        changes: dict[str, Any] = {}
        for path, value in self._values(obj, role).items():
            group, _, name = path.rpartition(".")
            target = getattr(obj, group) if group else obj
            if getattr(target, name) is not None or ids[path] in kept:
                continue
            if group:
                changes[group] = replace(changes.get(group, target), **{name: value})
            else:
                changes[name] = value
        return replace(obj, **changes)

    def _values(self, obj: StyledObject, role: str) -> dict[str, Any]:
        """Return the value that *role* gives each field that it styles."""
        colors: Colors = getattr(self, role) or self.title  # Only `current` can be None.
        if isinstance(obj, StaticText):
            font = {"title": self.title_font, "page": self.note_font, "label": self.label_font}
            return {
                "frame": 0,
                "content.text_color": colors.text,
                "content.back_color": colors.back,
                "content.font": font[role],
            }
        result: dict[str, Any] = {"frame": self.frame}
        if isinstance(obj, ChangeScreen):
            result["content.text_color"] = colors.text
            result["content.back_color"] = colors.back
            result["content.font"] = self.button_font
            return result
        if isinstance(obj, NumericEntry | NumericDisplay):
            result["value.text_color"] = colors.text
            result["value.back_color"] = colors.back
            result["value.font"] = self.value_font
        else:
            if isinstance(obj, IndicatorLight):
                states = {"on": colors, "off": self.idle}
            else:
                states = {"on": self.pressed or colors, "off": colors}
            for state, pair in states.items():
                result[f"{state}.text_color"] = pair.text
                result[f"{state}.back_color"] = pair.back
                result[f"{state}.font"] = self.button_font
        if obj.label.shown:
            result["label.text_color"] = self.label.text
            result["label.back_color"] = self.label.back
            result["label.font"] = self.label_font
        return result


WHITE_START = Colors(0, 15)
BLACK_STOP = Colors(15, 2)

PLANT_LIGHT = Theme(
    page=Colors(2, 13),
    title=Colors(15, 4),
    label=Colors(2, 13),
    idle=Colors(4, 12),
    neutral=Colors(4, 12),
    setpoint=Colors(0, 15),
    reading=Colors(0, 14),
    run=Colors(0, 90),
    warning=Colors(0, 24),
    fault=Colors(15, 17),
    start=Colors(0, 33),
    stop=Colors(15, 18),
    reset=Colors(15, 53),
    frame=16,
)
"""The default theme: light gray, a soft green running lamp, green Start and red Stop."""

PLANT_LIGHT_PLAIN_BUTTONS = replace(PLANT_LIGHT, start=WHITE_START, stop=BLACK_STOP)
"""`PLANT_LIGHT` with a white Start and a black Stop."""

PLANT_DARK = Theme(
    page=Colors(14, 2),
    title=Colors(15, 0),
    label=Colors(12, 2),
    idle=Colors(11, 4),
    neutral=Colors(11, 4),
    setpoint=Colors(15, 0),
    reading=Colors(14, 3),
    run=Colors(0, 90),
    warning=Colors(0, 24),
    fault=Colors(15, 17),
    start=Colors(0, 33),
    stop=Colors(0, 16),
    reset=Colors(15, 53),
    frame=16,
    # The title bar is as dark as the page, so it cannot mark a button.
    current=Colors(0, 13),
)

CLASSIC = Theme(
    page=Colors(0, 12),
    title=Colors(15, 52),
    label=Colors(0, 12),
    idle=Colors(15, 5),
    neutral=Colors(15, 5),
    setpoint=Colors(0, 15),
    reading=Colors(32, 0),
    run=Colors(0, 32),
    warning=Colors(0, 24),
    fault=Colors(15, 17),
    start=Colors(0, 33),
    stop=Colors(15, 18),
    reset=Colors(15, 51),
    frame=25,
)
