"""Live tests of ``password=`` in the EA9 editor 6.80, in C-more 9.03 and in the simulators of both.

    PYCMORE_LIVE=1 uv run pytest tests/test_password_groups_live.py

`write_ea9` writes screens with ``password=``. `pycmore write-script` makes the script of an old EA9 project whose
screens have password groups, and that script writes a second file. The tests import both files into another EA9 project.
For C-more 9.03, `pycmore convert-screens` converts them first. The tests read the groups in Screen Option, and enter
passwords in both simulators. What a simulator shows is no proof for a panel.

The projects that get the screens are made for the tests, or copies of a blank fixture. The tests give three groups of
two of them made-up passwords.
"""

from __future__ import annotations

import io
import runpy
import shutil
import sys
import time
from collections.abc import Generator, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import cmore_simulator as cs  # noqa: E402
import import_screens as imports  # noqa: E402
import password_groups as pg  # noqa: E402
import simulator_programs as programs  # noqa: E402
from renumber_screens import Screens  # noqa: E402
from screen_password import GROUPS, set_groups  # noqa: E402

from pycmore.cli import Env, main  # noqa: E402
from pycmore.ea9._records import parse_project  # noqa: E402
from pycmore.ea9._sizes import TITLE_HEIGHT  # noqa: E402
from pycmore.ea9.objects import Screen as BuiltScreen  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_4IN,
    PANEL_EA9_7IN,
    Panel,
    PanelSize,
    Popup,
    Screen,
    button,
    grid,
    row,
    screen_button,
    screen_list,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType  # noqa: E402

from .test_cmore_runner import BASE_T4W, FIXTURES  # noqa: E402

pytestmark = [
    pytest.mark.cmore,
    pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning"),
]

BASE_T7W = FIXTURES / "base" / "base_T7W.cmpv"
START, HOME, OPEN = 1, 110, 120
MANAGERS, ENGINEERS, BOTH, GENERAL, ALL = 111, 112, 113, 114, 119
MODAL, MODELESS, BY_TAG = 130, 131, 132
# The `password=` of each screen that the tests import.
PASSWORDS: dict[int, Any] = {
    MANAGERS: "Managers",
    ENGINEERS: "Engineers",
    BOTH: ["Managers", "Engineers"],
    GENERAL: "General",
    ALL: [*GROUPS],
}
WINDOWS = (MODAL, MODELESS, BY_TAG)
WINDOW_AT = (270, 60, 200, 140)
TAGS = [Tag(f"Show_{n}", TagDataType.DISCRETE) for n in WINDOWS]

# A file that the EA9 editor saved, and the groups that its dialog set for each screen.
OLD = FIXTURES.parents[1] / "ea9" / "v6.80" / "password_groups.eap9"
OLD_GROUPS: dict[int, tuple[str, ...]] = {n: (group,) for n, group in enumerate(GROUPS, 1)}
OLD_GROUPS |= {pg.ALL_GROUPS: GROUPS, pg.POPUP: ("Engineers",)}

# The user of the project that gets the screens has renamed its last group.
NAMES = {"General": "Crew"}
FREE = 200  # No imported screen has this number.

# The passwords that the CM5 project gets. No group has one of them before, so a screen of one group opens only if
# C-more took the password. The other groups keep the ones that they have, and no test needs them.
CODE, OTHER_CODE = "2468", "5678"
CODES = {"Managers": CODE, "Engineers": OTHER_CODE, "General": CODE}


def build(panel: PanelSize) -> list[BuiltScreen]:
    """Return the screens that the tests import. `PASSWORDS` has their ``password=``."""
    with Panel(panel, tags=TAGS) as hmi:
        # The button on Home needs it. No test imports it, because the CM5 project has its own screen START.
        with Screen(START, "Start"):
            pass
        with Screen(HOME, "Home"), grid(columns=5):
            for number in (*PASSWORDS, OPEN, MODAL, MODELESS):
                screen_button(str(number), to=number, width=84)
            button(str(BY_TAG), tag=f"Show_{BY_TAG}", action="set_on", width=84)
            screen_button("Start", to=START, width=84)
        for number, password in PASSWORDS.items():
            with Screen(number, f"Screen {number}", password=password), row():
                screen_button("Managers", to=MANAGERS)
        with Screen(OPEN, "Open"):
            screen_list(to=[MANAGERS, ENGINEERS], name="List", at=(20, 20, 240, 100))
        for number in WINDOWS:
            shown = f"Show_{number}"
            with Popup(number, shown, tag=shown, over=HOME, modal=number != MODELESS, at=WINDOW_AT):
                cs.marks(shown, 1)
    # `Popup` refuses password=. An old project can have such a window, so it gets the settings of a screen that has one.
    protected = next(page.settings for page in hmi.screens if page.number == MANAGERS)
    return [
        replace(page, settings=protected) if page.number in WINDOWS else page
        for page in hmi.screens
    ]


def renamed(groups: Iterable[str]) -> tuple[str, ...]:
    """Return the names that *groups* have in a project with `NAMES`."""
    return tuple(NAMES.get(group, group) for group in groups)


def expected() -> dict[int, tuple[str, ...] | None]:
    """Return what Screen Option shows for each screen of `build` in a project with `NAMES`."""
    given = {**PASSWORDS, **dict.fromkeys(WINDOWS, "Managers")}
    named = {n: renamed([p] if isinstance(p, str) else p) for n, p in given.items()}
    return {HOME: None, OPEN: None, **named}


def command(*args: object) -> None:
    """Run the `pycmore` command, and check that it succeeds."""
    out = io.StringIO()
    assert main([str(arg) for arg in args], Env(out=out)) == 0, out.getvalue()


def file_of_the_script(folder: Path) -> Path:
    """Run `pycmore write-script` for a copy of `OLD`, then the script. Return the file that the script wrote."""
    folder.mkdir()
    shutil.copyfile(OLD, folder / "old.eap9")
    command("write-script", folder / "old.eap9", folder / "new.py")
    runpy.run_path(str(folder / "new.py"))
    return folder / "old tidy.eap9"


def groups_of(s: cr.Session, numbers: Iterable[int]) -> dict[int, tuple[str, ...] | None]:
    """Return the groups that Screen Option shows for these screens of the open project."""
    listed, found = Screens(s), {}
    for number in numbers:
        listed.show(number)
        found[number] = pg.read_groups(s)
    return found


def first_bytes(path: Path) -> dict[int, int]:
    """Return the first byte of the settings of each screen in the file *path*, by the number of the screen."""
    screens = parse_project(path.read_bytes()).screens
    return {screen.number: screen.settings[0] for screen in screens}


def test_the_ea9_editor_shows_the_groups_after_an_import(tmp_path: Path) -> None:
    with Panel(PANEL_EA9_7IN) as mine:
        with Screen(FREE, "Mine"):
            pass
    write_ea9(tmp_path / "mine.eap9", mine)
    write_ea9(tmp_path / "screens.eap9", build(PANEL_EA9_7IN), TAGS)
    script = file_of_the_script(tmp_path / "script")
    owner = "live test of the password groups in EA9"
    with cd.cmore_session(owner, editor=cd.EA9, desktop_factory=pg.GroupDesktop) as (desktop, pid):
        s = cr.Session(desktop, pid, tmp_path, cr.Settings(), False, cd.EA9)
        s.start()
        s.open(tmp_path / "mine.eap9")
        assert pg.configure(s, names=NAMES) == [*GROUPS]
        imports.import_screens(s, tmp_path / "screens.eap9", True, leave_out="0001 - Start")
        imports.import_screens(s, script, True)
        names = pg.configure(s)
        found = groups_of(s, (FREE, *expected(), *OLD_GROUPS))
        s.save_as(tmp_path / "imported.eap9")
        s.close()

    # The project keeps its own names of the groups.
    assert names == [*renamed(GROUPS)]
    old = {number: renamed(groups) for number, groups in OLD_GROUPS.items()}
    assert found == {FREE: None, **expected(), **old}
    after = first_bytes(tmp_path / "imported.eap9")
    assert {number: after[number] for number in OLD_GROUPS} == first_bytes(OLD)


@pytest.fixture(scope="module")
def imported(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any]]:
    """Return a CM5 project with the screens of `build`, and what C-more showed after the imports."""
    out = tmp_path_factory.mktemp("cm5")
    write_ea9(out / "screens.eap9", build(PANEL_4IN), TAGS)
    script = file_of_the_script(out / "script")
    shutil.copyfile(BASE_T4W, out / "target.cmpv")
    shutil.copyfile(BASE_T7W, out / "large.cmpv")
    found: dict[str, Any] = {}
    owner = "live test of the password groups in 9.03"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        for source in (out / "screens.eap9", script):
            with cd.StartTurn(lock.path):
                command("convert-screens", source)
        with cd.cmore_session(owner, held=lock, desktop_factory=pg.GroupDesktop) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(out / "target.cmpv")
            # The start screen of the project is its empty screen 1.
            set_groups(s, "start", ("Managers",))
            pg.configure(s, names=NAMES, passwords=CODES)
            imports.import_screens(s, out / "screens.cmpv", True, leave_out="0001 - Start")
            s.save_as(merged := out / "merged.cmpv")
            s.close()
            s.open(merged)
            found["names"] = pg.configure(s)
            found["screens"] = groups_of(s, (START, *expected()))
            s.close()
            s.open(out / "large.cmpv")
            # Then each screen of the script keeps its number.
            Screens(s).rename(START, FREE)
            imports.import_screens(s, script.with_suffix(".cmpv"), True)
            s.save_as(tidy := out / "tidy.cmpv")
            s.close()
            s.open(tidy)
            found["script"] = groups_of(s, OLD_GROUPS)
            s.close()
    return merged, found


def test_a_cm5_project_shows_the_groups_after_the_conversion_and_the_import(
    imported: tuple[Path, dict[str, Any]],
) -> None:
    _, found = imported
    # The project keeps its own names of the groups.
    assert found["names"] == [*renamed(GROUPS)]
    assert found["screens"] == {START: ("Managers",), **expected()}


def test_the_script_of_an_old_ea9_project_gives_a_cm5_project_the_same_groups(
    imported: tuple[Path, dict[str, Any]],
) -> None:
    assert imported[1]["script"] == OLD_GROUPS


def ea9_project(out: Path) -> tuple[Path, dict[str, Any]]:
    """Return an EA9 project with the screens of `build` and the passwords of `CODES`, and what the editor showed."""
    with Panel(PANEL_EA9_7IN) as mine, Screen(START, "Start"):
        pass
    write_ea9(out / "target.eap9", mine)
    write_ea9(out / "screens.eap9", build(PANEL_EA9_7IN), TAGS)
    found: dict[str, Any] = {}
    owner = "live test of the passwords in EA9"
    with cd.cmore_session(owner, editor=cd.EA9, desktop_factory=pg.GroupDesktop) as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings(), False, cd.EA9)
        s.start()
        s.open(out / "target.eap9")
        set_groups(s, "start", ("Managers",))
        pg.configure(s, names=NAMES, passwords=CODES)
        imports.import_screens(s, out / "screens.eap9", True, leave_out="0001 - Start")
        s.save_as(merged := out / "merged.eap9")
        s.close()
        s.open(merged)
        found["screens"] = groups_of(s, (START, *expected()))
        s.close()
    return merged, found


@pytest.fixture(scope="module", params=["9.03", "6.80"])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    """The simulator of C-more 9.03 for a CM5-T4W, and that of the EA9 editor 6.80 for an EA9-T7CL."""
    out = tmp_path_factory.mktemp("simulator")
    if request.param == "9.03":
        (source, found), program = request.getfixturevalue("imported"), programs.CM5
        screens = build(PANEL_4IN)
    else:
        (source, found), program = ea9_project(tmp_path_factory.mktemp("ea9")), programs.EA9
        screens = build(PANEL_EA9_7IN)
    # A test that a screen opens without a password proves nothing if the screen has no group.
    assert found["screens"] == {START: ("Managers",), **expected()}
    shutil.copyfile(source, copy := out / f"simulated{source.suffix}")
    with cs.simulate(lambda s: s.open(copy), screens, TAGS, out, program=program) as running:
        yield running


def asks(sim: cs.Simulator) -> bool:
    """Return whether the panel shows the keypad for a password."""
    time.sleep(0.5)
    program = sim.program
    return sim.settle().at(*program.points["password title"]) == program.keypad_color


def enter(sim: cs.Simulator, code: str) -> None:
    for key in (*code, "ENT"):
        sim.tap(sim.program.points[f"password {key}"])


def go_home(sim: cs.Simulator) -> None:
    if asks(sim):
        sim.tap(sim.program.points["password ESC"])
    sim.open(HOME)
    assert not asks(sim)


def test_the_start_screen_asks_only_when_a_button_opens_it_later(sim: cs.Simulator) -> None:
    assert sim.shown == START
    assert not asks(sim)
    sim.open(HOME)
    sim.press("Start")
    assert asks(sim)
    assert sim.shown == HOME
    enter(sim, CODE)
    assert not asks(sim)
    assert sim.shown == START


@pytest.mark.parametrize(
    ("number", "code", "opens"),
    [
        (MANAGERS, CODE, True),
        (MANAGERS, OTHER_CODE, False),
        (ENGINEERS, CODE, False),
        (ENGINEERS, OTHER_CODE, True),
        (BOTH, CODE, True),
        (BOTH, OTHER_CODE, True),
        (GENERAL, CODE, True),
        (GENERAL, OTHER_CODE, False),
        (ALL, OTHER_CODE, True),
        (ALL, "1", False),
        (MANAGERS, "", False),
    ],
)
def test_a_button_to_a_screen_asks_for_the_password_of_one_of_its_groups(
    sim: cs.Simulator, number: int, code: str, opens: bool
) -> None:
    go_home(sim)
    sim.press(str(number))
    assert asks(sim)
    assert sim.shown == HOME
    enter(sim, code)
    assert asks(sim) != opens
    assert sim.shown == (number if opens else HOME)


def test_the_panel_asks_again_on_each_screen_and_for_a_screen_list(sim: cs.Simulator) -> None:
    go_home(sim)
    # A screen without a group opens without a password.
    sim.press(str(OPEN))
    assert not asks(sim)
    assert sim.shown == OPEN
    # The left half of the list is the button for the first of its screens.
    sim.press("List", part=(0.25, 0.5))
    assert asks(sim)
    assert sim.shown == OPEN
    enter(sim, CODE)
    assert sim.shown == MANAGERS
    go_home(sim)
    # The operator has just entered the password of the group that both screens have.
    sim.press(str(BOTH))
    enter(sim, CODE)
    assert sim.shown == BOTH
    sim.press("Managers")
    assert asks(sim)
    assert sim.shown == BOTH


@pytest.mark.parametrize("number", WINDOWS)
def test_a_window_with_a_group_opens_without_a_password(sim: cs.Simulator, number: int) -> None:
    # The place counts from the lower edge of the title bar, and the contents start one pixel further in.
    window = cs.Window(number, WINDOW_AT[0] + 1, TITLE_HEIGHT + WINDOW_AT[1] + 1)
    go_home(sim)
    sim.press(str(number))
    assert not asks(sim)
    assert sim.value(f"Show_{number}", window) == 1
    sim.press("Close", window=window)
    assert sim.value(f"Show_{number}", window) is None
