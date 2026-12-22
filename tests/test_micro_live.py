"""Live tests that EA1-PGM 4.51 opens and saves an `.mgp` file that pycmore wrote.

    PYCMORE_LIVE=1 uv run pytest tests/test_micro_live.py

The file is the blank base with one text on its screen, so the tests need no sample project.
"""

from __future__ import annotations

import gzip
import struct
import sys
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import micro_base  # noqa: E402

from pycmore.ea9._container import MICRO  # noqa: E402
from pycmore.ea9._fonts import Font, add_fonts  # noqa: E402
from pycmore.ea9._records import (  # noqa: E402
    ObjectRecord,
    Property,
    format_project,
    parse_project,
)

pytestmark = pytest.mark.cmore


@pytest.fixture(autouse=True)
def _program() -> None:
    if not cd.MICRO.exe.is_file():
        pytest.fail(f"These tests need C-more Micro 4.51, and there is no {cd.MICRO.exe}.")


FONT = Font("Arial", 9)
TEXT = ObjectRecord(
    "StaticText",
    (20, 20, 150, 44),
    (
        Property(0x61F6, "PyText"),
        Property(0x628B, "Written in Python" + "\t" * 8),
        Property(0x312D, 0),  # The number of FONT.
    ),
)


def _project() -> bytes:
    base = parse_project(gzip.decompress(micro_base.BASE.read_bytes()), MICRO)
    first, *others = base.sections
    assert first is not None
    first, fonts = add_fonts(first, [FONT])
    assert fonts == {FONT: 0}
    screen = replace(base.screens[0], title="From Python", objects=(TEXT,))
    return format_project(replace(base, sections=(first, *others), screens=(screen,)), MICRO)


def test_ea1_pgm_opens_and_saves_a_project_that_pycmore_wrote(tmp_path: Path) -> None:
    project = tmp_path / "written.mgp"
    project.write_bytes(_project())
    out = tmp_path / "out"
    result = cr.open_project(project, out, save_as="saved.mgp", editor=cd.MICRO)
    assert result["status"] == "ok", result["error"]
    assert result["changed_outside"] == {"files": [], "registry": []}
    saved = parse_project((out / "saved.mgp").read_bytes(), MICRO)
    [screen] = saved.screens
    assert (screen.number, screen.title) == (1, "From Python")
    [text] = screen.objects
    assert (text.type_name, text.rect) == (TEXT.type_name, TEXT.rect)
    assert set(TEXT.properties) <= set(text.properties)


def test_ea1_pgm_refuses_a_wrong_checksum(tmp_path: Path) -> None:
    data = bytearray(_project())
    data[struct.unpack_from("<I", data)[0] + 30] ^= 1
    project = tmp_path / "wrong.mgp"
    project.write_bytes(data)
    result = cr.open_project(project, tmp_path / "out", editor=cd.MICRO)
    assert result["status"] == "failed"
    assert "not in a recognizable format" in result["error"]
