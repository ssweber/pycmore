from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pyclickplc = pytest.importorskip("pyclickplc")

from pycmore._clicks import PRESET_TYPES  # noqa: E402
from pycmore.tags import Device, Tag, TagDataType, format_tags_csv, read_tags_csv, write_tags_csv  # noqa: E402

from .click_candidates import build_candidate_records  # noqa: E402

GO_NO_GO = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "go-no-go"
NICKNAMES = GO_NO_GO / "q2_click_nicknames.csv"
FULL_EXPORT = Path(__file__).parent / "fixtures" / "click" / "NicknameExportTxtSpecials.csv"
AFTER = GO_NO_GO / "q2_tags_after.CSV"
PLC = Device("click")


def _plc(name: str, data_type: str, address: str, count: int = 1) -> Tag:
    return Tag(name, data_type, address, PLC, count)


# The values come from the table in go-no-go/README.md, Q2, and from q2_tags_after.CSV. Each
# row differs from the others in nickname, data type and address, so a mapping that swaps
# two columns fails.
Q2_TAGS = [
    _plc("X001_LBL", "Discrete", "X001"),
    _plc("Y001_LBL", "Discrete", "Y001"),
    _plc("BIT_01", "Discrete", "C1"),
    _plc("TMR_01", "Discrete", "T1"),
    _plc("NUM_01", "Signed_int_16", "DS1"),
    _plc("NUM_02", "Signed_int_32", "DD1"),
    _plc("REAL_01", "Floating_PT_32", "DF1"),
    _plc("TEXT_01", "Ascii_String", "TXT1", 40),
]


def test_fixture_field_mapping() -> None:
    assert PLC.read_nicknames(NICKNAMES) == Q2_TAGS


def test_matches_what_cmore_exported() -> None:
    tags = PLC.read_nicknames(NICKNAMES)
    assert tags == list(read_tags_csv(AFTER).values())
    assert format_tags_csv(tags).encode("cp1252") == AFTER.read_bytes()


def test_every_fixture_bank_is_covered() -> None:
    banks = {record.memory_type for record in pyclickplc.read_csv(NICKNAMES).values()}
    assert banks == set(PRESET_TYPES)


def test_retentive_comment_and_initial_value_are_dropped() -> None:
    record = pyclickplc.AddressRecord.from_address(
        "DS5", nickname="Kept", comment="gone", initial_value="7", retentive=True
    )
    (tag,) = PLC.read_nicknames([record])
    assert tag == _plc("Kept", "Signed_int_16", "DS5")
    assert tag.retentive is False


def test_accepts_a_record_map_and_orders_by_bank_then_address() -> None:
    records = [
        pyclickplc.AddressRecord.from_address(a, nickname=a.lower())
        for a in ("TXT2", "DS10", "DS2", "C3", "X010", "X002")
    ]
    records_map = pyclickplc.AddressRecordMap({r.address + i: r for i, r in enumerate(records)})
    expected = ["X002", "X010", "C3", "DS2", "DS10", "TXT2"]
    assert [t.address for t in PLC.read_nicknames(records_map)] == expected
    assert [t.address for t in PLC.read_nicknames(records)] == expected


def test_skips_a_record_without_a_nickname() -> None:
    records = [
        pyclickplc.AddressRecord.from_address("C1", comment="only a comment"),
        pyclickplc.AddressRecord.from_address("C2", nickname="Named"),
    ]
    assert [t.tag_name for t in PLC.read_nicknames(records)] == ["Named"]


@pytest.mark.parametrize("address", ["CT1", "SC1", "DH1", "XD0", "YD1", "TD1", "CTD1", "SD1"])
def test_raises_for_a_bank_that_no_file_shows(address: str) -> None:
    record = pyclickplc.AddressRecord.from_address(address, nickname="Nick")
    with pytest.raises(ValueError, match=address):
        PLC.read_nicknames([record])
    with pytest.raises(ValueError, match=address):
        PLC.tag("Nick", address)


def test_an_unshown_bank_without_a_nickname_is_not_an_error() -> None:
    assert PLC.read_nicknames([pyclickplc.AddressRecord.from_address("SC1", comment="c")]) == []


def test_a_full_click_export_gives_the_tags_of_the_user() -> None:
    records = pyclickplc.read_csv(FULL_EXPORT)
    system = [r for r in records.values() if r.memory_type in ("SC", "SD") and r.nickname]
    assert len(system) == 357
    tags = PLC.read_nicknames(records)
    assert len(tags) == 15
    assert {t.tag_name for t in tags} == {
        r.nickname for r in records.values() if r.nickname and r not in system
    }


def test_an_old_system_nickname_of_click_is_skipped() -> None:
    catalog = pyclickplc.AUTOMATIONDIRECT_SYSTEM_NICKNAMES
    old = [
        pyclickplc.AddressRecord.from_address(f"{bank}{number}", nickname=name)
        for (bank, number), guidance in catalog.items()
        for name in guidance.repair_from
    ]
    assert old
    assert PLC.read_nicknames(old) == []


@pytest.mark.parametrize(
    ("address", "nickname"), [("SC1", "My Bit"), ("SC2", "_Always_ON"), ("SD160", "_Always_ON")]
)
def test_any_other_nickname_at_a_system_address_raises(address: str, nickname: str) -> None:
    record = pyclickplc.AddressRecord.from_address(address, nickname=nickname)
    with pytest.raises(ValueError, match=address[:2]):
        PLC.read_nicknames([record])


def test_a_nickname_without_a_tag_says_what_to_do() -> None:
    record = pyclickplc.AddressRecord.from_address("CT1", nickname="Parts")
    with pytest.raises(ValueError, match=r"Nickname 'Parts': CT1 is in bank CT") as caught:
        PLC.read_nicknames([record])
    assert str(caught.value).endswith('plc.tag("Parts", "CT1", "Discrete").')
    with pytest.raises(ValueError, match=r'plc\.tag\("L1_Parts", "CT1", "Discrete"\)\.$'):
        PLC.read_nicknames([record], prefix="L1_")


def test_two_clicks_can_run_the_same_program() -> None:
    first = Device("click", "LINE1").read_nicknames(NICKNAMES, prefix="L1_")
    second = Device("click serial", "LINE2").read_nicknames(NICKNAMES, prefix="L2_")
    assert [tag.tag_name for tag in second] == [f"L2_{tag.tag_name}" for tag in Q2_TAGS]
    assert {tag.device for tag in second} == {Device("click serial", "LINE2")}
    rows = format_tags_csv([*first, *second]).split("\r\n")
    assert rows[1].startswith('113,"LINE1","L1_X001_LBL"')
    assert rows[9].startswith('107,"LINE2","L2_X001_LBL"')


@pytest.mark.parametrize(
    ("address", "display", "data_type", "count"),
    [
        ("x1", "X001", TagDataType.DISCRETE, 1),
        ("Y001", "Y001", TagDataType.DISCRETE, 1),
        ("c12", "C12", TagDataType.DISCRETE, 1),
        ("T5", "T5", TagDataType.DISCRETE, 1),
        ("ds07", "DS7", TagDataType.SIGNED_INT_16, 1),
        ("DD2", "DD2", TagDataType.SIGNED_INT_32, 1),
        ("DF3", "DF3", TagDataType.FLOATING_PT_32, 1),
        ("txt4", "TXT4", TagDataType.ASCII_STRING, 40),
    ],
)
def test_click_tag_builds_the_tag_of_one_address(
    address: str, display: str, data_type: TagDataType, count: int
) -> None:
    tag = PLC.tag("Name", address)
    assert tag == Tag("Name", data_type, display, PLC, count)


def test_click_tag_matches_the_tags_of_the_q2_import() -> None:
    assert [PLC.tag(t.tag_name, t.address) for t in Q2_TAGS] == Q2_TAGS


def test_click_tag_rejects_an_address_that_is_not_a_click_address() -> None:
    with pytest.raises(ValueError, match="'Q1' is not a CLICK address, such as C1 or DS100"):
        PLC.tag("Name", "Q1")
    with pytest.raises(ValueError, match=r'The name comes first: plc.tag\("Run", "Y1"\)\.'):
        PLC.tag("Y1", "Run")
    with pytest.raises(ValueError, match="C2001"):
        PLC.tag("Name", "C2001")
    with pytest.raises(TypeError, match="address is 5. Pass a string"):
        PLC.tag("Name", 5)  # ty: ignore


def test_a_counter_bit_needs_a_data_type() -> None:
    with pytest.raises(ValueError, match='CT1 is in bank CT.* Pass data_type="Discrete"'):
        PLC.tag("Full", "CT1")
    assert PLC.tag("Full", "ct1", "Discrete") == _plc("Full", "Discrete", "CT1")
    with pytest.raises(ValueError, match="a DS address holds"):
        PLC.tag("Speed", "DS1", "Discrete")


# The PLC


def test_the_repr_of_a_device_is_the_call() -> None:
    for plc in (
        Device("click", ip="192.0.2.10"),
        Device("click serial", "PRESS", station=3),
        Device(111, "OTHER"),
    ):
        assert eval(repr(plc)) == plc  # noqa: S307


def test_the_number_of_a_click_driver_is_its_kind() -> None:
    assert Device(113) == Device("click")
    assert Device(107) == Device("click serial")
    assert (Device("click").protocol, Device("click serial").protocol) == (113, 107)


@pytest.mark.parametrize(
    ("arguments", "options", "message"),
    [
        (("PRESS", "click"), {}, r'The kind comes first: Device\("click", "PRESS"\)'),
        (("clik",), {}, r'Did you mean "click"\?'),
        (("click ethernet",), {}, r'Did you mean "click"\?'),
        (("CLICK Serail",), {}, r'Did you mean "click serial"\?'),
        (("click",), {"ip": "192.0.2"}, "four numbers from 0 to 255"),
        (("click",), {"station": 3}, "station"),
        (("click serial",), {"ip": "192.0.2.10"}, "ip"),
        (("click", ""), {}, "name"),
        (("click", "<INTERNAL>"), {}, "name"),
    ],
)
def test_a_wrong_device_is_refused(arguments: tuple, options: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Device(*arguments, **options)


def test_only_a_click_makes_tags() -> None:
    for call in (lambda: Device(111).tag("A", "V1"), lambda: Device(111).read_nicknames([])):
        with pytest.raises(ValueError, match="works only for a CLICK.* from your project"):
            call()


def test_an_address_needs_a_plc() -> None:
    with pytest.raises(ValueError, match="has the address 'C1', but no PLC"):
        Tag("Run", "Discrete", "C1")


def test_two_plcs_with_one_name_are_refused() -> None:
    tags = [Device("click", "A").tag("One", "C1"), Device("click serial", "a").tag("Two", "C1")]
    with pytest.raises(ValueError, match="Two PLCs have the name"):
        format_tags_csv(tags)
    # A tag without the address of its PLC can be of the same PLC.
    tags[1] = Device("click", "A", ip="192.0.2.10").tag("Two", "C1")
    assert '113,"A","Two"' in format_tags_csv(tags)
    tags[0] = Device("click", "A", ip="192.0.2.20").tag("One", "C1")
    with pytest.raises(ValueError, match="use the same Device for all its tags") as caught:
        format_tags_csv(tags)
    assert str(caught.value).endswith('such as Device("click", "OTHER", ip="192.0.2.10").')


@pytest.mark.parametrize("name", ["PRESS_LINE1", "PRESS "])
def test_a_plc_name_that_a_project_cannot_have_is_refused(tmp_path: Path, name: str) -> None:
    tags = [Device("click", name).tag("Run", "C1")]
    with pytest.raises(ValueError, match="1 to 8 letters, digits or _.* check_limits=False"):
        write_tags_csv(tmp_path / "tags.csv", tags)
    assert write_tags_csv(tmp_path / "tags.csv", tags, check_limits=False) == 1
    # C-more has the PLC of another kind already.
    assert format_tags_csv([Tag("Level", "Signed_int_16", "V1", Device(111, name))])


def test_two_tags_with_one_name_on_two_plcs_are_refused() -> None:
    tags = [Device("click", name).tag("Run", "C1") for name in ("L1", "L2")]
    with pytest.raises(ValueError, match=r"one of L1 and one of L2.* prefix="):
        format_tags_csv(tags)


def test_candidate_maps_and_writes(tmp_path: Path) -> None:
    records = build_candidate_records()
    tags = PLC.read_nicknames(records)
    assert len(tags) == len(records)
    assert {t.tag_name for t in tags} == {r.nickname for r in records}
    assert {t.retentive for t in tags} == {False}
    path = tmp_path / "tags.csv"
    path.write_bytes(format_tags_csv(tags).encode("cp1252"))
    assert list(read_tags_csv(path).values()) == tags


def test_candidate_nickname_file_is_written_by_pyclickplc() -> None:
    records = build_candidate_records()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "nicknames.csv"
        assert pyclickplc.write_csv(path, records) == len(records)
        read_back = pyclickplc.read_csv(path)
    assert {r.nickname for r in read_back.values()} == {r.nickname for r in records}
