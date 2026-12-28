"""Live tests of `MicroAlarm` in the simulator of C-more Micro 4.51.

They run `build_alarms` of `tests/simulator_micro_project.py`. An alarm shows by the color of the page and by its text at
the top of the screen. Most tests run the simulator of an EA3-T4CL, whose window has no function keys. So the test of
`led=` runs the one of an EA3-T6CL. The test of a long text runs both. Nobody has listened for the beep.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51. No panel has shown these results.
"""

from __future__ import annotations

import sys
import time
import warnings
from collections.abc import Generator
from dataclasses import replace
from pathlib import Path
from typing import Any, get_args

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL  # noqa: E402

from pycmore import Tag, TagDataType  # noqa: E402
from pycmore.ea9 import _micro_alarms  # noqa: E402
from pycmore.ea9._micro_alarms import Led  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    LayoutWarning,
    MicroAlarm,
    PanelSize,
    numeric_display,
    panel,
    screen,
    when,
    write_micro,
)
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import (  # noqa: E402
    COMPARED,
    DOOR_OPEN,
    FAULT,
    FIRST_NUMBERS,
    MORE_NUMBERS,
    STATES_OF_ALARMS,
)
from tests.test_simulator_micro_live import _object  # noqa: E402

pytestmark = pytest.mark.cmore

# What the simulator shows for each word of `backlight` on a white page.
BRIGHT = 0xD0
COLORS = {
    "normal": (BRIGHT, BRIGHT, BRIGHT),
    "red": (BRIGHT, 0, 0),
    "blue": (0, 0, BRIGHT),
    "purple": (BRIGHT, 0, BRIGHT),
    "green": (0, BRIGHT, 0),
    "cyan": (0, BRIGHT, BRIGHT),
    "yellow": (BRIGHT, BRIGHT, 0),
    "off": (0, 0, 0),
}
WORDS: dict[tuple[int, ...], str] = {color: word for word, color in COLORS.items()}
BANNER_HEIGHT = 32
# The LEDs beside the page of an EA3-T6CL, from F1 to F5. A LED that is on is red.
LEDS = {led: (362, 6 + 49 * n) for n, led in enumerate(get_args(Led))}
RED = (255, 0, 0)


# This test comes before those that use `sim`, so that the module never runs two simulators at once.
def test_the_led_of_the_right_key_blinks(tmp_path: Path) -> None:
    path = tmp_path / "led.mgp"
    tags = [Tag("N", TagDataType.UNSIGNED_INT_16)]
    with panel(PANEL_EA3_6IN, tags=tags) as hmi, screen(1, "Main"):
        numeric_display("N", tag="N")
    write_micro(path, hmi, alarms=[MicroAlarm("", when("N", "==", 0), led="F3")])
    seen = set()
    with cs.simulate(lambda s: s.open(path), hmi.screens, tags, tmp_path, program=T6CL) as running:
        end = time.monotonic() + 5
        while time.monotonic() < end:
            picture = running.picture()
            seen.add(tuple(led for led, at in LEDS.items() if picture.at(*at) == RED))
            time.sleep(0.1)
    assert seen == {(), ("F3",)}


@pytest.mark.parametrize(
    ("size", "program", "width"),
    [
        (PANEL_EA3_4IN, T4CL, 8),
        # The window shows a panel in portrait at another place.
        (PANEL_EA3_4IN.portrait, replace(T4CL, panel_at=(64, 40)), 8),
        (PANEL_EA3_6IN, T6CL, 6),
        (PANEL_EA3_6IN.portrait, T6CL, 6),
    ],
)
def test_a_long_text_shows_as_far_as_the_warning_says(
    size: PanelSize, program: Any, width: int, tmp_path: Path
) -> None:
    """*width* is that of a letter of a long text, in pixels."""
    path, tags = tmp_path / "text.mgp", [Tag("N", TagDataType.UNSIGNED_INT_16)]
    with panel(size, tags=tags) as hmi, screen(1, "Main", title_bar=False):
        numeric_display("", tag="N", at=(4, 100, 100, 60))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)  # The text is too long for the panel.
        write_micro(path, hmi, alarms=[MicroAlarm("H" * 60, when("N", "==", 0))])
    ends = []
    with cs.simulate(
        lambda s: s.open(path), hmi.screens, tags, tmp_path, program=program
    ) as running:
        for _ in range(12):  # The text blinks.
            picture = running.picture()
            dark = [
                x
                for x in range(size.width)
                for y in range(16)
                if picture.at(x, y)[2] > 100 and max(picture.at(x, y)[:2]) < 50
            ]
            ends.append(max(dark, default=-1) + 1)
            time.sleep(0.2)
    room = _micro_alarms._ROOM[size.width, size.height]
    assert max(ends) == pytest.approx(room * width, abs=width / 2)


@pytest.fixture(scope="module")
def sim(tmp_path_factory: pytest.TempPathFactory) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    hmi = project.build_alarms()
    path = project.write(out, make=project.build_alarms)
    tags = hmi.tags.values()
    with cs.simulate(lambda s: s.open(path), hmi.screens, tags, out, program=T4CL) as running:
        yield running


def _seen(sim: cs.Simulator, seconds: float) -> tuple[set[str], set[frozenset[cs.Point]]]:
    """Return the backlights and the texts that the panel shows in *seconds*. No text is an empty set.

    A text is its dark points.
    """
    lights, texts = set(), set()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        picture = sim.picture()
        lights.add(WORDS[picture.at(476, 268)])
        # The text lies on a brighter color than the page.
        shown = picture.at(476, 2) != picture.at(476, 268)
        texts.add(_ink(picture, 0, 0, 340, BANNER_HEIGHT) if shown else frozenset())
        time.sleep(0.1)
    return lights, texts


def _ink(picture: cs.Picture, x: int, y: int, width: int, height: int) -> frozenset[cs.Point]:
    """Return the dark points of a text in a rectangle, counted from its first one.

    The page smooths the edges of a text, and the text of an alarm has none of these lighter points.
    """
    dark = 0.6 * sum(picture.at(x + width - 1, y + 1))
    found = [
        (across, down)
        for down in range(y, y + height)
        for across in range(x, x + width)
        if sum(picture.at(across, down)) < dark
    ]
    left, top = min(p[0] for p in found), min(p[1] for p in found)
    return frozenset((across - left, down - top) for across, down in found)


def _same(sim: cs.Simulator, words: str) -> frozenset[cs.Point]:
    """Return the points of *words* in the same font, from the `text` on the open screen."""
    rect = _object(sim, STATES_OF_ALARMS, f"Same {words}").rect
    return _ink(sim.settle(), rect.x + 1, rect.y + 1, rect.width - 2, rect.height - 2)


def _press(sim: cs.Simulator, button: str) -> None:
    """Press *button*, and wait until the alarms follow. The old text can stay for a moment after a press."""
    sim.press(button)
    time.sleep(1.5)


@pytest.fixture
def words(sim: cs.Simulator) -> dict[str, frozenset[cs.Point]]:
    """The points of each text. No alarm acts, and `STATES_OF_ALARMS` is open."""
    sim.open(STATES_OF_ALARMS)
    _press(sim, "Silent")
    return {words: _same(sim, words) for words in (FAULT, DOOR_OPEN)}


NOTHING: frozenset[cs.Point] = frozenset()


def test_an_alarm_for_off_acts_at_the_start_and_one_for_on_does_not(sim: cs.Simulator) -> None:
    # Each tag is 0. The alarm for DOOR is the highest one that acts, and it blinks.
    lights, texts = _seen(sim, 4)
    assert lights == {"red", "normal"}
    assert len(texts) == 2 and NOTHING in texts


def test_a_text_blinks_at_the_top(sim: cs.Simulator, words: dict[str, frozenset[cs.Point]]) -> None:
    assert _seen(sim, 3) == ({"normal"}, {NOTHING})
    _press(sim, "Fault")
    assert _seen(sim, 4) == ({"normal"}, {NOTHING, words[FAULT]})
    _press(sim, "Door")
    assert _seen(sim, 4) == ({"red", "normal"}, {NOTHING, words[DOOR_OPEN]})


def test_the_next_alarm_acts_when_the_first_one_ends(
    sim: cs.Simulator, words: dict[str, frozenset[cs.Point]]
) -> None:
    _press(sim, "Both")
    assert _seen(sim, 4) == ({"normal"}, {NOTHING, words[FAULT]})
    _press(sim, "Door")
    assert _seen(sim, 4) == ({"red", "normal"}, {NOTHING, words[DOOR_OPEN]})
    _press(sim, "Fault, 300")
    assert _seen(sim, 4) == ({"normal"}, {NOTHING, words[FAULT]})
    _press(sim, "300")
    assert _seen(sim, 2) == ({"red"}, {NOTHING})
    # An alarm with the usual color keeps those below it silent.
    _press(sim, "Quiet, 300")
    assert _seen(sim, 2) == ({"normal"}, {NOTHING})


@pytest.mark.parametrize("name", COMPARED)
def test_a_number_acts_as_its_comparison_says(sim: cs.Simulator, name: str) -> None:
    first = name in ("EQ", "NE", "LT")
    sim.open("BCD" if name == "BCD" else FIRST_NUMBERS if first else MORE_NUMBERS)
    each = COMPARED[name]
    for number, acts in each.acts.items():
        for button, light in (("Silent", "normal"), (f"{name} {number}", each.color)):
            _press(sim, button)
            wanted = light if acts else "normal"
            assert _seen(sim, 1) == ({wanted}, {NOTHING}), (button, number)
