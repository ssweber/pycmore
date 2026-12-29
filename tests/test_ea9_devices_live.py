"""Live test of imports of files with several CLICKs.

    PYCMORE_LIVE=1 uv run pytest tests/test_ea9_devices_live.py

It runs in C-more 9.03, in the EA9 editor 6.80 and in C-more Micro 4.51. The first project has three CLICKs. The file has
the tags of that project, one more tag of its first CLICK, and one more CLICK. A second import of it adds no PLC and
no tag.

The second project has LINE1 with the number 2, as if the user gave `DEV001` another name. The file has LINE2, which runs
the same program, and pycmore does not know the project. The import must not use the tag of LINE1.
"""

from __future__ import annotations

import sys
import warnings
from collections.abc import Iterable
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
from pycmore.ea9 import _devices  # noqa: E402
from pycmore.ea9._container import EA9, MICRO, parse_container  # noqa: E402
from pycmore.ea9.project import protocol_list  # noqa: E402
from pycmore.live._editors import EDITORS  # noqa: E402
from pycmore.live._jet import JetDatabase  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutWarning,
    lamp,
    panel,
    read_ea9,
    read_micro,
    row,
    screen,
    write_ea9,
    write_micro,
)

from .ea9_reports import whole_texts

pytestmark = pytest.mark.cmore

Row = dict[str, Any]
CLICKS = (
    Device("click", "PRESS", ip="192.0.2.10"),
    Device("click", "LINE2", ip="192.0.2.11"),
    Device("click serial", "OLD", station=3),
)
THIRD = Device("click", "THIRD", ip="192.0.2.12")
LINE1 = Device("click", "LINE1", ip="192.0.2.21")
LINE2 = Device("click", "LINE2", ip="192.0.2.22")
# The same address in each CLICK, so that only the PLC tells the tags apart.
OLD_TAGS = [plc.tag(f"{plc.name}_RUN", "C5") for plc in CLICKS]
# The project has the address of PRESS, so the code does not name it.
NEW_TAGS = [Device("click", "PRESS").tag("PRESS_NEW", "C77"), THIRD.tag("THIRD_RUN", "C5")]


def write(path: Path, number: int, tags: Iterable[Tag]) -> None:
    """Write a project with a lamp for each of *tags* on the screen *number*."""
    micro = path.suffix == ".mgp"
    tags = list(tags)
    with panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=tags) as hmi:
        with screen(number, f"Source {number}"), row():
            for tag in tags:
                lamp(tag.tag_name[:5], tag=tag)
    (write_micro if micro else write_ea9)(path, hmi)


def state(s: cr.Session, editor: cd.Editor, copy: Path) -> tuple[list[tuple], dict[str, tuple]]:
    """Return the PLCs of the open project, and the PLC and the address of each tag of the user."""
    if editor == cd.MICRO:
        saved = copy.with_suffix(".mgp")
        s.save_as(saved)
        section = parse_container(saved.read_bytes(), MICRO).sections[6]
        assert section is not None
        copy.write_bytes(section[48:])
    else:
        assert s.desktop.temp_folder is not None
        (database,) = s.desktop.temp_folder.rglob("EA_.mdb")
        copy.write_bytes(database.read_bytes())
    devices, tags = JetDatabase(copy).query_many(
        ["SELECT * FROM [Device] ORDER BY [DeviceID]", "SELECT * FROM [Tag] ORDER BY [TagID]"]
    )
    plcs = [
        tuple(d[c] for c in ("DeviceID", "DeviceName", "Protocol", "PLCIPAddress", "StationNumber"))
        for d in devices.dicts()[1:]
    ]
    cells = ("DeviceID", "MemoryType", "Address")
    names = [t for t in tags.dicts() if t["TagID"] in EDITORS[editor.key].user_tag_ids]
    return plcs, {t["TagName"]: tuple(t[c] for c in cells) for t in names}


def drivers(path: Path) -> list[int]:
    """Return the list of the drivers in the first section of a project."""
    form = MICRO if path.suffix == ".mgp" else EA9
    first = parse_container(path.read_bytes(), form).sections[0]
    assert first is not None
    start, end = protocol_list(first, form)
    return [int.from_bytes(first[at : at + 2], "little") for at in range(start + 2, end, 2)]


@pytest.mark.parametrize("program", ["cm5", "ea9", "micro"])
def test_an_import_uses_no_tag_of_another_plc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, program: str
) -> None:
    editor = cd.EDITORS[program]
    if not editor.exe.is_file():
        pytest.fail(f"This test needs {editor.exe}.")
    micro = editor == cd.MICRO
    suffix = ".mgp" if micro else ".eap9"
    files = {name: tmp_path / f"{name}{suffix}" for name in ("project", "first", "second")}
    write(files["project"], 21, OLD_TAGS)
    tags = (read_micro if micro else read_ea9)(files["project"]).tags
    assert tags == {tag.tag_name: tag for tag in OLD_TAGS}
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always", LayoutWarning)
        # Another number for the screen, because an import does not replace a screen.
        for number, name in ((22, "first"), (23, "second")):
            write(files[name], number, [*tags.values(), *NEW_TAGS])
    assert any("has no PLC THIRD, so the import adds" in text for text in whole_texts(seen))
    with monkeypatch.context() as patch:
        patch.setattr(_devices, "_number_of", lambda name, taken: 2)
        files["renamed"] = tmp_path / f"renamed{suffix}"
        write(files["renamed"], 24, [LINE1.tag("RUN", "C1")])
    files["other"] = tmp_path / f"other{suffix}"
    write(files["other"], 25, [LINE2.tag("RUN", "C1"), LINE2.tag("GO", "C3")])

    guard: dict[str, Any] = {}
    with (
        cd.CmoreLock(cd.default_lock_path(), "live test of several PLCs", micro=micro) as lock,
        micro_state.guard(guard) if micro else nullcontext(),
    ):
        if micro:
            for name, path in files.items():
                files[name] = tmp_path / f"{name}_run.mgp"
                micro_folder.copy_project(path, files[name], tmp_path)
        with cd.cmore_session("several PLCs", editor=editor, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, tmp_path, cr.Settings(), False, editor)
            s.start()
            if editor == cd.CM5:
                for name, path in files.items():
                    s.open(path)
                    files[name] = path.with_suffix(".cmpv")
                    s.save_as(files[name])
                    s.close()
            found = []
            for project, imports in (
                ("project", ((22, "first"), (23, "second"))),
                ("renamed", ((25, "other"),)),
            ):
                s.open(files[project])
                found.append(state(s, editor, tmp_path / f"{project}_start.mdb"))
                for number, name in imports:
                    if micro:
                        screens = [f"{number:03} - Source {number}"]
                        micro_import_screens.import_screens(
                            s, files[name], screens, ["Tag Name Database"]
                        )
                    else:
                        cm5_import.import_screens(s, files[name], True)
                    found.append(state(s, editor, tmp_path / f"{number}.mdb"))
                if editor != cd.CM5 and project == "project":
                    s.save_as(tmp_path / f"saved{suffix}")
                s.close()
    if micro:
        assert guard["changed_outside"]["files"] == []

    # The numbers follow from the names, also that of the added PLC.
    press, line, old = numbers = 205, 248, 183
    third = _devices._number_of("THIRD", {1, *numbers})
    plcs = [
        (old, "OLD", 107, "", 3),
        (press, "PRESS", 113, "192.0.2.10", 1),
        (line, "LINE2", 113, "192.0.2.11", 1),
    ]
    there = {
        tag.tag_name: (number, "C", "5") for number, tag in zip(numbers, OLD_TAGS, strict=True)
    }
    assert found[0] == (plcs, there)
    more = there | {"PRESS_NEW": (press, "C", "77"), "THIRD_RUN": (third, "C", "5")}
    added = sorted([*plcs, (third, "THIRD", 113, "192.0.2.12", 1)])
    assert found[1] == (added, more)
    assert found[2] == found[1]
    one = (2, "LINE1", 113, "192.0.2.21", 1)
    assert found[3] == ([one], {"RUN": (2, "C", "1")})
    # The project keeps the tag of LINE1, and the screens of LINE2 have a second one.
    second = {"RUN": (2, "C", "1"), "RUN(1)": (line, "C", "1"), "GO": (line, "C", "3")}
    assert found[4] == ([one, (line, "LINE2", 113, "192.0.2.22", 1)], second)
    if editor != cd.CM5:
        assert drivers(tmp_path / f"saved{suffix}") == [107, 113]
