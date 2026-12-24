"""Tests for `pycmore.language`."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pycmore import AlarmAction, Event, Message, SoundAction, TagTrigger, _xls
from pycmore.language import (
    ALARM_SCREEN,
    MESSAGE_BOX_SCREEN,
    MESSAGE_SCREEN,
    LanguageKey,
    LanguageRow,
    _rows,
    format_language_xls,
    read_language_xls,
    set_language_text,
    write_language_xls,
)

from .language_candidates import candidates

FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
FIXTURE = FIXTURES / "fixture_language.XLS"
ARRAYS = FIXTURES / "language-arrays" / "arrays_language.XLS"

DEFAULT_ON = ("On",) * 8
DEFAULT_OFF = ("Off",) * 8
LABEL = ("BUTTON/IND",) * 9


def _key(screen: str, name: str, prop: str, index: int | None = None) -> LanguageKey:
    return LanguageKey(screen, name, prop, index)


# Every row of the fixture, as the fixture README lists it. One entry per row, in file order.
EXPECTED: dict[LanguageKey, tuple[str, ...]] = {
    _key(ALARM_SCREEN, "1", "Text"): ("Pump fault", "Pumpenstörung", *[""] * 7),
    _key(ALARM_SCREEN, "2", "Text"): ("Speed out of range", "Drehzahl außerhalb", *[""] * 7),
    _key(ALARM_SCREEN, "3", "Text"): ("Timer done, no German text", *[""] * 8),
    _key(ALARM_SCREEN, "4", "Text"): (
        "Count inside window",
        "Zählerstand im Fenster",
        "Compteur dans la fenêtre",
        "Contador dentro de la ventana",
        "Conteggio nella finestra",
        "Teller binnen venster",
        "Contagem dentro da janela",
        "Räknare inom fönstret",
        "Licznik w oknie",
    ),
    _key(MESSAGE_SCREEN, "5", "Text"): (
        'Speed, "set": <!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal,'
        ' Justify=Leading Spaces, Use 1000 Separator=FALSE, Left Format="", Right Format="",'
        " Auto Check=FALSE, Total Digits=5, Fractional Digits=0)!> rpm",
        "Drehzahl größer als Soll",
        *[""] * 7,
    ),
    _key(MESSAGE_SCREEN, "8", "Text"): (
        "Tank level low, check valve",
        'Füllstand niedrig, "Ventil" prüfen',
        "Niveau bas, vérifier la vanne",
        "Nivel bajo, revise la válvula",
        "Livello basso, controllare valvola",
        "Laag niveau, klep controleren",
        "Nível baixo, verifique a válvula",
        "Låg nivå, kontrollera ventilen",
        "Niski poziom, sprawdź zawór",
    ),
    _key(MESSAGE_SCREEN, "12", "Text"): (
        '<!<String> (Tag Name="Recipe Name", ByteSwap=False)!>Only Language 1 has text',
        *[""] * 8,
    ),
    _key("Screen 1", "PB_Pump", "OnText"): ("Pump On", *DEFAULT_ON),
    _key("Screen 1", "PB_Pump", "OffText"): ("Pump Off", *DEFAULT_OFF),
    _key("Screen 1", "PB_Pump", "LabelText"): LABEL,
    _key("Screen 1", "PB_Fan", "OnText"): ("Fan Run", *DEFAULT_ON),
    _key("Screen 1", "PB_Fan", "OffText"): ("Fan Stop", *DEFAULT_OFF),
    _key("Screen 1", "PB_Fan", "LabelText"): LABEL,
    _key("Screen 1", "Lamp_Run", "OnText"): ("Running", *DEFAULT_ON),
    _key("Screen 1", "Lamp_Run", "OffText"): ("Idle", *DEFAULT_OFF),
    _key("Screen 1", "Lamp_Run", "LabelText"): LABEL,
    _key("Screen 1", "NE_Speed", "LabelText"): ("NUM ENT/DISPLAY",) * 9,
}


def test_field_mapping() -> None:
    rows = read_language_xls(FIXTURE)

    assert list(rows) == list(EXPECTED)
    for key, texts in EXPECTED.items():
        assert rows[key] == LanguageRow(key, texts)
        assert rows[key].key == key


def _nine(text: str) -> tuple[str, ...]:
    """Return the texts of a row of `arrays.cmpv` that pycmore wrote in nine languages."""
    return (text, *(f"{text} /{number}" for number in range(2, 10)))


def _selector(
    screen: str, name: str, texts: list[str], other: tuple[str, ...], label: str
) -> list[tuple[LanguageKey, tuple[str, ...]]]:
    """Return the rows of a selector. C-more has 32 texts for each state, also with 2 buttons."""
    rows = []
    for prop, word in (("OnTextArray", "On"), ("OffTextArray", "Off")):
        for index in range(32):
            unused = (f"{word} #{index + 1}",) * 9
            text = _nine(texts[index]) if index < len(texts) else unused
            rows.append((_key(screen, name, prop, index), text))
    rows += [(_key(screen, name, prop), other) for prop in ("OnText", "OffText")]
    return [*rows, (_key(screen, name, "LabelText"), _nine(label))]


def _array(
    screen: str, name: str, prop: str, *texts: tuple[str, ...]
) -> list[tuple[LanguageKey, tuple[str, ...]]]:
    return [(_key(screen, name, prop, index), text) for index, text in enumerate(texts)]


def _title(screen: str, title: str) -> list[tuple[LanguageKey, tuple[str, ...]]]:
    """Return the rows of the page and the title bar, which have a space, and of the title."""
    return [
        (_key(screen, "ST_Page", "Text"), (" ",) * 9),
        (_key(screen, "ST_TitleBar", "Text"), (" ",) * 9),
        (_key(screen, "ST_Title", "Text"), _nine(title)),
    ]


EMPTY = ("",) * 9

# Every row of `arrays_language.XLS`, in file order, for the project of `language_project.py`.
EXPECTED_ARRAYS = [
    *_title("Choices", "Choices"),
    *_selector("Choices", "SE_Mode", ["Slow", "Medium", "Fast"], ("Reset",) * 9, "Speed choice"),
    *_selector("Choices", "SE_Hand", ["By hand", "By itself"], _nine("Stopped"), "Hand or auto"),
    # The numbers of the states are -5, 0, 3 and 40.
    *_array(
        "Choices",
        "TD_Step",
        "EmbeddedDataArray",
        *map(_nine, ("Fault", "Waiting", "Filling", "Heating")),
    ),
    (_key("Choices", "TD_Step", "LabelText"), _nine("Step now")),
    *_array("Choices", "VA_Inlet", "TextArray", *map(_nine, ("Is open", "Is closed", "Is moving"))),
    (_key("Choices", "VA_Inlet", "LabelText"), _nine("Inlet")),
    (_key("Choices", "PB_Fan", "OnText"), _nine("Fan on")),
    (_key("Choices", "PB_Fan", "OffText"), _nine("Fan off")),
    (_key("Choices", "PB_Fan", "LabelText"), _nine("Fan button")),
    (_key("Choices", "IL_Lit", "OnText"), _nine("Light on")),
    (_key("Choices", "IL_Lit", "OffText"), _nine("Light off")),
    (_key("Choices", "IL_Lit", "LabelText"), _nine("Light")),
    (_key("Choices", "NE_Speed", "LabelText"), _nine("Setpoint")),
    *_title("Curves", "Curves"),
    *_array(
        "Curves",
        "TR_Level",
        "LegendsArray",
        *map(_nine, ("Tank level", "Pump speed", "Step number")),
    ),
    (_key("Curves", "TR_Level", "X-AxisLabelText"), _nine("Time of day")),
    *_array("Curves", "TR_Level", "YAxis_Label_TextArray", _nine("Percent"), ("Y-AXIS2",) * 9),
    (_key("Curves", "TR_Level", "LabelText"), _nine("Levels")),
    *_title("Shapes", "Shapes"),
    (_key("Shapes", "BX_Plain", "Text"), EMPTY),
    (_key("Shapes", "CI_Lit", "Text"), EMPTY),
    (_key("Shapes", "ST_Text", "Text"), _nine("Only a text")),
    (_key("Shapes", "GR_Pumps", "Text"), EMPTY),
    (_key("Shapes", "ST_Pumps", "Text"), _nine("Pumps")),
    (_key("Shapes", "UD_Speed", "Text"), ("Up Button", *["UpButton"] * 8)),
    (_key("Shapes", "UD_Speed", "LabelText"), _nine("Faster")),
    (_key("Shapes", "PW_101", "TitleText"), ("Popup Window",) * 9),
    *(
        row
        for number in (4, 5)
        for row in [
            *_title(f"{number}:Tank", "Tank"),
            *_selector(
                f"{number}:Tank",
                "SE_Tank",
                [f"Drain {number}", f"Hold {number}", f"Fill {number}"],
                ("Reset",) * 9,
                f"Tank {number}",
            ),
            (_key(f"{number}:Tank", "BX_Tank", "Text"), EMPTY),
        ]
    ),
    *_title("Window", "Window"),
    (_key("Window", "PB_Close", "OnText"), _nine("Close")),
    (_key("Window", "PB_Close", "OffText"), _nine("Close")),
    (_key("Window", "PB_Close", "LabelText"), ("PUSHBUTTON",) * 9),
    (_key("Window", "ST_Window", "Text"), _nine("In the window")),
]


def test_field_mapping_of_objects_with_several_texts() -> None:
    rows = read_language_xls(ARRAYS)

    assert [(key, row.texts) for key, row in rows.items()] == EXPECTED_ARRAYS
    assert all(row.key == key for key, row in rows.items())


def test_write_reproduces_the_rows_of_objects_with_several_texts(tmp_path: Path) -> None:
    _, exported = _xls.read_xls(ARRAYS)
    out = tmp_path / "out.xls"

    write_language_xls(out, read_language_xls(ARRAYS))

    _, written = _xls.read_xls(out)
    # C-more repeats a text of its editor at the end of Key4 in some rows, and ignores it.
    texts = {"0000000172|UpButton": "0000000172", "0000000322|PUSHBUTTON": "0000000322"}
    assert texts.keys() <= {row[-1] for row in exported}
    assert written == [[*row[:-1], texts.get(str(row[-1]), row[-1])] for row in exported]


def test_a_change_of_one_text_keeps_the_index_of_each_row() -> None:
    rows = read_language_xls(ARRAYS)
    key = _key("Choices", "SE_Mode", "OnTextArray", 1)

    changed = set_language_text(rows, 2, {key: "Mittel"})

    assert changed[key].texts[:3] == ("Medium", "Mittel", "Medium /3")
    assert _rows([changed[key]])[2][-1] == "0000000001|1"
    before, after = _rows(rows.values()), _rows(changed.values())
    assert [(a[2:5], a[-1]) for a, b in zip(after, before, strict=True) if a != b] == [
        (["OnTextArray", "Medium", "Mittel"], "0000000005|1")
    ]


def test_kinds() -> None:
    rows = read_language_xls(FIXTURE)

    kinds = [row.kind for row in rows.values()]
    assert kinds == ["alarm"] * 4 + ["message"] * 3 + ["object"] * 10


def test_write_reproduces_fixture_rows() -> None:
    _, fixture_rows = _xls.read_xls(FIXTURE)
    rows = read_language_xls(FIXTURE)

    assert _rows(rows.values()) == fixture_rows


def test_write_reproduces_fixture_file(tmp_path: Path) -> None:
    out = tmp_path / "out.xls"
    rows = read_language_xls(FIXTURE)

    assert write_language_xls(str(out), rows) == 17

    assert _xls.read_xls(out) == _xls.read_xls(FIXTURE)
    assert format_language_xls(rows) == out.read_bytes()


def test_key4_counts_rows_from_one() -> None:
    rows = list(read_language_xls(FIXTURE).values())

    key4 = [r[-1] for r in _rows(reversed(rows))[2:]]

    assert key4[:3] == ["0000000001", "0000000002", "0000000003"]
    assert key4[-1] == "0000000017"


def test_write_then_read_gives_back_candidates(tmp_path: Path) -> None:
    for name, rows in candidates().items():
        out = tmp_path / f"{name}.xls"

        # The limits candidate holds rows one past each limit.
        write_language_xls(out, rows, check_limits=name != "limits")

        assert list(read_language_xls(out).values()) == rows, name


def test_candidates_have_edge_cases() -> None:
    every = [row for rows in candidates().values() for row in rows]
    texts = [t for row in every for t in row.texts]

    assert any(len(t) > 255 for t in texts)
    assert any("," in t and '"' in t for t in texts)
    assert any(ord(ch) > 0xFF for t in texts for ch in t)
    assert any(t == "" for t in texts)


def test_duplicate_key_is_rejected(tmp_path: Path) -> None:
    key = _key("Screen 1", "PB_Pump", "OnText")
    rows = [LanguageRow(key, ("a",) * 9), LanguageRow(key, ("b",) * 9)]

    with pytest.raises(ValueError, match="Two LanguageRow records have the key"):
        write_language_xls(tmp_path / "dup.xls", rows)
    assert not (tmp_path / "dup.xls").exists()
    with pytest.raises(ValueError, match="Two LanguageRow records have the key"):
        format_language_xls(rows)


def test_writer_refuses_an_empty_object_language1(tmp_path: Path) -> None:
    key = LanguageKey("Screen 1", "PB_Pump", "OffText")
    rows = [LanguageRow(key, ("", "Pumpe aus"))]
    out = tmp_path / "x.xls"
    with pytest.raises(ValueError, match=r"PB_Pump.*empty Language1"):
        write_language_xls(out, rows)
    assert not out.exists()
    with pytest.raises(ValueError, match="empty Language1"):
        format_language_xls(rows)
    assert write_language_xls(out, rows, allow_empty_object_text=True) == 1
    assert read_language_xls(out)[key].texts[:2] == ("", "Pumpe aus")


def test_writer_allows_a_text_that_was_empty_in_the_export(tmp_path: Path) -> None:
    rows = read_language_xls(ARRAYS)
    box = _key("Shapes", "BX_Plain", "Text")
    fan = _key("Choices", "PB_Fan", "OnText")
    assert {key for key, row in rows.items() if row.was_empty} == {
        key for key, texts in EXPECTED_ARRAYS if texts == EMPTY
    }

    assert format_language_xls(rows)
    assert format_language_xls(set_language_text(rows, 2, {box: "Kasten"}))
    with pytest.raises(ValueError, match="Choices / PB_Fan / OnText has an empty Language1"):
        format_language_xls(set_language_text(rows, 1, {fan: ""}))
    # A row that you build does not say that the text was empty.
    with pytest.raises(ValueError, match="empty Language1"):
        format_language_xls([LanguageRow(box, EMPTY)])
    assert LanguageRow(box, EMPTY) == rows[box]


def test_writer_refuses_to_empty_a_text_that_set_language_text_filled() -> None:
    rows = read_language_xls(ARRAYS)
    box = _key("Shapes", "BX_Plain", "Text")

    filled = set_language_text(rows, 1, {box: "Box"})

    assert rows[box].was_empty
    assert not filled[box].was_empty
    assert set_language_text(rows, 1, {box: ""})[box].was_empty
    with pytest.raises(ValueError, match="Shapes / BX_Plain / Text has an empty Language1"):
        format_language_xls(set_language_text(filled, 1, {box: ""}))


def test_was_empty_must_be_true_or_false() -> None:
    with pytest.raises(TypeError, match="was_empty is 'yes'"):
        LanguageRow(_key("S", "o", "Text"), [], was_empty="yes")  # ty: ignore[invalid-argument-type]


def test_writer_allows_an_empty_message_or_alarm_language1(tmp_path: Path) -> None:
    rows = [
        LanguageRow(LanguageKey(MESSAGE_SCREEN, "8", "Text"), ("", "x")),
        LanguageRow(LanguageKey(ALARM_SCREEN, "4", "Text"), ("", "y")),
    ]
    out = tmp_path / "x.xls"
    assert write_language_xls(out, rows) == 2
    assert [row.texts[:2] for row in read_language_xls(out).values()] == [("", "x"), ("", "y")]


def test_write_accepts_the_dict_that_read_returns(tmp_path: Path) -> None:
    out = tmp_path / "again.xls"

    write_language_xls(out, read_language_xls(FIXTURE))

    assert read_language_xls(out) == read_language_xls(FIXTURE)


def test_row_rejects_a_single_string() -> None:
    with pytest.raises(TypeError, match="nine strings"):
        LanguageRow(_key("S", "o", "OnText"), "abcdefghi")


def test_row_pads_short_texts() -> None:
    row = LanguageRow(_key("S", "o", "OnText"), ["a"])

    assert row.texts == ("a",) + ("",) * 8
    assert row == LanguageRow(_key("S", "o", "OnText"), ("a",) + ("",) * 8)


def test_row_rejects_ten_texts() -> None:
    with pytest.raises(ValueError, match="has 10 texts"):
        LanguageRow(_key("S", "o", "OnText"), ("a",) * 10)


def test_row_rejects_a_key_that_is_not_a_language_key() -> None:
    with pytest.raises(TypeError, match="LanguageKey"):
        LanguageRow(("S", "o", "OnText"), ["a"])  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize("bad", [("s", "", "p"), ("s", "o", "")])
def test_an_object_and_a_property_need_a_name(bad: tuple[str, str, str]) -> None:
    with pytest.raises(ValueError, match="empty"):
        LanguageKey(*bad)


def test_a_screen_without_a_title_has_an_empty_name(tmp_path: Path) -> None:
    """C-more exports such rows. tests/test_ea9_translations_live.py imports one."""
    row = LanguageRow(_key("", "ST_One", "Text"), ("One",) * 9)
    write_language_xls(tmp_path / "popup.xls", [row])
    assert read_language_xls(tmp_path / "popup.xls") == {row.key: row}
    assert row.kind == "object"


def test_index_is_none_for_a_plain_text() -> None:
    assert LanguageKey("Pumps", "PB_Start", "OnText").index is None


def test_keys_with_different_indexes_differ() -> None:
    first, second = (LanguageKey("Pumps", "SE", "OnTextArray", index) for index in (0, 1))

    assert first != second
    assert len({first, second}) == 2


@pytest.mark.parametrize("index", [0, 5])
@pytest.mark.parametrize(
    ("screen", "prop"),
    [("S", "OnText"), ("S", "Arrays"), (MESSAGE_SCREEN, "Text"), (MESSAGE_BOX_SCREEN, "Title")],
)
def test_a_property_with_one_text_has_no_index(screen: str, prop: str, index: int) -> None:
    with pytest.raises(
        ValueError, match=f"{screen} / 1 / {prop} is one text, and index is {index}"
    ):
        LanguageKey(screen, "1", prop, index)


@pytest.mark.parametrize("index", ["1", 1.0, True])
def test_index_must_be_a_whole_number(index: object) -> None:
    with pytest.raises(TypeError, match="index is"):
        LanguageKey("S", "o", "OnTextArray", index)  # ty: ignore[invalid-argument-type]


def test_index_may_not_be_negative() -> None:
    with pytest.raises(ValueError, match="index is -5. The first text has index 0"):
        LanguageKey("S", "o", "EmbeddedDataArray", -5)


@pytest.mark.parametrize(
    "prop",
    # No fixture has a FooArray. The end of the name counts, and not a list of the known names.
    ["FooArray", *sorted({key.property for key, _ in EXPECTED_ARRAYS if key.index is not None})],
)
def test_a_property_with_several_texts_needs_an_index(prop: str) -> None:
    # C-more would put the text of a row without an index at index 0, and report no error.
    with pytest.raises(ValueError, match=f"S / o / {prop} has several texts. Pass the index"):
        LanguageKey("S", "o", prop)


def test_key_may_not_be_the_marker() -> None:
    with pytest.raises(ValueError, match="marker"):
        LanguageKey("_DO NOT MODIFY THIS ROW_", "1", "Text")


def test_numbered_screen_name_is_kept_as_written() -> None:
    key = _key("1:Main Panel", "PB_Pump", "OnText")

    assert key.screen == "1:Main Panel"


def test_read_rejects_other_header(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    _xls.write_xls(out, "Lang", [["Key1", "Key2"], ["a", "b"]])

    with pytest.raises(ValueError, match="header"):
        read_language_xls(out)


def test_read_rejects_a_number_cell(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    row = LanguageRow(_key("S", "o", "OnText"), ("a",) * 9)
    rows: list[list[_xls.Cell]] = [list(r) for r in _rows([row])]
    rows[2][3] = 7
    _xls.write_xls(out, "Lang", rows)

    with pytest.raises(ValueError, match="Cell D3 of sheet 'Lang'.*holds 7, not text"):
        read_language_xls(out)


def test_read_rejects_other_sheet(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    _xls.write_xls(out, "EventMgr", _rows([]))

    with pytest.raises(ValueError, match="sheet"):
        read_language_xls(out)


def test_read_rejects_missing_marker(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    rows = _rows([LanguageRow(_key("S", "o", "OnText"), ("a",) * 9)])
    _xls.write_xls(out, "Lang", [rows[0], *rows[2:]])

    with pytest.raises(ValueError, match="DO NOT MODIFY"):
        read_language_xls(out)


def test_read_rejects_repeated_key(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    row = LanguageRow(_key("S", "o", "OnText"), ("a",) * 9)
    rows = _rows([row])
    _xls.write_xls(out, "Lang", [*rows, rows[2]])

    with pytest.raises(ValueError, match="repeats the key"):
        read_language_xls(out)


def test_read_rejects_a_row_that_lost_its_index(tmp_path: Path) -> None:
    out = tmp_path / "bad.xls"
    rows = _rows([LanguageRow(_key("S", "o", "OnTextArray", 1), ("a",) * 9)])
    rows[2][-1] = "0000000001"
    _xls.write_xls(out, "Lang", rows)

    with pytest.raises(ValueError, match="bad.xls row 3: S / o / OnTextArray has several texts"):
        read_language_xls(out)


def test_only_a_property_that_ends_with_array_has_an_index_in_a_fixture() -> None:
    files = [
        rows[2:]
        for path in sorted(FIXTURES.rglob("*"))
        if path.suffix.lower() == ".xls"
        for sheet, rows in [_xls.read_xls(path)]
        if sheet == "Lang"
    ]

    assert len(files) > 10
    for cells in (cells for rows in files for cells in rows):
        has_index = re.fullmatch("[0-9]*[|][0-9]+", str(cells[-1])) is not None
        assert has_index == str(cells[2]).endswith("Array"), cells


def test_read_does_not_take_a_number_of_the_editor_for_an_index(tmp_path: Path) -> None:
    out = tmp_path / "number.xls"
    row = LanguageRow(_key("S", "o", "OnText"), ("5",) * 9)
    rows = _rows([row])
    rows[2][-1] = "0000000001|5"
    _xls.write_xls(out, "Lang", rows)

    assert read_language_xls(out) == {row.key: row}


def test_read_refuses_an_index_of_a_property_that_has_none(tmp_path: Path) -> None:
    """Without its index, an import of the row would change another text."""
    out = tmp_path / "index.xls"
    rows = _rows([LanguageRow(_key("S", "o", "FooTexts"), ("a",) * 9)])
    rows[2][-1] = "0000000001|1"
    _xls.write_xls(out, "Lang", rows)

    with pytest.raises(ValueError, match=r"^index\.xls row 3: Key4 has the index 1.*'FooTexts'"):
        read_language_xls(out)


def test_read_ignores_the_row_number_and_order(tmp_path: Path) -> None:
    rows = _rows(read_language_xls(FIXTURE).values())
    body = rows[2:][::-1]
    for row in body:
        row[-1] = ""
    out = tmp_path / "shuffled.xls"
    _xls.write_xls(out, "Lang", [*rows[:2], *body])

    assert read_language_xls(out) == read_language_xls(FIXTURE)


# ---------------------------------------------------------------------------- set_language_text


def test_set_language_text_changes_one_language_of_language_rows(tmp_path: Path) -> None:
    rows = read_language_xls(FIXTURE)
    pump = _key("Screen 1", "PB_Pump", "OnText")
    alarm = _key(ALARM_SCREEN, "3", "Text")

    changed = set_language_text(rows, 2, {pump: "Pumpe ein", alarm: ""})

    assert list(changed) == list(rows)
    assert changed[pump].texts == ("Pump On", "Pumpe ein", *DEFAULT_ON[1:])
    assert changed[alarm].texts == rows[alarm].texts
    assert all(changed[k] is rows[k] for k in rows if k not in (pump, alarm))
    assert rows[pump].texts[1] == "On"
    out = tmp_path / "changed.xls"
    write_language_xls(out, changed)
    assert read_language_xls(out) == changed


def test_set_language_text_overwrites_a_language_that_has_text() -> None:
    rows = read_language_xls(FIXTURE)
    key = _key(MESSAGE_SCREEN, "8", "Text")

    changed = set_language_text(rows.values(), 3, {key: "Niveau bas"})

    assert changed[key].texts[2] == "Niveau bas"
    assert changed[key].texts[:2] == rows[key].texts[:2]
    assert changed[key].texts[3:] == rows[key].texts[3:]


def test_set_language_text_changes_messages() -> None:
    messages = {
        5: Message(5, ["Speed high"], text_size=16),
        8: Message(8, ["Tank low", "Tank niedrig"]),
    }

    changed = set_language_text(messages, 9, {8: "Zbiornik niski"})

    assert changed[5] is messages[5]
    assert changed[8] == Message(8, ["Tank low", "Tank niedrig", *[""] * 6, "Zbiornik niski"])


def test_set_language_text_changes_the_alarm_text_of_events() -> None:
    event = Event(4, "Count", TagTrigger("Total Count"), [AlarmAction(["Count", "Zähler"])])

    changed = set_language_text([event], 1, {4: "Count inside window"})

    assert changed[4].actions == (AlarmAction(["Count inside window", "Zähler"]),)
    assert changed[4].name == event.name


def test_set_language_text_changes_only_the_alarm_action_of_an_event() -> None:
    sound = SoundAction(repeat=2)
    event = Event(4, "Count", TagTrigger("Total Count"), [sound, AlarmAction(["Count"])])

    changed = set_language_text([event], 2, {4: "Zähler"})

    assert changed[4].actions == (sound, AlarmAction(["Count", "Zähler"]))


def test_set_language_text_refuses_an_event_with_no_alarm_action() -> None:
    event = Event(4, "Count", TagTrigger("Total Count"), [SoundAction()])

    with pytest.raises(ValueError, match="Event 4 has no AlarmAction"):
        set_language_text([event], 1, {4: "Count"})


def test_set_language_text_with_no_records_and_no_texts_is_empty() -> None:
    assert set_language_text([], 1, {}) == {}


@pytest.mark.parametrize("language", [0, 10])
def test_set_language_text_rejects_a_language_out_of_range(language: int) -> None:
    with pytest.raises(ValueError, match="Pass 1 to 9"):
        set_language_text([Message(1)], language, {1: "a"})


def test_set_language_text_rejects_a_key_that_names_no_record() -> None:
    with pytest.raises(ValueError, match="texts names 2, which the records do not hold"):
        set_language_text([Message(1)], 1, {1: "a", 2: "b"})
    with pytest.raises(ValueError, match="texts names 1"):
        set_language_text([], 1, {1: "a"})


def test_set_language_text_rejects_mixed_or_unknown_records() -> None:
    with pytest.raises(TypeError, match="Expected a Message"):
        set_language_text(  # ty: ignore[no-matching-overload]
            [Message(1), Event(2, "e", TagTrigger("T"))], 1, {}
        )
    with pytest.raises(TypeError, match="Expected a Message, an Event or a LanguageRow"):
        set_language_text(["text"], 1, {})  # ty: ignore[no-matching-overload]


def test_set_language_text_rejects_a_text_that_is_not_a_string() -> None:
    with pytest.raises(TypeError, match="language 2"):
        set_language_text([Message(1)], 2, {1: 5})  # ty: ignore[no-matching-overload]


def test_set_language_text_rejects_repeated_records() -> None:
    with pytest.raises(ValueError, match="Two Message records have the number 1"):
        set_language_text([Message(1), Message(1)], 1, {})


def test_set_language_text_changes_the_first_of_two_equal_alarm_actions() -> None:
    event = Event(4, "Count", TagTrigger("Total Count"), [AlarmAction(["A"]), AlarmAction(["A"])])

    changed = set_language_text([event], 1, {4: "B"})

    assert changed[4].actions == (AlarmAction(["B"]), AlarmAction(["A"]))


REOPENED = (
    Path(__file__).parent
    / "fixtures"
    / "cmore"
    / "v9.03"
    / "pipeline"
    / "T7W_fixture"
    / "reopened_language.XLS"
)


def _message_box_rows() -> dict[LanguageKey, LanguageRow]:
    return {
        key: row
        for key, row in read_language_xls(REOPENED).items()
        if key.screen == MESSAGE_BOX_SCREEN
    }


def test_message_box_rows_land_in_the_right_fields() -> None:
    rows = _message_box_rows()

    assert list(rows) == [
        _key(MESSAGE_BOX_SCREEN, str(number), prop)
        for number in range(1, 7)
        for prop in ("Title", "Text")
    ]
    assert rows[_key(MESSAGE_BOX_SCREEN, "1", "Title")].texts == tuple(
        f"Title {n}" for n in range(1, 10)
    )
    assert rows[_key(MESSAGE_BOX_SCREEN, "1", "Text")].texts == (
        'Text, with "quotes"',
        "",
        "\u0422\u0435\u043a\u0441\u0442",
        *[""] * 6,
    )
    assert rows[_key(MESSAGE_BOX_SCREEN, "3", "Title")].texts == ("Question", *[""] * 8)
    assert rows[_key(MESSAGE_BOX_SCREEN, "3", "Text")].texts == ("?", *[""] * 8)
    assert rows[_key(MESSAGE_BOX_SCREEN, "6", "Title")].texts == ("",) * 9


def test_message_box_rows_have_their_own_kind() -> None:
    rows = _message_box_rows()

    assert {row.kind for row in rows.values()} == {"message_box"}
    assert LanguageRow(_key("Screen 1", "PB_Pump", "Title"), []).kind == "object"


@pytest.mark.parametrize("prop", ["Title", "Text"])
def test_a_screen_object_property_named_like_a_message_box_row_is_still_refused(
    prop: str,
) -> None:
    rows = [LanguageRow(_key("Screen 1", "PB_Pump", prop), ("", "Pumpe"))]
    with pytest.raises(ValueError, match="empty Language1"):
        format_language_xls(rows)


def test_an_unchanged_export_is_written_back_with_default_options(tmp_path: Path) -> None:
    rows = read_language_xls(REOPENED)
    out = tmp_path / "again.xls"

    assert write_language_xls(out, rows) == len(rows)

    assert read_language_xls(out) == rows
    assert _xls.read_xls(out) == _xls.read_xls(REOPENED)
    assert format_language_xls(rows) == out.read_bytes()


def test_writer_allows_an_empty_message_box_language1(tmp_path: Path) -> None:
    title = LanguageRow(_key(MESSAGE_BOX_SCREEN, "6", "Title"), [""])
    text = LanguageRow(_key(MESSAGE_BOX_SCREEN, "6", "Text"), ["", "x"])
    out = tmp_path / "box.xls"

    assert write_language_xls(out, [title, text]) == 2

    assert list(read_language_xls(out).values()) == [title, text]


def test_a_message_box_row_has_no_length_limit() -> None:
    rows = [
        LanguageRow(_key(MESSAGE_BOX_SCREEN, "1", "Title"), ["t" * 1000]),
        LanguageRow(_key(MESSAGE_BOX_SCREEN, "1", "Text"), ["x" * 1000]),
    ]

    assert format_language_xls(rows)


@pytest.mark.parametrize(
    ("screen", "prop", "limit"),
    [
        ("Screen 1", "OffText", 500),
        ("Screen 1", "LabelText", 40),
        (MESSAGE_SCREEN, "Text", 200),
        (ALARM_SCREEN, "Text", 64),
    ],
)
@pytest.mark.parametrize("language", [1, 2, 9])
def test_a_text_past_its_limit_is_refused_in_every_language(
    screen: str, prop: str, limit: int, language: int
) -> None:
    def row(count: int) -> LanguageRow:
        texts = ["first"] * 9
        texts[language - 1] = "x" * count
        return LanguageRow(_key(screen, "5", prop), texts)

    assert format_language_xls([row(limit)])
    with pytest.raises(
        ValueError, match=f"Language{language} has {limit + 1} characters. .*{limit}"
    ):
        format_language_xls([row(limit + 1)])
    assert format_language_xls([row(limit + 1)], check_limits=False)


def test_a_file_of_the_message_database() -> None:
    path = FIXTURES / "fixture_messages.XLS"
    with pytest.raises(ValueError, match="fixture_messages.XLS is not a Language Edit file"):
        read_language_xls(path)
