"""Live test of imports of files with the tags of a CLICK and of two Productivity PLCs.

    PYCMORE_LIVE=1 uv run pytest tests/test_productivity_live.py

It runs in C-more 9.03, in the EA9 editor 6.80 and in C-more Micro 4.51. The project has a CLICK and a Productivity
with one tag each. The file has more tags of both, and a Productivity on the serial port. A second import adds no
PLC and no tag. The file also has two strings that no object uses and that C-more Micro cannot have. `write_micro`
leaves them out.
"""

from __future__ import annotations

import sys
import warnings
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import import_screens as cm5_import  # noqa: E402
import micro_folder  # noqa: E402
import micro_import_screens  # noqa: E402
import micro_state  # noqa: E402

from pycmore import Device, Tag  # noqa: E402
from pycmore.live._jet import JetDatabase  # noqa: E402
from pycmore.live._project import StoredTag, read_tag_rows  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutWarning,
    button,
    lamp,
    numeric_display,
    panel,
    row,
    screen,
    write_ea9,
    write_micro,
)
from tests.test_ea9_devices_live import drivers, state  # noqa: E402

from .ea9_reports import whole_texts

pytestmark = pytest.mark.cmore

PRESS = Device("click", "PRESS", ip="192.0.2.10")
PACK = Device("productivity", "PACK", ip="192.0.2.11")
OVEN = Device("productivity serial", "OVEN", station=3)
OLD_TAGS = [PRESS.tag("PRESS_RUN", "C5"), PACK.tag("PACK_RUN", "C-000005")]
# One tag for each form of an address, with several data types. The cells are what each program stores.
NEW_TAGS = [
    (PRESS.tag("PRESS_NEW", "C77"), ("C", "77", 255)),
    (PACK.tag("PACK_SPEED", "S16-000001"), ("S16", "000001", 255)),
    (PACK.tag("PACK_COUNT", "S16-2", "Unsigned_int_16"), ("S16", "000002", 255)),
    (PACK.tag("PACK_BIT", "S16-000003/4"), ("S16", "000003", 4)),
    (PACK.tag("PACK_CODE", "BCD32-000004"), ("BCD32", "000004", 255)),
    (PACK.tag("PACK_LEVEL", "AR1F32-000005(6)"), ("AR1F32", "000005(6)", 255)),
    (PACK.tag("PACK_CELL", "AR2US8-000007(8)(9)/1"), ("AR2US8", "000007(8)(9)", 1)),
    (PACK.tag("PACK_NAME", "STR-000010", data_count=20), ("STR", "000010", 255)),
    (PACK.tag("PACK_DOOR", "DI-0.1.1.5"), ("DI", "0.1.1.5", 255)),
    (PACK.tag("PACK_TEMP", "AIS32-0.1.2.6"), ("AIS32", "0.1.2.6", 255)),
    (PACK.tag("PACK_CLOCK", "SWR-000011"), ("SWR", "000011", 255)),
    (OVEN.tag("OVEN_RUN", "C-000005"), ("C", "000005", 255)),
]
# What a C-more Micro cannot have. No object uses them.
OTHER_TAGS = [
    (PACK.tag("PACK_LONG", "STR-000011", data_count=64), ("STR", "000011", 255)),
    (PACK.tag("PACK_ODD", "STR-000012", data_count=15), ("STR", "000012", 255)),
]


def write(path: Path, number: int, tags: Sequence[Tag], workspace: Path | None = None) -> None:
    """Write a project with an object for a CLICK and for a Productivity on the screen *number*."""
    micro = path.suffix == ".mgp"
    names = {tag.tag_name for tag in tags}
    with panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=tags) as hmi:
        with screen(number, f"Source {number}"), row():
            lamp("Press", tag="PRESS_RUN")
            button("Pack", tag="PACK_RUN")
            if "PACK_SPEED" in names:
                numeric_display("Speed", tag="PACK_SPEED")
                lamp("Oven", tag="OVEN_RUN")
    (write_micro if micro else write_ea9)(path, hmi, workspace=workspace)


def user_tags(copy: Path) -> dict[str, StoredTag]:
    """Return the tags of the PLCs in the database *copy* by name."""
    rows = read_tag_rows(JetDatabase(copy)).values()
    return {r.tag.tag_name: r for r in rows if r.tag is not None and not r.tag.is_internal}


@pytest.mark.parametrize("program", ["cm5", "ea9", "micro"])
def test_a_click_and_a_productivity_on_one_screen(tmp_path: Path, program: str) -> None:
    editor = cd.EDITORS[program]
    if not editor.exe.is_file():
        pytest.fail(f"This test needs {editor.exe}.")
    micro = editor == cd.MICRO
    suffix = ".mgp" if micro else ".eap9"
    files = {name: tmp_path / f"{name}{suffix}" for name in ("project", "first", "second")}
    write(files["project"], 21, OLD_TAGS)
    expected = NEW_TAGS if micro else [*NEW_TAGS, *OTHER_TAGS]
    tags = [*OLD_TAGS, *(tag for tag, _ in [*NEW_TAGS, *OTHER_TAGS])]
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always", LayoutWarning)
        # Another number for the screen, because an import does not replace a screen.
        write(files["first"], 22, tags, files["project"])
        write(files["second"], 23, tags, files["project"])
    texts = whole_texts(seen)
    assert any("has no PLC OVEN, so the import adds" in text for text in texts)
    assert any("does not have 2 tags, because C-more Micro" in text for text in texts) == micro

    guard: dict[str, Any] = {}
    with (
        cd.CmoreLock(cd.default_lock_path(), "live test of a Productivity", micro=micro) as lock,
        micro_state.guard(guard) if micro else nullcontext(),
    ):
        if micro:
            for name, path in files.items():
                files[name] = tmp_path / f"{name}_run.mgp"
                micro_folder.copy_project(path, files[name], tmp_path)
        with cd.cmore_session("a Productivity", editor=editor, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, tmp_path, cr.Settings(), False, editor)
            s.start()
            if editor == cd.CM5:
                for name, path in files.items():
                    s.open(path)
                    files[name] = path.with_suffix(".cmpv")
                    s.save_as(files[name])
                    s.close()
            s.open(files["project"])
            found = [state(s, editor, tmp_path / "start.mdb")]
            for number, name in ((22, "first"), (23, "second")):
                if micro:
                    screens = [f"{number:03} - Source {number}"]
                    boxes = ["Tag Name Database"]
                    micro_import_screens.import_screens(s, files[name], screens, boxes)
                else:
                    cm5_import.import_screens(s, files[name], True)
                # In C-more Micro, `state` also saves the project with this name.
                found.append(state(s, editor, tmp_path / f"after_{name}.mdb"))
            if editor != cd.CM5:
                s.save_as(tmp_path / f"saved{suffix}")
            s.close()
    if micro:
        assert guard["changed_outside"]["files"] == []

    start, first, second = found
    plcs = [plc[1:] for plc in start[0]]
    assert sorted(plcs) == [("PACK", 212, "192.0.2.11", 1), ("PRESS", 113, "192.0.2.10", 1)]
    assert set(start[1]) == {"PRESS_RUN", "PACK_RUN"}
    assert [plc for plc in first[0] if plc[1] != "OVEN"] == start[0]
    assert [plc[1:] for plc in first[0] if plc[1] == "OVEN"] == [("OVEN", 201, "", 3)]
    assert second == first

    stored = user_tags(tmp_path / "after_second.mdb")
    assert set(stored) == {tag.tag_name for tag in OLD_TAGS} | {t.tag_name for t, _ in expected}
    for tag, cells in expected:
        got = stored[tag.tag_name]
        # The rows of the PLCs above have the addresses.
        assert got.tag is not None and got.tag.device is not None and tag.device is not None
        assert (got.tag.device.kind, got.tag.device.name) == (tag.device.kind, tag.device.name)
        assert (got.cells.memory, got.cells.address, got.cells.bit) == cells, tag
        assert (got.tag.data_type, got.tag.data_count) == (tag.data_type, tag.data_count), tag
    if editor != cd.CM5:
        assert drivers(tmp_path / f"saved{suffix}") == [113, 201, 212]
