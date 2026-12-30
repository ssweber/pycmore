"""Check that a run of the EA9 editor 6.80, or of its simulator, changed no file of the user's.

`take` records the files and settings that the two programs can change. `guard` compares two such records, as
`micro_state.guard` does for C-more Micro. Use it for a run of the simulator.

The user allowed the simulator to write into `DEFAULT`, and a run to delete the files that it made there. So
`guard` first deletes each file in that folder that did not exist before the run. It deletes no folder there.
If a file from before the run changed there, the run fails.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import cmore_desktop as cd
import micro_state
from ended_runs import is_plain

#: The folder that the simulator uses for the SD cards and the USB stick of the panel.
DEFAULT = Path.home() / "Documents" / "AutomationDirect" / "C-more" / "Simulation" / "Default"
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


@contextmanager
def guard(result: dict[str, Any]) -> Generator[None]:
    """Compare the user's files and settings before and after the ``with`` block, as `micro_state.guard` does.

    First delete the new files in `DEFAULT`, and put their paths into *result* as ``simulator_files``. A file
    that Windows does not delete stays, and then the run fails. A new folder in `DEFAULT` stays, and the run
    does not fail.

    The function cannot tell who made a file. So do not use it while the user runs the simulator of 6.80.
    """
    known: dict[str, tuple[int | None, int]] = {}

    def look() -> micro_state.State:
        state = take()
        if not known:
            known.update(state.files)
            return state
        made = [
            path
            for path, (size, _) in state.files.items()
            if size is None
            and path not in known
            and Path(path).is_relative_to(DEFAULT)
            and is_plain(Path(path), stat.S_IFDIR)
        ]
        for path in made:
            del state.files[path]
        return state

    with micro_state.guard(result, look):
        try:
            yield
        finally:
            result["simulator_files"] = _delete_new_files(known)


def _delete_new_files(known: dict[str, tuple[int | None, int]]) -> list[str]:
    """Delete the files in `DEFAULT` that are not in *known*, and return the paths of all new ones.

    Delete nothing if a part of the path of `DEFAULT` is a link. Follow no link in the folder.
    """
    if DEFAULT.resolve() != Path.home().resolve() / DEFAULT.relative_to(Path.home()):
        return []
    new = [path for path in _plain_files(DEFAULT) if str(path) not in known]
    for path in new:
        if not path.resolve().is_relative_to(DEFAULT.resolve()):
            continue
        try:
            path.unlink()
        except OSError:  # The comparison after this names the file.
            continue
    return [str(path) for path in new]


def _plain_files(folder: Path) -> Generator[Path]:
    """Yield each file below *folder* that is no link. Do not look into a folder that is a link."""
    if not is_plain(folder, stat.S_IFDIR):
        return
    for path in sorted(folder.iterdir()):
        if is_plain(path, stat.S_IFREG):
            yield path
        else:
            yield from _plain_files(path)
