"""Tests of the PLCs that `write_ea9` and `write_micro` write, with and without a project.

tests/test_ea9_devices_live.py imports such files into projects in C-more, in the EA9 editor and in C-more Micro.
"""

from __future__ import annotations

import json
import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _devices, objects, project
from pycmore.ea9._blocks import LayoutWarning
from pycmore.ea9._container import EA9, MICRO, parse_container
from pycmore.ea9._devices import (
    FilePlan,
    ProjectDevices,
    plan_file,
    target_project,
    workspace_devices,
)
from pycmore.ea9._rect import Rect
from pycmore.ea9._source import read_source
from pycmore.ea9._warned import Flaw
from pycmore.ea9.build import PANEL_7IN, Panel, Screen, lamp
from pycmore.ea9.micro import of_project, read_micro, write_micro
from pycmore.ea9.objects import PushButton
from pycmore.ea9.project import panel_contents, protocol_list, read_devices, write_ea9
from pycmore.ea9.read import read_ea9
from pycmore.live._jet import JetError
from pycmore.live._project import DeviceRow, project_from_tables, read_tables
from pycmore.live._workspace import WorkspaceError, pull
from pycmore.tags import (
    INTERNAL_DEVICE,
    Cells,
    Device,
    Origin,
    Tag,
    TagDataType,
    read_tags_csv,
    same_plc,
    write_tags_csv,
)

from .live_fakes import FakeDatabase, _tag, project_tables
from .micro_candidates import micro_screen

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")


PAGE = Tag("Page", TagDataType.DISCRETE)
PRESS = Device("click", "PRESS", ip="192.0.2.10")
LINE = Device("click", "LINE2", ip="192.0.2.11")
OLD = Device("click serial", "OLD", station=3)


def plan(*tags: Tag, project: ProjectDevices | None = None, **more: Any) -> FilePlan:
    """Return the plan of a file whose screens use each of *tags*."""
    return plan_file({t.tag_name: t for t in tags}, {t.tag_name: 1 for t in tags}, project, **more)


def numbers(found: FilePlan) -> dict[str, int]:
    return {plc.name: plc.device_id for plc in found.plcs}


def known(*plcs: tuple[int, str, int], **settings: dict[str, Any]) -> ProjectDevices:
    """Return a project with *plcs*, each with its number, name and driver."""
    rows = [DeviceRow(1, INTERNAL_DEVICE, 0)]
    rows += [DeviceRow(n, name, driver, settings.get(name, {})) for n, name, driver in plcs]
    return ProjectDevices("The project of plant", False, {row.name: row for row in rows})


def screens(*tags: Tag) -> list[objects.Screen]:
    names = [tag.tag_name for tag in tags]
    buttons = [PushButton(n, Rect(10, 60 * i, 90, 50), tag=n) for i, n in enumerate(names)]
    return [objects.Screen(1, "Main", tuple(buttons))]


# The numbers of the PLCs


def test_the_number_of_a_plc_follows_from_its_name() -> None:
    """The project can have another PLC with a number from 2 on, and an import finds a tag by the number."""
    tags = [
        LINE.tag("A", "C1"),
        PAGE,
        PRESS.tag("B", "C1"),
        LINE.tag("C", "C2"),
        OLD.tag("D", "C1"),
    ]
    found = plan(*tags)
    assert found.plcs[0].device_id > 65 and found.plcs[-1].device_id < 256
    assert (found.problems, found.notes) == ((), ())
    assert found.protocols == [107, 113]
    for tag in tags[2:]:
        assert numbers(plan(tag)).items() <= numbers(found).items()
    assert numbers(plan(Device("click").tag("A", "C1"))) == {"DEV001": 2}


def test_plcs_with_numbered_names_never_get_one_number() -> None:
    names = [f"LINE{n}" for n in range(1, 65)] + ["LINE01"]
    found = [
        next(iter(numbers(plan(Device("click", name).tag("A", "C1"))).values())) for name in names
    ]
    assert len(set(found[:64])) == 64
    assert found[0] != found[-1]


def test_two_plcs_of_a_file_never_get_one_number() -> None:
    taken = {1}
    for _ in range(190):
        number = _devices._number_of("PRESS", taken)
        assert number not in taken
        taken.add(number)
    assert taken == {1, *range(66, 256)}


def test_a_new_plc_of_a_project_has_the_number_of_its_name() -> None:
    """The next number of the project can be that of another name, or of a PLC that C-more added after the pull."""
    names = ("LINE1", "LINE2", "LINE3")
    alone = {name: numbers(plan(Device("click", name).tag("A", "C1")))[name] for name in names}
    there = known((2, "DEV001", 113), *((alone[name], name, 113) for name in names[:2]))
    pack = numbers(plan(Device("click", "PACK").tag("A", "C1"), project=there))["PACK"]
    assert pack not in {3, *alone.values()}
    for base in (there, known((2, "DEV001", 113)), known((2, "PRESS", 113), (255, "OVEN", 113))):
        found = plan(Device("click", "LINE3").tag("A", "C1"), project=base)
        assert numbers(found) == {"LINE3": alone["LINE3"]}


def test_a_new_plc_of_a_project_never_gets_a_number_that_the_project_has() -> None:
    own = numbers(plan(LINE.tag("B", "C1")))["LINE2"]
    there = known((2, "PRESS", 113), (own, "OVEN", 113))
    assert numbers(plan(LINE.tag("B", "C1"), project=there)) == {"LINE2": own + 1}


def test_the_station_1_is_the_default() -> None:
    row = DeviceRow(2, "OLD", 107, {"Addr": 5, "StationNumber": 1})
    assert row.device() == Device("click serial", "OLD")
    assert replace(row, settings={"Addr": 5, "StationNumber": 3}).device() == Device(
        "click serial", "OLD", station=3
    )


def test_a_file_without_a_plc_tag_has_dev001() -> None:
    assert numbers(plan(PAGE)) == {"DEV001": 2}
    assert numbers(plan(PAGE, project=known((4, "PRESS", 113), (3, "MIT", 111)))) == {"MIT": 3}


def test_the_plcs_of_a_project_keep_their_numbers() -> None:
    there = known((5, "PRESS", 113), (3, "LINE2", 113), (9, "MIT", 111))
    tags = [Device("click", "PRESS").tag("A", "C1"), Device("click", "LINE2").tag("B", "C1")]
    found = plan(*tags, project=there)
    assert numbers(found) == {"LINE2": 3, "PRESS": 5}
    assert found.notes == ()


def test_a_plc_that_the_project_lacks_is_added() -> None:
    there = known((5, "PRESS", 113), (9, "MIT", 111))
    line = numbers(plan(LINE.tag("B", "C1")))
    found = plan(PRESS.tag("A", "C1"), LINE.tag("B", "C1"), project=known((5, "PRESS", 113)))
    assert numbers(found) == {"PRESS": 5, **line}
    assert numbers(plan(LINE.tag("B", "C1"), project=there)) == line
    assert any("has no PLC LINE2, so the import adds Device(" in note for note in found.notes)


# What the user reads


@pytest.mark.parametrize(
    ("device", "advice"),
    [
        (
            Device("click"),
            'has no PLC DEV001. Write Device("click", "PRESS") or Device("click serial", "LINE2"). If it is '
            'another PLC, give it its own name, such as Device("click", "OTHER").',
        ),
        (Device("click", "Press"), 'has the PLC as \'PRESS\'. Write Device("click", "PRESS").'),
        (
            Device("click serial", "PRESS"),
            'has PRESS as another kind of PLC. Write Device("click", "PRESS") instead of '
            'Device("click serial", "PRESS").',
        ),
    ],
)
def test_a_wrong_device_gets_the_line_to_write(device: Device, advice: str) -> None:
    there = known((2, "PRESS", 113), (3, "LINE2", 107))
    # Two tags with the same mistake give one message.
    (problem,) = plan(device.tag("A", "C1"), device.tag("B", "C2"), project=there).problems
    assert problem == f"The project of plant {advice}"


def test_a_long_name_is_refused_only_for_a_new_plc() -> None:
    tag = Device("click", "PRESS LINE").tag("A", "C1")
    (problem,) = plan(tag).problems
    assert "the name of a PLC in C-more has 1 to 8 letters, digits or _" in problem
    assert plan(tag, project=known((2, "PRESS LINE", 113))).problems == ()


def test_an_address_that_the_project_does_not_take_is_said_once() -> None:
    there = known((2, "PRESS", 113), PRESS={"PLCIPAddress": "192.0.2.77"})
    found = plan(PRESS.tag("A", "C1"), PRESS.tag("B", "C2"), project=there)
    (note,) = found.notes
    assert "has PRESS at 192.0.2.77. The file has the address of" in note
    assert isinstance(note, Flaw)
    assert note.short.endswith("has PRESS at 192.0.2.77, and the script has it at 192.0.2.10")
    assert "pycmore add-screens refuses the file" in note.advice
    same = known((2, "PRESS", 113), PRESS={"PLCIPAddress": "192.0.2.10"})
    assert plan(PRESS.tag("A", "C1"), project=same).notes == ()


@windows
def test_another_station_on_the_serial_port_is_named(tmp_path: Path) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        for name, station, old in (("a.eap9", 3, None), ("b.eap9", 4, tmp_path / "a.eap9")):
            tag = Device("click serial", "PRESS", station=station).tag("Run", "C1")
            with Panel(PANEL_7IN, tags=[tag]) as hmi, Screen(1, "Main"):
                lamp("Run", tag="Run")
            write_ea9(tmp_path / name, hmi, workspace=old)
    said = [line for each in caught for line in str(each.message).splitlines()]
    (line,) = [line for line in said if " has PRESS at " in line]
    assert "has PRESS at station 3 of the serial port 1, and the script has it at station 4" in line


def test_two_plcs_with_one_address_and_a_plc_without_one_get_a_warning() -> None:
    twin = Device("click", "PRESS2", ip="192.0.2.10")
    (note,) = plan(PRESS.tag("A", "C1"), twin.tag("B", "C1")).notes
    assert note.startswith("PRESS and PRESS2 have the same address, 192.0.2.10.")
    (note,) = plan(PRESS.tag("A", "C1"), Device("click", "BARE").tag("B", "C1")).notes
    assert note.startswith("BARE has no address in the file. Pass ip= to Device")
    # The one PLC of a new project has no address in C-more either.
    assert plan(Device("click").tag("A", "C1")).notes == ()


# Which tags are of one PLC

HERE = Device("click", ip="192.0.2.10")
THERE = Device("click", ip="192.0.2.20")
CLICK_AT: Any = {"DEV001": {"Port": 5, "PLCIPAddress": "192.0.2.10", "StationNumber": 1}}
OTHER_AT: Any = {"DEV001": {"Port": 5, "PLCIPAddress": "192.0.2.20", "StationNumber": 1}}


def from_file(where: str, *tags: Tag, micro: bool = False, **settings: Any) -> list[Tag]:
    """Return *tags* as pycmore reads them from the project file *where*, whose PLC has the number 5."""
    plcs = {(5, device.name, device.protocol) for tag in tags if (device := tag.device)}
    file = replace(known(*plcs, **settings), where=where, micro=micro)
    read = []
    for tag in tags:
        if tag.device is not None:
            tag = replace(tag, device=file.devices[tag.device.name].device())
        read.append(replace(tag, _origin=Origin(tag, Cells("C", "1"), file)))
    return read


ONE = from_file("one.eap9", HERE.tag("One", "C1"), **CLICK_AT)
MICRO_ONE = from_file("one.mgp", HERE.tag("ONE", "C1"), micro=True, **CLICK_AT)


@pytest.mark.parametrize(
    ("one", "two", "same"),
    [
        (HERE, HERE, True),
        (HERE, Device("click"), True),
        (HERE, THERE, False),
        (HERE, Device("click", "PRESS", ip="192.0.2.10"), False),
        (Device("click"), Device("click serial"), False),
        (OLD, Device("click serial", "OLD"), True),
        (OLD, Device("click serial", "OLD", station=4), False),
    ],
)
def test_the_name_the_kind_and_the_address_make_a_plc(one: Device, two: Device, same: bool) -> None:
    pair = one.tag("A", "C1"), two.tag("B", "C2")
    assert same_plc(*pair) is same_plc(*pair[::-1]) is same


def test_an_internal_tag_is_of_no_plc() -> None:
    assert same_plc(PAGE, PAGE)
    assert not same_plc(PAGE, HERE.tag("A", "C1"))


def test_a_tag_that_says_no_address_does_not_hide_two_plcs() -> None:
    tags = [plc.tag(f"T{n}", "C1") for n, plc in enumerate((Device("click"), HERE, THERE))]
    for order in (tags, tags[::-1], [tags[1], tags[0], tags[2]]):
        for there in (None, known((2, "DEV001", 113))):
            (problem,) = plan(*order, project=there).problems
            assert problem.startswith("Two PLCs have the name 'DEV001'")


def test_a_typed_address_and_that_of_an_old_project_are_two_plcs() -> None:
    """The file has one address for DEV001, so `add-screens` would not see the other one."""
    new = THERE.tag("New", "C5")
    for there in (None, known((2, "DEV001", 113), **OTHER_AT)):
        for tags in ([new, *ONE], [*ONE, new]):
            (problem,) = plan(*tags, project=there).problems
            assert problem.startswith("Two PLCs have the name 'DEV001'")
            assert (
                "leave the address out of your Device. Or, if the PLC has a new address, give each"
                in problem
            )
    # Both ways work.
    assert not plan(Device("click").tag("New", "C5"), *ONE).problems
    assert not plan(new, *(replace(tag, device=THERE) for tag in ONE)).problems


def file_address(*tags: Tag, project: ProjectDevices | None = None) -> dict[str, Any]:
    """Return the settings of the only PLC of a file with *tags*."""
    (plc,) = plan(*tags, project=project).plcs
    return dict(plc.settings)


@pytest.mark.parametrize("ip", ["", "192.0.2.77"])
def test_the_file_has_the_address_that_the_code_says(ip: str) -> None:
    """`add-screens` compares the address in the file, so what the code says must be there."""
    row = {"Port": 5, "PLCIPAddress": ip, "PLCPort": "503", "StationNumber": 7}
    there = known((2, "DEV001", 113), DEV001=row)
    assert file_address(HERE.tag("A", "C1"), project=there) == {**row, "PLCIPAddress": "192.0.2.10"}
    assert file_address(Device("click").tag("A", "C1"), project=there) == row
    # An old project says the address of its tags.
    assert file_address(*ONE, project=there) == {**row, **CLICK_AT["DEV001"]}
    # The user typed the address for the tags of an old project.
    typed = [replace(tag, device=THERE) for tag in ONE]
    assert file_address(*typed)["PLCIPAddress"] == "192.0.2.20"


def test_the_file_has_the_serial_port_and_the_station_that_the_code_says() -> None:
    here, old = ({"Port": port, "Addr": 1, "StationNumber": 3} for port in (1, 2))
    there = known((2, "OLD", 107), OLD=here)
    typed = replace(OLD, station=9).tag("A", "C1")
    assert file_address(typed, project=there) == {**here, "StationNumber": 9}
    assert file_address(*from_file("old.eap9", OLD.tag("A", "C1"), OLD=old), project=there) == old


def test_an_old_project_of_the_other_kind_of_panel_says_the_plc_port() -> None:
    """The serial port is one of the old panel, so the file does not get it."""
    at = {**CLICK_AT["DEV001"], "PLCPort": "503"}
    old = from_file("old.mgp", HERE.tag("ONE", "C1"), micro=True, DEV001=at)
    assert file_address(*old) == {"PLCIPAddress": "192.0.2.10", "PLCPort": "503"}
    old = from_file(
        "old.mgp", OLD.tag("ONE", "C1"), micro=True, OLD={"Port": 2, "StationNumber": 3}
    )
    assert file_address(*old) == {"StationNumber": 3}


def test_a_file_with_another_address_gets_the_warnings_of_the_project() -> None:
    """After the import, DEV001 has the address of the project. So it does not share that of MILL."""
    mill = {"Port": 5, "PLCIPAddress": "192.0.2.10", "StationNumber": 1}
    there = known((2, "DEV001", 113), (3, "MILL", 113), **OTHER_AT, MILL=mill)
    (note,) = plan(HERE.tag("A", "C1"), project=there).notes
    assert "has DEV001 at 192.0.2.20. The file has the address of" in note


def test_the_workspace_decides_the_address_of_the_tags_of_a_file() -> None:
    there = known((2, "DEV001", 113), **OTHER_AT)
    (note,) = plan(*ONE, project=there).notes
    assert note == (
        "The project of plant has DEV001 at 192.0.2.20, and one.eap9 has it at 192.0.2.10. The import keeps the "
        "first address, so the buttons work on the machine there. If you mean the other machine, give each tag of "
        'one.eap9 another PLC: dataclasses.replace(tag, device=Device("click", "OTHER", ip="192.0.2.10")).'
    )
    assert (
        plan(*from_file("two.eap9", THERE.tag("Two", "C2"), **OTHER_AT), project=there).notes == ()
    )
    at = {"Port": 5, "PLCIPAddress": "192.0.2.10"}
    tag = Tag("Level", "Signed_int_16", "V2000", Device(5, "KOYO"))
    other = known((2, "KOYO", 5), KOYO={"Port": 5, "PLCIPAddress": "192.0.2.20"})
    (note,) = plan(*from_file("one.eap9", tag, KOYO=at), project=other).notes
    assert note.endswith("If you mean the other machine, pass its project as workspace.")


def test_a_project_for_another_panel_decides_no_address() -> None:
    new = THERE.tag("New", "C5")
    for tags in ([new, *MICRO_ONE], [*MICRO_ONE, new]):
        (problem,) = plan(*tags).problems
        assert problem.startswith("Two PLCs have the name 'DEV001'")
        assert problem.endswith('such as Device("click", "OTHER", ip="192.0.2.20").')
    # The project is one for a C-more Micro, so it decides the number of DEV001 there.
    assert numbers(plan(*MICRO_ONE, micro=True)) == {"DEV001": 5}
    assert numbers(plan(*MICRO_ONE)) == {"DEV001": 2}


def test_a_changed_tag_does_not_lose_its_project() -> None:
    (tag,) = ONE
    for changed in (replace(tag, tag_name="Other"), replace(tag, address="C7")):
        found = plan(changed)
        assert (numbers(found), found.notes, found.cells) == ({"DEV001": 5}, (), {})
    assert plan(tag).cells == {"One": Cells("C", "1")}
    # With another PLC, the tag says nothing about the project of the import.
    assert numbers(plan(replace(tag, device=LINE))) == numbers(plan(LINE.tag("A", "C1")))


def test_a_typed_device_keeps_the_numbers_of_the_project() -> None:
    """In plant.mgp, 2 is the number of another PLC."""
    (tag,) = ONE
    typed = replace(tag, device=Device("click", ip="192.0.2.30"))
    assert (
        numbers(plan(typed)) == numbers(plan(typed, replace(tag, tag_name="Old"))) == {"DEV001": 5}
    )
    # A tag that is still from its project counts more than a typed one.
    (other,) = from_file("two.eap9", LINE.tag("Two", "C2"))
    moved = replace(other, device=Device("click", "LINE3"))
    assert numbers(plan(moved, tag))["DEV001"] == 5
    # Two projects have different numbers, and nothing says which one the file is for.
    assert numbers(plan(moved, typed)) == numbers(
        plan(Device("click", "LINE3").tag("A", "C1"), HERE.tag("B", "C2"))
    )


@pytest.mark.parametrize("own", [False, True], ids=["old", "typed"])
def test_the_project_of_the_screens_has_the_numbers(own: bool) -> None:
    file = replace(
        known((5, "DEV001", 113), (2, "PRESS", 113), (3, "LINE2", 113)), where="plant.eap9"
    )
    page = objects.Screen(1, "Main", (PushButton("PB", Rect(10, 60, 90, 50), tag="RUN"),))
    pages = of_project([page], file)
    tags = [
        Device("click", name, ip="192.0.2.30").tag(tag, "C1")
        for name, tag in (("DEV001", "RUN"), ("LINE2", "GO"))
    ]
    if not own:
        tags = [replace(tag, _origin=Origin(tag, Cells("C", "1"), file)) for tag in tags]
    _, found, project = panel_contents(pages, tags, micro=False)
    assert project is file
    assert numbers(plan_file(found, {"RUN": 1, "GO": 1}, project)) == {"DEV001": 5, "LINE2": 3}
    # C-more 9.03 cannot import a file into a project of C-more Micro.
    pages = of_project([page], replace(file, micro=True))
    assert panel_contents(pages, [HERE.tag("RUN", "C1")], micro=False)[2] is None


def test_the_project_of_an_internal_tag_counts_only_without_a_plc() -> None:
    page = replace(PAGE, _origin=Origin(PAGE, Cells("", ""), known((5, "PRESS", 113))))
    assert numbers(plan(page)) == {"PRESS": 5}
    assert numbers(plan(page, PRESS.tag("Run", "C1"))) == numbers(plan(PRESS.tag("Run", "C1")))


SERIAL_AT: Any = {"DEV001": {"Port": 1, "Addr": 1, "StationNumber": 1}}
EMPTY_AT: Any = {"DEV001": {"Port": 5, "PLCIPAddress": "", "StationNumber": 1}}
SERIAL = Device("click serial")


@pytest.mark.parametrize(
    ("plc", "at"), [(SERIAL, SERIAL_AT), (Device("click"), EMPTY_AT), (Device("click"), CLICK_AT)]
)
def test_the_plc_of_an_old_file_is_that_of_the_workspace(plc: Device, at: Any) -> None:
    one = from_file("one.eap9", plc.tag("one", "C1"), **at)
    there = known((2, "DEV001", plc.protocol), **at)
    for tags in (one, [plc.tag("Own", "C3")], [*one, plc.tag("Own", "C3")]):
        found = plan(*tags, project=there)
        assert (found.problems, found.notes) == ((), ())


def test_a_clear_difference_between_an_old_file_and_the_workspace_is_said() -> None:
    old = from_file("one.eap9", SERIAL.tag("One", "C1"), **SERIAL_AT)
    (problem,) = plan(*old, project=known((2, "DEV001", 113), **CLICK_AT)).problems
    assert "has DEV001 as another kind of PLC." in problem
    station = {"DEV001": {"Port": 1, "Addr": 1, "StationNumber": 3}}
    (note,) = plan(*old, project=known((2, "DEV001", 107), **station)).notes
    assert note.startswith(
        "The project of plant has DEV001 at station 3 of the serial port 1, and one.eap9 has it at station 1 of"
    )


@pytest.mark.parametrize("where", ["file", "workspace"])
def test_an_advice_names_a_plc_that_no_project_has(where: str) -> None:
    """Else the tags go to a third machine, the LINE1 that a project has already."""
    there = known((5, "DEV001", 113), (3, "LINE1", 113))
    old = Device("click").tag("One", "C1")
    tags = [HERE.tag("Here", "C3"), THERE.tag("There", "C4")]
    if where == "file":
        tags.append(replace(old, _origin=Origin(old, Cells("C", "1"), there)))
    found = plan(*tags, project=there if where == "workspace" else None)
    (problem,) = found.problems
    assert problem.startswith("Two PLCs have the name 'DEV001'")
    assert problem.endswith('such as Device("click", "OTHER", ip="192.0.2.20").')


# Two PLCs with one address


@pytest.mark.parametrize("stations", [(None, None), (3, 3), (1, None)])
def test_two_serial_plcs_with_one_station_get_a_warning(stations: tuple) -> None:
    tags = [
        Device("click serial", name, station=station).tag(name, "C1")
        for name, station in zip(("L1", "L2"), stations, strict=True)
    ]
    (note,) = plan(*tags).notes
    place = f"station {stations[0] or 1} of the serial port 1"
    assert note.startswith(f"L1 and L2 have the same address, {place}.")
    assert "Correct one address with station=" in note


def test_serial_plcs_with_two_stations_get_no_warning() -> None:
    tags = [Device("click serial", "L1").tag("A", "C1"), OLD.tag("B", "C1")]
    assert plan(*tags).notes == ()


def test_a_new_plc_is_compared_with_every_plc_of_the_project() -> None:
    ethernet = {"Port": 5, "PLCIPAddress": "192.0.2.11", "StationNumber": 1}
    serial = {"Port": 1, "Addr": 1, "StationNumber": 3}
    there = known((2, "PRESS", 113), (3, "MIXER", 107), PRESS=ethernet, MIXER=serial)
    _, note = plan(LINE.tag("A", "C1"), project=there).notes
    assert note.startswith("PRESS and LINE2 have the same address, 192.0.2.11.")
    assert "Correct one address with ip=" in note
    _, note = plan(OLD.tag("A", "C1"), project=there).notes
    assert note.startswith("MIXER and OLD have the same address, station 3 of the serial port 1.")
    note, _ = plan(Device("click", "BARE").tag("A", "C1"), project=there).notes[::-1]
    assert note.startswith("BARE has no address in the file.")


def test_the_limits_of_the_programs() -> None:
    clicks = [Device("click", f"P{n}", ip=f"192.0.2.{n}") for n in range(1, 66)]
    tags = [plc.tag(f"Tag{plc.name}", "C1") for plc in clicks]
    assert plan(*tags[:64]).problems == ()
    assert plan(*tags).problems == ("There are 65 PLCs. The most in C-more is 64.",)
    serial = Device("click serial", "S").tag("S", "C1")
    assert plan(*tags[:8], serial, micro=True).problems == ()
    (problem,) = plan(*tags[:9], serial, micro=True).problems
    assert problem == "There are 9 PLCs on Ethernet. The most in C-more Micro is 8."
    # A `DeviceID` has one byte, so there are not enough numbers for all of these.
    many = [Device("click serial", f"S{n}", station=n).tag(f"T{n}", "C1") for n in range(1, 192)]
    (problem,) = plan(*many).problems
    assert problem == "There are 191 PLCs. The most in C-more is 64."
    (problem,) = plan(*many, micro=True).problems
    assert problem == "There are 191 PLCs. The most that pycmore writes is 64."


# A PLC that is no CLICK


def test_a_tag_of_an_unknown_plc_needs_the_project() -> None:
    tag = Tag("Level", "Signed_int_16", "V2000", Device(5, "KOYO"))
    (problem,) = plan(tag).problems
    assert problem.endswith("pycmore pull wrote for the project, or its .eap9 file, as workspace.")
    (problem,) = plan(tag, micro=True).problems
    assert problem.endswith('Use read_micro("old.mgp").tags.')
    there = known((2, "KOYO", 5))
    (problem,) = plan(tag, project=there).problems
    assert problem.endswith(
        "the project of plant does not have it. Add or change the tag in C-more. Then save the project if "
        "workspace is its file, or pull again if it is a folder."
    )
    (problem,) = plan(tag, project=replace(there, where="Line 3.eap9")).problems
    assert "and Line 3.eap9 does not have it" in problem
    cells = Cells("V", "2000", 4)
    there = replace(there, tags={"Level": (tag, cells)})
    found = plan(tag, project=there)
    assert (found.problems, found.cells) == ((), {"Level": cells})
    (problem,) = plan(replace(tag, address="V2001"), project=there).problems
    assert "has it with other values" in problem


def test_a_tag_of_an_old_file_needs_its_plc_in_the_workspace() -> None:
    """Else the file has a tag of a PLC that it does not have."""
    tag = Tag("Level", "Signed_int_16", "V2000", Device(5, "KOYO"))
    old = replace(tag, _origin=Origin(tag, Cells("V", "2000"), known((66, "KOYO", 5))))
    found = plan(old, project=known((2, "KOYO", 5)))
    assert (found.problems, numbers(found)) == ((), {"KOYO": 2})
    (problem,) = plan(old, project=known((2, "DEV001", 113))).problems
    assert "and the project of plant does not have it" in problem


def test_a_tag_that_nothing_uses_stops_no_file_for_a_project() -> None:
    bad = Tag("Level", "Signed_int_16", "V2000", Device(5, "KOYO"))
    good = PRESS.tag("Run", "C1")
    tags = {"Level": bad, "Run": good}
    there = known((2, "PRESS", 113), (3, "KOYO", 5), PRESS={"PLCIPAddress": "192.0.2.10"})
    found = plan_file(tags, {"Run": 1}, there)
    assert (found.problems, found.tags) == ((), {"Run": good})
    assert numbers(found) == {"PRESS": 2}
    (note,) = found.notes
    assert note.startswith("The file does not have 1 tag (Level), because pycmore cannot write")
    assert plan_file(tags, {"Run": 1, "Level": 1}, there).problems
    assert plan_file(tags, {"Run": 1}).problems  # There is no project that has the tag already.


# The workspace


def workspace(folder: Path, change: Callable[[dict[str, list[dict[str, Any]]]], None]) -> Path:
    """Pull the project of the fakes after *change* to its tables."""
    tables = project_tables()
    columns = {"Port": 0, "PLCIPAddress": "", "Addr": 0}
    tables["Device"] = [row | columns for row in tables["Device"]]
    change(tables)
    pull(folder, "plant.cmpv", project_from_tables(read_tables(FakeDatabase(tables))))
    return folder


def two_plcs(tables: dict[str, list[dict[str, Any]]]) -> None:
    """Add the PLC `KOYO`, which is no CLICK, with a bit of a word and a flag."""
    koyo = {"DeviceID": 4, "DeviceName": "KOYO", "Protocol": 5, "Port": 5, "Addr": 7}
    tables["Device"].append(koyo | {"PLCIPAddress": "192.0.2.44"})
    tables["Device"][1]["PLCIPAddress"] = "192.0.2.43"
    tables["Tag"] += [
        _tag(10030, 4, "Word", 1, "V", "2000"),
        _tag(10031, 4, "Bit 4", 0, "V", "2000", Bit=4),
        _tag(10032, 4, "Flag 2", 0, "T", "7", Flag=2),
        _tag(10033, 2, "Clock", 0, "SC", "5"),
    ]


def test_the_tags_of_a_workspace_bring_their_cells(tmp_path: Path) -> None:
    folder = workspace(tmp_path / "ws", two_plcs)
    tags = read_tags_csv(folder / "tags.csv")
    there = workspace_devices(folder)
    found = plan(*tags.values(), project=there)
    assert (found.problems, found.notes) == ((), ())
    assert numbers(found) == {"DEV001": 2, "KOYO": 4}
    assert [plc.settings["PLCIPAddress"] for plc in found.plcs] == ["192.0.2.43", "192.0.2.44"]
    assert found.cells["Word"] == Cells("V", "2000")
    assert found.cells["Bit 4"] == Cells("V", "2000", 4)
    assert found.cells["Flag 2"] == Cells("T", "7", 255, 2)
    # The bank SC is one that pycmore does not write for a tag of its own.
    assert found.cells["Clock"] == Cells("SC", "5")
    assert found.cells["Bit of word"] == Cells("DS", "9", 3)


def _kept_word(folder: Path) -> tuple[Tag, Tag, dict[str, Tag]]:
    """Make a workspace whose project has the tag `Word` with Retentive on. Return it on and off, and all tags."""

    def change(tables: Any) -> None:
        two_plcs(tables)
        next(row for row in tables["Tag"] if row["TagName"] == "Word")["Retentive"] = True

    tags = read_tags_csv(workspace(folder, change) / "tags.csv")
    assert tags["Word"].retentive
    return tags["Word"], replace(tags["Word"], retentive=False), tags


def test_a_value_that_the_user_typed_stays(tmp_path: Path) -> None:
    """The project replaces only a value that `Device.tag` gave the tag."""
    folder = tmp_path / "ws"
    on, off, _ = _kept_word(folder)
    project = workspace_devices(folder)
    assert plan(off, project=project).tags["Word"] == on
    typed = replace(off, data_count=2)
    assert plan(typed, project=project).tags["Word"] == replace(typed, retentive=True)
    without = replace(project, tags={"Word": (off, project.tags["Word"][1])})
    assert plan(on, project=without).tags["Word"] == on
    assert plan(on, project=without).notes == ()


def test_a_tag_that_tags_csv_changed_keeps_the_values_of_the_code(tmp_path: Path) -> None:
    """`add-screens` tells the user which value to set in the code, so the project must not replace it."""
    folder = tmp_path / "ws"
    _, off, tags = _kept_word(folder)
    write_tags_csv(folder / "tags.csv", (tags | {"Word": off}).values())
    assert plan(off, project=workspace_devices(folder)).tags["Word"] == off


@pytest.mark.parametrize("content", [None, "no tags"], ids=["missing", "damaged"])
def test_a_tags_csv_that_pycmore_cannot_read_gets_a_warning(
    tmp_path: Path, content: str | None
) -> None:
    folder = tmp_path / "ws"
    on, off, _ = _kept_word(folder)
    (folder / "tags.csv").unlink()
    if content is not None:
        (folder / "tags.csv").write_text(content, encoding="utf-8")
    found = plan(off, project=workspace_devices(folder))
    assert found.tags["Word"] == on  # As at the last pull.
    (note,) = found.notes
    assert note.startswith(f"pycmore could not read {folder / 'tags.csv'}: ")
    assert f"run pycmore pull {folder} --force. That replaces all your edits" in note


def test_a_workspace_that_does_not_fit_is_refused(tmp_path: Path) -> None:
    with pytest.raises(WorkspaceError, match="run pycmore pull"):
        write_ea9(tmp_path / "a.eap9", screens(PAGE), [PAGE], workspace=tmp_path)
    folder = workspace(tmp_path / "ws", two_plcs)
    path = folder / ".pycmore" / "base.json"
    base = json.loads(path.read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match=r"is for a CM5 or an EA9 panel, .*\. Use write_ea9 for"):
        write_micro(tmp_path / "a.mgp", [micro_screen(1, "Main")], workspace=folder)
    path.write_text(json.dumps(base | {"program": "micro"}), encoding="utf-8")
    with pytest.raises(ValueError, match=r"is for C-more Micro, .*\. Use write_micro for"):
        write_ea9(tmp_path / "a.eap9", screens(PAGE), [PAGE], workspace=folder)
    assert target_project(folder, tmp_path / "a.mgp", micro=True).micro
    for key in ("device_ids", "device_rows", "tag_rows"):
        older = {name: value for name, value in base.items() if name != key}
        path.write_text(json.dumps(older), encoding="utf-8")
        with pytest.raises(WorkspaceError, match="older pycmore wrote it. .* run pycmore pull"):
            workspace_devices(folder)


@pytest.mark.parametrize("micro", [False, True])
def test_a_project_file_that_is_not_there_is_refused(tmp_path: Path, micro: bool) -> None:
    suffix = ".mgp" if micro else ".eap9"
    new = tmp_path / f"new{suffix}"
    match = rf"there is no such file\. Pass the {suffix} file .* or the folder that pycmore pull"
    with pytest.raises(ValueError, match=match):
        target_project(tmp_path / f"old{suffix}", new, micro=micro)
    with pytest.raises(ValueError, match=r"cannot read a \.cmpv file\. .* run pycmore pull"):
        target_project(tmp_path / "old.cmpv", new, micro=micro)
    (tmp_path / "notes.txt").write_text("no project", encoding="utf-8")
    with pytest.raises(
        ValueError, match="It is not a project of the EA9 editor or of C-more Micro"
    ):
        target_project(tmp_path / "notes.txt", new, micro=micro)


@windows
@pytest.mark.parametrize("suffix", [".eap9", ".mgp"])
def test_a_project_file_gives_the_numbers_of_its_plcs(tmp_path: Path, suffix: str) -> None:
    old, new, other = (tmp_path / f"{name}{suffix}" for name in ("Old", "new", "other"))
    write, read, page = (
        (write_micro, read_micro, [micro_screen(1, "Main")])
        if suffix == ".mgp"
        else (write_ea9, read_ea9, screens())
    )
    there = known((2, "PRESS", 113), (3, "LINE2", 113), LINE2={"PLCIPAddress": "192.0.2.50"})
    there = replace(there, micro=suffix == ".mgp")
    run = PRESS.tag("RUN", "C1")
    from_there = replace(run, _origin=Origin(run, Cells("C", "1"), there))
    line_before = replace(LINE, ip="192.0.2.99")
    with pytest.warns(LayoutWarning):
        write(old, page, [from_there, replace(from_there, tag_name="RUN2", device=line_before)])
    # The numbers do not follow from the names. The address of LINE2 is that of the code, or else of the project.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        write(new, page, [LINE.tag("RUN2", "C1")], workspace=old)
        untyped = Device("click", "LINE2").tag("RUN2", "C1")
        write(tmp_path / f"untyped{suffix}", page, [untyped], workspace=old)
        write(other, page, [LINE.tag("RUN2", "C1")])
    form = MICRO if suffix == ".mgp" else EA9
    rows = [read_devices(parse_container(path.read_bytes(), form))[1] for path in (new, other)]
    untyped_rows = read_devices(
        parse_container((tmp_path / f"untyped{suffix}").read_bytes(), form)
    )[1]
    assert [(row["DeviceID"], row["DeviceName"]) for row in rows][0] == (3, "LINE2")
    assert rows[1]["DeviceID"] != 3
    assert (rows[0]["PLCIPAddress"], untyped_rows["PLCIPAddress"]) == ("192.0.2.11", "192.0.2.99")
    # The tags of an unknown PLC come from the file too.
    assert target_project(old, new, micro=suffix == ".mgp").tags.keys() == {"RUN", "RUN2"}
    with pytest.raises(ValueError, match="Give the new file another name"):
        write(old, page, [run], workspace=old)
    wrong = write_ea9 if suffix == ".mgp" else write_micro
    page = screens() if suffix == ".mgp" else [micro_screen(1, "Main")]
    path = tmp_path / ("wrong.eap9" if suffix == ".mgp" else "wrong.mgp")
    with pytest.raises(ValueError, match=rf"Use {write.__name__} for that project"):
        wrong(path, page, [run], workspace=old)


# The files


def drivers(path: Path) -> tuple[int, list[int]]:
    """Return the driver at byte 65 of the first section, and the list of the drivers."""
    form = MICRO if path.suffix == ".mgp" else EA9
    first = parse_container(path.read_bytes(), form).sections[0]
    assert first is not None
    start, end = protocol_list(first, form)
    words = [int.from_bytes(first[at : at + 2], "little") for at in range(start, end, 2)]
    assert words[0] == len(words) - 1
    return int.from_bytes(first[65:67], "little"), words[1:]


@windows
@pytest.mark.parametrize("suffix", [".eap9", ".mgp"])
def test_a_file_with_three_clicks_comes_back(tmp_path: Path, suffix: str) -> None:
    tags = [
        PRESS.tag("PRESS_RUN", "Y1"),
        LINE.tag("LINE_RUN", "Y1"),
        OLD.tag("OLD_RUN", "C5"),
        PAGE,
    ]
    tags[-1] = replace(PAGE, tag_name="PAGE")
    write, read, page = (
        (write_micro, read_micro, [micro_screen(1, "Main")])
        if suffix == ".mgp"
        else (write_ea9, read_ea9, screens(*tags))
    )
    path, again = tmp_path / f"a{suffix}", tmp_path / f"b{suffix}"
    write(path, page, tags)
    assert drivers(path) == (107, [107, 113])
    old = read(path)
    assert old.tags == {tag.tag_name: tag for tag in tags}
    assert old.losses == ()
    # The next file has the PLC of its one tag, with the number that it has in the project.
    with warnings.catch_warnings():
        warnings.simplefilter("error", LayoutWarning)
        write(again, page[:0] or [replace(page[0], objects=())], [old.tags["OLD_RUN"]])
    container = parse_container(again.read_bytes(), MICRO if suffix == ".mgp" else EA9)
    (_, plc) = read_devices(container)
    assert (plc["DeviceID"], plc["DeviceName"], plc["StationNumber"]) == (
        next(plc.device_id for plc in plan(*tags).plcs if plc.name == "OLD"),
        "OLD",
        3,
    )
    assert drivers(again) == (107, [107])


@windows
def test_a_bit_of_an_unknown_plc_goes_from_the_workspace_to_the_file(tmp_path: Path) -> None:
    folder = workspace(tmp_path / "ws", two_plcs)
    tags = read_tags_csv(folder / "tags.csv")
    used = [tags["Bit 4"]]
    path = tmp_path / "a.eap9"
    write_ea9(path, screens(*used), tags, workspace=folder)
    assert drivers(path) == (5, [5, 113])
    old = read_ea9(path)
    assert {name: str(tag) for name, tag in old.tags.items()}.keys() == tags.keys()
    origin = old.tags["Bit 4"]._origin
    assert origin is not None and origin.cells == Cells("V", "2000", 4)
    koyo = old.tags["Word"].device
    assert koyo == Device(5, "KOYO")
    source = read_source(path)
    assert source.tags.keys() == old.tags.keys()
    assert {name: str(tag) for name, tag in source.tags.items()} == {
        name: str(tag) for name, tag in tags.items()
    }
    assert source.cells["Bit 4"] == Cells("V", "2000", 4)


@windows
def test_only_the_identity_of_an_ethernet_click_changes(tmp_path: Path) -> None:
    path = tmp_path / "a.eap9"
    internal, base = read_devices(project._base())
    tag = PRESS.tag("Run", "C1")
    write_ea9(path, screens(tag), [tag])
    number = numbers(plan(tag))["PRESS"]
    changed = {"DeviceID": number, "DeviceName": "PRESS", "PLCIPAddress": "192.0.2.10"}
    assert read_devices(parse_container(path.read_bytes())) == [internal, base | changed]


@windows
@pytest.mark.parametrize("suffix", [".eap9", ".mgp"])
def test_the_tags_of_two_files_with_one_plc_name_make_no_file(tmp_path: Path, suffix: str) -> None:
    tags = {}
    for name, plc in (("ONE", HERE), ("TWO", THERE)):
        path = tmp_path / f"{name}.mgp"
        write_micro(path, [micro_screen(1, "Main")], [plc.tag(name, "C1")])
        tags |= read_micro(path).tags
    write, page = (
        (write_micro, micro_screen(1, "Main")) if suffix == ".mgp" else (write_ea9, screens()[0])
    )
    with pytest.raises(ValueError, match=r"from two old projects, .*ONE\.mgp and .*TWO\.mgp\."):
        write(tmp_path / f"new{suffix}", [page], tags)
    assert not (tmp_path / f"new{suffix}").exists()


SAMPLE = Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project") / (
    "Managing Logging Devices.eap9"
)


@windows
@pytest.mark.skipif(not SAMPLE.is_file(), reason="needs the samples of the EA9 editor")
def test_a_serial_click_is_the_one_that_the_editor_wrote(tmp_path: Path) -> None:
    path = tmp_path / "a.eap9"
    tag = Device("click serial").tag("Run", "C1")
    write_ea9(path, screens(tag), [tag])
    ours, theirs = (read_devices(parse_container(p.read_bytes())) for p in (path, SAMPLE))
    assert ours == theirs


def test_another_plc_needs_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(project.sys, "platform", "linux")
    with pytest.raises(JetError, match="tags and PLCs only on Windows"):
        write_ea9(tmp_path / "a.eap9", screens(PAGE), [PRESS.tag("Page", "C1")])


@windows
def test_a_plc_that_the_database_changed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make = FilePlan.statements
    other = plan(LINE.tag("A", "C1"))
    monkeypatch.setattr(FilePlan, "statements", lambda _, *more: make(other, *more))
    with pytest.raises(JetError, match="The database holds the devices"):
        write_ea9(tmp_path / "a.eap9", screens(PAGE), [PRESS.tag("Page", "C1")])


def test_the_number_of_a_new_plc_does_not_depend_on_unused_tags() -> None:
    there = known((2, "PRESS", 113))
    bad = Tag("Bad", "Discrete", "V1", Device(5, "KOYO"))
    found = plan_file({"Bad": bad, "B": LINE.tag("B", "C1")}, {"B": 1}, there)
    assert numbers(found) == numbers(plan(LINE.tag("B", "C1")))
    assert _devices.FIRST_NUMBER == 2
