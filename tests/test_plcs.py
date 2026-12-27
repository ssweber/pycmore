"""Tests of the addresses of a DirectLOGIC, a Do-more, a Modbus device, a MicroLogix and an S7."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from itertools import product
from pathlib import Path
from typing import Any

import pytest

from pycmore._addresses import address_cells, address_text, check_address, spelled
from pycmore._plcs import PLCS, parse
from pycmore.live._editors import CM5, EA9, MICRO, Editor
from pycmore.live._jet import JetDatabase
from pycmore.live._project import PlanError, Project, compare, plan, read_project
from pycmore.tags import Cells, Device, Tag, TagDataType, read_tags_csv
from tests import plc_spellings
from tests.live_fakes import FakeDatabase, _tag, project_tables
from tests.plc_addresses import (
    ADDRESSES,
    BIT,
    DO_MORE,
    ECOM,
    MICROLOGIX,
    MODBUS,
    S7,
    S16,
    Row,
    tags_of,
)
from tests.plc_spellings import addresses, changes

T = TagDataType
ROWS = [(protocol, row) for protocol, rows in ADDRESSES.items() for row in rows]


def tag(protocol: int, address: str, data_type: TagDataType = BIT, count: int = 1) -> Tag:
    return Tag("Part", data_type, address, Device(protocol), data_count=count)


def project(*tags: tuple[int, Any], editor: Editor = CM5) -> Project:
    """Return a project with the PLC `DEV001` of the first protocol and a tag with each of the cells."""
    tables = project_tables()
    tables["Device"][1]["Protocol"] = tags[0][0]
    tables["Alarm"], tables["AlarmEventTag"], tables["AlarmActionAlarm"] = [], [], []
    tables["Tag"] = [
        _tag(n, 2, f"Tag {n}", 0, cells.memory, cells.address, Bit=cells.bit, Flag=cells.flag)
        for n, (_, cells) in enumerate(tags, 10001)
    ]
    return read_project(database(tables), editor)


def database(tables: dict[str, list[dict[str, Any]]]) -> JetDatabase:
    db: Any = FakeDatabase(tables)
    return db


def test_the_table_has_every_plc() -> None:
    assert ADDRESSES.keys() == PLCS.keys()


@pytest.mark.parametrize(("protocol", "row"), ROWS, ids=lambda v: getattr(v, "text", str(v)))
def test_an_address_becomes_cells_and_the_cells_become_the_address(protocol: int, row: Row) -> None:
    made = tag(protocol, row.text, row.data_type)
    assert check_address(made) is None
    assert address_cells(made) == row.cells
    assert address_text(protocol, row.cells) == row.text
    assert spelled(made) == row.text


@pytest.mark.parametrize(
    ("protocol", "typed", "text"),
    [
        (ECOM, "V2010/3", "V2010/03(03)"),
        (ECOM, "V2010/07", "V2010/07(07)"),
        (DO_MORE, "V10/3", "V10/03"),
        (MODBUS, "40001/3", "40001/03"),
        (MICROLOGIX, "O:0.0/1", "O:0.0/01"),
        (MICROLOGIX, "T4:0.ACC/3", "T4:0.ACC/03"),
        (S7, "DB.DBX1.0/3", "DB.DBX1.0/03"),
    ],
)
def test_another_spelling_is_the_same_address(protocol: int, typed: str, text: str) -> None:
    assert spelled(tag(protocol, typed)) == text
    assert check_address(tag(protocol, typed)) is None


@pytest.mark.parametrize(
    ("protocol", "address", "data_type", "why"),
    [
        (ECOM, "X8", BIT, "X8 has the digit 8 or 9, and the addresses of X are octal"),
        (ECOM, "V41240", S16, "The number must be 0 to 41117, 41140 to 41157 or 41200 to 41237"),
        (
            ECOM,
            "V2010/10",
            BIT,
            "Write V2010/10(12) or V2010/08(10), with the octal number in brackets",
        ),
        (ECOM, "V2010/9", BIT, "Write V2010/09(11), with the octal number in brackets"),
        (ECOM, "V2010/3(3)", BIT, "C-more writes V2010/3(3) in another way. Write V2010/03(03)"),
        (ECOM, "v2010/3", BIT, "Write V2010/03(03)"),
        (ECOM, "V" + "0" * 5 + "1", S16, "V000001 has too many zeros. 000001 must have at most 5"),
        (ECOM, "V" + "0" * 5000, S16, "the address has 5001 characters, and the longest address"),
        (113, "DS" + "9" * 5000, S16, "the address has 5002 characters, and the longest address"),
        (212, "S16" + "9" * 5000, S16, "the address has 5003 characters, and the longest address"),
        (
            113,
            "DS9/3",
            BIT,
            "DS9/3 is a bit or a part of an address. pycmore cannot write a tag there",
        ),
        (ECOM, "V2010/03(05)", BIT, "V2010/03(05) has two different bits"),
        (ECOM, "V2010/16(20)", BIT, "V2010 has the bits 0 to 15, not 16"),
        (ECOM, "C5/1", BIT, "C-more offers no bit of C5"),
        (ECOM, "V2010", BIT, "V2010 is not a bit. Write its bit too, as in V2010/03(03)"),
        (ECOM, "X1", S16, "X1 is Discrete, not Signed_int_16"),
        (DO_MORE, "V10.3", BIT, "'V10.3' is not an address of a Do-more that pycmore can read"),
        (DO_MORE, "T.Done0", BIT, "'T.Done0' is not an address of a Do-more"),
        (DO_MORE, "t0.done", BIT, "Write T0.Done"),
        (DO_MORE, "v10", S16, "C-more writes v10 in another way. Write V10"),
        (DO_MORE, "V11:3", BIT, "C-more writes V11:3 in another way. Write V11/03"),
        (DO_MORE, "DLV2000:3", BIT, "Write DLV2000/03(03)"),
        (DO_MORE, "DLV2000:10", BIT, "Write DLV2000/10(12)"),
        (DO_MORE, "V11:16", BIT, "V11 has the bits 0 to 15, not 16"),
        (DO_MORE, "T0.Acc/3", BIT, "C-more offers no bit of T0.Acc"),
        (DO_MORE, "V10/03(03)", BIT, "C-more writes no brackets for a bit of V10. Write V10/03"),
        (DO_MORE, "MC0", BIT, "MC0 is out of range. The number must be 1 to 65535"),
        (DO_MORE, "V10", T.FLOATING_PT_32, "V10 is Unsigned_int_16 or Signed_int_16 or BCD_int_16"),
        (MODBUS, "465537/03", BIT, "465537/03 is out of range. The number must be 1 to 65536"),
        (MODBUS, "12", BIT, "12 has 2 digits, and pycmore writes a Modbus address with 5 or 6"),
        (MODBUS, "1234", BIT, "A spreadsheet removes the zeros at the start of an address"),
        (MODBUS, "4001/3", BIT, "4001 has 4 digits"),
        (MODBUS, "4000010/3", BIT, "4000010 has 7 digits"),
        (MODBUS, "'40001/03", BIT, "Write 40001/03"),
        (MODBUS, "50001", S16, "'50001' is not an address of a Modbus device"),
        (MICROLOGIX, "T4:0/DN", BIT, "'T4:0/DN' is not an address of a MicroLogix"),
        (MICROLOGIX, "T4:0.2", BIT, "'T4:0.2' is not an address of a MicroLogix"),
        (212, "FOO-1.2-3", BIT, "'FOO-1.2-3' is not an address of a Productivity. Write its type"),
        (MICROLOGIX, "S2:1/3", BIT, "Write S:1/03"),
        (MICROLOGIX, "S0:1/3", BIT, "Write S:1/03"),
        (MICROLOGIX, "I:0/3", BIT, "Write I1:0/03"),
        (MICROLOGIX, "N07:0", S16, "Write N7:0"),
        (MICROLOGIX, "I2:0/3", BIT, "C-more has one file for I and writes it as I1"),
        (MICROLOGIX, "N7:0.DN", BIT, "C-more offers no part of N7:0, such as DN"),
        (MICROLOGIX, "I1:0.0.ACC", S16, "Only T, C, R have parts"),
        # The export of C-more has this text for T4:0.ACC/03. Its import would read the bit 3 of T4:0.
        (MICROLOGIX, "T4:0/03.ACC", BIT, "'T4:0/03.ACC' is not an address of a MicroLogix"),
        (MICROLOGIX, "T4:0/03", BIT, "The parts are EN, TT, DN, ACC, PRE"),
        (
            MICROLOGIX,
            "T4:0",
            S16,
            "C-more needs a part of T4:0. Write a part of it, such as T4:0.DN",
        ),
        (MICROLOGIX, "T4:0.DN/1", BIT, "C-more offers no bit of T4:0.DN"),
        (
            MICROLOGIX,
            "T4:0.CU",
            BIT,
            "C-more offers no part CU of T4:0. The parts are EN, TT, DN, ACC",
        ),
        (
            MICROLOGIX,
            "N8:0",
            S16,
            "N8 is not a file that C-more has for N. Its number must be 7 or 9",
        ),
        (MICROLOGIX, "I1:31.0/1", BIT, "I1:31.0 has the slot 31. It must be 0 to 30"),
        (S7, "DB1.DBW2", S16, "'DB1.DBW2' is not an address of a Siemens S7"),
        (S7, "DB10.DBW", S16, "'DB10.DBW' is not an address of a Siemens S7"),
        (S7, "DB.DBX0.0/1", BIT, "has the data block 0. It must be 1 to 65535"),
        (S7, "M10/8", BIT, "M10 has the bits 0 to 7, not 8"),
        (S7, "M10", BIT, "M10 is not a bit. Write its bit too, as in M10/03"),
    ],
)
def test_push_refuses_an_address_that_no_program_showed(
    protocol: int, address: str, data_type: TagDataType, why: str
) -> None:
    held = project((protocol, Cells("", "")))
    with pytest.raises(PlanError) as error:
        plan(held, [tag(protocol, address, data_type)])
    (problem,) = error.value.problems
    assert problem.startswith("Tag 'Part': ") and why in problem


@pytest.mark.parametrize("editor", [CM5, EA9, MICRO], ids=lambda e: e.key)
@pytest.mark.parametrize("protocol", ADDRESSES)
def test_push_adds_a_tag_for_each_form(protocol: int, editor: Editor) -> None:
    held = project((protocol, Cells("", "")), editor=editor)
    tags = tags_of(protocol, "DEV001", "NEW")
    result = plan(held, tags)
    found = [
        Cells(*(row.values[c].value for c in ("MemoryType", "Address", "Bit", "Flag")))
        for row in result.rows
    ]
    assert found == [row.cells for row in ADDRESSES[protocol]]


def test_push_changes_the_bit_and_keeps_the_cells_of_the_project() -> None:
    held = project((DO_MORE, Cells("V", "10", 3)), (DO_MORE, Cells("T.Done", "0")))
    bit, done = held.tags.values()
    assert (bit.address, done.address) == ("V10/03", "T0.Done")
    (row,) = plan(held, [replace(bit, address="V10/4"), done]).rows
    assert (row.values["Address"].value, row.values["Bit"].value) == ("10", 4)
    # Another spelling of the same address is no change.
    assert compare(held, [replace(bit, address="V10/3"), done]).changes == []

    # The import of C-more accepts the bit 16, and its dialog does not offer it. So a project can have it.
    held = project((DO_MORE, Cells("V", "10", 16)))
    (odd,) = held.tags.values()
    with pytest.raises(PlanError, match="V10 has the bits 0 to 15, not 16"):
        plan(held, [replace(odd, retentive=True)])


def test_push_refuses_an_st_string_of_more_than_82_characters() -> None:
    held = project((MICROLOGIX, Cells("", "")))
    text = tag(MICROLOGIX, "ST9:0", T.ASCII_STRING)
    assert plan(held, [replace(text, data_count=82)]).rows
    with pytest.raises(PlanError, match="ST9:0 holds up to 82 characters. The data_count is 84"):
        plan(held, [replace(text, data_count=84)])


def test_push_keeps_an_address_with_other_digits() -> None:
    held = project((MICROLOGIX, Cells("N", "7:001", 1)), (MICROLOGIX, Cells("O", "0:0", 1)))
    word, output = held.tags.values()
    (row,) = plan(held, [replace(word, retentive=True), output]).rows
    assert row.values["Address"].value == "7:001"
    # The import reads O0: as O:, but a tag of the project keeps its cells.
    assert output.address == "O0:0/01"
    (row,) = plan(held, [word, replace(output, retentive=True)]).rows
    assert row.values["Address"].value == "0:0"
    assert address_cells(tag(MICROLOGIX, "O0:0.0/1")) == Cells("O", ":0.0", 1)


def test_push_keeps_a_modbus_address_with_another_number_of_digits() -> None:
    """C-more 9.03 imported 0001 and 4000003, and stored them with these digits."""
    held = project(
        (MODBUS, Cells("0", "001")), (MODBUS, Cells("4", "000003")), (MODBUS, Cells("3", "001", 3))
    )
    coil, _, bit = held.tags.values()
    assert [each.address for each in held.tags.values()] == ["0001", "4000003", "3001/03"]
    assert plan(held, list(held.tags.values())).rows == []
    assert plan(held, [replace(bit, address="3001/3")]).rows == []
    (row,) = plan(held, [replace(coil, retentive=True)]).rows
    assert (row.values["MemoryType"].value, row.values["Address"].value) == ("0", "001")
    # A tag with another name can have the address too.
    (row,) = plan(held, [replace(coil, tag_name="Renamed")]).rows
    assert (row.values["MemoryType"].value, row.values["Address"].value) == ("0", "001")
    with pytest.raises(PlanError, match="00001 is Discrete, not Signed_int_16"):
        plan(held, [replace(coil, data_type=S16)])
    # The project has the number, so the message can name the usual form.
    with pytest.raises(PlanError, match="3001 has 4 digits, .* Write 30001"):
        plan(held, [replace(bit, address="3001", data_type=S16)])
    for other in ("0002", "001", "4000004"):
        with pytest.raises(PlanError, match="pycmore writes a Modbus address with 5 or 6"):
            plan(held, [replace(coil, address=other)])


# What the dialog "Tag Name - Add" of C-more 9.03 offers for a bit and for a number.
DIALOG_PARTS = {
    "T": ("EN TT DN", "ACC PRE"),
    "C": ("DN CU CD OV UN", "ACC PRE"),
    "R": ("EN DN EU EM ER UL IN FD", "LEN POS"),
}
ALL_PARTS = "EN TT DN CU CD OV UN EU EM ER UL IN FD ACC PRE LEN POS".split()


@pytest.mark.parametrize("start", "T4 C5 R6 B3 N7 S I1 O F8 L9 ST9".split())
def test_push_accepts_only_the_parts_that_the_dialog_offers(start: str) -> None:
    bits, words = DIALOG_PARTS.get(start[:-1], ("", ""))
    for part in ALL_PARTS:
        text = f"{start}:0.{part}"
        types = {each for each in T if check_address(tag(MICROLOGIX, text, each)) is None}
        if part in bits.split():
            assert types == {BIT}, text
        elif part in words.split():
            assert types == set(T) - {BIT, T.FLOATING_PT_32}, text
        else:
            assert types == set(), text
        # The dialog offers no bit of a word either. An import showed it, and the export has it.
        of_word = {each for each in T if check_address(tag(MICROLOGIX, f"{text}/3", each)) is None}
        assert of_word == ({BIT} if part in words.split() else set()), text


def test_no_message_advises_an_address_that_push_refuses() -> None:
    advice = re.compile(
        r"(?:Write|as in|such as) ([A-Z0-9][^ ]*[0-9:][^ ]*?)(?: or ([^ ]+?))?[.,]?(?: |$)"
    )
    checked = set()
    for protocol, texts in addresses().items():
        for text in {each for old in texts for each in changes(protocol, old)} - {""}:
            for data_type in (BIT, S16):
                why = check_address(tag(protocol, text, data_type)) or ""
                checked |= {
                    (protocol, each) for found in advice.findall(why) for each in found if each
                }
    assert len(checked) > 500
    refused = {(p, each) for p, each in checked if plc_spellings.tag_for(p, "Advice", each) is None}
    assert refused == set()


def test_push_accepts_only_a_spelling_that_c_more_read() -> None:
    """tests/test_plcs_live.py wrote the fixture. C-more 9.03 imported each spelling."""
    known = json.loads(plc_spellings.SPELLINGS.read_text("utf-8"))
    for protocol in addresses():
        found = {tag.address: tag for tag in plc_spellings.accepted(protocol)}
        # If a spelling is missing in the fixture, run that test, or refuse the spelling.
        assert found.keys() == known[str(protocol)].keys()
        for text, made in found.items():
            assert address_cells(made) == Cells(*known[str(protocol)][text]), text


def two_modbus(*tags: tuple[str, str, str], editor: Editor = CM5) -> Project:
    """Return a project with the Modbus PLCs `DEV001` and `PLC2`, and a coil for each name, PLC and address."""
    tables = project_tables()
    tables["Device"][1]["Protocol"] = MODBUS
    tables["Device"].append({**tables["Device"][1], "DeviceID": 3, "DeviceName": "PLC2"})
    tables["Alarm"], tables["AlarmEventTag"], tables["AlarmActionAlarm"] = [], [], []
    tables["Tag"] = [
        _tag(n, {"DEV001": 2, "PLC2": 3}[plc], name, 0, address[0], address[1:])
        for n, (name, plc, address) in enumerate(tags, 10001)
    ]
    return read_project(database(tables), editor)


@pytest.mark.parametrize("editor", [CM5, EA9, MICRO], ids=lambda e: e.key)
@pytest.mark.parametrize("longer", ["012345", "01234", "00012", "000012", "0001", "010001"])
def test_push_sees_a_lost_zero_in_each_tag_of_the_project(longer: str, editor: Editor) -> None:
    """`EDITED` is a tag that has the longer address, another address, or that the push adds."""
    lost = longer.lstrip("0")
    refused = accepted = 0
    for own, own_plc, other_plc, short_plc, to in product(
        (longer, lost, "10007", None),
        ("DEV001", "PLC2"),
        ("DEV001", "PLC2", None),
        ("DEV001", "PLC2", None),
        ("DEV001", "PLC2"),
    ):
        there = [("EDITED", own_plc, own)] if own else []
        there += [("LONGER", other_plc, longer)] if other_plc else []
        there += [("SHORT", short_plc, lost)] if short_plc else []
        held = two_modbus(*there, editor=editor)
        edited = Tag("EDITED", BIT, lost, Device(MODBUS, to))
        if held.tags.get("EDITED") == edited:
            continue
        if len(lost) == 1 and lost in (own, short_plc and lost):
            continue  # The first digit is the type, so no project has an address with one digit.
        has_longer = any(address == longer for _, _, address in there)
        has_short = any((plc, address) == (to, lost) for _, plc, address in there)
        # The text can mean both addresses, also if the project has both.
        if has_longer:
            with pytest.raises(PlanError) as error:
                plan(held, [edited])
            (problem,) = error.value.problems
            assert f"Write {longer}" in problem, there
            assert (f"If you want {lost}," in problem) == (len(lost) >= 5)
            refused += 1
        elif len(lost) < 5 and not has_short:
            with pytest.raises(PlanError, match=f"{lost} has {len(lost)} digit"):
                plan(held, [edited])
            refused += 1
        else:
            (row,) = plan(held, [edited]).rows
            stored = (row.values["MemoryType"].value, row.values["Address"].value)
            assert stored == (lost[0], lost[1:])
            accepted += 1
    assert refused > 20
    assert accepted > 5 or lost == "1"


def test_push_accepts_what_a_message_about_the_digits_names() -> None:
    held = two_modbus(("Short", "DEV001", "0001"), ("Long", "DEV001", "012345"))
    short, long = held.tags.values()
    plc2 = Device(MODBUS, "PLC2")
    for wrong, right in ((replace(short, device=plc2), "00001"), (long, "012345")):
        if wrong is long:
            wrong = replace(long, address="12345", device=plc2)
        with pytest.raises(PlanError, match=f"Write {right}"):
            plan(held, [wrong])
        (row,) = plan(held, [replace(wrong, address=right)]).rows
        assert (row.values["DeviceID"].value, row.values["Address"].value) == (3, right[1:])


def test_two_tags_can_change_their_modbus_addresses_with_each_other() -> None:
    held = two_modbus(("A", "DEV001", "012345"), ("B", "DEV001", "012346"))
    a, b = held.tags.values()
    assert len(plan(held, [replace(a, address=b.address), replace(b, address=a.address)]).rows) == 2
    with pytest.raises(PlanError) as error:
        plan(held, [replace(a, address="12346"), replace(b, address="12345")])
    assert [each.split(". If")[0][-12:] for each in error.value.problems] == [
        "Write 012346",
        "Write 012345",
    ]
    # A holding register cannot have lost the zero of a coil.
    register = Tag("Register", S16, "40001", a.device)
    assert plan(two_modbus(("A", "DEV001", "040001")), [register]).rows


def test_c_more_micro_stores_a_modbus_address_with_four_digits() -> None:
    held = project((MODBUS, Cells("", "")), editor=MICRO)
    with pytest.raises(
        PlanError, match="C-more Micro writes 400010/03 as 40010/03. Write 40010/03"
    ):
        plan(held, [replace(tag(MODBUS, "400010/3"), tag_name="PART")])


def test_a_plc_without_rules_keeps_its_text_and_push_refuses_it() -> None:
    held = project((409, Cells("DINT", "Status", 3)))
    (old,) = held.tags.values()
    assert old.address == "DINTStatus/3"
    with pytest.raises(PlanError, match="does not know the addresses of the protocol 409"):
        plan(held, [replace(old, address="DINTStatus/4")])


def test_parse_reads_what_address_text_writes_for_each_bit_of_a_dl_word() -> None:
    for bit in range(16):
        cells = Cells("V", "2010", bit)
        assert parse(ECOM, address_text(ECOM, cells)) == cells


PLC_FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "plcs"


@pytest.mark.parametrize("protocol", ADDRESSES)
def test_the_export_of_c_more_has_the_texts_and_its_project_the_cells(protocol: int) -> None:
    """tests/test_plcs_live.py wrote the fixtures. It pushed the tags, and C-more exported them."""
    exported = read_tags_csv(PLC_FIXTURES / "plcs_tags.CSV")
    stored = json.loads((PLC_FIXTURES / "plcs_cells.json").read_text("utf-8"))
    for number, row in enumerate(ADDRESSES[protocol], 1):
        name = f"NEW_{protocol}_{number:02}"
        assert exported[name].address == (row.export or row.text)
        assert exported[name].data_type == row.data_type
        assert Cells(*stored[name]) == row.cells


def test_a_modbus_address_with_thousands_of_digits_gets_a_short_message() -> None:
    held = two_modbus(("Long", "DEV001", "012345"))
    with pytest.raises(PlanError) as error:
        plan(held, [Tag("New", BIT, "1" * 5000, Device(MODBUS, "DEV001"))])
    assert len(str(error.value)) < 500
