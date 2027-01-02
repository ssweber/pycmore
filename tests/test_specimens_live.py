"""Live tests of the specimen sheets: each setting changes the picture in C-more's simulators.

One session for each program shows all variants of a sheet. `devtools/specimen_page.py` saves the same pictures for a
person to look at. The tests run only with ``PYCMORE_LIVE=1``. What a simulator shows is no proof for a panel.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import specimen_pictures
import specimens

from pycmore.ea9 import _drawings

pytestmark = pytest.mark.cmore
# `tests/conftest.py` replaces this function, so that no other test finds the program.
PROGRAM = _drawings.micro_folder


@pytest.fixture(autouse=True)
def installed(monkeypatch: pytest.MonkeyPatch, keep_drawings_of_the_computer_out: None) -> None:
    """Let a `lamp` find the drawings of the installed C-more Micro."""
    monkeypatch.setattr(_drawings, "micro_folder", PROGRAM)


@pytest.mark.parametrize("program", specimens.PROGRAMS)
@pytest.mark.parametrize("function", specimens.SHEETS)
def test_each_variant_looks_different_in_the_simulator(
    function: str, program: str, tmp_path: Path
) -> None:
    sheet = specimens.sheet(function)
    if program not in specimens.programs(sheet):
        pytest.skip(f"{specimens.PROGRAMS[program].long} has no {function}.")
    pictures = specimen_pictures.photograph(sheet, program, tmp_path)
    assert list(specimens.problems(sheet, program, pictures)) == []
    moved = specimen_pictures.moved_numbers(sheet, program, lambda each, _: pictures[each.key])
    assert list(moved) == []
