"""Tests of devtools/ea9_neighbor.py. The addresses are from 192.0.2.0/24, which is reserved for examples."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import ea9_neighbor  # noqa: E402

SAVED, NOW = "192.0.2.7", "192.0.2.8"
PANEL, OTHER = "00D07C000001", "00D07C000002"


@pytest.mark.parametrize(
    ("table", "starts"),
    [
        ({}, True),
        ({NOW: PANEL}, True),
        ({SAVED: PANEL, NOW: PANEL}, True),
        ({SAVED: OTHER, NOW: PANEL}, False),
        ({SAVED: OTHER}, False),  # Nobody knows which device is the panel.
    ],
)
def test_only_the_panel_may_have_the_saved_address(table: dict[str, str], starts: bool) -> None:
    text = ea9_neighbor.problem([f"{SAVED}\t"], {SAVED, NOW}, table)
    assert (text == "") == starts
    assert SAVED not in text


def test_an_entry_without_a_device_is_left_out() -> None:
    rows = [
        {"IPAddress": SAVED, "LinkLayerAddress": "00-00-00-00-00-00", "State": "Unreachable"},
        {"IPAddress": NOW, "LinkLayerAddress": "00-d0-7c-00-00-01", "State": "Stale"},
        {"IPAddress": "192.0.2.9", "LinkLayerAddress": None, "State": "Incomplete"},
    ]
    assert ea9_neighbor.known(rows) == {NOW: PANEL}
