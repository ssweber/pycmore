"""Tests of the CLICK that `write_ea9` writes, and of reading it from a workspace.

tests/test_ea9_click_live.py imports such files into projects in C-more.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import project
from pycmore.ea9._click import Click, workspace_click
from pycmore.ea9._container import parse_container
from pycmore.ea9._rect import Rect
from pycmore.ea9._source import read_source
from pycmore.ea9.objects import PushButton, Screen
from pycmore.ea9.project import write_ea9
from pycmore.live._jet import JetDatabase, JetError
from pycmore.live._project import project_from_tables, read_tables
from pycmore.live._workspace import WorkspaceError, pull
from pycmore.tags import INTERNAL_DEVICE, Tag, TagDataType
from tests.jet_memory import remembered
from tests.live_fakes import FakeDatabase, project_tables

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")


@pytest.fixture(scope="module", autouse=True)
def _jet_memory() -> Iterator[None]:
    with remembered():
        yield


PAGE = Tag("Page", TagDataType.DISCRETE)


def bit(device: str, protocol: int = 113, name: str = "Run") -> Tag:
    return Tag(name, TagDataType.DISCRETE, "C1", device, protocol)


def screens(tag: Tag) -> list[Screen]:
    return [Screen(1, "Main", (PushButton("PB", Rect(10, 20, 100, 50), tag=tag.tag_name),))]


def workspace(folder: Path, *devices: tuple[int, str, int]) -> Path:
    """Pull a project that has *devices*, each with its number, name and protocol."""
    rows = [(1, INTERNAL_DEVICE, 0), *devices]
    tables = {name: [] for name in project_tables()} | {
        "Device": [{"DeviceID": i, "DeviceName": n, "Protocol": p} for i, n, p in rows]
    }
    database = FakeDatabase(tables)

    pull(folder, "plant.cmpv", project_from_tables(read_tables(database)))
    return folder


def device_rows(path: Path, folder: Path) -> list[dict[str, Any]]:
    section = parse_container(path.read_bytes()).sections[6]
    assert section is not None
    mdb = folder / "read.mdb"
    mdb.write_bytes(section[48:])
    return JetDatabase(mdb).query("SELECT * FROM [Device] ORDER BY [DeviceID]").dicts()


# The CLICK of a workspace


def test_the_click_comes_from_the_workspace(tmp_path: Path) -> None:
    folder = workspace(tmp_path / "ws", (2, "KOYO", 5), (4, "Mixer", 107))
    assert workspace_click(folder, [bit("Mixer", 107), PAGE]) == Click("Mixer", 4, 107)


def test_the_tags_choose_between_two_clicks(tmp_path: Path) -> None:
    folder = workspace(tmp_path / "ws", (5, "A", 113), (3, "B", 113))
    assert workspace_click(folder, [bit("A")]) == Click("A", 5)
    assert workspace_click(folder, [bit("B")]) == Click("B", 3)
    assert workspace_click(folder, [PAGE]) == Click("B", 3)  # The lowest number.
    with pytest.raises(WorkspaceError, match="on the CLICKs 'A' and 'B'. A file has one CLICK"):
        workspace_click(folder, [bit("A"), bit("B", name="Stop")])


@pytest.mark.parametrize("tag", [bit("DEV001"), bit("Mixer", 113), bit("KOYO", 5)])
def test_a_tag_on_another_device_is_refused_with_the_right_one(tmp_path: Path, tag: Tag) -> None:
    folder = workspace(tmp_path / "ws", (2, "KOYO", 5), (4, "Mixer", 107))
    with pytest.raises(WorkspaceError) as caught:
        workspace_click(folder, [tag, bit("Mixer", 107, "Stop")])
    message = str(caught.value)
    assert (
        f"tags with device_name={tag.device_name!r} and protocol_id={tag.protocol_id}." in message
    )
    assert message.endswith("Give the tags device_name='Mixer' and protocol_id=107.")


def test_a_project_without_a_click_is_refused(tmp_path: Path) -> None:
    folder = workspace(tmp_path / "ws", (2, "KOYO", 5))
    with pytest.raises(WorkspaceError, match="has no CLICK. Add one .* every tag is internal"):
        workspace_click(folder, [PAGE])
    # Without a workspace, add-screens would refuse these tags too.
    with pytest.raises(WorkspaceError, match="has no CLICK. Add one") as caught:
        workspace_click(folder, [bit("DEV001")])
    assert "leave workspace out" not in str(caught.value)


def test_a_folder_that_is_no_workspace_is_refused(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError, match="Run pycmore pull"):
        write_ea9(tmp_path / "a.eap9", screens(PAGE), [PAGE], workspace=tmp_path)


def test_a_snapshot_of_an_older_pycmore_needs_a_pull(tmp_path: Path) -> None:
    folder = workspace(tmp_path / "ws", (2, "DEV001", 113))
    path = folder / ".pycmore" / "base.json"
    base = json.loads(path.read_text(encoding="utf-8"))
    assert base.pop("device_ids") == {INTERNAL_DEVICE: 1, "DEV001": 2}
    path.write_text(json.dumps(base), encoding="utf-8")
    with pytest.raises(WorkspaceError, match="older pycmore wrote it. .* run pycmore pull"):
        workspace_click(folder, [])


# The file


@windows
@pytest.mark.parametrize("protocol", [113, 107])
def test_the_file_has_the_click_of_the_workspace(tmp_path: Path, protocol: int) -> None:
    folder = workspace(tmp_path / "ws", (2, "Old", 113), (7, "Mixer", protocol))
    tags = [bit("Mixer", protocol), PAGE]
    path = tmp_path / "a.eap9"
    write_ea9(path, screens(tags[0]), tags, workspace=folder)
    source = read_source(path)
    assert source.devices == {INTERNAL_DEVICE: 1, "Mixer": 7}
    assert source.tags == {tag.tag_name: tag for tag in tags}


@windows
def test_only_the_identity_of_an_ethernet_click_changes(tmp_path: Path) -> None:
    write_ea9(tmp_path / "a.eap9", screens(PAGE), [PAGE])
    write_ea9(tmp_path / "b.eap9", screens(PAGE), [PAGE], click=Click("Mixer", 255))
    internal, base = device_rows(tmp_path / "a.eap9", tmp_path)
    changed = base | {"DeviceID": 255, "DeviceName": "Mixer"}
    assert device_rows(tmp_path / "b.eap9", tmp_path) == [internal, changed]


@windows
def test_a_file_without_tags_has_the_click_too(tmp_path: Path) -> None:
    path = tmp_path / "a.eap9"
    write_ea9(path, [Screen(1, "Main", ())], [], click=Click("Mixer", 3, 107))
    row = device_rows(path, tmp_path)[1]
    assert (row["DeviceID"], row["DeviceName"], row["Protocol"]) == (3, "Mixer", 107)


SAMPLE = Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project") / (
    "Managing Logging Devices.eap9"
)


@windows
@pytest.mark.skipif(not SAMPLE.is_file(), reason="needs the samples of the EA9 editor")
def test_a_serial_click_is_the_one_that_the_editor_wrote(tmp_path: Path) -> None:
    path = tmp_path / "a.eap9"
    write_ea9(path, screens(PAGE), [PAGE], click=Click("DEV001", 2, 107))
    assert device_rows(path, tmp_path) == device_rows(SAMPLE, tmp_path)


@pytest.mark.parametrize(
    ("click", "message"),
    [
        (Click(""), "name is ''"),
        (Click("<internal>"), "name is '<internal>'"),
        (Click("a\0"), "name is not valid"),
        (Click(5), "name is 5. Pass a str."),  # ty: ignore
        (Click(number=1), "number is 1. It must be 2 to 255."),
        (Click(number=256), "number is 256"),
        (Click(number=True), "number is True"),
        (Click(protocol=100), r"protocol is 100. It must be 113 \(Ethernet\) or 107"),
    ],
)
def test_a_wrong_click_is_refused(tmp_path: Path, click: Click, message: str) -> None:
    with pytest.raises(ValueError, match=f"^The CLICK of the file: {message}"):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "Main", ())], [], click=click)


def test_a_click_and_a_workspace_exclude_each_other(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Pass workspace or click, not both"):
        write_ea9(tmp_path / "a.eap9", [], [], workspace=tmp_path, click=Click())
    with pytest.raises(TypeError, match="click is str. Pass a Click"):
        write_ea9(tmp_path / "a.eap9", [], [], click="Mixer")  # ty: ignore


@pytest.mark.parametrize("tag", [bit("Mixer"), bit("DEV001", 107)])
def test_a_tag_of_another_click_points_to_the_workspace(tmp_path: Path, tag: Tag) -> None:
    with pytest.raises(ValueError, match="The CLICK of the file is 'DEV001'.* as workspace"):
        write_ea9(tmp_path / "a.eap9", screens(tag), [tag])


def test_another_click_needs_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(project.sys, "platform", "linux")
    with pytest.raises(JetError, match="only on Windows"):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "Main", ())], [], click=Click("Mixer"))


@windows
def test_a_click_that_the_database_changed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = Click("Other").statements()
    monkeypatch.setattr(Click, "statements", lambda _: other)
    with pytest.raises(JetError, match=re.escape("The database holds the devices")):
        write_ea9(tmp_path / "a.eap9", screens(PAGE), [PAGE], click=Click("Mixer"))
