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

pytestmark = pytest.mark.cmore


@pytest.mark.parametrize("program", specimens.PROGRAMS)
@pytest.mark.parametrize("function", specimens.SHEETS)
def test_each_variant_looks_different_in_the_simulator(
    function: str, program: str, tmp_path: Path
) -> None:
    sheet = specimens.sheet(function)
    pictures = specimen_pictures.photograph(sheet, program, tmp_path)
    assert list(specimens.problems(sheet, program, pictures)) == []
