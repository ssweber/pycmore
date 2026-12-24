"""Live tests of what an operator sees and does, in the simulator of C-more 9.03.

One session runs the project of `tests/simulator_project.py` for a CM5-T4W. The tests run only with
``PYCMORE_LIVE=1``. The tests of the first section repeat what was seen on a CM5-T4W on 2026-12-23.
Everything else was only seen in the simulator.

A test is here if a press or a value could mean something else on the panel than in the file, or if a
docstring of pycmore says what it checks. Do not test C-more's own keypad, scrolling or storage for their
own sake. Section 6 of ``docs/research/adding-an-object.md`` says what
to test for a new object.
"""

from __future__ import annotations

import shutil
import sys
import time
from collections.abc import Generator
from pathlib import Path

import pytest

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import cmore_runner as cr  # noqa: E402
import cmore_simulator as cs  # noqa: E402

from pycmore.ea9.kinds.messages import AlarmFilter  # noqa: E402
from pycmore.ea9.objects import Screen  # noqa: E402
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
    """Import the screens and the events of the test project into a blank project."""
    out = session.out
    source, events = project.write(out)
    import_project(session, source)
    kind = "events-all"
    outcome = cr.import_file(session, kind, cr.KINDS[kind], events, False, out / "events-log.csv")
    assert not outcome["log"], outcome
    session.save_as(out / "simulated.cmpv")


@pytest.fixture(scope="module")
def sim(tmp_path_factory: pytest.TempPathFactory) -> Generator[cs.Simulator]:
    # The blank project has the empty screen 1.
    screens = (Screen(project.START, "Screen 1"), *project.build().screens)
    out = tmp_path_factory.mktemp("simulator")
    with cs.simulate(open_project, screens, project.TAGS, out) as running:
        yield running


pytestmark = pytest.mark.cmore
POINTS = cs.CM5.points

# The contents of a window start one pixel further in than its frame.
A, D, ASK, E, F, T = (
    cs.Window(number, at[0] + 1, at[1] + 1)
    for number, at in (
        (project.WINDOW_A, project.AT_A),
        (project.WINDOW_D, project.AT_D),
        (project.WINDOW_ASK, project.AT_ASK),
        (project.WINDOW_E, project.AT_E),
        (project.WINDOW_F, project.AT_E),
        (project.WINDOW_T, (0, 0)),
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
    shown = sim.pixels("PB_Hold")
    with sim.held("Hold"):
        assert sim.value("Held") == 1
        rows = sim.pixels("PB_Hold")
        assert set(rows) == {rows[0][:3] * (len(rows[0]) // 3)}  # One color, so it is gone.
    assert sim.value("Held") == 0
    assert sim.pixels("PB_Hold") == shown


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


def test_an_operator_drags_the_table_to_the_last_recipe_and_writes_it(sim: cs.Simulator) -> None:
    sim.open(project.LIMITS)
    sim.press("Table")
    sim.drag((200, 200), (200, 60))
    # The number of the last recipe, the menu, Write, OK and the button that closes the table.
    sim.tap((16, 222))
    for name in ("menu", "Write", "OK"):
        sim.tap(POINTS[f"table {name}"])
    time.sleep(1)
    sim.tap(POINTS["table close"])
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
        # A touch in the lower window works, and the window stays below.
        before = sim.value("In_A")
        sim.press("In A", window=A)
        assert sim.value("In_A") != before
        assert sim.picture().at(*OVERLAP) == cs.color(colors[last])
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
    sim.press("Plain")
    sim.press("D")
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
    sim.press("Close D", window=D)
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


def test_a_picture_button_with_a_feedback_shows_only_that_bit(sim: cs.Simulator) -> None:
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
    sim.press("Slow", hold=1.6)
    assert (sim.value("Pic_Slow"), shown_picture(sim, "Slow")) == (1, "on")


# ---------------------------------------------------------------- the valves


def valve_part(sim: cs.Simulator, name: str, top: float, bottom: float) -> set[cs.Color]:
    """Return the colors in the middle of the valve *name*, from *top* to *bottom* of its height."""
    (screen,) = [screen for screen in project.build().screens if screen.number == project.VALVES]
    (rect,) = [obj.rect for obj in screen.objects if getattr(obj, "name", None) == name]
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
        assert valve_part(sim, "VA_Colors", 0.5, 0.85) & colors == {color}, state
        assert valve_part(sim, "Lower", 0.5, 0.85) & colors == {sure}, state
        # The text is dark on a light area, below the lines under the label.
        dark = min(sum(pixel) for pixel in valve_part(sim, "VA_Text", 0.28, 0.42))
        assert (dark < 200) == (state == (1, 0)), state
    sim.press("Valves")


# ---------------------------------------------------------------- the trend


def line(sim: cs.Simulator, rect: tuple[int, int, int, int]) -> list[int]:
    """Return the heights of the line of the trend at *rect*, from its left to its right edge.

    A height is the distance in pixels from the lower edge. A column without a line is left out.
    """
    left, top, right, bottom = rect
    picture, wanted = sim.picture(), cs.color(project.LINE_COLOR)
    heights = []
    for x in range(left, right):
        found = [bottom - y for y in range(top, bottom) if picture.at(x, y) == wanted]
        if found:
            heights.append(max(found))
    return heights


def trend_button(name: str) -> tuple[int, int]:
    """Return the middle of a button of the trend with buttons."""
    left, _, right, bottom = project.SCROLL_RECT
    x = {"pause": (left + right) // 2, "newest": (left + right) // 2 + 96}
    x |= {"stop": right - 16, "clear": right - 48}
    return x[name], bottom - 16


def wait_for_points(sim: cs.Simulator, rect: tuple[int, int, int, int], columns: int) -> None:
    """Wait until the line of the trend at *rect* has *columns* columns of pixels.

    The simulator starts to record a few seconds after its window shows.
    """
    sim.wait("The trend has too few points", lambda: len(line(sim, rect)) >= columns, timeout=60)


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
    wait_for_points(sim, project.TREND_RECT, 100)  # It shows 30 seconds, and the other trend 10.
    time.sleep(12)
    low = line(sim, project.SCROLL_RECT)[-1]
    for left, top, right, bottom in (project.TREND_RECT, project.SCROLL_RECT):
        middle = (top + bottom) // 2
        sim.drag((left + 30, middle), (right - 30, middle))
    dragged = line(sim, project.SCROLL_RECT)
    sim.press("Level 80")
    time.sleep(4)
    assert line(sim, project.SCROLL_RECT) == dragged
    sim.tap(trend_button("newest"))
    assert line(sim, project.SCROLL_RECT)[-1] > 1.4 * low
    # The other trend keeps 30 points. When the dragged time is older than that, it is empty, also
    # after the operator has left the screen.
    time.sleep(32)
    sim.open(project.OTHER)
    sim.open(project.TREND)
    time.sleep(1)
    assert line(sim, project.SCROLL_RECT)
    assert line(sim, project.TREND_RECT) == []


def test_pause_stops_only_the_picture_of_a_trend(sim: cs.Simulator) -> None:
    sim.open(project.TREND)
    sim.press("Level 20")
    time.sleep(12)
    low = line(sim, project.SCROLL_RECT)[-1]
    sim.tap(trend_button("pause"))
    paused = line(sim, project.SCROLL_RECT)
    sim.press("Level 80")
    time.sleep(4)
    assert line(sim, project.SCROLL_RECT) == paused
    sim.press("Level 20")
    time.sleep(3)
    sim.tap(trend_button("pause"))
    time.sleep(1)
    heights = line(sim, project.SCROLL_RECT)
    assert heights[-1] == low
    assert max(heights) > 1.4 * low  # The 80 from the time of the pause.


def test_stop_leaves_a_gap_and_clear_removes_the_line(sim: cs.Simulator) -> None:
    sim.open(project.TREND)
    sim.press("Level 20")
    time.sleep(12)
    low = line(sim, project.SCROLL_RECT)[-1]
    sim.tap(trend_button("stop"))
    sim.press("Level 80")
    time.sleep(4)
    sim.press("Level 20")
    sim.tap(trend_button("stop"))
    time.sleep(3)
    assert max(line(sim, project.SCROLL_RECT)) == low  # The trend did not record the 80.
    whole = len(line(sim, project.SCROLL_RECT))
    sim.tap(trend_button("clear"))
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
    for y in range(POINTS["alarms first row"][1], LAST_ROW + 1, cs.CM5.alarm_height):
        texts = [[picture.at(x, row) for x in range(40, 204)] for row in range(y - 3, y + 4)]
        back = texts[0][-1]
        width = max((n for text in texts for n, at in enumerate(text, 1) if at != back), default=0)
        if not width:
            break
        icon = [picture.at(x, row) for x in range(18, 35) for row in range(y - 6, y + 7)]
        checked = any(green > red + 60 and green > blue + 60 for red, green, blue in icon)
        # Each alarm has 4 letters more than the one before. The list cuts off the last ones.
        found.append((round(width / 45), checked))
    return found


def confirm(sim: cs.Simulator, screen: int, row: int) -> None:
    x, y = POINTS["alarms first row"]
    sim.open(screen)
    sim.tap((x, y + row * cs.CM5.alarm_height))
    sim.tap(POINTS["alarms Confirm"])


def rows(confirmed: str, *numbers: int) -> list[tuple[int, bool]]:
    """Return what `alarms` returns if the list has *numbers*, and those in *confirmed* are."""
    return [(number, str(number) in confirmed) for number in numbers]


def test_the_alarm_lists_of_a_project(sim: cs.Simulator) -> None:
    sim.open(ACTIVE)
    for number in "1234":
        sim.press(number)
        time.sleep(1.1)  # The time of an alarm has whole seconds.
    # Every list has the newest alarm at the top. The name of the column turns that around until the
    # screen opens again.
    for screen, header in ((ACTIVE, POINTS["alarms Activated"]), (PAST, POINTS["past Activated"])):
        assert alarms(sim, screen) == rows("", 4, 3, 2, 1)
        sim.tap(header)
        assert shown_alarms(sim) == rows("", 1, 2, 3, 4)
        sim.open(EVERY)
        assert alarms(sim, screen) == rows("", 4, 3, 2, 1)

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


def test_a_slider_with_decimals_writes_its_highest_limit_at_its_end(sim: cs.Simulator) -> None:
    sim.open(project.LIMITS)
    assert sim.value("Slide") == 0
    left, top, right, bottom = project.TRACK_RECT
    middle = (top + bottom) // 2
    # The handle is 20 pixels wide. The finger goes past the end of the track.
    sim.drag((left + 10, middle), (right + 5, middle))
    assert sim.value("Slide") == 1000


def test_a_thumbwheel_with_too_few_wheels_loses_the_first_digit(sim: cs.Simulator) -> None:
    enter = POINTS["wheels Enter"]
    sim.open(project.NUMBER)
    sim.press("Set")
    sim.press("Four")
    sim.tap(enter)
    assert sim.value("Wheel") == 12345
    sim.press("Four")
    sim.tap(POINTS["wheels last +"])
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
    assert len({sim.picture().at(x + 1, y) for _ in range(20) if time.sleep(0.1) is None}) == 2
