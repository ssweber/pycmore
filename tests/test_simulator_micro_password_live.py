"""Live test of ``password=`` of `Screen` in EA1-PGM 4.51 and in its simulator of an EA3-T4CL.

It imports the screens of `write_micro` into another project, as a user does. Only that project has the made-up password
of `micro_passwords`, for the group Managers. So the test also shows that the import keeps the passwords of the project.

The test runs only with ``PYCMORE_LIVE=1``. No panel has shown these results.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_runner as cr  # noqa: E402
import cmore_simulator as cs  # noqa: E402
import micro_import_screens  # noqa: E402
import micro_passwords  # noqa: E402
from simulator_programs import T4CL  # noqa: E402

from pycmore.ea9._passwords import PasswordGroups  # noqa: E402
from pycmore.ea9.micro import read_micro, write_micro  # noqa: E402
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, row, screen_button, text  # noqa: E402

pytestmark = pytest.mark.cmore

ASKS = (
    128,
    128,
    128,
)  # The color of the keypad at `BESIDE_THE_KEYS`, a point where the screens have another one.
BESIDE_THE_KEYS = (110, 100)


def test_the_simulator_asks_for_the_password_of_a_group_after_an_import(tmp_path: Path) -> None:
    # The simulator starts with screen 1.
    with Panel(PANEL_EA3_4IN) as old, Screen(1, "Old", password="Managers"):
        text("Old")
    with Panel(PANEL_EA3_4IN) as hmi:
        # The import leaves this one out. It is here because "Main" has a button for it.
        with Screen(1, "Old", password="Managers"):
            text("Old")
        with Screen(2, "Main"), row():
            screen_button("Shared", to="Shared")
            screen_button("General", to="General")
            screen_button("Old", to="Old")
        with Screen(3, "Shared", password=["Managers", "Engineers"], back="Main"):
            text("Here")
        with Screen(4, "General", password="General", back="Main"):
            text("Here")
    target, source = tmp_path / "target.mgp", tmp_path / "source.mgp"
    write_micro(target, old)
    write_micro(source, hmi)

    def open_project(s: cr.Session) -> None:
        s.open(target)
        micro_passwords.set_password(s, 1)
        names = [f"{screen.number:03} - {screen.title}" for screen in hmi.screens[1:]]
        micro_import_screens.import_screens(s, source, names, [])

    with cs.simulate(open_project, hmi.screens, [], tmp_path, program=T4CL) as sim:

        def asks() -> bool:
            return sim.settle().at(*BESIDE_THE_KEYS) == ASKS

        def press(name: str) -> None:
            sim.press(name)
            sim.wait(f"The simulator did not ask for the password of {name!r}", asks)
            assert sim.shown == 2

        def enter() -> None:
            for key in (*micro_passwords.PASSWORD, "ENT"):
                sim.tap(sim.program.points[f"password {key}"])

        # The start screen shows without a password. A button to the same screen asks for it.
        assert sim.shown == 1
        assert not asks()
        sim.open(2)
        press("Old")
        sim.tap(sim.program.points["password ESC"])
        sim.wait("ESC did not close the keypad", lambda: not asks())
        # Of the two groups, only Managers has the password that the test types.
        press("Shared")
        enter()
        sim.wait("The password of Managers did not open the screen", lambda: sim.shown == 3)
        # The simulator asks again after each return.
        sim.press("Back")
        sim.wait("Back did not open the first screen", lambda: sim.shown == 2)
        press("Shared")
        sim.tap(sim.program.points["password ESC"])
        sim.wait("ESC did not close the keypad", lambda: not asks())
        press("General")
        enter()
        assert sim.shown == 2

    # `simulate` saved the project after the import.
    saved = read_micro(tmp_path / "simulated.mgp").screens
    assert {each.title: PasswordGroups.of(each.settings).names for each in saved} == {
        "Old": ["Managers"],
        "Main": [],
        "Shared": ["Managers", "Engineers"],
        "General": ["General"],
    }
