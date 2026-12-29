"""Test the rectangles that `pycmore.ea9._layout` calculates, and the `with` blocks of `pycmore.ea9._blocks`."""

from __future__ import annotations

import contextlib
import inspect
import itertools
import random
import re
import threading
import warnings
from collections import Counter
from dataclasses import dataclass
from functools import partial

import pytest

from pycmore.ea9 import _blocks, _layout
from pycmore.ea9._blocks import LayoutError, LayoutWarning, column, grid, place, row, spacer
from pycmore.ea9._blocks import PanelBlock as panel
from pycmore.ea9._layout import Box, Leaf, Options, Spacer, arrange
from pycmore.ea9._panels import PANEL_7IN, PanelSize
from pycmore.ea9._rect import Rect
from pycmore.ea9._warned import near

from .ea9_reports import report, report_each

HERE = __file__


@dataclass(frozen=True)
class ScreenLayout:
    """The objects that the `make` functions of one `screen` block returned.

    The objects are in the order of `drawing_order`.
    """

    number: int
    title: str
    objects: tuple[object, ...]


def _layout_screen(number, title, placed, size, problems) -> ScreenLayout | None:
    if problems:
        return None
    ordered = _layout.drawing_order(placed)
    objects = tuple(p.node.make(p.rect) for p in ordered if isinstance(p.node, Leaf))
    return ScreenLayout(number, title, objects)


screen = partial(_blocks.screen, finish=_layout_screen)


@dataclass(frozen=True)
class Thing:
    kind: str
    text: str | None
    rect: Rect


def _thing(kind, text, tag, size, pressable, layout):
    def make(rect):
        return Thing(kind, text, rect)

    source = _blocks.call_source(2, kind)
    place(Leaf(make, kind, size, pressable, text, tag, Options(**layout), source))


def button(text=None, *, tag=None, **layout):
    _thing("button", text, tag, (160, 80), True, layout)


def lamp(text=None, *, tag=None, **layout):
    _thing("lamp", text, tag, (160, 80), False, layout)


def entry(text=None, *, tag=None, **layout):
    _thing("numeric_entry", text, tag, (160, 80), True, layout)


def label(text, *, high=32, **layout):
    # A text has a height from its font and no standard width.
    _thing("text", text, None, (None, high), False, layout)


def line() -> str:
    """Return ``file:line`` of the caller."""
    frame = inspect.currentframe()
    assert frame is not None and frame.f_back is not None
    return f"{HERE}:{frame.f_back.f_lineno}"


def number_of(where: str) -> int:
    """Return the line number of a result of `line`."""
    return int(where.rsplit(":", 1)[1])


def rects(objects) -> list[tuple[int, int, int, int]]:
    return [(o.rect.x, o.rect.y, o.rect.width, o.rect.height) for o in objects]


def layout_of(build, size=PANEL_7IN, **options):
    """Return the rectangles of one screen that *build* fills."""
    with panel(size) as hmi:
        with screen(1, "Test", **options):
            build()
    return rects(hmi.screens[0].objects)


def problems_of(build, size=PANEL_7IN, **options) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught:
        layout_of(build, size, **options)
    # The tests of the messages do not repeat the lines of the test helpers.
    return tuple(re.sub(r" \(called from [^)]*\)", "", p) for p in caught.value.problems)


def warned_of(
    build, size=PANEL_7IN, **options
) -> tuple[list[tuple[int, int, int, int]], list[str]]:
    """Return the rectangles of a screen that is built with warnings, and the warnings."""
    found = []
    errors, texts = report(lambda: found.extend(layout_of(build, size, **options)))
    assert errors == ()
    return found, [re.sub(r" \(called from [^)]*\)", "", text) for text in texts]


def warnings_of(build, size=PANEL_7IN, **options) -> list[str]:
    return warned_of(build, size, **options)[1]


# The two screens of the design.


def test_screen_a():
    with panel(PANEL_7IN) as hmi:
        with screen(1, "Pump 1"):
            label("Pump 1", high=48)
            with row():
                button("Run", grow=1)
                with column():
                    lamp("Running", grow=1)
                    entry("Speed", grow=1)

    (result,) = hmi.screens
    assert (result.number, result.title) == (1, "Pump 1")
    assert rects(result.objects) == [
        (16, 16, 768, 48),
        (16, 80, 376, 384),
        (408, 80, 376, 184),
        (408, 280, 376, 184),
    ]


def pump_tile(n):
    with column(gap=8):
        label(f"Pump {n}")
        with row(gap=8):
            button("Run", grow=1)
            lamp("Running", grow=1)


def nav_bar():
    with row(gap=8, height=64):
        for number in range(7):
            button(f"Screen {number}", grow=1)


def test_screen_b():
    def build():
        with grid(columns=3):
            for n in range(1, 7):
                pump_tile(n)
        nav_bar()

    found = layout_of(build)

    top = [
        [(16, 16, 246, 32), (16, 56, 119, 136), (143, 56, 119, 136)],
        [(278, 16, 245, 32), (278, 56, 119, 136), (405, 56, 118, 136)],
        [(539, 16, 245, 32), (539, 56, 119, 136), (666, 56, 118, 136)],
    ]
    bottom = [[(x, y + 192, w, h) for x, y, w, h in tile] for tile in top]
    nav = [(x, 400, 103, 64) for x in (16, 127, 238, 349, 460, 571)] + [(682, 400, 102, 64)]
    assert found == [rect for tile in top + bottom for rect in tile] + nav


# Sizes and positions.


def test_an_object_has_its_standard_size_until_it_grows():
    def build():
        button()
        with row():
            button()
            button(width=100, height=90)

    assert layout_of(build) == [(16, 16, 160, 80), (16, 117, 160, 80), (192, 112, 100, 90)]


def test_grow_divides_and_fills():
    def build():
        with row(gap=0, height=100):
            lamp(grow=1)
            lamp(grow=2)
            lamp(width=60, grow=0)
        with row(height=120):
            button(grow=1, height=70)
        lamp(grow=1, width=200)

    assert layout_of(build) == [
        (16, 16, 236, 100),
        (252, 16, 472, 100),
        (724, 26, 60, 80),
        (16, 157, 768, 70),
        (16, 268, 200, 196),
    ]


def test_alignment_moves_an_object_across_and_inside_a_cell():
    def build():
        button(horizontal="center")
        button(horizontal="right")
        with row(height=100):
            button(vertical="bottom")
            button(vertical="top")
        with grid(2):
            button(horizontal="right", vertical="bottom")
            button(vertical="top")

    assert layout_of(build) == [
        (320, 16, 160, 80),
        (624, 112, 160, 80),
        (16, 228, 160, 80),
        (192, 208, 160, 80),
        (232, 384, 160, 80),
        (408, 324, 160, 80),
    ]


def test_an_item_is_halfway_between_the_top_and_the_bottom_of_its_row_or_cell():
    def items():
        label("Pump", width=100, high=31)
        with column():
            lamp()
        with column(height=40):
            lamp(height=20)
        button()

    def build():
        with row():
            items()
        with grid(4, rows=["100px"], height=100):
            items()

    # The row is 80 high. Of an odd number of pixels, one more is below the item.
    assert layout_of(build) == [
        (16, 40, 100, 31),
        (132, 16, 160, 80),
        (308, 36, 160, 20),
        (484, 16, 160, 80),
        (16, 146, 100, 31),
        (212, 112, 160, 80),
        (408, 142, 160, 20),
        (604, 122, 160, 80),
    ]


def test_a_spacer_fills_or_has_a_size():
    def build():
        with row():
            spacer()
            button()
        spacer(height=20)
        with row():
            button()
            spacer(width=40)
            button(grow=1)

    # The first row is as high as its button. The second grows with its last button.
    assert layout_of(build) == [(624, 16, 160, 80), (16, 266, 160, 80), (248, 148, 536, 316)]


def test_padding_and_gap_of_the_panel_screen_and_container():
    with panel(PANEL_7IN, gap=4, padding=10) as hmi:
        with screen(1):
            lamp()
            lamp()
        with screen(2, padding=(30, 20), gap=40):
            with column(padding=5):
                lamp()
                lamp()

    assert rects(hmi.screens[0].objects) == [(10, 10, 160, 80), (10, 94, 160, 80)]
    # The column has the gap of the panel, not the gap of its screen.
    assert rects(hmi.screens[1].objects) == [(35, 25, 160, 80), (35, 109, 160, 80)]


def test_grid_tracks_and_pair_of_gaps():
    def build():
        with grid(columns=["120px", 1, 2], rows=["40px", 1], gap=(10, 20)):
            for _ in range(5):
                lamp(grow=1)

    assert layout_of(build) == [
        (16, 16, 120, 40),
        (146, 16, 210, 40),
        (366, 16, 418, 40),
        (16, 76, 120, 388),
        (146, 76, 210, 388),
    ]


def test_at_counts_from_the_corner_of_the_container_and_takes_no_space():
    def build():
        lamp()
        with row(height=100):
            lamp(at=(200, 10, 40, 30))
            lamp()
        with column(at=(500, 300, 200, 100)):
            lamp(grow=1)
        lamp()

    assert layout_of(build) == [
        (16, 16, 160, 80),
        (216, 122, 40, 30),
        (16, 122, 160, 80),
        (500, 300, 200, 100),
        (16, 228, 160, 80),
    ]


def test_on_top_allows_an_overlap():
    def build():
        label("Title", high=48)
        lamp("Picture", at=(16, 16, 100, 100), on_top=True)
        lamp(at=(20, 20, 30, 30))

    # The last lamp overlaps the lamp that has on_top, and the text.
    (problem,) = warnings_of(build)
    assert "overlaps text" in problem

    def allowed():
        lamp("Picture", at=(16, 16, 100, 100))
        lamp(at=(20, 20, 30, 30), on_top=True)
        with column(at=(16, 16, 100, 100), on_top=True):
            lamp(grow=1)

    assert len(layout_of(allowed)) == 3


def test_on_top_of_a_container_does_not_allow_an_overlap_inside_it():
    def build():
        with column(at=(0, 0, 400, 300), on_top=True):
            lamp("One", at=(0, 0, 100, 100))
            lamp("Two", at=(50, 50, 100, 100))

    (problem,) = warnings_of(build)
    assert 'lamp "Two"' in problem and 'overlaps lamp "One"' in problem


def test_objects_on_top_come_last_in_the_order_of_their_calls():
    with panel(PANEL_7IN) as hmi:
        with screen(1):
            lamp("first on top", on_top=True)
            lamp("A")
            with row(at=(400, 0, 400, 200), on_top=True):
                lamp("in the row")
                with column():
                    lamp("in the column")
            with row():
                lamp("B")
                lamp("last on top", on_top=True)
            lamp("C")

    assert [o.text for o in hmi.screens[0].objects if isinstance(o, Thing)] == [
        "A",
        "B",
        "C",
        "first on top",
        "in the row",
        "in the column",
        "last on top",
    ]


# Calls without `with`, and calls used twice.


def test_a_call_without_with_is_a_problem_of_its_screen():
    where: list[str] = []

    def build():
        where.append(line())
        row()
        with column():
            where.append(line())
            grid(2)
            lamp(width=0)
        where.append(line())
        column()
        where.append(line())
        screen(2)
        where.append(line())
        panel(PANEL_7IN)

    problems = problems_of(build)

    lines = [number_of(text) + 1 for text in where]
    assert problems[:5] == tuple(
        f'Screen 1 "Test": {name}() at {HERE}:{number} was never opened. Write "with {name}():".'
        for name, number in zip(["row", "grid", "column", "screen", "panel"], lines, strict=True)
    )
    # The same error also lists the problem of the layout.
    assert len(problems) == 6


def test_a_call_without_with_is_a_problem_of_its_panel():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN) as hmi:
            screen(1)
            panel(PANEL_7IN)
            with screen(2):
                lamp()

    first, second = caught.value.problems
    assert first.startswith(f"screen() at {HERE}:")
    assert first.endswith('was never opened. Write "with screen():".')
    assert second.startswith(f"panel() at {HERE}:")
    assert len(hmi.screens) == 1


@pytest.mark.parametrize("make", [row, column, lambda: grid(2)])
def test_a_container_outside_a_screen_raises_at_the_call(make):
    with panel(PANEL_7IN):
        with pytest.raises(LayoutError, match="must be called inside a screen"):
            make()


@pytest.mark.parametrize("make", [row, column, lambda: grid(2)])
def test_a_container_cannot_be_used_twice(make):
    with panel(PANEL_7IN) as hmi:
        with screen(1):
            block = make()
            with block:
                lamp()
                stack = _blocks._STACK.get()
                with pytest.raises(LayoutError, match="already used in a with statement"):
                    with block:
                        lamp()
                assert _blocks._STACK.get() == stack
                lamp()
            with pytest.raises(LayoutError, match="already used in a with statement"):
                with block:
                    lamp()
            assert len(_blocks._STACK.get()) == 2
            lamp()

    # Each object is there once, and the refused blocks added none.
    assert len(hmi.screens[0].objects) == 3


def test_a_screen_and_a_panel_cannot_be_used_twice():
    hmi_block = panel(PANEL_7IN)
    with hmi_block as hmi:
        screen_block = screen(1)
        with screen_block:
            with pytest.raises(LayoutError, match="screen\\(\\) at .* was already used"):
                with screen_block:
                    pass
            lamp()
        with pytest.raises(LayoutError, match="screen\\(\\) at .* was already used"):
            with screen_block:
                pass
        with pytest.raises(LayoutError, match="panel\\(\\) at .* was already used"):
            with hmi_block:
                pass
    with pytest.raises(LayoutError, match="panel\\(\\) at .* was already used"):
        with hmi_block:
            pass

    assert len(hmi.screens) == 1
    assert len(hmi.screens[0].objects) == 1
    assert _blocks._STACK.get() == ()


def test_an_exception_comes_before_the_problem_of_a_call_without_with():
    # The caller sees its own exception, not the problem of the call without `with`.
    with pytest.raises(KeyError):
        with panel(PANEL_7IN):
            screen(1)
            raise KeyError


# The order of objects with `on_top`.


def test_an_object_on_top_inside_a_container_on_top_covers_its_neighbor():
    def build():
        with column(at=(100, 100, 300, 200), on_top=True):
            lamp("Fault", at=(0, 0, 100, 50), on_top=True)
            lamp("Picture", grow=1)

    with panel(PANEL_7IN) as hmi:
        with screen(1):
            build()

    assert [o.text for o in hmi.screens[0].objects if isinstance(o, Thing)] == ["Picture", "Fault"]


def test_an_object_on_top_inside_a_plain_container_covers_a_later_object():
    with panel(PANEL_7IN) as hmi:
        with screen(1):
            with row(at=(0, 0, 200, 100)):
                lamp("Fault", on_top=True)
            lamp("Picture", at=(0, 0, 200, 100))

    assert [o.text for o in hmi.screens[0].objects if isinstance(o, Thing)] == ["Picture", "Fault"]


def test_a_later_container_on_top_covers_all_of_an_earlier_one():
    with panel(PANEL_7IN) as hmi:
        with screen(1):
            with column(at=(0, 0, 300, 300), on_top=True):
                lamp("popup 1 lamp", at=(0, 0, 100, 50), on_top=True)
                lamp("popup 1 back", grow=1)
            with column(at=(0, 0, 300, 300), on_top=True):
                lamp("popup 2 back", grow=1)

    assert [o.text for o in hmi.screens[0].objects if isinstance(o, Thing)] == [
        "popup 1 back",
        "popup 1 lamp",
        "popup 2 back",
    ]


# Blocks that lose objects.


def tiles():
    with row():
        for n in range(3):
            button(f"B{n}")
            yield n


def zipped():
    for _, _name in zip(tiles(), ["a", "b"], strict=False):
        pass
    lamp("after")


def broken_off():
    for n in tiles():
        if n == 1:
            break
    lamp("after")


def left_open():
    kept = tiles()
    next(kept)
    lamp("after")
    return kept


def entered_by_hand():
    row().__enter__()
    lamp("lost")


@pytest.mark.parametrize(
    ("build", "fault"),
    [
        (zipped, "was in a generator that was closed before the block ended"),
        (broken_off, "was in a generator that was closed before the block ended"),
        (left_open, "was still open when the screen closed"),
        (entered_by_hand, "was still open when the screen closed"),
    ],
)
def test_a_screen_reports_a_block_that_did_not_end(build, fault):
    kept = []
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN) as hmi:
            with screen(1):
                kept.append(build())

    (problem,) = caught.value.problems
    assert problem.startswith(f"Screen 1: row() at {HERE}:")
    assert problem.endswith(
        f"{fault}. Open each block with a with statement, and run a generator that has a with block to its end."
    )
    assert hmi.screens == ()
    assert _blocks._STACK.get() == ()


def pages():
    for number in (1, 2):
        with screen(number):
            lamp()
            yield number


def test_a_panel_reports_a_screen_that_is_still_open():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN) as hmi:
            kept = pages()
            for _ in zip(["A", "B"], kept, strict=False):
                pass

    (problem,) = caught.value.problems
    assert problem.startswith(f"screen() at {HERE}:")
    assert "was still open when the panel closed" in problem
    assert [s.number for s in hmi.screens] == [1]
    kept.close()


def test_a_panel_reports_a_screen_of_a_generator_that_was_closed():
    with pytest.raises(LayoutError, match="screen\\(\\) at .* was in a generator that was closed"):
        with panel(PANEL_7IN):
            for _ in pages():
                break


def test_a_generator_that_starts_in_one_screen_and_ends_in_the_next():
    kept = tiles()
    with pytest.raises(LayoutError, match="row\\(\\) at .* was still open"):
        with panel(PANEL_7IN) as hmi:
            with screen(1):
                next(kept)
            with screen(2):
                lamp("two")
                list(kept)

    # The buttons after the first one land on the screen that was open.
    (second,) = hmi.screens
    assert [o.text for o in second.objects if isinstance(o, Thing)] == ["two", "B1", "B2"]


def test_a_block_that_ends_before_a_block_inside_it():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(1):
                kept = tiles()
                next(kept)
                with column():
                    # The row of the generator ends while this column is open.
                    list(kept)
                    lamp("lost with the row")

    (problem,) = caught.value.problems
    assert "row() at" in problem
    assert "ended while a block that was opened after it was still open" in problem


def test_a_generator_that_runs_to_its_end_and_a_helper_with_a_block():
    @contextlib.contextmanager
    def card():
        with column(gap=0):
            lamp("head")
            yield

    # Wide enough for six objects in one row.
    with panel(PanelSize(1600, 480)) as hmi:
        with screen(1):
            for n in tiles():
                lamp(f"L{n}")
            with card():
                lamp("body")
            with contextlib.suppress(KeyError), card():
                raise KeyError

    texts = [o.text for o in hmi.screens[0].objects if isinstance(o, Thing)]
    assert texts == ["B0", "L0", "B1", "L1", "B2", "L2", "head", "body"]


def test_nothing_is_reported_inside_a_block_that_the_exception_of_the_caller_ends():
    with panel(PANEL_7IN) as hmi:
        with screen(1):
            with contextlib.suppress(KeyError), row():
                column()
                with column():
                    pass
                for n in tiles():
                    if n == 1:
                        raise KeyError
            lamp("after")

    assert [o.text for o in hmi.screens[0].objects if isinstance(o, Thing)] == ["after"]


def test_a_block_that_is_left_open_in_a_block_with_an_exception_is_reported():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(1):
                kept = tiles()
                with contextlib.suppress(KeyError), row():
                    next(kept)
                    raise KeyError
                lamp("goes into the row of the generator")

    assert any("was still open" in problem for problem in caught.value.problems)


# Other code around the blocks.


def test_an_exception_of_make_reaches_the_caller():
    def fail(rect):
        raise KeyError("make")

    with pytest.raises(KeyError, match="make"):
        with panel(PANEL_7IN) as hmi:
            with screen(1):
                place(Leaf(fail, "lamp", (10, 10), pressable=False))

    assert hmi.screens == ()
    assert _blocks._STACK.get() == ()


def test_threads_have_blocks_of_their_own():
    together = threading.Barrier(2, timeout=10)
    results: dict[str, list] = {}

    def build(name):
        with panel(PANEL_7IN) as hmi:
            with screen(1):
                with row():
                    together.wait()
                    lamp(name)
                    together.wait()
        results[name] = [o.text for o in hmi.screens[0].objects if isinstance(o, Thing)]

    threads = [threading.Thread(target=build, args=(name,)) for name in ("one", "two")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert results == {"one": ["one"], "two": ["two"]}


# Details of the messages.


def test_an_error_from_a_helper_names_the_line_in_the_screen():
    where: list[str] = []

    def tile():
        where.append(line())
        lamp(width=0)

    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(1):
                where.append(line())
                tile()
                lamp(width=0)

    first, second = caught.value.problems
    body, helper = (number_of(text) + 1 for text in where)
    assert f"lamp at {HERE}:{helper} (called from {HERE}:{body}) has" in first
    # The second lamp is in the body of the screen itself.
    assert "called from" not in second


def test_each_call_of_a_line_in_a_loop_has_its_number():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(1):
                where = line()
                for _ in range(3):
                    lamp(width=0)

    first, second, third = (p.split(" has ")[0] for p in caught.value.problems)
    number = number_of(where) + 2
    assert first.endswith(f"{HERE}:{number}")
    assert second.endswith(f"{HERE}:{number} (call 2)")
    assert third.endswith(f"{HERE}:{number} (call 3)")


def test_a_warning_from_a_helper_names_the_same_lines():
    where: list[str] = []

    def tile():
        where.append(line())
        lamp(width=900)

    def build():
        with panel(PANEL_7IN), screen(1):
            where.append(line())
            for _ in range(2):
                tile()

    first, second = report_each(build).warnings
    body, helper = number_of(where[0]) + 2, number_of(where[1]) + 1
    assert first.startswith(
        f"{HERE}:{helper}: Screen 1: lamp (called from {HERE}:{body}) needs 900 pixels"
    )
    assert f"lamp (called from {HERE}:{body}, call 2) needs" in second


@contextlib.contextmanager
def page(number):
    with screen(number):
        yield


def test_a_screen_that_a_helper_opens_names_the_line_in_its_body():
    where: list[str] = []

    def tile():
        lamp(width=0)

    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with page(1):
                where.append(line())
                tile()
                lamp(width=0)

    first, second = caught.value.problems
    assert f"(called from {HERE}:{number_of(where[0]) + 1})" in first
    assert "called from" not in second


def test_a_text_with_a_line_break_stays_on_one_line():
    def build():
        lamp("two\nlines", tag="a\r\nb", width=0)

    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(1, "x\ny"):
                build()

    (problem,) = caught.value.problems
    assert "\n" not in problem
    assert 'lamp "two\\nlines" (a\\nb)' in problem
    assert problem.startswith('Screen 1 "x\\ny": ')


def test_a_wrong_at_hides_no_problem_inside():
    def build():
        with column(at=(1, 2)):  # ty: ignore[invalid-argument-type]
            lamp(width=0)
            with row(gap=-1):
                lamp()

    problems = problems_of(build)

    assert [p.split(" has ")[1].split("=")[0] for p in problems] == ["at", "width", "gap"]


def test_an_object_with_a_width_that_is_too_high_for_its_row():
    def build():
        with row(height=64):
            button(width=100)

    (problem,) = warnings_of(build)
    assert problem.endswith("has 64. Remove 16 pixels.")


def test_grow_above_1_in_a_grid():
    def build():
        with grid(1):
            lamp(grow=2)

    (problem,) = warnings_of(build)
    assert problem.endswith("has grow=2. In a grid, 2 has the same effect as 1. Use grow=1.")


@pytest.mark.parametrize(
    ("block", "layout", "key"),
    [
        (column, {"width": 40}, "width"),
        (row, {"height": 40}, "height"),
        (lambda: grid(1), {"height": 40}, "height"),
        (lambda: grid(1), {"grow": 1}, "grow"),
    ],
)
def test_a_spacer_option_with_no_effect(block, layout, key):
    def build():
        with block():
            spacer(**layout)

    (problem,) = warnings_of(build)
    assert f"has {key}={layout[key]}, which has no effect in a " in problem


@pytest.mark.parametrize(("block", "side"), [(row, "width"), (column, "height")])
def test_a_spacer_that_takes_no_space(block, side):
    def build():
        lamp()
        with block():
            spacer(grow=0)

    (problem,) = warnings_of(build)
    assert problem.endswith(
        f"has grow=0 and no {side}, so it takes no space. Remove the spacer, or give it a {side}."
    )


def test_a_spacer_with_a_size_may_have_grow_0():
    def build():
        with row():
            spacer(width=40, grow=0)
            lamp()

    assert layout_of(build) == [(72, 16, 160, 80)]


@pytest.mark.parametrize(
    ("size", "options", "message"),
    [
        (PanelSize(0, 480), {}, "has size.width=0."),
        (PanelSize(800, 480, touch=-1), {}, "has size.touch=-1."),
        (PANEL_7IN, {"gap": -1}, "has gap=-1."),
        (PANEL_7IN, {"padding": (1, 2, 3)}, "has padding=(1, 2, 3)."),
    ],
)
def test_a_value_of_a_panel_that_is_not_allowed(size, options, message):
    where = line()
    with pytest.raises(LayoutError) as caught:
        panel(size, **options)

    (problem,) = caught.value.problems
    assert problem.startswith(f"panel() at {HERE}:{number_of(where) + 2} ")
    assert message in problem


# A row or a column with no size fits its items along the direction of its container.


def after_it(build) -> int:
    """Return the y of an object that follows what *build* adds to the screen."""

    def both():
        build()
        lamp("after", width=10, height=10)

    with panel(PANEL_7IN) as hmi:
        with screen(1):
            both()
    return [o.rect.y for o in hmi.screens[0].objects if o.text == "after"][0]


def test_a_row_on_a_screen_is_as_high_as_its_highest_object():
    def build():
        with row(padding=(0, 5)):
            lamp()
            lamp(height=100)

    assert after_it(build) == 16 + 110 + 16


def test_a_column_in_a_column_is_as_high_as_its_items_and_gaps():
    def build():
        with column(gap=4):
            lamp()
            spacer(height=6)
            lamp()

    assert after_it(build) == 16 + (80 + 4 + 6 + 4 + 80) + 16


def test_a_column_in_a_row_is_as_wide_as_its_widest_object():
    def build():
        with row():
            with column(padding=2):
                lamp()
                lamp(width=200)
            lamp("next")

    assert layout_of(build) == [(18, 18, 160, 80), (18, 114, 200, 80), (236, 66, 160, 80)]


@pytest.mark.parametrize(
    "inside",
    [
        lambda: lamp(grow=1),
        lambda: _with(row(), lambda: _with(column(), lambda: lamp(grow=1))),
        lambda: _with(row(grow=1), lamp),
        lambda: _with(grid(1), lamp),
        lambda: lamp(at=(0, 0, 10, 10)),
    ],
)
def test_a_row_fills_the_height_if_something_in_it_grows(inside):
    def build():
        with row():
            inside()
        lamp("after", width=10, height=10)

    with panel(PANEL_7IN) as hmi:
        with screen(1):
            build()

    assert [o.rect.bottom for o in hmi.screens[0].objects if o.text == "after"] == [464]


def _with(block, fill):
    with block:
        fill()


def test_a_text_and_a_spacer_make_a_column_in_a_row_or_a_row_fill_the_width():
    def build():
        with row():
            with column():
                label("Title")
            lamp()
        with row():
            with row():
                lamp()
                spacer()
            lamp()

    assert layout_of(build) == [
        (16, 16, 592, 32),
        (624, 16, 160, 80),
        (16, 112, 160, 80),
        (624, 112, 160, 80),
    ]


def test_a_size_of_a_row_comes_before_what_is_in_it():
    def build():
        with row(height=200):
            lamp()
        lamp("after", width=10, height=10)

    assert layout_of(build)[1] == (16, 232, 10, 10)


def test_a_row_that_is_too_high_for_the_screen():
    def build():
        for _ in range(5):
            with row():
                lamp()

    found, (problem,) = warned_of(build)

    assert "the screen needs 496 pixels of height and has 480." in problem
    # The lamps keep their size and their gaps. The last one is in the padding of the screen.
    assert found == [(16, 16 + 96 * n, 160, 80) for n in range(5)]


def _nothing():
    with row():
        pass


def _a_loop_over_nothing():
    with row():
        for name in []:
            lamp(name)


def _only_a_spacer():
    with row():
        spacer()


def _empty_blocks():
    with column(padding=8):
        with row():
            pass
        spacer(height=30)


@pytest.mark.parametrize(
    "block", [_nothing, _a_loop_over_nothing, _only_a_spacer], ids=lambda f: f.__name__
)
def test_a_row_with_nothing_to_place_takes_no_space_and_no_gap(block):
    def build():
        lamp("first")
        block()
        lamp("second")

    assert layout_of(build) == [(16, 16, 160, 80), (16, 112, 160, 80)]


def test_blocks_with_nothing_to_place_take_nothing_together():
    def build():
        with row():
            _empty_blocks_in_a_row()
            lamp()

    def _empty_blocks_in_a_row():
        with column():
            with row():
                pass

    assert layout_of(build) == [(16, 16, 160, 80)]


def test_an_empty_column_keeps_its_width_and_adds_no_height():
    def build():
        with row():
            lamp()
            with column(width=200):
                pass
            lamp("right")
        lamp("below")

    assert layout_of(build) == [(16, 16, 160, 80), (408, 16, 160, 80), (16, 112, 160, 80)]


def test_an_empty_column_with_a_height_makes_its_row_that_high():
    def build():
        with column():
            with row():
                with column(height=200):
                    pass
        lamp()

    assert layout_of(build) == [(16, 232, 160, 80)]


def test_a_column_that_holds_a_spacer_makes_its_row_as_high():
    def build():
        with row():
            lamp()
            with column():
                spacer(height=200)
        lamp()

    assert layout_of(build) == [(16, 76, 160, 80), (16, 232, 160, 80)]


def test_a_row_with_a_spacer_in_a_row_grows_as_one_item():
    def build():
        with row():
            lamp()
            with row():
                spacer(grow=2)
            lamp()

    assert layout_of(build) == [(16, 16, 160, 80), (624, 16, 160, 80)]


def test_a_growing_spacer_shares_only_the_space_of_its_row():
    def build():
        with row(gap=0):
            with row(gap=0):
                spacer(grow=2)
                lamp(width=60)
                spacer()
            spacer()

    # The row and the last spacer get 384 each. In the row, the spacers divide 324.
    assert layout_of(build) == [(16 + 216, 16, 60, 80)]


def test_a_spacer_with_a_width_in_a_row_in_a_column_in_a_row_is_kept():
    def build():
        with row():
            with column():
                with row():
                    spacer(width=40)
            lamp()

    assert layout_of(build) == [(16 + 40 + 16, 16, 160, 80)]


def test_an_item_with_at_in_a_column_that_asks_for_no_width_is_kept():
    def build():
        with row():
            with column():
                spacer(height=200)
                lamp(at=(0, 0, 60, 60))

    assert layout_of(build) == [(16, 16, 60, 60)]


def test_a_column_with_a_spacer_that_has_a_height_takes_it():
    def build():
        _empty_blocks()
        lamp()

    assert layout_of(build) == [(16, 16 + (30 + 16) + 16, 160, 80)]


def test_an_empty_row_with_a_height_takes_it():
    def build():
        with row(height=30):
            pass
        lamp()

    assert layout_of(build) == [(16, 62, 160, 80)]


def test_an_empty_row_reports_its_values():
    def build():
        with row(gap=-1, padding=-1):
            spacer(grow=-1)

    problems = problems_of(build)

    names = sorted(p.split(" has ")[1].split("=")[0] for p in problems)
    assert names == ["gap", "grow", "padding"]


# Warnings about what does not fit. The screen is built.


def test_does_not_fit_along_a_column():
    def build():
        nonlocal where
        where = line()
        with column(height=176):
            for _ in range(3):
                button(height=64)

    where = ""
    found, texts = warned_of(build)

    assert found == [(16, 16, 160, 64), (16, 96, 160, 64), (16, 176, 160, 64)]
    assert texts == [
        f'{HERE}:{number_of(where) + 1}: Screen 1 "Test": the column needs 224 pixels of height and '
        "has 176. The objects need 192 and the gaps need 32. Remove 48 pixels.",
    ]


def test_does_not_fit_with_padding():
    def build():
        with row(padding=50, width=100):
            lamp(width=10)

    (problem,) = warnings_of(build)
    assert problem.endswith(
        "needs 110 pixels of width and has 100. The objects need 10, the gaps need 0 and the "
        "padding needs 100. Remove 10 pixels."
    )


def test_padding_wider_than_the_cross_direction():
    def build():
        with row(padding=(0, 50), height=90):
            lamp(grow=1)

    found, (problem,) = warned_of(build)
    # The lamp has the standard height.
    assert found == [(16, 66, 768, 80)]
    assert problem.endswith("the row needs 101 pixels of height and has 90. Remove 11 pixels.")


def test_an_object_that_does_not_fit_across():
    def build():
        with row(height=64):
            button("Run")
            lamp(height=70)
        lamp()

    found, (first, second) = warned_of(build)
    assert first.startswith(f"{HERE}:")
    assert '"Test": button "Run" needs 80 pixels of height and the row at' in first
    assert first.endswith("has 64. Remove 16 pixels. Or pass grow=1 to the button, and it fits.")
    assert second.endswith("has 64. Remove 6 pixels.")
    # The last lamp moves down by the 16 pixels, so that it is not behind the button.
    assert found == [(16, 16, 160, 80), (192, 16, 160, 70), (16, 112, 160, 80)]


def test_an_object_that_does_not_fit_its_cell():
    def build():
        with grid(columns=10):
            button(tag="Pump1_Cmd")
            lamp(grow=1)

    found, (problem,) = warned_of(build)
    assert "button (Pump1_Cmd) needs 160 pixels of width and its cell in the grid at" in problem
    assert problem.endswith("has 63. Remove 97 pixels. Or pass grow=1 to the button, and it fits.")
    assert found == [(16, 200, 160, 80), (192, 16, 63, 448)]


def test_more_objects_than_cells():
    def build():
        with grid(columns=2, rows=1, height=80):
            for _ in range(3):
                lamp()

    found, (problem,) = warned_of(build)
    assert problem.endswith("has 3 objects and 2 cells. Add rows or columns, or remove objects.")
    assert found == [(16, 16, 160, 80), (408, 16, 160, 80), (16, 112, 160, 80)]


def test_nothing_grows_in_a_row_that_is_too_long():
    def build():
        with row(height=80):
            button(width=760)
            button(grow=1)
            spacer()
            lamp(grow=3)

    found, (problem,) = warned_of(build)
    assert "The objects need 1080 and the gaps need 48. Remove 360 pixels." in problem
    # The spacer has no width, and there is a gap on each side of it.
    assert found == [(16, 16, 760, 80), (792, 16, 160, 80), (984, 16, 160, 80)]


def test_nothing_grows_in_a_block_of_a_row_that_is_too_long():
    def build():
        with row(height=200):
            button(width=760)
            with column(grow=1):
                button(grow=1)
                with row():
                    lamp(grow=1)
                    lamp(grow=1)

    found, problems = warned_of(build)
    assert len(problems) == 1
    # The column is as wide as its row of two lamps, and has all of its height.
    assert found[1:] == [(792, 16, 336, 92), (792, 124, 160, 92), (968, 124, 160, 92)]


def test_a_block_that_ends_past_its_place_moves_the_next_object():
    def build():
        with row(height=80):
            with column(width=100):
                lamp(width=300)
            button()

    found, (problem,) = warned_of(build)
    assert "lamp needs 300 pixels of width and the column at" in problem
    assert found == [(16, 16, 300, 80), (332, 16, 160, 80)]


def test_grow_values_that_leave_no_pixel():
    def build():
        with row(width=20, gap=0):
            lamp(grow=1000)
            lamp(grow=1)

    found, (problem,) = warned_of(build)
    assert problem.endswith(
        "has grow values that leave 0 pixels of width for one of its objects. Use grow values "
        "that are closer together."
    )
    assert [width for _, _, width, _ in found] == [160, 160]


def test_too_small_to_press():
    where = ""

    def build():
        nonlocal where
        with row(height=48):
            where = line()
            entry("Speed", tag="Pump1_Speed", grow=1, width=None)
            lamp(height=1, width=1)

    assert warnings_of(build) == [
        f'{HERE}:{number_of(where) + 1}: Screen 1 "Test": numeric_entry "Speed" (Pump1_Speed) is '
        "751 x 48 pixels. 60 x 60 is recommended for a finger on this panel.",
    ]


@pytest.mark.parametrize("size", [(48, 90), (90, 48), (40, 40)])
def test_each_side_can_be_too_small_to_press(size: tuple[int, int]) -> None:
    (warning,) = warnings_of(lambda: button(at=(0, 0, *size)))
    assert f"is {size[0]} x {size[1]} pixels. 60 x 60 is recommended" in warning


def test_small_objects_share_a_table() -> None:
    """The table has the line of each object, so that an author finds it."""

    def build() -> None:
        button("One", at=(0, 0, 90, 50))
        button("Two", at=(100, 0, 90, 90))
        button("Three", at=(200, 0, 90, 55))
        button("Four", at=(300, 0, 50, 90))
        for n in range(2):
            button("Five", at=(400 + 100 * n, 0, 90, 51 + n))

    (table,) = warnings_of(build)
    first = number_of(table.partition(": 5 objects")[0])
    assert table.splitlines() == [
        f"{HERE}:{first}: 5 objects are small for a finger. 60 x 60 is recommended on this panel.",
        "  line  object         size",
        f"  {first}  One            90 x 50",
        f"  {first + 2}  Three          90 x 55",
        f"  {first + 3}  Four           50 x 90",
        f"  {first + 5}  Five           90 x 51",
        f"  {first + 5}  Five (call 2)  90 x 52",
        "  Make them larger if there is room.",
    ]


def test_the_touch_size_comes_from_the_panel():
    def build():
        button(width=40, height=40)

    assert layout_of(build, PanelSize(800, 480, touch=40)) == [(16, 16, 40, 40)]
    assert "60 x 60 is recommended" in warnings_of(build)[0]


def test_outside_the_panel():
    def build():
        lamp("Fault", tag="Pump1_Fault", at=(700, 16, 144, 48))
        lamp(at=(4, 470, 20, 20))
        lamp(at=(900, 16, 20, 20))

    found, (first, second, third) = warned_of(build)
    assert first.startswith(f"{HERE}:")
    assert first.endswith(
        'lamp "Fault" (Pump1_Fault) ends at x = 844. The panel is 800 pixels wide.'
    )
    assert second.endswith("ends at y = 490. The panel is 480 pixels high.")
    assert third.endswith("ends at x = 920. The panel is 800 pixels wide.")
    assert found == [(700, 16, 144, 48), (4, 470, 20, 20), (900, 16, 20, 20)]


def test_a_position_that_is_not_possible():
    # C-more cuts off what is left of the panel or above it.
    (problem,) = problems_of(lambda: lamp(at=(-4, 0, 20, 20)))
    assert problem.endswith("starts at x = -4. It must be 0 or more.")
    (problem,) = problems_of(lambda: lamp(at=(0, 32760, 20, 20)))
    assert problem.endswith(
        "ends at the position 32780. A project file holds positions up to 32767."
    )


def test_outside_a_container():
    def build():
        with column(width=300):
            lamp(at=(200, 0, 144, 48))

    (problem,) = warnings_of(build)
    assert "ends at x = 344 in the column at" in problem
    assert problem.endswith("The column is 300 pixels wide.")


def test_overlap():
    def build():
        lamp(at=(16, 16, 144, 48))
        label("Pump 1", high=48)

    (problem,) = warnings_of(build)
    assert '"Test": lamp overlaps text "Pump 1" at' in problem
    assert problem.endswith(
        "by 144 x 48 pixels. Move one of them. If visible= never shows both "
        "at the same time, set on_top=True on the lamp."
    )


# How the warnings come.


def _too_wide():
    lamp(width=900)


def test_a_warning_comes_once_with_the_line_of_the_call():
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("default")
        with panel(PANEL_7IN) as hmi:
            with screen(1):
                where = line()
                lamp(width=900)
            assert caught == []  # Nothing before the panel closes.
            assert len(hmi.warnings) == 1

    (found,) = caught
    printed = warnings.formatwarning(
        found.message, found.category, found.filename, found.lineno, found.line
    )
    line_of_lamp = number_of(where) + 1
    assert printed.splitlines() == [
        f"panel() at {near(HERE)}:{line_of_lamp - 3}: LayoutWarning: Please check these lines:",
        f"{near(HERE)}:{line_of_lamp}: layout  lamp needs 900 pixels of width and the screen has 768",
        "",
        "layout  Make something in it smaller, or put something on another screen.",
        "",
        "Found 1 warning. None of them stops pycmore. save_preview() explains each one in index.html.",
    ]
    (text,) = hmi.warnings
    assert text.startswith("Screen 1: lamp needs 900 pixels of width and the screen at")
    assert isinstance(found.message, LayoutWarning) and found.message.texts == hmi.warnings


@pytest.mark.parametrize("action", ["error", "ignore"])
def test_a_filter_for_warnings_leaves_the_panel_complete(action):
    with warnings.catch_warnings():
        warnings.simplefilter(action, LayoutWarning)
        raised = pytest.raises(LayoutWarning, match="needs 900 pixels")
        with raised if action == "error" else contextlib.nullcontext():
            with panel(PANEL_7IN) as hmi:
                with screen(1):
                    _too_wide()
                with screen(2):
                    _too_wide()

    assert _blocks._STACK.get() == ()
    assert [s.number for s in hmi.screens] == [1, 2]
    (found,) = hmi.warnings
    assert found.endswith(
        " The same line of code does this 2 times: lamp on screen 1 and lamp on screen 2."
    )


@pytest.mark.parametrize("action", ["always", "error"])
def test_errors_and_warnings_come_in_one_round(action):
    def both():
        _too_wide()
        lamp(width=0)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter(action, LayoutWarning)
        (problem,) = problems_of(both)

    assert "has width=0" in problem
    assert len(caught) == (action == "always")


def test_an_exception_of_the_caller_comes_without_warnings():
    def broken():
        _too_wide()
        raise KeyError

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(KeyError):
            layout_of(broken)


def test_a_panel_without_warnings_has_none():
    with panel(PANEL_7IN) as hmi:
        with screen(1):
            lamp()
    assert hmi.warnings == ()


# Errors.


@pytest.mark.parametrize(
    ("layout", "message"),
    [
        ({"width": 0}, "has width=0. Use a whole number of 1 or more."),
        ({"height": 1.5}, "has height=1.5. Use a whole number of 1 or more."),
        ({"grow": -1}, "has grow=-1. Use a whole number of 0 or more."),
        ({"grow": True}, "has grow=True. Use a whole number of 0 or more."),
        ({"on_top": 1}, "has on_top=1. Use True or False."),
        ({"horizontal": "middle"}, 'Use one of "left", "center", "right", "stretch".'),
        ({"at": (1, 2, 3)}, "has at=(1, 2, 3). Use (x, y, width, height) in whole pixels"),
        ({"at": (1, 2, 0, 3)}, "with a width and height of 1 or more."),
    ],
)
def test_a_value_that_is_not_allowed(layout, message):
    def build():
        lamp(**layout)

    (problem,) = problems_of(build)
    assert problem.startswith(f'Screen 1 "Test": lamp at {HERE}:')
    assert message in problem


@pytest.mark.parametrize(
    ("layout", "rect", "message"),
    [
        (
            {"at": (0, 0, 9, 9), "width": 8},
            (0, 0, 9, 9),
            "at= sets the position and the size. Remove width=.",
        ),
        (
            {"grow": 1, "height": 80},
            (16, 16, 768, 80),
            "and height=. In a screen, both set the height, so grow has no effect. Remove one.",
        ),
        (
            {"vertical": "bottom"},
            (16, 16, 160, 80),
            "from top to bottom. Use spacer() to move an object.",
        ),
        (
            {"grow": 1, "horizontal": "center"},
            (16, 16, 768, 448),
            "fills the width, so horizontal= cannot move it. Remove horizontal=.",
        ),
    ],
)
def test_an_option_without_effect_is_a_warning(layout, rect, message):
    found, (problem,) = warned_of(lambda: lamp(**layout))
    assert '"Test": lamp ' in problem and message in problem
    assert found == [rect]


def test_grow_with_width_and_height_in_a_grid():
    def build():
        with grid(1):
            lamp(grow=1, width=10, height=10)

    (problem,) = warnings_of(build)
    assert problem.endswith("has grow=1, width= and height=, so grow has no effect. Remove it.")


def test_a_container_with_grow_0():
    def build():
        with row(grow=0):
            lamp()

    (problem,) = warnings_of(build)
    assert problem.endswith("the row has grow=0. Leave grow out, or use 1 or more to make it fill.")


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda: row(gap=-1), "has gap=-1. Use a whole number of 0 or more."),
        (lambda: row(gap=(1, 2)), "has gap=(1, 2). Use a whole number of 0 or more."),  # ty: ignore[invalid-argument-type]
        (lambda: column(padding=(1, 2, 3)), "has padding=(1, 2, 3). Use a whole number"),  # ty: ignore[invalid-argument-type]
        (lambda: grid(1, gap="8"), "has gap='8'. Use a whole number"),  # ty: ignore[invalid-argument-type]
        (lambda: grid(0), "has columns=0. Use a count of 1 to 32767, or a list"),
        (lambda: grid([]), "has columns=[]. Use a count"),
        (lambda: grid(32768), "has columns=32768. Use a count of 1 to 32767"),
        (lambda: grid(10**5000), "has columns=<a number with over 4300 digits>."),
        (lambda: grid(["9" * 5000 + "px"]), "has columns=['999"),
        (lambda: grid(["9" * 100 + "px", 1]), "ends at the position 1000"),
        (lambda: grid(2, rows=["1em"]), "has rows=['1em']. Use a count"),
    ],
)
def test_a_container_value_that_is_not_allowed(build, message):
    def filled():
        with build():
            lamp()
            lamp()

    (problem,) = problems_of(filled)
    assert message in problem


def test_screen_numbers():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(0, "Zero"):
                pass
    assert 'Screen 0 "Zero": the screen at' in str(caught.value)
    assert "has number=0. Use a whole number of 1 or more." in str(caught.value)

    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(2):
                pass
            with screen(2):
                pass
    assert str(caught.value).startswith("Screen 2: the screen at")
    assert str(caught.value).endswith("has the number of an earlier screen.")


def test_one_error_lists_every_problem():
    def build():
        button(width=0)
        with row(gap=-1):
            lamp()
        lamp(at=(-1, 0, 10, 10))

    with pytest.raises(LayoutError) as caught:
        layout_of(build)

    assert len(caught.value.problems) == 3
    assert str(caught.value) == "\n".join(caught.value.problems)
    assert all(p.startswith('Screen 1 "Test": ') for p in caught.value.problems)


def test_a_container_that_does_not_fit_causes_no_other_problems():
    def build():
        with row(height=60):
            button(height=60, width=900)
            button("One", grow=1)
            with column(padding=(10, 0)):
                button("Two", grow=1)
        with column(padding=300):
            button("Three", grow=1)

    problems = warnings_of(build)

    assert [p.split(" needs ")[0].split(": ")[-1] for p in problems] == ["the row", "the column"]


# Blocks in the wrong place.


@pytest.mark.parametrize(
    ("call", "name"),
    [
        (lambda: button(), "button"),
        (lambda: spacer(), "spacer"),
        (lambda: row(), "row"),
        (lambda: grid(2), "grid"),
    ],
)
def test_outside_a_screen(call, name):
    message = f"{name}\\(\\) at {re.escape(HERE)}:\\d+ must be called inside a screen\\(\\) block."
    with pytest.raises(LayoutError, match=message):
        call()
    with panel(PANEL_7IN):
        with pytest.raises(LayoutError, match=message):
            call()


def test_screen_and_panel_in_the_wrong_place():
    with pytest.raises(
        LayoutError, match=r"directly inside a panel\(\) block\. No panel is open\. Write"
    ):
        with screen(1):
            pass
    with panel(PANEL_7IN):
        with screen(1):
            with pytest.raises(LayoutError, match="must be called directly inside a panel"):
                with screen(2):
                    pass
            with pytest.raises(LayoutError, match="cannot be inside another block"):
                with panel(PANEL_7IN):
                    pass


def test_an_exception_closes_every_block_and_reaches_the_caller():
    error = KeyError("mine")

    with pytest.raises(KeyError) as caught:
        with panel(PANEL_7IN) as hmi:
            with screen(1):
                with row():
                    with grid(2):
                        # This screen does not fit. The caller still sees the KeyError.
                        lamp(width=5000)
                        raise error

    assert caught.value is error
    assert hmi.screens == ()
    assert _blocks._STACK.get() == ()


def test_a_block_that_the_caller_leaves_with_an_exception_adds_nothing():
    def build():
        try:
            with row():
                lamp()
                raise KeyError
        except KeyError:
            pass
        lamp()

    assert layout_of(build) == [(16, 16, 160, 80)]


def test_a_layout_error_closes_every_block():
    with pytest.raises(LayoutError):
        with panel(PANEL_7IN):
            with screen(1):
                lamp(width=0)
    assert _blocks._STACK.get() == ()


def test_the_caller_line_of_a_block_and_of_an_object():
    where: list[str] = []

    def build():
        where.append(line())
        with row(height=30):
            where.append(line())
            lamp()

    (problem,) = warnings_of(build)

    lines = [number_of(text) + 1 for text in where]
    assert problem.startswith(f"{HERE}:{lines[1]}: ") and "lamp needs" in problem
    assert f"the row at {HERE}:{lines[0]} has" in problem


# Random trees.


def _random_options(rng: random.Random, box: bool) -> Options:
    values: dict = {}
    if rng.random() < 0.08:
        values["at"] = (
            rng.randrange(-5, 300),
            rng.randrange(-5, 200),
            rng.randrange(1, 300),
            rng.randrange(1, 200),
        )
        values["on_top"] = rng.random() < 0.3
        return Options(**values)
    values["on_top"] = rng.random() < 0.1
    if rng.random() < 0.15:
        values["width"] = rng.randrange(1, 200)
    if rng.random() < 0.15:
        values["height"] = rng.randrange(1, 150)
    if rng.random() < (0.1 if box else 0.6):
        values["grow"] = rng.randrange(1 if box else 0, 4)
    if rng.random() < 0.05:
        values["horizontal"] = rng.choice(["left", "center", "right"])
    if rng.random() < 0.05:
        values["vertical"] = rng.choice(["top", "center", "bottom"])
    return Options(**values)


def _random_tracks(rng: random.Random):
    if rng.random() < 0.7:
        return rng.randrange(1, 4)
    return [
        f"{rng.randrange(1, 120)}px" if rng.random() < 0.4 else rng.randrange(1, 4)
        for _ in range(rng.randrange(1, 4))
    ]


def _random_node(rng: random.Random, depth: int):
    chance = rng.random()
    if depth < 3 and chance < 0.3:
        return _random_box(rng, depth + 1, rng.choice(["row", "column", "grid", "group"]))
    if chance > 0.92:
        size = rng.randrange(1, 40) if rng.random() < 0.3 else None
        values: dict = {rng.choice(["width", "height"]): size}
        return Spacer(Options(**values))
    width = None if rng.random() < 0.15 else rng.randrange(1, 120)
    return Leaf(
        lambda rect: rect,
        "lamp",
        (width, rng.randrange(1, 80)),
        rng.random() < 0.1,
        options=_random_options(rng, box=False),
        source=_random_source(rng),
    )


def _random_source(rng: random.Random) -> _layout.Source:
    """Return a line of its own, so that a warning names one item."""
    return _layout.Source("tree", rng.randrange(10**12))


def _random_box(rng: random.Random, depth: int, kind: str) -> Box:
    children = tuple(_random_node(rng, depth) for _ in range(rng.randrange(0, 5)))
    backdrop = None
    if kind == "group":
        label, backdrop = (
            Leaf(
                lambda rect: rect,
                "group",
                (None, high),
                False,
                source=_random_source(rng),
                spans=rng.randrange(1, 120),
                shape=high is None,
            )
            for high in (20, None)
        )
        children = (label, *children)
    return Box(
        kind,
        children,
        gap=rng.choice([0, 1, 3, 8, 16]),
        padding=rng.choice([0, 0, 0, 2, 16]),
        columns=_random_tracks(rng),
        rows=_random_tracks(rng) if rng.random() < 0.2 else None,
        options=Options() if depth == 0 else _random_options(rng, box=True),
        backdrop=backdrop,
    )


def _within(inner: Rect, outer: Rect) -> bool:
    return (
        outer.x <= inner.x
        and outer.y <= inner.y
        and inner.right <= outer.right
        and inner.bottom <= outer.bottom
    )


def _apart(a: Rect, b: Rect) -> bool:
    return a.right <= b.x or b.right <= a.x or a.bottom <= b.y or b.bottom <= a.y


def _on_top(box: Box, above: frozenset[int] = frozenset()):
    """Yield each leaf below *box* with the items that have `on_top` around it."""
    for child in box.children:
        tops = above | {id(child)} if child.options.on_top else above
        if isinstance(child, Box):
            yield from _on_top(child, tops)
        elif isinstance(child, Leaf):
            yield child, tops


def _check_grid_edges(box: Box, rect: Rect, by_node: dict[int, Rect]) -> int:
    """Check that a growing item in the last column or row of a grid ends at the edge.

    Return the number of items that were checked.
    """
    flow = [child for child in box.children if child.options.at is None]
    padding = box.padding if isinstance(box.padding, int) else box.padding[0]
    columns = _layout._Solver(0).tracks(box, "columns", box.columns, 1)
    rows = _layout._Solver(0).tracks(box, "rows", box.rows, -(-len(flow) // len(columns)))
    count = 0
    for index, child in enumerate(flow):
        row_number, column_number = divmod(index, len(columns))
        for axis, number, tracks in ((0, column_number, columns), (1, row_number, rows)):
            growing = any(size is None for size, _ in tracks)
            fills = _layout._fixed(child, axis) is None
            if growing and fills and number == len(tracks) - 1:
                found = by_node[id(child)]
                end = found.right if axis == 0 else found.bottom
                edge = rect.right if axis == 0 else rect.bottom
                assert end == edge - padding
                count += 1
    return count


_GROWS = "grows"


def _wanted(node, axis: int, direction: int) -> int | str | None:
    """Return a size in pixels, `_GROWS`, or None for no extent along *axis*.

    *direction* is that of the row or column that *node* is in. This is a second form of
    `_layout._extent`.
    """
    given = (node.options.width, node.options.height)[axis]
    if given is not None:
        return given
    if isinstance(node, Spacer):
        return _GROWS if axis == direction else None
    if node.options.grow:
        return _GROWS
    if isinstance(node, Leaf):
        if node.spans is not None and axis != direction:
            return node.spans
        return _GROWS if node.size[axis] is None else node.size[axis]
    if node.kind == "grid":
        return _GROWS
    own = 0 if node.kind == "row" else 1
    found = [_wanted(c, axis, own) for c in node.children if c.options.at is None]
    extents = [extent for extent in found if extent is not None]
    if _GROWS in extents or (not extents and any(c.options.at for c in node.children)):
        return _GROWS
    if not extents:
        return None
    numbers = [extent for extent in extents if isinstance(extent, int)]
    padding = node.padding if isinstance(node.padding, int) else node.padding[axis]
    if axis == own:
        return sum(numbers) + node.gap * (len(numbers) - 1) + 2 * padding
    return max(numbers) + 2 * padding


def _check_extents(box: Box, by_node: dict[int, Rect]) -> Counter[str]:
    """Check each item of a row or column against what it asks for.

    Return how many items fit their contents and how many were left out.
    """
    counts: Counter[str] = Counter()
    own = {"row": 0, "grid": None}.get(box.kind, 1)
    for child in box.children:
        if own is not None and child.options.at is None:
            extent = _wanted(child, own, own)
            if extent is None:
                assert id(child) not in by_node
                if isinstance(child, Box):
                    assert not list(_on_top(child))
                    counts["left out"] += 1
                continue
            if isinstance(extent, int):
                found = by_node[id(child)]
                assert (found.width, found.height)[own] == extent
                counts["fitted"] += isinstance(child, Box)
        if isinstance(child, Box):
            counts += _check_extents(child, by_node)
    return counts


def _check_edges(box: Box, rect: Rect, by_node: dict[int, Rect]) -> int:
    """Check that the last item of each row and column that has a growing item ends at the edge.

    Return the number of rows and columns that were checked.
    """
    count = 0
    for child in box.children:
        # A container that was left out has no rectangle.
        if isinstance(child, Box) and id(child) in by_node:
            count += _check_edges(child, by_node[id(child)], by_node)
    if box.kind == "grid":
        return count + _check_grid_edges(box, rect, by_node)
    axis = 0 if box.kind == "row" else 1
    flow = [
        child
        for child in box.children
        if child.options.at is None and _wanted(child, axis, axis) is not None
    ]
    if all(_wanted(child, axis, axis) != _GROWS for child in flow):
        return count
    padding = box.padding if isinstance(box.padding, int) else box.padding[axis]
    last = by_node[id(flow[-1])]
    end = last.right if axis == 0 else last.bottom
    edge = rect.right if axis == 0 else rect.bottom
    assert end == edge - padding
    return count + 1


def _check_together(box: Box, order: list[int]) -> None:
    """Check that the leaves in each container with `on_top` are next to each other."""
    for child in box.children:
        if isinstance(child, Box):
            _check_together(child, order)
            positions = sorted(order.index(id(leaf)) for leaf, _ in _on_top(child))
            if child.options.on_top and positions:
                assert positions == list(range(positions[0], positions[-1] + 1))


def _flow(box: Box):
    """Yield each leaf that has no `at`, also in no block around it."""
    for child in box.children:
        if child.options.at is None and not child.options.on_top:
            if isinstance(child, Box):
                yield from _flow(child)
            elif isinstance(child, Leaf):
                yield child


def _covering(box: Box, tops: frozenset[int] = frozenset(), groups: tuple[int, ...] = ()):
    """Yield each leaf below *box* and the panel of each group, in the order of the calls.

    With each come the items with `on_top` around it, and the lines of its groups and of itself.
    """
    for child in box.children:
        above = tops | {id(child)} if child.options.on_top else tops
        if isinstance(child, Leaf):
            yield child, above, (*groups, child.source.line)
        elif isinstance(child, Box) and child.backdrop is not None:
            chain = (*groups, child.backdrop.source.line)
            yield child.backdrop, above, chain
            yield from _covering(child, above, chain)
        elif isinstance(child, Box):
            yield from _covering(child, above, groups)


def _only_edges(one: Rect, other: Rect) -> bool:
    """Return True if the two share nothing, or at most two columns or rows at their edges."""
    pixels = [
        [set(range(rect.x, rect.right)), set(range(rect.y, rect.bottom))] for rect in (one, other)
    ]
    shared = [(a & b, a, b) for a, b in zip(*pixels, strict=True)]
    return any(len(both) <= 2 and both != a and both != b for both, a, b in shared) or _apart(
        one, other
    )


def _check_overlaps(root: Box, placed, warned) -> tuple[int, int]:
    """Compare the warnings about overlaps with a check of all pairs.

    A pair in two groups that overlap, or in a group that the other one overlaps, has no warning of its
    own. Return the number of warnings, and how many are about an object that extends past its group.
    """
    order = {id(p.node): n for n, p in enumerate(_layout.drawing_order(placed))}
    areas = {id(p.node): p.rect for p in placed}
    panels = {leaf.source.line: areas[id(leaf)] for leaf, *_ in _covering(root) if leaf.shape}
    pairs = []
    for (a, tops_a, chain_a), (b, tops_b, chain_b) in itertools.combinations(_covering(root), 2):
        if chain_a == chain_b[: len(chain_a)] or _only_edges(areas[id(a)], areas[id(b)]):
            continue
        # A panel may lie below an object that has an on_top=True more, and never above another item.
        above = a if order[id(a)] > order[id(b)] else b
        if tops_a == tops_b or above.shape:
            pairs.append((chain_a, chain_b))
    wanted = {
        frozenset((a[-1], b[-1]))
        for a, b in pairs
        if not any((a, b) != (c, d) and c == a[: len(c)] and d == b[: len(d)] for c, d in pairs)
    }
    said = [
        frozenset((source.line, int(found[1])))
        for source, text, *_ in warned
        if (found := re.search(r"(?:overlaps|of the label of) .* at line (\d+)", text))
    ]
    assert len(said) == len(set(said))
    assert set(said) == wanted
    beyond = 0
    for a, b in pairs:
        outer = [panels[line] for line in (a[-2:-1] + b[-2:-1])]
        rects = [areas[id(leaf)] for leaf, _, chain in _covering(root) if chain in (a, b)]
        beyond += frozenset((a[-1], b[-1])) in wanted and any(
            not _within(rect, panel) for rect in rects for panel in outer
        )
    return len(said), beyond


def _check_too_large(root: Box, placed) -> bool:
    """Check the objects of a screen that has a warning."""
    by_node = {id(p.node): p for p in placed}
    for item in placed:
        # Nothing extends past the left or the upper edge of its container.
        assert item.rect.x >= item.inside.x and item.rect.y >= item.inside.y
        assert min(item.rect.width, item.rect.height) >= 1 or not isinstance(item.node, Leaf)
        options = item.node.options
        if isinstance(item.node, Leaf) and options.at is None and not options.grow:
            sizes = options.width or item.node.size[0], options.height or item.node.size[1]
            assert sizes[0] in (None, item.rect.width)
            assert sizes[1] == item.rect.height
    flow = [by_node[id(leaf)].rect for leaf in _flow(root)]
    assert all(_apart(a, b) for a, b in itertools.combinations(flow, 2))
    return True


def test_random_trees():
    rng = random.Random(20261221)
    screen_rect = Rect(0, 0, 800, 480)
    laid_out = checked_edges = leaves_seen = ordered = too_large = overlaps = beyond = 0
    extents: Counter[str] = Counter()
    for _ in range(6000):
        root = _random_box(rng, 0, "column")
        placed, problems, warned = arrange(root, screen_rect)
        if problems:
            continue
        found = _check_overlaps(root, placed, warned)
        overlaps, beyond = overlaps + found[0], beyond + found[1]
        # The panel of a group lies behind its objects.
        panels = {id(leaf) for leaf, *_ in _covering(root) if leaf.shape}
        placed = [p for p in placed if id(p.node) not in panels]
        if warned:
            too_large += _check_too_large(root, placed)
            continue
        laid_out += 1
        by_node = {id(p.node): p.rect for p in placed}
        for item in placed:
            assert _within(item.rect, item.inside)
            assert _within(item.inside, screen_rect)
        tops = {id(leaf): above for leaf, above in _on_top(root)}
        leaves = [p for p in placed if isinstance(p.node, Leaf)]
        assert len(leaves) == len(tops)
        leaves_seen += len(leaves)
        order = [id(p.node) for p in _layout.drawing_order(placed) if isinstance(p.node, Leaf)]
        for low, high in itertools.permutations(order, 2):
            # `high` may cover `low` because of an `on_top` that only `high` has.
            if tops[low] < tops[high]:
                assert order.index(low) < order.index(high)
                ordered += 1
        _check_together(root, order)
        flow = {id(leaf) for leaf in _flow(root)}
        extents += _check_extents(root, by_node)
        for index, later in enumerate(leaves):
            assert isinstance(later.node, Leaf)
            if later.node.pressable:
                assert min(later.rect.width, later.rect.height) >= 60
            for earlier in leaves[:index]:
                if not tops[id(earlier.node)] ^ tops[id(later.node)]:
                    # The layout keeps a gap in rows and columns. Only at= can put two edges on each other.
                    in_flow = {id(earlier.node), id(later.node)} <= flow
                    assert (_apart if in_flow else _only_edges)(earlier.rect, later.rect)
        checked_edges += _check_edges(root, screen_rect, by_node)
    # Enough trees have to fit, and enough not to, for the checks to mean something.
    assert laid_out > 1000
    assert too_large > 1000
    assert overlaps > 500
    assert beyond > 100
    assert leaves_seen > 1500
    assert checked_edges > 500
    assert ordered > 500
    assert extents["fitted"] > 100
    assert extents["left out"] > 100
