"""Tests of the tags of a Productivity PLC.

`productivity_import.csv` has the 869 tags that a probe imported into C-more 9.03, the EA9 editor 6.80 and C-more
Micro 4.51, and what the programs stored. A row without `memory` is a tag that 9.03 and EA9 refused. The three programs
agreed on every address. Only C-more Micro changes the length of a string, and `kept_by_micro` has that length.

C-more 9.03 wrote the fixture in `fixtures/cmore/v9.03/productivity`. tests/test_productivity_live.py imports files
with such tags into the three programs.
"""

from __future__ import annotations

import csv
import sys
import warnings
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore._addresses import address_cells, check_address
from pycmore._common import first_five
from pycmore._productivity import MEMORY, characters_problem
from pycmore.ea9 import micro, project
from pycmore.ea9._checks import same_address, shares_address
from pycmore.ea9._code import broken
from pycmore.ea9._container import EA9, MICRO, parse_container
from pycmore.ea9._devices import ProjectDevices, plan_file
from pycmore.ea9._source import read_source
from pycmore.ea9._tag_code import tag_code
from pycmore.ea9.project import read_devices
from pycmore.live._project import DeviceRow, tag_problems
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA9_7IN,
    LayoutWarning,
    MicroAlarm,
    button,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    read_ea9,
    read_micro,
    recipe_button,
    row,
    screen,
    text_display,
    when,
    write_ea9,
    write_micro,
)
from pycmore.tags import (
    INTERNAL_DEVICE,
    KINDS,
    Cells,
    Device,
    DeviceKind,
    Origin,
    Tag,
    TagDataType,
    format_tags_csv,
    read_tags_csv,
    write_tags_csv,
)

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")

T = TagDataType
HERE = Path(__file__).parent
FIXTURE = HERE / "fixtures" / "cmore" / "v9.03" / "productivity" / "productivity_tags.CSV"
PACK = Device("productivity", "PACK", ip="192.0.2.11")
PLC = Device("productivity")

# What the dialog "Tag Name - Add" of the three programs offers for each type, and what the help says about writing:
# the data type of the import of the Suite's file, the other sign, the number of bits, and whether a panel can write it.
OFFERED = {
    **dict.fromkeys(("C", "SBRW", "DO"), (T.DISCRETE, None, 0, True)),
    **dict.fromkeys(("SBR", "DI", "MST"), (T.DISCRETE, None, 0, False)),
    **dict.fromkeys(("S16", "SWRW"), (T.SIGNED_INT_16, T.UNSIGNED_INT_16, 16, True)),
    "SWR": (T.SIGNED_INT_16, T.UNSIGNED_INT_16, 16, False),
    "US8": (T.UNSIGNED_INT_16, T.SIGNED_INT_16, 8, True),
    "US16": (T.UNSIGNED_INT_16, T.SIGNED_INT_16, 16, True),
    "BCD16": (T.BCD_INT_16, None, 16, True),
    "S32": (T.SIGNED_INT_32, T.UNSIGNED_INT_32, 32, True),
    "BCD32": (T.BCD_INT_32, None, 32, True),
    "F32": (T.FLOATING_PT_32, None, 0, True),
    "STR": (T.ASCII_STRING, None, 0, True),
    "SSTR": (T.ASCII_STRING, None, 0, False),
    "AIS32": (T.SIGNED_INT_32, T.UNSIGNED_INT_32, 0, False),
    "AOS32": (T.SIGNED_INT_32, T.UNSIGNED_INT_32, 0, True),
    "AIF32": (T.FLOATING_PT_32, None, 0, False),
}
OFFERED |= {
    f"AR{n}{name}": OFFERED[name]
    for name in ("C", "US8", "S16", "US16", "BCD16", "S32", "BCD32", "F32", "STR")
    for n in (1, 2)
}


def _count(name: str) -> dict[str, Any]:
    """Return the length that `Device.tag` needs for a string."""
    return {"data_count": 20} if "STR" in name else {}


# The table


def test_the_table_has_what_the_dialog_offers() -> None:
    assert len(MEMORY) == 38
    found = {
        name: (m.data, *(m.also or (None,)), m.bits, not m.read_only) for name, m in MEMORY.items()
    }
    assert found == OFFERED


def _imported() -> list[tuple[Tag, dict[str, str]]]:
    with (HERE / "productivity_import.csv").open(encoding="ascii", newline="") as file:
        rows = list(csv.DictReader(file))
    return [
        (Tag("T", row["data_type"], row["address"], PLC, int(row["characters"])), row)
        for row in rows
    ]


def _refusal(tag: Tag) -> str | None:
    is_string = tag.data_type == T.ASCII_STRING
    return check_address(tag) or (characters_problem(tag) if is_string else None)


def test_the_table_agrees_with_the_869_imported_tags() -> None:
    imported = _imported()
    assert len(imported) == 869
    stricter = []
    for tag, stored in imported:
        why = _refusal(tag)
        if not stored["memory"]:
            assert why, f"C-more refused {tag}"
        elif why:
            stricter.append((tag, why))
        else:
            bit = int(stored["bit"] or 255)
            assert address_cells(tag) == Cells(stored["memory"], stored["cell"], bit), tag
    # C-more imports a tag with a data type that its own dialog does not offer, and pycmore does not.
    wrong_type = [tag for tag, why in stricter if ", not " in why and " is " in why]
    for tag in wrong_type:
        name = next(n for n in sorted(OFFERED, key=len, reverse=True) if tag.address.startswith(n))
        data, other, bits, _ = OFFERED[name]
        allowed = {T.DISCRETE} if "/" in tag.address and bits else {data, other}
        assert tag.data_type not in allowed, tag
    rest = [(tag.address, why) for tag, why in stricter if tag not in wrong_type]
    # These are the other tags that C-more took and pycmore refuses.
    assert {address for address, _ in rest if "/" not in address} == {
        *("c000007", " C000007", "C000007 ", "C 000007", "s16000007", "di0.1.1.2"),
        *("DI0.1.1.1.1", "DI1.1.1.1.0", "DI1.1.1.1.999", "AIS321.1.1.1.0", "AIS321.1.1.1.999"),
        *(f"{name}1.2.3.4.3" for name in ("AIS32", "AOS32", "AIF32")),
    }
    for address, why in rest:
        word, _, bit = address.partition("/")
        if bit:
            name = next(n for n in sorted(OFFERED, key=len, reverse=True) if word.startswith(n))
            assert int(bit) >= OFFERED[name][2], (address, why)


@pytest.mark.parametrize("name", MEMORY)
def test_the_ends_of_each_range(name: str) -> None:
    if MEMORY[name].module:
        good = {"0.0.0.1": "0.0.0.1", "099.05.015.255": "99.5.15.255"}
        bad = {
            "100.0.0.1": "the group 100. C-more accepts 0 to 99",
            "0.6.0.1": "the base 6. C-more accepts 0 to 5",
            "0.0.16.1": "the slot 16. C-more accepts 0 to 15",
            "0.0.0.0": "the point 0. C-more accepts 1 to 255",
            "0.0.0.256": "the point 256. C-more accepts 1 to 255",
        }
    else:
        index = "(1)" * MEMORY[name].indexes
        last = "(65535)" * MEMORY[name].indexes
        good = {f"1{index}": f"000001{index}", f"999999{last}": f"999999{last}"}
        bad = {f"0{index}": "must be 1 to 999999", f"1000000{index}": "must be 1 to 999999"}
        if index:
            bad |= {f"1{index[3:]}({n})": "must be 1 to 65535" for n in (0, 65536)}
        if bits := MEMORY[name].bits:
            good |= {f"1{index}/0": f"000001{index}/00"}
            good |= {f"1{index}/{bits - 1}": f"000001{index}/{bits - 1:02}"}
            bad |= {f"1{index}/{bits}": f"the bits 0 to {bits - 1}, not {bits}"}
        else:
            bad |= {f"1{index}/0": "bit"}
    for text, cell in good.items():
        more = {} if "/" in text else _count(name)
        for spelled in (f"{name}-{text}", f"{name}{text}", f" {name.lower()}-{text} "):
            assert PACK.tag("A", spelled, **more).address == f"{name}{cell}"
    for text, why in bad.items():
        with pytest.raises(ValueError) as caught:
            PACK.tag("A", f"{name}-{text}", **_count(name))
        assert why in str(caught.value) and str(caught.value).startswith("Tag 'A': ")


# The fixture, and what a user types for it


def _suite(address: str) -> str:
    """Return *address* as the Productivity Suite writes it."""
    name = next(n for n in sorted(MEMORY, key=len, reverse=True) if address.startswith(n))
    return f"{name}-{address.removeprefix(name)}"


def test_the_fields_of_the_fixture() -> None:
    tags = read_tags_csv(FIXTURE)
    assert len(tags) == 79
    assert tags["Internal"] == Tag("Internal", T.FLOATING_PT_32)
    assert tags["STR tag"] == Tag("STR tag", T.ASCII_STRING, "STR013013", PLC, data_count=17)
    assert tags['Bit "Q", kept'].retentive
    cells = tags["Array cells"]
    assert (cells.address, cells.array_start, cells.array_end) == ("AR1S16000007(3)", 5, 9)
    assert {tag.device for tag in tags.values() if tag.address} == {PLC}
    assert PLC.protocol == 212
    for name, (data, other, bits, _) in OFFERED.items():
        assert tags[f"{name} tag"].data_type == data
        assert (f"{name} other sign" in tags) == (other is not None)
        assert (f"{name} bit" in tags) == bool(bits)


def test_a_productivity_project_keeps_its_bytes(tmp_path: Path) -> None:
    tags = read_tags_csv(FIXTURE)
    assert write_tags_csv(tmp_path / "tags.csv", tags) == 79
    assert (tmp_path / "tags.csv").read_bytes() == FIXTURE.read_bytes()


def test_the_tags_that_a_user_makes_are_those_of_the_fixture() -> None:
    made = []
    for name, tag in read_tags_csv(FIXTURE).items():
        if tag.is_internal:
            made.append(tag)
            continue
        sign: Any = {"data_type": tag.data_type} if name.endswith("other sign") else {}
        count: Any = {"data_count": tag.data_count} if tag.data_type == T.ASCII_STRING else {}
        new = PLC.tag(name, _suite(tag.address), **sign, **count)
        kept = {n: getattr(tag, n) for n in ("retentive", "array_start", "array_end")}
        made.append(replace(new, **kept))
    assert format_tags_csv(made).encode("cp1252") == FIXTURE.read_bytes()


def test_the_tab_of_the_dialog_is_accepted() -> None:
    """C-more 9.03 stores and exports this text if a user picks a bit of an AR1US8 in the dialog."""
    tag = Tag("A", T.DISCRETE, "AR1US8\t000010(3)/05", PLC)
    assert check_address(tag) is None
    assert address_cells(tag) == Cells("AR1US8\t", "000010(3)", 5)
    assert same_address(tag, PLC.tag("B", "AR1US8-10(3)/5"))


# What pycmore refuses


@pytest.mark.parametrize(
    ("address", "options", "message"),
    [
        ("INT-000001", {}, "Write its type first, as in S16-000001. The types are C, US8,"),
        ("SI16-1", {}, "Did you mean S16-000001?"),
        ("DS1", {}, "'DS1' is not an address of a Productivity."),
        ("", {}, "'' is not an address of a Productivity."),
        ("S16", {}, "S16 needs a number, as in S16-000001."),
        ("DI-5", {}, "DI needs the group, the base, the slot and the point of a module, as in DI-"),
        ("DI-1.1.1.1.9", {}, "DI needs the group, the base, the slot and the point of a module"),
        ("AIS32-1.1.1.1/3", {}, "C-more offers no bit of an AIS32 value."),
        ("AR1S16-7", {}, "write one index: AR1S16-000007(1)."),
        ("AR1S16-7(1)(2)", {}, "write one index: AR1S16-000007(1)."),
        ("AR2S16-7(1,2)", {}, "write two indexes: AR2S16-000007(1)(2)."),
        ("S16-7(1)", {}, "An element of an array is AR1S16-000007(1)."),
        ("SWR-7(1)", {}, "SWR is not an array, so SWR-000007 has no index."),
        ("S16-7.3", {}, "Write a bit as S16-000007/3."),
        ("S16-7:3", {}, "Write a bit as S16-000007/3."),
        ("C-7/3", {}, "C-000007 is a bit already. Write C-000007."),
        ("F32-7/3", {}, "F32-000007 has no bits that C-more offers."),
        ("S16-7", {"data_type": "Floating_PT_32"}, "S16 is Signed_int_16 or Unsigned_int_16, not"),
        ("BCD16-7", {"data_type": "Signed_int_16"}, "BCD16 is BCD_int_16, not Signed_int_16."),
        ("S16-7/3", {"data_type": "Signed_int_16"}, "a bit of S16 is Discrete, not Signed_int_16."),
        ("STR-7", {}, "Pass data_count= with the Number of Characters"),
        ("STR-7", {"data_count": 129}, "C-more accepts 1 to 128 characters for STR."),
        ("SSTR-7", {"data_count": 51}, "C-more accepts 1 to 50 characters for SSTR."),
        ("STR-7", {"data_count": 0}, "data_count is 0."),
        ("S16-7", {"data_count": 2}, "data_count is only for a string, and S16000007 is none."),
    ],
)
def test_a_wrong_address_says_what_is_right(address: str, options: dict, message: str) -> None:
    with pytest.raises(ValueError) as caught:
        PACK.tag("Speed", address, **options)
    assert message in str(caught.value) and str(caught.value).startswith("Tag 'Speed': ")
    assert str(caught.value)[-1] in ".?"


def test_the_name_comes_first() -> None:
    with pytest.raises(ValueError, match=r'comes first: plc\.tag\("Speed", "S16-1"\)\.$'):
        PACK.tag("S16-1", "Speed")
    with pytest.raises(TypeError, match="address is 5. Pass a string, such as 'S16-000001'"):
        PACK.tag("Speed", 5)  # ty: ignore


def test_the_length_of_a_string() -> None:
    tags = [PACK.tag(f"S{n}", "STR-1", data_count=n) for n in (1, 17, 128)]
    assert "Ascii_String" in format_tags_csv(tags)
    long = replace(tags[0], data_count=129)
    with pytest.raises(
        ValueError, match="accepts 1 to 128 characters for STR.* check_limits=False"
    ):
        format_tags_csv([long])
    assert '"STR000001"' in format_tags_csv([long], check_limits=False)
    with pytest.raises(ValueError, match="even number of characters"):
        format_tags_csv([Tag("A", T.ASCII_STRING, data_count=17)])


def test_a_length_is_also_for_a_click() -> None:
    pytest.importorskip("pyclickplc")
    plc = Device("click")
    assert plc.tag("Name", "TXT1").data_count == 40
    assert plc.tag("Name", "TXT1", data_count=8).data_count == 8
    with pytest.raises(ValueError, match="only for a string, and C1 is none"):
        plc.tag("Run", "C1", data_count=8)


# The device


@pytest.mark.parametrize(
    ("arguments", "options", "message"),
    [
        (("PACK", "productivity"), {}, r'The kind comes first: Device\("productivity", "PACK"\)'),
        (("Productivty",), {}, r'Did you mean "productivity"\?'),
        (("productivity ethernet",), {}, r'Did you mean "productivity"\?'),
        (("Productivity Serail",), {}, r'Did you mean "productivity serial"\?'),
        (("productivity",), {"station": 3}, "Pass ip"),
        (("productivity serial",), {"ip": "192.0.2.10"}, "Pass station"),
        (("productivity serial",), {"station": 248}, "1 to 247"),
    ],
)
def test_a_wrong_device_is_refused(arguments: tuple, options: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Device(*arguments, **options)


def test_the_number_of_the_driver_is_the_kind() -> None:
    assert Device(212, "PACK") == Device("productivity", "PACK")
    assert Device(201, "OVEN") == Device("productivity serial", "OVEN")
    row = DeviceRow(2, "OVEN", 201, {"Port": 1, "Addr": 5, "StationNumber": 3})
    assert row.device() == Device("productivity serial", "OVEN", station=3)
    assert row.address == (1, 3) and not row.is_ethernet
    row = DeviceRow(2, "PACK", 212, {"PLCIPAddress": "192.0.2.11", "StationNumber": 1})
    assert row.device() == PACK
    assert row.address == ("192.0.2.11", 1) and row.is_ethernet


def test_each_plc_names_the_method_for_its_file() -> None:
    with pytest.raises(ValueError, match=r"only for a CLICK, .*PACK.* use read_tags\("):
        PACK.read_nicknames("nicknames.csv")
    with pytest.raises(ValueError, match=r"not a Productivity. For a CLICK, use read_nicknames\("):
        Device("click").read_tags("line_Basic.csv")
    with pytest.raises(ValueError, match=r"another PLC, take the tags from your project"):
        Device(111).read_tags("line_Basic.csv")


# The file of the Productivity Suite. The names and the values are made up.

HEADER = (
    "## System ID,Tag Name,Retentive Mode,Initial Value,MODBUS Start Address,MODBUS End Address,"
    "Number of Characters,Number of Rows,Number of Columns,Wiring Label,Comment,Forceable,Init Forced,"
    "Init Force Value"
)


def _row(system_id: str, name: str, characters: str = "", comment: str = '"A comment"') -> str:
    return f'{system_id},{name},false,"0",,,{characters},,,,{comment},false,false,0'


ROWS = [
    _row("C-000001", '"Run"', comment='"Start, stop and ""jog"""'),
    _row("SBR-001008", '"1 Minute Bit"'),
    _row("SBRW-001005", '"Module Request"'),
    _row("SWR-001514", '"Rung location"'),
    _row("SWRW-001754", '"Clock Day Set"'),
    _row("SSTR-000041", '"CPU Event"', "50"),
    _row("S16-000003", '"Filler.Speed, rpm"', comment='"Two\r\nlines"'),
    _row("US8-000002", "Small", comment=""),
    _row("F32-000008", '"Flow ""A"" kg/s"'),
    _row("STR-000009", '"Recipe"', "15"),
    _row("STR-000010", '"Long"', "255"),
    _row("AR1S16-000001(1)", '"Line(1)"'),
    _row("AR1S16-000001(2)", '"Line(2)"'),
    _row("AR2STR-000004(1)(2)", '"Grid(1)(2)"', "20"),
    _row("DI-0.1.1.5", '"Sensor"'),
    _row("MST-0.0.0.1", "MST-0.0.0.1"),
    _row("", '"No System ID"'),
]


def _basic(folder: Path, rows: Iterable[str] = ROWS, encoding: str = "cp1252") -> Path:
    path = folder / "line_Basic.csv"
    text = "".join(f"{each}\r\n" for each in (HEADER, "## 2.0", *rows))
    path.write_bytes(text.encode(encoding))
    return path


def test_the_file_of_the_suite(tmp_path: Path) -> None:
    path = _basic(tmp_path)
    tags = PACK.read_tags(path)
    expected = [
        PACK.tag("Run", "C-1"),
        PACK.tag("Filler.Speed, rpm", "S16-3"),
        PACK.tag("Small", "US8-2"),
        PACK.tag('Flow "A" kg/s', "F32-8"),
        PACK.tag("Recipe", "STR-9", data_count=15),
        # C-more's own import makes 128 of 255 too.
        PACK.tag("Long", "STR-10", data_count=128),
        PACK.tag("Line(1)", "AR1S16-1(1)"),
        PACK.tag("Line(2)", "AR1S16-1(2)"),
        PACK.tag("Grid(1)(2)", "AR2STR-4(1)(2)", data_count=20),
        PACK.tag("Sensor", "DI-0.1.1.5"),
        PACK.tag("MST-0.0.0.1", "MST-0.0.0.1"),
    ]
    assert tags == expected
    assert [t.data_type for t in tags[:4]] == [
        T.DISCRETE,
        T.SIGNED_INT_16,
        T.UNSIGNED_INT_16,
        T.FLOATING_PT_32,
    ]
    names = [tag.tag_name for tag in PACK.read_tags(str(path), system_tags=True)]
    system = ["1 Minute Bit", "Module Request", "Rung location", "Clock Day Set", "CPU Event"]
    assert names[1:6] == system
    assert len(names) == len(tags) + 5
    second = PACK.read_tags(path, "L2_")
    assert [tag.tag_name for tag in second] == [f"L2_{tag.tag_name}" for tag in tags]


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8", "utf-8-sig"])
def test_a_name_with_an_umlaut_comes_in_whole(tmp_path: Path, encoding: str) -> None:
    (tag,) = PACK.read_tags(_basic(tmp_path, [_row("C-1", "Füller")], encoding))
    assert tag.tag_name == "Füller"


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        (_row("STR-1", '"Text"'), "Tag 'Text': Number of Characters is ''."),
        (_row("STR-1", '"Text"', "0"), "Tag 'Text': Number of Characters is '0'."),
        (_row("C-1", ""), "C-1 has no Tag Name."),
        ("C-1,Run", "the row has 2 cells, and the header has 14."),
        (_row("C-1,2)", '"Run"'), "the row has 15 cells, and the header has 14."),
        (_row("AR2F32-1(1,2)", '"Run"') + ",0", "the row has 16 cells, and the header has 14."),
        (_row("C-1", '"Run" now'), "expected after"),
        (_row("C-1", '"Run'), ""),
    ],
)
def test_a_wrong_row_names_the_file_and_the_line(tmp_path: Path, bad: str, message: str) -> None:
    # The comment of the seventh tag has a line break, so the wrong row is on line 11 and not on 10.
    path = _basic(tmp_path, [*ROWS[:7], bad, *ROWS[7:]])
    with pytest.raises(ValueError) as caught:
        PACK.read_tags(path)
    assert str(caught.value).startswith("line_Basic.csv line 11: ")
    assert message in str(caught.value)


def test_a_row_with_an_unknown_address_is_left_out(tmp_path: Path) -> None:
    """The Suite writes the file again at each save, so the user cannot correct a row in it."""
    rows = [
        *ROWS[:7],
        _row("AOF32-0.1.4.2", '"Valve"'),
        ROWS[7],
        _row("DI-0.1.16.1", '"Slot 16"'),
        _row("BOOL-1", ""),
    ]
    with pytest.warns(UserWarning) as seen:
        tags = PACK.read_tags(_basic(tmp_path, rows))
    assert [tag.tag_name for tag in tags] == ["Run", "Filler.Speed, rpm", "Small"]
    (warning,) = seen
    assert warning.filename == __file__
    assert str(warning.message) == (
        "line_Basic.csv: read_tags left out 3 tags, because C-more does not have their addresses: "
        "line 11 'Valve' (AOF32-0.1.4.2), line 13 'Slot 16' (DI-0.1.16.1), line 14 '' (BOOL-1)."
    )
    with pytest.warns(
        UserWarning, match="left out 1 tag, because C-more does not have its address: "
    ):
        assert PACK.read_tags(_basic(tmp_path, rows[7:8])) == []


@pytest.mark.parametrize(
    "address",
    ["AR2F32-000005(1,2)", '"AR2F32-000005(1,2)"', "AR2F32-000005(1)(2)", "AR2F32-5(1, 2)"],
)
def test_an_element_with_two_indexes_can_have_a_comma(tmp_path: Path, address: str) -> None:
    (tag,) = PACK.read_tags(_basic(tmp_path, [_row(address, '"Level"')]))
    assert tag == PACK.tag("Level", "AR2F32-5(1)(2)")


@pytest.mark.parametrize("text", ["", "Address,Data Type,Nickname\r\n", "\r\n", "a,b\r\n"])
def test_another_file_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "nicknames.csv"
    path.write_text(text, encoding="ascii")
    with pytest.raises(ValueError, match="nicknames.csv .*is not a tag file of the Productivity"):
        PACK.read_tags(path)


def test_two_plcs_can_run_the_same_project(tmp_path: Path) -> None:
    path = _basic(tmp_path)
    one, two = Device("productivity", "LINE1"), Device("productivity serial", "LINE2")
    with pytest.raises(ValueError, match=r'read_tags\("line_Basic.csv", prefix="LINE2_"\)'):
        format_tags_csv([*one.read_tags(path), *two.read_tags(path)])
    tags = [*one.read_tags(path, "L1_"), *two.read_tags(path, "L2_")]
    rows = format_tags_csv(tags).split("\r\n")
    assert rows[1].startswith('212,"LINE1","L1_Run"')
    assert rows[len(tags) // 2 + 1].startswith('201,"LINE2","L2_Run"')


@pytest.mark.parametrize("kind", KINDS)
def test_the_advice_has_the_kind_of_the_plc(kind: DeviceKind) -> None:
    plc = Device(kind, "PACKER_LINE")
    with pytest.raises(ValueError) as caught:
        format_tags_csv([Tag("Run", T.DISCRETE, "C000001", plc)])
    assert f"Pass such a name, as in {Device(kind, 'OTHER')}." in str(caught.value)

    tags = []
    for name in ("ONE", "TWO"):
        project = ProjectDevices(name, False, {"PACK": DeviceRow(4, "PACK", plc.protocol)})
        tag = Tag(name, T.DISCRETE, "C000001", Device(kind, "PACK"))
        tags.append(replace(tag, _origin=Origin(tag, Cells("C", "000001"), project)))
    with pytest.raises(ValueError, match="from two old projects") as caught:
        format_tags_csv(tags)
    where: Any = {"station": 3} if "serial" in kind else {"ip": "192.0.2.10"}
    advice = f"dataclasses.replace(tag, device={Device(kind, 'OTHER', **where)})"
    assert advice in str(caught.value)


def test_two_old_projects_with_another_plc_get_no_device() -> None:
    """pycmore cannot write a tag with `Device(111)` that the user typed."""
    tags = []
    for name in ("ONE", "TWO"):
        project = ProjectDevices(name, False, {"MIT": DeviceRow(4, "MIT", 111)})
        tag = Tag(name, T.DISCRETE, "M1", Device(111, "MIT"))
        tags.append(replace(tag, _origin=Origin(tag, Cells("M", "1"), project)))
    with pytest.raises(ValueError, match="from two old projects") as caught:
        format_tags_csv(tags)
    assert str(caught.value).endswith("Write a file for each project, and import both.")


# The objects

WORD, BIT, OTHER = (
    PACK.tag("Word", "S16-5"),
    PACK.tag("Bit", "S16-5/0"),
    PACK.tag("Other", "S16-5/1"),
)


def test_a_bit_has_an_address_in_common_with_its_word() -> None:
    assert shares_address(WORD, BIT) and shares_address(BIT, WORD)
    assert not same_address(WORD, BIT)
    assert not shares_address(BIT, OTHER)
    assert not shares_address(WORD, PACK.tag("A", "US16-5"))
    assert same_address(BIT, replace(BIT, address="S16000005/0"))
    assert not shares_address(WORD, Device("productivity", "OVEN").tag("A", "S16-5"))


READ_ONLY = ["DI-0.1.1.5", "MST-0.0.0.1", "SBR-1", "SWR-7/3"]


@pytest.mark.parametrize("address", READ_ONLY)
def test_a_button_cannot_write_a_read_only_bit(address: str) -> None:
    tag = PACK.tag("Go", address)
    message = rf"The address {tag.address} is read-only in C-more\. Pass another tag\."
    with pytest.raises(ValueError, match=message.replace("(", r"\(")):
        with panel(PANEL_7IN, tags=[tag]), screen(1, "Main"), row():
            button("Go", tag="Go")
    with panel(PANEL_7IN, tags=[tag]), screen(1, "Main"), row():
        lamp("Go", tag="Go")


@pytest.mark.parametrize("address", ["SWR-7", "AIS32-0.1.1.1", "AIF32-0.1.1.1"])
def test_an_entry_field_cannot_write_a_read_only_number(address: str) -> None:
    tag = PACK.tag("Level", address)
    with pytest.raises(ValueError, match="is read-only in C-more"):
        with panel(PANEL_7IN, tags=[tag]), screen(1, "Main"), row():
            numeric_entry("Level", tag="Level", minimum=0, maximum=9)
    with panel(PANEL_7IN, tags=[tag]), screen(1, "Main"), row():
        numeric_display("Level", tag="Level")


@pytest.mark.parametrize("address", ["C-1", "DO-0.1.1.5", "SBRW-1", "SWRW-7/3", "AR1C-1(2)"])
def test_a_button_writes_the_other_bits(address: str) -> None:
    with panel(PANEL_7IN, tags=[PACK.tag("Go", address)]), screen(1, "Main"), row():
        button("Go", tag="Go")


def test_a_recipe_cannot_write_a_word_and_its_bit() -> None:
    with pytest.raises(ValueError, match=r"write to S16000005/01 of PACK\. Pass only one"):
        with panel(PANEL_7IN, tags=[WORD, OTHER]), screen(1, "Main"), row():
            recipe_button("Set", values={"Word": 7, "Other": 1})


def test_two_names_for_one_address_get_a_warning(tmp_path: Path) -> None:
    tags = [WORD, PACK.tag("Again", "S16-5"), BIT]
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always", LayoutWarning)
        with panel(PANEL_7IN, tags=tags), screen(1, "Main"), row():
            numeric_display("Word", tag="Word")
            numeric_display("Again", tag="Again")
            lamp("Bit", tag="Bit")
    texts = [str(each.message) for each in seen]
    assert len([text for text in texts if "have the same address" in text]) == 1
    assert any("'Word' and 'Again' have the same address, S16000005" in text for text in texts)


# The files


def _project(**tags: tuple[Tag, Cells]) -> ProjectDevices:
    devices = [DeviceRow(1, INTERNAL_DEVICE, 0), DeviceRow(4, "PACK", 212, {"Port": 5})]
    return ProjectDevices("The project of plant", False, {d.name: d for d in devices}, tags)


def _plan(*tags: Tag, there: ProjectDevices | None = None, **more: Any) -> Any:
    return plan_file({t.tag_name: t for t in tags}, {t.tag_name: 1 for t in tags}, there, **more)


def test_a_tag_needs_no_project() -> None:
    found = _plan(WORD, BIT)
    assert (found.problems, found.notes) == ((), ())
    assert [(plc.name, plc.protocol) for plc in found.plcs] == [("PACK", 212)]
    wrong = Tag("Go", T.DISCRETE, "DI0.1.16.1", PACK)
    (problem,) = _plan(wrong).problems
    assert problem == "Tag 'Go': DI-0.1.16.1 has the slot 16. C-more accepts 0 to 15."
    # An import compares the text, so a tag of C-more's CSV keeps its digits.
    assert address_cells(Tag("Go", T.DISCRETE, "C7", PACK)) == Cells("C", "7")


def test_the_project_decides_the_spelling_of_an_address() -> None:
    """C-more stores `C7` as a user typed it. A file with `000007` would add a second tag."""
    stored = Tag("Go", T.DISCRETE, "C7", Device("productivity", "PACK"))
    found = _plan(PACK.tag("Go", "C-7"), there=_project(Go=(stored, Cells("C", "7"))))
    assert found.problems == ()
    assert found.cells == {"Go": Cells("C", "7")}
    other = _plan(PACK.tag("Go", "C-8"), there=_project(Go=(stored, Cells("C", "7"))))
    assert (other.problems, other.cells) == ((), {})


def test_push_still_refuses_a_change() -> None:
    devices = {"PACK": DeviceRow(4, "PACK", 212)}
    (problem,) = tag_problems(replace(WORD, device=Device("productivity", "PACK")), devices)
    assert "can add or change only a tag of a CLICK here" in problem
    assert problem.endswith("Change it in C-more, then pull.")


#: What each program gives a new Productivity, where it differs from a new CLICK with the same connection.
NEW_PLC = {
    ("ea9", 212): {"Maker": "M2", "AddressMode": 1, "DataTimeout": 3},
    ("micro", 212): {"Maker": "M2", "AddressMode": 1},
    ("ea9", 201): {"Maker": "M2", "Baudrate": 19200},
    ("micro", 201): {"Maker": "M2", "Baudrate": 19200, "PollTime": 3},
}


@windows
@pytest.mark.parametrize(("program", "driver"), NEW_PLC)
def test_the_settings_of_a_new_productivity(program: str, driver: int) -> None:
    rows = (micro if program == "micro" else project)._new_plcs()
    click = rows[113 if driver == 212 else 107]
    differs = {name: value for name, value in rows[driver].items() if value != click[name]}
    assert differs == NEW_PLC[program, driver]
    timeouts = {("ea9", 212): 3, ("micro", 212): 10, ("ea9", 201): 30, ("micro", 201): 30}
    assert rows[driver]["DataTimeout"] == timeouts[program, driver]
    port = (5, "502") if driver == 212 else (1, "")
    assert (rows[driver]["Port"], rows[driver]["PLCPort"]) == port


OVEN = Device("productivity serial", "OVEN", station=3)


def _all_types(plc: Device) -> list[Tag]:
    tags = []
    for number, (name, memory) in enumerate(MEMORY.items(), 1):
        rest = "1.2.3.4" if memory.module else f"{number}" + "(3)(4)"[: 3 * memory.indexes]
        tags.append(plc.tag(f"{name} OF {plc.name}", f"{name}-{rest}", **_count(name)))
        if memory.bits:
            tags.append(plc.tag(f"{name} BIT OF {plc.name}", f"{name}-{rest}/3"))
    return tags


@windows
@pytest.mark.parametrize("suffix", [".eap9", ".mgp"])
def test_a_file_with_each_type_comes_back(tmp_path: Path, suffix: str) -> None:
    pytest.importorskip("pyclickplc")
    click = Device("click", "PRESS", ip="192.0.2.10").tag("PRESS RUN", "C1")
    tags = [click, *_all_types(PACK), *_all_types(OVEN)]
    is_micro = suffix == ".mgp"
    write, read = (write_micro, read_micro) if is_micro else (write_ea9, read_ea9)
    with panel(PANEL_EA3_4IN if is_micro else PANEL_7IN, tags=tags) as hmi:
        with screen(1, "Main"), row():
            lamp("Press", tag=click)
            numeric_display("Pack", tag="S16 OF PACK")
    path = tmp_path / f"a{suffix}"
    write(path, hmi)
    old = read(path)
    assert old.losses == ()
    assert set(old.tags) == {tag.tag_name for tag in tags}
    for tag in tags:
        back = old.tags[tag.tag_name]
        assert replace(back, address=tag.address) == tag and same_address(back, tag)
        assert back._origin is not None and back._origin.cells == address_cells(tag)
    assert address_cells(tags[1]) == Cells("C", "000001")
    rows = read_devices(parse_container(path.read_bytes(), MICRO if is_micro else EA9))[1:]
    found = {row["DeviceName"]: (row["PLCIPAddress"], row["StationNumber"]) for row in rows}
    assert found == {"PRESS": ("192.0.2.10", 1), "PACK": ("192.0.2.11", 1), "OVEN": ("", 3)}
    # The next file for that project has the same numbers and cells.
    again = tmp_path / f"b{suffix}"
    with panel(PANEL_EA3_4IN if is_micro else PANEL_7IN, tags=tags) as hmi:
        with screen(2, "More"), row():
            lamp("Press", tag=click)
    with warnings.catch_warnings():
        warnings.simplefilter("error", LayoutWarning)
        write(again, hmi, workspace=path)
    cells = [
        {n: t._origin.cells for n, t in read(p).tags.items() if t._origin} for p in (path, again)
    ]
    assert cells[0] == cells[1]
    source = read_source(path)
    assert {name: tag.device.name for name, tag in source.tags.items() if tag.device} == {
        tag.tag_name: tag.device.name for tag in tags if tag.device
    }
    assert source.cells == cells[0]


@windows
def test_a_micro_cannot_have_each_length(tmp_path: Path) -> None:
    for count, right, message in (
        (
            64,
            40,
            "at most 40 characters in C-more Micro. Make it shorter in the Productivity Suite. ",
        ),
        (
            17,
            18,
            "an even number of characters. Give it 18 characters in the Productivity Suite, or in your script",
        ),
    ):
        tag = PACK.tag("NAME", "STR-1", data_count=count)

        def write(tag: Tag) -> None:
            with panel(PANEL_EA3_4IN, tags=[tag]) as hmi, screen(1, "Main"), row():
                text_display("Name", tag="NAME", longest_text=8)
            write_micro(tmp_path / "a.mgp", hmi)

        with pytest.raises(ValueError) as caught:
            write(tag)
        assert message in str(caught.value)
        assert f"dataclasses.replace(tag, data_count={right})" in str(caught.value)
        write(replace(tag, data_count=right))
        assert read_micro(tmp_path / "a.mgp").tags["NAME"].data_count == right


@windows
def test_one_file_of_the_suite_works_on_every_panel(tmp_path: Path) -> None:
    """C-more Micro cannot have some of the tags. They must not stop a file that does not use them."""
    long_name = "Conveyor_" + "N" * 37
    rows = [
        _row("C-1", "RUN"),
        _row("STR-1", "RECIPE", "64"),
        _row("STR-2", "ODD", "15"),
        _row("STR-3", "LONGEST", "255"),
        _row("STR-4", "SHORT", "16"),
        _row("S16-1", long_name),
    ]
    tags = PACK.read_tags(_basic(tmp_path, rows))
    names = {tag.tag_name for tag in tags}
    for size in (PANEL_7IN, PANEL_EA9_7IN):
        with panel(size, tags=tags) as hmi, screen(1, "Main"), row():
            lamp("Run", tag="RUN")
        write_ea9(tmp_path / "a.eap9", hmi)
        old = read_ea9(tmp_path / "a.eap9").tags
        assert {name: tag.data_count for name, tag in old.items()} == {
            tag.tag_name: tag.data_count for tag in tags
        }
    with panel(PANEL_EA3_4IN, tags=tags) as hmi, screen(1, "Main"), row():
        lamp("Run", tag="RUN")
    with pytest.warns(LayoutWarning) as seen:
        write_micro(tmp_path / "a.mgp", hmi)
    (warning,) = seen
    assert str(warning.message) == (
        "The file does not have 4 tags, because C-more Micro cannot have them and nothing in the file uses them. "
        "A string with more than 40 characters: 'RECIPE' (64), 'LONGEST' (128). "
        "A string with an odd number of characters: 'ODD' (15). "
        f"A name with more than 40 characters: '{long_name}' (46)."
    )
    left = names - {"RECIPE", "LONGEST", "ODD", long_name}
    assert set(read_micro(tmp_path / "a.mgp").tags) == left == {"RUN", "SHORT"}


@windows
def test_an_alarm_uses_a_tag_too(tmp_path: Path) -> None:
    tag = PACK.tag("N" * 41, "C-1")
    with panel(PANEL_EA3_4IN, tags=[tag]) as hmi, screen(1, "Main"):
        pass
    alarm = MicroAlarm("Full", when(tag))
    with pytest.raises(ValueError, match="its name has 41 characters.*Give it a shorter name"):
        write_micro(tmp_path / "a.mgp", hmi, alarms=[alarm])


def test_a_script_makes_the_tags_of_an_old_project() -> None:
    there = _project()
    tags = [WORD, PACK.tag("Sign", "S16-6", "Unsigned_int_16"), BIT]
    tags += [PACK.tag("Text", "STR-1", data_count=17), PACK.tag("Cell", "AR1F32-4(3)")]
    known = {}
    for tag in tags:
        # `read_ea9` returns a bit as /0 and not as /00.
        read = replace(tag, address=tag.address.replace("/00", "/0"))
        known[tag.tag_name] = replace(read, _origin=Origin(read, address_cells(tag), there))
    short = Tag("Short", T.DISCRETE, "C7", PACK)
    known["Short"] = replace(short, _origin=Origin(short, Cells("C", "7"), there))
    made = tag_code(known, known, "OLD", ())
    # `made_script` breaks the long lines like this.
    text = "\n".join(map(broken, made.text.split("\n")))
    names: dict[str, Any] = {"Device": Device, "Tag": Tag, "replace": replace, "OLD": known}
    exec(text, names)
    assert names["tags"][:-1] == tags
    assert 'plc.tag("Text", "STR000001", data_count=17),' in text
    assert 'plc.tag("Sign", "S16000006", "Unsigned_int_16"),' in text
    # A new line would have C000007, and an import would add a second tag.
    assert 'old["Short"]' in text and names["tags"][-1] is known["Short"]


def test_the_tags_of_the_suite_have_the_types_of_the_table(tmp_path: Path) -> None:
    rows = [
        _row(tag.address, tag.tag_name, "20") for tag in _all_types(PACK) if "/" not in tag.address
    ]
    tags = PACK.read_tags(_basic(tmp_path, rows), system_tags=True)
    assert Counter(tag.data_type for tag in tags) == Counter(data for data, *_ in OFFERED.values())


def test_a_warning_names_five_tags_at_most() -> None:
    """A Suite file can have hundreds of rows that do not fit, and the text must stay readable."""
    assert first_five(["a", "b", "c", "d", "e"]) == "a, b, c, d, e"
    assert first_five(["a", "b", "c", "d", "e", "f"]) == "a, b, c, d, e, ..."
