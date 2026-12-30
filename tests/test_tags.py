from __future__ import annotations

import re
from dataclasses import asdict, fields, replace
from pathlib import Path

import pytest

from pycmore.tags import (
    TAG_COLUMNS,
    Cells,
    Device,
    Origin,
    Tag,
    TagDataType,
    format_tags_csv,
    read_tags_csv,
    write_tags_csv,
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
        device=Device("click"),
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


def _bytes(tags: list[Tag]) -> bytes:
    return format_tags_csv(tags).encode("cp1252")


def test_field_mapping_of_every_column() -> None:
    tags = read_tags_csv(ALL)
    assert list(tags.values()) == EXPECTED_ALL
    assert list(tags) == [t.tag_name for t in EXPECTED_ALL]


def test_each_column_reaches_its_own_field() -> None:
    by_name = read_tags_csv(ALL)
    tag = by_name["Recipe Name"]
    assert tag.device == Device("click", "DEV001")
    assert tag.tag_name == "Recipe Name"
    assert tag.data_type is TagDataType.ASCII_STRING
    assert tag.data_count == 6
    assert tag.retentive is False
    assert tag.address == "TXT16"
    assert (tag.array_start, tag.array_end) == (0, 0)
    internal = by_name["Int Float"]
    assert internal.is_internal
    assert internal.device is None
    assert internal.retentive is True
    assert internal.address == ""


def test_unused_tags_export_is_a_subset() -> None:
    used = read_tags_csv(USED)
    assert list(used) == [
        "Int Bit",
        "Run, Lamp",
        'Bit "Q"',
        "Timer Done",
        "Speed SP",
        "Total Count",
        "Recipe Name",
    ]
    by_name = {t.tag_name: t for t in EXPECTED_ALL}
    assert all(by_name[name] == t for name, t in used.items())


def test_header_only_export_has_no_tags() -> None:
    assert read_tags_csv(BASE) == {}


@pytest.mark.parametrize("path", [ALL, USED, BASE], ids=lambda p: p.name)
def test_format_reproduces_the_fixture_bytes(path: Path) -> None:
    assert format_tags_csv(read_tags_csv(path)).encode("cp1252") == path.read_bytes()


def test_format_of_the_expected_tags_reproduces_the_fixture() -> None:
    assert _bytes(EXPECTED_ALL) == ALL.read_bytes()


def test_format_returns_text() -> None:
    text = format_tags_csv(EXPECTED_ALL)
    assert isinstance(text, str)
    assert "Température" in text


def test_write_then_read_gives_back_the_tags(tmp_path: Path) -> None:
    out = tmp_path / "tags.CSV"
    assert write_tags_csv(out, EXPECTED_ALL) == len(EXPECTED_ALL)
    assert out.read_bytes() == ALL.read_bytes()
    assert list(read_tags_csv(out).values()) == EXPECTED_ALL


def test_write_accepts_the_dict_that_read_returns(tmp_path: Path) -> None:
    out = tmp_path / "tags.CSV"
    assert write_tags_csv(str(out), read_tags_csv(ALL)) == len(EXPECTED_ALL)
    assert out.read_bytes() == ALL.read_bytes()


def test_header_matches_the_columns() -> None:
    first = BASE.read_bytes().decode("cp1252")
    assert first == '"' + '","'.join(TAG_COLUMNS) + '"\r\n'


def test_candidate_round_trips_through_the_file(tmp_path: Path) -> None:
    candidate = build_candidate_tags()
    out = tmp_path / "candidate.CSV"
    write_tags_csv(out, candidate)
    assert list(read_tags_csv(out).values()) == candidate


def test_candidate_has_cases_no_fixture_holds() -> None:
    candidate = build_candidate_tags()
    fixture_names = {t.tag_name for t in EXPECTED_ALL}
    assert not fixture_names & {t.tag_name for t in candidate}
    assert {t.data_type for t in candidate} == set(TagDataType)
    names = [t.tag_name for t in candidate]
    assert len(set(names)) == len(names)
    assert max(len(n) for n in names) == 32
    texts = [t.data_count for t in candidate if t.data_type == "Ascii_String"]
    assert (min(texts), max(texts)) == (2, 128)
    assert any("," in n for n in names)
    assert any('"' in n for n in names)
    assert any(n.isdigit() and n.startswith("0") for n in names)
    assert any(not n.isascii() for n in names)
    assert any(t.is_internal and t.retentive for t in candidate)
    text = format_tags_csv(candidate)
    assert text.endswith("\r\n")
    assert "\r\n" not in text.replace("\r\n", "")
    assert "\n" not in text.replace("\r\n", "")


def test_format_rejects_a_character_cp1252_lacks() -> None:
    with pytest.raises(ValueError, match="Tag 'Zeit ☃'"):
        format_tags_csv([Tag("Zeit ☃", "Discrete")])


def test_write_does_not_create_a_file_when_format_fails(tmp_path: Path) -> None:
    out = tmp_path / "bad.CSV"
    with pytest.raises(ValueError):
        write_tags_csv(out, [Tag("☃", "Discrete")])
    assert not out.exists()


def test_writers_reject_a_repeated_tag_name(tmp_path: Path) -> None:
    tags = [Tag("A", "Discrete"), Tag("A", "Signed_int_16")]
    with pytest.raises(ValueError, match="Two Tag records have the tag name 'A'"):
        format_tags_csv(tags)
    out = tmp_path / "dup.CSV"
    with pytest.raises(ValueError, match="tag name 'A'"):
        write_tags_csv(out, tags)
    assert not out.exists()


def test_writers_reject_a_mapping_key_that_is_not_the_tag_name() -> None:
    with pytest.raises(ValueError, match="under the key 'B'"):
        format_tags_csv({"B": Tag("A", "Discrete")})


def test_writers_reject_an_item_that_is_not_a_tag() -> None:
    with pytest.raises(TypeError, match="Expected a Tag"):
        format_tags_csv(["A"])  # ty: ignore[invalid-argument-type]


def test_writers_reject_a_tag_alone_and_a_path() -> None:
    for tags in (Tag("A", "Discrete"), "tags.csv", None):
        with pytest.raises(TypeError, match="^Expected a list of Tag records, got "):
            format_tags_csv(tags)  # ty: ignore[invalid-argument-type]


def test_tag_accepts_the_enum_or_its_text() -> None:
    assert Tag("A", TagDataType.DISCRETE) == Tag("A", "Discrete")
    assert Tag("A", "Discrete").data_type is TagDataType.DISCRETE


def test_tag_rejects_an_unknown_data_type_and_lists_the_known_ones() -> None:
    with pytest.raises(ValueError, match="'Bit'.*Discrete, Signed_int_16"):
        Tag("A", "Bit")


@pytest.mark.parametrize(
    ("field", "value"),
    [("tag_name", 1), ("address", None), ("data_count", True), ("retentive", 1)],
)
def test_tag_checks_field_types(field: str, value: object) -> None:
    fields: dict[str, object] = {"tag_name": "A", "data_type": "Discrete", field: value}
    with pytest.raises(TypeError, match=field):
        Tag(**fields)  # ty: ignore[invalid-argument-type]


def test_read_rejects_a_foreign_header(tmp_path: Path) -> None:
    path = tmp_path / "x.CSV"
    path.write_bytes(b'"Address","Data Type"\r\n')
    with pytest.raises(ValueError, match="header"):
        read_tags_csv(path)


def test_read_names_the_line_of_a_bad_row(tmp_path: Path) -> None:
    head = '"' + '","'.join(TAG_COLUMNS) + '"\r\n'
    path = tmp_path / "x.CSV"
    path.write_bytes((head + '0,"<INTERNAL>","A","Discrete",1,2,"",0,0\r\n').encode())
    with pytest.raises(ValueError, match=r"x\.CSV line 2: Retentive '2'"):
        read_tags_csv(path)
    path.write_bytes((head + '0,"<INTERNAL>","A"\r\n').encode())
    with pytest.raises(ValueError, match=r"line 2: expected 9 cells"):
        read_tags_csv(path)
    path.write_bytes((head + 'x,"<INTERNAL>","A","Discrete",1,0,"",0,0\r\n').encode())
    with pytest.raises(ValueError, match=r"ProtocolID 'x'"):
        read_tags_csv(path)
    path.write_bytes((head + '0,"<INTERNAL>","A","Bit",1,0,"",0,0\r\n').encode())
    with pytest.raises(ValueError, match=r"x\.CSV line 2: Tag 'A': data_type is 'Bit'"):
        read_tags_csv(path)


def test_read_rejects_a_repeated_tag_name(tmp_path: Path) -> None:
    head = '"' + '","'.join(TAG_COLUMNS) + '"\r\n'
    row = '0,"<INTERNAL>","A","Discrete",1,0,"",0,0\r\n'
    path = tmp_path / "x.CSV"
    path.write_bytes((head + row + row).encode())
    with pytest.raises(ValueError, match=r"x\.CSV line 3: the tag name 'A' is on an earlier line"):
        read_tags_csv(path)


def test_read_rejects_bytes_cp1252_lacks(tmp_path: Path) -> None:
    path = tmp_path / "x.CSV"
    path.write_bytes(b"\x81")
    with pytest.raises(ValueError, match="cp1252"):
        read_tags_csv(path)


@pytest.mark.parametrize("text", ["a\nb", "a\rb"])
def test_format_rejects_a_line_break(text: str) -> None:
    with pytest.raises(ValueError, match="line break"):
        format_tags_csv([Tag(text, "Discrete")])
    with pytest.raises(ValueError, match="line break"):
        format_tags_csv([Tag("T", "Discrete", text, Device("click"))])


@pytest.mark.parametrize("bad", ["\0", "\x08", "\x1b", "\x7f"])
@pytest.mark.parametrize("check_limits", [True, False])
def test_the_writers_refuse_a_control_character(
    tmp_path: Path, bad: str, check_limits: bool
) -> None:
    text = f"a{bad}b"
    path = tmp_path / "tags.csv"
    for tag, what in (
        (Tag(text, "Discrete"), "its name"),
        (Tag("Tag", "Discrete", text, Device("click")), "its address"),
        (Tag("Tag", "Discrete", "C1", Device(111, text)), "the name of its PLC"),
    ):
        words = f"{what} is not valid. It has a control character (U+{ord(bad):04X}). Remove it."
        with pytest.raises(ValueError, match=re.escape(words)) as error:
            format_tags_csv([tag], check_limits=check_limits)
        assert str(error.value).startswith(f"Tag {tag.tag_name!r}: ")
        with pytest.raises(ValueError, match=re.escape(words)):
            write_tags_csv(path, [tag], check_limits=check_limits)
    assert not path.exists()


def test_replace_keeps_the_project_of_a_tag_and_asdict_leaves_it_out() -> None:
    tag = Device("click").tag("Run", "C1")
    read = replace(tag, _origin=Origin(tag, Cells("C", "1"), object()))
    assert replace(read, address="C2")._origin is read._origin
    assert asdict(read) == asdict(tag)
    assert "_origin" not in {item.name for item in fields(Tag)}
    assert (read, repr(read), hash(read)) == (tag, repr(tag), hash(tag))


def test_read_says_when_a_line_is_blank(tmp_path: Path) -> None:
    head = '"' + '","'.join(TAG_COLUMNS) + '"\r\n'
    path = tmp_path / "x.CSV"
    path.write_bytes((head + "\r\n").encode())
    with pytest.raises(ValueError, match=r"line 2: the line is blank"):
        read_tags_csv(path)


def test_read_removes_the_mark_that_c_more_micro_puts_before_a_modbus_address(
    tmp_path: Path,
) -> None:
    header = ",".join(TAG_COLUMNS)
    path = tmp_path / "tags.CSV"
    path.write_bytes(f'{header}\r\n211,DEV001,"BIT",Discrete,1,False,\'40001/03,0,0\r\n'.encode())
    assert read_tags_csv(path)["BIT"].address == "40001/03"
