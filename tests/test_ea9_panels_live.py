"""Live tests of each panel size: an import into a blank project of that size keeps every place.

    PYCMORE_LIVE=1 uv run pytest tests/test_ea9_panels_live.py

For a CM5 panel, a hidden C-more 9.03 makes a blank project, converts the `.eap9` file of
`tests/panel_candidates.py` and imports its screen. The test reads the edges of each object from the Property
List, as `devtools/ea9_sheet.py` does. For a C-more Micro, EA1-PGM makes the blank project and imports the
screen of an `.mgp` file, and `read_micro` reads the project that EA1-PGM saved.

Each run saves `screen.png`, what C-more shows of the screen, and `preview.svg`, the picture of pycmore. If the
panel is larger than the view of C-more, the first picture has only a part of it.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from functools import partial
from pathlib import Path
from typing import Any, cast

import pytest

from pycmore.ea9._object import StyledObject
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.live._cmore import select_target
from pycmore.live._screens import Screen as ListedScreen
from pycmore.live._screens import ScreenTimes, _Camera
from pycmore.live._screenshot import png
from pycmore.live._win32 import System

from .panel_candidates import MICRO, PANELS, TITLE, corners, name, places
from .test_cmore_runner import cd, cr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devtools"))

import ea9_sheet  # noqa: E402
import import_screens  # noqa: E402
import new_project  # noqa: E402

pytestmark = pytest.mark.cmore


def _look(s: Any, desktop: Any, number: int) -> dict[str, Any]:
    """Return the edges of each object of the screen *number*, and save a picture of it."""
    assert desktop.temp_folder is not None
    system = cast(
        System, ea9_sheet._OnDesktop(desktop, ea9_sheet._SessionSystem(desktop.temp_folder))
    )
    target = select_target(system, pid=s.pid)
    camera = _Camera(system, target, ScreenTimes(), time.monotonic, time.sleep)
    listed = camera.screen_list()
    assert listed is not None
    screen = ListedScreen(number, TITLE)
    camera.show(screen, listed)
    (s.out / "screen.png").write_bytes(png(camera.picture(screen).capture))
    desktop.screenshot(s.main.hwnd, s.out / "window.png")
    reader = ea9_sheet._Reader(desktop, system, target, s.out)
    box, entries = reader._wait(partial(reader._property_list, TITLE), "The list has no objects.")
    entry_of = {entry.rpartition("|")[0]: entry for entry in entries}
    return {
        name(n): ea9_sheet.read_rect(reader._select(box, entry_of[name(n)], n)) for n in range(1, 6)
    }


@pytest.mark.parametrize("panel", PANELS)
def test_an_import_keeps_each_place(tmp_path: Path, panel: str) -> None:
    _import(tmp_path, panel, corners(PANELS[panel]))


def test_an_import_keeps_the_places_of_moved_screens(tmp_path: Path) -> None:
    """The screens of a C-more Micro in portrait, for a CM5 panel in portrait."""
    write_micro(tmp_path / "old.mgp", corners(MICRO["EA3-T4CL portrait"]), click="ethernet")
    panel = "CM5-T7W portrait"
    _import(tmp_path, panel, move_screens(read_micro(tmp_path / "old.mgp"), PANELS[panel]))


def _import(tmp_path: Path, panel: str, hmi: Any) -> None:
    """Import the screen of *hmi* into a blank project for *panel*, and compare the places."""
    model, way = panel.split()
    source, converted = tmp_path / "corners.eap9", tmp_path / "corners.cmpv"
    write_ea9(source, hmi.screens, hmi.tags)
    (tmp_path / "preview.svg").write_text(to_svg(hmi.screens[0], PANELS[panel]), encoding="utf-8")
    with cd.cmore_session(f"places on {panel}", desktop_factory=ea9_sheet.SheetDesktop) as (
        desktop,
        pid,
    ):
        s = cr.Session(desktop, pid, tmp_path, cr.Settings(timeout=60))
        turned = "Default" if way == "landscape" else "90 deg"
        new_project.new_project(s, "blank", model, turned, "CLICK Ethernet")
        s.save_as(tmp_path / "target.cmpv")
        s.close()
        s.open(source)
        s.save_as(converted)
        s.close()
        answered = [answer["prompt"] for answer in s.answered]
        assert "Panel Resolution Difference" not in answered
        assert "Conversion Results" not in answered
        s.open(tmp_path / "target.cmpv")
        import_screens.import_screens(s, converted, True)
        # The blank project has a screen 1.
        found = _look(s, desktop, 2)
        s.save_as(tmp_path / "imported.cmpv")
        s.close()
    assert found == places(hmi)


@pytest.mark.parametrize("panel", MICRO)
def test_an_import_in_ea1_pgm_keeps_each_place(tmp_path: Path, panel: str) -> None:
    hmi = corners(MICRO[panel])
    model, way = panel.split()
    source = tmp_path / "corners.mgp"
    write_micro(source, hmi, click="ethernet")
    (tmp_path / "preview.svg").write_text(to_svg(hmi.screens[0], hmi.size), encoding="utf-8")

    def run(script: str, *args: str) -> dict[str, Any]:
        out = tmp_path / script
        command = [sys.executable, str(ROOT / "devtools" / f"{script}.py"), *args]
        done = subprocess.run(
            [*command, "--out", str(out)], cwd=ROOT, capture_output=True, text=True, timeout=300
        )
        assert done.returncode == 0, done.stderr
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        assert result["changed_outside"] == {"files": [], "registry": []}
        return result

    turned = ["--portrait"] if way == "portrait" else []
    plc = "AutomationDirect CLICK Ethernet"
    run("micro_new_project", "blank", "--panel", model, *turned, "--plc", plc)
    target = tmp_path / "micro_new_project" / "blank.mgp"
    run("micro_import_screens", str(target), str(source), "--tags")
    saved = read_micro(tmp_path / "micro_import_screens" / "imported.mgp")
    assert (saved.panel, saved.model) == (hmi.size, model)
    screen = next(screen for screen in saved.screens if screen.title == TITLE)
    objects = [obj for obj in screen.objects if isinstance(obj, StyledObject)]
    found = {obj.name: (obj.rect.x, obj.rect.y, obj.rect.right, obj.rect.bottom) for obj in objects}
    assert found == places(hmi)
