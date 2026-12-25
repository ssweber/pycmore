"""Live tests of `text_lookup` and `recipe_button` in the simulator of C-more Micro 4.51.

They run `build_words` of `tests/simulator_micro_project.py` as `tests/test_simulator_micro_live.py` runs its project: in
the simulator of an EA3-T4CL, and after `move_screens` in that of C-more 9.03 for a CM5-T4W. `write_ea9` writes no
messages, so only the first one shows them.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more 9.03 and C-more Micro 4.51. No panel has shown
these results.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL  # noqa: E402

from pycmore.ea9.kinds.shapes import Rectangle  # noqa: E402
from pycmore.ea9.objects import StyledObject  # noqa: E402
from pycmore.screens import PANEL_EA3_4IN, PANEL_EA3_6IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import (  # noqa: E402
    COPIED,
    COPIES,
    FIXED,
    MESSAGES,
    RECIPES,
    STATES,
    TYPED,
    VALUES_OF_A_RECIPE,
    WHOLE,
)
from tests.test_simulator_micro_live import MICRO, MOVED, _ink, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore


# This test comes first, because each of its runs has its own C-more.
@pytest.mark.parametrize(
    ("program", "size"),
    [(T4CL, PANEL_EA3_4IN), (T6CL, PANEL_EA3_6IN)],
    ids=["EA3-T4CL", "EA3-T6CL"],
)
def test_every_object_is_where_the_preview_draws_it(
    tmp_path: Path, program: cs.Program, size: Any
) -> None:
    hmi = project.build_words(size)
    path = project.write(tmp_path, size, project.build_words)
    tags = hmi.tags.values()
    with cs.simulate(
        lambda s: s.open(path), hmi.screens, tags, tmp_path, program=program
    ) as running:
        for screen in hmi.screens:
            running.open(screen.number)
            picture = running.picture(f"screen{screen.number}")
            page = picture.at(2, size.height - 2)
            for obj in screen.objects:
                assert isinstance(obj, StyledObject)
                if type(obj).__name__ not in ("LookupText", "Recipe"):
                    continue
                rect = obj.rect
                x, y = rect.x + rect.width // 2, rect.y + rect.height // 2
                outside = [(rect.x - 1, y), (rect.right, y), (x, rect.y - 1), (x, rect.bottom)]
                inside = [(rect.x, y), (rect.right - 1, y), (x, rect.y), (x, rect.bottom - 1)]
                for out, own in zip(outside, inside, strict=True):
                    assert picture.at(*own) != page, (obj.name, own)
                    if 0 <= out[0] < size.width and 0 <= out[1] < size.height:
                        assert picture.at(*out) == page, (obj.name, out)


def test_a_press_writes_a_text_to_its_tag(tmp_path: Path) -> None:
    hmi = project.build_texts()
    path = project.write_texts(tmp_path)
    first, second = (Rectangle(name, rect) for name, rect in project.PLACES.items())
    long, other, short = project.WRITTEN
    with cs.simulate(
        lambda s: s.open(path), hmi.screens, hmi.tags.values(), tmp_path, program=T4CL
    ) as running:
        running.open(project.TEXTS)

        def shows(entry: StyledObject, words: str) -> bool:
            picture = running.settle()
            return _ink(picture, entry) == _ink(picture, _object(running, project.TEXTS, words))

        running.press("Long")
        assert shows(first, long) and shows(second, other)
        # Nothing of the longer text is left.
        running.press("Short")
        assert shows(first, short) and shows(second, other)

        # A button writes the text that the other tag has at the press, and nothing of the longer one is left.
        running.press("Long")
        running.press("Copy")
        assert shows(first, long) and shows(second, long)
        running.press("Short")
        assert shows(first, short) and shows(second, long)
        running.press("Copy")
        assert shows(first, short) and shows(second, short)


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(request.param, out, project.build_words) as running:
        yield running


def _messages(sim: cs.Simulator, screen: str, name: str) -> set[int]:
    """Return the numbers of the messages that the object *name* shows, by the colors of their texts."""
    colors = {sim.color(message.text_color): message.number for message in MESSAGES}
    assert len(colors) == len(MESSAGES)
    rect, picture = _object(sim, screen, name).rect, sim.settle()
    seen = {
        picture.at(x, y)
        for y in range(rect.y + 24, rect.bottom - 6)
        for x in range(rect.x + 6, rect.right - 6)
    }
    return {colors[color] for color in seen & colors.keys()}


def test_the_number_in_the_tag_chooses_the_message(sim: cs.Simulator) -> None:
    if sim.program is not T4CL:
        pytest.skip("write_ea9 writes no messages.")
    sim.open(STATES)
    # The lower 8 bits of 257 are 1, and those of 258 are 2.
    for number in (1, 3, 2, 0, 255, 256, 1, 257, 258, 1, 0):
        assert sim.type("State", str(number))
        wanted = {number} & {message.number for message in MESSAGES}
        assert _messages(sim, STATES, "MD_State") == wanted, number


def test_each_type_of_whole_number_chooses_the_message(sim: cs.Simulator) -> None:
    if sim.program is not T4CL:
        pytest.skip("write_ea9 writes no messages.")
    sim.open(WHOLE)

    def shown() -> dict[str, set[int]]:
        return {
            tag.tag_name: _messages(sim, WHOLE, f"MD_{tag.tag_name}") for tag in project.WHOLE_TAGS
        }

    assert not any(shown().values())
    sim.press("16")
    assert shown() == {tag.tag_name: {16} for tag in project.WHOLE_TAGS}
    sim.press("65552")
    assert shown() == {
        tag.tag_name: set() if "32" in tag.tag_name else {16} for tag in project.WHOLE_TAGS
    }


def test_a_press_writes_each_value_to_its_own_tag(sim: cs.Simulator) -> None:
    sim.open(RECIPES)

    def values() -> dict[str, float | None]:
        return {name: sim.value(name) for name in VALUES_OF_A_RECIPE}

    def shows_the_ratio() -> bool:
        """Return whether the display of the Floating_PT_32 tag shows 1.25, as the text beside it does."""
        picture = sim.settle()
        same, own = (_ink(picture, _object(sim, RECIPES, name)) for name in ("Same", "ND_Ratio"))
        # C-more 9.03 draws a digit at a fraction of a pixel.
        return len(same ^ own) <= (0 if sim.program is T4CL else len(same) / 3)

    loaded = {name: int(value) for name, (_, value) in VALUES_OF_A_RECIPE.items()}
    zeros = dict.fromkeys(loaded, 0)
    assert values() == zeros
    for _ in range(2):
        sim.press("Load")
        assert values() == loaded
        assert shows_the_ratio()
        sim.press("Clear")
        assert values() == zeros
        assert not shows_the_ratio()
    # A button changes no other tag.
    sim.press("Some")
    assert values() == zeros | {"High": 65535}


def test_a_press_copies_the_value_that_the_other_tag_has_then(sim: cs.Simulator) -> None:
    sim.open(COPIES)

    def values() -> dict[str, float | None]:
        return {name: sim.value(name) for name in COPIED}

    def same_float() -> bool:
        """Return whether the displays of the two Floating_PT_32 tags show the same number."""
        picture = sim.settle()
        both = (_ink(picture, _object(sim, COPIES, name)) for name in ("ND_Real_from", "ND_Real"))
        return next(both) == next(both)

    zeros = dict.fromkeys(COPIED, 0)
    sets = [{name: int(found[n]) for name, found in COPIED.items()} for n in (2, 3)]
    copied = zeros
    for number, there in enumerate(sets, 1):
        sim.press(f"Set {number}")  # It changes only the tags that the button copies.
        assert values() == copied
        assert not same_float()
        sim.press("Copy")
        copied = there
        assert values() == copied
        assert same_float()
    # The operator changes the recipe.
    assert sim.type("Cola", str(TYPED))
    assert values() == copied
    sim.press("Copy")
    assert values() == copied | {"To S16": TYPED}
    # One button writes a fixed value and copies two others.
    sim.press("Set 1")
    sim.press("Both")
    assert values() == copied | {"To S16": FIXED, "To U32": 2**32 - 1, "To bit": 1}
