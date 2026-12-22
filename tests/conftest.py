"""Skip the tests that need an installed C-more editor unless the user asks for them."""

import os
from pathlib import Path

import pytest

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
            if mark in item.keywords:
                item.add_marker(skip)
