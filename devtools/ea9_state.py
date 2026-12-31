"""What a run of the EA9 editor 6.80, or of its simulator, may not change: files and settings of the user's.

Pass `take` to `micro_state.guard`, which compares the files and the settings before and after a run.

The simulator may write into ``Simulation\\Default`` in the C-more folder in Documents. Nobody can tell whether
a run, the user's own simulator or Explorer made a file there. So a run deletes nothing. If a file or a folder
there is new, changed or gone, the guard fails the run and names it. It compares at the end of a run, so nothing
compares after a run that was killed.
"""

from __future__ import annotations

import os
from pathlib import Path

import cmore_desktop as cd
import micro_state

_KEYS = tuple(
    rf"Software\WinSystem\{name}" for name in ("EA-PGM 6.80.0.0", "EA-RUN", "EA-Run 6.80.0.0")
)


def user_folders() -> list[Path]:
    """Return the folders of the user that the editor or its simulator can write into.

    They are the program folder, its folder in ``VirtualStore``, and the C-more folders in Documents.
    """
    program = cd.EA9.exe.parent
    local = Path(os.environ["LOCALAPPDATA"]) / "VirtualStore" / program.relative_to(program.anchor)
    # A project of the EA9 editor names a backup folder below the one in Public.
    homes = (Path.home(), Path(os.environ["PUBLIC"]))
    return [program, local, *(h / "Documents" / "AutomationDirect" / "C-more" for h in homes)]


def take() -> micro_state.State:
    """Return the state of `user_folders` and of the settings of the editor and its simulator."""
    state = micro_state.take(user_folders(), _KEYS[0])
    for key in _KEYS[1:]:
        state.registry.update(micro_state.take([], key).registry)
    return state
