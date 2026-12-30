"""The themes: the colors, frame and fonts that each role gets.

The code of a screen names a role of an object, such as `success`. `Theme.style` returns a copy of
the object with the colors, fonts and frame of that role. `dataclasses.replace` changes one
role of a theme.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from difflib import get_close_matches
from typing import TypeVar

from ._fonts import GROW, LAST_SIZE, Font
from ._object import StyledObject, colored, get_field, with_fields
from ._palette import contrast
from ._schema import FRAME, Frame, FrameName, word_problem
from ._sizes import FONTS, SMALL_FONTS, SMALLEST
from ._values import shown

_Object = TypeVar("_Object", bound=StyledObject)

LIMITS = {
    "title_font": "smallest_text",
    "value_font": "smallest_text",
    "button_font": "smallest_text",
    "label_font": "smallest_label",
    "note_font": "smallest_label",
    "alarm_button_font": "smallest_label",
}
"""The field of a `Theme` that limits the size of each of its fonts."""

MEANINGS = {
    "success": "running or OK",
    "info": "the operator has to do something",
    "warning": "suspended or close to a limit",
    "danger": "fault or aborted",
    "light": "on, and nothing to do",
    "primary": "the main button of a screen",
    "secondary": "any other button",
    "start": "a button that starts something, such as a pump",
    "stop": "a button that stops something, such as a pump",
}
"""The meaning of each role for a state of the machine and for a button.

The words are those of Bootstrap, except ``start`` and ``stop``. The names of the other colors of a `Theme`, such
as ``title``, say for which part of a screen a color is.
"""

STATES = ("success", "info", "warning", "danger", "light")
"""The roles for a state of the machine."""

BUTTONS = ("secondary", "primary", "start", "stop", *STATES)
"""The roles for a button. A button has the first one if the caller names none and passes no ``lamp=``."""

_OTHER_WORDS = {
    "error": "danger",
    "fault": "danger",
    "alarm": "danger",
    "critical": "danger",
    "run": "success",
    "running": "success",
    "ok": "success",
    "neutral": "secondary",
    "default": "secondary",
    "reset": "primary",
    "operator": "info",
    "action": "info",
    "white": "light",
    "done": "light",
}
"""The role that somebody means with another common word. No function accepts these words."""

TYPO = 0.86
"""The cutoff of `get_close_matches` that a typo such as ``stopp`` reaches, but not a word such as ``step``."""

CLOSE = 0.75
"""A lower cutoff. A word such as ``cleaning`` does not reach it for ``warning``, which has another meaning."""


def meant_role(word: object, roles: Sequence[str]) -> str | None:
    """Return the one of *roles* that somebody means with *word*, or None if that is not clear."""
    if not isinstance(word, str):
        return None
    word = word.strip().lower()
    known = {role.lower(): role for role in roles}
    # A role of the theme can have one of the other words as its name.
    if found := known.get(word) or known.get(_OTHER_WORDS.get(word, "")):
        return found
    # pycmore checks a button with the role `stop`, so a hint must not turn a Step button into a Stop.
    typos = get_close_matches(word, known, cutoff=TYPO)
    close = get_close_matches(word, known, n=len(known), cutoff=CLOSE)
    found = next((name for name in close if name in typos or name not in ("start", "stop")), None)
    return None if found is None else known[found]


def role_advice(role: object, roles: Sequence[str]) -> str:
    """Return what to pass in place of *role*, which is not one of *roles*, for an error message."""
    meant = meant_role(role, roles)
    guess = f"Did you mean {meant!r}? " if meant else ""
    known = (f"{role} ({MEANINGS[role]})" if role in MEANINGS else role for role in roles)
    return f"{guess}Pass one of {', '.join(known)}."


@dataclass(frozen=True)
class Colors:
    """A text color and a back color, as numbers 0 to 127 of the palette."""

    text: int
    back: int

    def __post_init__(self) -> None:
        for value in (self.text, self.back):
            if type(value) is not int or not 0 <= value <= 127:
                raise ValueError(f"A color number is {shown(value)}. It must be 0 to 127.")


def _held_frame(owner: str, frame: FrameName | Frame) -> Frame:
    if problem := FRAME.check(frame) or word_problem(FRAME, frame):
        raise ValueError(f"The frame of a {owner} is {shown(frame)}. {problem}")
    return FRAME.held(frame)


@dataclass(frozen=True, kw_only=True)
class Style:
    """The frame and the fonts that a call gives its object with ``style=``:

        flat = Style(frame="none")
        button("Start", tag="Start", style=flat)

    A field that is None comes from the theme. An object ignores a field that it has no use for, such as
    *label_font* on a button. A value in ``settings=`` replaces the one of the style. `dataclasses.replace`
    makes a variant.
    """

    frame: FrameName | Frame | None = None
    font: Font | None = None  # The text or the value on the object.
    label_font: Font | None = None  # The label of the object.

    def __post_init__(self) -> None:
        if self.frame is not None:
            object.__setattr__(self, "frame", _held_frame("style", self.frame))
        for name in ("font", "label_font"):
            if not isinstance(getattr(self, name), Font | None):
                more = ' "grow" works only as font=.' if getattr(self, name) == GROW else ""
                raise TypeError(f"Pass {name} of a style as a Font.{more}")


@dataclass(frozen=True, kw_only=True)
class Theme:
    """The colors of each role, the frame of the controls and the fonts.

    A font that is None is the standard font for the size of the panel. For example, a button has Arial 12
    bold on a 4 inch panel and Arial 16 bold on a larger one. If you set a font, every panel with this theme
    uses it. To read or change a standard font, call `with_fonts` first:

        font = PLANT_LIGHT.with_fonts().button_font
        replace(PLANT_LIGHT, button_font=replace(font, size=18))

    Each font is for these texts:

    - `title_font` is for the title of a screen, and for a `text` with the role ``title``.
    - `button_font` is for the text of a button, a lamp, a switch, a selector and a clock, for the label
      of a group, and for the value that a bar, a gauge or a slider shows as digits.
    - `label_font` is for the label above an object, for a `text`, and for the header and
      the rows of an alarm list.
    - `alarm_button_font` is for the buttons of an alarm list. If it is None, they have the `label_font`.
      The standard `label_font` gets smaller there if the list is narrow. `alarm_list` describes this.
    - `value_font` is for the value in a numeric or text display or entry, and in a thumbwheel.
    - `note_font` is for the numbers at the scale of a bar, a gauge or a slider, and for the numbers, the
      times and the legend of a trend.

    *frame* is a name of `FrameName`, such as ``"raised"``. The names ``none``, ``simple``, ``raised``,
    ``double`` and ``default`` work on every panel. On a C-more Micro, `Panel` replaces another frame with
    ``raised`` or ``double`` and warns once. A button of a C-more Micro gets ``simple`` in place of ``none``.

    *smallest_label* and *smallest_text* are sizes in points, 12 if you do not set them. `Panel` warns about
    each font of the theme that is smaller, and each call warns about a smaller font in its ``style=`` or
    ``settings=``. pycmore uses the font all the same. If your operators can read smaller texts, set a lower
    number. 0 turns the warnings off.

    - *smallest_label* is for the label above an object, a `text`, the numbers of a scale and the texts of an
      alarm list.
    - *smallest_text* is for the text on a button or a lamp, a value, the title of a screen and the label of
      a `group`.

    pycmore chooses a font with less than 12 points for two texts, because there is no room for more. The
    `note_font` is Arial 10. As long as *smallest_label* is 12 or less, only a `note_font` with less than 10
    points gets a warning. The buttons of an alarm list get 9 to 11 points if the list is narrow. That gets no
    warning.

    *roles* has the roles of your own, for a meaning that no other role has:

        theme = replace(PLANT_LIGHT, roles={"cleaning": Colors(text=15, back=60)})
        lamp("CIP", tag="CIP_Active", role="cleaning")

    Every argument that accepts ``success`` accepts them too. A name has only the letters A to Z, digits and ``_``.
    It cannot be the name of a field of the theme. The theme copies your dictionary. To add or change a role later,
    call `replace` as above and do not change ``theme.roles``.
    """

    page: Colors  # The background of a screen.
    title: Colors  # The title bar.
    label: Colors  # A text on the page, and the label of an object.
    idle: Colors  # A lamp that is off.
    setpoint: Colors  # A value that the operator can change.
    reading: Colors  # A value that the operator can only read.
    success: Colors  # Running or OK.
    info: Colors  # The operator has to do something.
    warning: Colors  # Suspended, or close to a limit.
    danger: Colors  # A fault, or aborted.
    light: Colors  # On, and nothing to do, such as a finished batch.
    primary: Colors  # The main button of a screen.
    secondary: Colors  # Any other button.
    start: Colors  # A button that starts something, such as a pump.
    stop: Colors  # A button that stops something, such as a pump.
    panel: Colors  # A quiet area behind other objects, and the texts and labels on it.
    border: int  # The color of a line, and of the edge of a shape or a group.
    frame: FrameName | Frame
    pressed: Colors | None = None  # The ON state of a button, instead of its role's colors.
    # The button of the screen that is shown. None gives it the colors of the title bar.
    current: Colors | None = None
    title_font: Font | None = None
    label_font: Font | None = None
    value_font: Font | None = None
    button_font: Font | None = None
    note_font: Font | None = None  # The small text at the divisions of a scale.
    alarm_button_font: Font | None = None  # `AlarmMessage2` chooses the font if this is None.
    smallest_label: int = SMALLEST
    smallest_text: int = SMALLEST
    # A dictionary has no hash. Two equal themes still have the same one.
    roles: Mapping[str, Colors] = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        for item in fields(self):
            value = getattr(self, item.name)
            if item.name == "roles":
                object.__setattr__(self, "roles", _held_roles(value))
            elif item.name == "frame":
                object.__setattr__(self, "frame", _held_frame("theme", value))
            elif item.name == "border":
                Colors(value, value)
            elif item.name.startswith("smallest_"):
                if type(value) is not int or not 0 <= value <= LAST_SIZE:
                    raise ValueError(
                        f"The {item.name} of a theme is {shown(value)}. Use a whole number of 1 to "
                        f"{LAST_SIZE}, or 0 for no warning."
                    )
            elif item.name.endswith("_font"):
                if value is not None and not isinstance(value, Font):
                    raise TypeError(f"Pass {item.name} of a theme as a Font.")
            elif not isinstance(value, Colors) and not (
                value is None and item.name in ("pressed", "current")
            ):
                raise TypeError(f"Pass {item.name} of a theme as Colors.")

    def with_fonts(self, *, small: bool = False) -> Theme:
        """Return the theme with a standard font in each field that has none.

        `alarm_button_font` stays None, because its standard font depends on the width of the list. *small* is
        `PanelSize.small`.
        """
        fonts = SMALL_FONTS if small else FONTS
        return replace(self, **{n: font for n, font in fonts.items() if getattr(self, n) is None})

    def style(self, obj: _Object, role: str) -> _Object:
        """Return *obj* with each unset color, font and frame set to the value of *role*.

        A value that *obj* sets stays. So does a property of `extra`. The label gets colors and
        a font only if it is shown. A font that is None in this theme is that of a 7 inch panel.

        Raises:
            TypeError: *obj* is not an object that has roles.
            ValueError: *role* does not fit the type of *obj*.
        """
        type_name = type(obj).__name__
        if not isinstance(obj, StyledObject):
            raise TypeError(f"A {type_name} has no role.")
        if role not in (known := self.known_roles(obj.ROLES)):
            raise ValueError(
                f"{type_name} {obj.name!r}: role is {shown(role)}. {role_advice(role, known)}"
            )
        theme = self.with_fonts()
        values = obj.look(theme, role)
        if obj.shown_label() is not None:
            values |= colored("label", theme.label, theme.label_font)
        ids = {prop.path: prop.id for prop in obj.SETTINGS}
        kept = {item.id for item in obj.extra}
        unset = {
            path: value
            for path, value in values.items()
            if get_field(obj, path) is None and ids[path] not in kept
        }
        return with_fields(obj, unset)

    def on(self, back: int, role: str) -> Theme:
        """Return the theme for the objects on an area with the color *back*.

        Its texts and labels have that back color. *role* is the role of the area. If *back* is not
        a color of that role, the texts are black or white, whichever is easier to read.
        """
        known = (self.colors(role), self.idle, self.label)
        found = next((colors for colors in known if colors.back == back), None)
        text = max(0, 15, key=lambda color: contrast(color, back))
        return replace(self, label=found or Colors(text, back))

    def known_roles(self, roles: Sequence[str]) -> tuple[str, ...]:
        """Return *roles*, and also `Theme.roles` if *roles* has those for a state of the machine.

        Every check of a role asks this method, so an object accepts all roles of the theme or none.
        """
        return (*roles, *self.roles) if set(STATES) <= set(roles) else tuple(roles)

    def colors(self, role: str) -> Colors:
        """Return the colors of *role*."""
        if role in self.roles:
            return self.roles[role]
        return getattr(self, role) or self.title  # Only `current` can be None.


def _held_roles(roles: object) -> dict[str, Colors]:
    """Return a copy of *roles* for a `Theme`. Raise if a name or a value is not allowed."""
    example = '{"cleaning": Colors(text=15, back=60)}'
    if not isinstance(roles, Mapping):
        raise TypeError(f"Pass roles of a theme as a dictionary, such as {example}.")
    used = {item.name: str(item.type) for item in fields(Theme)}
    for name, colors in roles.items():
        if not isinstance(name, str) or not re.fullmatch("[A-Za-z0-9_]+", name):
            raise ValueError(
                f"{shown(name)} cannot be the name of a role. Use only the letters A to Z, digits and _."
            )
        if kind := used.get(name.lower()):
            what = "color" if kind.startswith("Colors") else "field"
            raise ValueError(
                f"{shown(name)} cannot be a role of your own, because the theme has a {what} with that name. "
                f"Change that {what} of the theme instead, or choose another name."
            )
        if not isinstance(colors, Colors):
            raise TypeError(f"Pass the role {name} of a theme as Colors, as in {example}.")
    return dict(roles)


def least_size(theme: Theme, name: str) -> int:
    """Return the size in points below which the font *name* of *theme* gets a warning."""
    least = getattr(theme, LIMITS[name])
    if name == "note_font" and least <= SMALLEST:
        # The numbers of a scale have no room for more than their standard size.
        return min(least, FONTS[name].size)
    return least


# The dark blue of `primary` hardly shows on the page of PLANT_DARK. On this blue, the black digits of a gauge
# are easy to read too.
INFO = Colors(0, 49)
WHITE_START = Colors(0, 15)
BLACK_STOP = Colors(15, 2)

PLANT_LIGHT = Theme(
    page=Colors(2, 13),
    title=Colors(15, 4),
    label=Colors(2, 13),
    idle=Colors(4, 12),
    setpoint=Colors(0, 15),
    reading=Colors(0, 14),
    success=Colors(0, 90),
    info=INFO,
    warning=Colors(0, 24),
    danger=Colors(15, 17),
    light=Colors(0, 15),
    primary=Colors(15, 53),
    secondary=Colors(0, 12),
    start=Colors(0, 33),
    stop=Colors(15, 18),
    panel=Colors(2, 14),
    border=8,
    frame="simple",
)
"""The default theme: light gray, a soft green running lamp, green Start and red Stop."""

PLANT_LIGHT_PLAIN_BUTTONS = replace(PLANT_LIGHT, start=WHITE_START, stop=BLACK_STOP)
"""`PLANT_LIGHT` with a white Start and a black Stop."""

PLANT_DARK = Theme(
    page=Colors(14, 2),
    title=Colors(15, 0),
    label=Colors(14, 2),
    idle=Colors(11, 4),
    setpoint=Colors(15, 0),
    reading=Colors(14, 3),
    success=Colors(0, 90),
    info=INFO,
    warning=Colors(0, 24),
    danger=Colors(15, 17),
    light=Colors(0, 15),
    primary=Colors(15, 53),
    secondary=Colors(15, 5),
    start=Colors(0, 33),
    stop=Colors(0, 16),
    panel=Colors(14, 3),
    border=7,
    frame="simple",
    # The title bar is as dark as the page, so it cannot mark a button.
    current=Colors(0, 13),
)
"""A theme with a dark page and light texts."""

CLASSIC = Theme(
    page=Colors(0, 12),
    title=Colors(15, 52),
    label=Colors(0, 12),
    idle=Colors(15, 5),
    setpoint=Colors(0, 15),
    reading=Colors(32, 0),
    success=Colors(0, 32),
    info=INFO,
    warning=Colors(0, 24),
    danger=Colors(15, 17),
    light=Colors(0, 15),
    primary=Colors(15, 51),
    secondary=Colors(15, 5),
    start=Colors(0, 33),
    stop=Colors(15, 18),
    panel=Colors(0, 13),
    border=7,
    frame="raised",
)
"""A theme with a gray page and the frame ``raised``."""

# Color 106 of the palette looks like the indigo of Material Design, and color 111 like its light indigo. `reading` is not
# the color of `page` or `panel`, because C-more draws no edge around the empty part of a bar.
MATERIAL_LIGHT = Theme(
    page=Colors(2, 13),
    title=Colors(15, 106),
    label=Colors(5, 13),
    idle=Colors(4, 12),
    setpoint=Colors(2, 15),
    reading=Colors(2, 14),
    success=Colors(0, 89),
    info=INFO,
    warning=Colors(0, 29),
    danger=Colors(15, 70),
    light=Colors(0, 15),
    primary=Colors(15, 106),
    secondary=Colors(106, 15),
    start=Colors(15, 35),
    stop=Colors(15, 18),
    panel=Colors(2, 13),
    border=10,
    frame="none",
    # With the indigo of the title bar, the button of the open screen would look like the main button.
    current=Colors(0, 111),
)
"""A flat theme with the colors of Material Design: an indigo title bar, and white buttons with indigo texts."""

MATERIAL_DARK = Theme(
    page=Colors(14, 1),
    title=Colors(15, 3),
    label=Colors(12, 1),
    idle=Colors(11, 3),
    setpoint=Colors(15, 3),
    reading=Colors(15, 2),
    success=Colors(0, 89),
    info=INFO,
    warning=Colors(0, 29),
    danger=Colors(0, 68),
    light=Colors(0, 15),
    primary=Colors(15, 106),
    secondary=Colors(15, 4),
    start=Colors(0, 86),
    stop=Colors(15, 70),
    panel=Colors(14, 1),
    border=5,
    frame="none",
    # The title bar has the color of an entry, so it cannot mark a button.
    current=Colors(0, 111),
)
"""A flat theme with a black page, and dark gray buttons with white texts. It goes with `MATERIAL_LIGHT`."""
