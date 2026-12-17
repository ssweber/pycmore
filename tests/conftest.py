"""Skip tests marked ``cmore`` unless the user asks for live C-more runs."""

import os
from pathlib import Path

import pytest

EA_PGM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")


def live_reason() -> str | None:
    """Return why live C-more tests cannot run here, or None if they can."""
    if os.environ.get("PYCMORE_LIVE") != "1":
        return "set PYCMORE_LIVE=1 to run tests that drive C-more"
    if not EA_PGM.is_file():
        return f"C-more 9.03 is not installed ({EA_PGM} is missing)"
    return None


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    reason = live_reason()
    if reason is None:
        return
    skip = pytest.mark.skip(reason=reason)
    for item in items:
        if "cmore" in item.keywords:
            item.add_marker(skip)
