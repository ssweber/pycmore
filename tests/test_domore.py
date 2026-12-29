"""Tests of the tags of a Do-more, and of the file that Do-more Designer exports for C-more.

`fixtures/domore/line.csv` is an export, and `EXPORT` has what C-more 9.03, the EA9 editor and C-more Micro store for
it. tests/test_domore_live.py imports the file into the three programs. tests/test_plcs.py tests the addresses.
"""

from __future__ import annotations

import sys
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore._addresses import address_cells
from pycmore.cli import EXIT_OK
from pycmore.ea9 import micro, project
from pycmore.ea9._checks import same_address, shares_address
from pycmore.ea9._code import broken
from pycmore.ea9._devices import ProjectDevices
from pycmore.ea9._tag_code import tag_code
from pycmore.live._editors import CM5, EA9, MICRO, Editor
from pycmore.live._project import DeviceRow
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutWarning,
    button,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    read_ea9,
    read_micro,
    row,
    screen,
    text_display,
    write_ea9,
    write_micro,
)
from pycmore.tags import (
    INTERNAL_DEVICE,
    Cells,
    Device,
    Origin,
    Tag,
    TagDataType,
    format_tags_csv,
    read_tags_csv,
)
from tests.live_fakes import _tag
from tests.test_cli_add_screens_programs import DEVICES, Bench, File, plc_row

from .ea9_reports import whole_texts

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")

T = TagDataType
BIT, U16, S16, S32, TEXT = (
    T.DISCRETE,
    T.UNSIGNED_INT_16,
    T.SIGNED_INT_16,
    T.SIGNED_INT_32,
    T.ASCII_STRING,
)
FIXTURE = Path(__file__).parent / "fixtures" / "domore" / "line.csv"
BITS = FIXTURE.with_name("bits.csv")
LINE = Device("do-more", "LINE", ip="192.0.2.12")

#: What the import of C-more 9.03 stores for the tags of `line.csv`: the data type, the cells and the length.
EXPORT: dict[str, tuple[TagDataType, Cells, int]] = {
    "$FirstScan": (BIT, Cells("ST", "0"), 1),
    "$PLCMode": (S32, Cells("DST", "10"), 1),
    "$Now.Minute": (U16, Cells("SDT.Minutes", "0"), 1),
    "Used_Input": (BIT, Cells("X", "0"), 1),
    "Line_Start": (BIT, Cells("X", "10"), 1),
    "Pump_Run": (BIT, Cells("Y", "10"), 1),
    "Tank_Level_Raw": (S16, Cells("WX", "2"), 1),
    "Valve_Out_Raw": (S16, Cells("WY", "2"), 1),
    "Used_Relay": (BIT, Cells("C", "0"), 1),
    "Auto_Mode": (BIT, Cells("C", "10"), 1),
    "Batch_Count": (U16, Cells("V", "10"), 1),
    "Word_Bit": (BIT, Cells("V", "11", 3), 1),
    "Offset_Value": (S16, Cells("N", "10"), 1),
    "Total_Count": (S32, Cells("D", "10"), 1),
    "Dword_Bit": (BIT, Cells("D", "12", 15), 1),
    "Used_Real": (T.FLOATING_PT_32, Cells("R", "10"), 1),
    "Tank_Temp": (T.FLOATING_PT_32, Cells("R", "11"), 1),
    "Mix_Time.Acc": (S32, Cells("T.Acc", "10"), 1),
    "Mix_Time.Done": (BIT, Cells("T.Done", "10"), 1),
    "Mix2_Acc": (S32, Cells("T.Acc", "11"), 1),
    "Mix3_Done": (BIT, Cells("T.Done", "12"), 1),
    "Box_Count.Acc": (S32, Cells("CT.Acc", "10"), 1),
    "Box_Count.Done": (BIT, Cells("CT.Done", "10"), 1),
    "Recipe_Name": (TEXT, Cells("SS", "10"), 64),
    "Long_Message": (TEXT, Cells("SL", "2"), 128),
    "Shift_Start.Year": (U16, Cells("UDT.Year", "2"), 1),
    "Shift_Start.Month": (U16, Cells("UDT.Month", "2"), 1),
    "Shift_Start.Day": (U16, Cells("UDT.Day", "2"), 1),
    "Shift_Start.DayOfWeek": (U16, Cells("UDT.DayOfWeek", "2"), 1),
    "Shift_Start.Hour": (U16, Cells("UDT.Hour", "2"), 1),
    "Shift_Start.Minute": (U16, Cells("UDT.Minutes", "2"), 1),
    "Shift_Start.Second": (U16, Cells("UDT.Second", "2"), 1),
    "Peer_Word": (U16, Cells("PL", "5"), 1),
    "DL_Input": (BIT, Cells("DLX", "10"), 1),
    "DL_Output": (BIT, Cells("DLY", "10"), 1),
    "DL_Relay": (BIT, Cells("DLC", "10"), 1),
    "DL_Word": (U16, Cells("DLV", "2000"), 1),
    "Modbus_Input": (BIT, Cells("MI", "10"), 1),
    "Modbus_Coil": (BIT, Cells("MC", "10"), 1),
    "Modbus_In_Reg": (S16, Cells("MIR", "10"), 1),
    "Modbus_Reg": (S16, Cells("MHR", "10"), 1),
}


def _file(folder: Path, *rows: str, end: str = "#END", version: str = "2") -> Path:
    """Write an export with the tags *rows*."""
    path = folder / "line.csv"
    lines = [f"#DM_EXPORT_VERSION {version}", "", "#BEGIN DM_SCHEMAS", "TIMER,8,2,00000100", "#END"]
    lines += ["#BEGIN DM_NICKNAMES 00000000", "// nickname, data-type, DM-element", *rows, end]
    path.write_bytes("\r\n".join(lines).encode("cp1252"))
    return path


# The export


def test_the_fields_of_the_export() -> None:
    tags = LINE.read_tags(FIXTURE, system_tags=True)
    assert {t.tag_name: (t.data_type, address_cells(t), t.data_count) for t in tags} == EXPORT
    assert [tag.tag_name for tag in tags] == list(EXPORT)
    assert {tag.device for tag in tags} == {LINE}


def test_the_bits_of_a_dlv_are_those_of_designer() -> None:
    """Designer counts them in decimal. The import of C-more reads the numbers as octal."""
    tags = {tag.tag_name: address_cells(tag) for tag in LINE.read_tags(BITS)}
    assert tags == {
        "Bit_V9": Cells("V", "11", 9),
        "Bit_V15": Cells("V", "11", 15),
        **{f"Bit_{bit}": Cells("DLV", "2000", bit) for bit in range(16)},
        "Bit_Word": Cells("DLV", "2001"),
    }


def test_the_names_of_designer_stay_out() -> None:
    names = [tag.tag_name for tag in LINE.read_tags(FIXTURE)]
    assert names == [name for name in EXPORT if not name.startswith("$")]


def test_an_address_without_a_nickname_stays_out(tmp_path: Path) -> None:
    """The logic uses it, and nobody has named it. The import of C-more makes a tag with the name `X1`."""
    path = _file(tmp_path, ",DISCRETE,X1,BBLOCK,X", "Go,DISCRETE,X2,BBLOCK,X")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert LINE.read_tags(path, "LINE1_") == [LINE.tag("LINE1_Go", "X2")]


@pytest.mark.parametrize("rows", [(), ("$On,DISCRETE,ST1,BBLOCK,ST",), (",DISCRETE,X1,BBLOCK,X",)])
def test_a_file_without_a_nickname_of_the_user_gets_a_warning(
    tmp_path: Path, rows: tuple[str, ...]
) -> None:
    path = _file(tmp_path, *rows)
    with pytest.warns(UserWarning) as seen:
        assert LINE.read_tags(path) == []
    (warning,) = seen
    assert warning.filename == __file__
    assert str(warning.message) == (
        'line.csv has no nickname of yours, so read_tags returns no tag. Export it again with "All Nicknames" checked. '
        'If you have exported before in the same session of Do-more Designer, press "UN-Ignore" first.'
    )


def test_a_name_can_have_a_comma_and_an_umlaut(tmp_path: Path) -> None:
    path = _file(tmp_path, "Füller, left,DISCRETE,DLV2000:10,BBLOCK,DLV")
    (tag,) = LINE.read_tags(path)
    assert (tag.tag_name, tag.address) == ("Füller, left", "DLV2000/10(12)")


def test_c_more_knows_the_length_of_a_string(tmp_path: Path) -> None:
    """The three programs gave an SS 64 characters also when the block list of the file said 100."""
    text = FIXTURE.read_bytes().replace(b"SS,16,STRING64", b"SS,16,STRING100")
    path = tmp_path / "line.csv"
    path.write_bytes(text)
    assert LINE.read_tags(path) == LINE.read_tags(FIXTURE)


@pytest.mark.parametrize(
    ("version", "message"),
    [
        (
            "3",
            r'line.csv was exported with "Symbolic \(All\)", .* choose File > Export > C-more Tags with "Built-ins Only"',
        ),
        ("4", r'has the export version 4, .* knows only version 2\. .*"Built-ins Only"'),
    ],
)
def test_another_version_is_refused(tmp_path: Path, version: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        LINE.read_tags(_file(tmp_path, version=version))


@pytest.mark.parametrize("comma", [",", ";"])
def test_a_file_from_a_spreadsheet_is_refused(tmp_path: Path, comma: str) -> None:
    path = _file(tmp_path, "Go,DISCRETE,X2,BBLOCK,X", version=f"2{comma * 6}")
    with pytest.raises(ValueError, match="line.csv was saved by a spreadsheet, .* export it again"):
        LINE.read_tags(path)
    path = _file(tmp_path, version=f"3{comma * 6}")
    with pytest.raises(ValueError, match=r'exported with "Symbolic \(All\)"'):
        LINE.read_tags(path)


@pytest.mark.parametrize("text", ["", "Address,Data Type,Nickname\r\n", "## System ID,Tag Name"])
def test_another_file_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "other.csv"
    path.write_text(text)
    with pytest.raises(
        ValueError,
        match=r"other.csv is not a tag file of Do-more Designer.*In Do-more Designer, choose",
    ):
        LINE.read_tags(path)


def test_a_file_without_its_end_is_refused(tmp_path: Path) -> None:
    path = _file(tmp_path, "Go,DISCRETE,X2,BBLOCK,X", end="")
    with pytest.raises(ValueError, match="line.csv is not complete, .* Export the file again"):
        LINE.read_tags(path)
    path.write_bytes(FIXTURE.read_bytes().partition(b"#BEGIN DM_NICKNAMES")[0])
    with pytest.raises(ValueError, match="line.csv is not complete, .* Export the file again"):
        LINE.read_tags(path)


def test_a_row_without_all_cells_names_the_line(tmp_path: Path) -> None:
    path = _file(tmp_path, "Go,DISCRETE,X2,BBLOCK,X", "Stop,DISCRETE")
    with pytest.raises(ValueError, match="line.csv line 9: the row has 2 cells, and a tag has 5"):
        LINE.read_tags(path)


def test_a_row_that_c_more_refuses_is_left_out(tmp_path: Path) -> None:
    rows = [
        "Go,DISCRETE,X2,BBLOCK,X",
        "Block,UNSIGNED_INT_16,LineWord3,UBLOCK,LineWord",
        "Coil,DISCRETE,MI0,BBLOCK,MI",
        "Byte,UNSIGNED_INT_8,V5,BBLOCK,V",
    ]
    with pytest.warns(UserWarning) as seen:
        tags = LINE.read_tags(_file(tmp_path, *rows))
    assert tags == [LINE.tag("Go", "X2")]
    (warning,) = seen
    assert warning.filename == __file__
    assert str(warning.message) == (
        "line.csv: read_tags left out 3 tags, because the C-more driver for the built-in memory does not have their "
        "addresses with these data types: "
        "line 9 'Block' (LineWord3, UNSIGNED_INT_16), line 10 'Coil' (MI0, DISCRETE), "
        "line 11 'Byte' (V5, UNSIGNED_INT_8)."
    )
    with pytest.warns(UserWarning, match="left out 1 tag, .* does not have its address") as seen:
        LINE.read_tags(_file(tmp_path, rows[1]))
    assert len(seen) == 1


def test_two_plcs_can_run_the_same_program() -> None:
    other = Device("do-more", "LINE2", ip="192.0.2.13")
    with pytest.raises(ValueError, match=r'read_tags\("line.csv", prefix="LINE2_"\)'):
        format_tags_csv([*LINE.read_tags(FIXTURE), *other.read_tags(FIXTURE)])
    format_tags_csv([*LINE.read_tags(FIXTURE), *other.read_tags(FIXTURE, prefix="LINE2_")])


# The tags of the user


@pytest.mark.parametrize(
    ("address", "text", "data_type", "count"),
    [
        ("V10", "V10", U16, 1),
        ("n10", "N10", S16, 1),
        ("D7", "D7", S32, 1),
        ("R7", "R7", T.FLOATING_PT_32, 1),
        ("T10.Done", "T10.Done", BIT, 1),
        ("ct1.dndone", "CT1.DnDone", BIT, 1),
        ("UDT2.Minutes", "UDT2.Minutes", U16, 1),
        ("SDT0.Date", "SDT0.Date", S32, 1),
        ("V11:3", "V11/03", BIT, 1),
        ("V11/3", "V11/03", BIT, 1),
        (" V0011/03 ", "V11/03", BIT, 1),
        ("D12:31", "D12/31", BIT, 1),
        ("DLV2000:7", "DLV2000/07(07)", BIT, 1),
        ("DLV2000:8", "DLV2000/08(10)", BIT, 1),
        ("DLV2000:10", "DLV2000/10(12)", BIT, 1),
        ("DLV2000:15", "DLV2000/15(17)", BIT, 1),
        ("DLX017", "DLX17", BIT, 1),
        ("SS1", "SS1", TEXT, 64),
        ("SL1", "SL1", TEXT, 128),
        ("LastERR0", "LastERR0", TEXT, 128),
    ],
)
def test_an_address_decides_the_type_and_the_length(
    address: str, text: str, data_type: TagDataType, count: int
) -> None:
    assert LINE.tag("A", address) == Tag("A", data_type, text, LINE, count)


def test_the_user_can_pass_another_type_or_length() -> None:
    assert LINE.tag("A", "V10", "Signed_int_16").data_type == S16
    assert LINE.tag("A", "D10", T.UNSIGNED_INT_32).data_type == T.UNSIGNED_INT_32
    assert LINE.tag("A", "SS1", data_count=40).data_count == 40


@pytest.mark.parametrize(
    ("arguments", "options", "message"),
    [
        (("A", "T10"), {}, "Write one part of T10: T10.Done, T10.Zero, T10.Timing, T10.Reset"),
        (("A", "UDT2.Minute"), {}, "Write one part of UDT2: .*, UDT2.Minutes, UDT2.Second"),
        (
            ("A", "LineWord3"),
            {},
            "driver .* cannot reach a block that you added in Do-more Designer",
        ),
        (("A", "D11:R"), {}, r"'D11:R' is not an address .*V10/03 and T0.Done\.$"),
        (("A", "MC0"), {}, "MC0 is out of range"),
        (("A", "DLX8"), {}, "DLX8 has the digit 8 or 9, and the addresses of DLX are octal"),
        (("A", "DLV2000:17"), {}, "DLV2000 has the bits 0 to 15, not 17"),
        (("A", "DLV2000/10"), {}, r"Write DLV2000/10\(12\) or DLV2000/08\(10\)"),
        (("A", "V11:16"), {}, "V11 has the bits 0 to 15, not 16"),
        (("A", "T1.Acc:3"), {}, "C-more offers no bit of T1.Acc"),
        (("V10", "Batch"), {}, r'The name comes first: plc.tag\("Batch", "V10"\)'),
        (("A", "V10", "Floating_PT_32"), {}, "V10 is Unsigned_int_16 or Signed_int_16 or BCD"),
        (("A", "V10"), {"data_count": 2}, "data_count is only for a string, and V10 is none"),
        (("A", "SS1"), {"data_count": 15}, "an even number of characters from 2 to 128"),
        (("A", "SL1"), {"data_count": 256}, "an even number of characters from 2 to 128"),
        (("A", "V" * 9999), {}, "the address has 9999 characters"),
    ],
)
def test_a_wrong_tag_says_what_is_right(arguments: Any, options: Any, message: str) -> None:
    with pytest.raises(ValueError, match=f"Tag '{arguments[0]}': .*{message}"):
        LINE.tag(*arguments, **options)


def test_an_address_is_a_string() -> None:
    number: Any = 10
    with pytest.raises(TypeError, match="Pass a string, such as 'V10'"):
        LINE.tag("A", number)
    with pytest.raises(TypeError, match="Pass a string, such as 'LINE1_'"):
        LINE.read_tags(FIXTURE, number)


def test_only_a_do_more_on_ethernet() -> None:
    kind: Any = "do-more serial"
    with pytest.raises(ValueError, match='only the kind "do-more" of this PLC, which is on Ether'):
        Device(kind)
    wrong: list[Any] = ["domore", "Do-more", "do more"]
    for kind in wrong:
        with pytest.raises(ValueError, match='Did you mean "do-more"'):
            Device(kind)
    wrong = ["BRX", "brx ethernet"]
    for kind in wrong:
        with pytest.raises(ValueError, match='programs a BRX too. Pass "do-more"'):
            Device(kind)
    with pytest.raises(ValueError, match="station"):
        Device("do-more", station=2)
    assert Device(2510, "LINE") == Device("do-more", "LINE")
    with pytest.raises(ValueError, match=r'and for a Do-more read_tags\("line.csv"\)'):
        LINE.read_nicknames("nicknames.csv")


# The checks of the screens


def test_a_bit_has_an_address_in_common_with_its_word() -> None:
    word, bit = LINE.tag("A", "D5"), LINE.tag("B", "D5:31")
    assert shares_address(word, bit) and not same_address(word, bit)
    assert not shares_address(bit, LINE.tag("C", "D5:30"))
    assert not shares_address(word, LINE.tag("C", "V5"))
    assert not shares_address(LINE.tag("A", "T5.Done"), LINE.tag("B", "T5.Zero"))
    assert not shares_address(word, Device("do-more", "OTHER").tag("C", "D5"))
    # `tags.csv` can have the zeros that a user typed in C-more.
    assert same_address(word, replace(word, address="D005"))


def test_two_names_for_one_address_get_a_warning() -> None:
    tags = [LINE.tag("Word", "V5"), LINE.tag("Again", "V5"), LINE.tag("Bit", "V5:1")]
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always", LayoutWarning)
        with panel(PANEL_7IN, tags=tags), screen(1, "Main"), row():
            numeric_display("Word", tag="Word")
            numeric_display("Again", tag="Again")
            lamp("Bit", tag="Bit")
    texts = whole_texts(seen)
    assert len([text for text in texts if "have the same address" in text]) == 1
    assert any("'Word' and 'Again' have the same address, V5" in text for text in texts)


@pytest.mark.parametrize("address", ["T1.Done", "CT1.Reset"])
def test_a_button_cannot_write_a_read_only_bit(address: str) -> None:
    tag = LINE.tag("Go", address)
    with pytest.raises(ValueError, match=rf"The address {address} is read-only in C-more\."):
        with panel(PANEL_7IN, tags=[tag]), screen(1, "Main"), row():
            button("Go", tag="Go")
    with panel(PANEL_7IN, tags=[tag]), screen(1, "Main"), row():
        lamp("Go", tag="Go")


@pytest.mark.parametrize("address", ["C1", "X1", "ST1", "MI1", "V5/3"])
def test_a_button_writes_the_other_bits(address: str) -> None:
    with panel(PANEL_7IN, tags=[LINE.tag("Go", address)]), screen(1, "Main"), row():
        button("Go", tag="Go")


@pytest.mark.parametrize(("address", "writes"), [("SDT0.Hour", False), ("UDT0.Hour", True), ("T1.Acc", True)])  # fmt: skip
def test_an_entry_field_and_a_read_only_number(address: str, writes: bool) -> None:
    tag = LINE.tag("Level", address)

    def write() -> None:
        with panel(PANEL_7IN, tags=[tag]), screen(1, "Main"), row():
            numeric_entry("Level", tag="Level", limits=(0, 9))

    if writes:
        return write()
    with pytest.raises(ValueError, match="SDT0.Hour is read-only in C-more"):
        write()


# The files


@windows
@pytest.mark.parametrize(("program", "option"), [("ea9", 2), ("micro", 10)])
def test_the_settings_of_a_new_do_more(program: str, option: int) -> None:
    """These are the settings that the three programs give a new Do-more, where they differ from a new CLICK."""
    rows = (micro if program == "micro" else project)._new_plcs()
    found = rows[2510]
    settings = {
        "Maker": "M25",
        "Port": 5,
        "PLCPort": "28784",
        "StationNumber": 0,
        "DataTimeout": 10,
        "LocalPortNo": 9600,
        "OptionValue1": option,
        "OptionValue6": 1,
    }
    assert {name: found[name] for name in settings} == settings


@windows
@pytest.mark.parametrize("suffix", [".eap9", ".mgp"])
def test_a_file_with_the_tags_comes_back(tmp_path: Path, suffix: str) -> None:
    is_micro = suffix == ".mgp"
    # The names are in capitals, because C-more Micro writes them so.
    tags = [replace(t, tag_name=t.tag_name.upper()) for t in LINE.read_tags(FIXTURE)]
    path, again = tmp_path / f"a{suffix}", tmp_path / f"b{suffix}"
    for number, file in enumerate((path, again), 1):
        with panel(PANEL_EA3_4IN if is_micro else PANEL_7IN, tags=tags) as hmi:
            with screen(number, "Main"), row():
                lamp("Run", tag="PUMP_RUN")
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always", LayoutWarning)
            (write_micro if is_micro else write_ea9)(
                file, hmi, workspace=path if number == 2 else None
            )
        if is_micro:
            (warning,) = seen
            assert "'RECIPE_NAME' (64), 'LONG_MESSAGE' (128)" in str(warning.message)
        else:
            assert not seen
    old, new = ((read_micro if is_micro else read_ea9)(file) for file in (path, again))
    assert (old.losses, new.losses) == ((), ())
    cells = [{n: t._origin.cells for n, t in each.tags.items() if t._origin} for each in (old, new)]
    expected = {n.upper(): cells for n, (_, cells, _) in EXPORT.items() if n[0] != "$"}
    if is_micro:
        del expected["RECIPE_NAME"], expected["LONG_MESSAGE"]
    assert cells == [expected, expected]


@windows
def test_a_micro_says_what_to_do_with_a_long_string(tmp_path: Path) -> None:
    tag = LINE.tag("NAME", "SS1")
    with panel(PANEL_EA3_4IN, tags=[tag]) as hmi, screen(1, "Main"), row():
        text_display("Name", tag="NAME", longest_text=8)
    with pytest.raises(ValueError) as caught:
        write_micro(tmp_path / "a.mgp", hmi)
    assert "at most 40 characters in C-more Micro" in str(caught.value)
    assert "dataclasses.replace(tag, data_count=40)" in str(caught.value)
    assert "Suite" not in str(caught.value)


def test_a_script_makes_the_tags_of_an_old_project() -> None:
    devices = [DeviceRow(1, INTERNAL_DEVICE, 0), DeviceRow(4, "LINE", 2510, {"Port": 5})]
    there = ProjectDevices("The project of line", False, {d.name: d for d in devices}, {})
    plc = Device("do-more", "LINE")
    tags = [
        plc.tag("Count", "V10"),
        plc.tag("Sign", "V11", "Signed_int_16"),
        plc.tag("Bit", "DLV2000:10"),
        plc.tag("Text", "SS1", data_count=20),
    ]
    known = {t.tag_name: replace(t, _origin=Origin(t, address_cells(t), there)) for t in tags}
    # `made_script` breaks the long lines like this.
    text = "\n".join(map(broken, tag_code(known, known, "OLD", ()).text.split("\n")))
    names: dict[str, Any] = {"Device": Device, "Tag": Tag, "replace": replace, "OLD": known}
    exec(text, names)
    assert names["tags"] == tags
    assert 'plc.tag("Count", "V10")' in text
    assert 'plc.tag("Text", "SS1", data_count=20)' in text


# The commands, with the fakes of the three programs


def _without_uses(bench: Bench) -> list[dict[str, Any]]:
    """Return the tags without `Ref`, which each program counts again before an undo."""
    return [{k: v for k, v in each.items() if k != "Ref"} for each in bench.db.tables["Tag"]]


@pytest.mark.parametrize("editor", [CM5, EA9, MICRO], ids=lambda e: e.product)
def test_the_tags_go_through_add_screens_push_and_undo(tmp_path: Path, editor: Editor) -> None:
    devices = [*DEVICES, plc_row(3, "LINE", 2510, "192.0.2.12", StationNumber=0, PLCPort="28784")]

    def change(tables: dict[str, Any]) -> None:
        tables["Device"] = [dict(each) for each in devices]

    bench = Bench(tmp_path, editor, change)
    # C-more Micro has names in capitals and strings of 40 characters.
    most, small = (40, str.upper) if editor == MICRO else (128, str)
    tags = [
        replace(t, tag_name=small(t.tag_name), data_count=min(t.data_count, most))
        for t in LINE.read_tags(FIXTURE, system_tags=True)
    ]
    ours = []
    for number, tag in enumerate(tags, 20):
        cells = address_cells(tag)
        at: dict[str, Any] = {"Bit": cells.bit, "Flag": cells.flag, "count": tag.data_count}
        kind = [*map(str, T)].index(tag.data_type)
        ours.append(_tag(number, 3, tag.tag_name, kind, cells.memory, cells.address, **at))
    before = _without_uses(bench)
    counts = {"add": 0, "waiting": 0, "unchanged": 0, "conflicts": 0}
    for step in ("add", "waiting", "unchanged"):
        result, text = bench.add(File(ours, devices))
        assert result["counts"]["tags"] == {**counts, step: len(ours)}, text
        assert result["notes"] == []
        if step == "waiting":
            bench.push()
    held = read_tags_csv(bench.tags_file)
    plc = Device("do-more", "LINE")
    assert [held[tag.tag_name] for tag in tags] == [replace(tag, device=plc) for tag in tags]
    columns = ("DataType", "MemoryType", "Address", "Bit", "Flag", "DataCount")
    stored = {each["TagName"]: tuple(each[c] for c in columns) for each in bench.db.tables["Tag"]}
    for name, (data_type, cells, count) in EXPORT.items():
        wanted = (cells.memory, cells.address, cells.bit, cells.flag, min(count, most))
        assert stored[small(name)] == (list(T).index(data_type), *wanted)
    code, text = bench.run("undo", "DIR")
    assert code == EXIT_OK, text
    assert _without_uses(bench) == before


def test_a_new_do_more_has_a_port_and_a_station_that_nobody_typed(tmp_path: Path) -> None:
    """A file has the PLC port 28784 and the station 0 also if the user typed none."""

    def line(port: str) -> list[dict[str, Any]]:
        rows = [*DEVICES, plc_row(3, "LINE", 2510, "192.0.2.12", StationNumber=0)]
        return [{**each, "PLCPort": port if each["DeviceID"] == 3 else ""} for each in rows]

    def change(tables: dict[str, Any]) -> None:
        tables["Device"] = line("28785")
        tables["Tag"].append(_tag(30, 3, "COUNT", 2, "V", "10"))

    count = _tag(30, 3, "COUNT", 2, "V", "10")
    bench = Bench(tmp_path, EA9, change)
    result, _ = bench.add(File([count], line("28784")))
    assert result["ready"]
    (note,) = result["notes"]
    assert "LINE has the PLC port 28785 in the project, and C-more keeps it." in note
    # Someone typed the other port.
    result, _ = bench.add(File([count], line("502")))
    assert "the PLC port 502 in the file" in result["conflicts"][0]["reason"]
