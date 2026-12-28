"""Live test of `recipe_table_button` in C-more 9.03.

`convert_ea9` converts a project with these buttons on a hidden desktop, and C-more imports it into a copy
of base_T7W.cmpv, as a user does. Then the test saves the project under another name, opens it again and
reads each recipe sheet from the files that C-more keeps in its working folder.

These files are a copy of what pycmore wrote. So the test also opens each sheet in C-more's own window,
which shows a cell in red if C-more does not accept it. A sheet with a bad cell shows that the test finds
the red. The folder ``out`` of the temporary folder gets a picture of each window.

Then the test imports a sheet with the same name and another value. `add-screens` refuses it, and the
import leaves the sheet of the project as it is.

At the end, it imports a sheet whose tags have the names of tags of the project, but another address or
type. C-more adds each as `Name(1)`. The sheet still has the text `Name`, and C-more counts a use of the
project's own tag. `add-screens` refuses this import too.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import ctypes
import json
import shutil
import time
import zlib
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9.build import PANEL_7IN, panel, recipe_table_button, row, screen
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds.recipe_table_buttons import CallRecipe, RecipeSheet
from pycmore.ea9.project import write_ea9
from pycmore.live._cmore import select_target
from pycmore.live._screens import Screen as ListedScreen
from pycmore.live._screens import ScreenTimes, _Camera
from pycmore.tags import Device, Tag, TagDataType
from tests.test_cli_live import cli, dump_tables, on_desktop, press_ok_in_tag_name_database
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_messages_live import import_screens
from tests.test_ea9_recipe_table_buttons import CELLS, RECIPES, TAGS
from tests.test_ea9_sheet import es

SWP_NOZORDER_NOACTIVATE = 0x14
WM_CLOSE = 0x10
DRINKS: dict[str, dict[Any, Any]] = {
    "Cola": {"Speed": 100, "Heat": True, "Temp": 82.5},
    "Water": {"Speed": 140, "Heat": False, "Temp": 4.0},
}
CLASHES = [
    Tag("Speed", TagDataType.SIGNED_INT_16, "DS1", Device("click")),  # An internal tag in `TAGS`.
    Tag("Count", TagDataType.UNSIGNED_INT_16),  # Signed_int_32 in `TAGS`.
    Tag("Heat", TagDataType.DISCRETE),  # The same tag.
]
PAGE = ListedScreen(7, "Recipes")  # The project of the import has a screen 1.


def write(
    path: Path, page: ListedScreen, sheets: dict[str, Any], tags: list[Tag] = TAGS
) -> list[CallRecipe]:
    """Write a project with a button for each of *sheets*, and return the buttons."""
    with panel(PANEL_7IN) as hmi, screen(page.number, page.name, title_bar=False), row():
        for name, recipes in sheets.items():
            columns = {"sheet_columns": len(next(iter(recipes.values())))}
            recipe_table_button(
                name, sheet=name, recipes=recipes, edit=name == "Values", settings=columns
            )
    write_ea9(path, hmi, tags)
    return [obj for obj in hmi.screens[0].objects if isinstance(obj, CallRecipe)]


def sheets_of(desktop: Any) -> dict[str, list[list[str]]]:
    """Return the cells of each recipe sheet of the open project, by the name of the sheet."""
    files = desktop.temp_folder.glob("CMv9 (*)/Recipe/**/*.csv")
    texts = {file.stem: file.read_bytes().decode("utf-16") for file in files}
    return {name: [line.split("\t") for line in text.splitlines()] for name, text in texts.items()}


def uses(desktop: Any, pid: int, path: Path) -> dict[str, int]:
    """Return how often C-more counts each tag of `CLASHES` in the open project, by name."""
    on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
    rows = [json.loads(row) for row in dump_tables(desktop, pid, path)["Tag"]]
    names = {tag.tag_name for tag in CLASHES}
    return {r["TagName"]: r["Ref"] for r in rows if r["TagName"].partition("(")[0] in names}


def red_pixels(picture: Path) -> int:
    """Return the number of red pixels in a PNG that pycmore wrote."""
    data = picture.read_bytes()
    stride = 1 + 3 * int.from_bytes(data[16:20], "big")
    # pycmore writes one IDAT chunk, and each row starts with the filter 0.
    start = data.index(b"IDAT")
    raw = zlib.decompress(
        data[start + 4 : start + 4 + int.from_bytes(data[start - 4 : start], "big")]
    )
    rows = [raw[at + 1 : at + stride] for at in range(0, len(raw), stride)]
    return sum(
        r > 180 and g < 60 for line in rows for r, g in zip(line[::3], line[1::3], strict=True)
    )


def open_sheet(s: Any, desktop: Any, page: ListedScreen, obj: CallRecipe, label: str) -> int:
    """Open the window of the sheet of *obj*, and return its number of red pixels.

    The test closes the window without a change, and the dialog with Cancel."""
    system: Any = es._OnDesktop(desktop, es._SessionSystem(desktop.temp_folder))
    camera = _Camera(
        system, select_target(system, pid=s.pid), ScreenTimes(), time.monotonic, time.sleep
    )
    camera.show(page, camera.screen_list())
    shown = camera.showing(page)
    assert shown is not None
    left, top, *_ = shown[1].rect
    desktop._check_owner(shown[1].hwnd, RuntimeError, "click")
    x, y = obj.rect.x + obj.rect.width // 2, obj.rect.y + obj.rect.height // 2
    system.post_double_click(shown[1].hwnd, left + x, top + y)
    dialog = s.settle("recipe", (), target=lambda w: w.title == "Recipe" and w.enabled)
    (button,) = [
        c for c in desktop.controls(dialog.hwnd) if c.visible and c.text == "Recipe Sheet..."
    ]
    desktop.press(button.hwnd)
    window = s.settle(
        "sheet",
        (),
        target=lambda w: w.title == f"Recipe Sheet - {obj.sheet}" and w.enabled,
        background=lambda w: w.hwnd == dialog.hwnd,
    )
    desktop._check_owner(window.hwnd, RuntimeError, "change")
    user32 = ctypes.WinDLL("user32")
    hwnd = ctypes.c_void_p(window.hwnd)
    # At this size, the window shows every column.
    size = (0, 0, 1500, 500, SWP_NOZORDER_NOACTIVATE)
    assert desktop.call(lambda: user32.SetWindowPos(hwnd, None, *size))
    time.sleep(1)
    picture = s.out / f"{label}_{obj.sheet}.png"
    assert desktop.screenshot(window.hwnd, picture)
    desktop.call(lambda: user32.PostMessageW(hwnd, WM_CLOSE, None, None))
    s.wait_closed("sheet", window, "the close")
    s.click("recipe", dialog, "Cancel")
    s.wait_closed("recipe", dialog, "Cancel")
    s.settle("recipe", (), finished=lambda main: main.enabled)
    return red_pixels(picture)


@pytest.mark.cmore
def test_an_import_brings_each_value_of_a_sheet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = ("first", "second", "bad", "clash")
    first, second, bad, clash = (tmp_path / f"{name}.eap9" for name in names)
    lists = write(first, PAGE, {"Values": RECIPES, "Drinks": DRINKS})
    other = {**DRINKS, "Water": {**DRINKS["Water"], "Speed": 141}}
    write(second, ListedScreen(8, "Second"), {"Drinks": other})
    write(
        clash,
        ListedScreen(9, "Clash"),
        {"Mix": {"Cola": {"Speed": 5, "Count": 6, "Heat": 1}}},
        CLASHES,
    )
    with monkeypatch.context() as patch:
        good = RecipeSheet.text
        patch.setattr(RecipeSheet, "text", lambda *a: good(*a).replace("140", "40000"))
        (bad_list,) = write(bad, PAGE, {"Drinks": DRINKS})
    out = tmp_path / "out"
    out.mkdir()
    target, merged = out / "target.cmpv", out / "merged.cmpv"
    shutil.copyfile(FIXTURES / "base" / "base_T7W.cmpv", target)
    owner = "live test of the recipe tables"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        for path in (first, second, bad, clash):
            with cd.StartTurn(lock.path):
                convert_ea9(path, path.with_suffix(".cmpv"), timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, desktop_factory=es.SheetDesktop, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(bad.with_suffix(".cmpv"))
            bad_red = open_sheet(s, desktop, PAGE, bad_list, "bad")
            s.close()

            s.open(target)
            import_screens(s, first.with_suffix(".cmpv"))
            s.save_as(merged)
            s.close()
            s.open(merged)
            found = sheets_of(desktop)
            red = [open_sheet(s, desktop, PAGE, obj, "imported") for obj in lists]
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))

            workspace = tmp_path / "line"
            assert cli(desktop, "pull", str(workspace), "--pid", str(pid))[0] == 0
            args = [str(workspace), "--pid", str(pid)]
            same = cli(desktop, "add-screens", str(first), *args)
            refused = cli(desktop, "add-screens", str(second), *args)
            import_screens(s, second.with_suffix(".cmpv"))
            kept = sheets_of(desktop)

            before = uses(desktop, pid, out / "before.json")
            clashes = cli(desktop, "add-screens", str(clash), *args)
            import_screens(s, clash.with_suffix(".cmpv"))
            mixed = sheets_of(desktop)["Mix"]
            after = uses(desktop, pid, out / "after.json")
            s.close()

    assert bad_red > 0
    assert red == [0, 0]
    assert code == 0, shots
    assert found["Values"] == [
        ["", *(f"!{tag.tag_name}:{mark}" for tag, mark, *_ in CELLS)],
        ["'Cola", *(cell for _, _, _, cell, _, _ in CELLS)],
        ["'12 Water, big", *(cell for *_, cell in CELLS)],
    ]
    assert found["Drinks"] == [
        ["", "!Speed:S16", "!Heat:D", "!Temp:F32.1"],
        ["'Cola", "100", "1", "82.5"],
        ["'Water", "140", "0", "4"],
    ]
    assert same[0] == 0, same
    assert refused[0] != 0
    assert [c["sheet"] for c in refused[1]["sheet_conflicts"]] == ["Drinks"]
    assert kept["Drinks"] == found["Drinks"]
    assert clashes[0] != 0
    assert {c["tag"] for c in clashes[1]["conflicts"]} == {"Speed", "Count"}
    assert mixed[0] == ["", "!Speed:S16", "!Count:U16", "!Heat:D"]
    # The sheet uses the tags of the project, and nothing uses those that the import added.
    assert after == {name: number + 1 for name, number in before.items()} | {
        "Speed(1)": 0,
        "Count(1)": 0,
    }
