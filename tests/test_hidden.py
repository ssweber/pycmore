"""Tests of the rules of src/pycmore/live/_hidden.py that differ from the runner's, and of
what importing pycmore loads.

tests/test_cmore_desktop.py tests the other rules, through the runner's desktop. That desktop
extends the one in _hidden.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import visible_probe as vp  # noqa: E402

from pycmore.live import _hidden  # noqa: E402

COMMANDS = {40362: "Open Project", 40363: "Close Project", 40365: "Save Project As"}
PID = 4242


class FakeHidden(_hidden.Desktop):
    """A desktop with the package's rules that records what they let through.

    Every hwnd belongs to the launched process ``PID``, except for hwnd 99.
    """

    def __init__(self) -> None:
        self.commands: list[tuple[int, int]] = []
        self.shutdowns = 0

    def _launch(self, exe: Path, temp: Path) -> int:
        (temp / "CMv9 (00000100)").mkdir()
        return PID

    def _post_command(self, hwnd: int, command_id: int) -> None:
        self.commands.append((hwnd, command_id))

    def _send_click(self, hwnd: int, timeout: float) -> bool:
        raise NotImplementedError

    def file_version(self, exe: Path) -> tuple[int, int, int, int] | None:
        return 9, 3, 0, 111

    def cmore_processes(self) -> list[int]:
        return []

    def launched(self) -> set[int]:
        return {PID}

    def window_pid(self, hwnd: int) -> int | None:
        return 1 if hwnd == 99 else PID

    def class_name(self, hwnd: int) -> str:
        return "Button"

    def alive(self, pid: int) -> bool:
        return self.shutdowns == 0

    def shutdown(self) -> None:
        self.shutdowns += 1

    def windows(self, pid: int) -> list[_hidden.Window]:
        return []

    def controls(self, hwnd: int) -> list[_hidden.Control]:
        return []

    def read_text(self, hwnd: int) -> str | None:
        return None

    def _set_text(self, hwnd: int, text: str) -> bool:
        raise NotImplementedError

    def accessible(self, hwnd: int) -> _hidden.Accessible | None:
        return None

    def screenshot(self, hwnd: int, path: Path) -> bool:
        return False


# ---------------------------------------------------------------- the two lists of commands


def test_the_package_sends_three_commands() -> None:
    desktop = FakeHidden()
    for command_id, name in COMMANDS.items():
        assert desktop.command(1, command_id) == name
    assert desktop.commands == [(1, command_id) for command_id in COMMANDS]


@pytest.mark.parametrize(
    "command_id", sorted((set(cd.ALLOWED_COMMANDS) | set(cd._NEVER) | {12345}) - set(COMMANDS))
)
def test_the_package_refuses_every_other_command(command_id: int) -> None:
    desktop = FakeHidden()
    with pytest.raises(_hidden.ForbiddenCommandError) as caught:
        desktop.command(1, command_id)
    assert str(caught.value) == (
        f"pycmore refused to send WM_COMMAND {command_id}. To the C-more that it starts itself, "
        "it sends only these commands: Open Project, Close Project, Save Project As."
    )
    assert desktop.commands == []


def test_the_package_refuses_a_command_to_a_window_of_another_process() -> None:
    desktop = FakeHidden()
    with pytest.raises(_hidden.ForbiddenCommandError, match="did not launch"):
        desktop.command(99, _hidden.OPEN_PROJECT)
    assert desktop.commands == []


def test_the_package_and_the_runner_each_keep_their_own_list() -> None:
    for ours in (_hidden.Desktop, _hidden.Win32Desktop):
        assert ours.allowed_commands == COMMANDS
    for runners in (cd.Desktop, cd.Win32Desktop, vp.VisibleDesktop):
        assert runners.allowed_commands is cd.ALLOWED_COMMANDS
    # The runner's Win32Desktop looks in the package's Win32Desktop before the runner's Desktop.
    assert "allowed_commands" not in vars(_hidden.Win32Desktop)
    assert "command" not in vars(_hidden.Win32Desktop)
    assert set(COMMANDS) < set(cd.ALLOWED_COMMANDS)


def test_nothing_can_add_a_command_to_the_list_of_the_package() -> None:
    with pytest.raises(TypeError):
        _hidden.Desktop.allowed_commands[cd.EVENT_MANAGER] = "Event Manager"  # ty: ignore


@pytest.mark.skipif(sys.platform != "win32", reason="Win32Desktop runs only on Windows")
def test_the_win32_desktop_of_the_package_refuses_the_runners_commands() -> None:
    desktop = _hidden.Win32Desktop()
    try:
        with pytest.raises(_hidden.ForbiddenCommandError, match="pycmore refused"):
            desktop.command(1, cd.EVENT_MANAGER)
        with pytest.raises(_hidden.ForbiddenCommandError, match="did not launch"):
            desktop.command(1, _hidden.OPEN_PROJECT)
    finally:
        desktop.shutdown()


# ---------------------------------------------------------------- the session


def test_a_session_yields_the_desktop_of_its_factory_and_deletes_its_temp_folder() -> None:
    fake = FakeHidden()
    with _hidden.hidden_session(lambda: fake) as (desktop, pid):
        assert desktop is fake
        assert pid == PID
        folder = fake.temp_folder
        assert folder is not None and folder.name.startswith("pycmore-ea-")
        assert (folder / "CMv9 (00000100)").is_dir()
        assert fake.commands == []
        assert fake.shutdowns == 0
    assert fake.shutdowns == 1
    assert not folder.exists()


def test_ctrl_c_at_the_start_of_the_cleanup_still_ends_ea_pgm() -> None:
    class Interrupted(FakeHidden):
        searches = 0

        def cmore_processes(self) -> list[int]:
            self.searches += 1
            if self.searches == 2:  # The first search is at the start of the session.
                raise KeyboardInterrupt
            return []

    fake = Interrupted()
    with pytest.raises(KeyboardInterrupt):
        with _hidden.hidden_session(lambda: fake):
            assert fake.shutdowns == 0
    assert fake.shutdowns == 1
    assert fake.temp_folder is not None and not fake.temp_folder.exists()


# ---------------------------------------------------------------- imports


def test_importing_pycmore_and_its_command_does_not_load_the_hidden_desktop() -> None:
    code = "import sys, pycmore, pycmore.cli; print('pycmore.live._hidden' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "False"
