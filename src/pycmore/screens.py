"""Build the screens of a panel in Python, and write a project file that C-more opens.

This module can still change in any release. The names in `pycmore.__all__` are stable.

These options work for every function that adds an object, such as `button`. The signatures below
call them `**common`. All but the last four also work for `row`, `column`, `grid`, `group` and `stack`:

- `width=` and `height=`: the size in pixels.
- `grow=1`: fill the space that is left. An object with `grow=2` gets twice as much of it.
- `horizontal=`: `"left"`, `"center"`, `"right"` or `"stretch"`, inside a column or a cell.
- `vertical=`: `"top"`, `"center"`, `"bottom"` or `"stretch"`, inside a row or a cell.
- `at=(x, y, width, height)`: an exact place, counted from the corner of the block around it.
- `on_top=True`: the object may lie over others.
- `font=`: a `Font` for the text of the object, or `"grow"` for the largest size that fits. On a block such
  as `row`, it is for each object inside. `Screen`, `Popup`, `pages` and `Panel` accept it too. The label
  above an object keeps its font.
- `visible=`: a Discrete tag, or a condition of `when`. The object shows while it is on or true.
- `name=`: the name of the object in C-more.
- `style=`: a `Style`, with a frame and fonts for this object in place of those of the theme.
- `settings=`: a dict with settings that no other argument decides. "Screen settings API" lists
  them. None in the dict is C-more's own default.

Some functions also have one of these. Each works in `settings=` too, under the same name:

- `look=`: how C-more draws the object, such as `"lever_up"` for a `switch` or `"analog"` for a `clock`. It
  never changes what a press does.
- `label=`: a label above an object that shows a text of its own, such as a `button`.
- `press_delay=`: how many seconds an operator must press before the object reacts, from 0.5 to 10
  in steps of 0.5. Without it, the object reacts at once.

A choice is always a word in quotes, such as `action="toggle"` or `settings={"sound": "beep"}`.
"""

from typing import TYPE_CHECKING

from .ea9._alarm_file import write_micro_alarms
from .ea9._script import write_script
from .ea9.build import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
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
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    ActionName,
    Font,
    FrameName,
    LayoutError,
    LayoutWarning,
    Panel,
    PanelSize,
    PasswordGroup,
    Popup,
    Screen,
    Style,
    Theme,
    alarm_list,
    bar,
    box,
    brightness,
    button,
    circle,
    clock,
    column,
    gauge,
    grid,
    group,
    lamp,
    language_button,
    line,
    numeric_display,
    numeric_entry,
    pages,
    picture,
    picture_button,
    qr,
    recipe_button,
    recipe_table_button,
    row,
    screen_button,
    screen_list,
    selector,
    slider,
    spacer,
    stack,
    switch,
    system_button,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    title_bar,
    trend,
    up_down,
    valve,
    volume,
    when,
)
from .ea9.micro import MicroAlarm, MicroMessage, ScreenProject, read_micro, write_micro
from .ea9.project import write_ea9
from .ea9.read import read_ea9
from .ea9.themes import Colors
from .ea9.translations import LanguageProblem, check_languages

__all__: list[str] = [
    "CLASSIC",
    "MicroAlarm",
    "MicroMessage",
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
    "Colors",
    "Font",
    "FrameName",
    "LanguageProblem",
    "LayoutError",
    "LayoutWarning",
    "Panel",
    "PanelSize",
    "PasswordGroup",
    "Popup",
    "Screen",
    "ScreenProject",
    "Style",
    "Theme",
    "alarm_list",
    "bar",
    "box",
    "brightness",
    "button",
    "check_languages",
    "circle",
    "clock",
    "column",
    "gauge",
    "grid",
    "group",
    "lamp",
    "language_button",
    "line",
    "numeric_display",
    "numeric_entry",
    "pages",
    "picture",
    "picture_button",
    "qr",
    "read_ea9",
    "read_micro",
    "recipe_button",
    "recipe_table_button",
    "row",
    "screen_button",
    "screen_list",
    "selector",
    "slider",
    "spacer",
    "stack",
    "up_down",
    "switch",
    "system_button",
    "text",
    "text_display",
    "text_entry",
    "text_lookup",
    "thumbwheel",
    "title_bar",
    "trend",
    "valve",
    "volume",
    "when",
    "write_ea9",
    "write_micro",
    "write_micro_alarms",
    "write_script",
]

if not TYPE_CHECKING:
    # A type checker accepts every import from a module that has `__getattr__`, so it must not see this one.

    def __getattr__(name: str) -> object:
        """Raise an ImportError that names the class for `panel`, `screen` or `popup`."""
        if block := {"panel": "Panel", "popup": "Popup", "screen": "Screen"}.get(name):
            raise ImportError(
                f"pycmore.screens has no {name}. Write {block} instead. Three blocks have a capital: "
                "Panel, Screen and Popup.",
                name=__name__,
            )
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
