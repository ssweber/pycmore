"""Take a picture of each variant of a specimen sheet in one of C-more's simulators.

`photograph` writes the sheet as screens with many objects each, starts one session and saves a PNG for each variant.
`specimen_page.py` has the command for it. `AGENTS.md` has the rules for the simulators. What a simulator shows is no
proof for a panel.
"""

from __future__ import annotations

import json
import re
import sys
import time
import warnings
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cmore_simulator as cs
import specimens
from specimens import MARGIN, PROGRAMS, TAGS, THEME, Lacks, Sheet, Variant

from pycmore import screens as sc
from pycmore.ea9._draw import text_lines
from pycmore.ea9._fonts import Font, stored_font
from pycmore.ea9._images import decode_picture
from pycmore.ea9.objects import Screen as Plain
from pycmore.tags import Tag, TagDataType
from tests import value_matrix as vm
from tests.test_ea9_images import png
from tests.test_simulator_live import import_project

TOP = 32
"""The height of the part of a screen with the buttons that set the tags and the marks that show their numbers."""
BLINKING = 8.0
"""The most seconds to wait for both pictures of the objects that blink."""
SLOW = 0.5
"""How many seconds an object of the EA3-T4CL may need to show a number that a mark shows already."""

STATE = Tag("State", TagDataType.UNSIGNED_INT_16)
"""The tag that says which button the run pressed last. Each state of the run has another number.

So the marks of this tag prove that the press arrived, and that the other tags have their numbers too.
A box cannot compare a Floating_PT_32 tag with a number, so there is no mark for such a tag.
"""
_BITS = tuple(tag.tag_name for tag in TAGS if tag.data_type is TagDataType.DISCRETE)
_BUTTON, _GAP = 28, 2

Numbers = Mapping[str, float]


@dataclass(frozen=True)
class Page:
    """A screen with some of the variants, each with the place of its object."""

    number: int
    placed: Sequence[tuple[Variant, tuple[int, int]]]
    #: The number of its first state. `pages` counts the states through the whole run. If they started at 1 on each
    #: page, a mark of the page before could hide a lost press.
    first: int = 1

    def states(self) -> list[Numbers]:
        """Return the numbers of the tags that the pictures need, each set of them one time."""
        found: list[Numbers] = []
        for variant, _ in self.placed:
            if (numbers := variant.all_numbers(finger=False)) not in found:
                found.append(numbers)
        return found

    def of(self, state: Numbers, *, finger: bool) -> list[tuple[Variant, tuple[int, int]]]:
        """Return the variants whose picture needs *state*, with a finger on the object or without one."""
        return [
            (variant, at)
            for variant, at in self.placed
            if variant.all_numbers(finger=False) == state and (variant.finger is not None) == finger
        ]

    def add_controls(self) -> None:
        """Add a button for each state to the open screen, and marks for the state and for each bit.

        Add them after the other objects. Then C-more draws a mark after the objects with the same number.
        """
        states = self.states()
        for n, state in enumerate(states):
            values = {
                tag: bool(number) if tag in _BITS else number for tag, number in state.items()
            }
            values[STATE.tag_name] = self.first + n
            sc.recipe_button(_load(n), values=values, at=(2 + 30 * n, 2, _BUTTON, 24))
        left = 2 + 30 * len(states)
        with sc.row(gap=_GAP, at=(left, 2, 478 - left, 24)):
            for tag, numbers in self._marks().items():
                cs.marks(tag, *numbers)

    def _marks(self) -> dict[str, list[float]]:
        """Return the numbers that need a mark, by the name of their tag."""
        states = self.states()
        seen = [*states, *(variant.all_numbers() for variant, _ in self.placed)]
        bits = {bit: sorted({numbers[bit] for numbers in seen}) for bit in _BITS}
        return bits | {STATE.tag_name: list(range(self.first, self.first + len(states)))}

    def has_room(self) -> bool:
        """Return whether the buttons and the marks fit beside each other."""
        marks = sum(map(len, self._marks().values()))
        needed = len(self.states()) * (_BUTTON + _GAP) + marks * (cs.MARK_SIZE + _GAP)
        return needed <= 476


def _load(n: int) -> str:
    """Return the text of the button that sets the tags to state *n* of a page."""
    return f"S{n + 1}"


def pages(sheet: Sheet, program: str) -> Iterator[Page]:
    """Yield the screens for *program*. Those that blink are together, because their screens take longer."""
    size, gap = PROGRAMS[program].panel, 2 * MARGIN
    variants = sorted(specimens.available(sheet, program), key=lambda each: each.blinks)
    number, first, placed = 2, 1, []
    x, y, high = gap, TOP, 0
    for n, variant in enumerate(variants):
        width, height = variant.size
        if x + width + gap > size.width:
            x, y, high = gap, y + high + gap, 0
        begins = n > 0 and variant.blinks != variants[n - 1].blinks
        begins = begins or not Page(number, (*placed, (variant, (x, y)))).has_room()
        if placed and (begins or y + height + gap > size.height):
            page = Page(number, tuple(placed), first)
            yield page
            first += len(page.states())
            number, placed, x, y, high = number + 1, [], gap, TOP, 0
        placed.append((variant, (x, y)))
        x, high = x + width + gap, max(high, height)
    if placed:
        yield Page(number, tuple(placed), first)


def _crop(picture: cs.Picture, variant: Variant, at: tuple[int, int]) -> bytes:
    """Return the part of *picture* with *variant* at *at*, as a PNG."""
    width, height = (side + 2 * MARGIN for side in variant.size)
    left, top = at[0] - MARGIN, at[1] - MARGIN
    rows = b"".join(b"\0" + picture.row(left, y, width) for y in range(top, top + height))
    return png(width, height, 8, 2, rows)


def _shoot(sim: cs.Simulator, page: Page, state: Numbers) -> dict[str, list[bytes]]:
    """Return the pictures of the variants of *page* in *state*. One that blinks has two."""
    picture, placed = sim.settle(), page.of(state, finger=False)
    found = {variant.key: [_crop(picture, variant, at)] for variant, at in placed}
    blinking = [(variant, at) for variant, at in placed if variant.blinks]
    end = time.monotonic() + BLINKING
    while time.monotonic() < end and any(len(found[v.key]) < 2 for v, _ in blinking):
        picture = sim.picture()
        for variant, at in blinking:
            other = _crop(picture, variant, at)
            if len(found[variant.key]) < 2 and other not in found[variant.key]:
                found[variant.key].append(other)
        time.sleep(0.1)
    return found


def _check(sim: cs.Simulator, numbers: Numbers, state: int, after: str) -> None:
    """Wait until the marks on the screen show the bits of *numbers* and the number *state* in `STATE`.

    Raise `SimulatorError` if they do not.

    A simulator can lose a press. Without this check, the pictures would show another state than the sheet says.
    """
    what = f"The tags did not get the numbers {dict(numbers)} after {after}"
    wanted = {bit: numbers[bit] for bit in _BITS} | {STATE.tag_name: state}
    sim.wait(what, lambda: all(sim.value(tag) == number for tag, number in wanted.items()))
    time.sleep(SLOW)


def _take(sim: cs.Simulator, page: Page) -> dict[str, list[bytes]]:
    """Return the pictures of all variants of *page*."""
    sim.open(page.number)
    found: dict[str, list[bytes]] = {}
    for n, state in enumerate(page.states()):
        count = page.first + n
        press = f"a press on {_load(n)} of screen {page.number}"
        sim.press(_load(n))
        _check(sim, state, count, press)
        found |= _shoot(sim, page, state)
        for variant, at in page.of(state, finger=True):
            with sim.held(variant.key):
                _check(sim, variant.all_numbers(), count, f"a press on {variant.key}")
                found[variant.key] = [_crop(sim.picture(), variant, at)]
            _check(sim, state, count, f"the release of {variant.key}")
    return found


_RUN_TAGS = (*TAGS, STATE)


def panel(sheet: Sheet, program: str) -> sc.Panel:
    """Return the panel with all screens that `photograph` opens in the simulator of *program*."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with sc.Panel(PROGRAMS[program].panel, THEME, tags=_RUN_TAGS) as hmi:
            for page in pages(sheet, program):
                with sc.Screen(page.number, f"Page {page.number}", title_bar=False):
                    for variant, at in page.placed:
                        specimens.add(sheet.function, variant, at)
                    page.add_controls()
    return hmi


def photograph(sheet: Sheet, program: str, out: Path) -> Mapping[str, Sequence[bytes]]:
    """Return the pictures of every variant that *program* has, by its key. *out* is a folder for the run."""
    if not (found := tuple(pages(sheet, program))):
        return {}
    micro = program == vm.MICRO
    path = out / ("sheet.mgp" if micro else "sheet.eap9")
    hmi = panel(sheet, program)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        write: Any = sc.write_micro if micro else sc.write_ea9
        write(path, hmi)
    screens: tuple[Any, ...] = hmi.screens
    if program == vm.CM5:
        screens = (Plain(1, "Screen 1"), *screens)

    def opened(session: Any) -> None:
        if program == vm.CM5:
            import_project(session, path)
        else:
            session.open(path)

    pictures: dict[str, list[bytes]] = {}
    with cs.simulate(opened, screens, _RUN_TAGS, out, program=vm.PROGRAMS[program]) as sim:
        for page in found:
            pictures |= _take(sim, page)
    return pictures


# ---------------------------------------------------------------- what differs between two programs

_FAR = 24
"""How far a channel of two pixels is apart if they count as different. C-more Micro rounds a channel by up to 7."""
_MANY = 20
"""How many pixels differ in two pictures that do not look the same."""
_SHIFT = 6
"""How many pixels a number is away from its place in the preview if the sheet needs a note about it.

The letters of two programs are not equally wide. That alone moved the middle of a number by up to 5 pixels.
"""
_AROUND = 24
"""How many pixels beside its place in the preview `moved_numbers` looks for a number."""
_ALIKE = 60
"""How far a channel of a pixel can be from the color of a text if the pixel is part of a letter."""
_NUMBER = re.compile(r"\s*[-$]?[\d#]\S*\s*")
"""A number without a unit. The space before a unit can be as wide as the gap between a number and its frame."""

Point = tuple[int, int]


@dataclass(frozen=True)
class _Line:
    """A line of text in a preview. *left* and *width* include the spaces at its ends."""

    text: str
    left: float
    width: float
    #: Where the letters stand, and the size of the font in pixels.
    base: float
    high: float
    color: tuple[int, ...]
    font: Font

    def edges(self) -> tuple[float, float]:
        """Return where the first character starts and where the last one ends, without the spaces."""

        def wide(text: str) -> float:
            return text_lines(text, self.font).width(text)[0]

        scale = self.width / wide(self.text)
        before = self.text[: -len(self.text.lstrip())]
        left = self.left + wide(before) * scale
        return left, left + wide(self.text.strip()) * scale


def _lines(picture: str) -> Iterator[_Line]:
    """Yield the lines of text in *picture*, which is a preview."""
    for text in ET.fromstring(picture).iter("{http://www.w3.org/2000/svg}text"):
        given = text.attrib
        if "textLength" not in given or not (line := text.text or "").strip():
            continue
        width = float(given["textLength"])
        before = {"start": 0, "middle": width / 2, "end": width}[given["text-anchor"]]
        name = given["font-family"].split("'")[1]
        bold, italic = given.get("font-weight") == "bold", given.get("font-style") == "italic"
        color = tuple(bytes.fromhex(given["fill"].removeprefix("#")))
        high, base = float(given["font-size"]), float(given["y"])
        font = stored_font(name, 100, bold, italic)
        yield _Line(line, float(given["x"]) - before, width, base, high, color, font)


def _text_pixels(function: str, variant: Variant, program: str) -> set[Point]:
    """Return the points where *program* can draw a text, from the preview and with some room around it."""
    found: set[Point] = set()
    for line in _lines(specimens.preview(function, variant, program)):
        room = 6 + 0.1 * line.width
        across = range(int(line.left - room), int(line.left + line.width + room) + 1)
        down = range(int(line.base - line.high - 4), int(line.base + line.high / 3 + 5))
        found |= set(product(across, down))
    return found


def _shift(line: _Line, data: bytes) -> float | None:
    """Return how many pixels the number *line* is farther to the right in the picture *data* than in the preview.

    Return None if the picture does not show it. The two middles count, because the letters are not equally wide.
    """
    picture = decode_picture(data)
    left, right = line.edges()
    across = range(max(0, int(left) - _AROUND), min(picture.width, int(right) + _AROUND + 1))
    down = range(max(0, int(line.base - 0.75 * line.high)), min(picture.height, int(line.base) + 1))

    def is_letter(x: int, y: int) -> bool:
        at = 3 * (y * picture.width + x)
        pixel = picture.pixels[at : at + 3]
        return all(abs(a - b) <= _ALIKE for a, b in zip(pixel, line.color, strict=True))

    # A wide gap is between the number and something else, such as the frame.
    groups: list[list[int]] = []
    for x in across:
        if any(is_letter(x, y) for y in down):
            if not groups or x - groups[-1][-1] > 0.4 * line.high:
                groups.append([])
            groups[-1].append(x)
    shifts = [(group[0] + group[-1] + 1 - left - right) / 2 for group in groups]
    return min(shifts, key=abs, default=None)


def moved_numbers(
    sheet: Sheet, program: str, pictures: Callable[[Variant, str], Sequence[bytes]]
) -> Iterator[str]:
    """Yield a sentence about each number that *program* shows in another place than the preview, or not at all.

    *pictures* is that of `unlike`. A variant with a note in `Sheet.differs` does not count, because somebody has looked
    at it already. A number with a unit does not count either.
    """
    for variant in specimens.available(sheet, program):
        shown = pictures(variant, program)
        if not shown or program in sheet.differs.get(variant.key, {}):
            continue
        for line in _lines(specimens.preview(sheet.function, variant, program)):
            if not _NUMBER.fullmatch(line.text):
                continue
            what = f"{variant.key} has no note, and the number {line.text.strip()}"
            if (shift := _shift(line, shown[0])) is None:
                yield f"{what} is not in the picture."
            elif abs(shift) >= _SHIFT:
                side = "right" if shift > 0 else "left"
                yield f"{what} is {abs(shift):.0f} pixels farther to the {side} than in the preview."


def _far_pixels(variant: Variant, one: bytes, two: bytes) -> set[Point]:
    """Return the points where two pictures of *variant* are not the same color."""
    width = variant.size[0] + 2 * MARGIN
    pairs = zip(decode_picture(one).pixels, decode_picture(two).pixels, strict=True)
    return {
        (n // 3 % width, n // 3 // width) for n, (a, b) in enumerate(pairs) if abs(a - b) > _FAR
    }


def unlike(
    sheet: Sheet, one: str, two: str, pictures: Callable[[Variant, str], Sequence[bytes]]
) -> Iterator[tuple[Variant, int]]:
    """Yield the variants that look different in the programs *one* and *two*, with the number of pixels that differ.

    *pictures* returns the pictures of a variant in a program. The pixels of the texts do not count, because each
    program draws the letters in another way. If the plain object of the same size differs too, its pixels count only
    there.
    """

    def differ(variant: Variant) -> set[Point]:
        shown = [pictures(variant, program) for program in (one, two)]
        if not all(shown):
            return set()
        texts = (_text_pixels(sheet.function, variant, program) for program in (one, two))
        return _far_pixels(variant, shown[0][0], shown[1][0]).difference(*texts)

    for variant in sheet.variants():
        try:
            far = differ(variant)
            plain = sheet.variant(variant.plain) if far and variant.plain else None
            if plain is not None and plain.size == variant.size:
                far -= differ(plain)
        except Lacks:
            continue
        if len(far) >= _MANY:
            yield variant, len(far)


# ---------------------------------------------------------------- the files


def save(sheet: Sheet, program: str, pictures: Mapping[str, Sequence[bytes]], folder: Path) -> None:
    """Save *pictures* in *folder*, and say there what each one is of. `specimens.stamp` makes that text."""
    folder.mkdir(parents=True, exist_ok=True)
    found = {}
    for key, pair in pictures.items():
        for n, data in enumerate(pair):
            (folder / f"{key}{'.second' * n}.png").write_bytes(data)
        stamp = specimens.stamp(sheet.function, sheet.variant(key), program)
        found[key] = {"stamp": stamp, "pictures": len(pair)}
    text = json.dumps(found, indent=1)
    (folder / specimens.LIST).write_text(text + "\n", encoding="utf-8", newline="\n")
