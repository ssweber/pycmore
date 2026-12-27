"""Test how `pycmore add-screens` finds the PLC of a tag, with the same rule for every kind of PLC.

The random test compares `check_tags` with `import_errors`, a small model of the import. Both the model and the
functions that carry out a choice are in tests/test_cli_add_screens.py.
"""

from __future__ import annotations

import random
from dataclasses import replace
from typing import Any

import pytest

from pycmore.ea9._devices import ProjectDevices
from pycmore.live._add_screens import Check, _cells, _find_plc, choice
from pycmore.live._project import DeviceRow, TagRow
from pycmore.tags import (
    ETHERNET_KINDS,
    INTERNAL_DEVICE,
    KINDS,
    Cells,
    Device,
    Origin,
    Tag,
    TagDataType,
    family,
)
from tests.test_cli_add_screens import (
    BITS,
    FOLDER,
    WORDS,
    Code,
    World,
    also_there,
    compare,
    device_row,
    follow,
    import_errors,
    plan_code,
    stored,
    write_file,
)

UNKNOWN = 5  # The driver of a PLC that `Device` cannot make.
PROTOCOLS = [*KINDS.values(), UNKNOWN]
INTERNAL = DeviceRow(1, INTERNAL_DEVICE, 0)


def bit(plc: Device, name: str = "RUN") -> Tag:
    return Tag(name, TagDataType.DISCRETE, "".join(BITS[plc.protocol]), plc)


def project(*plcs: DeviceRow, tags: tuple[Tag, ...] = ()) -> World:
    """Return a project with *plcs* and *tags*, and its workspace."""
    devices = {row.name: row for row in (INTERNAL, *plcs)}
    known = {tag.tag_name: stored(tag) for tag in tags}
    rows = {tag.tag_name: TagRow(10001 + n, 0, tag, False) for n, tag in enumerate(known.values())}
    return World(devices, rows, known, known, devices, known)


def from_old(tag: Tag, *plcs: DeviceRow) -> Tag:
    """Return *tag* as pycmore reads it from an old project with *plcs*."""
    rows = {row.name: row for row in (INTERNAL, *plcs)}
    return replace(tag, _origin=Origin(tag, _cells(tag), ProjectDevices("old.eap9", False, rows)))


def of(row: DeviceRow, name: str = "RUN") -> Code:
    """Return the code for a tag of *row*, a PLC of an old project."""
    return Code(from_old(bit(row.device(), name), row))


def texts(check: Check) -> tuple[str, list[str]]:
    """Return the reason and the choices of the only conflict of *check*."""
    (conflict,) = check.conflicts
    return conflict.reason, [choice(fix, conflict, FOLDER, False) for fix in conflict.fixes]


def place(protocol: int, number: int) -> str | int:
    """Return an address that a PLC with *protocol* can have."""
    ethernet = Device(protocol).kind in ETHERNET_KINDS
    return f"192.0.2.{number}" if ethernet else number


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_the_plc_with_the_same_name_number_and_driver(protocol: int) -> None:
    row = device_row("PACK", 3, protocol, place(protocol, 10))
    world = project(row, device_row("MILL", 4, protocol), tags=(bit(Device(protocol, "PACK")),))
    check = compare(world, of(row))
    assert (check.unchanged, check.conflicts, check.notes) == (1, [], [])


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_another_name_is_the_same_plc_only_if_the_user_can_mean_no_other(protocol: int) -> None:
    oven, dryer = device_row("OVEN", 3, protocol), device_row("DRYER", 3, protocol)
    tags = (bit(Device(protocol, "DRYER")),)
    check = compare(project(dryer, tags=tags), of(oven))
    if protocol == UNKNOWN:
        assert texts(check)[0] == "the project has no PLC OVEN. It has the PLC DRYER"
    else:
        assert check.unchanged == 1
        assert "so the import adds a" in check.notes[0]
    # A second PLC of the family in the project, also one on the other port.
    for other in family(protocol):
        world = project(dryer, device_row("PACK", 4, other), tags=tags)
        reason, choices = texts(compare(world, of(oven)))
        assert "OVEN. It has the " in reason and "DRYER and the " in reason and "PACK" in reason
        assert [text.partition(" ")[0] for text in choices] == ["Add", "Use"]
        assert '"DRYER")) or the ' in choices[1] and '"PACK"))' in choices[1]
    # A second PLC in the file.
    more = device_row("MILL", 66, 113)
    code = Code(
        from_old(bit(oven.device()), oven, more),
        other=from_old(bit(more.device(), "X"), oven, more),
    )
    reasons = {c.name: c.reason for c in compare(project(dryer, tags=tags), code).conflicts}
    assert "OVEN. It has the " in reasons["RUN"]
    # A PLC of another kind has the name.
    named = device_row("OVEN", 4, 113 if family(protocol) != family(113) else 212)
    reason, choices = texts(compare(project(dryer, named, tags=tags), of(oven)))
    assert reason == "OVEN is another kind of PLC in the project"
    assert "under" not in choices[0] and "a name that the project does not have" in choices[1]


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_an_address_of_another_plc_names_both(protocol: int) -> None:
    first, second = place(protocol, 10), place(protocol, 20)
    pack, mill = device_row("PACK", 3, protocol, first), device_row("MILL", 4, protocol, second)
    code = of(device_row("PACK", 3, protocol, second))
    ethernet = isinstance(first, str)
    for own in (pack, device_row("PACK", 3, protocol) if ethernet else pack):
        world = project(own, mill, tags=(bit(Device(protocol, "PACK")),))
        reason, choices = texts(compare(world, code))
        assert f"PACK has the {'IP address' if ethernet else 'station'} {second}" in reason
        there = second if ethernet else f"station {second} of the serial port 1"
        assert reason.endswith(" MILL") and f"The address in your file, {there}, is" in reason
        use, other = choices
        assert '"MILL"))' in use or "'MILL'))" in use
        # The code can say the address of PACK only for a PLC that `Device` can make.
        assert ("PACK" in use) == (protocol == UNKNOWN)
        if protocol == UNKNOWN:
            assert other.startswith(
                "Add your PLC in C-more, on the serial port. Give the PLC a name"
            )
        else:
            right = repr(own.device())
            assert other.startswith(
                f"Correct the address in your code: make the tag with {right}. "
            )
    # No PLC of the project has the address.
    reason, choices = texts(compare(project(pack), code))
    assert "The address in your file" not in reason
    assert choices[-1].startswith("Correct the address in C-more: give the ")
    # `move` is there only for another PLC, unless the code cannot say an address.
    assert any(text.startswith("Use a ") for text in choices) == (protocol == UNKNOWN)


def refused(world: World, code: Code) -> tuple[str, list[str]]:
    """Return the reason and the choices of the only conflict, and check that no import is right."""
    assert import_errors(world, code)
    return texts(compare(world, code))


@pytest.mark.parametrize("protocol", [113, 212])
@pytest.mark.parametrize("now", ["192.0.2.10", ""])
@pytest.mark.parametrize("before", ["", "192.0.2.10", "192.0.2.30"])
def test_a_typed_address_counts_also_with_a_workspace(protocol: int, now: str, before: str) -> None:
    """The code says .20, and that is MILL. The workspace has PACK with another address or with none."""
    typed = bit(Device(protocol, "PACK", ip="192.0.2.20"))
    world = project(
        device_row("PACK", 3, protocol, now),
        device_row("MILL", 4, protocol, "192.0.2.20"),
        tags=(typed,),
    )
    old = world.devices | {"PACK": device_row("PACK", 3, protocol, before)}
    for start in (replace(world, workspace=old), world):
        reason, (use, correct) = refused(start, Code(typed, workspace=True))
        assert "The address in your file, 192.0.2.20, is that of the " in reason
        assert "MILL" in use and "PACK" not in use
        assert f"make the tag with {world.devices['PACK'].device()}. " in correct
        # The tags of an old project say its address too.
        code = replace(of(device_row("PACK", 7, protocol, "192.0.2.20")), workspace=True)
        assert refused(start, code)[0] == reason


def test_the_serial_port_of_the_panel_counts() -> None:
    """An old project has PACK on port 2, where MILL is. The project has PACK on port 1, with the same station."""
    pack, mill = device_row("PACK", 3, 107, 3, 1), device_row("MILL", 4, 107, 3, 2)
    code = of(device_row("PACK", 3, 107, 3, 2))
    tags = (bit(Device(107, "PACK")),)
    for start in (code, replace(code, workspace=True)):
        reason, choices = refused(project(pack, mill, tags=tags), start)
        assert reason == (
            "the CLICK PACK has the serial port 2 in the file, and the CLICK PACK of the project has 1. An import "
            "keeps the serial port of the project, so your screens would run that machine. The address in your file, "
            "station 3 of the serial port 2, is that of the CLICK MILL"
        )
        assert len(choices) == 2
        reason, choices = refused(project(pack, tags=tags), start)
        assert choices[-1].startswith(
            "Correct the address in C-more: give the CLICK PACK the serial port 2. "
        )
    # Both parts differ.
    reason, choices = refused(project(pack, tags=tags), of(device_row("PACK", 3, 107, 4, 2)))
    assert "PACK has the serial port 2 and station 4 in the file" in reason
    assert "of the project has serial port 1 and station 3. An import keeps the" in reason
    assert "the serial port 2 and station 4. " in choices[-1]


@pytest.mark.parametrize("part", ["serial port", "station"])
def test_what_a_file_has_also_if_nobody_typed_it(part: str) -> None:
    """The port 1 and the station 1 can be nobody's choice. That is a note, unless another PLC is there."""
    at = {"serial port": (1, 2), "station": (5, 1)}[part]
    pack, mill = device_row("PACK", 3, 107, *at), device_row("MILL", 4, 107)
    code, tags = of(device_row("PACK", 3, 107)), (bit(Device(107, "PACK")),)
    check = compare(project(pack, tags=tags), code)
    has = 2 if part == "serial port" else 5
    assert (check.unchanged, check.notes) == (
        1,
        [
            f"PACK has the {part} {has} in the project, and C-more keeps it. The file has {part} 1. It has that also if "
            f"you typed no {part}."
        ],
    )
    reason, (use, correct) = refused(project(pack, mill, tags=tags), code)
    assert reason.endswith("station 1 of the serial port 1, is that of the CLICK MILL")
    assert "MILL" in use and f"make the tag with {pack.device()}. " in correct


def test_the_port_of_a_plc_on_ethernet_counts() -> None:
    def pack(name: str, number: int, port: str) -> DeviceRow:
        row = device_row(name, number, 212, "192.0.2.10")
        return replace(row, settings={**row.settings, "PLCPort": port})

    tags = (bit(Device(212, "PACK")),)
    reason, _ = texts(
        compare(project(pack("PACK", 3, "502"), tags=tags), of(pack("PACK", 3, "503")))
    )
    assert "PACK has the PLC port 503 in the file" in reason
    world = project(pack("PACK", 3, "503"), tags=tags)
    (note,) = compare(world, of(pack("PACK", 3, "502"))).notes
    assert note.startswith("PACK has the PLC port 503 in the project, and C-more keeps it.")
    world = project(pack("PACK", 3, "503"), pack("MILL", 4, "502"), tags=tags)
    assert texts(compare(world, of(pack("PACK", 3, "502"))))[0].endswith(" MILL")
    # The user typed no port, so MILL is at this address too.
    world = project(device_row("PACK", 3, 212), pack("MILL", 4, "503"), tags=tags)
    assert texts(compare(world, of(pack("PACK", 3, "502"))))[0].endswith(" MILL")


def test_a_note_names_a_plc_with_the_ip_address_and_another_port() -> None:
    """The file has the PLC port of the workspace. So the address in the code can be that of MILL."""
    typed = bit(Device("productivity", "PACK", ip="192.0.2.20"))
    pack, mill = device_row("PACK", 3, 212), device_row("MILL", 4, 212, "192.0.2.20")
    pack = replace(pack, settings={**pack.settings, "PLCPort": "503"})
    mill = replace(mill, settings={**mill.settings, "PLCPort": "502"})
    check = compare(project(pack, mill, tags=(typed,)), Code(typed, workspace=True))
    assert not check.conflicts
    (note,) = [note for note in check.notes if "no IP address" in note]
    assert "MILL has this IP address in the project, with another PLC port." in note


def test_the_default_ports_of_two_drivers_do_not_tell_plcs_apart() -> None:
    """A new Do-more has another PLC port and station than a new Productivity. Nobody typed them."""

    def plc(name: str, number: int, protocol: int, ip: str, port: str) -> DeviceRow:
        row = device_row(name, number, protocol, ip)
        return replace(row, settings={**row.settings, "PLCPort": port})

    pack = plc("PACK", 3, 212, "192.0.2.10", "502")
    mill = plc("MILL", 4, 212, "192.0.2.20", "502")
    line = plc("LINE", 5, 2510, "192.0.2.20", "28784")
    file = of(plc("PACK", 3, 212, "192.0.2.20", "502"))
    tags = (bit(Device(212, "PACK")),)
    reason, _ = refused(project(pack, mill, line, tags=tags), file)
    assert reason.endswith("is that of the Productivity MILL and the Do-more LINE")
    # Someone typed the port of LINE.
    line = plc("LINE", 5, 2510, "192.0.2.20", "28785")
    reason, _ = refused(project(pack, mill, line, tags=tags), file)
    assert reason.endswith("is that of the Productivity MILL")


def test_zeros_in_an_ip_address_do_not_count() -> None:
    zeros = "192.000.002.020"
    code, tags = of(device_row("PACK", 3, 113, "192.0.2.20")), (bit(Device(113, "PACK")),)
    check = compare(project(device_row("PACK", 3, 113, zeros), tags=tags), code)
    assert (check.unchanged, check.notes) == (1, [])
    world = project(device_row("PACK", 3, 113), device_row("MILL", 4, 113, zeros), tags=tags)
    assert texts(compare(world, code))[0].endswith("192.0.2.20, is that of the CLICK MILL")
    assert device_row("PACK", 3, 113, zeros).device() == Device("click", "PACK", ip="192.0.2.20")


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_a_plc_name_in_another_case_is_refused(protocol: int) -> None:
    """Nobody has tested such an import."""
    world = project(device_row("PACK", 3, protocol), tags=(bit(Device(protocol, "PACK")),))
    reason, (choice,) = refused(world, of(device_row("pack", 3, protocol)))
    assert reason.endswith(" as pack, and the project has it as PACK")
    assert choice.startswith("Write the name as the project has it: in your code, put the tag on ")


def test_the_choices_do_not_ask_for_a_tag_that_is_there() -> None:
    """`push` cannot add a tag on a bit of a CLICK word. So the user adds it first, unless the project has the name."""
    pack, mill, old = (
        device_row(name, n, 113, f"192.0.2.{at}")
        for name, n, at in (("PACK", 1, 10), ("MILL", 2, 20), ("PACK", 1, 20))
    )
    tag = bit(old.device(), "RUN")
    tag = replace(tag, address="DS9/03")
    rows = {row.name: row for row in (INTERNAL, old)}
    origin = Origin(tag, Cells("DS", "9", 3), ProjectDevices("old.eap9", False, rows))
    code = Code(replace(tag, _origin=origin))
    first = "If the project does not have this tag on that PLC, first add it there"
    assert first in texts(compare(project(pack, mill), code))[1][0]
    assert first not in texts(compare(project(pack, mill, tags=(tag,)), code))[1][0]


@pytest.mark.parametrize("protocol", [p for p in KINDS.values() if len(family(p)) > 1])
def test_the_other_port_is_another_kind_of_device(protocol: int) -> None:
    (other,) = {*family(protocol)} - {protocol}
    world = project(device_row("PACK", 3, other), device_row("DEV001", 2, 113))
    reason, choices = texts(compare(world, of(device_row("PACK", 3, protocol))))
    assert " PACK is on " in reason and reason.endswith(" in the project")
    assert f"(device={Device(other, 'PACK')})" in choices[0]
    assert choices[1].startswith("Add your ")


def test_a_driver_that_can_have_both_ports() -> None:
    """The name, the number and the driver are the same, but one is on Ethernet."""
    serial = device_row("KOYO", 3, UNKNOWN)
    ethernet = replace(serial, settings={"Port": 5, "PLCIPAddress": "192.0.2.10"})
    found = _find_plc(ethernet, True, project(serial).project)
    assert (
        found.reason
        == "the PLC KOYO is on Ethernet in the file and on the serial port in the project"
    )


def test_a_file_that_pycmore_cannot_complete_but_an_import_can() -> None:
    """`push` adds no tag of an unknown PLC. The import adds it, if the PLC has the name that is in the file."""
    row = device_row("KOYO", 3, UNKNOWN)
    check = compare(project(row), of(row))
    assert check.can_import and check.conflicts[0].code == "missing"
    # With another tag that goes wrong, an import is no way out.
    other = replace(from_old(bit(row.device(), "X"), row), retentive=True)
    code = replace(of(row), other=replace(other, retentive=False))
    assert not compare(project(row, tags=(other,)), code).can_import


# The random projects and files.

PLACES = {True: ["", "192.0.2.10", "192.0.2.20"], False: [1, 1, 3, 4]}


def some_plcs(pick: random.Random) -> list[DeviceRow]:
    count = pick.choice([1, 1, 2, 3])
    names = pick.sample(["DEV001", "PACK", "MILL", "pack"], count)
    if {"PACK", "pack"} <= {*names}:
        names = ["PACK", "MILL", "DEV001"][:count]
    rows = []
    for name, number in zip(names, pick.sample([2, 3, 4, 66], count), strict=True):
        protocol = pick.choice(pick.choice([[113, 113, 107], [212, 212, 201], [2510], [UNKNOWN]]))
        rows.append(somewhere(pick, device_row(name, number, protocol)))
    return rows


def somewhere(pick: random.Random, row: DeviceRow) -> DeviceRow:
    """Return *row* at a random address."""
    ethernet = Device(row.protocol).kind in ETHERNET_KINDS
    where, port = pick.choice(PLACES[ethernet]), pick.choice([1, 1, 2])
    return device_row(row.name, row.device_id, row.protocol, where, port)


def typed(pick: random.Random, tag: Tag) -> Tag:
    """Return *tag* with a `Device` that the user typed, often with an address."""
    if tag.device is None or tag.device.kind not in KINDS:
        return tag
    ethernet = tag.device.kind in ETHERNET_KINDS
    given: dict[str, Any] = {"ip" if ethernet else "station": pick.choice(PLACES[ethernet]) or None}
    return replace(tag, device=Device(tag.device.kind, tag.device.name, **given))


def some_tag(pick: random.Random, name: str, plcs: list[DeviceRow]) -> Tag:
    if pick.random() < 0.1:
        return Tag(name, TagDataType.DISCRETE)
    row = pick.choice(plcs)
    tag = bit(row.device(), name)
    change = pick.random()
    if change < 0.1:
        word = TagDataType.SIGNED_INT_16
        tag = replace(tag, data_type=word, address="".join(WORDS[row.protocol]))
    elif change < 0.2:
        tag = replace(tag, address=tag.address[:-1] + "1")
    elif change < 0.25:
        tag = replace(tag, array_end=3)
    return tag


def some_file(pick: random.Random, plcs: list[DeviceRow]) -> list[DeviceRow]:
    """Return the PLCs of a file. Often they are those of the project, with one difference at most."""
    if pick.random() < 0.4:
        return some_plcs(pick)
    rows = pick.sample(plcs, pick.randint(1, len(plcs)))
    at, row = 0, rows[0]
    name, number = row.name, row.device_id
    free = {"DEV001", "PACK", "MILL"} - {each.name.upper() for each in rows}
    change = pick.random()
    if change < 0.3 and free:
        name = pick.choice(sorted(free))
    elif change < 0.5:
        number = pick.choice(sorted({2, 3, 4, 66} - {each.device_id for each in rows}))
    elif change < 0.8:
        row = somewhere(pick, row)
    rows[at] = replace(row, name=name, device_id=number)
    return rows


def test_an_accepted_file_and_each_choice_end_on_the_right_plc() -> None:
    """The model says so for each random project. A choice can also end with another refusal.

    The user can start with a file for the workspace, also of an older pull, and type an address."""
    pick = random.Random(20261226)
    counted = ("accepted", "refused", "import", "choice accepted", "choice refused")
    seen = dict.fromkeys((*counted, "not written", "with workspace"), 0)

    def accepted(world: World, code: Code, story: object) -> bool:
        """Return whether `add-screens` accepts the file of *code*. Then push, and ask the model."""
        check = compare(world, code)
        if check.can_import:
            seen["import"] += 1
            assert not import_errors(world, code, check.notes), story
        if check.conflicts:
            return False
        for tag in check.add:
            world = world.with_edit(tag)
        pushed = world.push()
        assert pushed is not None, story
        errors = import_errors(pushed, code, check.notes)
        assert not errors, (story, errors)
        return True

    for _ in range(2500):
        plcs = some_plcs(pick)
        in_file = some_file(pick, plcs)
        names = pick.sample(["A", "B", "D"], pick.choice([0, 1, 2]))
        world = project(*plcs, tags=tuple(some_tag(pick, name, plcs) for name in names))
        # Tags of the project, each on the PLC of the file with the same number and driver.
        in_both = [
            replace(tag, device=row.device())
            for tag in world.tags.values()
            for row in in_file
            if tag.device
            and world.devices[tag.device.name].device_id == row.device_id
            and tag.device.protocol == row.protocol
        ]
        mine = [some_tag(pick, name, in_file) for name in pick.sample(["A", "B", "D"], 2)]
        if in_both and pick.random() < 0.7:
            some = pick.sample(in_both, min(2, len(in_both)))
            mine[: len(some)] = some
        first, second = (from_old(tag, *in_file) for tag in mine)
        other = second if pick.random() < 0.6 and second.tag_name != first.tag_name else None
        if pick.random() < 0.4:
            first = typed(pick, first)
        if pick.random() < 0.3:
            old = {row.name: somewhere(pick, row) for row in plcs if pick.random() < 0.7}
            world = replace(world, workspace=world.workspace | old)
        code = Code(first, workspace=pick.random() < 0.5, other=other)
        rows = [
            [row.settings for row in each] for each in (plcs, world.workspace.values(), in_file)
        ]
        story = (world, code, rows)
        if plan_code(world, code).problems:
            seen["not written"] += 1
            continue
        seen["with workspace"] += code.workspace
        if accepted(world, code, story):
            seen["accepted"] += 1
            continue
        seen["refused"] += 1
        for conflict in compare(world, code).conflicts:
            assert conflict.fixes, story
            texts = [choice(fix, conflict, FOLDER, False) for fix in conflict.fixes]
            if conflict.address:
                # The user can choose each machine that the file can mean.
                assert conflict.plc and conflict.own, story
                rows_now = [row for row in world.devices.values() if row.protocol]
                for other_plc in also_there(conflict.plc, conflict.own, rows_now):
                    assert f"{other_plc.name}" in conflict.reason, story
                    if other_plc.protocol in family(conflict.plc.protocol):
                        device = Device(other_plc.protocol, other_plc.name)
                        assert any(f"(device={device})" in text for text in texts), story
                assert any(conflict.own.name in text for text in texts), story
            its = code
            if code.other and conflict.name == code.other.tag_name:
                its = Code(code.other, other=code.tag)
            for fix, text in zip(conflict.fixes, texts, strict=True):
                for end, after in follow(fix, text, world, its):
                    # The user changes the PLC of both tags, because both have this conflict.
                    if (
                        conflict.code == "device"
                        and its.other
                        and its.other.device == its.tag.device
                    ):
                        moved = replace(its.other, device=after.tag.device)
                        after = replace(after, other=moved)
                    right = write_file(end, after) and accepted(end, after, (story, text))
                    seen["choice accepted" if right else "choice refused"] += 1
    assert min(seen.values()) > 50, seen
