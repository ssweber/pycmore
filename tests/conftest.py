"""Skip tests marked ``cmore`` unless the user asks for live C-more runs."""

import os
from pathlib import Path

import pytest

EA_PGM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("PYCMORE_LIVE") == "1":
        # A user who asked for live runs gets an error, not a green run of skips.
        if not EA_PGM.is_file():
            raise pytest.UsageError(f"PYCMORE_LIVE=1, but C-more 9.03 is not at {EA_PGM}.")
        return
    skip = pytest.mark.skip(reason="set PYCMORE_LIVE=1 to run tests that drive C-more")
    for item in items:
        if "cmore" in item.keywords:
            item.add_marker(skip)
