"""Live test of `pycmore screenshot --screen` and `--all` against EA-PGM 9.03 on the runner's
hidden desktop.

No fixture project has more than one screen. So the test opens a copy of fixture.cmpv and
duplicates its screen with C-more's own command.

Every picture is the same, so the test does not show that a picture has the right number. It
checks the window title that pycmore read with each picture, and that pycmore says that the
pictures are the same. The four objects of the fixture's screen lie on top of each other. The
top one shows no text that an import can change, and the runner may send no command that
changes a screen in another way.

The test does not cover a Navigation panel that is closed or shows another tab. The runner may
send no command that does this.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

import pytest

from pycmore.live import _screens
from pycmore.live._screens import MAX_WINDOWS
from tests.test_cli_live import cli, dump_tables, live_system, on_desktop
from tests.test_cmore_runner import FIXTURES, cd, cr

pytestmark = pytest.mark.cmore

#: More screens than the Screen List shows at once, so that pycmore has to scroll it.
COPIES = 20


def titles(desktop: cd.Desktop, pid: int) -> tuple[str, list[str]]:
    """Return the title of EA-PGM's main window, and those of its screen windows, the topmost
    first."""
    from pycmore.live._cmore import mdi_windows, select_target

    def read() -> tuple[str, list[str]]:
        system = live_system(desktop)
        target = select_target(system, pid=pid)
        _, frames = mdi_windows(system.controls(target.main.hwnd))
        return target.main.title or "", [system.text(f.hwnd) for f in frames]

    return on_desktop(desktop, read)


def windows_of(desktop: cd.Desktop, pid: int) -> list[str]:
    """Return the titles of the screen windows, the topmost first."""
    return titles(desktop, pid)[1]


def number_of(title: str) -> int:
    """Return the screen number in the title of a screen window."""
    return int(title.split(" - #")[1].split()[0])


def hidden_items(desktop: cd.Desktop, pid: int) -> int:
    """Return how many items of the Screen List are outside the part that it shows."""
    from pycmore.live._cmore import select_target

    system = live_system(desktop)
    camera = _screens._start(  # noqa: SLF001
        system, select_target(system, pid=pid), None, time.monotonic, time.sleep
    )
    hwnd = camera.list_window()
    assert hwnd is not None
    area, items = system.client_area(hwnd), system.list_items(hwnd)
    assert area is not None and items is not None
    return sum(item.rect[1] >= area[3] or item.rect[3] <= area[1] for item in items)


def close_top(s: cr.Session) -> None:
    """Close the topmost screen window."""
    from pycmore.live._cmore import mdi_windows

    before = windows_of(s.desktop, s.pid)

    def run() -> None:
        system = live_system(s.desktop)
        assert s.main is not None
        system.post_close(mdi_windows(system.controls(s.main.hwnd))[1][0].hwnd)

    on_desktop(s.desktop, run)
    s.settle("close_screen", (), finished=lambda _: windows_of(s.desktop, s.pid) == before[1:])


def duplicate_screen(s: cr.Session, copies: int) -> None:
    """Duplicate the active screen *copies* times, and close the window of each copy. C-more
    keeps at most 12 open."""
    before = windows_of(s.desktop, s.pid)
    for _ in range(copies):
        s.command(cd.DUPLICATE_SCREEN)
        # `settle` stops the test and dumps the windows if C-more opens a dialog.
        s.settle(
            "duplicate",
            (),
            finished=lambda _: len(windows_of(s.desktop, s.pid)) == len(before) + 1,
        )
        close_top(s)
        assert windows_of(s.desktop, s.pid) == before


def open_screens(desktop: cd.Desktop, pid: int, numbers: tuple[int, ...]) -> None:
    """Open the screens *numbers* from the Screen List and leave them open, the last on top."""
    from pycmore.live._cmore import select_target

    def run() -> None:
        system = live_system(desktop)
        target = select_target(system, pid=pid)
        camera = _screens._start(system, target, None, time.monotonic, time.sleep)  # noqa: SLF001
        listed = camera.screen_list()
        assert listed is not None
        for number in numbers:
            screen = listed.find(number)
            assert screen is not None, number
            camera.show(screen, listed)

    on_desktop(desktop, run)


def test_saves_every_screen_and_leaves_cmore_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    built, many = out / "built.cmpv", out / "many.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", built)

    with cd.cmore_session("screens builder: live test of pycmore screenshot") as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings())

        def run(*argv: str) -> tuple[int, dict[str, Any]]:
            return cli(desktop, "screenshot", *argv, "--pid", str(pid))

        def run_all(folder: str) -> dict[int, bytes]:
            before = titles(desktop, pid)
            code, every = run("--all", str(out / folder))
            assert code == 0, every
            assert titles(desktop, pid) == before
            shots = {e["screen"]["number"]: e for e in every["screens"]}
            assert len(shots) == COPIES + 1
            for number, shot in shots.items():
                assert shot["window"].endswith(f" - #{number} {shot['screen']['name']}"), shot
            # pycmore reads the picture of the active screen first.
            active = number_of(before[1][0])
            assert shots[active]["same_as"] is None
            assert {e["same_as"] for n, e in shots.items() if n != active} == {active}
            return {n: Path(e["path"]).read_bytes() for n, e in shots.items()}

        s.start()
        s.open(built)
        duplicate_screen(s, COPIES)
        assert on_desktop(desktop, lambda: hidden_items(desktop, pid)) > 0
        first = run_all("first")
        s.save_as(many)
        s.close()

        s.open(many)
        # These are the six tables that `push` writes. They hold no screen data. The save prompt at
        # the end is the check for that.
        rows = dump_tables(desktop, pid, out / "tables_before.json")
        # C-more chooses the screen that it opens with the project, so pick two others.
        opened = titles(desktop, pid)[1]
        closed = [n for n in sorted(first) if n not in map(number_of, opened)]
        open_screens(desktop, pid, (closed[12], closed[-1]))
        before = titles(desktop, pid)
        assert len(before[1]) >= 3, before
        assert run_all("second") == first
        # One screen at a time gives the same pictures, open at the start or not.
        for number in (*sorted(first)[:2], closed[12], closed[-1]):
            path = out / f"one_{number}.png"
            code, one = run(str(path), "--screen", str(number))
            assert code == 0, one
            assert path.read_bytes() == first[number], number
            assert titles(desktop, pid) == before

        code, unknown = run(str(out / "none.png"), "--screen", "999")
        assert code == 1, unknown
        assert len(unknown["error"]["details"]) == COPIES + 1
        assert dump_tables(desktop, pid, out / "tables_after.json") == rows

        # With as many screens open as pycmore accepts, it opens no other one.
        opened = windows_of(desktop, pid)
        closed = [n for n in sorted(first) if n not in map(number_of, opened)]
        open_screens(desktop, pid, tuple(closed[: MAX_WINDOWS - len(opened)]))
        full = titles(desktop, pid)
        assert len(full[1]) == MAX_WINDOWS
        for argv in (
            ("--all", str(out / "none")),
            (str(out / "none.png"), "--screen", str(closed[-1])),
        ):
            code, refused = run(*argv)
            assert (code, refused["error"]["code"]) == (3, "too_many_screens"), refused
            assert titles(desktop, pid) == full
        # It still switches to the bottom one of the open screens.
        bottom = number_of(full[1][-1])
        path = out / "bottom.png"
        code, one = run(str(path), "--screen", str(bottom))
        assert code == 0, one
        assert path.read_bytes() == first[bottom]
        assert titles(desktop, pid) == full
        # With one window less, it opens each screen that is closed, and closes no other one.
        close_top(s)
        assert len(windows_of(desktop, pid)) == MAX_WINDOWS - 1
        assert run_all("third") == first

        # Why pycmore refuses: C-more closes another screen to show one more than 12.
        opened = windows_of(desktop, pid)
        closed = [n for n in sorted(first) if n not in map(number_of, opened)]
        open_screens(desktop, pid, (closed[0],))
        assert windows_of(desktop, pid)[1:] == opened
        monkeypatch.setattr(_screens, "MAX_WINDOWS", 100)
        with pytest.raises(_screens.ScreensError, match="which was open at the start"):
            open_screens(desktop, pid, (closed[1],))
        assert len(windows_of(desktop, pid)) == MAX_WINDOWS
        s.answered.clear()
        s.close()
        # C-more did not ask to save, so the command did not change the project.
        assert s.answered == []


def test_cmore_closes_the_window_that_it_showed_longest_ago(tmp_path: Path) -> None:
    """Check the rule of C-more that `_screens.MAX_WINDOWS` describes."""
    from pycmore.live._cmore import select_target

    project = tmp_path / "p.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", project)

    with cd.cmore_session("screens builder: which window C-more closes") as (desktop, pid):
        s = cr.Session(desktop, pid, tmp_path, cr.Settings())
        s.start()
        s.open(project)
        duplicate_screen(s, 14)
        open_screens(desktop, pid, (2, 3))
        opened = windows_of(desktop, pid)
        assert [number_of(title) for title in opened] == [3, 2, 1]

        def open_until_one_goes() -> list[int]:
            """Open and close one screen at a time. Return those that closed no other one."""
            system = live_system(desktop)
            target = select_target(system, pid=pid)
            camera = _screens._start(  # noqa: SLF001
                system, target, None, time.monotonic, time.sleep
            )
            camera.room = 100  # Do not let pycmore prevent it.
            listed = camera.screen_list()
            assert listed is not None
            harmless = []
            for number in range(4, 16):
                screen = listed.find(number)
                assert screen is not None, number
                try:
                    camera._open(screen, listed)  # noqa: SLF001
                except _screens.ScreensError as err:
                    assert "which was open at the start" in str(err)
                    camera.close(screen)
                    return harmless
                camera.close(screen)
                harmless.append(number)
            raise AssertionError("C-more closed no window.")

        # C-more remembers the 3 open screens and 9 closed ones. The next one is one too many.
        assert on_desktop(desktop, open_until_one_goes) == list(range(4, 13))
        # Screen 1 is the one that C-more showed longest ago.
        assert windows_of(desktop, pid) == opened[:2]
