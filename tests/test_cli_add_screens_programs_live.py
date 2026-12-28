"""Live test of `pycmore add-screens` in C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51.

    PYCMORE_LIVE=1 uv run pytest tests/test_cli_add_screens_programs_live.py

In each program, the test does what a user does: `pull`, write the file, `add-screens`, `push`, `add-screens`
again, and the import. The project has a CLICK and a Productivity. After the import, the project must
have the same tags as before it. A second file has a tag that `add-screens` refuses. The test imports it too,
and compares the tag that the program adds with what the command said. In a third file, the PLCs have other
addresses. The import must keep those of the project, because the texts of the command say so.
"""

from __future__ import annotations

import tempfile
import warnings
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._container import EA9 as EA9_FILE
from pycmore.ea9._container import MICRO as MICRO_FILE
from pycmore.ea9._container import format_container, parse_container
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.project import read_devices
from pycmore.live._jet import JetDatabase, Param, Statement
from pycmore.live._workspace import read_workspace
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    lamp,
    numeric_display,
    panel,
    row,
    screen,
    text_lookup,
    write_ea9,
    write_micro,
)
from pycmore.tags import Device, Tag, TagDataType
from tests.test_cli_live import cli, on_desktop, press_ok_in_tag_name_database
from tests.test_cmore_runner import cd, cr
from tests.test_undo_push_live import working_database

import import_screens  # isort: skip  # `tests.test_cmore_runner` puts devtools on the path.
import micro_import_screens  # isort: skip
import micro_state  # isort: skip

pytestmark = pytest.mark.cmore

T = TagDataType
CLICK = Device("click", ip="192.0.2.10")
OVEN = Device("click serial", "OVEN", station=3)
RUN = Tag("RUN CMD", T.DISCRETE, "C1", CLICK)
STEP = Tag("STEP", T.UNSIGNED_INT_16)
HEAT = Tag("HEAT", T.DISCRETE, "C7", OVEN)
NEW = Tag("NEW CMD", T.DISCRETE, "C9", CLICK)
MESSAGES = {1: "Idle", 2: "Running"}


def write(path: Path, number: int, tags: list[Tag], workspace: Path | None = None) -> None:
    """Write a file with one screen, which has one object for each of *tags*."""
    micro = path.suffix == ".mgp"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with (
            panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=tags) as hmi,
            screen(number, f"Page {number}"),
        ):
            for some in (tags[:3], tags[3:]):
                with row() if some else nullcontext():
                    for tag in some:
                        if tag.data_type == T.DISCRETE:
                            lamp("", tag=tag.tag_name)
                        elif micro and tag == STEP:
                            text_lookup("", tag=tag.tag_name)
                        else:
                            numeric_display("", tag=tag.tag_name, digits=2)
        if micro:
            messages = MESSAGES | ({5: "New"} if workspace else {})
            write_micro(path, hmi, messages=messages, workspace=workspace)
        else:
            write_ea9(path, hmi, workspace=workspace)


def param(value: Any) -> Param:
    kinds: dict[type, str] = {bool: "Boolean", int: "Integer", str: "VarWChar"}
    return Param(kinds[type(value)], value)


def change_rows(path: Path, *statements: Statement) -> None:
    """Change the database of the project at *path*."""
    form = MICRO_FILE if path.suffix == ".mgp" else EA9_FILE
    container = parse_container(path.read_bytes(), form)
    sections = list(container.sections)
    section = sections[6]
    assert section is not None
    with tempfile.TemporaryDirectory() as folder:
        mdb = Path(folder) / "project.mdb"
        mdb.write_bytes(section[48:])
        JetDatabase(mdb).write(list(statements))
        sections[6] = section[:48] + mdb.read_bytes()
    path.write_bytes(format_container(replace(container, sections=tuple(sections)), form))


def add_pack(path: Path) -> None:
    """Add the Productivity `PACK` to the project at *path*, without an address, and put the tag `COUNT` on it.

    212 is the driver of a Productivity on Ethernet. The rows are written by hand, so that the test does not rest on
    what `write_ea9` writes for `Device("productivity")`."""
    form = MICRO_FILE if path.suffix == ".mgp" else EA9_FILE
    _, *devices = read_devices(parse_container(path.read_bytes(), form))
    click = next(row for row in devices if row["DeviceID"] == 2)
    plc = {**click, "DeviceID": 3, "DeviceName": "PACK", "Protocol": 212, "PLCIPAddress": ""}
    plc = {name: value for name, value in plc.items() if value is not None}
    change_rows(
        path,
        Statement(
            f"INSERT INTO [Device] ({', '.join(f'[{name}]' for name in plc)}) "
            f"VALUES ({', '.join('?' * len(plc))})",
            [param(value) for value in plc.values()],
        ),
        Statement(
            "UPDATE [Tag] SET [DeviceID] = 3, [MemoryType] = 'S16', [Address] = '000001' "
            "WHERE [TagName] = 'COUNT'",
            [],
        ),
    )


def differences(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    """Return each PLC that is new or gone, and each column whose value differs.

    The order of the rows does not count."""
    assert len(old) == len(new)
    rows = [{row["DeviceName"]: row for row in each} for each in (old, new)]
    found: list[tuple[Any, ...]] = [(name,) for name in rows[0].keys() ^ rows[1].keys()]
    for name in rows[0].keys() & rows[1].keys():
        one, two = rows[0][name], rows[1][name]
        found += [(name, c, one[c], two[c]) for c in one if one[c] != two[c]]
    return found


@pytest.mark.parametrize("editor", [cd.CM5, cd.EA9, cd.MICRO], ids=lambda e: e.product)
def test_an_import_after_add_screens_adds_no_second_tag(tmp_path: Path, editor: cd.Editor) -> None:
    if not editor.exe.is_file():
        pytest.fail(f"This test needs {editor.full_name}, and there is no {editor.exe}.")
    cm5, micro = editor == cd.CM5, editor == cd.MICRO
    suffix = ".mgp" if micro else ".eap9"
    out, workspace = tmp_path / "out", tmp_path / "plant"
    out.mkdir()
    project, good, bad, moved = (
        out / f"{name}{suffix}" for name in ("project", "good", "bad", "moved")
    )
    write(project, 1, [RUN, STEP, Tag("COUNT", T.SIGNED_INT_16), HEAT])
    add_pack(project)
    owner = f"live test of pycmore add-screens in {editor.product}"

    with (
        cd.CmoreLock(cd.default_lock_path(), owner, micro=micro) as lock,
        micro_state.guard({}) if micro else nullcontext(),
    ):

        def ready(path: Path) -> Path:
            """Return the file that the program opens for *path*."""
            if not cm5:
                return path
            with cd.StartTurn(lock.path):
                convert_ea9(path, path.with_suffix(".cmpv"), timeout=cr.STEP_TIMEOUT)
            return path.with_suffix(".cmpv")

        opens = ready(project)
        with cd.cmore_session(owner, editor=editor, held=lock) as (desktop, pid):
            # On a busy computer, the EA9 editor needed 107 s to open such a project.
            s = cr.Session(desktop, pid, out, cr.Settings(), False, editor)

            def run(*argv: str | Path) -> dict[str, Any]:
                code, result = cli(desktop, *map(str, argv), "--pid", str(pid))
                assert code == result["exit_code"]
                return result

            def rows(table: str) -> list[dict[str, Any]]:
                database = JetDatabase(working_database(desktop, pid))
                return list(database.query(f"SELECT * FROM [{table}]").dicts())

            def uses() -> dict[str, int]:
                """Return how often the project uses each tag of the user, as C-more counts it."""
                on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
                system = {tag["TagName"] for tag in rows("Tag") if tag["DeviceID"] == 0}
                names = {t.tag_name for t in read_workspace(workspace).tags}
                return {
                    tag["TagName"]: tag["Ref"]
                    for tag in rows("Tag")
                    if tag["TagName"].partition("(")[0] in names - system
                }

            def bring(path: Path) -> None:
                if micro:
                    number = {good: "011", bad: "001", moved: "012"}[path]
                    micro_import_screens.import_screens(
                        s, path, [f"{number} - Page {int(number)}"], ["Tag Name Database"]
                    )
                else:
                    import_screens.import_screens(s, ready(path), True)

            s.start()
            s.open(opens)
            pulled = run("pull", workspace)
            assert pulled["counts"]["tags"] >= 4, pulled
            held = {tag.tag_name: tag for tag in read_workspace(workspace).tags}
            count = held["COUNT"]
            assert count.device == Device(212, "PACK")

            write(good, 11, [held["RUN CMD"], held["STEP"], count, held["HEAT"], NEW], workspace)
            result = run("add-screens", good, workspace)
            assert result["exit_code"] == 0, result
            counts = {"add": 1, "waiting": 0, "unchanged": 4, "conflicts": 0}
            assert result["counts"]["tags"] == counts
            assert result["counts"]["messages"]["add"] == (1 if micro else 0)
            assert result["notes"] == []
            assert result["panel"] == (None if micro else {"width": 800, "height": 480})
            assert run("push", workspace)["exit_code"] == 0
            result = run("add-screens", good, workspace)
            assert (result["exit_code"], result["ready"]) == (0, True), result

            before, devices, messages = uses(), rows("Device"), rows("Message")
            assert before == {"RUN CMD": 1, "STEP": 1, "COUNT": 1, "HEAT": 1, "NEW CMD": 0}
            bring(good)
            assert uses() == {"RUN CMD": 2, "STEP": 2, "COUNT": 2, "HEAT": 2, "NEW CMD": 1}
            assert differences(devices, rows("Device")) == []
            assert rows("Message") == messages
            if micro:
                assert {m["MsgID"]: m["String1"] for m in messages} == {**MESSAGES, 5: "New"}

            # The file has other addresses. The import keeps those of the project, and uses its tags.
            other = [
                replace(held["RUN CMD"], device=Device("click", ip="192.0.2.99")),
                replace(count, device=Device("productivity", "PACK", ip="192.0.2.98")),
                replace(held["HEAT"], device=replace(OVEN, station=4)),
            ]
            write(moved, 12, other, workspace)
            # A CM5-T7W has no serial port 2, so C-more 9.03 does not convert such a file without a message.
            port = 1 if cm5 else 2
            change_rows(
                moved, Statement(f"UPDATE [Device] SET [Port] = {port} WHERE [Protocol] = 107", [])
            )
            _, *in_file = read_devices(
                parse_container(moved.read_bytes(), MICRO_FILE if micro else EA9_FILE)
            )
            places = {
                row["DeviceName"]: (row["Port"], row["PLCIPAddress"] or "", row["StationNumber"])
                for row in in_file
            }
            assert places["DEV001"][:2] == (5, "192.0.2.99") and places["OVEN"][::2] == (port, 4)
            assert places["PACK"][:2] == (5, "192.0.2.98")
            result = run("add-screens", moved, workspace)
            assert [c["tag"] for c in result["conflicts"]] == ["RUN CMD", "HEAT"], result
            has = "has 3. An" if cm5 else "has serial port 1 and station 3. An"
            assert has in result["conflicts"][1]["reason"]
            (note,) = [note for note in result["notes"] if "address" in note]
            assert note.startswith("The project has no IP address for PACK")
            bring(moved)
            assert differences(devices, rows("Device")) == []
            assert uses() == {"RUN CMD": 3, "STEP": 2, "COUNT": 3, "HEAT": 3, "NEW CMD": 1}

            # What the command refuses is what goes wrong, and the number 1 is taken.
            write(bad, 1, [replace(held["RUN CMD"], address="C2")], workspace)
            result = run("add-screens", bad, workspace)
            assert result["error"]["code"] == "conflicts", result
            (conflict,) = result["conflicts"]
            assert conflict["second_name"] == "RUN CMD(1)"
            assert any("screen" in note for note in result["notes"]) is not cm5
            bring(bad)
            now = {"RUN CMD": 3, "RUN CMD(1)": 1, "STEP": 2, "COUNT": 3, "HEAT": 3, "NEW CMD": 1}
            assert uses() == now
            s.close()
