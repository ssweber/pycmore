"""Live tests of `text_entry` and `text_display` in the simulator of an EA3-T4CL, from C-more Micro 4.51.

They run `build_texts` of `tests/simulator_micro_project.py`. `tests/test_simulator_live.py` does the same presses in the
simulator of C-more 9.03. The simulator of an EA3-T6CL shows only where the objects are.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51. No panel has shown these results.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Generator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL, Color  # noqa: E402

from pycmore.screens import PANEL_EA3_6IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import (  # noqa: E402
    FRAMES,
    SAME_TEXTS,
    TEXTS,
    TWELVE,
    TYPED_TEXTS,
    WRITTEN,
)
from tests.test_simulator_micro_live import MICRO, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore


# This test comes first, because it has its own C-more.
def test_the_entries_of_an_ea3_t6cl_are_where_the_preview_draws_them(tmp_path: Path) -> None:
    hmi = project.build_texts(PANEL_EA3_6IN)
    path = project.write(tmp_path, PANEL_EA3_6IN, project.build_texts)
    tags = hmi.tags.values()
    with cs.simulate(lambda s: s.open(path), hmi.screens, tags, tmp_path, program=T6CL) as running:
        picture = running.picture()
        page = picture.at(1, 1)
        for obj in hmi.screens[0].objects:
            rect = obj.rect
            x, y = rect.x + rect.width // 2, rect.y + rect.height // 2
            assert picture.at(rect.x, y) != page != picture.at(x, rect.bottom - 1)
            assert picture.at(rect.x - 1, y) == page == picture.at(x, rect.bottom)


@pytest.fixture(scope="module")
def sim(tmp_path_factory: pytest.TempPathFactory) -> Generator[cs.Simulator]:
    with simulator(MICRO, tmp_path_factory.mktemp("simulator"), project.build_texts) as running:
        yield running


def _letters(sim: cs.Simulator, screen: str, name: str) -> set[cs.Point]:
    """Return the points of the letters in the object *name*, counted from the left and the top of the text."""
    rect, picture = _object(sim, screen, name).rect, sim.settle()
    found = [
        (x, y)
        for y in range(rect.y, rect.bottom)
        for x in range(rect.x, rect.right)
        # C-more Micro smooths the edges of a `text`, but not those of a text from a tag.
        if (point := picture.at(x, y))[0] > 200 and point[1] < 60
    ]
    left, top = (min((point[n] for point in found), default=0) for n in (0, 1))
    return {(x - left, y - top) for x, y in found}


@pytest.fixture(scope="module")
def reads(sim: cs.Simulator) -> Callable[[str, str], str | None]:
    """Return a function that returns the text that an object of a screen shows, or None for an unknown text."""
    sim.open(SAME_TEXTS)
    texts = {text: _letters(sim, SAME_TEXTS, text) for text in (*WRITTEN, *TYPED_TEXTS, "ba1 ")}
    assert all(texts.values())

    def read(screen: str, name: str) -> str | None:
        found = _letters(sim, screen, name)
        if not found:
            return ""
        close = [text for text, same in texts.items() if len(found ^ same) < len(same) / 10]
        return close[0] if len(close) == 1 else None

    return read


Reads = Callable[[str, str], str | None]


def _type(sim: cs.Simulator, entry: str, *keys: str) -> None:
    sim.press(entry)
    for key in ("CLR", *keys):
        sim.tap(T4CL.points[f"letters {key}"])


def test_a_press_writes_a_text_to_its_tag(sim: cs.Simulator, reads: Reads) -> None:
    sim.open(TEXTS)
    long, other, short = WRITTEN

    def shown() -> list[str | None]:
        return [reads(TEXTS, name) for name in ("TE_First", "TD_First", "TE_Second")]

    assert shown() == ["", "", ""]
    sim.press("Long")
    assert shown() == [long, long, other]
    # Nothing of the longer text is left.
    sim.press("Short")
    assert shown() == [short, short, other]
    # A button writes the text that the other tag has at the press, and nothing of the longer one is left.
    sim.press("Long")
    sim.press("Copy")
    assert shown() == [long, long, long]
    sim.press("Short")
    assert shown() == [short, short, long]
    sim.press("Copy")
    assert shown() == [short, short, short]


def test_the_tag_gets_what_the_operator_types(sim: cs.Simulator, reads: Reads) -> None:
    sim.open(TEXTS)
    _type(sim, "TE_First", "CAP", *"AB 1", "ENT")
    assert reads(TEXTS, "TE_First") == reads(TEXTS, "TD_First") == "ab 1"
    # ESC changes nothing.
    _type(sim, "TE_First", "Z", "ESC")
    assert reads(TEXTS, "TE_First") == "ab 1"
    _type(sim, "TE_First", "ENT")
    assert reads(TEXTS, "TD_First") == ""


def test_an_entry_takes_no_more_characters_than_its_tag_holds(
    sim: cs.Simulator, reads: Reads
) -> None:
    sim.open(TEXTS)
    _type(sim, "TE_Eight", *"ABC1234567", "ENT")
    assert reads(TEXTS, "TE_Eight") == "ABC12345"


def test_byte_swap_swaps_each_pair_of_characters(sim: cs.Simulator, reads: Reads) -> None:
    sim.open(TEXTS)
    _type(sim, "TE_Swapped", "CAP", *"AB 1", "ENT")
    assert reads(TEXTS, "TE_Swapped") == "ab 1"
    assert reads(TEXTS, "TD_Swapped") == "ba1 "


def test_the_lowest_object_shows_its_text_in_each_frame(sim: cs.Simulator, reads: Reads) -> None:
    sim.open(FRAMES)
    sim.press("AB")
    for frame in ("none", "default", "simple", "raised", "double"):
        assert reads(FRAMES, frame) == "AB", frame


def test_each_character_of_the_longest_text_shows(sim: cs.Simulator) -> None:
    sim.open(FRAMES)
    for button, (words, lines) in zip(("Word", "Words"), TWELVE.items(), strict=True):
        sim.press(button)
        for name, wanted in (("line", words), ("lines", lines)):
            shown, same = (_letters(sim, FRAMES, each) for each in (name, wanted))
            assert same and len(shown ^ same) < len(same) / 10, (name, wanted)


def test_visible_hides_the_whole_display(sim: cs.Simulator) -> None:
    sim.open(FRAMES)
    sim.press("AB")
    rect = _object(sim, FRAMES, "seen").rect

    def colors() -> set[Color]:
        picture = sim.settle()
        return {
            picture.at(x, y) for y in range(rect.y, rect.bottom) for x in range(rect.x, rect.right)
        }

    assert len(colors()) == 1
    sim.press("Seen")
    assert len(colors()) > 1
    sim.press("Seen")
    assert len(colors()) == 1
