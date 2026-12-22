"""Unit tests of `pycmore screenshot --screen` and `--all`, with a fake of EA-PGM
(tests/live_fakes.py). tests/test_cli_screens_live.py runs them against EA-PGM."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from pycmore import cli
from pycmore.cli import EXIT_CMORE, EXIT_OK, EXIT_REFUSED, EXIT_USAGE, Env, main
from pycmore.live._cmore import busy_reasons, select_target
from pycmore.live._screens import Screen, ScreenTimes, file_name
from pycmore.live._screenshot import png
from pycmore.live._win32 import Capture, Window
from tests.live_fakes import MAIN, FakeScreens, screen_picture

SCREENS = {1: "Main", 2: "Settings", 3: "Alarms", 5: 'Pump "A": in/out', 40: "Trend"}
AGAIN = [("activate", 5), ("activate", 1), ("activate", 2)]
TOOLTIPS = [
    Window(0x5001, "MicrosoftWindowsTooltip", "", MAIN.hwnd, True),
    Window(0x5002, "tooltips_class32", "Screen", MAIN.hwnd, True),
    Window(0x5003, "WindowsForms10.tooltips_class32.app.0.1", "", MAIN.hwnd, True),
]
DIALOG = Window(0x5000, "#32770", "Error", MAIN.hwnd, True)


class Run:
    """Runs `pycmore screenshot ... --json` against a project with five screens. The screens
    2, 1 and 5 are open, and C-more shows 2."""

    def __init__(self, tmp_path: Path) -> None:
        self.system = FakeScreens(tmp_path / "temp", SCREENS, [2, 1, 5])
        self.folder = tmp_path / "pictures"
        self.out = tmp_path / "s.png"
        self.times: ScreenTimes | None = None

    def __call__(self, *argv: str) -> tuple[int, dict[str, Any]]:
        out = io.StringIO()
        env = Env(
            system=lambda: self.system,
            out=out,
            clock=self.system.clock,
            sleep=self.system.clock.sleep,
            screen_times=self.times,
        )
        code = main(["screenshot", *argv, "--json"], env)
        return code, json.loads(out.getvalue()) if out.getvalue() else {}

    def all(self, *argv: str) -> tuple[int, dict[str, Any]]:
        return self("--all", str(self.folder), *argv)

    def screen(self, number: int) -> tuple[int, dict[str, Any]]:
        return self(str(self.out), "--screen", str(number))


@pytest.fixture
def run(tmp_path: Path) -> Run:
    return Run(tmp_path)


def test_all_saves_each_screen_under_its_number_and_name_and_restores_cmore(run: Run) -> None:
    code, result = run.all()
    assert code == EXIT_OK, result
    files = {
        1: "1 - Main.png",
        2: "2 - Settings.png",
        3: "3 - Alarms.png",
        5: "5 - Pump _A__ in_out.png",
        40: "40 - Trend.png",
    }
    assert sorted(p.name for p in run.folder.iterdir()) == sorted(files.values())
    for number, name in files.items():
        assert (run.folder / name).read_bytes() == png(screen_picture(number)), name
    assert [s["screen"] for s in result["screens"]] == [
        {"number": n, "name": name} for n, name in SCREENS.items()
    ]
    # The windows are in the order of the start, and pycmore closed only those it opened.
    assert run.system.frames == [2, 1, 5]
    assert [s for s in run.system.steps if s[0] != "activate"] == [
        ("open", 3),
        ("close", 3),
        ("open", 40),
        ("close", 40),
    ]
    assert run.system.posted == [] and run.system.clicked == []


@pytest.mark.parametrize(
    ("number", "steps"),
    [
        (2, []),
        # After a switch, pycmore switches to each open window again, from the bottom one to the
        # top one. C-more closes the window that it showed longest ago, so this keeps that order.
        (1, [("activate", 1), *AGAIN]),
        (5, AGAIN),  # C-more shows window 5 already, the first one of the way back.
        # Before it opens a screen, pycmore does the same.
        (40, [*AGAIN, ("open", 40), ("close", 40), *AGAIN]),
    ],
)
def test_screen_saves_one_screen_and_restores_cmore(run: Run, number: int, steps) -> None:
    code, result = run.screen(number)
    assert code == EXIT_OK, result
    assert result["screen"] == {"number": number, "name": SCREENS[number]}
    assert result["window"] == f"plant.cmpv - #{number} {SCREENS[number]}"
    assert run.out.read_bytes() == png(screen_picture(number))
    assert run.system.steps == steps
    assert run.system.frames == [2, 1, 5]


def test_full_saves_the_whole_canvas(run: Run, tmp_path: Path) -> None:
    canvas = Capture(500, 280, bytes([192, 192, 192, 255]) * 500 * 280)
    rows = bytearray(canvas.bgra)
    for y in range(272):
        rows[y * 2000 : y * 2000 + 1920] = bytes([9, 9, 9, 255]) * 480
    run.system.pictures = dict.fromkeys(SCREENS, Capture(500, 280, bytes(rows)))
    _, cropped = run.screen(1)
    _, full = run(str(run.out), "--screen", "1", "--full")
    _, every = run.all("--full")
    assert (cropped["width"], cropped["height"]) == (480, 272)
    assert (full["width"], full["height"]) == (500, 280)
    assert {(s["width"], s["height"]) for s in every["screens"]} == {(500, 280)}


def test_the_picture_waits_until_cmore_has_painted_the_screen(run: Run) -> None:
    run.system.paint_delay = 6  # The picture of the screen before stays up for longer.
    code, result = run.all()
    assert code == EXIT_OK, result
    for shot in result["screens"]:
        number = shot["screen"]["number"]
        assert Path(shot["path"]).read_bytes() == png(screen_picture(number)), number
        assert shot["same_as"] is None


def test_two_screens_that_look_the_same_are_saved_with_a_note(run: Run) -> None:
    run.system.pictures[1] = run.system.pictures[2]
    code, result = run.screen(1)
    assert code == EXIT_OK
    assert "screen #1 Main is the same as the picture of screen #2 Settings" in result["note"]
    assert result["same_as"] == 2


def test_a_screen_that_looks_different_after_a_close_is_not_saved_as_the_next(run: Run) -> None:
    # After screen 3 closes, C-more shows screen 2 again, and 2 no longer looks as before.
    changed = screen_picture(99)

    def paint_2() -> None:
        run.system.pictures[2] = run.system.painted = changed
        run.system.unpainted = 0

    run.system.hooks[("close", 3)] = paint_2
    run.system.paint_delay = 6
    code, result = run.all()
    assert code == EXIT_OK, result
    by_number = {s["screen"]["number"]: Path(s["path"]).read_bytes() for s in result["screens"]}
    assert by_number[40] == png(screen_picture(40))
    assert by_number[2] == png(changed)


def test_a_picture_that_keeps_changing_stops_the_run(run: Run, monkeypatch) -> None:
    counter = iter(range(10**9))
    monkeypatch.setattr(
        run.system, "capture", lambda _: Capture(2, 1, next(counter).to_bytes(8, "little"))
    )
    code, result = run.screen(1)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "stayed the same" in result["error"]["message"]
    assert run.system.frames == [2, 1, 5]
    assert not run.out.exists()


# ---------------------------------------------------------------------------- refusals


@pytest.mark.parametrize("argv", [["--screen", "1"], ["--all"]])
def test_refuses_while_cmore_is_busy_or_minimized(run: Run, argv: list[str]) -> None:
    argv = [str(run.out), *argv] if argv[0] == "--screen" else [*argv, str(run.folder)]
    run.system.users = [77]
    code, result = run(*argv)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "busy")
    assert result["error"]["details"] == ["The process with pid 77 holds EA_.mdb open."]
    run.system.users = []
    run.system.minimized_windows = {MAIN.hwnd}
    code, result = run(*argv)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "minimized")
    assert run.system.steps == []
    assert not run.folder.exists()


def test_refuses_to_switch_while_a_screen_window_is_minimized_in_cmore(run: Run) -> None:
    run.system.minimized_windows = {0x3105}
    for code, result in (run.all(), run.screen(1), run.screen(3)):
        assert (code, result["error"]["code"]) == (EXIT_CMORE, "minimized")
        assert "#5 Pump" in result["error"]["message"]
    assert run.system.steps == []
    code, _ = run.screen(2)  # C-more shows it, so pycmore does not switch.
    assert code == EXIT_OK


def test_opens_no_screen_while_12_are_open(run: Run) -> None:
    screens = {n: f"S{n}" for n in range(1, 15)}
    run.system = FakeScreens(run.system.temp, screens, list(range(1, 13)))
    for code, result in (run.all(), run.screen(13)):
        assert (code, result["error"]["code"]) == (EXIT_CMORE, "too_many_screens")
        assert result["error"]["message"].startswith("12 screens are open in C-more")
        assert "Close a screen in C-more" in result["error"]["message"]
    assert run.system.steps == []
    code, _ = run.screen(12)  # It is open, so pycmore only switches to it.
    assert code == EXIT_OK
    run.system.frames.remove(12)
    before = list(run.system.frames)
    code, result = run.all()
    assert code == EXIT_OK, result
    assert run.system.frames == before


@pytest.mark.parametrize("opened", [[7], [7, 2, 9], list(range(1, 12))])
def test_cmore_closes_no_window_of_the_user_to_show_the_other_screens(
    run: Run, opened: list[int]
) -> None:
    screens = {n: f"S{n}" for n in range(1, 41)}
    run.system = FakeScreens(run.system.temp, screens, opened)
    # The user opened and closed other screens, so C-more showed the lower windows long ago.
    others = [n for n in screens if n not in opened][: 12 - len(opened)]
    run.system.recent = [opened[0], *others, *opened[1:]]
    code, result = run.all()
    assert code == EXIT_OK, result
    assert len(result["screens"]) == 40
    assert run.system.frames == opened
    # If the user now opens a screen, C-more closes none of these windows.
    assert run.system.recent[: len(opened)] == opened


def test_a_switch_to_an_open_screen_keeps_which_window_cmore_closes_next(run: Run) -> None:
    code, result = run.screen(1)
    assert code == EXIT_OK, result
    assert run.system.recent == [2, 1, 5]


def project_of_30(run: Run) -> None:
    """Give *run* a project with 30 screens, with the screens 1 to 5 open."""
    screens = {n: f"S{n}" for n in range(1, 31)}
    run.system = FakeScreens(run.system.temp, screens, [1, 2, 3, 4, 5])


def assert_stopped_for_a_change(run: Run, result: dict[str, Any], code: int) -> None:
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "screens_changed")
    assert "changed during the run" in result["error"]["message"]


def test_opens_no_more_screens_after_the_user_opened_one(run: Run) -> None:
    project_of_30(run)
    run.system.hooks[("close", 6)] = lambda: run.system.show(30)
    code, result = run.all()
    assert_stopped_for_a_change(run, result, code)
    assert "'plant.cmpv - #30 S30', which was not open at the start" in " ".join(
        result["error"]["details"]
    )
    assert [s["screen"]["number"] for s in result["saved"]] == [6]
    assert [s for s in run.system.steps if s[0] == "open"] == [("open", 6)]
    # The screen of the user stays open.
    assert run.system.frames == [1, 2, 3, 4, 5, 30]


def test_opens_no_more_screens_after_the_user_closed_one(run: Run) -> None:
    project_of_30(run)
    run.system.hooks[("close", 6)] = lambda: run.system.frames.remove(4)
    code, result = run.all()
    assert_stopped_for_a_change(run, result, code)
    assert [s for s in run.system.steps if s[0] == "open"] == [("open", 6)]
    assert run.system.frames == [1, 2, 3, 5]


def test_checks_the_open_screens_again_just_before_the_double_click(run: Run, monkeypatch) -> None:
    project_of_30(run)
    scroll = run.system.scroll_to_item

    def scroll_while_the_user_opens_30(hwnd: int, index: int) -> None:
        scroll(hwnd, index)
        run.system.show(30)

    monkeypatch.setattr(run.system, "scroll_to_item", scroll_while_the_user_opens_30)
    code, result = run.screen(6)
    assert_stopped_for_a_change(run, result, code)
    assert ("open", 6) not in run.system.steps
    assert run.system.frames == [1, 2, 3, 4, 5, 30]


def test_saves_every_screen_if_12_are_open_and_no_other_exists(run: Run) -> None:
    screens = {n: f"S{n}" for n in range(1, 13)}
    run.system = FakeScreens(run.system.temp, screens, list(range(1, 13)))
    code, result = run.all()
    assert code == EXIT_OK, result
    assert run.system.frames == list(range(1, 13))


def test_stops_and_says_so_if_cmore_closes_a_screen_of_the_user(run: Run) -> None:
    run.system.remembers = 3
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert result["saved"] == []
    details = " ".join(result["error"]["details"])
    assert "#5 Pump" in details and "which was open at the start" in details
    assert [s for s in run.system.steps if s[0] == "open"] == [("open", 3)]
    assert run.system.frames == [2, 1]


def test_without_the_screen_list_only_an_open_screen_works(run: Run) -> None:
    run.system.list_shown = False
    for code, result in (run.all(), run.screen(3)):
        assert (code, result["error"]["code"]) == (EXIT_CMORE, "no_screen_list")
        assert "choose its Screen tab" in result["error"]["message"]
    assert run.system.steps == []
    code, _ = run.screen(5)
    assert code == EXIT_OK


def test_a_screen_that_the_project_does_not_have_exits_1_and_lists_the_screens(run: Run) -> None:
    code, result = run.screen(4)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "unknown_screen")
    assert result["error"]["details"] == [f"#{n} {name}" for n, name in SCREENS.items()]
    assert run.system.steps == []


@pytest.mark.parametrize(
    "argv", [[], ["s.png", "--all", "d"], ["--screen", "1"], ["--all", "d", "--screen", "1"]]
)
def test_options_that_do_not_go_together_exit_2(run: Run, argv: list[str]) -> None:
    code, _ = run(*argv)
    assert code == EXIT_USAGE
    assert run.system.steps == []


def test_a_list_item_that_is_no_screen_stops_the_run(run: Run) -> None:
    run.system.list_rows = ["1 - Main", "Popups"]
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "'Popups'" in result["error"]["message"]
    assert run.system.steps == []


def test_never_double_clicks_outside_the_list(run: Run) -> None:
    run.system.scrolls = False  # Screen 40 stays below the three rows that the list shows.
    code, result = run.screen(40)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "no place to double-click screen #40" in result["error"]["message"]
    assert all(kind == "activate" for kind, _ in run.system.steps)
    assert run.system.frames == [2, 1, 5]


@pytest.mark.parametrize(
    "span",
    [
        (40, 110),  # A picture in the middle, with an empty margin around it.
        (0, 30),  # A short text at the left end of a row.
        (20, 50),  # The same, after a margin.
    ],
)
def test_double_clicks_where_the_list_finds_the_item(run: Run, span: tuple[int, int]) -> None:
    run.system.item_span = span
    code, result = run.all()
    assert code == EXIT_OK, result


def test_never_double_clicks_where_the_list_finds_no_item(run: Run) -> None:
    run.system.item_span = (0, 0)
    code, result = run.screen(40)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "no place to double-click" in result["error"]["message"]
    assert all(kind == "activate" for kind, _ in run.system.steps)
    assert run.system.frames == [2, 1, 5]


@pytest.mark.parametrize("tooltip", TOOLTIPS, ids=lambda w: w.cls)
def test_a_tooltip_does_not_stop_the_run_or_the_way_back(run: Run, tooltip: Window) -> None:
    run.system.extra = [tooltip]
    code, result = run.all()
    assert code == EXIT_OK, result
    run.system.stuck = ("open", 40)
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert not any("could not" in d for d in result["error"]["details"])
    assert run.system.frames == [2, 1, 5]
    # push still counts it as busy.
    assert len(busy_reasons(run.system, select_target(run.system))) == 1


def test_never_double_clicks_an_item_that_changed(run: Run, monkeypatch) -> None:
    scroll = run.system.scroll_to_item

    def scroll_and_change(hwnd: int, index: int) -> None:
        scroll(hwnd, index)
        run.system.screens[4] = "Added by the user"

    monkeypatch.setattr(run.system, "scroll_to_item", scroll_and_change)
    code, result = run.screen(40)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "changed before pycmore opened" in result["error"]["message"]
    assert all(kind == "activate" for kind, _ in run.system.steps)
    assert run.system.frames == [2, 1, 5]


# ---------------------------------------------------------------------------- failures


@pytest.mark.parametrize(
    ("stuck", "message", "saved"),
    [
        (("open", 40), "did not open screen #40 Trend", [3]),
        (("activate", 5), "did not switch to screen #5", []),
    ],
)
def test_a_screen_that_does_not_show_stops_the_run_and_goes_back(
    run: Run, stuck, message: str, saved: list[int]
) -> None:
    run.system.stuck = stuck
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert message in result["error"]["message"]
    assert [s["screen"]["number"] for s in result["saved"]] == saved
    assert len([d for d in result["error"]["details"] if d.startswith("saved: ")]) == len(saved)
    assert run.system.frames == [2, 1, 5]


def test_a_window_that_shows_another_screen_is_left_open_and_named(run: Run) -> None:
    # The double-click opened another screen than the one that pycmore asked for.
    def open_another() -> None:
        run.system.frames[0] = 3

    run.system.hooks[("open", 40)] = open_another
    code, result = run.screen(40)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "'plant.cmpv - #3 Alarms', which was not open" in " ".join(result["error"]["details"])
    assert run.system.frames[0] == 2
    assert ("close", 3) not in run.system.steps


@pytest.mark.parametrize("step", [("open", 3), ("close", 3), ("activate", 5)])
def test_a_dialog_stops_the_run_and_pycmore_sends_nothing_more(run: Run, step) -> None:
    run.system.hooks[step] = lambda: run.system.extra.append(DIALOG)
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "C-more shows the window 'Error' (#32770)." in result["error"]["details"]
    assert run.system.steps[-1] == step
    assert any("could not go back" in d for d in result["error"]["details"])


def test_checks_that_cmore_is_idle_before_every_step(run: Run, monkeypatch) -> None:
    from pycmore.live import _screens

    checks: list[int] = []
    real: Callable[..., list[str]] = _screens.database_reasons

    def busy(*args: Any) -> list[str]:
        checks.append(len(run.system.steps))
        return real(*args)

    monkeypatch.setattr(_screens, "database_reasons", busy)
    code, _ = run.all()
    assert code == EXIT_OK
    assert set(range(len(run.system.steps))) <= set(checks)


def test_a_short_busy_spell_during_the_run_does_not_stop_it(run: Run, monkeypatch) -> None:
    calls: list[Path] = []

    def users_of(path: Path) -> list[int]:
        calls.append(path)
        return [42] if len(calls) == 3 else []

    monkeypatch.setattr(run.system, "users_of", users_of)
    code, result = run.all()
    assert code == EXIT_OK, result


def test_a_cmore_that_stops_answering_after_the_double_click_and_opens_late(run: Run) -> None:
    def stop_answering() -> None:
        run.system.silent_until = run.system.clock() + 25

    run.system.hooks[("open", 3)] = stop_answering
    run.system.delays[("open", 3)] = 0.05
    code, result = run.screen(3)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert result["error"]["message"] == "C-more did not answer in time, so pycmore stopped."
    # C-more answers again on the way back, and pycmore closes the screen.
    assert result["error"]["details"] == []
    assert run.system.frames == [2, 1, 5]


def test_a_screen_that_opens_after_its_time_limit_on_the_way_back_is_closed(run: Run) -> None:
    run.system.delays[("open", 3)] = 20.5
    run.system.delays[("activate", 5)] = 1
    code, result = run.screen(3)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert "did not open screen #3 Alarms" in result["error"]["message"]
    assert result["error"]["details"] == []
    assert run.system.frames == [2, 1, 5]


def test_a_switch_that_cmore_missed_is_not_asked_for_again(run: Run) -> None:
    run.system.stuck = ("activate", 1)

    def stop_answering() -> None:
        run.system.silent_until = run.system.clock() + 25

    run.system.hooks[("activate", 1)] = stop_answering
    code, result = run.screen(1)
    assert code == EXIT_CMORE
    assert run.system.steps.count(("activate", 1)) == 1
    assert run.system.frames[0] == 2
    details = " ".join(result["error"]["details"])
    assert details.count("pycmore did not see C-more switch to screen #1 Main") == 1


def test_a_short_busy_spell_after_a_silence_does_not_stop_the_run(run: Run, monkeypatch) -> None:
    scroll = run.system.scroll_to_item
    busy: list[float] = []

    def scroll_and_stop_answering(hwnd: int, index: int) -> None:
        scroll(hwnd, index)
        run.system.silent_until = run.system.clock() + 10
        busy[:] = [run.system.silent_until + 1]

    def users_of(path: Path) -> list[int]:
        return [42] if busy and run.system.clock() < busy[0] else []

    monkeypatch.setattr(run.system, "scroll_to_item", scroll_and_stop_answering)
    monkeypatch.setattr(run.system, "users_of", users_of)
    code, result = run.screen(3)
    assert code == EXIT_OK, result


#: Texts that are false if C-more only did not answer.
FALSE_THEN = (
    "None",
    "gone",
    "became busy",
    "changed",
    "does not name",
    "does not show",
    "found no place",
    "no picture",
    "stopped showing",
    "with a title",
)
#: What a sweep runs, and the screens that are open at its start.
SWEEPS = [("all", [2, 1]), (3, [2, 1]), (3, [2]), (1, [2, 1])]


class Sweep:
    """Runs one command again and again, against a project with the screens 1, 2 and 3.

    Each run has a fake of its own. They share one folder, because folders take most of the time.
    """

    def __init__(self, folder: Path, argv: str | int, opened: list[int]) -> None:
        self.runner = Run(folder)
        self.temp = folder / "temp"
        self.argv = argv
        self.opened = opened
        self.jobs = 3 if argv == "all" else 1

    def run(self, before_read: Callable[[FakeScreens, int], None]) -> Case:
        """Run the command. Before each read, *before_read* gets the fake and the read's number."""
        run = self.runner
        screens = {n: SCREENS[n] for n in (1, 2, 3)}
        system = run.system = FakeScreens(self.temp, screens, self.opened)
        run.times = ScreenTimes(settle=0.5, doubt=0.5, poll=0.5)  # Fewer reads that are the same.
        # `ScreenTimes` names these limits, for the start, for each picture and for the way back.
        count = len(self.opened)
        end = 40 + self.jobs * (200 + 40 * count) + 480 + 120 * count + 5

        def check_time(number: int) -> None:
            assert system.clock() <= end, "pycmore did not stop in time"
            before_read(system, number)

        system.before_read = check_time
        code, result = run.all() if self.argv == "all" else run.screen(int(self.argv))
        case = Case(system, code, result, self.opened)
        assert system.clock() <= end, case
        assert not system.unheard, case
        return case

    def cases(self, happen: Callable[[FakeScreens], None]) -> Iterator[Case]:
        """Do *happen* at the first read, then in the next run at the second, and so on."""
        for at in range(1, 1000):

            def before_read(system: FakeScreens, number: int, at: int = at) -> None:
                if number == at:
                    happen(system)

            case = self.run(before_read)
            if case.system.reads < at:
                assert case.code == EXIT_OK, case
                return
            yield case


@pytest.fixture
def one_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the parser of the command line once. A sweep runs the command hundreds of times."""
    monkeypatch.setattr(cli, "_parser", cache(cli._parser))  # noqa: SLF001


class Case:
    """One run of a `Sweep`, and what pycmore said at its end."""

    def __init__(
        self, system: FakeScreens, code: int, result: dict[str, Any], opened: list[int]
    ) -> None:
        self.system = system
        self.code = code
        self.opened = opened
        error = result.get("error", {"message": "", "details": []})
        self.message = error["message"]
        self.details = [d for d in error["details"] if not d.startswith("saved: ")]
        self.text = " ".join([self.message, *self.details])

    def __repr__(self) -> str:
        system = self.system
        return f"read {system.reads}, {system.clock()} s, {system.steps}, {self.code}, {self.text}"

    def check_what_stays_open(self) -> None:
        """Let C-more finish what pycmore asked for. The output must name what then stays open."""
        system = self.system
        system.before_read = lambda number: None
        system.clock.now += 1e7
        system.tick()
        left = [n for n in system.frames if n not in self.opened]
        assert all(f"screen #{n} " in self.text or f" - #{n} " in self.text for n in left), self
        if self.code == EXIT_OK:
            assert not left, self


@pytest.mark.parametrize("stall", [2, 30, 1e6])
@pytest.mark.usefixtures("one_parser")
@pytest.mark.parametrize(("argv", "opened"), SWEEPS)
def test_a_cmore_that_stops_answering_at_any_read(
    tmp_path: Path, argv: str | int, opened: list[int], stall: float
) -> None:
    """Start a silence of *stall* seconds at each read in turn. pycmore waits for 20 seconds, and
    then for up to 60 seconds to put C-more back."""
    begun = 0.0

    def stop_answering(system: FakeScreens) -> None:
        nonlocal begun
        begun = system.clock()
        system.silent_until = begun + stall

    for case in Sweep(tmp_path, argv, opened).cases(stop_answering):
        assert not [false for false in FALSE_THEN if false in case.text], case
        if "C-more pid 42 does not answer. Wait until it does" in case.text:
            assert case.system.reads == 1  # pycmore looks for C-more, and does not wait.
            continue
        if stall < 20:
            assert case.code == EXIT_OK, case
        assert (case.code == EXIT_OK) or "did not answer" in case.message, case
        if stall < 1000:  # C-more answered again before pycmore stopped waiting.
            assert case.system.frames == opened, case
            assert not case.details, case
            continue
        assert case.system.clock() < begun + 85, case
        if not case.system.steps:  # There is nothing to put back.
            assert not case.details and case.system.clock() < 25, case
        case.check_what_stays_open()
        if case.system.steps:
            assert "At the start, it showed screen #2 Settings." in case.text, case


@pytest.mark.parametrize("silence", [1, 15])
@pytest.mark.usefixtures("one_parser")
@pytest.mark.parametrize(("argv", "opened"), SWEEPS)
def test_a_cmore_that_answers_only_now_and_then(
    tmp_path: Path, argv: str | int, opened: list[int], silence: float
) -> None:
    """C-more stops answering for *silence* seconds after every few reads, for ever. `Sweep.run`
    checks that pycmore stops in time."""
    codes = set()
    for every in (1, 2, 3, 4, 6, 9, 15, 40):

        def before_read(system: FakeScreens, number: int, every: int = every) -> None:
            if number > 1 and number % every == 0 and not system.silent:
                system.silent_until = system.clock() + silence

        case = Sweep(tmp_path, argv, opened).run(before_read)
        assert not [false for false in FALSE_THEN if false in case.text], case
        assert (case.code == EXIT_OK) == (not case.text), case
        if case.code == EXIT_OK:
            assert case.system.frames == opened, case
        codes.add(case.code)
        case.check_what_stays_open()
    assert EXIT_CMORE in codes


@pytest.mark.parametrize("opened", [[2, 1], [2, 1, *range(4, 13)]])
def test_a_cmore_that_needs_19_seconds_for_each_step_is_not_too_slow(
    run: Run, opened: list[int]
) -> None:
    """The time that the steps before took must not cut the wait for a step short."""
    screens = {n: f"S{n}" for n in range(1, 15)}
    run.system = FakeScreens(run.system.temp, screens, opened)
    steps = ("activate", "open", "close")
    run.system.delays = {(step, n): 19 for step in steps for n in screens}
    code, result = run.screen(3)
    assert code == EXIT_OK, result
    assert run.system.frames == opened


@pytest.mark.parametrize(
    ("step", "did"),
    [
        (("activate", 1), "switch to screen #1 Main"),
        (("open", 3), "open screen #3 Alarms"),
        (("close", 3), "close screen #3 Alarms"),
    ],
)
def test_a_step_that_takes_too_long_gets_all_of_its_time(run: Run, step, did: str) -> None:
    run.system.delays = {("activate", 5): 15, ("activate", 2): 15, step: 25}
    run.system.hooks[step] = lambda: run.system.delays.pop(step)  # Only the first one is slow.
    code, result = run.screen(3)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    assert result["error"]["message"] == f"C-more did not {did} within 20 seconds."
    assert not [d for d in result["error"]["details"] if not d.startswith("saved: ")]
    assert run.system.frames == [2, 1, 5]


def replace_canvas(system: FakeScreens) -> None:
    system.canvas += 1


def replace_list(system: FakeScreens) -> None:
    system.list += 0x10


def hide_list(system: FakeScreens) -> None:
    system.list_shown = False


def close_top_screen(system: FakeScreens) -> None:
    system.close_by_user(system.frames[0])


def end_cmore(system: FakeScreens) -> None:
    system.alive = False


@pytest.mark.parametrize(
    ("happen", "allowed"),
    [
        (replace_canvas, []),
        (replace_list, ["Screen List changed"]),
        (hide_list, ["Screen List changed", "does not show the Screen List"]),
        (
            close_top_screen,
            [
                "changed during the run",
                "is gone",
                "no project open",
                "shows no screen",
                "stopped showing screen",
                "did not open screen",
                "did not switch to screen",
                "could not leave C-more as it was",
                "C-more opened screen",
            ],
        ),
        (end_cmore, ["main window"]),
    ],
)
@pytest.mark.usefixtures("one_parser")
@pytest.mark.parametrize(("argv", "opened"), SWEEPS)
def test_a_window_that_goes_away_at_any_read(
    tmp_path: Path, argv: str | int, opened: list[int], happen, allowed: list[str]
) -> None:
    """C-more answers all the time, so the output must not say that it did not. *allowed* lists
    the messages that can be true."""
    for case in Sweep(tmp_path, argv, opened).cases(happen):
        assert "answer" not in case.text, case
        assert "None" not in case.text, case
        assert (case.code == EXIT_OK) or any(a in case.text for a in allowed), case
        if happen is end_cmore:
            assert case.system.clock() < 10, case  # pycmore waits for nothing.
            continue
        if happen is not close_top_screen:
            assert case.system.frames == opened, case
            assert not case.details, case
            assert case.system.clock() < 20, case
        case.check_what_stays_open()


def test_a_window_that_does_not_close_is_reported(run: Run) -> None:
    run.system.stuck = ("close", 3)
    code, result = run.screen(3)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "stopped")
    details = " ".join(result["error"]["details"])
    assert "opened screen #3 Alarms and could not close it" in details
    assert result["saved"][0]["screen"]["number"] == 3
    assert run.system.frames == [2, 1, 5, 3]


def test_a_failed_return_after_the_pictures_exits_3_and_lists_them(run: Run) -> None:
    run.system.stuck = ("activate", 2)
    code, result = run.screen(1)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "not_restored")
    assert "could not go back to screen #2 Settings" in result["error"]["details"][0]
    assert [s["screen"]["number"] for s in result["saved"]] == [1]
    assert run.out.exists()


def test_the_user_switches_screens_during_the_run(run: Run) -> None:
    def user_switches() -> None:
        run.system.frames = [1, 3, 2, 5]

    run.system.hooks[("open", 3)] = user_switches
    code, result = run.screen(3)
    assert code == EXIT_CMORE, result
    assert not run.out.exists()
    assert run.system.frames == [2, 1, 5]


def test_a_file_that_cannot_be_written_exits_1_and_cmore_goes_back(run: Run) -> None:
    (run.folder / "40 - Trend.png").mkdir(parents=True)
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "file")
    assert [s["screen"]["number"] for s in result["saved"]] == [3]
    assert run.system.frames == [2, 1, 5]


def test_a_file_error_exits_3_if_cmore_did_not_go_back(run: Run) -> None:
    (run.folder / "40 - Trend.png").mkdir(parents=True)
    run.system.stuck = ("close", 40)
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "file")
    assert "'plant.cmpv - #40 Trend', which was not open" in " ".join(result["error"]["details"])


def interrupt() -> None:
    raise KeyboardInterrupt


@pytest.mark.parametrize("delay", [0, 1, 5])
@pytest.mark.parametrize(
    ("step", "saved"),
    [
        (("open", 3), []),
        (("close", 3), [3]),
        (("activate", 5), []),
        (("activate", 2), []),
    ],
)
def test_ctrl_c_goes_back_also_if_cmore_acts_late(run: Run, step, saved, delay: float) -> None:
    run.system.hooks[step] = interrupt
    run.system.delays[step] = delay
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")
    run.system.clock.now += 60
    run.system.tick()
    assert run.system.frames == [2, 1, 5]
    assert [s["screen"]["number"] for s in result["saved"]] == saved
    # The output lists the pictures, and nothing that pycmore could not undo.
    assert len(result["error"]["details"]) == len(saved)
    assert all(d.startswith("saved: ") for d in result["error"]["details"])


@pytest.mark.parametrize("hook", [None, interrupt])
@pytest.mark.parametrize(
    ("step", "message"),
    [
        (("open", 3), "has not opened screen #3 Alarms yet, and it may still do so"),
        (("activate", 5), "did not see C-more switch to screen #5"),
    ],
)
def test_says_what_cmore_may_still_do_after_the_time_limit(
    run: Run, step, message: str, hook: Callable[[], None] | None
) -> None:
    run.system.delays[step] = 1000
    if hook:
        run.system.hooks[step] = hook
    code, result = run.all()
    assert code == EXIT_CMORE
    assert message in " ".join(result["error"]["details"])
    assert run.system.frames == [2, 1, 5]


def test_a_second_ctrl_c_stops_the_way_back_and_says_what_stays(run: Run) -> None:
    run.system.hooks = {("open", 3): interrupt, ("close", 3): interrupt}
    run.system.delays[("close", 3)] = 5
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")
    details = " ".join(result["error"]["details"])
    assert "before it had put C-more back" in details
    assert "'plant.cmpv - #3 Alarms', which was not open at the start" in details
    assert "does not show screen #2 Settings" in details


def test_a_second_ctrl_c_before_the_screen_opens_says_that_it_may_still_open(
    run: Run, monkeypatch
) -> None:
    run.system.hooks[("open", 3)] = interrupt
    run.system.delays[("open", 3)] = 5
    sleep = run.system.clock.sleep

    def sleep_or_interrupt(seconds: float) -> None:
        if ("open", 3) in run.system.steps:
            interrupt()
        sleep(seconds)

    monkeypatch.setattr(run.system.clock, "sleep", sleep_or_interrupt)
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")
    assert "screen #3 Alarms yet, and it may still do so" in " ".join(result["error"]["details"])


def test_ctrl_c_twice_while_cmore_does_not_answer_stops_at_once(run: Run, monkeypatch) -> None:
    def stop_answering() -> None:
        run.system.silent_until = 1e6

    run.system.hooks[("open", 3)] = stop_answering
    run.system.delays[("open", 3)] = 0.05
    sleep = run.system.clock.sleep

    def sleep_or_interrupt(seconds: float) -> None:
        if run.system.silent:
            interrupt()
        sleep(seconds)

    monkeypatch.setattr(run.system.clock, "sleep", sleep_or_interrupt)
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")
    details = " ".join(result["error"]["details"])
    assert "before it had put C-more back" in details
    assert "pycmore double-clicked screen #3 Alarms" in details
    assert "C-more did not answer in time" in details


def test_ctrl_c_before_the_first_switch_prints_no_traceback(run: Run, monkeypatch) -> None:
    monkeypatch.setattr(run.system, "minimized", lambda _: interrupt())
    code, result = run.all()
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ('a<b>c:d"e/f\\g|h?i*j', "7 - a_b_c_d_e_f_g_h_i_j.png"),
        ("tab\there", "7 - tab_here.png"),
        ("Füllstand. ", "7 - Füllstand. .png"),
        ("", "7 - .png"),
    ],
)
def test_file_name_replaces_what_windows_refuses(name: str, expected: str) -> None:
    assert file_name(Screen(7, name)) == expected
