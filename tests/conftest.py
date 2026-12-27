"""Skip the tests marked ``cmore`` or ``ea9`` unless the user asks for them, and let sessions on a
fake desktop start at once."""

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from pycmore.ea9 import _drawings, _theme_file
from pycmore.live._programs import ProgramError

from .jet_memory import remembered

REPOSITORY = Path(__file__).resolve().parents[1]
FOLDER = Path(r"C:\Program Files (x86)\AutomationDirect")
EA_PGM = FOLDER / "C-more HMI Ver9.03" / "EA-PGM.exe"
# The marker, the variable that asks for its tests, what they do, and the program that they need.
MARKS = (
    ("cmore", "PYCMORE_LIVE", "drive C-more", EA_PGM),
    ("ea9", "PYCMORE_EA9", "read the EA9 editor", FOLDER / "C-more_EA9_V6" / "EA-PGM.exe"),
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for mark, variable, what, program in MARKS:
        if os.environ.get(variable) == "1":
            # A user who asked for these tests gets an error, not a green run of skips.
            if not program.is_file():
                raise pytest.UsageError(f"{variable}=1, but there is no {program}.")
            continue
        skip = pytest.mark.skip(reason=f"set {variable}=1 to run tests that {what}")
        for item in items:
            if item.get_closest_marker(mark):
                item.add_marker(skip)


@pytest.fixture(autouse=True)
def keep_drawings_of_the_computer_out(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let no test find the drawings of an installed C-more Micro, so that a result is the same everywhere."""

    def missing(script: str = "") -> Path:
        raise ProgramError("no_cmore", "pycmore did not find C-more Micro 4.51.")

    monkeypatch.setattr(_drawings, "micro_folder", missing)


@pytest.fixture(autouse=True)
def keep_theme_files_of_the_computer_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """End the search for a ``pycmore.toml`` at the repository and at the folder of the temporary files.

    Skip the ``pyproject.toml`` of the repository, because it has no theme. Without this, each `panel` that
    gets no theme parses the whole file.
    """
    ends = (REPOSITORY, tmp_path_factory.getbasetemp().resolve())
    is_last, read = _theme_file._is_last, _theme_file._read
    own = REPOSITORY / "pyproject.toml"
    monkeypatch.setattr(_theme_file, "_is_last", lambda folder: folder in ends or is_last(folder))
    monkeypatch.setattr(
        _theme_file, "_read", lambda path, small: None if path == own else read(path, small)
    )


@pytest.fixture(scope="session", autouse=True)
def jet_memory() -> Iterator[None]:
    """Let the tests ask the Jet database only once for each database and request.

    A run with live tests always asks, because there a program can have the database open. So does
    `tests/test_jet_worker.py`.
    """
    if any(os.environ.get(variable) == "1" for _, variable, _, _ in MARKS):
        yield
        return
    with remembered():
        yield


@pytest.fixture(autouse=True)
def start_without_waiting(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep ``cmore_session`` from asking the Desktop Window Manager and from waiting for the
    windows of a fake EA-PGM. Tests that start C-more keep both waits."""
    runner = sys.modules.get("cmore_desktop")
    if runner is not None and not request.node.get_closest_marker("cmore"):
        monkeypatch.setattr(runner, "_frame_delay", lambda timeout: 0.0)
        monkeypatch.setattr(runner, "_SHOWN_TIMEOUT", 0.0)
