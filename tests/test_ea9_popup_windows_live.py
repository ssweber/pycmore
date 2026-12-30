"""Live test that C-more 9.03 keeps the windows of `Popup` when it imports the screens.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. It converts a project for a
CM5-T4W, imports the screens into a blank project, saves that and opens it again. Then it compares each
setting of each window and of each button with the file that C-more wrote.
`tests/test_simulator_live.py` tests what the windows do.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9.build import PANEL_4IN, Panel, Popup, Screen, box, button, screen_button
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds import PushButton, ShowPopupWindow, WindowType
from pycmore.ea9.objects import Rect
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_messages_live import import_screens
from tests.test_ea9_project_live import object_problems, project_rows, read_screen, uses_of

pytestmark = pytest.mark.cmore

TAGS = [Tag(name, TagDataType.DISCRETE) for name in ("Show_1", "Show_2", "Show_3", "Show_4")]


def build_popups() -> list[ea9_objects.Screen]:
    with Panel(PANEL_4IN, tags=TAGS) as hmi:
        with Screen(2, "Pumps"):
            screen_button("Pump 1", to="Pump 1")
            button("Pump 2", tag="Show_2", action="toggle")
        with Screen(3, "Tanks"):
            screen_button("Pump 1", to="Pump 1")
        with Popup(101, "Pump 1", tag="Show_1"):
            screen_button("More", to="More")
        with Popup(102, "Pump 2", tag="Show_2", modal=False, at=(120, 20, 300, 150)):
            box()
        with Popup(103, "More", tag="Show_3", close="Back"):
            box()
    # A window that a user writes, with the other values of its settings.
    own = ShowPopupWindow("Own", Rect(5, 6, 107, 108), tag="Show_4", screen=103, locked=True)
    return [*hmi.screens, ea9_objects.Screen(4, "Own", (own,))]


def imported(tmp_path: Path, screens: list[ea9_objects.Screen], tags: list[Tag], owner: str) -> Any:
    """Import *screens* into a blank project, save it, open it again and read it.

    Return the rows of the tags, the name of each tag by its number, and the objects of each screen.
    """
    source, converted = tmp_path / "screens.eap9", tmp_path / "screens.cmpv"
    write_ea9(source, screens, tags)
    out = tmp_path / "out"
    out.mkdir()
    target, merged = out / "target.cmpv", out / "merged.cmpv"
    shutil.copyfile(FIXTURES / "base" / "base_T4W.cmpv", target)
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(target)
            import_screens(s, converted)
            s.save_as(merged)
            s.close()
            s.open(merged)
            rows, names = project_rows(desktop, pid, out / "tables.json")
            assert desktop.temp_folder is not None
            files = {p.name: p.read_bytes() for p in desktop.temp_folder.rglob("Scr*.kescr")}
            s.close()

    objects = {}
    for page in screens:
        number, objects[page.number] = read_screen(files[f"Scr{page.number}.kescr"])
        assert (number, len(objects[page.number])) == (page.number, len(page.objects))
    return rows, names, objects


def test_cmore_keeps_every_setting_of_a_window(tmp_path: Path) -> None:
    screens = build_popups()
    rows, names, objects = imported(tmp_path, screens, TAGS, "live test of the windows of an .eap9")

    assert {row[0]: row[-1] for row in rows} == {
        tag.tag_name: uses_of(screens, tag.tag_name) for tag in TAGS
    }
    problems, windows = [], []
    for page in screens:
        for obj, item in zip(page.objects, objects[page.number], strict=True):
            if isinstance(obj, ShowPopupWindow | PushButton):
                problems += object_problems(obj, item, names)
            if isinstance(obj, ShowPopupWindow):
                windows.append(obj)
    assert problems == []
    assert {obj.window_type for obj in windows} == {*WindowType, None}
    assert {obj.hidden for obj in windows} == {True, False}
    assert len(windows) == 6
