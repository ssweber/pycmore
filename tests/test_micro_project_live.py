"""Live tests that EA1-PGM 4.51 opens, saves and imports the projects of `write_micro`.

    PYCMORE_LIVE=1 uv run pytest tests/test_micro_project_live.py

`devtools/micro_run_screens.py` runs the tests that have not passed yet. Only one run at a time may use
EA1-PGM. A run of EA-PGM 9.03 may go on beside it.

The projects are those of `tests/micro_candidates.py`. Each run saves a picture of EA1-PGM in its folder.
A picture shows only the left half of one screen. So `test_ea1_pgm_draws_the_screen` writes a project for
each part of a screen. It also writes `expected1.txt` and so on, which say what each object must look
like. Compare each picture with its file, because a setting whose number means something else in EA1-PGM
passes every other test.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

from pycmore.ea9 import micro  # noqa: E402
from pycmore.ea9._container import MICRO  # noqa: E402
from pycmore.ea9._fonts import Font, _read_list  # noqa: E402
from pycmore.ea9._records import parse_project  # noqa: E402
from pycmore.ea9._rect import Rect  # noqa: E402
from pycmore.ea9.micro import write_micro  # noqa: E402
from pycmore.ea9.objects import Caption, PushButton, Screen, StaticText  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402

from . import micro_candidates as candidates  # noqa: E402
from .micro_candidates import micro_screen  # noqa: E402

pytestmark = pytest.mark.cmore

SCREENS = candidates.screens()
FONT = Font("Arial", 9)


@pytest.fixture(autouse=True)
def _program() -> None:
    if not cd.MICRO.exe.is_file():
        pytest.fail(f"These tests need C-more Micro 4.51, and there is no {cd.MICRO.exe}.")


def _saved(tmp_path: Path, project: Path, name: str = "out") -> bytes:
    """Return the file that EA1-PGM saves after it opened *project*. The folder *name* has the pictures."""
    out = tmp_path / name
    result = cr.open_project(project, out, save_as="saved.mgp", record=True, editor=cd.MICRO)
    assert result["status"] == "ok", result["error"]
    assert result["changed_outside"] == {"files": [], "registry": []}
    return (out / "saved.mgp").read_bytes()


@pytest.mark.parametrize("click", micro._CLICKS)
def test_ea1_pgm_keeps_every_setting_and_tag(tmp_path: Path, click: Any) -> None:
    project = tmp_path / "written.mgp"
    write_micro(project, SCREENS, candidates.TAGS, click=click)
    saved = _saved(tmp_path, project)
    assert candidates.differences(project.read_bytes(), saved) == []


@pytest.mark.parametrize("screen", SCREENS, ids=lambda screen: screen.title)
def test_ea1_pgm_draws_the_screen(tmp_path: Path, screen: Screen) -> None:
    # The other screens stay blank, because the screen buttons need them. The screen gets the number 1.
    others = [
        micro_screen(s.number, s.title) for s in SCREENS if s.number not in (1, screen.number)
    ]
    if screen.number != 1:
        others.append(micro_screen(screen.number, SCREENS[0].title))
    for number, page in enumerate(candidates.pages(screen), 1):
        project = tmp_path / f"page{number}.mgp"
        write_micro(project, [page, *others], candidates.TAGS, click="serial")
        lines = "\n".join(candidates.expected(page))
        (tmp_path / f"expected{number}.txt").write_text(lines + "\n", encoding="utf-8")
        _saved(tmp_path, project, f"out{number}")
        assert list((tmp_path / f"out{number}" / "record").glob("*.png"))


def test_ea1_pgm_draws_and_keeps_each_font(tmp_path: Path) -> None:
    for number, page in enumerate(candidates.font_pages(), 1):
        project = tmp_path / f"page{number}.mgp"
        write_micro(project, [page], [], click="serial")
        lines = "\n".join(candidates.expected(page))
        (tmp_path / f"expected{number}.txt").write_text(lines + "\n", encoding="utf-8")
        saved = _saved(tmp_path, project, f"out{number}")
        written, kept = (
            [(font.name, font.charset, font.size, font.flags) for font in _read_list(section)[0]]
            for file in (project.read_bytes(), saved)
            if (section := parse_project(file, MICRO).sections[0]) is not None
        )
        assert set(written) <= set(kept)


def test_an_import_brings_the_screens_and_tags(tmp_path: Path) -> None:
    source, target = tmp_path / "source.mgp", tmp_path / "target.mgp"
    write_micro(source, SCREENS, candidates.TAGS, click="serial")
    own = micro_screen(900, "Own", (StaticText("ST", Rect(4, 4, 90, 30), content=Caption("Own")),))
    write_micro(target, [own], [Tag("OWN TAG", TagDataType.DISCRETE)], click="serial")
    out = tmp_path / "out"
    script = ROOT / "devtools" / "micro_import_screens.py"
    command = [sys.executable, str(script), str(target), str(source), "--out", str(out), "--tags"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["changed_outside"] == {"files": [], "registry": []}
    # The target keeps its own screen and tag. Everything else is that of the source.
    found = candidates.differences(source.read_bytes(), (out / "imported.mgp").read_bytes())
    screens = [screen.number for screen in SCREENS]
    own_tag = "tag 'OWN TAG': only in the second file"
    assert sorted(found) == sorted([own_tag, f"screens {screens} -> {[*screens, 900]}"])


def test_ea1_pgm_keeps_a_tag_name_in_small_letters(tmp_path: Path) -> None:
    tag = Tag("Pump1_Start", TagDataType.DISCRETE, "C1", "DEV001", 113)
    button = PushButton("PB", Rect(10, 10, 100, 60), tag=tag.tag_name)
    button = replace(button, off=Caption(text="Start", font=FONT))
    project = tmp_path / "written.mgp"
    write_micro(project, [micro_screen(1, "Main", (button,))], [tag], click="serial")
    saved = _saved(tmp_path, project)
    rows = candidates.tag_rows(parse_project(saved, MICRO))
    assert [row["TagName"] for n, row in rows.items() if n < 30001] == ["Pump1_Start"]
