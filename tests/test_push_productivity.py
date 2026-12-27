"""Tests of `pycmore push` with the tags of a Productivity, in the projects of the three programs.

tests/test_plcs_live.py compares the rows with those of each program's own import.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from pycmore.live._editors import CM5, EA9, MICRO, Editor
from pycmore.live._project import Plan, PlanError, Project, plan, read_project
from pycmore.tags import Device, DeviceKind, Tag, TagDataType
from tests.live_fakes import FakeDatabase, _tag, project_tables

T = TagDataType


def _open_project(kind: DeviceKind, *rows: dict[str, Any], editor: Editor = CM5) -> Project:
    """Return the open project with the Productivity PACK and its tags *rows*."""
    tables = project_tables()
    device = Device(kind, "PACK")
    tables["Device"].append({"DeviceID": 4, "DeviceName": "PACK", "Protocol": device.protocol})
    tables["Tag"] += rows
    db: Any = FakeDatabase(tables)
    return read_project(db, editor)


def _written(result: Plan) -> list[tuple[Any, ...]]:
    columns = ("MemoryType", "Address", "Bit", "Flag", "DataType", "DataCount")
    return [tuple(row.values[c].value for c in columns) for row in result.rows]


@pytest.mark.parametrize("editor", [CM5, EA9, MICRO], ids=lambda e: e.key)
@pytest.mark.parametrize("kind", ["productivity", "productivity serial"])
def test_push_adds_and_changes_a_tag(kind: DeviceKind, editor: Editor) -> None:
    old = _tag(10030, 4, "LEVEL", 1, "S16", "7")
    held = _open_project(kind, old, editor=editor)
    plc = Device(kind, "PACK")
    tags = [
        plc.tag("SPEED", "S16-1"),
        plc.tag("PART", "AR1S16-3(4)/5"),
        plc.tag("TEXT", "STR-8", data_count=16),
        Tag("LEVEL", T.DISCRETE, "S160007/9", plc),
    ]
    result = plan(held, tags)
    assert _written(result) == [
        ("S16", "000001", 255, 255, 1, 1),
        ("AR1S16", "000003(4)", 5, 255, 0, 1),
        ("STR", "000008", 255, 255, 8, 16),
        ("S16", "0007", 9, 255, 0, 1),
    ]
    # The project has `S160007/09` after the push, and so does the next `pull`.
    assert result.tags["LEVEL"].address == "S160007/09"
    # The digits of the project stay.
    (row,) = plan(held, [replace(held.tags["LEVEL"], retentive=True)]).rows
    assert (row.values["Address"].value, row.values["Retentive"].value) == ("7", True)


def test_push_refuses_an_address_that_c_more_does_not_have() -> None:
    held = _open_project("productivity")
    plc = Device("productivity", "PACK")
    tags = [Tag("A", T.DISCRETE, "S16-000001/3", plc), Tag("B", T.DISCRETE, "S16000001/16", plc)]
    with pytest.raises(PlanError) as error:
        plan(held, tags)
    assert error.value.problems == [
        "Tag 'A': C-more does not read the address 'S16-000001/3'. Write S16000001/03.",
        "Tag 'B': S16000001 has the bits 0 to 15, not 16.",
    ]


def test_push_to_a_micro_refuses_an_odd_length() -> None:
    """The import of C-more Micro makes the length even, without a message."""
    odd = Device("productivity", "PACK").tag("TEXT", "STR-8", data_count=15)
    assert len(plan(_open_project("productivity"), [odd]).rows) == 1
    with pytest.raises(PlanError, match="data_count is 15.* makes it an even number. Write 16"):
        plan(_open_project("productivity", editor=MICRO), [odd])
