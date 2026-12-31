"""The project that `tests/test_simulator_live.py` runs in the simulators, for a CM5-T4W and an EA9-T7CL.

Each screen has its own tags, so the tests do not depend on their order. The only exception is the test
of the screen that the panel shows at the start, which must be the first. All screens share the language of
the panel, so a test that changes it goes back to language 1.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from cmore_simulator import marks

from pycmore import (
    AlarmAction,
    Event,
    LanguageKey,
    LanguageRow,
    Message,
    ScreenTrigger,
    Tag,
    TagAction,
    TagDataType,
    TagTrigger,
    format_events_all_xls,
    format_messages_xls,
    write_events_all_xls,
    write_language_xls,
    write_messages_xls,
)
from pycmore.ea9._sizes import TITLE_HEIGHT
from pycmore.ea9.kinds.messages import AlarmFilter
from pycmore.ea9.objects import Screen as BuiltScreen
from pycmore.screens import (
    PANEL_4IN,
    PLANT_LIGHT,
    Font,
    Panel,
    Popup,
    Screen,
    alarm_list,
    bar,
    box,
    brightness,
    button,
    clock,
    column,
    gauge,
    grid,
    lamp,
    language_button,
    numeric_display,
    numeric_entry,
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
    stack,
    switch,
    system_button,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    trend,
    up_down,
    valve,
    volume,
    when,
    write_ea9,
)
from tests.ea9_tables import with_palette_numbers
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
# The tags of the screens that `add_controls` adds.
F32, TEXT = TagDataType.FLOATING_PT_32, TagDataType.ASCII_STRING
CONTROL_BITS = (
    "Off_Held Set_Bit Slow_Bit Long_Bit Late_Bit Command Turned Lever Sel_A Sel_B Sel_C Slow_A Slow_B "
    "Show_Held Show_Stop Cond_Bit Picture_Bit Under "
    "Tri_Hand Tri_Auto Tri_Slow_A Tri_Slow_B Slow_Lit Slow_Command"
)
CONTROL_NUMBERS = "Tenths Slide_Right Slide_Up Below_0 Scaled Scaled_Tenths Cond Cond_Tenths Half Message_No Steps Word_No"
TAGS += [
    *(Tag(name, BIT) for name in CONTROL_BITS.split()),
    *(Tag(name, S16) for name in CONTROL_NUMBERS.split()),
    *(
        Tag(name, U16)
        for name in ("Unsigned", "Cond_Unsigned", "Steps_Unsigned", "State", "Digits")
    ),
    *(Tag(name, TagDataType.UNSIGNED_INT_32) for name in ("Long", "Cond_Long", "Word_Long")),
    *(Tag(name, F32) for name in ("Float", "Decimal", "Same_Decimal", "Digits_Float")),
    *(Tag(name, TEXT, data_count=10) for name in ("Typed", "Same_Typed")),
    Tag("Long_Text", TEXT, data_count=40),
]
# The project has no message with the number 0 or 3. Message 1 has two letters in the first language, and
# one more in each further language.
MESSAGES = [Message(1, ["M" * (n + 1) for n in range(1, 10)]), Message(2, ["MMMMMMMM"])]
RECIPES = {f"Recipe {n}": {f"Value_{c}": 10 * n + c for c in (1, 2, 3)} for n in range(1, 13)}

# The blank project has a screen 1. The Screen List of the simulator shows 13 rows. The screens from 101
# on are the contents of the windows, and no test opens them in the list.
START, LIMITS, HELD, NUMBER, WINDOWS, TREND, OTHER, BUTTONS, ALARMS = range(1, 10)
WINDOW_A, WINDOW_B, WINDOW_D, WINDOW_ASK, WINDOW_E, WINDOW_F, WINDOW_T = range(101, 108)
VALVES = 120
# The Screen List ends with these screens, so `Simulator.open` finds each of them after it has scrolled.
# They fill its 13 rows. With one more screen, `Simulator.open` would not find the first of them.
(
    GAUGES,
    BARS,
    SLIDERS,
    ENTRIES,
    CONDITIONS,
    PRESSES,
    HOLDS,
    HALF,
    TEXTS,
    STATES,
    SYSTEM,
    CHOICES,
    LANGUAGES,
) = range(201, 214)
WINDOW_HELD, WINDOW_STOP = 108, 109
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
AT_HELD, AT_STOP = (300, 60, 150, 140), (280, 60, 196, 140)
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
    return Screen(number, title, title_bar=False, padding=4, gap=6)


def build():
    """Return the `hmi` with all screens."""
    with tempfile.TemporaryDirectory() as folder:
        return build_with(write_pictures(Path(folder)))


def build_with(pictures: dict[str, Path]):
    """Return the `hmi`, with *pictures* on the buttons that have one."""
    size: dict[str, Any] = {"width": 108, "height": 90}
    with Panel(PANEL_4IN, PLANT_LIGHT, tags=TAGS) as hmi:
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
                recipe_table_button("Table", sheet="Recipes", recipes=RECIPES, **size)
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
                picture_button(tag="Pic_Fed", name="Fed", lamp="Held", action="toggle", **tall)
                picture_button(tag="Pic_Slow", name="Slow", action="toggle", press_delay=2, **tall)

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
            plain_line = {"buttons.scroll": False, "stored_points": 15}
            for name, tag, high, seconds, settings, rect in (
                ("Scroll", "Level", 100, 10, every, SCROLL_RECT),
                ("Trend", "Level", 100, 15, plain_line, TREND_RECT),
                ("Large", "Large", 4_000_000_000, 15, plain_line, LARGE_RECT),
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
                        tag, on = f"Alarm_{n}", f"{n} ON"
                        button(f"{n}", tag=tag, on=on, action="toggle", width=60, height=60)
                alarm_list(grow=1, settings={"summary": shown, **ALARM_FONTS})

        # The windows.
        with Popup(WINDOW_A, "Window A", tag="Show_A", modal=False, at=AT_A):
            button("In A", tag="In_A", action="toggle", at=(2, 4, 60, 60))
            box(at=(130, 0, 48, 78), settings={"on_color": GREEN})
        with Popup(WINDOW_B, "Window B", tag="Show_B", modal=False, at=AT_B):
            box(at=(0, 0, 48, 78), settings={"on_color": YELLOW})
        # The windows E and F open from the window D. They are here before it, so that the test of their
        # order does not pass by chance.
        with Popup(WINDOW_E, "E", tag="Show_E", close="Close E", at=AT_E):
            box(at=(0, 0, 48, 78), settings={"on_color": YELLOW})
        with Popup(WINDOW_F, "F", tag="Show_F", modal=False, close="Close F", at=AT_E):
            box(at=(0, 0, 48, 78), settings={"on_color": GREEN})
        with Popup(WINDOW_D, "D", tag="Show_D", close="Close D", at=AT_D):
            numeric_entry("In D", tag="Number", digits=4, limits=(0, 9999), at=(4, 4, 90, 60))
            screen_button("Go", to=OTHER, at=(100, 4, 90, 60))
            screen_button("E", to=WINDOW_E, at=(4, 70, 90, 60))
            screen_button("F", to=WINDOW_F, at=(100, 70, 90, 60))
        with Popup(WINDOW_T, "T", tag="Show_T", close="Close T", at=(0, 0, 480, 272)):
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
        with Popup(WINDOW_ASK, "Window Ask", tag="Ask", close="No", at=AT_ASK):
            recipe_button("Yes", values={"Pump_Run": False, "Ask": False}, at=(4, 4, 90, 60))
        valves()
        add_controls(pictures)
    return hmi


# The window with the valves lies over the list on the screen OTHER. Its content is one pixel further in.
AT_VALVES = (4, 70, 472, 198)
# The colors of a valve that is open, closed, and neither or both.
VALVE_COLORS = (32, 18, 24)
VALVE_FAULT = 56


def valves() -> None:
    """Add a window with three valves for the same two switches."""
    tags: Any = {"opened": "V_Open", "closed": "V_Closed"}
    with Popup(VALVES, "Valves", tag="Show_Valves", modal=False, at=AT_VALVES), row():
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


SMALL: dict[str, Any] = {"width": 60, "height": 60}
# What the author of a screen writes for a tag that holds tenths, and for a decimal number.
ZONES = {"success": (20, 50), "warning": (50, 80), "danger": (80, 100)}
GAUGE_NUMBERS = (-5, 0, 19.9, 20.1, 50, 79.9, 80, 105)
BAR_NUMBERS = (-60, -50, -25, 0, 50, 60)
COMPARISONS = ("==", "!=", "<", ">", "<=", ">=")
COMPARED = {"Cond": -5, "Cond_Unsigned": 40_000, "Cond_Long": 4_000_000_000}


def add_controls(pictures: dict[str, Path]) -> None:
    """Add the screens on which the tests try the arguments of the controls."""
    add_scales()
    add_entries()
    add_conditions()
    add_presses()
    add_held_windows()
    with plain(HALF, "Half"):
        with row():
            for n in (0, 505, 1000):
                recipe_button(f"{n}", values={"Half": n}, **SMALL)
        trend("Half", tag="Half", limits=(0, 1000), minutes=1, height=194)
    add_texts()
    add_states(pictures)
    add_system()
    add_choices()
    add_languages()


def add_scales() -> None:
    size: dict[str, Any] = {"decimals": 1, "digits": 5, "height": 172}
    with plain(GAUGES, "Gauges"):
        with row(gap=4):
            for n in GAUGE_NUMBERS:
                values = {"Tenths": round(n * 10), "Float": n}
                recipe_button(f"{n}", values=values, width=54, height=60)
        with row():
            for tag in ("Tenths", "Float"):
                gauge("Gauge", tag=tag, name=tag, limits=(0, 100), zones=ZONES, width=228, **size)
    with plain(BARS, "Bars"):
        with row():
            for n in BAR_NUMBERS:
                values = {"Tenths": round(n * 10), "Float": n}
                recipe_button(f"{n}", values=values, **SMALL)
        with row():
            size["limits"] = (-50, 50)
            bar("Right", tag="Tenths", name="Right", width=228, **size)
            bar("Up", tag="Float", name="Up", look="up", width=110, **size)
            start = {"bipolar.enabled": True, "bipolar.value": 25}
            bar(
                "From 25",
                tag="Tenths",
                name="From 25",
                look="up",
                width=110,
                settings=start,
                **size,
            )
    with plain(SLIDERS, "Sliders"):
        with row():
            for tag in ("Slide_Right", "Slide_Up"):
                marks(tag, -500, 0, 500)
            recipe_button("Middle", values={"Slide_Right": 0, "Slide_Up": 0}, width=76, height=60)
        with row():
            slider("Right", tag="Slide_Right", name="Right", width=228, **size)
            slider("Up", tag="Slide_Up", name="Up", look="up", width=110, **size)


def add_entries() -> None:
    # The tag has 0 to 1000 for 0 to 100 on the panel.
    ends = {"plc1": 0, "plc2": 1000, "display1": 0, "display2": 100}
    scaled = {"scaling.enabled": True, **{f"scaling.{name}": end for name, end in ends.items()}}
    # The tag has 0 to 2000 for 0.0 to 100.0. C-more scales to a whole number, so the ends have no point.
    ends = {"plc1": 0, "plc2": 2000, "display1": 0, "display2": 1000}
    tenths = {"scaling.enabled": True, **{f"scaling.{name}": end for name, end in ends.items()}}
    with plain(ENTRIES, "Entries"):
        with row():
            marks("Below_0", -200, 0, 200)
            marks("Unsigned", 0, 60_000)
            marks("Long", 0, 4_000_000_000)
            marks("Scaled", 0, 1000)
            marks("Scaled_Tenths", 0, 1000, 2000)
        with row():
            numeric_entry("-20 to 20", tag="Below_0", limits=(-20, 20), decimals=1, digits=4)
            numeric_entry("-5 to 99.5", tag="Decimal", limits=(-5, 99.5), decimals=1, digits=5)
            numeric_entry("To 60000", tag="Unsigned", limits=(0, 60_000))
            numeric_entry("Scaled", tag="Scaled", limits=(0, 100), settings=scaled)
        with row():
            numeric_entry("To 4 billion", tag="Long", limits=(0, 4_000_000_000), width=200)
            for n in (99.5, -5):
                recipe_button(f"{n}", values={"Same_Decimal": n}, **SMALL)
        with row():
            for tag in ("Decimal", "Same_Decimal"):
                numeric_display("Decimal", tag=tag, name=tag, decimals=1, digits=5)
            limits = 0, 1000
            numeric_entry("Tenths", tag="Scaled_Tenths", limits=limits, decimals=1, settings=tenths)


def add_conditions() -> None:
    bit = "Cond_Bit"
    size: dict[str, Any] = {"width": 20, "height": 20, "settings": {"on_color": GREEN}}
    with plain(CONDITIONS, "Conditions"):
        with row():
            for words, step in (("Below", -1), ("Same", 0), ("Above", 1)):
                values = {tag: n + step for tag, n in COMPARED.items()}
                values |= {"Cond_Tenths": 500 + step, bit: step == 1}
                recipe_button(words, values=values, width=76, height=60)
        for tag, n in COMPARED.items():
            with row():
                for comparison in COMPARISONS:
                    box(name=f"{tag} {comparison}", visible=when(tag, comparison, n), **size)
        with row():
            box(name="on", visible=bit, **size)
            for comparison, n in (("==", 1), ("!=", 0), (">", 0), ("==", 0), ("!=", 1), ("<", 1)):
                box(name=f"bit {comparison} {n}", visible=when(bit, comparison, n), **size)
        with row():
            lamp("Lamp", tag=bit, name="Lamp", visible=when("Cond_Tenths", ">", 500))
            text("WORDS", name="Words", width=100, visible=when("Cond_Tenths", "<", 500))
            numeric_display(
                "Number",
                tag="Cond_Tenths",
                name="Number",
                decimals=1,
                visible=when("Cond_Tenths", "==", 500),
            )


def add_presses() -> None:
    size: dict[str, Any] = {"width": 62, "height": 60}
    with plain(PRESSES, "Presses"):
        with row(gap=2):
            for tag in CONTROL_BITS.split()[:13]:
                marks(tag, 0, 1)
        with row(gap=5):
            button("Off", tag="Off_Held", action="momentary_off", **size)
            button("Set", tag="Set_Bit", action="set_on", **size)
            button("Clear", tag="Set_Bit", action="set_off", **size)
            button("Slow", tag="Slow_Bit", press_delay=3, **size)
            button("Long", tag="Long_Bit", press_delay=3, action="toggle", **size)
            button("Late", tag="Late_Bit", settings={"release_delay": 1.5}, **size)
            button(
                "I",
                tag="Command",
                lamp="Set_Bit",
                on="MMM",
                role="danger",
                name="Command",
                **size,
            )
        with row():
            switch("Switch", tag="Turned", name="Switch", vertical="top")
            switch("Lever", tag="Lever", look="lever_up", name="Lever", height=94, vertical="top")
            names = {"Sel_A": "A", "Sel_B": "B", "Sel_C": "C"}
            selector("Select", tags=names, width=140, height=94, vertical="top")
            with column():
                button("I", tag="Set_Bit", on="MMM", action="toggle", name="Button", **size)
                lamp("Lamp", tag="Set_Bit", role="danger", on="MMM", off="I", name="Lamp", width=76)
        names = {"Slow_A": "A", "Slow_B": "B"}
        selector("Slow select", tags=names, press_delay=2, at=(4, 186, 160, 82))


def add_held_windows() -> None:
    with plain(HOLDS, "Holds"):
        with row():
            for tag in ("Show_Held", "Show_Stop", "Pair_Run"):
                marks(tag, 0, 1)
        with row():
            button("Look", tag="Show_Held", **SMALL)
            button("Open", tag="Show_Stop", action="set_on", **SMALL)
            recipe_button("Run", values={"Pair_Run": True}, **SMALL)
    # Each window is modal, so the finger is on a button that no longer works.
    with Popup(WINDOW_HELD, "Held", tag="Show_Held", close=None, at=AT_HELD):
        box(at=(0, 0, 60, 60), settings={"on_color": GREEN})
    with Popup(WINDOW_STOP, "Stop", tag="Show_Stop", close="Close", at=AT_STOP):
        button("Stop", tag="Stop_Bit", role="stop", at=(4, 4, 90, 60))


def add_texts() -> None:
    with plain(TEXTS, "Texts"):
        with row(gap=5):
            text_entry("Typed", tag="Typed", width=200)
            values = {"Same_Typed": "ab12", "Digits": 23456, "Digits_Float": 23456}
            recipe_button("ab12", values=values, **SMALL)
            for n, words in (
                (1, "ABCDEFGH IJKLMNOP QRST"),
                (2, "ABCDEFGH IJKLMNOP UVWX"),
                (3, "XBCDEFGH IJKLMNOP QRST"),
            ):
                number = (0, 1234, 2345, 12345)[n]
                values = {"Digits": number, "Digits_Float": number, "Message_No": n}
                values = {**values, "Long_Text": words}
                recipe_button(f"{n}", values=values, width=44, height=60)
            values = {"Message_No": 0, "Digits": 13456, "Digits_Float": 13456}
            recipe_button("0", values=values, width=44, height=60)
        with row():
            for tag in ("Typed", "Same_Typed"):
                text_display("Text", tag=tag, name=f"Shows {tag}", width=200)
        with row():
            text_display("Long", tag="Long_Text", name="Long", longest_text=6, width=160)
            text_lookup("Message", tag="Message_No", name="Message", width=200)
        with row():
            for tag in ("Digits", "Digits_Float"):
                numeric_display("4 digits", tag=tag, digits=4, name=tag, width=160)
            recipe_button("AB12", values={"Same_Typed": "AB12"}, **SMALL)


def add_states(pictures: dict[str, Path]) -> None:
    with plain(STATES, "States"):
        with row():
            marks("Steps", -3, 25)
            marks("Steps_Unsigned", 0, 65_535)
        with row():
            for n in (0, 1, 2, 3, 5):
                recipe_button(f"{n}", values={"State": n}, **SMALL)
        with row():
            on, off = pictures["on"], pictures["off"]
            picture(tag="State", states={0: on, 2: off, 5: on}, name="State")
            picture(tag="Picture_Bit", on=on, off=off, name="Bit")
            button("Bit", tag="Picture_Bit", action="toggle", name="Turn", **SMALL)
        with row():
            up_down("Steps", tag="Steps", step=10, limits=(-3, 25))
            up_down("Unsigned", tag="Steps_Unsigned", step=10)
            for words, n, large in (("Low", 21, 23), ("High", 1, 65_512)):
                values = {"Steps": n, "Steps_Unsigned": large}
                recipe_button(words, values=values, **SMALL)


QR_TEXT = "https://example.com"


def add_system() -> None:
    """Add the controls of the panel itself.

    There is no button for the hour. It could change the clock of the PC, so no test may press it.
    """
    with plain(SYSTEM, "System"):
        with row():
            brightness("Brightness")
            volume("Volume")
            marks("Under", 0, 1)
        with row():
            system_button("Off", action="screen_off")
            button("Under", tag="Under", action="toggle")
            clock("Time", look="analog", settings={"second_hand": True})
            qr(QR_TEXT, settings={"version": 2, "mask": 1})


def add_choices() -> None:
    """Add the screen of `selector` with `off=`, and of `text_display` for a bit and for a number."""
    with plain(CHOICES, "Choices"):
        with row(gap=2):
            for tag in ("Tri_Hand", "Tri_Auto", "Tri_Slow_A", "Tri_Slow_B"):
                marks(tag, 0, 1)
        with row(gap=4):
            tags = {"Tri_Hand": "HAND", "Tri_Auto": "AUTO"}
            selector("Choose", tags=tags, off="OFF", width=170, height=94)
            tags = {"Tri_Slow_A": "A", "Tri_Slow_B": "B"}
            selector("Slowly", tags=tags, off="O", press_delay=2, width=130, height=94)
            recipe_button("Both", values={"Tri_Hand": True, "Tri_Auto": True}, **SMALL)
            text_display("Bit", tag="Tri_Hand", on="M", off="MMM", name="Bit", width=94)
        with row(gap=4):
            words = {-5: "M", 0: "MM", 7: "MMMM"}
            roles = {7: "warning"}
            size: dict[str, Any] = {"width": 116, "height": 60}
            text_display("Word", tag="Word_No", states=words, roles=roles, name="Word", **size)
            last: Any = {"other_number": "last_text"}
            text_display("Last", tag="Word_No", states=words, name="Last", settings=last, **size)
            large = {4_000_000_000: "M", 1: "MMM"}
            text_display("Long", tag="Word_Long", states=large, name="Long", **size)
        with row(gap=4):
            for n in (-5, 0, 7, 3):
                number = 4_000_000_000 if n == 7 else 1
                values = {"Word_No": n, "Word_Long": number}
                recipe_button(f"{n}", values=values, **SMALL)


def add_languages() -> None:
    """Add the buttons for the language, a delayed `switch` and `button`, and three more round buttons."""
    round_one: dict[str, Any] = {"look": "round", "width": 76, "height": 76}
    with plain(LANGUAGES, "Languages"):
        with row(gap=2):
            for tag in ("Slow_Lit", "Slow_Command"):
                marks(tag, 0, 1)
        with row():
            switch("Slow", tag="Slow_Lit", press_delay=2, width=110, height=80)
            button(
                "I",
                tag="Slow_Command",
                lamp="Slow_Lit",
                on="MMM",
                action="toggle",
                press_delay=3,
                name="Command",
                width=110,
                height=80,
            )
            text("M", name="Translated", width=220, height=40)
        with row():
            for n in (1, 3, 9):
                language_button(f"{n}", language=n, **round_one)
            system_button("Off", action="screen_off", **round_one)
            recipe_table_button("Table", sheet="Recipes", recipes=RECIPES, **round_one)


# The text "Translated" has one letter in the first language, and one more in each further language. The
# import leaves the first language as it is, because C-more 9.03 can crash after an import that changes the
# first language of some texts. `docs/guides/translations.md` lists them.
TRANSLATIONS = [
    LanguageRow(LanguageKey("Languages", "Translated", "Text"), ["M" * n for n in range(1, 10)])
]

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


def write(folder: Path) -> tuple[Path, dict[str, Path]]:
    """Write the project, its messages, its events and its translations to *folder*.

    Return the path of the project, and the path of each file to import by the kind of the import.
    """
    project = folder / "simulator.eap9"
    imports = {"messages": folder / "messages.xls", "events-all": folder / "events.xls"}
    imports["language"] = folder / "language.xls"
    write_ea9(project, build())
    write_messages_xls(imports["messages"], MESSAGES)
    write_events_all_xls(imports["events-all"], EVENTS)
    write_language_xls(imports["language"], TRANSLATIONS)
    return project, imports


def write_for_ea9(folder: Path, screens: Iterable[BuiltScreen]) -> tuple[Path, dict[str, Path]]:
    """Write *screens*, the messages and the events for the EA9 editor, which has the colors of its palette.

    The project is for an EA9-T7CL, and the screens fill only the top left part of its panel. The result is
    that of `write`, without translations, because no run has imported some into the EA9 editor. `simulate`
    refuses the screen `SYSTEM` there, because it has a `volume`. So leave it out of *screens*.
    """
    project = folder / "simulator.eap9"
    imports = {"messages": folder / "messages.xls", "events-all": folder / "events.xls"}
    write_ea9(project, screens, TAGS)
    messages = [with_palette_numbers(message) for message in MESSAGES]
    imports["messages"].write_bytes(format_messages_xls(messages, check_limits=False))
    events = [
        replace(
            event,
            actions=tuple(
                with_palette_numbers(action) if isinstance(action, AlarmAction) else action
                for action in event.actions
            ),
        )
        for event in EVENTS
    ]
    imports["events-all"].write_bytes(format_events_all_xls(events, check_limits=False))
    return project, imports
