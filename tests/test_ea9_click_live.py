"""Live test: C-more adds no device for a file that has the CLICK of the target project.

The test makes three projects. The first is a copy of fixture.cmpv with a second CLICK, `Mixer`,
that an import added. The other two come from `write_ea9`, and their only CLICK is `Kiln` with the
number 7, on Ethernet or on the serial port. The test pulls each project, writes screens with
`workspace=` and imports them. It converts six files, so it takes about ten minutes. It runs only
with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._click import Click, workspace_click
from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._rect import Rect
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import PushButton, Screen
from pycmore.ea9.project import write_ea9
from pycmore.live._jet import JetDatabase, Param, Statement
from pycmore.tags import Tag, TagDataType
from tests.test_cli_live import cli, dump_tables, on_desktop, press_ok_in_tag_name_database
from tests.test_cmore_runner import FIXTURES, cd, cr

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "spike" / "eap9"))

import import_screens  # noqa: E402

pytestmark = pytest.mark.cmore

KILN = 7


def bits(device: str, protocol: int, *names: str) -> list[Tag]:
    """Return a tag for each of *names*. The address of a tag is the number in its name."""
    return [
        Tag(name, TagDataType.DISCRETE, f"C{name.split()[-1]}", device, protocol) for name in names
    ]


def screen(number: int, tag: Tag) -> list[Screen]:
    button = PushButton("Button", Rect(20, 30, 120, 90), tag=tag.tag_name)
    return [Screen(number, f"Screen {number}", (button,))]


def set_connection(path: Path, column: str, value: str | int) -> None:
    """Change a setting of the connection of the CLICK in the `.eap9` file *path*."""
    container = parse_container(path.read_bytes())
    sections = list(container.sections)
    section = sections[6]
    assert section is not None
    with tempfile.TemporaryDirectory() as folder:
        mdb = Path(folder) / "source.mdb"
        mdb.write_bytes(section[48:])
        param = Param("VarWChar" if isinstance(value, str) else "Integer", value)
        sql = f"UPDATE [Device] SET [{column}] = ? WHERE [DeviceID] <> 1"
        JetDatabase(mdb).write([Statement(sql, [param])])
        sections[6] = section[:48] + mdb.read_bytes()
    path.write_bytes(format_container(Container(tuple(sections), container.screens)))


def rows(tables: dict[str, list[str]], table: str) -> list[dict[str, Any]]:
    return [json.loads(row) for row in tables[table]]


def without_uses(tables: dict[str, list[str]]) -> dict[str, list[Any]]:
    """Return *tables* without the count of uses in each tag."""
    tags = [{k: v for k, v in row.items() if k != "Ref"} for row in rows(tables, "Tag")]
    return {**tables, "Tag": tags}


def test_an_import_adds_no_device_and_uses_the_tags_of_the_project(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    # What each project is, and the tags of the screens that go into it.
    projects = {
        "mixer": bits("Mixer", 113, "Mixer run 310", "Mixer new 311"),
        "ethernet": bits("Kiln", 113, "Kiln run 20", "Kiln new 21"),
        "serial": bits("Kiln", 107, "Kiln run 20"),  # `push` adds no tag on the serial port.
    }
    shutil.copyfile(FIXTURES / "fixture.cmpv", out / "fixture.cmpv")

    with cd.CmoreLock(cd.default_lock_path(), "live test of write_ea9 with a workspace") as lock:
        # The projects.
        first = projects["mixer"][:1]
        write_ea9(out / "second.eap9", screen(100, first[0]), first, click=Click("Mixer"))
        for name, protocol in (("ethernet", 113), ("serial", 107)):
            tags = projects[name][:1]
            click = Click("Kiln", KILN, protocol)
            write_ea9(out / f"{name}.eap9", screen(1, tags[0]), tags, click=click)
        set_connection(out / "ethernet.eap9", "PLCIPAddress", "192.168.0.10")
        set_connection(out / "serial.eap9", "StationNumber", 9)
        for name in ("second", "ethernet", "serial"):
            with cd.StartTurn(lock.path):
                convert_ea9(out / f"{name}.eap9", out / f"{name}.cmpv")

        with cd.cmore_session("pull", held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(out / "fixture.cmpv")
            import_screens.import_screens(s, out / "second.cmpv", True)
            s.save_as(out / "mixer.cmpv")
            s.close()
            for name in projects:
                s.open(out / f"{name}.cmpv")
                folder = tmp_path / name
                code, result = cli(desktop, "pull", str(folder), "--pid", str(pid))
                assert code == 0, result
                s.close()

        # The screens. The numbers of the CLICKs are not 2, the number of a file without workspace.
        found = {name: workspace_click(tmp_path / name, tags) for name, tags in projects.items()}
        assert found == {
            "mixer": Click("Mixer", 3, 113),
            "ethernet": Click("Kiln", KILN, 113),
            "serial": Click("Kiln", KILN, 107),
        }
        for name, tags in projects.items():
            source = out / f"{name}_screens.eap9"
            write_ea9(source, screen(200, tags[0]), tags, workspace=tmp_path / name)
            with cd.StartTurn(lock.path):
                convert_ea9(source, source.with_suffix(".cmpv"))

        with cd.cmore_session("import", held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()

            def run(*argv: str | Path) -> tuple[int, dict[str, Any]]:
                return cli(desktop, *map(str, argv), "--pid", str(pid))

            for name, tags in projects.items():
                source, folder = out / f"{name}_screens.eap9", tmp_path / name
                s.open(out / f"{name}.cmpv")
                code, result = run("add-screens", source, folder)
                assert code == 0, result
                assert result["notes"] == []
                assert result["counts"]["tags"]["unchanged"] == 1
                if len(tags) > 1:
                    assert run("push", folder)[0] == 0
                    code, result = run("add-screens", source, folder)
                assert (code, result["ready"]) == (0, True), result

                on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
                before = dump_tables(desktop, pid, out / f"{name}_before.json")
                import_screens.import_screens(s, source.with_suffix(".cmpv"), True)
                on_desktop(desktop, lambda: press_ok_in_tag_name_database(desktop, pid))
                after = dump_tables(desktop, pid, out / f"{name}_after.json")
                # The rows of the devices have the settings of the connection too.
                assert without_uses(after) == without_uses(before)
                uses = [
                    {row["TagName"]: row["Ref"] for row in rows(tables, "Tag")}
                    for tables in (before, after)
                ]
                grown = {tag for tag, count in uses[1].items() if count != uses[0][tag]}
                assert grown == {tags[0].tag_name}
                devices = {row["DeviceName"]: row for row in rows(after, "Device")}
                if name == "ethernet":
                    assert devices["Kiln"]["PLCIPAddress"] == "192.168.0.10"
                if name == "serial":
                    assert devices["Kiln"]["StationNumber"] == 9
                s.close()
