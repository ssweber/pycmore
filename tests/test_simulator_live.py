"""Live tests of what an operator sees and does, in the simulators of C-more 9.03 and of the EA9 editor 6.80.

One session runs the project of `tests/simulator_project.py` for a CM5-T4W, and another one for an EA9-T7CL. The tests run
only with ``PYCMORE_LIVE=1``. The tests of the first section repeat what was seen on a CM5-T4W on 2026-12-23.
Everything else was only seen in a simulator, which is no proof for a panel. No test has run on an EA9 panel.

A test is here if a press or a value could mean something else on the panel than in the file, or if a
docstring of pycmore says what it checks. Do not test C-more's own keypad, scrolling or storage for their
own sake. Section 6 of ``docs/research/adding-an-object.md`` says what
to test for a new object.
"""

from __future__ import annotations

import math
import shutil
import sys
import time
from collections import Counter
from collections.abc import Generator
from contextlib import contextmanager
from functools import partial
from pathlib import Path

import pytest

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import cmore_runner as cr  # noqa: E402
import cmore_simulator as cs  # noqa: E402
import simulator_programs as programs  # noqa: E402

from pycmore.ea9.kinds.messages import AlarmFilter  # noqa: E402
from pycmore.ea9.kinds.meters import _NORMAL_COLOR  # noqa: E402
from pycmore.ea9.kinds.qr_codes import QR  # noqa: E402
from pycmore.ea9.kinds.system_controls import AdjustContrast, VolumeControl  # noqa: E402
from pycmore.ea9.objects import Screen, StyledObject  # noqa: E402
from pycmore.screens import PLANT_LIGHT  # noqa: E402
from tests import simulator_project as project  # noqa: E402
from tests.test_cmore_runner import FIXTURES  # noqa: E402
from tests.test_ea9_messages_live import import_screens  # noqa: E402


def import_project(session: cr.Session, source: Path) -> None:
    """Import the screens and the tags of *source* into a blank project for a CM5-T4W."""
    converted, target = session.out / "converted.cmpv", session.out / "target.cmpv"
    session.open(source)
    session.save_as(converted)
    session.close()
    shutil.copyfile(FIXTURES / "base" / "base_T4W.cmpv", target)
    session.open(target)
    import_screens(session, converted)


def open_project(session: cr.Session) -> None:
    """Import the screens, messages, events and translations of the test project into a blank project."""
    out = session.out
    source, imports = project.write(out)
    import_project(session, source)
    for kind, file in imports.items():
        log = out / f"{kind}-log.csv"
        outcome = cr.import_file(session, kind, cr.KINDS[kind], file, False, log)
        assert not outcome["log"], outcome
    session.save_as(out / "simulated.cmpv")


def open_ea9_project(session: cr.Session, screens: tuple[Screen, ...]) -> None:
    """Open the screens of the test project in the EA9 editor, and import its messages and events."""
    source, imports = project.write_for_ea9(session.out, screens)
    session.open(source)
    for kind, file in imports.items():
        log = session.out / f"{kind}-log.csv"
        outcome = cr.import_file(session, kind, cr.EA9_KINDS[kind], file, False, log)
        assert not outcome["log"], outcome


CM5, EA9 = "9.03", "6.80"
# Why a test does not run in the simulator of 6.80.
_SOUND = "The project for 6.80 leaves out that screen, because `simulate` refuses a `volume` there."
NOT_IN_EA9 = {
    "test_the_buttons_of_a_volume_change_its_bars": _SOUND,
    "test_a_press_on_the_brightness_does_not_change_its_number": _SOUND,
    "test_a_qr_code_holds_the_text_of_its_call": _SOUND,
    "test_the_first_touch_of_a_screen_that_is_off_only_turns_it_on": _SOUND,
    "test_a_language_button_shows_the_translations_on_every_screen": (
        "No run has imported translations into the EA9 editor."
    ),
}
NO_POINT = (
    "`write_ea9` writes no Data Type (0x267D) for an entry on a Floating_PT_32 tag. The keypad of 6.80 then has "
    "neither +/- nor a point. With the Data Type 5, it had both."
)
FLOAT_ENTRIES = {
    "test_a_recipe_button_writes_each_type_of_value",
    "test_an_entry_with_a_floating_point_tag_accepts_its_limits",
}


@pytest.fixture(scope="module", params=[CM5, EA9])
def session(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    # The blank project has the empty screen 1.
    screens = (Screen(project.START, "Screen 1"), *project.build().screens)
    out = tmp_path_factory.mktemp("simulator")
    if request.param == CM5:
        with cs.simulate(open_project, screens, project.TAGS, out) as running:
            yield running
    else:
        screens = tuple(screen for screen in screens if screen.number != project.SYSTEM)
        opened = partial(open_ea9_project, screens=screens)
        with cs.simulate(opened, screens, project.TAGS, out, program=programs.EA9) as running:
            yield running


@pytest.fixture
def sim(request: pytest.FixtureRequest, session: cs.Simulator) -> cs.Simulator:
    name = request.function.__name__
    if is_ea9(session):
        if name in NOT_IN_EA9:
            pytest.skip(NOT_IN_EA9[name])
        if name in FLOAT_ENTRIES:
            request.node.add_marker(pytest.mark.xfail(reason=NO_POINT, strict=True))
    return session


def is_ea9(sim: cs.Simulator) -> bool:
    """Return whether *sim* is the simulator of 6.80, which does some things in another way than that of 9.03."""
    return sim.program == programs.EA9


pytestmark = pytest.mark.cmore

# The contents of a window start one pixel further in than its frame.
A, D, ASK, E, F, T, STOP = (
    cs.Window(number, at[0] + 1, at[1] + 1)
    for number, at in (
        (project.WINDOW_A, project.AT_A),
        (project.WINDOW_D, project.AT_D),
        (project.WINDOW_ASK, project.AT_ASK),
        (project.WINDOW_E, project.AT_E),
        (project.WINDOW_F, project.AT_E),
        (project.WINDOW_T, (0, 0)),
        (project.WINDOW_STOP, project.AT_STOP),
    )
)
OVERLAP = (340, 130)  # A point where the windows A and B overlap.
BOX_E = (300, 200)  # A point in the box of the windows E and F.


# ---------------------------------------------------------------- what the panel showed too


def test_the_event_of_the_start_screen_runs_only_when_the_screen_opens_again(
    sim: cs.Simulator,
) -> None:
    assert sim.shown == project.START
    sim.open(project.HELD)
    assert sim.value("Entered") == 0
    sim.open(project.START)
    sim.open(project.HELD)
    assert sim.value("Entered") == 1


def test_a_momentary_button_that_its_own_bit_hides_turns_the_bit_off(sim: cs.Simulator) -> None:
    sim.open(project.HELD)
    shown = sim.pixels("PB_Held")
    with sim.held("Hold"):
        assert sim.value("Held") == 1
        rows = sim.pixels("PB_Held")
        assert set(rows) == {rows[0][:3] * (len(rows[0]) // 3)}  # One color, so it is gone.
    assert sim.value("Held") == 0
    assert sim.pixels("PB_Held") == shown


@pytest.mark.parametrize("hold", [0.15, 2])
def test_a_press_does_not_go_on_to_the_button_that_appears_there(
    sim: cs.Simulator, hold: float
) -> None:
    sim.open(project.HELD)
    for text, runs in (("Start", 1), ("Stop", 0)):
        sim.press(text, hold=hold)
        assert sim.value("Pair_Run") == runs
        assert (sim.value("Start_Bit"), sim.value("Stop_Bit")) == (0, 0)


def test_a_hidden_button_takes_no_touch(sim: cs.Simulator) -> None:
    sim.open(project.HELD)
    assert sim.value("Unlock") == 0
    sim.press("Secret")
    assert sim.value("Hidden") == 0
    sim.press("Unlock")
    sim.press("Secret")
    assert sim.value("Hidden") == 1


def test_an_operator_scrolls_the_table_to_the_last_recipe_and_writes_it(sim: cs.Simulator) -> None:
    sim.open(project.LIMITS)
    sim.press("Table")
    points = {name: sim.program.points.get(f"table {name}") for name in ("menu", "page down")}
    if points["page down"]:
        # In 6.80, a finger does not drag the table. The menu has buttons for that, and Load instead of Write.
        steps = [points["menu"], points["page down"], (16, 85)]
        steps += [sim.program.points[f"table {name}"] for name in ("Load", "OK")]
    else:
        sim.drag((200, 200), (200, 60))
        # The number of the last recipe, the menu, Write and OK.
        steps = [(16, 222), points["menu"]]
        steps += [sim.program.points[f"table {name}"] for name in ("Write", "OK")]
    for step in steps:
        assert step is not None
        sim.tap(step)
    time.sleep(1)
    sim.tap(sim.program.points["table close"])
    assert [sim.value(f"Value_{n}") for n in (1, 2, 3)] == [121, 122, 123]


# ---------------------------------------------------------------- popup windows


@pytest.fixture
def windows(sim: cs.Simulator) -> Generator[cs.Simulator]:
    """The screen with the popup windows. Each test closes what it opened."""
    sim.open(project.WINDOWS)
    yield sim
    assert [tag for tag in project.SHOWN if sim.value(tag)] == []


def test_a_touch_on_an_empty_part_of_a_modeless_window_presses_nothing(
    windows: cs.Simulator,
) -> None:
    sim = windows
    sim.press("A")
    sim.press("Covered")
    assert sim.value("Covered") == 0
    sim.press("In A", window=A)
    sim.press("Plain")
    assert (sim.value("In_A"), sim.value("Plain")) == (1, 1)
    sim.press("A")
    sim.press("Covered")
    assert sim.value("Covered") == 1


def test_the_window_that_opened_last_is_on_top(windows: cs.Simulator) -> None:
    sim = windows
    colors = {"A": project.GREEN, "B": project.YELLOW}
    for first, last in ("AB", "BA"):
        sim.press(first)
        sim.press(last)
        assert sim.picture().at(*OVERLAP) == cs.color(colors[last])
        # A touch in the lower window works. In 9.03, the window stays below.
        before = sim.value("In_A")
        sim.press("In A", window=A)
        assert sim.value("In_A") != before
        top = (
            "A" if is_ea9(sim) else last
        )  # In 6.80, the window that the operator touched comes to the top.
        assert sim.picture().at(*OVERLAP) == cs.color(colors[top])
        if last == "A":
            # The operator leaves the screen and comes back. Then the order of the objects counts.
            sim.open(project.OTHER)
            sim.open(project.WINDOWS)
            assert sim.picture().at(*OVERLAP) == cs.color(colors["B"])
        sim.press("A")
        sim.press("B")


def test_a_modal_window_blocks_the_screen_and_takes_the_keypad(windows: cs.Simulator) -> None:
    sim = windows
    sim.press("D")
    plain = sim.value("Plain")
    sim.press("Plain", may_miss=True)
    sim.press("D", may_miss=True)
    assert (sim.value("Plain"), sim.value("Show_D")) == (plain, 1)
    assert sim.type("In D", "12", window=D)
    assert (sim.value("Number"), sim.value("Show_D")) == (12, 1)
    sim.press("Close D", window=D)


def test_a_screen_button_in_a_window_changes_the_panel(windows: cs.Simulator) -> None:
    sim = windows
    sim.press("D")
    sim.press("Go", window=D)
    assert sim.shown == project.OTHER
    sim.open(project.WINDOWS)
    assert sim.value("Show_D") == 1
    sim.press("Close D", window=D)  # The window is open again, so its button works.


def test_a_window_opens_from_a_window_and_stays_on_top(windows: cs.Simulator) -> None:
    sim = windows
    sim.press("D")
    sim.press("E", window=D)
    assert sim.picture().at(*BOX_E) == cs.color(project.YELLOW)
    # E is modal, so it also blocks the window that it came from.
    sim.press("Close D", window=D, may_miss=True)
    assert (sim.value("Show_D"), sim.value("Show_E")) == (1, 1)
    sim.open(project.OTHER)
    sim.open(project.WINDOWS)
    assert sim.picture().at(*BOX_E) == cs.color(project.YELLOW)
    sim.press("Close E", window=E)
    # F is modeless, so the window that it came from works beside it.
    sim.press("F", window=D)
    assert sim.picture().at(*BOX_E) == cs.color(project.GREEN)
    sim.press("Close D", window=D)
    assert (sim.value("Show_D"), sim.value("Show_F")) == (0, 1)
    sim.press("Close F", window=F)


def test_a_recipe_button_answers_a_question_and_closes_its_window(windows: cs.Simulator) -> None:
    sim = windows
    sim.press("Run")
    for answer, runs in (("No", 1), ("Yes", 0)):
        sim.press("Ask")
        assert sim.value("Ask") == 1
        sim.press(answer, window=ASK)
        assert (sim.value("Ask"), sim.value("Pump_Run")) == (0, runs)


# ---------------------------------------------------------------- buttons with a picture


def shown_picture(sim: cs.Simulator, name: str) -> str:
    """Return which of its two pictures the button *name* shows."""
    states = {project.PICTURE_ON: "on", project.PICTURE_OFF: "off"}
    return states[sim.settle().at(*sim.place(name))]


def test_a_picture_button_shows_its_other_picture_during_a_press(sim: cs.Simulator) -> None:
    sim.open(project.HELD)
    assert (sim.value("Pic_Go"), shown_picture(sim, "Go")) == (0, "off")
    with sim.held("Go"):
        assert (sim.value("Pic_Go"), shown_picture(sim, "Go")) == (1, "on")
    assert (sim.value("Pic_Go"), shown_picture(sim, "Go")) == (0, "off")


def test_a_picture_button_with_a_lamp_shows_only_that_bit(sim: cs.Simulator) -> None:
    sim.open(project.HELD)
    sim.press("Fed")
    assert (sim.value("Pic_Fed"), shown_picture(sim, "Fed")) == (1, "off")
    with sim.held("Hold"):
        assert shown_picture(sim, "Fed") == "on"
    assert shown_picture(sim, "Fed") == "off"


def test_a_picture_button_with_a_press_delay_ignores_a_short_press(sim: cs.Simulator) -> None:
    sim.open(project.HELD)
    sim.press("Slow")
    assert (sim.value("Pic_Slow"), shown_picture(sim, "Slow")) == (0, "off")
    with delayed_press(sim, "Slow", "Pic_Slow", 1, 2):
        pass
    assert (sim.value("Pic_Slow"), shown_picture(sim, "Slow")) == (1, "on")


# ---------------------------------------------------------------- the valves


def valve_part(sim: cs.Simulator, name: str, top: float, bottom: float) -> set[cs.Color]:
    """Return the colors in the middle of the valve *name*, from *top* to *bottom* of its height."""
    objects = [o for o in sim.screens[project.VALVES].objects if isinstance(o, StyledObject)]
    (rect,) = [obj.rect for obj in objects if obj.name == name]
    picture, (left, up) = sim.settle(), (project.AT_VALVES[0] + 1, project.AT_VALVES[1] + 1)
    start, end = (up + rect.y + int(rect.height * part) for part in (top, bottom))
    columns = range(left + rect.x + rect.width // 4, left + rect.x + rect.width * 3 // 4)
    return {picture.at(x, y) for x in columns for y in range(start, end)}


def test_a_valve_shows_each_state_of_its_two_switches(sim: cs.Simulator) -> None:
    window = cs.Window(project.VALVES, project.AT_VALVES[0] + 1, project.AT_VALVES[1] + 1)
    opened, closed, between = map(cs.color, project.VALVE_COLORS)
    fault = cs.color(project.VALVE_FAULT)
    sim.open(project.OTHER)
    sim.press("Valves")
    for press, state, color, sure in (
        (None, (0, 0), between, between),
        ("V_Open", (1, 0), opened, opened),
        # Both switches are on. One valve alone cannot tell this from a valve that moves.
        ("V_Closed", (1, 1), between, fault),
        ("V_Open", (0, 1), closed, closed),
        ("V_Closed", (0, 0), between, between),
    ):
        if press:
            sim.press(press, window=window)
        assert (sim.value("V_Open", window), sim.value("V_Closed", window)) == state
        colors = {opened, closed, between, fault}
        assert valve_part(sim, "VA_V_Open", 0.5, 0.85) & colors == {color}, state
        assert valve_part(sim, "Lower", 0.5, 0.85) & colors == {sure}, state
        # The text is dark on a light area, below the lines under the label.
        dark = min(sum(pixel) for pixel in valve_part(sim, "VA_V_Open_2", 0.28, 0.42))
        assert (dark < 200) == (state == (1, 0)), state
    sim.press("Valves")


# ---------------------------------------------------------------- the trend


def line(sim: cs.Simulator, rect: tuple[int, int, int, int]) -> list[int]:
    """Return the heights of the line of the trend at *rect*, from its left to its right edge.

    A height is the distance in pixels from the lower edge. A column without a line is left out.
    """
    left, top, right, bottom = rect
    if is_ea9(sim) and rect == project.SCROLL_RECT:
        top += 68  # Below the buttons.
    picture, wanted = sim.picture(), cs.color(project.LINE_COLOR)
    heights = []
    for x in range(left, right):
        found = [bottom - y for y in range(top, bottom) if picture.at(x, y) == wanted]
        if found:
            heights.append(max(found))
    return heights


def press_in_trend(sim: cs.Simulator, name: str) -> None:
    """Press a button of the trend with buttons. In 6.80, they are above the lines, and can miss a shorter press."""
    sim.tap(sim.program.points[f"trend {name}"], hold=0.4)


def wait_for_points(sim: cs.Simulator, rect: tuple[int, int, int, int], columns: int) -> None:
    """Wait until the line of the trend at *rect* has *columns* columns of pixels.

    The simulator starts to record a few seconds after its window shows.
    """
    sim.wait("The trend has too few points", lambda: len(line(sim, rect)) >= columns, timeout=60)


def wait_for_20(sim: cs.Simulator) -> int:
    """Wait until the whole line of the trend with buttons is at the level 20. Return its height.

    A line at the level 80 is in the upper half, so an old line at that level does not count.
    """
    left, top, right, bottom = project.SCROLL_RECT

    def is_level() -> bool:
        heights = line(sim, project.SCROLL_RECT)
        full = len(heights) >= 0.8 * (right - left)
        return full and len(set(heights)) == 1 and heights[0] < (bottom - top) / 2

    sim.wait("The line of the trend is not at 20", is_level, timeout=30)
    return line(sim, project.SCROLL_RECT)[-1]


def test_a_trend_records_while_another_screen_is_shown(sim: cs.Simulator) -> None:
    sim.open(project.TREND)
    sim.press("Level 20")
    wait_for_points(sim, project.TREND_RECT, 1)
    time.sleep(4)
    low = line(sim, project.TREND_RECT)[-1]
    sim.open(project.OTHER)
    sim.press("Level 80")
    time.sleep(6)
    sim.press("Level 20")
    time.sleep(3)
    sim.open(project.TREND)
    time.sleep(1)
    heights = line(sim, project.TREND_RECT)
    assert heights[-1] == low
    assert max(heights) > 1.4 * low  # The 80 from the time on the other screen.


def test_a_dragged_trend_does_not_follow_the_present(sim: cs.Simulator) -> None:
    sim.open(project.TREND)
    sim.press("Level 20")
    wait_for_points(sim, project.TREND_RECT, 60)
    low = wait_for_20(sim)
    if is_ea9(sim):
        # Only a button goes back there. When the memory of the trend is full, each new point moves the past on. So this
        # starts with an empty memory.
        press_in_trend(sim, "clear")
        time.sleep(16)
        press_in_trend(sim, "older")
        sim.press("Level 80")
        time.sleep(9)
        assert set(line(sim, project.SCROLL_RECT)) == {low}
        press_in_trend(sim, "newest")
        assert line(sim, project.SCROLL_RECT)[-1] > 1.4 * low
        return
    for left, top, right, bottom in (project.TREND_RECT, project.SCROLL_RECT):
        middle = (top + bottom) // 2
        sim.drag((left + 30, middle), (right - 30, middle))
    dragged = line(sim, project.SCROLL_RECT)
    sim.press("Level 80")
    time.sleep(4)
    assert line(sim, project.SCROLL_RECT) == dragged
    press_in_trend(sim, "newest")
    assert line(sim, project.SCROLL_RECT)[-1] > 1.4 * low
    # The other trend keeps the points of 15 seconds. When the dragged time is older than that, it is
    # empty, also after the operator has left the screen.
    time.sleep(17)
    sim.open(project.OTHER)
    sim.open(project.TREND)
    time.sleep(1)
    assert line(sim, project.SCROLL_RECT)
    assert line(sim, project.TREND_RECT) == []


def test_a_finger_does_not_drag_the_lines_of_a_trend_of_an_ea9_panel(sim: cs.Simulator) -> None:
    if not is_ea9(sim):
        pytest.skip("In 9.03, a finger drags them.")
    sim.open(project.TREND)
    sim.press("Level 20")
    low = wait_for_20(sim)
    for left, top, right, bottom in (project.TREND_RECT, project.SCROLL_RECT):
        middle = (top + bottom) // 2
        sim.drag((left + 30, middle), (right - 30, middle))
    sim.press("Level 80")
    time.sleep(3)
    for rect in (project.TREND_RECT, project.SCROLL_RECT):
        assert line(sim, rect)[-1] > 1.4 * low, rect


def test_pause_stops_only_the_picture_of_a_trend(sim: cs.Simulator) -> None:
    sim.open(project.TREND)
    sim.press("Level 20")
    low = wait_for_20(sim)
    if is_ea9(sim):  # With a full memory, each new point moves the past on.
        press_in_trend(sim, "clear")
        time.sleep(16)
    press_in_trend(sim, "pause")
    paused = line(sim, project.SCROLL_RECT)
    sim.press("Level 80")
    time.sleep(4)
    assert line(sim, project.SCROLL_RECT) == paused
    sim.press("Level 20")
    time.sleep(2 if is_ea9(sim) else 3)
    press_in_trend(sim, "pause")
    if is_ea9(
        sim
    ):  # There, the picture stays in the past until somebody presses the button for the newest point.
        time.sleep(2)
        assert line(sim, project.SCROLL_RECT) == paused
        press_in_trend(sim, "newest")
    time.sleep(1)
    heights = line(sim, project.SCROLL_RECT)
    assert heights[-1] == low
    assert max(heights) > 1.4 * low  # The 80 from the time of the pause.


def test_stop_leaves_a_gap_and_clear_removes_the_line(sim: cs.Simulator) -> None:
    sim.open(project.TREND)
    sim.press("Level 20")
    low = wait_for_20(sim)
    press_in_trend(sim, "stop")
    sim.press("Level 80")
    time.sleep(4)
    sim.press("Level 20")
    press_in_trend(sim, "stop")
    time.sleep(3)
    assert max(line(sim, project.SCROLL_RECT)) == low  # The trend did not record the 80.
    whole = len(line(sim, project.SCROLL_RECT))
    press_in_trend(sim, "clear")
    time.sleep(2)
    assert len(line(sim, project.SCROLL_RECT)) < whole / 2


def test_a_trend_draws_a_number_that_only_an_unsigned_tag_can_hold(sim: cs.Simulator) -> None:
    sim.open(project.TREND)
    sim.press("Level 80")
    time.sleep(3)
    heights = line(sim, project.LARGE_RECT)
    room = project.LARGE_RECT[3] - project.LARGE_RECT[1] - 20  # Without the label.
    assert heights
    assert heights[-1] == pytest.approx(0.8 * room, abs=6)


@pytest.fixture
def controlled(sim: cs.Simulator) -> Generator[cs.Simulator]:
    """Open the window with the two trends that a tag controls, with a level that is not on the axis."""
    sim.open(project.TREND)
    sim.press("Level 80")
    sim.press("Tags")
    yield sim
    sim.press("Close T", window=T)


def length(sim: cs.Simulator, rect: tuple[int, int, int, int]) -> int:
    """Return how many columns of pixels the line of a trend in the window T has."""
    left, top, right, bottom = rect
    return len(line(sim, (left + T.x, top + T.y, right + T.x, bottom + T.y)))


def test_a_trigger_tag_adds_a_point_only_when_it_turns_on(controlled: cs.Simulator) -> None:
    lengths = []
    for _ in range(6):
        controlled.press("Add", window=T)
        time.sleep(1.2)
        lengths.append(length(controlled, project.EVENT_RECT))
    # The tag is on after the first press, off after the second, and so on. One point draws no line.
    assert lengths[0] == lengths[1] == 0
    assert 0 < lengths[2] == lengths[3] < lengths[4] == lengths[5]
    time.sleep(3)
    assert length(controlled, project.EVENT_RECT) == lengths[5]


def test_a_trend_with_a_record_tag_records_only_while_the_tag_is_on(
    controlled: cs.Simulator,
) -> None:
    sim, rect = controlled, project.TIMED_RECT
    time.sleep(4)
    assert length(sim, rect) == 0
    sim.press("On", window=T)
    sim.wait("The trend does not record", lambda: length(sim, rect) > 20, timeout=15)
    sim.press("Clear", window=T)
    time.sleep(1.5)
    cleared = length(sim, rect)
    assert cleared <= 20
    # The bit of the clear tag stays on, and the trend records all the same.
    sim.wait("The trend does not record", lambda: length(sim, rect) > 60, timeout=20)
    sim.press("On", window=T)
    time.sleep(1.5)
    stopped = length(sim, rect)
    time.sleep(3)
    assert length(sim, rect) == stopped
    # A clear while the recording is stopped counts too. The old line can stay in view until the
    # recording goes on.
    for name in ("Clear", "Clear", "On"):  # The clear tag turns off and on.
        sim.press(name, window=T)
    time.sleep(1.5)
    assert length(sim, rect) < stopped / 2


# ---------------------------------------------------------------- alarms

LAST_ROW = 205  # The middle of the last row of an alarm list. The scroll bar is below it.
EVERY, ACTIVE, ENDED, CONFIRMED, UNCONFIRMED = (project.ALARMS + shown for shown in AlarmFilter)
PAST = project.OTHER


def alarms(sim: cs.Simulator, screen: int) -> list[tuple[int, bool]]:
    """Open *screen* and return the rows of its alarm list, from the top.

    A row is the number of its alarm, and whether it has the green check mark of a confirmed alarm.
    """
    sim.open(screen)
    return shown_alarms(sim)


def shown_alarms(sim: cs.Simulator) -> list[tuple[int, bool]]:
    picture, found = sim.settle(), []
    last, letters = (258, 52) if is_ea9(sim) else (204, 45)
    for y in range(
        sim.program.points["alarms first row"][1], LAST_ROW + 1, sim.program.alarm_height
    ):
        texts = [[picture.at(x, row) for x in range(40, last)] for row in range(y - 3, y + 4)]
        ((back, _),) = Counter(at for text in texts for at in text).most_common(1)
        width = 0
        for column in range(last - 40):
            # In 6.80, a long text covers the next column. A shorter one leaves a gap before the date there.
            if column < width + 8 and any(text[column] != back for text in texts):
                width = column + 1
        if not width:
            break
        icon = [picture.at(x, row) for x in range(18, 35) for row in range(y - 6, y + 7)]
        checked = any(green > red + 60 and green > blue + 60 for red, green, blue in icon)
        # Each alarm has 4 letters more than the one before. The list of 9.03 cuts off the last ones.
        found.append((round(width / letters), checked))
    return found


def confirm(sim: cs.Simulator, screen: int, row: int) -> None:
    x, y = sim.program.points["alarms first row"]
    sim.open(screen)
    sim.tap((x, y + row * sim.program.alarm_height))
    sim.tap(sim.program.points["alarms Confirm"])


def rows(confirmed: str, *numbers: int) -> list[tuple[int, bool]]:
    """Return what `alarms` returns if the list has *numbers*, and those in *confirmed* are."""
    return [(number, str(number) in confirmed) for number in numbers]


def test_the_alarm_lists_of_a_project(sim: cs.Simulator) -> None:
    sim.open(ACTIVE)
    for number in "1234":
        sim.press(number)
        time.sleep(1.1)  # The time of an alarm has whole seconds.
    # Every list has the newest alarm at the top. The name of the column turns that around, in 9.03 only until
    # the screen opens again.
    for screen, header in (
        (ACTIVE, sim.program.points["alarms Activated"]),
        (PAST, sim.program.points["past Activated"]),
    ):
        assert alarms(sim, screen) == rows("", 4, 3, 2, 1)
        sim.tap(header)
        assert shown_alarms(sim) == rows("", 1, 2, 3, 4)
        sim.open(EVERY)
        if is_ea9(sim):  # There, the order stays, also when the screen opens again.
            assert alarms(sim, screen) == rows("", 1, 2, 3, 4)
            sim.tap(header)
        assert alarms(sim, screen) == rows("", 4, 3, 2, 1)

    if is_ea9(sim):
        # There, all lists share their confirmations.
        confirm(sim, ACTIVE, 2)
        for screen in (ACTIVE, EVERY):
            assert alarms(sim, screen) == rows("2", 4, 3, 2, 1)
        assert alarms(sim, CONFIRMED) == rows("2", 2)
        assert alarms(sim, UNCONFIRMED) == rows("", 4, 3, 1)
        # The past alarms have a row for each thing that happened.
        assert alarms(sim, PAST) == [(2, True), *rows("", 4, 3, 2, 1)]
        confirm(sim, EVERY, 0)
        assert alarms(sim, ACTIVE) == rows("24", 4, 3, 2, 1)
        sim.press("2")
        sim.press("4")
        assert alarms(sim, ACTIVE) == rows("", 3, 1)
        assert alarms(sim, ENDED) == rows("24", 4, 2)
        assert alarms(sim, CONFIRMED) == rows("24", 4, 2)
        confirm(sim, UNCONFIRMED, 0)
        assert alarms(sim, ACTIVE) == rows("3", 3, 1)
        return

    # The other lists do not learn about a confirmation in the list of active alarms.
    confirm(sim, ACTIVE, 2)
    assert alarms(sim, ACTIVE) == rows("2", 4, 3, 2, 1)
    assert alarms(sim, CONFIRMED) == []
    for screen in (EVERY, UNCONFIRMED, PAST):
        assert alarms(sim, screen) == rows("", 4, 3, 2, 1)

    # All others share their confirmations, and the list of active alarms does not show them.
    confirm(sim, EVERY, 0)
    assert alarms(sim, CONFIRMED) == rows("4", 4)
    # The past alarms have a row for each thing that happened.
    assert alarms(sim, PAST) == [(4, True), *rows("", 4, 3, 2, 1)]
    confirm(sim, PAST, 2)
    assert alarms(sim, EVERY) == rows("34", 4, 3, 2, 1)
    assert alarms(sim, ACTIVE) == rows("2", 4, 3, 2, 1)

    # An alarm that ends leaves the list of active alarms, also if it was confirmed there.
    sim.press("2")
    sim.press("4")
    assert alarms(sim, ACTIVE) == rows("", 3, 1)
    assert alarms(sim, ENDED) == rows("4", 4, 2)
    assert alarms(sim, CONFIRMED) == rows("34", 4, 3)
    assert alarms(sim, UNCONFIRMED) == rows("", 2, 1)
    confirm(sim, UNCONFIRMED, 0)
    assert alarms(sim, UNCONFIRMED) == rows("", 1)
    assert alarms(sim, EVERY) == rows("234", 4, 3, 2, 1)


# ---------------------------------------------------------------- the docstrings of pycmore


def test_the_limits_of_an_entry_with_decimals_are_what_the_operator_sees(sim: cs.Simulator) -> None:
    # The file has the limits 0 and 1000, because C-more compares the number in the tag.
    sim.open(project.LIMITS)
    assert sim.type("0 to 100", "50.0")
    assert sim.value("Percent") == 500
    assert sim.type("0 to 100", "100.0")
    assert sim.value("Percent") == 1000
    assert not sim.type("0 to 100", "100.1")
    assert sim.value("Percent") == 1000


def drag_slider(sim: cs.Simulator, start: cs.Point, end: cs.Point) -> None:
    """Move a finger from *start* past the end of the track of a slider.

    The simulator of 6.80 ignores the finger past the end. The slider keeps the last number before that, so only a slow
    finger gets to the limit.
    """
    way = max(abs(a - b) for a, b in zip(start, end, strict=True))
    sim.drag(start, end, steps=way if is_ea9(sim) else 12)


def test_a_slider_with_decimals_writes_its_highest_limit_at_its_end(sim: cs.Simulator) -> None:
    sim.open(project.LIMITS)
    assert sim.value("Slide") == 0
    # The finger goes from the handle past the end of the track. In 6.80, the track is lower than in the preview.
    start, end = (sim.program.points[f"slider {name}"] for name in ("start", "end"))
    if is_ea9(sim):
        sim.drag(start, end)
        assert (
            sim.value("Slide") is None
        )  # Neither 0 nor 1000, but the last number before the finger left the track.
    drag_slider(sim, start, end)
    assert sim.value("Slide") == 1000


def test_a_thumbwheel_with_too_few_wheels_loses_the_first_digit(sim: cs.Simulator) -> None:
    enter = sim.program.points["wheels Enter"]
    sim.open(project.NUMBER)
    sim.press("Set")
    sim.press("Four")
    sim.tap(enter)
    assert sim.value("Wheel") == 12345
    sim.press("Four")
    sim.tap(sim.program.points["wheels last +"])
    sim.tap(enter)
    assert sim.value("Wheel") == 2346


def test_an_up_down_stops_at_the_end_of_the_data_type(sim: cs.Simulator) -> None:
    sim.open(project.NUMBER)
    sim.press("Set")
    assert (sim.value("Step_Up"), sim.value("Step_Down")) == (32765, -32765)
    for _ in range(2):
        sim.press("Up", part=(0.25, 0.7))
        sim.press("Down", part=(0.75, 0.7))
        assert (sim.value("Step_Up"), sim.value("Step_Down")) == (32767, -32768)


def test_an_up_down_with_one_button_adds_without_operation(sim: cs.Simulator) -> None:
    sim.open(project.HELD)
    assert sim.value("One_Step") == 0
    sim.press("One", part=(0.5, 0.7))
    assert sim.value("One_Step") == 10


def test_a_selector_writes_one_bit_for_each_button(sim: cs.Simulator) -> None:
    sim.open(project.NUMBER)
    for button, number in enumerate((1, 2, 4, 8)):
        sim.press("Mode", part=((button + 0.5) / 4, 0.7))
        assert sim.value("Mode") == number


def test_a_recipe_button_writes_each_type_of_value(sim: cs.Simulator) -> None:
    sim.open(project.BUTTONS)
    sim.press("Only Tea")
    for text, bit, whole, number in (("First", 1, -5, "12.5"), ("Then", 0, 7, "-2.5")):
        sim.press(text)
        assert (sim.value("Recipe_Bit"), sim.value("Recipe_Int")) == (bit, whole)
        assert sim.type("Type", number)
        assert sim.pixels("Recipe_Float") == sim.pixels("Same_Float")
        # A short text replaces the longer one of the first button.
        assert (sim.pixels("Words") == sim.pixels("Same_Words")) == (text == "Then")


def test_the_area_behind_a_screen_list_blinks(sim: cs.Simulator) -> None:
    sim.open(project.LIMITS)
    x, y = sim.place("SS", (0, 0.5))
    colors = {sim.picture().at(x + 1, y) for _ in range(20) if time.sleep(0.1) is None}
    assert len(colors) == (1 if is_ea9(sim) else 2)


# ---------------------------------------------------------------- the numbers of a scale


def edges(sim: cs.Simulator, name: str) -> tuple[int, int, int, int]:
    """Return the left, top, right and bottom edge of the object *name*."""
    assert sim.shown is not None
    objects = [obj for obj in sim.screens[sim.shown].objects if isinstance(obj, StyledObject)]
    (rect,) = [obj.rect for obj in objects if obj.name == name]
    return rect.x, rect.y, rect.right, rect.bottom


def is_dark(color: cs.Color) -> bool:
    return max(color) < 70


def shown_by_gauge(sim: cs.Simulator, name: str) -> tuple[list[float], cs.Color]:
    """Return where the needle of the gauge *name* points, and the color behind its digits.

    The needle points at 0 at the start of the scale, and at 1 at its end.
    """
    left, top, right, _ = edges(sim, name)
    down, radius, digits = (161, 42, (-25, 132)) if is_ea9(sim) else (156, 45, (0, 124))
    x, y, picture = (left + right) // 2, top + down, sim.settle()
    found = []
    for part in (0, 0.2, 0.5, 0.8, 1):
        angle = math.pi * (1 - part)
        column = round(x + radius * math.cos(angle))
        line = round(y - radius * math.sin(angle))
        near = [picture.at(column + n % 3 - 1, line + n // 3 - 1) for n in range(9)]
        if any(map(is_dark, near)):
            found.append(part)
    return found, picture.at(x + digits[0], top + digits[1])


def test_the_zones_of_a_gauge_with_decimals_are_what_the_operator_sees(sim: cs.Simulator) -> None:
    run, warning, fault = (PLANT_LIGHT.colors(role).back for role in project.ZONES)
    sim.open(project.GAUGES)
    # Each number changes the needle or the color, so a press that is lost does not pass.
    for number, part, color in (
        (20.1, 0.2, run),
        (-5, 0, _NORMAL_COLOR),
        (19.9, 0.2, _NORMAL_COLOR),
        (0, 0, _NORMAL_COLOR),
        (50, 0.5, warning),
        (105, 1, fault),
        (79.9, 0.8, warning),
        (80, 0.8, fault),
    ):
        sim.press(f"{number}")
        for tag in ("Tenths", "Float"):
            assert shown_by_gauge(sim, tag) == ([part], cs.color(color)), (number, tag)


def test_a_bar_with_decimals_is_as_long_as_its_number(sim: cs.Simulator) -> None:
    sim.open(project.BARS)
    # The inside of the bars. In 6.80, they have a line around them.
    if is_ea9(sim):
        first, last, wide, rows, high_pixels, base = 34, 195, 161, range(33, 135), 1.03, 134
    else:
        first, last, wide, rows, high_pixels, base = 24, 224, 180, range(24, 142), 1.05, 139
    # The bar From 25 has black from 25.0 to its number. Each number changes the bars, so a press that is
    # lost does not pass.
    for number, part, high, low in (
        (-60, 0, 25, -50),
        (-25, 0.25, 25, -25),
        (-50, 0, 25, -50),
        (50, 1, 50, 25),
        (0, 0.5, 25, 0),
        (60, 1, 50, 25),
    ):
        sim.press(f"{number}")
        picture = sim.settle()
        left, top, *_ = edges(sim, "Right")
        across = [x for x in range(first, last) if is_dark(picture.at(left + x, top + 100))]
        assert len(across) == pytest.approx(wide * part, abs=2), number
        assert not across or across[0] == first  # It grows to the right.
        for name, ends in (("Up", (-50 + 100 * part, -50)), ("From 25", (high, low))):
            left, top, *_ = edges(sim, name)
            column = [y for y in rows if is_dark(picture.at(left + 70, top + y))]
            # -50 is at the lower end of the scale.
            high_part = high_pixels * (ends[0] - ends[1])
            assert len(column) == pytest.approx(high_part, abs=2), (name, number)
            if column:
                lowest = base - high_pixels * (ends[1] + 50)
                assert column[-1] == pytest.approx(lowest, abs=2), name


def test_a_slider_with_decimals_writes_both_limits(sim: cs.Simulator) -> None:
    sim.open(project.SLIDERS)
    left, top, _, _ = edges(sim, "Right")
    x, y = left + 114, top + 95
    upright, middle = edges(sim, "Up")[0] + 73, edges(sim, "Up")[1] + 83
    # Each drag starts at the handle, so it also shows that 0.0 is in the middle of the scale.
    for tag, start, high, low in (
        ("Slide_Right", (x, y), (x + 116, y), (x - 116, y)),
        ("Slide_Up", (upright, middle), (upright, middle - 70), (upright, middle + 70)),
    ):
        for end, number in ((high, 500), (low, -500)):
            sim.press("Middle")
            assert sim.value(tag) == 0
            drag_slider(sim, start, end)
            assert sim.value(tag) == number


def test_a_trend_has_the_limits_and_the_minutes_of_its_call(sim: cs.Simulator) -> None:
    # Of the graph without its buttons and without the line under its label.
    rect = left, top, right, bottom = (48, 140, 468, 226) if is_ea9(sim) else (40, 95, 476, 200)
    sim.open(project.HALF)
    picture = sim.settle()
    white = [y for y in range(top, bottom) if picture.at(300, y) == cs.WHITE]
    base, room = bottom - max(white), max(white) - min(white) + 1  # The upper edge is a gray line.
    assert room > 75
    # The trend has only the number 0 before the 505. If its scale followed the numbers, 505 would be at
    # the upper edge of the plot, and not at half its height.
    for number in (505, 0, 1000):
        start = time.monotonic()
        sim.press(f"{number}")
        time.sleep(2)
        height = line(sim, rect)[-1]
        assert height == pytest.approx(base + room * number / 1000, abs=3), number
    time.sleep(max(0, 10 - (time.monotonic() - start)))
    graph, seconds = line(sim, rect), time.monotonic() - start
    # The panel reads the tag once a second, so the line can be a little shorter or longer.
    assert graph.count(height) / (420 if is_ea9(sim) else 430) == pytest.approx(
        seconds / 60, abs=0.04
    )


# ---------------------------------------------------------------- entries


def test_an_entry_accepts_the_numbers_of_its_limits_and_no_other(sim: cs.Simulator) -> None:
    sim.open(project.ENTRIES)
    for text, tag, number, result in (
        ("-20 to 20", "Below_0", "-20.0", -200),
        ("-20 to 20", "Below_0", "-20.1", None),
        ("-20 to 20", "Below_0", "20.0", 200),
        ("-20 to 20", "Below_0", "20.1", None),
        ("To 60000", "Unsigned", "60000", 60_000),
        ("To 60000", "Unsigned", "60001", None),
        ("To 4 billion", "Long", "4000000000", 4_000_000_000),
        ("To 4 billion", "Long", "4000000001", None),
        # The limits of an entry with scaling are those of the scaled number.
        ("Scaled", "Scaled", "100", 1000),
        ("Scaled", "Scaled", "101", None),
        ("Tenths", "Scaled_Tenths", "50.0", 1000),
        ("Tenths", "Scaled_Tenths", "100.0", 2000),
        ("Tenths", "Scaled_Tenths", "100.1", None),
    ):
        before = sim.value(tag)
        assert sim.type(text, number) == (result is not None), (text, number)
        assert sim.value(tag) == (before if result is None else result), (text, number)


def test_an_entry_with_a_floating_point_tag_accepts_its_limits(sim: cs.Simulator) -> None:
    sim.open(project.ENTRIES)
    for limit, outside in (("99.5", "99.6"), ("-5", "-5.1")):
        sim.press(limit)
        assert sim.type("-5 to 99.5", limit)
        assert not sim.type("-5 to 99.5", outside)
        assert sim.pixels("Decimal") == sim.pixels("Same_Decimal")


# ---------------------------------------------------------------- visible=


def test_an_object_shows_while_its_comparison_is_true(sim: cs.Simulator) -> None:
    sim.open(project.CONDITIONS)
    on, off = {"on", "bit == 1", "bit != 0", "bit > 0"}, {"bit == 0", "bit != 1", "bit < 1"}
    names = {
        f"{tag} {comparison}" for tag in project.COMPARED for comparison in project.COMPARISONS
    }
    places = {name: middle_of(sim, name) for name in names | on | off}
    for text, true, bits, shown in (
        ("Below", {"!=", "<", "<="}, off, "Words"),
        ("Same", {"==", "<=", ">="}, off, "Number"),
        ("Above", {"!=", ">", ">="}, on, "Lamp"),
    ):
        sim.press(text)
        picture, green = sim.settle(), cs.color(project.GREEN)
        found = {name for name, place in places.items() if picture.at(*place) == green}
        assert found == bits | {f"{tag} {each}" for tag in project.COMPARED for each in true}, text
        # An empty place has one color.
        found = {name for name in ("Words", "Number", "Lamp") if inks(sim, name)}
        assert found == {shown}


def middle_of(sim: cs.Simulator, name: str) -> tuple[int, int]:
    left, top, right, bottom = edges(sim, name)
    return (left + right) // 2, (top + bottom) // 2


def inks(sim: cs.Simulator, name: str) -> int:
    """Return how many pixels of the lower half of *name* differ from the one at the left in their row."""
    left, top, right, bottom = edges(sim, name)
    picture = sim.settle()
    found = 0
    for y in range((top + bottom) // 2, bottom - 8):
        back = sum(picture.at(left + 5, y))
        found += sum(abs(sum(picture.at(x, y)) - back) > 90 for x in range(left + 5, right - 5))
    return found


# ---------------------------------------------------------------- buttons, switches and selectors


def wait_for_value(sim: cs.Simulator, tag: str, number: float, timeout: float) -> None:
    sim.wait(f"{tag} did not get {number}", lambda: sim.value(tag) == number, timeout)


def test_the_action_of_a_button_changes_its_tag(sim: cs.Simulator) -> None:
    """The panel does not show that it received a press which changes no tag.

    So the test presses three times on Set while the bit is on, and on Clear while it is off. A panel that
    changes the bit back passes only if it receives none of the three.
    """
    sim.open(project.PRESSES)
    assert sim.value("Off_Held") == 0  # No one has pressed the button yet.
    for _ in range(2):
        with sim.held("Off"):
            assert sim.value("Off_Held") == 0
        assert sim.value("Off_Held") == 1
    for text, state in (("Set", 1), ("Clear", 0)):
        for _ in range(4):
            sim.press(text)
            assert sim.value("Set_Bit") == state


@contextmanager
def delayed_press(
    sim: cs.Simulator,
    text: str,
    tag: str,
    state: int,
    delay: float,
    part: tuple[float, float] = (0.5, 0.5),
) -> Generator[None]:
    """Hold *text* until *tag* is *state*, and check that this takes *delay* seconds.

    The finger stays on the panel during the ``with`` block. A press of 3/4 of the delay comes first, and it
    must do nothing. The panel does not show that it received this press, so the press alone would prove
    nothing. To read a tag once can take more than half a second, so *delay* must be at least 2. A momentary
    button turns its tag off again after the short press. It needs 3, because only the time shows a fault.
    """
    assert sim.value(tag) == 1 - state, tag
    sim.press(text, part=part, hold=0.75 * delay)
    assert sim.value(tag) == 1 - state, tag
    with sim.held(text, part):
        start = time.monotonic()
        wait_for_value(sim, tag, state, 3 * delay)
        seconds = time.monotonic() - start
        assert delay < seconds < 1.75 * delay, tag
        yield


def test_a_press_that_is_shorter_than_press_delay_does_nothing(sim: cs.Simulator) -> None:
    sim.open(project.PRESSES)
    middle = 0.5, 0.5
    for text, part, tag, delay, after in (
        ("Slow", middle, "Slow_Bit", 3, 0),
        ("Long", middle, "Long_Bit", 3, 1),
        ("Slow select", (0.25, 0.7), "Slow_A", 2, 1),
        ("Slow select", (0.75, 0.7), "Slow_B", 2, 1),
    ):
        with delayed_press(sim, text, tag, 1, delay, part):
            pass
        assert sim.value(tag) == after, tag
    assert sim.value("Slow_A") == 0  # The press on B turned it off.


def test_a_delayed_switch_and_a_delayed_button_with_a_lamp_work_once(sim: cs.Simulator) -> None:
    """The switch changes the tag of the lamp, and the button changes another tag.

    In the second round, the tag of the button is on while its lamp is off.
    """
    sim.open(project.LANGUAGES)
    for state in (1, 0):
        for text, tag, delay in (("Slow", "Slow_Lit", 2), ("Command", "Slow_Command", 3)):
            with delayed_press(sim, text, tag, state, delay):
                # The finger stays for the delay once more. A second change would show here.
                time.sleep(delay + 0.5)
                assert sim.value(tag) == state, tag
                assert (inks(sim, "Command") > 50) == bool(state), tag  # MMM for on, and I for off.
            assert sim.value(tag) == state, tag
            assert (inks(sim, "Command") > 50) == bool(state), tag


def test_release_delay_keeps_the_bit_on_after_the_press(sim: cs.Simulator) -> None:
    sim.open(project.PRESSES)
    with sim.held("Late"):
        assert sim.value("Late_Bit") == 1
        start = time.monotonic()
    # On a slow PC, this fails if the bit is off already. It never passes without a delay.
    assert sim.value("Late_Bit") == 1
    sim.wait("The bit stayed on", lambda: sim.value("Late_Bit") == 0, 6)
    assert time.monotonic() - start > 1.2


def test_a_button_with_a_lamp_writes_one_bit_and_shows_another(sim: cs.Simulator) -> None:
    sim.open(project.PRESSES)
    texts = {}
    for text, state in (("Clear", 0), ("Set", 1)):
        sim.press(text)
        with sim.held("Command"):
            assert (sim.value("Command"), sim.value("Set_Bit")) == (1, state)
        assert (sim.value("Command"), sim.value("Set_Bit")) == (0, state)
        # MMM is the text for on, and I the text for off.
        texts[state] = [inks(sim, name) for name in ("Command", "Lamp", "Button")]
        for name in ("Command", "Lamp"):
            left, _, _, bottom = edges(sim, name)
            red, green, _ = sim.settle().at(left + 5, bottom - 20)
            assert (red > 2 * green) == bool(state)
    assert all(on > 2 * off for on, off in zip(texts[1], texts[0], strict=True)), texts


def test_a_switch_points_at_its_state(sim: cs.Simulator) -> None:
    sim.open(project.PRESSES)
    for state in (0, 1, 0):
        assert (sim.value("Turned"), sim.value("Lever")) == (state, state)
        picture = sim.settle()
        # The knob points at the text at its left for off, and the brightest pixels are at its tip.
        left, top, right, _ = edges(sim, "Switch")
        x = (left + right) // 2
        points = [(across, y) for across in range(-26, 27) for y in range(top + 45, top + 60)]
        brightest = max(points, key=lambda point: sum(picture.at(x + point[0], point[1])))
        assert (brightest[0] > 0) == bool(state)
        # The lever covers the lower half of its slot for off, and the upper half for on.
        left, top, right, _ = edges(sim, "Lever")
        x = (left + right) // 2
        slot = [y for y in range(44, 72) if is_dark(picture.at(x, top + y))]
        assert (min(slot) > 55) == bool(state)
        sim.press("Switch")
        sim.press("Lever")
    sim.press("Switch")
    sim.press("Lever")


def test_a_selector_with_tags_turns_one_on_and_the_others_off(sim: cs.Simulator) -> None:
    """The panel does not show that it received a press on the button that is on already.

    So the test presses that button three times. A panel that turns its tag off passes only if it receives
    none of the three.
    """
    sim.open(project.PRESSES)
    tags = "Sel_A", "Sel_B", "Sel_C"
    assert [sim.value(tag) for tag in tags] == [0, 0, 0]
    left, top, right, _ = edges(sim, "SE_Sel_A")
    for chosen in (0, 1, 2, 2, 2, 2, 0):
        sim.press("Select", part=((chosen + 0.5) / 3, 0.7))
        assert [sim.value(tag) for tag in tags] == [n == chosen for n in range(3)]
        corners = [left + 8 + n * (right - left) // 3 for n in range(3)]
        picture = sim.settle()
        assert [is_dark(picture.at(x, top + 40)) for x in corners] == [
            n == chosen for n in range(3)
        ]


def test_a_selector_with_off_turns_both_tags_off(sim: cs.Simulator) -> None:
    sim.open(project.CHOICES)
    left, top, right, _ = edges(sim, "SE_Tri_Hand")

    def press(button: int) -> None:
        sim.press("Choose", part=((button + 0.5) / 3, 0.7))

    def shown() -> tuple[list[bool], tuple[float | None, float | None]]:
        """Return which buttons are lit, and the two tags."""
        picture = sim.settle()
        lit = [is_dark(picture.at(left + 8 + n * (right - left) // 3, top + 40)) for n in range(3)]
        return lit, (sim.value("Tri_Hand"), sim.value("Tri_Auto"))

    assert shown() == ([True, False, False], (0, 0))
    # A second press on the same button changes nothing.
    for button, tags in ((1, (1, 0)), (1, (1, 0)), (2, (0, 1)), (0, (0, 0)), (0, (0, 0))):
        press(button)
        assert shown() == ([n == button for n in range(3)], tags)
    # The PLC can turn both on. Then a press on Off or on a mode is right again.
    for button, tags in ((0, (0, 0)), (1, (1, 0))):
        sim.press("Both")
        assert shown() == ([False, True, True], (1, 1))
        press(button)
        assert shown() == ([n == button for n in range(3)], tags)
    press(0)


def test_press_delay_also_delays_the_off_of_a_selector(sim: cs.Simulator) -> None:
    sim.open(project.CHOICES)
    # The second button turns its tag on, and the first one, Off, turns it off.
    for button, state in ((1, 1), (0, 0)):
        with delayed_press(sim, "Slowly", "Tri_Slow_A", state, 2, ((button + 0.5) / 3, 0.7)):
            pass
        assert (sim.value("Tri_Slow_A"), sim.value("Tri_Slow_B")) == (state, 0)


def test_an_up_down_stops_at_its_limits_and_at_the_ends_of_an_unsigned_tag(
    sim: cs.Simulator,
) -> None:
    sim.open(project.STATES)
    for text, part, ends in (("High", 0.25, (25, 65_535)), ("Low", 0.75, (-3, 0))):
        sim.press(text)
        for (name, tag), end in zip(
            (("Steps", "Steps"), ("Unsigned", "Steps_Unsigned")), ends, strict=True
        ):
            # The number changes again and again during one press. It needs three steps to the end, so the
            # press still works when the number must stay.
            with sim.held(name, (part, 0.7)):
                wait_for_value(sim, tag, end, 10)
                time.sleep(2)
                assert sim.value(tag) == end
            assert sim.value(tag) == end


# ---------------------------------------------------------------- windows that open during a press


def test_a_window_with_a_momentary_button_closes_on_release(sim: cs.Simulator) -> None:
    sim.open(project.HOLDS)
    at = project.AT_HELD[0] + 30, project.AT_HELD[1] + 90
    with sim.held("Look"):
        # In 6.80, a modal window ends the press of the button that opened it, and closes at once.
        stays = not is_ea9(sim)
        time.sleep(0.5)
        assert (sim.settle().at(*at) == cs.color(project.GREEN)) == stays
        assert sim.value("Show_Held") == stays
    assert sim.value("Show_Held") == 0
    assert sim.picture().at(*at) != cs.color(project.GREEN)


def test_a_stop_in_a_window_stops(sim: cs.Simulator) -> None:
    sim.open(project.HOLDS)
    sim.press("Run")
    sim.press("Open")
    assert (sim.value("Pair_Run"), sim.value("Show_Stop")) == (1, 1)
    sim.press("Stop", window=STOP)
    assert (sim.value("Pair_Run"), sim.value("Show_Stop")) == (0, 1)
    sim.press("Close", window=STOP)
    assert sim.value("Show_Stop") == 0


# ---------------------------------------------------------------- texts and pictures


def test_an_operator_types_a_text(sim: cs.Simulator) -> None:
    sim.open(project.TEXTS)
    sim.press("AB12" if is_ea9(sim) else "ab12")  # The keypad of 6.80 writes capital letters.
    sim.press("Typed")
    for key in ("a", "b", "1", "2", "Enter"):
        sim.tap(sim.program.points[f"letters {key}"])
    assert inks(sim, "Shows Same_Typed") > 0
    assert sim.pixels("Shows Typed") == sim.pixels("Shows Same_Typed")


def test_what_a_text_a_message_and_a_number_show_if_they_do_not_fit(sim: cs.Simulator) -> None:
    sim.open(project.TEXTS)
    texts, messages, wholes, floats = {}, {}, {}, {}
    # They have the numbers 1234, 2345, 12345, 13456 and 23456.
    for n in ("1", "2", "3", "0", "ab12"):
        sim.press(n)
        assert inks(sim, "Digits") and inks(sim, "Digits_Float")
        wholes[n], floats[n] = sim.pixels("Digits"), sim.pixels("Digits_Float")
        texts[n], messages[n] = sim.pixels("Long"), (inks(sim, "Message"), sim.pixels("Message"))
    # The texts 1 and 2 differ only in their last word, and 3 in its first letter.
    assert texts["1"] == texts["2"] != texts["3"]
    # Message 2 is longer than message 1. The project has no message 3, and the panel says so.
    assert 0 < messages["1"][0] < messages["2"][0]
    assert messages["3"][0] > 0
    assert messages["3"][1] != messages["2"][1]
    assert messages["0"][0] == 0
    if is_ea9(sim):
        # 6.80 shows only the last 4 digits, so 12345 looks like 2345, and 13456 like 23456.
        assert wholes["1"] != wholes["2"] == wholes["3"] != wholes["0"] == wholes["ab12"]
        assert floats == wholes
        return
    # Each whole number with 5 digits shows as ####, so all of them look the same.
    assert wholes["1"] != wholes["2"] != wholes["3"] == wholes["0"] == wholes["ab12"]
    # 12345 and 13456 show as 1e+04, and 23456 as 2e+04.
    assert wholes["3"] != floats["3"] == floats["0"] != floats["ab12"]
    assert floats["ab12"] != wholes["ab12"]


def test_a_text_display_shows_the_text_of_a_bit_and_of_a_number(sim: cs.Simulator) -> None:
    sim.open(project.CHOICES)
    sim.press("Choose", part=(0.5 / 3, 0.7))
    off = inks(sim, "Bit")
    sim.press("Choose", part=(1.5 / 3, 0.7))
    assert 0 < 2 * inks(sim, "Bit") < off
    sim.press("Choose", part=(0.5 / 3, 0.7))

    words, last, large, colors = {}, {}, {}, {}
    left, _, _, bottom = edges(sim, "Word")
    for n in ("-5", "0", "7", "3"):
        sim.press(n)
        words[n], last[n], large[n] = (inks(sim, name) for name in ("Word", "Last", "Long"))
        colors[n] = sim.settle().at(left + 6, bottom - 20)
    # The texts have 1, 2 and 4 letters, and 3 has none.
    assert 0 < words["-5"] < words["0"] < words["7"]
    assert words["3"] == 0
    # With last_text, the text of the number before stays.
    assert last["3"] == last["7"] > last["0"] > last["-5"] > 0
    # 4000000000 has one letter, and 1 has three.
    assert 0 < 2 * large["7"] < large["0"] == large["3"]
    warning = PLANT_LIGHT.colors("warning").back
    assert [n for n, color in colors.items() if color == cs.color(warning)] == ["7"]


def test_a_picture_with_states_shows_that_of_the_number(sim: cs.Simulator) -> None:
    sim.open(project.STATES)
    on, off = project.PICTURE_ON, project.PICTURE_OFF
    for number, color in ((0, on), (1, None), (2, off), (3, None), (5, on)):
        sim.press(f"{number}")
        found = sim.settle().at(*middle_of(sim, "State"))
        assert (found if found in (on, off) else None) == color
    for color in (off, on, off):
        assert sim.settle().at(*middle_of(sim, "Bit")) == color
        sim.press("Turn")
    sim.press("Turn")


# ---------------------------------------------------------------- the controls of the panel


def pressed_part(sim: cs.Simulator, text: str, button: int) -> tuple[float, float]:
    """Return the middle of the *button* of a `volume` or a `brightness` as a part of the object."""
    (obj,) = [o for o in sim.screens[project.SYSTEM].objects if _label(o) == text]
    assert isinstance(obj, AdjustContrast | VolumeControl)
    box, buttons = obj.pressed_box(obj.rect), obj.BUTTONS
    across = box.x - obj.rect.x + box.width * (button + 0.5) / buttons
    return across / obj.rect.width, (box.y - obj.rect.y + box.height / 2) / obj.rect.height


def _label(obj: object) -> str | None:
    return getattr(getattr(obj, "label", None), "text", None)


def bars(sim: cs.Simulator) -> int:
    """Return how many of the ten bars of the `volume` are tall."""
    (obj,) = [o for o in sim.screens[project.SYSTEM].objects if _label(o) == "Volume"]
    assert isinstance(obj, StyledObject)
    room = obj.pressed_box(obj.rect)
    left, right = obj.rect.x + 6, obj.rect.right - 6
    # A line through the upper part of the bars, above the thin ones.
    y = obj.rect.y + 30
    assert y < room.y
    picture = sim.settle()
    row = [is_dark(picture.at(x, y)) for x in range(left, right)]
    return sum(now and not before for before, now in zip([False, *row], row, strict=False))


def test_the_buttons_of_a_volume_change_its_bars(sim: cs.Simulator) -> None:
    sim.open(project.SYSTEM)
    quieter, mute, louder = (pressed_part(sim, "Volume", n) for n in range(3))
    start = bars(sim)
    assert 1 < start < 10
    sim.press("Volume", part=louder)
    assert bars(sim) == start + 1
    for expected in (start, start - 1):
        sim.press("Volume", part=quieter)
        assert bars(sim) == expected
    sim.press("Volume", part=louder)
    # The bars show that the sound is off.
    before = sim.pixels("VO_Volume")
    sim.press("Volume", part=mute)
    assert sim.pixels("VO_Volume") != before
    sim.press("Volume", part=mute)
    assert sim.pixels("VO_Volume") == before


def test_a_press_on_the_brightness_does_not_change_its_number(sim: cs.Simulator) -> None:
    """The docstring of `brightness` says so. A panel may do something else."""
    sim.open(project.SYSTEM)
    before = sim.pixels("BR_Brightness")
    for n in (0, 1):
        sim.press("Brightness", part=pressed_part(sim, "Brightness", n))
        assert sim.pixels("BR_Brightness") == before


# The squares of a QR code with `project.QR_TEXT`, a number for each row. The highest bit is the square at
# the left. The Python package qrcode 8.3.1 made them, with version 2, error correction L and mask 0. That
# mask is 1 in C-more.
QR_ROWS = [
    33332863, 17069889, 24499037, 24438365, 24399453, 17075777, 33379711, 122112, 31418308, 15228993,
    18122807, 23208834, 23400907, 2734537, 22000999, 9035538, 24029176, 108315, 33393499, 17129753,
    24449529, 24427068, 24474897, 17112410, 33417187,
]  # fmt: skip


def test_a_qr_code_holds_the_text_of_its_call(sim: cs.Simulator) -> None:
    sim.open(project.SYSTEM)
    (rect,) = [o.rect for o in sim.screens[project.SYSTEM].objects if isinstance(o, QR)]
    picture = sim.settle()
    dark = {
        (x, y)
        for x in range(rect.x + 4, rect.right - 4)
        for y in range(rect.y + 4, rect.bottom - 4)
        if is_dark(picture.at(x, y))
    }
    left, top = min(x for x, _ in dark), min(y for _, y in dark)
    side = max(x for x, _ in dark) + 1 - left
    count = len(QR_ROWS)
    assert side % count == 0
    middles = [side // count * n + side // count // 2 for n in range(count)]
    found = [
        int("".join("1" if (left + x, top + y) in dark else "0" for x in middles), 2)
        for y in middles
    ]
    assert found == QR_ROWS


def test_a_language_button_shows_the_translations_on_every_screen(sim: cs.Simulator) -> None:
    sim.open(project.LANGUAGES)
    sim.press("1")
    letter, own = inks(sim, "Translated"), sim.pixels("LG_3")

    def messages() -> tuple[int, int]:
        """Return the pixels of message 1, and those of message 2, which has only language 1."""
        sim.open(project.TEXTS)
        found = []
        for number in ("1", "2"):
            sim.press(number)
            found.append(inks(sim, "Message"))
        sim.open(project.LANGUAGES)
        return found[0], found[1]

    first, second = messages()
    assert letter and first and second
    try:
        for language in (3, 9, 1):
            sim.press(f"{language}")
            # Message 1 has one letter more than the number of the language, so two in language 1.
            expected = pytest.approx((language + 1) / 2 * first, abs=first / 4), second
            assert messages() == expected, language
            # The text has as many letters as the number of its language, also after the other screen.
            shown = inks(sim, "Translated")
            assert shown == pytest.approx(language * letter, abs=letter / 2), language
            # Without a translation, a text stays the same.
            assert sim.pixels("LG_3") == own
    finally:
        sim.open(project.LANGUAGES)
        sim.press("1")


def test_a_round_button_takes_a_touch_in_its_corner(sim: cs.Simulator) -> None:
    """Press outside of the circle, but inside the rectangle of the object."""
    corner = 0.05, 0.05
    sim.open(project.LANGUAGES)
    sim.press("1")
    before = sim.pixels("Translated")
    if not is_ea9(
        sim
    ):  # The project for the EA9 editor has no translations that could show the language.
        sim.press("3", part=corner)
        assert sim.pixels("Translated") != before
        sim.press("1", part=corner)
        assert sim.pixels("Translated") == before
    for text, close in (
        ("Off", sim.place("Command")),
        ("Table", sim.program.points["table close"]),
    ):
        sim.press(text, part=corner)
        # The screen is off, or the table covers it.
        assert sim.pixels("Translated") != before, text
        sim.tap(close)
        assert sim.pixels("Translated") == before, text


def test_the_first_touch_of_a_screen_that_is_off_only_turns_it_on(sim: cs.Simulator) -> None:
    sim.open(project.SYSTEM)
    assert sim.value("Under") == 0
    under = sim.place("Under")
    before = sim.pixels("SY_Off")
    sim.press("Off")
    assert sim.pixels("SY_Off") != before
    sim.tap(under)
    assert sim.pixels("SY_Off") == before
    assert sim.value("Under") == 0
    sim.tap(under)
    assert sim.value("Under") == 1
    sim.tap(under)
