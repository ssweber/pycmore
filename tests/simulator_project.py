"""The project that `tests/test_simulator_live.py` runs in the simulator, for a CM5-T4W.

Each screen has its own tags, so the tests do not depend on their order. The only exception is the test
of the screen that the panel shows at the start, which must be the first.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from cmore_simulator import marks

from pycmore import (
    AlarmAction,
    Event,
    ScreenTrigger,
    Tag,
    TagAction,
    TagDataType,
    TagTrigger,
    write_events_all_xls,
)
from pycmore.ea9._sizes import TITLE_HEIGHT
from pycmore.ea9.kinds.messages import AlarmFilter
from pycmore.screens import (
    PANEL_4IN,
    PLANT_LIGHT,
    Font,
    alarm_list,
    box,
    button,
    column,
    grid,
    numeric_display,
    numeric_entry,
    panel,
    picture_button,
    popup,
    recipe_button,
    recipe_list,
    row,
    screen,
    screen_button,
    screen_list,
    selector,
    slider,
    stack,
    text_display,
    thumbwheel,
    trend,
    up_down,
    valve,
    when,
    write_ea9,
)
from tests.test_ea9_images import png

BIT, S16, U16 = TagDataType.DISCRETE, TagDataType.SIGNED_INT_16, TagDataType.UNSIGNED_INT_16
BITS = (
    "Entered Held Start_Bit Stop_Bit Pair_Run Unlock Hidden Show_A Show_B Show_D Show_E Show_F Ask Plain "
    "Show_T Trend_Add Trend_On Trend_Clear Covered Pump_Run In_A Pic_Go Pic_Fed Pic_Slow Recipe_Bit "
    "Alarm_1 Alarm_2 Alarm_3 Alarm_4 Show_Valves V_Open V_Closed"
)
NUMBERS = (
    "Percent Number Level Step_Up Step_Down One_Step Mode Recipe_Int Value_1 Value_2 Value_3 Slide"
)
TAGS = [
    *(Tag(name, BIT) for name in BITS.split()),
    *(Tag(name, S16) for name in NUMBERS.split()),
    Tag("Wheel", U16),
    Tag("Large", TagDataType.UNSIGNED_INT_32),
    Tag("Recipe_Float", TagDataType.FLOATING_PT_32),
    Tag("Same_Float", TagDataType.FLOATING_PT_32),
    Tag("Words", TagDataType.ASCII_STRING, data_count=20),
    Tag("Same_Words", TagDataType.ASCII_STRING, data_count=20),
]
# The tests read and press the rows of an alarm list at places that were measured with this font.
ALARM_FONTS: Any = dict.fromkeys(("header.font", "rows.font"), Font("Arial", 10))
RECIPES = {f"Recipe {n}": {f"Value_{c}": 10 * n + c for c in (1, 2, 3)} for n in range(1, 13)}

# The blank project has a screen 1. The Screen List of the simulator shows 13 rows. The screens after
# the alarms are the contents of the windows, and no test opens them.
START, LIMITS, HELD, NUMBER, WINDOWS, TREND, OTHER, BUTTONS, ALARMS = range(1, 10)
WINDOW_A, WINDOW_B, WINDOW_D, WINDOW_ASK, WINDOW_E, WINDOW_F, WINDOW_T = range(101, 108)
VALVES = 120
# The color of a box in the window A and in the window B, where the two windows overlap.
GREEN, YELLOW = 32, 24
LINE_COLOR = 51  # Of the trends.
# The colors of the pictures of a button, for the states ON and OFF.
PICTURE_ON, PICTURE_OFF = (250, 120, 10), (10, 120, 250)


HELD_BITS = "Held", "Start_Bit", "Stop_Bit", "Pair_Run", "Unlock", "Hidden", "Entered"


# The track of the slider, as the preview draws it.
TRACK_RECT = (306, 75, 460, 95)
# The place, the width and the height of each window. Its content starts one pixel further in.
AT_A, AT_B = (180, 60, 180, 140), (320, 60, 150, 140)
AT_D, AT_ASK = (180, 60, 200, 208), (180, 60, 200, 140)
# Also the window F. It covers no button of the window D that a test needs.
AT_E = (286, 124, 190, 140)
# The bits that open the windows.
SHOWN = ("Show_A", "Show_B", "Show_D", "Show_E", "Show_F", "Ask")
# The trend with every button, at the smallest width that shows them. The two others show only their line.
SCROLL_RECT, TREND_RECT, LARGE_RECT = (4, 72, 360, 268), (364, 72, 476, 268), (232, 4, 476, 68)
# The window T covers the whole screen of the trends. It has the trends that a tag controls, and these are
# their rectangles in it.
EVENT_RECT, TIMED_RECT = (4, 130, 234, 264), (240, 130, 472, 264)


def write_pictures(folder: Path) -> dict[str, Path]:
    """Write a picture with one color for each state of a button."""
    files = {}
    for state, color in (("on", PICTURE_ON), ("off", PICTURE_OFF)):
        files[state] = folder / f"{state}.png"
        files[state].write_bytes(png(40, 40, 8, 2, (b"\0" + bytes(color) * 40) * 40))
    return files


def plain(number: int, title: str):
    return screen(number, title, title_bar=False, padding=4, gap=6)


def build():
    """Return the `hmi` with all screens."""
    with tempfile.TemporaryDirectory() as folder:
        return build_with(write_pictures(Path(folder)))


def build_with(pictures: dict[str, Path]):
    """Return the `hmi`, with *pictures* on the buttons that have one."""
    size: dict[str, Any] = {"width": 108, "height": 90}
    with panel(PANEL_4IN, PLANT_LIGHT, tags=TAGS) as hmi:
        with plain(LIMITS, "Limits"):
            with row(gap=2):
                marks("Percent", 0, 500, 1000)
                marks("Slide", 0, 1000)
                for n in (1, 2, 3):
                    marks(f"Value_{n}", 0, 120 + n)
            with row():
                numeric_entry(
                    "0 to 100",
                    tag="Percent",
                    decimals=1,
                    digits=4,
                    limits=(0, 100),
                    width=164,
                    height=104,
                )
                recipe_list("Table", sheet="Recipes", recipes=RECIPES, **size)
                slider("Slide", tag="Slide", limits=(0, 100), decimals=1, width=182, height=108)
            screen_list(to=[2, 3, 4, 5], height=100, settings={"content.back_blink": True})

        with plain(HELD, "Held"):
            with row(gap=2):
                for tag in (*HELD_BITS, "Pic_Go", "Pic_Fed", "Pic_Slow"):
                    marks(tag, 0, 1)
                marks("One_Step", 0, 10, -10)
            with row():
                button("Hold", tag="Held", visible=when("Held", "==", 0), **size)
                with stack(**size):
                    button("Stop", tag="Stop_Bit", visible="Pair_Run")
                    button("Start", tag="Start_Bit", visible=when("Pair_Run", "==", 0))
                one = {"object_style": "one_button"}
                up_down("One", tag="One_Step", step=10, settings=one, width=150, height=90)
            with row():
                button("Unlock", tag="Unlock", action="toggle", **size)
                button("Secret", tag="Hidden", action="toggle", visible="Unlock", **size)
                tall: dict[str, Any] = {"width": 72, "height": 90, **pictures}
                picture_button(tag="Pic_Go", name="Go", **tall)
                picture_button(tag="Pic_Fed", name="Fed", feedback="Held", action="toggle", **tall)
                picture_button(tag="Pic_Slow", name="Slow", action="toggle", press_delay=1, **tall)

        with plain(NUMBER, "Numbers"):
            with row(gap=2):
                marks("Wheel", 0, 2345, 2346, 12345, 12346)
                marks("Step_Up", 32765, 32767, -32768)
                marks("Step_Down", -32765, -32768, 32767)
                marks("Mode", 0, 1, 2, 4, 8)
            with row():
                thumbwheel("Four", tag="Wheel", digits=4, width=150, height=100)
                up_down("Up", tag="Step_Up", step=10, width=150, height=100)
                up_down("Down", tag="Step_Down", step=10, width=150, height=100)
            with row():
                states = {1: "Hand", 2: "Off", 4: "Auto", 8: "Test"}
                selector("Mode", tag="Mode", states=states, width=350, height=90)
                values = {"Wheel": 12345, "Step_Up": 32765, "Step_Down": -32765}
                recipe_button("Set", values=values, width=80, height=80)

        with plain(WINDOWS, "Windows"):
            with row(gap=2):
                for tag in (*SHOWN, "Plain", "Covered", "Pump_Run", "In_A"):
                    marks(tag, 0, 1)
                marks("Number", 0, 12)
            with grid(2, gap=4, at=(4, 24, 170, 200)):
                for words, tag in (
                    ("A", "Show_A"),
                    ("B", "Show_B"),
                    ("D", "Show_D"),
                    ("Plain", "Plain"),
                    ("Run", "Pump_Run"),
                ):
                    button(words, tag=tag, action="toggle", grow=1)
                screen_button("Ask", to="Window Ask", grow=1)
            button("Covered", tag="Covered", action="toggle", at=(246, 126, 62, 62))

        with plain(TREND, "Trend"):
            with row():
                for level in (20, 80):
                    values = {"Level": level, "Large": level * 40_000_000}
                    recipe_button(f"Level {level}", values=values, width=68, height=64)
                button("Tags", tag="Show_T", action="set_on", width=68, height=64)
            every = dict.fromkeys(("buttons.pause", "buttons.stop", "buttons.clear"), True)
            plain_line = {"buttons.scroll": False, "stored_points": 30}
            for name, tag, high, seconds, settings, rect in (
                ("Scroll", "Level", 100, 10, every, SCROLL_RECT),
                ("Trend", "Level", 100, 30, plain_line, TREND_RECT),
                ("Large", "Large", 4_000_000_000, 30, plain_line, LARGE_RECT),
            ):
                left, top, right, bottom = rect
                trend(
                    name,
                    tag=tag,
                    limits=(0, high),
                    minutes=seconds / 60,
                    settings=settings,
                    at=(left, top, right - left, bottom - top),
                )

        with plain(OTHER, "Other"):
            with row():
                for level in (20, 80):
                    recipe_button(f"Level {level}", values={"Level": level}, width=108, height=60)
                button("Valves", tag="Show_Valves", action="toggle", width=108, height=60)
            # The Screen List has no free row for another screen. So this screen has the list of past
            # alarms, in the place that the lists have on the screens with the alarms.
            alarm_list(history=True, grow=1, settings=ALARM_FONTS)

        with plain(BUTTONS, "Recipe buttons"):
            with row(gap=2):
                marks("Recipe_Bit", 0, 1)
                marks("Recipe_Int", 0, -5, 7)
            with row():
                first = {"Recipe_Bit": True, "Recipe_Int": -5, "Recipe_Float": 12.5}
                then = {"Recipe_Bit": False, "Recipe_Int": 7, "Recipe_Float": -2.5}
                recipe_button(
                    "First", values={**first, "Words": "A long text"}, width=108, height=64
                )
                recipe_button("Then", values={**then, "Words": "Tea"}, width=108, height=64)
                recipe_button("Only Tea", values={"Same_Words": "Tea"}, width=108, height=64)
                numeric_entry("Type", tag="Same_Float", decimals=1, digits=4, width=108, height=64)
            with row():
                for tag in ("Recipe_Float", "Same_Float"):
                    numeric_display(
                        "Float", tag=tag, name=tag, decimals=1, digits=4, width=228, height=64
                    )
            with row():
                for tag in ("Words", "Same_Words"):
                    text_display("Words", tag=tag, name=tag, longest_text=12, width=228, height=64)

        for shown in AlarmFilter:
            with plain(ALARMS + shown, shown.name.replace("_", " ").capitalize()):
                with row():
                    for n in range(1, 5):
                        button(f"{n}", tag=f"Alarm_{n}", action="toggle", width=60, height=60)
                alarm_list(grow=1, settings={"summary": shown, **ALARM_FONTS})

        # The windows.
        with popup(WINDOW_A, "Window A", tag="Show_A", modal=False, at=AT_A):
            button("In A", tag="In_A", action="toggle", at=(2, 4, 60, 60))
            box(at=(130, 0, 48, 78), settings={"on_color": GREEN})
        with popup(WINDOW_B, "Window B", tag="Show_B", modal=False, at=AT_B):
            box(at=(0, 0, 48, 78), settings={"on_color": YELLOW})
        # The windows E and F open from the window D. They are here before it, so that the test of their
        # order does not pass by chance.
        with popup(WINDOW_E, "E", tag="Show_E", close="Close E", at=AT_E):
            box(at=(0, 0, 48, 78), settings={"on_color": YELLOW})
        with popup(WINDOW_F, "F", tag="Show_F", modal=False, close="Close F", at=AT_E):
            box(at=(0, 0, 48, 78), settings={"on_color": GREEN})
        with popup(WINDOW_D, "D", tag="Show_D", close="Close D", at=AT_D):
            numeric_entry("In D", tag="Number", digits=4, limits=(0, 9999), at=(4, 4, 90, 60))
            screen_button("Go", to=OTHER, at=(100, 4, 90, 60))
            screen_button("E", to=WINDOW_E, at=(4, 70, 90, 60))
            screen_button("F", to=WINDOW_F, at=(100, 70, 90, 60))
        with popup(WINDOW_T, "T", tag="Show_T", close="Close T", at=(0, 0, 480, 272)):
            keys = ("Add", "Trend_Add"), ("On", "Trend_On"), ("Clear", "Trend_Clear")
            for n, (words, tag) in enumerate(keys):
                button(words, tag=tag, action="toggle", at=(4 + 76 * n, 4, 72, 60))
            by_tag = (
                {"trigger_tag": "Trend_Add", "points": 10},
                {
                    "record_tag": "Trend_On",
                    "clear_tag": "Trend_Clear",
                    "interval": 1,
                    "points": 30,
                },
            )
            for settings, rect in zip(by_tag, (EVENT_RECT, TIMED_RECT), strict=True):
                left, top, right, bottom = rect
                place = left, top - TITLE_HEIGHT, right - left, bottom - top
                trend(tag="Level", limits=(0, 100), settings=settings, at=place)
        with popup(WINDOW_ASK, "Window Ask", tag="Ask", close="No", at=AT_ASK):
            recipe_button("Yes", values={"Pump_Run": False, "Ask": False}, at=(4, 4, 90, 60))
        valves()
    return hmi


# The window with the valves lies over the list on the screen OTHER. Its content is one pixel further in.
AT_VALVES = (4, 70, 472, 198)
# The colors of a valve that is open, closed, and neither or both.
VALVE_COLORS = (32, 18, 24)
VALVE_FAULT = 56


def valves() -> None:
    """Add a window with three valves for the same two switches."""
    tags: Any = {"opened": "V_Open", "closed": "V_Closed"}
    with popup(VALVES, "Valves", tag="Show_Valves", modal=False, at=AT_VALVES), row():
        with column(gap=0):
            for tag in ("V_Open", "V_Closed"):
                button(tag, tag=tag, action="toggle", width=80, height=60)
        with column(gap=2):
            for tag in ("V_Open", "V_Closed"):
                marks(tag, 0, 1)
        valve("Colors", **tags, settings={"back_colors": VALVE_COLORS})
        # Only one look of this valve has a text, and all have the same color.
        texts = ("OPEN", " ", " ")
        valve("Text", **tags, settings={"texts": texts, "back_colors": (VALVE_FAULT,) * 3})
        with stack():
            fault = {
                "texts": ("OPEN", "CLOSED", "FAULT"),
                "back_colors": (*VALVE_COLORS[:2], VALVE_FAULT),
            }
            valve("Fault", **tags, name="Upper", visible="V_Open", settings=fault)
            valve("Fault", **tags, name="Lower", settings={"back_colors": VALVE_COLORS})


EVENTS = [
    *(
        Event(
            number=n,
            name=f"Alarm {n}",
            trigger=TagTrigger.for_tag(Tag(f"Alarm_{n}", BIT)),
            # The width of the text tells the alarms apart in a picture.
            actions=[AlarmAction(["W" * 4 * n], require_confirmation=True, show_banner=False)],
        )
        for n in range(1, 5)
    ),
    Event(
        number=5,
        name="Start opens",
        trigger=ScreenTrigger(START),
        actions=[TagAction("Entered", on=True)],
    ),
    # These two do what the program of a PLC does with a Start and a Stop button.
    *(
        Event(number=n, name=tag, trigger=TagTrigger(tag), actions=[TagAction("Pair_Run", on=on)])
        for n, tag, on in ((6, "Start_Bit", True), (7, "Stop_Bit", False))
    ),
]


def write(folder: Path) -> tuple[Path, Path]:
    """Write the project and its events to *folder*, and return the two paths."""
    project, events = folder / "simulator.eap9", folder / "events.xls"
    write_ea9(project, build())
    write_events_all_xls(events, EVENTS)
    return project, events
