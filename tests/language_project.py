"""The project whose Language Edit export is `arrays_language.XLS` in `tests/fixtures/cmore/v9.03/language-arrays/`.

`build_project` returns its screens. They have every type of object with several texts under one
name, two screens with one title, and boxes, which C-more exports with no text. Each text differs
from the others, and in each language.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pycmore.ea9._object import get_field, with_fields
from pycmore.screens import (
    PANEL_7IN,
    box,
    button,
    circle,
    group,
    lamp,
    numeric_entry,
    panel,
    popup,
    row,
    screen,
    selector,
    text,
    text_display,
    trend,
    up_down,
    valve,
)
from pycmore.tags import Tag, TagDataType

BITS = "Fan Lit Hand Auto Low High Opened Closed Show"
NUMBERS = "Mode Step Level Speed"
TAGS = [
    *(Tag(name, TagDataType.DISCRETE) for name in BITS.split()),
    *(Tag(name, TagDataType.SIGNED_INT_16) for name in NUMBERS.split()),
]


def nine(text: str) -> tuple[str, ...]:
    """Return *text* for language 1, and a text with the number of the language for the others."""
    return (text, *(f"{text} /{number}" for number in range(2, 10)))


def _translated(value: Any) -> Any:
    if isinstance(value, tuple):
        return tuple(_translated(each) for each in value)
    return nine(value) if isinstance(value, str) and value.strip() else value


#: The fields of the objects that have a text for each language.
TEXT_FIELDS = (
    "on.text",
    "off.text",
    "content.text",
    "label.text",
    "x_axis.title",
    "y_axis.title",
    "on_texts",
    "off_texts",
    "texts",
    "line_names",
)


def _in_nine_languages(obj: Any) -> Any:
    paths = {prop.path for prop in obj.SETTINGS} & set(TEXT_FIELDS)
    return with_fields(obj, {path: _translated(get_field(obj, path)) for path in sorted(paths)})


def build_project() -> tuple[list[Any], dict[str, Tag]]:
    """Return the screens and the tags of the project."""
    with panel(PANEL_7IN, tags=TAGS) as hmi:
        with screen(1, "Choices"):
            with row():
                states = {1: "Slow", 2: "Medium", 4: "Fast"}
                selector("Speed choice", tag="Mode", states=states, name="SE_Mode")
                tags = {"Hand": "By hand", "Auto": "By itself"}
                selector("Hand or auto", tags=tags, off="Stopped", name="SE_Hand")
            with row():
                steps = {-5: "Fault", 0: "Waiting", 3: "Filling", 40: "Heating"}
                text_display("Step now", tag="Step", states=steps, name="TD_Step")
                valve(
                    "Inlet",
                    opened="Opened",
                    closed="Closed",
                    settings={"texts": ("Is open", "Is closed", "Is moving")},
                    name="VA_Inlet",
                )
            with row():
                button("Fan off", tag="Fan", on="Fan on", label="Fan button", name="PB_Fan")
                lamp("Light", tag="Lit", on="Light on", off="Light off", name="IL_Lit")
                numeric_entry("Setpoint", tag="Speed", limits=(0, 9), name="NE_Speed")
        with screen(2, "Curves"):
            trend(
                "Levels",
                tags={"Level": "Tank level", "Speed": "Pump speed", "Step": "Step number"},
                limits=(0, 100),
                minutes=5,
                settings={"x_axis.title": "Time of day", "y_axis.title": "Percent"},
                name="TR_Level",
                grow=1,
            )
        with screen(3, "Shapes"):
            with row():
                box(height=60, width=60, name="BX_Plain")
                circle(tag="Lit", height=60, width=60, name="CI_Lit")
                text("Only a text", name="ST_Text")
            with group("Pumps"):
                up_down("Faster", tag="Speed", step=1, name="UD_Speed")
        for number in (4, 5):
            with screen(number, "Tank"):
                states = {1: f"Drain {number}", 2: f"Hold {number}", 4: f"Fill {number}"}
                selector(f"Tank {number}", tag="Mode", states=states, name="SE_Tank")
                box(height=60, name="BX_Tank")
        with popup(101, "Window", tag="Show", over=[3]):
            text("In the window", name="ST_Window")
    screens = [
        replace(page, objects=tuple(_in_nine_languages(obj) for obj in page.objects))
        for page in hmi.screens
    ]
    return screens, hmi.tags
