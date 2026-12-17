from __future__ import annotations

from pathlib import Path

import pytest

from pycmore.tags import (
    DATA_TYPES,
    INTERNAL_DEVICE,
    TAG_COLUMNS,
    Tag,
    format_tag_csv,
    read_tag_csv,
    write_tag_csv,
)

from .tag_candidates import build_candidate_tags

FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
ALL = FIXTURES / "fixture_tags.CSV"
USED = FIXTURES / "fixture_tags_used.CSV"
BASE = FIXTURES / "base" / "base_T7W_tags.CSV"


def _plc(name: str, data_type: str, address: str, count: int = 1) -> Tag:
    return Tag(
        tag_name=name,
        data_type=data_type,
        address=address,
        device_name="DEV001",
        protocol_id=113,
        data_count=count,
    )


# The values come from the table in tests/fixtures/cmore/v9.03/README.md, in the order of the
# export: internal tags first. Most columns differ from each other in every row, so a reader
# that swaps two of them fails here. ArrayStart and ArrayEnd are 0 in every row, because
# C-more offers no arrays, so a swap of those two is not caught. ProtocolID and DeviceName
# come from the project's CLICK device (113, DEV001), not from the README table.
EXPECTED_ALL = [
    Tag("Int Bit", "Discrete", retentive=True),
    Tag("Int Signed16", "Signed_int_16"),
    Tag("Int Float", "Floating_PT_32", retentive=True),
    Tag("Int Text", "Ascii_String", data_count=12),
    _plc("Start PB", "Discrete", "X001"),
    _plc("Run, Lamp", "Discrete", "Y002"),
    _plc('Bit "Q"', "Discrete", "C3"),
    _plc("Timer Done", "Discrete", "T4"),
    _plc("Ctr Done", "Discrete", "CT5"),
    _plc("Speed SP", "Signed_int_16", "DS7"),
    _plc("Timer Acc", "Signed_int_16", "TD8"),
    _plc("Total Count", "Signed_int_32", "DD9"),
    _plc("Ctr Acc", "Signed_int_32", "CTD10"),
    _plc("Hex Word", "Unsigned_int_16", "DH11"),
    _plc("Batch U32", "Unsigned_int_32", "DD12"),
    _plc("BCD Word", "BCD_int_16", "DS13"),
    _plc("BCD Long", "BCD_int_32", "DD14"),
    _plc("Température", "Floating_PT_32", "DF15"),
    _plc("Recipe Name", "Ascii_String", "TXT16", count=6),
]


def test_field_mapping_of_every_column() -> None:
    tags = read_tag_csv(ALL)
    assert tags == EXPECTED_ALL


def test_each_column_reaches_its_own_field() -> None:
    by_name = {t.tag_name: t for t in read_tag_csv(ALL)}
    tag = by_name["Recipe Name"]
    assert tag.protocol_id == 113
    assert tag.device_name == "DEV001"
    assert tag.tag_name == "Recipe Name"
    assert tag.data_type == "Ascii_String"
    assert tag.data_count == 6
    assert tag.retentive is False
    assert tag.address == "TXT16"
    assert (tag.array_start, tag.array_end) == (0, 0)
    internal = by_name["Int Float"]
    assert internal.is_internal
    assert internal.device_name == INTERNAL_DEVICE
    assert internal.protocol_id == 0
    assert internal.retentive is True
    assert internal.address == ""


def test_unused_tags_export_is_a_subset() -> None:
    used = read_tag_csv(USED)
    assert [t.tag_name for t in used] == [
        "Int Bit",
        "Run, Lamp",
        'Bit "Q"',
        "Timer Done",
        "Speed SP",
        "Total Count",
        "Recipe Name",
    ]
    by_name = {t.tag_name: t for t in EXPECTED_ALL}
    assert all(by_name[t.tag_name] == t for t in used)


def test_header_only_export_has_no_tags() -> None:
    assert read_tag_csv(BASE) == []


@pytest.mark.parametrize("path", [ALL, USED, BASE], ids=lambda p: p.name)
def test_format_reproduces_the_fixture_bytes(path: Path) -> None:
    assert format_tag_csv(read_tag_csv(path)) == path.read_bytes()


def test_format_of_the_expected_tags_reproduces_the_fixture() -> None:
    assert format_tag_csv(EXPECTED_ALL) == ALL.read_bytes()


def test_write_then_read_gives_back_the_tags(tmp_path: Path) -> None:
    out = tmp_path / "tags.CSV"
    assert write_tag_csv(out, EXPECTED_ALL) == len(EXPECTED_ALL)
    assert out.read_bytes() == ALL.read_bytes()
    assert read_tag_csv(out) == EXPECTED_ALL


def test_header_matches_the_columns() -> None:
    first = BASE.read_bytes().decode("cp1252")
    assert first == '"' + '","'.join(TAG_COLUMNS) + '"\r\n'


def test_candidate_round_trips_through_the_file(tmp_path: Path) -> None:
    candidate = build_candidate_tags()
    out = tmp_path / "candidate.CSV"
    write_tag_csv(out, candidate)
    assert read_tag_csv(out) == candidate


def test_candidate_has_cases_no_fixture_holds() -> None:
    candidate = build_candidate_tags()
    fixture_names = {t.tag_name for t in EXPECTED_ALL}
    assert not fixture_names & {t.tag_name for t in candidate}
    assert {t.data_type for t in candidate} == set(DATA_TYPES)
    names = [t.tag_name for t in candidate]
    assert len(set(names)) == len(names)
    assert max(len(n) for n in names) == 32
    assert max(t.data_count for t in candidate) == 255
    assert any("," in n for n in names)
    assert any('"' in n for n in names)
    assert any(n.isdigit() and n.startswith("0") for n in names)
    assert any(not n.isascii() for n in names)
    assert any(t.is_internal and t.retentive for t in candidate)
    bytes_ = format_tag_csv(candidate)
    assert bytes_.endswith(b"\r\n")
    assert b"\r\n" not in bytes_.replace(b"\r\n", b"")


def test_format_rejects_a_character_cp1252_lacks() -> None:
    with pytest.raises(ValueError, match="Tag 'Zeit ☃'"):
        format_tag_csv([Tag("Zeit ☃", "Discrete")])


def test_write_does_not_create_a_file_when_format_fails(tmp_path: Path) -> None:
    out = tmp_path / "bad.CSV"
    with pytest.raises(ValueError):
        write_tag_csv(out, [Tag("☃", "Discrete")])
    assert not out.exists()


def test_read_rejects_a_foreign_header(tmp_path: Path) -> None:
    path = tmp_path / "x.CSV"
    path.write_bytes(b'"Address","Data Type"\r\n')
    with pytest.raises(ValueError, match="header"):
        read_tag_csv(path)


def test_read_names_the_line_of_a_bad_row(tmp_path: Path) -> None:
    head = '"' + '","'.join(TAG_COLUMNS) + '"\r\n'
    path = tmp_path / "x.CSV"
    path.write_bytes((head + '0,"<INTERNAL>","A","Discrete",1,2,"",0,0\r\n').encode())
    with pytest.raises(ValueError, match=r"x\.CSV line 2: Retentive '2'"):
        read_tag_csv(path)
    path.write_bytes((head + '0,"<INTERNAL>","A"\r\n').encode())
    with pytest.raises(ValueError, match=r"line 2: expected 9 cells"):
        read_tag_csv(path)
    path.write_bytes((head + 'x,"<INTERNAL>","A","Discrete",1,0,"",0,0\r\n').encode())
    with pytest.raises(ValueError, match=r"ProtocolID 'x'"):
        read_tag_csv(path)


def test_read_rejects_bytes_cp1252_lacks(tmp_path: Path) -> None:
    path = tmp_path / "x.CSV"
    path.write_bytes(b"\x81")
    with pytest.raises(ValueError, match="cp1252"):
        read_tag_csv(path)


@pytest.mark.parametrize("text", ["a\nb", "a\rb"])
def test_format_rejects_a_line_break(text: str) -> None:
    with pytest.raises(ValueError, match="line break"):
        format_tag_csv([Tag(text, "Discrete")])
    with pytest.raises(ValueError, match="line break"):
        format_tag_csv([Tag("T", "Discrete", address=text)])


def test_read_says_when_a_line_is_blank(tmp_path: Path) -> None:
    head = '"' + '","'.join(TAG_COLUMNS) + '"\r\n'
    path = tmp_path / "x.CSV"
    path.write_bytes((head + "\r\n").encode())
    with pytest.raises(ValueError, match=r"line 2: the line is blank"):
        read_tag_csv(path)
