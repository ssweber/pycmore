"""Take a picture of each variant of a specimen sheet in one of C-more's simulators.

`photograph` writes the sheet as screens with many objects each, starts one session and saves a PNG for each variant.
`specimen_page.py` has the command for it. `AGENTS.md` has the rules for the simulators. What a simulator shows is no
proof for a panel.
"""

from __future__ import annotations

import json
import sys
import time
import warnings
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cmore_simulator as cs
import specimens
from specimens import BIT, MARGIN, PROGRAMS, TAGS, THEME, Sheet, Variant

from pycmore import screens as sc
from pycmore.ea9.objects import Screen as Plain
from tests import value_matrix as vm
from tests.test_ea9_images import png
from tests.test_simulator_live import import_project

TURN = "Turn on"
"""The button on each screen that changes `specimens.BIT`."""
TOP = 32
"""The height of the part of a screen with that button."""
BLINKING = 8.0
"""The most seconds to wait for both pictures of the objects that blink."""


@dataclass(frozen=True)
class Page:
    """A screen with some of the variants, each with the place of its object."""

    number: int
    placed: Sequence[tuple[Variant, tuple[int, int]]]

    def of(self, state: str) -> list[tuple[Variant, tuple[int, int]]]:
        return [(variant, at) for variant, at in self.placed if variant.state == state]


def pages(sheet: Sheet, program: str) -> Iterator[Page]:
    """Yield the screens for *program*. Those that blink are together, because their screens take longer."""
    size, gap = PROGRAMS[program].panel, 2 * MARGIN
    variants = sorted(specimens.available(sheet, program), key=lambda each: each.blinks)
    number, placed = 2, []
    x, y, high = gap, TOP, 0
    for n, variant in enumerate(variants):
        width, height = variant.size
        if x + width + gap > size.width:
            x, y, high = gap, y + high + gap, 0
        begins = n > 0 and variant.blinks != variants[n - 1].blinks
        if placed and (begins or y + height + gap > size.height):
            yield Page(number, tuple(placed))
            number, placed, x, y, high = number + 1, [], gap, TOP, 0
        placed.append((variant, (x, y)))
        x, high = x + width + gap, max(high, height)
    if placed:
        yield Page(number, tuple(placed))


def _crop(picture: cs.Picture, variant: Variant, at: tuple[int, int]) -> bytes:
    """Return the part of *picture* with *variant* at *at*, as a PNG."""
    width, height = (side + 2 * MARGIN for side in variant.size)
    left, top = at[0] - MARGIN, at[1] - MARGIN
    rows = b"".join(b"\0" + picture.row(left, y, width) for y in range(top, top + height))
    return png(width, height, 8, 2, rows)


def _shoot(sim: cs.Simulator, page: Page, state: str) -> dict[str, list[bytes]]:
    """Return the pictures of the variants of *page* in *state*. One that blinks has two."""
    picture, placed = sim.settle(), page.of(state)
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


def _take(sim: cs.Simulator, sheet: Sheet, page: Page) -> dict[str, list[bytes]]:
    """Return the pictures of all variants of *page*."""
    sim.open(page.number)
    found = _shoot(sim, page, "off")
    for variant, at in page.of("pressed"):
        with sim.held(variant.key):
            time.sleep(0.5)  # An EA3-T4CL needs some time to show the press.
            found[variant.key] = [_crop(sim.picture(), variant, at)]
    if page.of("on"):
        sim.press(TURN)
        found |= _shoot(sim, page, "on")
        sim.press(TURN)
    return found


def photograph(sheet: Sheet, program: str, out: Path) -> Mapping[str, Sequence[bytes]]:
    """Return the pictures of every variant that *program* has, by its key. *out* is a folder for the run."""
    found = tuple(pages(sheet, program))
    micro = program == vm.MICRO
    path = out / ("sheet.mgp" if micro else "sheet.eap9")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with sc.Panel(PROGRAMS[program].panel, THEME, tags=TAGS) as hmi:
            for page in found:
                with sc.Screen(page.number, f"Page {page.number}", title_bar=False):
                    sc.button(TURN, on="Turn off", tag=BIT, action="toggle", at=(2, 2, 90, 24))
                    for variant, at in page.placed:
                        specimens.add(sheet.function, variant, at)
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
    with cs.simulate(opened, screens, TAGS, out, program=vm.PROGRAMS[program]) as sim:
        for page in found:
            pictures |= _take(sim, sheet, page)
    return pictures


# ---------------------------------------------------------------- the files

LIST = "pictures.json"


def save(sheet: Sheet, program: str, pictures: Mapping[str, Sequence[bytes]], folder: Path) -> None:
    """Save *pictures* in *folder*, and say there which call each one is of."""
    folder.mkdir(parents=True, exist_ok=True)
    calls = {}
    for key, pair in pictures.items():
        for n, data in enumerate(pair):
            (folder / f"{key}{'.second' * n}.png").write_bytes(data)
        calls[key] = {"call": sheet.variant(key).call(sheet.function), "pictures": len(pair)}
    text = json.dumps(calls, indent=1)
    (folder / LIST).write_text(text + "\n", encoding="utf-8", newline="\n")
