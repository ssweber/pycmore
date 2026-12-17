from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pyclickplc = pytest.importorskip("pyclickplc")

from pycmore.click import _DATA_TYPES, tags_from_nicknames  # noqa: E402
from pycmore.tags import Tag, format_tag_csv, read_tag_csv  # noqa: E402

from .click_candidates import build_candidate_records  # noqa: E402

GO_NO_GO = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "go-no-go"
NICKNAMES = GO_NO_GO / "q2_click_nicknames.csv"
AFTER = GO_NO_GO / "q2_tags_after.CSV"


def _plc(name: str, data_type: str, address: str, count: int = 1) -> Tag:
    return Tag(name, data_type, address, "DEV001", 113, count)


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
    assert tags_from_nicknames(pyclickplc.read_csv(NICKNAMES)) == Q2_TAGS


def test_matches_what_cmore_exported() -> None:
    tags = tags_from_nicknames(pyclickplc.read_csv(NICKNAMES))
    assert tags == read_tag_csv(AFTER)
    assert format_tag_csv(tags) == AFTER.read_bytes()


def test_every_fixture_bank_is_covered() -> None:
    banks = {record.memory_type for record in pyclickplc.read_csv(NICKNAMES).values()}
    assert banks == set(_DATA_TYPES)


def test_retentive_comment_and_initial_value_are_dropped() -> None:
    record = pyclickplc.AddressRecord.from_address(
        "DS5", nickname="Kept", comment="gone", initial_value="7", retentive=True
    )
    (tag,) = tags_from_nicknames([record])
    assert tag == _plc("Kept", "Signed_int_16", "DS5")
    assert tag.retentive is False


def test_accepts_a_record_map_and_orders_by_bank_then_address() -> None:
    records = [
        pyclickplc.AddressRecord.from_address(a, nickname=a.lower())
        for a in ("TXT2", "DS10", "DS2", "C3", "X010", "X002")
    ]
    records_map = pyclickplc.AddressRecordMap({r.address + i: r for i, r in enumerate(records)})
    expected = ["X002", "X010", "C3", "DS2", "DS10", "TXT2"]
    assert [t.address for t in tags_from_nicknames(records_map)] == expected
    assert [t.address for t in tags_from_nicknames(records)] == expected


def test_skips_a_record_without_a_nickname() -> None:
    records = [
        pyclickplc.AddressRecord.from_address("C1", comment="only a comment"),
        pyclickplc.AddressRecord.from_address("C2", nickname="Named"),
    ]
    assert [t.tag_name for t in tags_from_nicknames(records)] == ["Named"]


@pytest.mark.parametrize("address", ["CT1", "SC1", "DH1", "XD0", "YD1", "TD1", "CTD1", "SD1"])
def test_raises_for_a_bank_that_no_file_shows(address: str) -> None:
    record = pyclickplc.AddressRecord.from_address(address, nickname="Nick")
    with pytest.raises(ValueError, match=address):
        tags_from_nicknames([record])


def test_an_unshown_bank_without_a_nickname_is_not_an_error() -> None:
    assert tags_from_nicknames([pyclickplc.AddressRecord.from_address("SC1", comment="c")]) == []


def test_candidate_maps_and_writes() -> None:
    records = build_candidate_records()
    tags = tags_from_nicknames(records)
    assert len(tags) == len(records)
    assert {t.tag_name for t in tags} == {r.nickname for r in records}
    assert {t.retentive for t in tags} == {False}
    data = format_tag_csv(tags)
    assert read_tag_csv_bytes(data) == tags


def read_tag_csv_bytes(data: bytes) -> list[Tag]:
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "tags.csv"
        path.write_bytes(data)
        return read_tag_csv(path)


def test_candidate_nickname_file_is_written_by_pyclickplc() -> None:
    records = build_candidate_records()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "nicknames.csv"
        assert pyclickplc.write_csv(path, records) == len(records)
        read_back = pyclickplc.read_csv(path)
    assert {r.nickname for r in read_back.values()} == {r.nickname for r in records}
