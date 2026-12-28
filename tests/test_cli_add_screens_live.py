"""Live test of `pycmore add-screens`: what it predicts is what C-more's import does.

The test runs the command on a copy of fixture.cmpv and then imports the screens as a user would. It
takes about six minutes, because pycmore converts five files with a C-more of its own. It runs only
with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import shutil
import sys
import zlib
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._rect import Rect
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import PushButton, Screen
from pycmore.ea9.project import write_ea9
from pycmore.live._cmore import select_target
from pycmore.live._jet import JetDatabase
from pycmore.live._project import read_project
from pycmore.tags import Device, Tag, TagDataType
from tests.ea9_candidates import click
from tests.test_cli_live import (
    cli,
    dump_tables,
    live_system,
    on_desktop,
    press_ok_in_tag_name_database,
)
from tests.test_cmore_runner import FIXTURES, cd, cr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import import_screens  # noqa: E402

pytestmark = pytest.mark.cmore
T = TagDataType


GOOD = [
    click('Bit "Q"', T.DISCRETE, "C3"),  # The fixture has this tag.
    click("Recipe Name", T.ASCII_STRING, "TXT16", 6),  # And this one.
    click("Pump1_Cmd", T.DISCRETE, "C150"),
    click("Pump1 X", T.DISCRETE, "X1"),  # The address of `Start PB`, which has X001.
    Tag("Page", T.UNSIGNED_INT_16, retentive=True),
]
BAD = [
    click("Pump1_Cmd", T.DISCRETE, "C151"),  # C150 after the push.
    click("Start PB", T.DISCRETE, "X1"),  # X001.
    click("run, lamp", T.DISCRETE, "Y002"),  # "Run, Lamp".
    click("Speed SP", T.BCD_INT_16, "DS7"),  # Signed_int_16.
    click("Recipe Name", T.ASCII_STRING, "TXT16", 8),  # 6 characters.
    click("Int Bit", T.DISCRETE, "C200"),  # An internal tag.
    Tag("Int Float", T.FLOATING_PT_32),  # Retentive.
    click("SYS Volume Level", T.UNSIGNED_INT_16, "DH5"),  # A system tag.
    click('Bit "Q"', T.DISCRETE, "C3"),  # The same tag.
]
LINE2 = Device("click", "LINE2")  # The fixture does not have it.
FIRST = [click('Bit "Q"', T.DISCRETE, "C3"), LINE2.tag("Line2 Run", "C3")]
# The project has the first two after the import of FIRST.
SECOND = [*FIRST, click("Pump9", T.DISCRETE, "C160"), LINE2.tag("Line2 Pump9", "C160")]


def write_source(path: Path, number: int, tags: list[Tag]) -> None:
    """Write an `.eap9` with *tags* and one screen. The screen has two buttons for the first tag of
    type Discrete, in the upper left and the lower right corner of a panel of 800 x 480."""
    bit = next(tag for tag in tags if tag.data_type == T.DISCRETE)
    buttons = (
        PushButton("Near", Rect(20, 30, 120, 90), tag=bit.tag_name),
        PushButton("Far", Rect(700, 400, 100, 80), tag=bit.tag_name),
    )
    write_ea9(path, [Screen(number, f"Screen {number}", buttons)], tags)


def screens(desktop: Any) -> dict[str, bytes]:
    """Return the bytes of each screen file in the working folder of C-more."""
    return {
        path.name: path.read_bytes() for path in desktop.temp_folder.glob("CMv9 (*)/**/Scr*.kescr")
    }


def corner(path: Path) -> list[bytes]:
    """Return the rows of the upper left 480 x 272 pixels of a PNG that pycmore wrote."""
    data = path.read_bytes()
    width = int.from_bytes(data[16:20], "big")
    # pycmore writes one IDAT chunk, and each row starts with the filter 0.
    start = data.index(b"IDAT")
    size = int.from_bytes(data[start - 4 : start], "big")
    raw = zlib.decompress(data[start + 4 : start + 4 + size])
    stride = 1 + 3 * width
    return [raw[y * stride + 1 : y * stride + 1 + 3 * 480] for y in range(272)]


def without_uses(tables: dict[str, list[str]]) -> dict[str, list[str]]:
    """Return *tables* without the count of uses in each tag."""
    import json

    rows = [json.loads(row) for row in tables["Tag"]]
    return tables | {"Tag": [json.dumps({k: v for k, v in r.items() if k != "Ref"}) for r in rows]}


def test_an_import_does_what_add_screens_said(tmp_path: Path) -> None:
    out, workspace = tmp_path / "out", tmp_path / "plant"
    out.mkdir()
    good, bad, large, first, second = (
        tmp_path / f"{name}.eap9" for name in ("good", "bad", "large", "first", "second")
    )
    project, small = out / "plant.cmpv", out / "small.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", project)
    shutil.copyfile(FIXTURES / "base" / "base_T4W.cmpv", small)

    with cd.CmoreLock(cd.default_lock_path(), "live test of pycmore add-screens") as lock:
        write_source(good, 101, GOOD)
        write_source(bad, 102, BAD)
        write_source(large, 103, [Tag("Lamp", T.DISCRETE)])
        # An import keeps the number that LINE2 has in the file, so the second file needs no workspace.
        write_source(first, 104, FIRST)
        write_source(second, 105, SECOND)
        for source in (good, bad, large, first, second):
            with cd.StartTurn(lock.path):
                convert_ea9(source, source.with_suffix(".cmpv"), timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session("add-screens", held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())

            def run(*argv: str | Path) -> tuple[int, dict[str, Any]]:
                return cli(desktop, *map(str, argv), "--pid", str(pid))

            def tags() -> dict[str, Tag]:
                target = on_desktop(desktop, lambda: select_target(live_system(desktop), pid=pid))
                return read_project(JetDatabase(target.database)).tags

            s.start()
            s.open(project)
            assert run("pull", workspace)[0] == 0
            code, result = run("add-screens", good, workspace)
            assert code == 0, result
            assert result["counts"]["tags"] == {
                "add": 3,
                "waiting": 0,
                "unchanged": 2,
                "conflicts": 0,
            }
            assert result["panel"] == {"width": 800, "height": 480}
            assert run("push", workspace)[0] == 0
            code, result = run("add-screens", good, workspace)
            assert (code, result["ready"]) == (0, True), result
            on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
            before = dump_tables(desktop, pid, out / "before.json")
            import_screens.import_screens(s, good.with_suffix(".cmpv"), True)
            after = dump_tables(desktop, pid, out / "after.json")
            assert without_uses(after) == without_uses(before)

            code, result = run("add-screens", bad, workspace)
            assert (code, result["error"]["code"]) == (1, "conflicts"), result
            assert result["counts"]["tags"]["unchanged"] == 1
            names = tags().keys()
            import_screens.import_screens(s, bad.with_suffix(".cmpv"), True)
            added = {name: tag for name, tag in tags().items() if name not in names}
            assert added == {
                c["second_name"]: replace(
                    next(t for t in BAD if t.tag_name == c["tag"]), tag_name=c["second_name"]
                )
                for c in result["conflicts"]
            }
            assert len(added) == len(BAD) - 1

            # Two CLICKs. `push` cannot add one, so only the import does.
            assert run("pull", workspace)[0] == 0
            code, result = run("add-screens", first, workspace)
            assert code == 1, result
            (conflict,) = result["conflicts"]
            assert conflict["reason"] == "the project has no CLICK LINE2. It has the CLICK DEV001"
            import_screens.import_screens(s, first.with_suffix(".cmpv"), True)
            assert run("pull", workspace)[0] == 0
            code, result = run("add-screens", second, workspace)
            assert code == 0, result
            counts = {"add": 2, "waiting": 0, "unchanged": 2, "conflicts": 0}
            assert (result["counts"]["tags"], result["notes"]) == (counts, [])
            assert run("push", workspace)[0] == 0
            code, result = run("add-screens", second, workspace)
            assert (code, result["ready"]) == (0, True), result
            on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
            before = dump_tables(desktop, pid, out / "before_two.json")
            import_screens.import_screens(s, second.with_suffix(".cmpv"), True)
            after = dump_tables(desktop, pid, out / "after_two.json")
            assert without_uses(after) == without_uses(before)

            import_screens.import_screens(s, large.with_suffix(".cmpv"), True)
            code, shot = run("screenshot", out / "on_800.png", "--screen", "103")
            assert code == 0, shot
            s.close()

            s.open(small)
            other = tmp_path / "small"
            assert run("pull", other)[0] == 0
            code, result = run("add-screens", large, other)
            assert (code, result["error"]["code"]) == (1, "panel"), result
            assert result["panel"] == {"width": 480, "height": 272}
            # C-more itself imports them. `import_screens` stops at any box that is not
            # "Import Completed.".
            own = screens(desktop)
            assert own
            import_screens.import_screens(s, large.with_suffix(".cmpv"), True)
            code, shot = run("screenshot", out / "on_480.png", "--screen", "103")
            assert code == 0, shot
            assert corner(out / "on_480.png") == corner(out / "on_800.png")  # Not scaled.
            s.save_as(out / "merged.cmpv")
            saved = screens(desktop)
            assert len(saved) == len(own) + 1
            assert {name: saved[name] for name in own} == own
            s.close()
