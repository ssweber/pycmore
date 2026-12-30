"""Live test of `recipe_button` in C-more 9.03.

`convert_ea9` converts a project with recipe buttons on a hidden desktop, and the runner opens the
`.cmpv`. The test then opens the dialog of each button and compares its table with the values of the
call. It closes the dialog with Cancel and never saves the project. Then C-more imports the screen into
a copy of base_T7W.cmpv, as a user does, and the test compares the same tables. The folder ``reopened``
of the temporary folder gets a picture of the screen and of each dialog.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import ctypes
import shutil
import time
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9.build import PANEL_7IN, Panel, Screen, recipe_button, row
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds.recipe_buttons import Recipe
from pycmore.ea9.project import write_ea9
from pycmore.live import _win32
from pycmore.live._cmore import select_target
from pycmore.live._screens import Screen as ListedScreen
from pycmore.live._screens import ScreenTimes, _Camera
from pycmore.tags import Tag, TagDataType
from tests.test_cli_live import cli
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_messages_live import import_screens
from tests.test_ea9_sheet import es

T = TagDataType
# Each value of the first button, with the name of its data type and the text that C-more shows.
VALUES: list[tuple[TagDataType, Any, str, str]] = [
    (T.DISCRETE, True, "Discrete", "1"),
    (T.DISCRETE, False, "Discrete", "0"),
    (T.SIGNED_INT_16, -32768, "Signed Decimal", "-32768"),
    (T.SIGNED_INT_16, 32767, "Signed Decimal", "32767"),
    (T.SIGNED_INT_32, -2147483648, "Signed Decimal", "-2147483648"),
    (T.SIGNED_INT_32, 2147483647, "Signed Decimal", "2147483647"),
    (T.UNSIGNED_INT_16, 0, "Unsigned Decimal", "0"),
    (T.UNSIGNED_INT_16, 65535, "Unsigned Decimal", "65535"),
    (T.UNSIGNED_INT_32, 4294967295, "Unsigned Decimal", "4294967295"),
    (T.BCD_INT_16, 9999, "BCD", "9999"),
    (T.BCD_INT_32, 99999999, "BCD", "99999999"),
    (T.FLOATING_PT_32, 82.5, "Floating Point", "82.5"),
    (T.FLOATING_PT_32, 0.1, "Floating Point", "0.1"),
    (T.FLOATING_PT_32, -0.1, "Floating Point", "-0.1"),
    (T.FLOATING_PT_32, 0.000001, "Floating Point", "0.000001"),
    (T.FLOATING_PT_32, 16777216, "Floating Point", "16777216"),
    (T.FLOATING_PT_32, -7.9e28, "Floating Point", "-79000000000000000000000000000"),
    (T.ASCII_STRING, "Cola", "Ascii String", "Cola"),
    (T.ASCII_STRING, "Trail ", "Ascii String", "Trail "),
    (T.ASCII_STRING, " a,b;c'd\"e ~", "Ascii String", " a,b;c'd\"e ~"),
    (T.ASCII_STRING, " ", "Ascii String", " "),
    (T.ASCII_STRING, "0123456789" * 2, "Ascii String", "0123456789" * 2),
]
TYPED = [Tag(f"V{n}", kind, data_count=20) for n, (kind, *_) in enumerate(VALUES)]
MANY = [Tag(f"M{n}", T.SIGNED_INT_16) for n in range(99)]
OPTIONS = [Tag("Remote", T.DISCRETE), Tag("Loaded", T.DISCRETE), Tag("Seen", T.DISCRETE)]


PAGE = ListedScreen(7, "Recipes")  # The project of the import has a screen 1.


def build_recipes() -> objects.Screen:
    """Return the screen of the project."""
    with Panel(PANEL_7IN) as hmi, Screen(PAGE.number, PAGE.name), row():
        recipe_button("Types", values={t: v[1] for t, v in zip(TYPED, VALUES, strict=True)})
        recipe_button("Many", values={tag: 100 - n for n, tag in enumerate(MANY)}, role="start")
        settings = {
            "use_load_tag": True,
            "load_tag": "Remote",
            "notification.enabled": True,
            "notification.tag": "Loaded",
            "notification.handshake_tag": "Seen",
        }
        recipe_button("Cola", values={"V2": 100, "V0": True}, settings=settings)
        recipe_button(
            "Copy", values={"V2": 100}, values_from={"V4": "V5", "V17": "V18", "V0": "V1"}
        )
    return hmi.screens[0]


EXPECTED = {
    "RC_Types": [
        f"Data Type: {kind}, Destination Data: V{n}, Source Data: {shown}"
        for n, (_, _, kind, shown) in enumerate(VALUES)
    ],
    "RC_Many": [
        f"Data Type: Signed Decimal, Destination Data: M{n}, Source Data: {100 - n}"
        for n in range(99)
    ],
    "RC_Cola": [
        "Data Type: Signed Decimal, Destination Data: V2, Source Data: 100",
        "Data Type: Discrete, Destination Data: V0, Source Data: 1",
    ],
    # C-more shows the name of the tag that the button copies.
    "RC_Copy": [
        "Data Type: Signed Decimal, Destination Data: V2, Source Data: 100",
        "Data Type: Signed Decimal, Destination Data: V4, Source Data: V5",
        "Data Type: Ascii String, Destination Data: V17, Source Data: V18",
        "Data Type: Discrete, Destination Data: V0, Source Data: V1",
    ],
}


class _System(es._SessionSystem):
    """A system that also reads the columns of a list."""

    def rows(self, hwnd: int) -> list[str | None]:
        """Return the MSAA description of each row of the list *hwnd*. It has all columns."""

        def read(accessible: Any) -> list[str | None]:
            found: list[str | None] = []
            for number in range(1, self._ask(hwnd, _win32.LVM_GETITEMCOUNT) + 1):
                item = _win32._Variant(vt=_win32.VT_I4, value=number)
                text = ctypes.c_void_p()
                pointer = ctypes.POINTER(ctypes.c_void_p)
                describe = self._method(accessible, 12, _win32._Variant, pointer)
                failed = describe(accessible, item, ctypes.byref(text))
                found.append(None if failed else self._take_bstr(text))
            return found

        return self._from_msaa(hwnd, read, _win32._LIST_TIMEOUT)


Found = dict[str, tuple[list[str | None], set[str]]]


def _dialogs(s: Any, desktop: Any, page: objects.Screen, label: str) -> Found:
    """Return what the dialog of each recipe button of *page* shows in the open project."""
    recipes = [obj for obj in page.objects if isinstance(obj, Recipe)]
    return {obj.name: _dialog(s, desktop, obj, label) for obj in recipes}


def _check(found: Found) -> None:
    """Compare what the dialogs show with the calls in `build_recipes`."""
    assert {name: rows for name, (rows, _) in found.items()} == EXPECTED
    for name, (_, texts) in found.items():
        assert name in texts
        options = {"Remote", "Loaded", "Seen"}
        assert texts & options == (options if name == "RC_Cola" else set())


def _dialog(s: Any, desktop: Any, obj: Recipe, label: str) -> tuple[list[str | None], set[str]]:
    """Open the dialog of *obj* with a double-click. Return the rows of its table, and the texts of
    its controls that are not disabled. The name of its picture starts with *label*."""
    system: Any = es._OnDesktop(desktop, _System(desktop.temp_folder))
    camera = _Camera(
        system, select_target(system, pid=s.pid), ScreenTimes(), time.monotonic, time.sleep
    )
    camera.show(PAGE, camera.screen_list())
    shown = camera.showing(PAGE)
    assert shown is not None
    canvas = shown[1]
    left, top, *_ = canvas.rect
    desktop._check_owner(canvas.hwnd, RuntimeError, "click")
    x, y = obj.rect.x + obj.rect.width // 2, obj.rect.y + obj.rect.height // 2
    system.post_double_click(canvas.hwnd, left + x, top + y)
    dialog = s.settle("recipe", (), target=lambda w: w.title == "Recipe" and w.enabled)
    controls = [c for c in desktop.controls(dialog.hwnd) if c.visible and c.enabled]
    s.dump(f"{label}_{obj.name}")
    (table,) = [c for c in controls if cd.is_class(c.cls, "syslistview32")]
    rows = system.rows(table.hwnd)
    s.click("recipe", dialog, "Cancel")
    s.wait_closed("recipe", dialog, "Cancel")
    s.settle("recipe", (), finished=lambda main: main.enabled)
    return rows, {control.text for control in controls}


@pytest.mark.cmore
def test_cmore_shows_each_value_of_a_recipe_as_the_caller_wrote_it(tmp_path: Path) -> None:
    page = build_recipes()
    source, converted = tmp_path / "recipes.eap9", tmp_path / "recipes.cmpv"
    write_ea9(source, [page], [*TYPED, *MANY, *OPTIONS])
    out = tmp_path / "reopened"
    out.mkdir()
    target = out / "target.cmpv"
    shutil.copyfile(FIXTURES / "base" / "base_T7W.cmpv", target)
    owner = "live test of the recipe buttons"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, desktop_factory=es.SheetDesktop, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(converted)
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            converted_shows = _dialogs(s, desktop, page, "converted")
            s.close()
            s.open(target)
            names = import_screens(s, converted)
            imported_shows = _dialogs(s, desktop, page, "imported")
            s.close()

    assert code == 0, shots
    assert len(names) == 1
    _check(converted_shows)
    _check(imported_shows)
