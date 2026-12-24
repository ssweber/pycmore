"""The project that `tests/test_simulator_micro_live.py` runs in the simulators, for a C-more Micro.

It has each function of `pycmore.screens` that a C-more Micro accepts. The Screen List of the simulator of
C-more Micro shows four rows, so the project has at most four screens. The blank project for a CM5 panel has
a screen 1, so the numbers start at 2.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from cmore_simulator import marks
from micro_folder import with_folder

from pycmore import Tag, TagDataType
from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    Font,
    box,
    button,
    circle,
    column,
    group,
    lamp,
    line,
    numeric_display,
    numeric_entry,
    panel,
    row,
    screen,
    screen_button,
    selector,
    stack,
    text,
    text_display,
    when,
    write_ea9,
)


@dataclass(frozen=True)
class Number:
    """An entry with limits and decimals, and what the operator must get."""

    name: str
    data_type: TagDataType
    decimals: int
    limits: tuple[float, float]
    accepted: dict[str, int | None]  # What the operator types, and the number in the tag then.
    refused: tuple[str, ...]


_T = TagDataType
# The limits of an unsigned number are above those of a signed one of the same size.
VALUES = [
    Number(
        "S32",
        _T.SIGNED_INT_32,
        2,
        (-1000, 1000),
        {"-1000.00": -100000, "1000.00": 100000},
        ("-1000.01", "1000.01"),
    ),
    Number("U32", _T.UNSIGNED_INT_32, 2, (0, 3e7), {"30000000.00": 3000000000}, ("30000000.01",)),
    Number("B32", _T.BCD_INT_32, 2, (0, 500), {"500.00": 50000}, ("500.01",)),
    Number(
        "S16", _T.SIGNED_INT_16, 1, (-10, 100), {"-10.0": -100, "100.0": 1000}, ("-10.1", "100.1")
    ),
    Number(
        "U16", _T.UNSIGNED_INT_16, 1, (10, 6000), {"10.0": 100, "6000.0": 60000}, ("9.9", "6000.1")
    ),
    Number("B16", _T.BCD_INT_16, 1, (0, 500), {"500.0": 5000}, ("500.1",)),
    # C-more cannot compare such a tag with "==", so it has no marks.
    Number("F32", _T.FLOATING_PT_32, 1, (0, 100), {"100.0": None, "99.5": None}, ("100.1",)),
]
TAGS = [
    *(Tag(name, _T.DISCRETE) for name in "Press Release Pair_Run Test Hand Auto".split()),
    Tag("Count", _T.SIGNED_INT_16),
    *(Tag(number.name, number.data_type) for number in VALUES),
]
ENTRIES, SHOWN, BUTTONS, SHAPES = "Entries", "Shown", "Buttons", "Shapes"


# A text that looks like the number of a `numeric_display` in this theme.
SAME: Any = {
    "font": Font("Arial", 18, bold=True),
    "height": 28,
    "settings": {"content.text_color": 0, "content.back_color": 14},
}


def _numbers() -> None:
    """Add the screen with the entries, and the one with what the operator must read then."""
    rows = VALUES[:3], VALUES[3:]
    with screen(2, ENTRIES):
        with row(gap=2):
            for number in VALUES:
                marks(number.name, *(n for n in number.accepted.values() if n is not None))
        for numbers in rows:
            with row():
                for number in numbers:
                    name, limits = number.name, number.limits
                    numeric_entry(name, tag=name, decimals=number.decimals, limits=limits)
    with screen(3, SHOWN):
        for numbers in rows:
            with row(gap=5):
                for number in numbers:
                    with column(gap=2):
                        numeric_display(number.name, tag=number.name, decimals=number.decimals)
                        text([*number.accepted][-1], name=f"Same {number.name}", **SAME)


def build(size: Any = PANEL_EA3_4IN) -> Any:
    """Return the `hmi` for a panel of *size*. Only an EA3-T4CL has room for every object."""
    with panel(size, PLANT_LIGHT, tags=TAGS) as hmi:
        if size == PANEL_EA3_4IN:
            _numbers()
        with screen(4, BUTTONS, title_bar=False):
            with row(gap=2):
                for tag in ("Press", "Release", "Pair_Run", "Test", "Hand", "Auto"):
                    marks(tag, 0, 1)
            with row(grow=1):
                button("Hold", tag="Press", grow=1)
                button("Break", tag="Release", action="momentary_off", grow=1)
                with stack(grow=1):
                    button("Stop", tag="Pair_Run", action="set_off", visible="Pair_Run")
                    stopped = when("Pair_Run", "!=", 1)
                    button("Start", tag="Pair_Run", action="set_on", visible=stopped)
                if size == PANEL_EA3_4IN:
                    selector("Mode", tags={"Hand": "H", "Auto": "A"}, off="O", width=186)
            with row(grow=1):
                with group("Group", grow=1):
                    button("Test", tag="Test", on="Test is on", role="run", action="toggle", grow=1)
                lamp("Pump", tag="Pair_Run", on="Runs", off="Stopped", grow=1)
                if size == PANEL_EA3_4IN:
                    words: Any = {"on": "Up", "off": "Closed"}
                    text_display("Door", tag="Test", name="Door", grow=1, **words)
                screen_button("Go", to=SHAPES, grow=1)
        with screen(5, SHAPES):
            with row(grow=1):
                numeric_entry("Count", tag="Count", grow=1)
                box(name="box", role="run", visible=when("Count", ">", 5), grow=1)
                circle(name="circle", role="run", visible=when("Count", "<", 5), grow=1)
                line(name="line", visible=when("Count", ">=", 5))
            with row(grow=1):
                text("Text", name="text", visible=when("Count", "<=", 5), grow=1)
                lamp("Lamp", tag="Test", name="lamp", visible=when("Count", "!=", 5), grow=1)
                numeric_display(
                    "Same", tag="Count", name="display", visible=when("Count", "==", 5), grow=1
                )
                screen_button("Back", to=4, grow=1)
    return hmi


def write(folder: Path, size: Any = PANEL_EA3_4IN) -> Path:
    """Write the project for C-more Micro to *folder*, which it also stores as its own folder."""
    path = folder / "simulator.mgp"
    write_micro(path, build(size), click="serial")
    container = parse_container(path.read_bytes(), MICRO)
    first, *others = container.sections
    assert first is not None  # `write_micro` always writes it.
    sections = (with_folder(first, f"{folder}\\"), *others)
    path.write_bytes(format_container(type(container)(sections, container.screens), MICRO))
    return path


def write_moved(folder: Path) -> tuple[Path, ScreenProject]:
    """Write the same project after `move_screens` moved it to a CM5-T4W. Return the path and the screens."""
    moved = move_screens(read_micro(write(folder)), PANEL_4IN)
    path = folder / "moved.eap9"
    write_ea9(path, moved.screens, moved.tags)
    return path, moved
