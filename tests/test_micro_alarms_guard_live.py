"""Live test of the commands with `--alarms` and of `write_micro_alarms` while a real EA1-PGM 4.51 is open.

`push` and `write_micro_alarms` refuse. `pull` and `diff` read the saved file and name the time of the save.

    PYCMORE_LIVE=1 uv run pytest tests/test_micro_alarms_guard_live.py

EA1-PGM opens a project on the runner's hidden desktop. The commands run in this process, on a thread on the same
desktop, and ask the real `Win32System`. It lists only the windows of the desktop of its thread. So a C-more Micro that
the user has open on their own desktop changes nothing here. If another Windows user of this computer has C-more Micro
open, pycmore refuses on every desktop, and this test fails.
"""

from __future__ import annotations

import ctypes
import io
import json
import sys
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import micro_state  # noqa: E402

from pycmore.cli import EXIT_CMORE, EXIT_OK, Env, main  # noqa: E402
from pycmore.ea9._alarm_file import AlarmFileError  # noqa: E402
from pycmore.ea9.micro import read_micro, write_micro  # noqa: E402
from pycmore.live._cmore import pids_shown  # noqa: E402
from pycmore.live._editors import MICRO  # noqa: E402
from pycmore.live._win32 import Win32System  # noqa: E402
from pycmore.screens import MicroAlarm, when, write_micro_alarms  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402

from .micro_candidates import micro_screen  # noqa: E402
from .test_cli_live import on_desktop  # noqa: E402
from .test_micro_alarms_live import NoPrograms  # noqa: E402

pytestmark = pytest.mark.cmore

OLD, PUSHED, WRITTEN = (
    (MicroAlarm(text, when("PUMP", "==", 1)),) for text in ("Old", "Pushed", "Written")
)


@contextmanager
def _kept_desktop(name: str) -> Generator[Any]:
    """Yield the desktop *name* for `on_desktop`. It stays after the session of EA1-PGM has closed its own handle."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.OpenDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    user32.OpenDesktopW.restype = ctypes.c_void_p
    user32.CloseDesktop.argtypes = [ctypes.c_void_p]
    handle = user32.OpenDesktopW(name, 0, False, cd.GENERIC_ALL)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield SimpleNamespace(_desktop=handle)
    finally:
        user32.CloseDesktop(handle)


def _run(*argv: str, env: Env | None = None) -> tuple[int, dict[str, Any]]:
    """Run a command and return its exit code and its JSON output. Without *env*, it asks the real Windows."""
    env = env or Env()
    env.out = io.StringIO()
    code = main([*argv, "--json"], env)
    return code, json.loads(env.out.getvalue())


def _files(folder: Path) -> dict[str, bytes]:
    return {str(path): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def test_nothing_writes_the_alarms_until_ea1_pgm_has_ended(tmp_path: Path) -> None:
    if not cd.MICRO.exe.is_file():
        pytest.fail(f"This test needs C-more Micro 4.51, and there is no {cd.MICRO.exe}.")
    plant = tmp_path / "plant"
    plant.mkdir()
    project, workspace = plant / "line3.mgp", plant / "workspace"
    tags = [Tag("PUMP", TagDataType.DISCRETE)]
    write_micro(project, [micro_screen(1, "Main")], tags, alarms=OLD)
    pull = ("pull", str(workspace), "--alarms", str(project))
    diff = ("diff", str(workspace), "--alarms")
    push = ("push", str(workspace), "--alarms")
    # Without a workspace, `diff` and `push` would refuse for another reason.
    code, result = _run(*pull, env=Env(system=lambda: NoPrograms(tmp_path)))
    assert code == EXIT_OK, result
    alarms = workspace / "alarms.json"
    edited = alarms.read_text(encoding="utf-8").replace('"Old"', '"Pushed"')
    alarms.write_text(edited, encoding="utf-8")

    owner = "live test of the guard for the alarms"
    with (
        cd.CmoreLock(cd.default_lock_path(), owner, micro=True) as lock,
        micro_state.guard({}),
        ExitStack() as stack,
    ):
        with cd.cmore_session(owner, editor=cd.MICRO, held=lock) as (desktop, pid):
            session = cr.Session(desktop, pid, tmp_path, cr.Settings(), False, cd.MICRO)
            session.start()
            session.open(project)
            assert isinstance(desktop, cd.Win32Desktop)
            kept = stack.enter_context(_kept_desktop(desktop.name))
            before = _files(plant)
            code, result = on_desktop(kept, partial(_run, *diff))
            assert (code, len(result["changes"])) == (EXIT_OK, 1), result
            (note,) = result["warnings"]
            assert note.startswith("C-more Micro is open, and line3.mgp was last saved on ")
            code, result = on_desktop(kept, partial(_run, *push))
            assert code == EXIT_CMORE, result
            assert result["error"]["code"] == "cmore_open"
            assert f"(process ID {pid})" in result["error"]["message"]
            with pytest.raises(AlarmFileError, match=rf"\(process ID {pid}\)") as refused:
                on_desktop(kept, lambda: write_micro_alarms(project, WRITTEN))
            assert refused.value.code == "cmore_open"
            assert _files(plant) == before
            code, result = on_desktop(kept, partial(_run, "pull", str(plant / "second"), *pull[2:]))
            assert (code, result["warnings"]) == (EXIT_OK, [note]), result
            assert '"Old"' in (plant / "second" / "alarms.json").read_text(encoding="utf-8")

            # This thread is on the desktop of the user, where the hidden EA1-PGM shows no window.
            system = Win32System()
            assert pid in system.programs()
            assert pid not in pids_shown(system, MICRO)

        assert pid not in Win32System().programs()
        code, result = on_desktop(kept, partial(_run, *diff))
        assert (code, len(result["changes"])) == (EXIT_OK, 1), result
        code, result = on_desktop(kept, partial(_run, *push))
        assert (code, result["written"]) == (EXIT_OK, True), result
        assert read_micro(project).alarms == PUSHED
        assert on_desktop(kept, lambda: write_micro_alarms(project, WRITTEN)) is not None
        assert read_micro(project).alarms == WRITTEN
        code, result = on_desktop(kept, partial(_run, *pull))
        assert code == EXIT_OK, result
        assert '"Written"' in alarms.read_text(encoding="utf-8")
