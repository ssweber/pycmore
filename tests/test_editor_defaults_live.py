"""Compare the objects of the EA9 editor with those that `read_ea9` and `write_ea9` make of them, in two simulators.

The EA9 editor leaves out each setting that has its default. `_ea9_defaults.py` says what a missing setting means, and
`read_ea9` returns it where `write_ea9` would choose another value. So each object of the editor stands next to the one
with these values: five digits, four wheels, white as the color that a picture leaves out. If C-more used another
default, the two would look different.

The tests run in the simulator of the EA9 editor 6.80 and in that of C-more 9.03, which gets the project by an import.
They run only with ``PYCMORE_LIVE=1``. What a simulator shows is no proof for a panel.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
import simulator_programs as programs  # noqa: E402

from pycmore.ea9._object import with_fields  # noqa: E402
from pycmore.ea9.objects import Screen as Plain  # noqa: E402
from pycmore.screens import Font, button, numeric_display, recipe_button  # noqa: E402

from . import editor_objects as made  # noqa: E402
from . import editor_pairs as pairs  # noqa: E402
from .test_simulator_live import import_project  # noqa: E402
from .test_simulator_numbers_live import same  # noqa: E402

pytestmark = pytest.mark.cmore

SETS: dict[str, dict[str, Any]] = {
    "A": {"S16": -100, "U16": 7, "S32": 123456, "U32": 4000000000, "B16": 1234, "F32": 12.5}
    | {"TEXT_1": "AB"},
    "B": dict.fromkeys(("S16", "U16", "S32", "U32", "B16", "F32"), 0),
    "C": {"S16": 32767, "U16": 65535, "S32": 2147483647, "U32": 4294967295, "B16": 9999, "F32": 99},
    "D": {"S16": 1, "U16": 4, "S32": -7, "U32": 7, "B16": 7, "F32": 43.21},
}
"""What a press on each button writes."""
KINDS = (
    *(f"NumericEntry {tag}" for tag in ("S16", "S32", "F32")),
    *(f"NumericDisplay {tag}" for tag in ("S32", "U32", "F32")),
    *(f"IncDecValue {tag}" for tag in ("S16", "U32", "F32")),
    *("Thumbwheel U16", "Thumbwheel B16", "LookupText S16", "MultiStateIndicator S16"),
    *("MultiStateBitmap U16", "StaticBitmap", "AnimationBitmap", "DynamicBitmap BIT_1"),
    *("BitmapButton BIT_1", "TriStateSwitch BIT_1", "ValveIndicator BIT_1", "QR"),
    *("RadioButton S16", "AnalogMeter S16", "AnalogMeter F32", "BarMeter F32"),
)
TRIGGERED = "DynamicText BIT_1"
TEN_DIGITS = "ten digits"
KEYS = {str(n): (161 + 46 * ((n - 1) % 3), 198 - 36 * ((n - 1) // 3)) for n in range(1, 10)}
KEYS |= {"0": (207, 233), "Enter": (299, 233), "Cancel": (299, 126)}
"""The keys of the keypad that the EA9 editor gives a new entry, from its top left corner."""
TITLE = (10, 10)


@dataclass(frozen=True)
class Case:
    """A simulator and what depends on it."""

    program: programs.Program
    room: pairs.Room
    keypad: tuple[int, int]
    """Where the keypad starts on the panel."""


CASES = {
    "6.80": Case(programs.EA9, pairs.EA9_ROOM, (237, 106)),
    "9.03": Case(programs.CM5, pairs.CM5_ROOM, (77, 2)),
}


def _items() -> list[pairs.Pair]:
    every = [pair for name in made.projects(False) for pair in pairs.pairs(name)]
    found = [pair for pair in every if pair.name in KINDS]
    assert len(found) == len(KINDS)
    for name in ("AnalogMeter", "BarMeter", "Slider"):
        shown: pairs.Change = {"display.shown": True}
        found += [pairs.variant(f"{name} with {tag}", name, tag, shown) for tag in ("S32", "F32")]
    for kind in range(4):
        texts = {
            "number_type": kind,
            "numbers": (-100, 0, 32767),
            "used": (True,) * 3,
            "texts": ("low", "zero", "high"),
            0xB140: ((0, 0), (1, 0), (2, 0)),
        }
        found.append(pairs.variant(f"texts {kind}", "MultiStateIndicator", "S16", texts))
    # The editor wrote only a part of the texts.
    some = {"button_count": 3, "on_texts": (None, "yes"), "off_texts": ("no",)}
    found.append(pairs.variant("some texts", "RadioButton", "U16", some))
    assert not [loss for pair in found for loss in pair.losses if not loss.note]
    (text,) = (pair for pair in every if pair.name == TRIGGERED)
    # `write_ea9` refuses the trigger, so this one has none.
    found.append(replace(text, obj=replace(text.obj, extra=())))
    (display,) = (pair for pair in found if pair.name == "NumericDisplay S32")
    ten = with_fields(display.obj, {"total_digits": 10})
    return [*found, replace(display, name=TEN_DIGITS, obj=ten)]


def _below(room: pairs.Room) -> None:
    """Add the buttons that write the numbers, and a display for each tag."""
    top = room.height + 2
    small = Font("Arial", 8)
    for n, (name, values) in enumerate(SETS.items()):
        recipe_button(name, values=values, at=(28 * n, top, 28, 30))
    button("one", tag="BIT_1", action="toggle", at=(112, top, 28, 30))
    button("two", tag="BIT_2", action="toggle", at=(140, top, 28, 30))
    for n, tag in enumerate(("S16", "U16", "F32", "B16", "S32", "U32")):
        at = (168 + 46 * n + 18 * (n > 4), top, 64 if n > 3 else 46, 30)
        numeric_display("", tag=tag, name=f"got {tag}", font=small, at=at)


@dataclass(frozen=True)
class Running:
    """A simulator with the pairs."""

    sim: cs.Simulator
    case: Case
    screens: dict[int, list[pairs.Pair]]

    def open(self, name: str) -> pairs.Pair:
        """Open the screen with the pair *name* and return the pair."""
        for number, there in self.screens.items():
            for pair in there:
                if pair.name == name:
                    self.sim.open(number)
                    return pair
        raise LookupError(name)

    def same(self, pair: pairs.Pair) -> bool:
        # In C-more 9.03, a thumbwheel and a gauge can differ in one column of pixels at another place of the panel.
        columns = 1 if pair.name.startswith(("Thumbwheel", "AnalogMeter")) else 0
        return same(self.sim, pair.editor, pair.pycmore, columns)

    def keypad(self) -> bool:
        x, y = self.case.keypad
        color = self.sim.settle().at(x + TITLE[0], y + TITLE[1])
        return color == self.sim.program.keypad_color

    def key(self, name: str) -> None:
        self.sim.tap((self.case.keypad[0] + KEYS[name][0], self.case.keypad[1] + KEYS[name][1]))

    def type(self, name: str, number: str) -> bool:
        """Type *number* into the entry *name* and return whether C-more accepted it."""
        self.sim.press(name)
        self.sim.wait(f"no keypad for {name}", self.keypad)
        for digit in number:
            self.key(digit)
        self.key("Enter")
        if not self.keypad():
            return True

        def cancelled() -> bool:
            # C-more accepts no press while it shows its message about the limits.
            if self.keypad():
                self.key("Cancel")
            return not self.keypad()

        self.sim.wait("Cancel did not close the keypad", cancelled, 15)
        return False


@pytest.fixture(scope="module", params=CASES)
def running(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[Running]:
    case, out = CASES[request.param], tmp_path_factory.mktemp("defaults")
    items, ea9 = _items(), case.program is programs.EA9
    # The blank project for C-more 9.03 has a screen 1.
    screens = pairs.screens_of(items, 1 if ea9 else 2, lambda: _below(case.room), case.room)
    pairs.write_pairs(path := out / "pairs.eap9", screens, items)

    def opened(session: Any) -> None:
        if ea9:
            session.open(path)
        else:
            import_project(session, path)

    there = {
        screen.number: [p for p in items if any(o.name == p.editor for o in screen.objects)]
        for screen in screens
    }
    every = screens if ea9 else [Plain(1, "Screen 1"), *screens]
    with cs.simulate(opened, every, made.TAGS, out, program=case.program) as sim:
        yield Running(sim, case, there)


def test_an_object_shows_the_same_with_the_defaults(running: Running) -> None:
    wrong = []
    for number, there in running.screens.items():
        running.sim.open(number)
        for name in ("", *SETS, "one", "two"):
            if name:
                running.sim.press(name)
            wrong += [
                f"{pair.name} after {name or 'the start'}"
                for pair in there
                if pair.name not in (TRIGGERED, TEN_DIGITS) and not running.same(pair)
            ]
        for bit in ("one", "two"):
            running.sim.press(bit)
    assert not wrong


def test_a_display_with_ten_digits_looks_different(running: Running) -> None:
    """So the test above can see how many digits the display of the editor has."""
    pair = running.open(TEN_DIGITS)
    running.sim.press("A")
    assert not running.same(pair)


@pytest.mark.parametrize("tag", ["S16", "S32"])
def test_an_entry_accepts_the_same_numbers(running: Running, tag: str) -> None:
    """The number of digits limits only what the entry shows, and not what the operator can type."""
    pair, sim = running.open(f"NumericEntry {tag}"), running.sim
    for number, fits in (("123", True), ("12345", True), ("1234567", tag == "S32")):
        shown = []
        for name in (pair.editor, pair.pycmore):
            sim.press("B")
            zero = sim.pixels(f"got {tag}")
            assert running.type(name, number) is fits, (name, number)
            shown.append(sim.pixels(f"got {tag}"))
            assert (shown[-1] != zero) is fits
        assert shown[0] == shown[1]


@pytest.mark.parametrize("tag", ["S16", "U32", "F32"])
def test_up_and_down_write_the_same_number(running: Running, tag: str) -> None:
    pair, sim = running.open(f"IncDecValue {tag}"), running.sim
    seen = []
    for name in SETS:
        for part in ((0.25, 0.5), (0.75, 0.5)):
            shown = []
            for each in (pair.editor, pair.pycmore):
                sim.press(name)
                sim.press(each, part=part)
                shown.append(sim.pixels(f"got {tag}"))
            assert shown[0] == shown[1], (name, part)
            seen.append(shown[0])
    assert all(one != two for one, two in pairwise(seen))  # Each press changed the number.


def test_a_trigger_hides_only_the_text(running: Running) -> None:
    """So `read_ea9` cannot turn the trigger of a `DynamicText` into the condition of the object."""
    pair, sim = running.open(TRIGGERED), running.sim
    empty = sim.pixels(pair.pycmore)
    sim.press("A")
    # The text can come later than the numbers of the same button.
    sim.wait("The panel did not show the text", lambda: sim.pixels(pair.pycmore) != empty)
    if running.same(pair):
        # C-more 9.03 also shows the text before anything has written the bit. So turn it on, and then off.
        sim.press("one")
        assert running.same(pair)
        sim.press("one")
        sim.wait("The trigger did not hide the text", lambda: not running.same(pair))
    off = sim.pixels(pair.editor)
    sim.press("one")
    sim.wait("The trigger did not show the text", lambda: running.same(pair))
    on = sim.pixels(pair.editor)
    sim.press("one")
    assert off != on
    assert off[:8] == on[:8] and off[-8:] == on[-8:]
