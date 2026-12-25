"""Tests of devtools/ea9_sheet.py.

Most tests need no C-more and also run on Linux. A sheet with tags needs the Jet database of
Windows. The test marked ``cmore`` converts a small sheet in EA-PGM 9.03 on a hidden desktop. It
runs only with ``PYCMORE_LIVE=1``.
"""

from __future__ import annotations

import inspect
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pycmore.ea9._fonts import Font, _font_map, _read_list
from pycmore.ea9._records import parse_project
from pycmore.live._editors import CM5
from pycmore.live._win32 import Capture
from pycmore.tags import TagDataType

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import ea9_sheet as es  # noqa: E402

TEXT = es.TABLE.read_text(encoding="utf-8")
TABLE = es.read_table(TEXT)
KINDS = sorted(TABLE)
STYLE, FRAME, LABEL, TAG = 0x2674, 0x21FB, 0x1259, 0x3065
windows = pytest.mark.skipif(sys.platform != "win32", reason="tags need Jet, which needs Windows")


def switch(*rows: tuple[str, str], shared: tuple[tuple[str, str], ...] = ()) -> es.Sheet:
    listed = [es.Row("Switch", name, value, True) for name, value in shared]
    return es.build_sheet([*listed, *(es.Row("Switch", *row) for row in rows)], TABLE)


def values(item: es.Item) -> dict[int, object]:
    return {p.id: p.value for p in item.record.properties if p.id != es.NAME}


# ---------------------------------------------------------------- the objects of a sheet


def test_each_object_differs_from_the_first_in_one_setting() -> None:
    sheet = switch(
        ("OBJECTSTYLE", "3"), ("0x21fb", "12"), ("LABEL", "false"), shared=(("LABEL", "true"),)
    )
    assert [values(item) for item in sheet.items] == [
        {LABEL: True},
        {LABEL: True},
        {LABEL: True, STYLE: 3},
        {LABEL: True, FRAME: 12},
        {LABEL: False},
        {LABEL: True},
    ]
    assert [(i.setting, i.value) for i in sheet.items] == [
        ("", ""),
        ("", ""),
        ("OBJECTSTYLE", "3"),
        ("DISPLAYFRAME_EX", "12"),
        ("LABEL", "false"),
        ("", ""),
    ]
    assert len({item.name for item in sheet.items}) == 6


@pytest.mark.parametrize(("columns", "lines"), [(5, 4), (1, 4), (5, 1), (1, 1), (2, 2)])
def test_the_copy_is_in_another_column_and_line_than_the_first_object(
    columns: int, lines: int
) -> None:
    places = es._places(columns, lines)
    found = [next(places) for _ in range(30)]
    assert sorted(found) == list(range(30))
    (_, first), (_, copy) = (divmod(place, columns * lines) for place in found[:2])
    assert (first % columns != copy % columns) == (columns > 1)
    assert (first // columns != copy // columns) == (lines > 1)


def test_width_and_height_change_the_rectangle_and_no_property() -> None:
    sheet = switch(("WIDTH", "137"), ("HEIGHT", "97"), shared=(("WIDTH", "100"),))
    sizes = [(r - left, b - top) for left, top, r, b in (item.record.rect for item in sheet.items)]
    assert sizes == [(100, 80), (100, 80), (137, 80), (100, 97), (100, 80)]
    assert all(values(item) == {} for item in sheet.items)


def test_the_cells_lie_on_the_panel_and_do_not_overlap() -> None:
    rows = [es.Row(kind, "WIDTH", str(n)) for kind in ("Switch", "Line") for n in range(121, 150)]
    sheet = es.build_sheet(rows, TABLE)
    assert sheet.screens == max(item.screen for item in sheet.items) > 2
    # A type starts on a new screen.
    assert not {i.screen for i in sheet.items if i.type_name == "Switch"} & {
        i.screen for i in sheet.items if i.type_name == "Line"
    }
    used = set()
    for item in sheet.items:
        left, top, right, bottom = item.cell
        assert (left % es.GRID, top % es.GRID) == (1, 1)
        assert 0 < left < item.rect[0] and item.rect[2] < right <= es.PANEL_WIDTH
        assert 0 < top < item.rect[1] and item.rect[3] < bottom <= es.PANEL_HEIGHT
        used.add((item.screen, item.cell[:2]))
    assert len(used) == len(sheet.items)


def test_each_tag_setting_of_each_object_has_a_tag_of_its_own() -> None:
    sheet = switch(
        ("OBJECTSTYLE", "3"),
        ("VISIBLETAGID", "Signed_int_16"),
        shared=(("TAGID", ""), ("VISIBLETAGID", "")),
    )
    assert len(sheet.tags) == 10
    names = [tag.tag_name for tag in sheet.tags]
    assert len(set(names)) == 10
    for item in sheet.items:
        assert [setting for setting, _ in item.tags] == ["TAGID", "VISIBLETAGID"]
        # write_ea9 numbers the tags from 1, in their order.
        assert values(item)[TAG] == names.index(item.tags[0][1]) + 1
    types = [tag.data_type for tag in sheet.tags if tag.tag_name.endswith(" VISIBLETAGID")]
    discrete, integer = TagDataType.DISCRETE, TagDataType.SIGNED_INT_16
    assert types == [discrete, discrete, discrete, integer, discrete]


def test_a_tag_setting_with_no_node_gets_a_tag() -> None:
    sheet = switch(("INTERLOCKTAGID", ""))
    assert [len(item.tags) for item in sheet.items] == [0, 0, 1, 0]
    named = {name for kind in KINDS for name, s in TABLE[kind].items() if s.is_tag}
    assert {"AM2_WRITEALARMNUMTAG", "TAGIDARRAY", "BUTTONS_TAGID_ARRAY"} < named
    assert "SIZEXTAG" not in named  # A bool that turns the tag on.


def test_a_setting_with_several_values_accepts_json() -> None:
    name, setting = next(
        (name, s) for name, s in TABLE["StepSwitch"].items() if s.array and s.kind == "bool"
    )
    rows = [es.Row("StepSwitch", name, text) for text in ("[true, false]", '{"3": true}')]
    sheet = es.build_sheet(rows, TABLE)
    assert values(sheet.items[2]) == {setting.id: ((0, True), (1, False))}
    assert values(sheet.items[3]) == {setting.id: ((3, True),)}


@pytest.mark.parametrize(
    ("name", "text", "stored"),
    [
        ("LABEL", "true", True),
        ("LABEL", "FALSE", False),
        ("OBJECTSTYLE", "0x3", 3),
        ("VISIBLEVALUE", "1.5", 1.5),
        ("DESCRIPTION", "Abc", "Abc"),
        ("LABELTEXT", "Abc", "\t".join(["Abc"] * 9)),
        ("LABELFONTID", "4", 4),
        ("LABELFONTID", "Comic Sans MS 24 Bold", Font("Comic Sans MS", 24, bold=True)),
        ("TAGID", "", TagDataType.DISCRETE),
        ("TAGID", "Floating_PT_32", TagDataType.FLOATING_PT_32),
    ],
)
def test_the_text_of_a_value(name: str, text: str, stored: object) -> None:
    value = es.parse_value(TABLE["Switch"][name], text)
    assert value == stored and type(value) is type(stored)


def test_a_negative_number_is_a_twos_complement() -> None:
    assert es.parse_value(TABLE["Rectangle"]["ANGLE"], "-90") == 0x10000 - 90


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([], "no rows"),
        ([("Swich", "LABEL", "true")], "no type with that name"),
        ([("Switch", "LABLE", "true")], "no setting with that name"),
        ([("Switch", "NAME", "x")], "gives each object its name"),
        ([("Switch", "LABEL", "1")], "Pass true or false"),
        ([("Switch", "OBJECTSTYLE", "256")], "does not fit in 8 bits"),
        ([("Switch", "OBJECTSTYLE", "blue")], "'blue' is not valid"),
        ([("Switch", "LABELFONTID", "Arial")], "Pass a font such as"),
        ([("Switch", "TAGID", "bit")], "Pass a data type"),
        ([("Switch", "WIDTH", "801")], "Pass 1 to 800"),
        ([("Switch", "WIDTH", "770")], "WIDTH is at most 760"),
        ([("Switch", "HEIGHT", "450")], "HEIGHT is at most 440"),
        ([("Switch", "OBJECTSTYLE", "1")] * 2, "has this row twice"),
        ([("Rectangle", "LINEWIDTH", "2", True), ("Rectangle", "LINEWIDTH", "2")], "changes noth"),
        ([("Line", "LINEWIDTH", "1", True), ("Line", "LINEWIDTH", "2", True)], "twice for all"),
    ],
)
def test_a_wrong_row_is_refused(rows: list[tuple], message: str) -> None:
    with pytest.raises(es.SheetError, match=message):
        es.build_sheet([es.Row(*row) for row in rows], TABLE)


def test_one_error_lists_every_wrong_row() -> None:
    rows = [es.Row("Switch", "LABEL", "maybe"), es.Row("Nothing", "LABEL", "true")]
    with pytest.raises(es.SheetError) as error:
        es.build_sheet(rows, TABLE)
    assert [line[:5] for line in str(error.value).splitlines()] == ["Row 1", "Row 2"]


# ---------------------------------------------------------------- the file


def test_the_file_has_the_objects_and_the_fonts() -> None:
    sheet = switch(("OBJECTSTYLE", "3"), ("LABELFONTID", "Courier New 31 italic"))
    project = parse_project(es.format_sheet(sheet))
    screen, empty = project.screens
    assert (screen.title, empty.title, empty.objects) == ("Sheet 1", "Sheet 2", ())
    assert screen.objects == tuple(item.record for item in sheet.items)
    section = project.sections[0]
    assert section is not None
    fonts = _font_map(_read_list(section)[0])
    number = fonts[Font("Courier New", 31, italic=True)]
    assert values(sheet.items[3]) == {0x3132: number}


@windows
def test_a_type_with_a_dataclass_and_one_without_share_a_file_with_tags() -> None:
    rows = [
        es.Row("PushButton", "TAGID", "", True),
        es.Row("PushButton", "OBJECTSTYLE", "1"),
        es.Row("Rectangle", "LINECOLOR", "9"),
    ]
    sheet = es.build_sheet(rows, TABLE)
    project = parse_project(es.format_sheet(sheet))
    assert [screen.number for screen in project.screens] == [1, 2, 3]
    assert [obj for screen in project.screens for obj in screen.objects] == [
        item.record for item in sheet.items
    ]


# ---------------------------------------------------------------- rows from the table


@pytest.mark.parametrize("kind", KINDS)
def test_the_proposed_rows_of_each_type_make_a_valid_sheet(kind: str) -> None:
    rows, skipped = es.propose(kind, TEXT, 3)
    assert es.read_rows(es.format_rows(rows)) == rows
    sheet = es.build_sheet(rows, TABLE)
    tried = {row.setting for row in rows}
    names = {setting.name for setting in TABLE[kind].values()} - {"NAME"}
    assert tried | set(skipped) == names | {es.WIDTH, es.HEIGHT}
    assert len(sheet.items) == sum(not row.everywhere for row in rows) + 3


def test_an_option_with_settings_below_it_is_on_for_all_objects() -> None:
    rows, skipped = es.propose("Switch", TEXT)
    shared = {row.setting for row in rows if row.everywhere}
    assert shared == {"LABEL", "ONDELAY", "OFFDELAY", "VISIBLE", "TAGID", "VISIBLETAGID"}
    assert es.Row("Switch", "LABEL", "false") in rows
    assert skipped == ["SOUNDNAME"]


def test_the_advanced_option_is_on_for_all_objects() -> None:
    rows, _ = es.propose("Rectangle", TEXT)
    assert es.Row("Rectangle", "EXTENSION", "true", True) in rows
    assert es.Row("Rectangle", "EXTENSION", "false") in rows


@pytest.mark.parametrize(
    "text",
    ["", "type,value\n", "type,setting,value,objects\nSwitch,LABEL,true,some\n", "a,b,c\n1,2,3\n"],
)
def test_a_wrong_csv_file_is_refused(text: str) -> None:
    with pytest.raises(es.SheetError):
        es.read_rows(text)


# ---------------------------------------------------------------- pictures of the Property List

WIDTH, ROWS = 246, 12
WHITE, BLACK = b"\xff\xff\xff\x00", b"\0\0\0\x00"


def page(texts: dict[int, str], shade: dict[int, int] | None = None) -> Capture:
    """Paint a page of a Property List. Each digit is a pattern of its own, and rows of *shade*
    have another background."""
    pixels = [
        [bytes([(shade or {}).get(y // es.ROW, 255)] * 3) + b"\0"] * WIDTH
        for y in range(ROWS * es.ROW)
    ]
    for row, text in texts.items():
        left = es.VALUE_LEFT
        for character in text:
            if character != " ":
                bits = ord(character)
                for bit in range(8):
                    if bits >> bit & 1:
                        pixels[row * es.ROW + 4 + bit // 4][left + 1 + bit % 4] = BLACK
            left += es.SPACE if character == " " else es.DIGIT
    return Capture(WIDTH, ROWS * es.ROW, b"".join(b"".join(line) for line in pixels))


def shown(number: int, rect: tuple[int, int, int, int], **shade: int) -> Capture:
    left, top, right, bottom = rect
    texts = dict(zip(es.RECT_ROWS, map(str, (left, top, right - left, bottom - top)), strict=True))
    return page({es.NAME_ROW: es.object_name(number), **texts}, {10: shade.get("row10", 255)})


def test_the_numbers_come_from_the_digits_of_the_name() -> None:
    picture = shown(407, (10, 298, 147, 385))
    assert es.read_object_number(picture) == 407
    assert es.read_rect(picture) == (10, 298, 147, 385)


@pytest.mark.parametrize("texts", [{}, {1: "0000000000 1"}, {1: "0123456789 1", 5: "x"}])
def test_a_picture_without_the_digits_has_no_numbers(texts: dict[int, str]) -> None:
    assert es.read_rect(page(texts)) is None


# ---------------------------------------------------------------- the results


def judged(**changes: es.Seen) -> tuple[list[es.Result], list[str]]:
    """Judge a sheet of three copies and one change, `item3`. *changes* replaces what was seen."""
    sheet = switch(("OBJECTSTYLE", "3"), shared=(("TAGID", ""),))
    uses = {tag.tag_name: 1 for tag in sheet.tags}
    seen = {}
    for item in sheet.items:
        same = es.Seen("Button", (b"1",), [shown(item.number, item.rect)], True)
        seen[item.number] = changes.get(f"item{item.number}", same)
    return es.judge(sheet.items, seen, uses)


RECT = switch(("OBJECTSTYLE", "3")).items[2].rect


def test_a_setting_with_no_visible_effect_is_not_a_pass() -> None:
    results, unequal = judged()
    assert unequal == []
    assert results[2].finding == "nothing visible changed"
    assert results[2].problems == []
    text = es.format_results(results, unequal)
    assert "Settings: 1 nothing visible changed." in text


def test_a_changed_picture_and_a_changed_property_list() -> None:
    first_page = [shown(3, RECT)]
    results, _ = judged(item3=es.Seen("Button", (b"2",), first_page, False))
    assert (results[2].finding, results[2].properties) == ("picture changed", None)
    results, _ = judged(item3=es.Seen("Button", (b"1",), [shown(3, RECT, row10=9)], True))
    assert (results[2].finding, results[2].rows) == ("only the Property List changed", (10,))


def test_a_lost_object_and_a_lost_tag_are_problems() -> None:
    results, _ = judged(item3=es.Seen())
    assert results[2].finding == "lost"
    assert results[2].problems == ["C-more does not list the object"]
    sheet = switch(("OBJECTSTYLE", "3"), shared=(("TAGID", ""),))
    result = es.Result(sheet.items[2], "Button", sheet.items[2].rect, {}, False, False)
    assert result.problems == ["TAGID: C-more counts 0 uses of its tag"]


def test_another_rectangle_is_a_problem() -> None:
    left, top, right, bottom = RECT
    moved = es.Seen("Button", (b"1",), [shown(3, (left, top + 5, right, bottom + 5))], True)
    results, _ = judged(item3=moved)
    assert results[2].problems == [
        f"the rectangle is 120x80 at {left},{top + 5}, not 120x80 at {left},{top}"
    ]


def test_copies_that_look_different_make_the_type_unequal() -> None:
    rect = switch(("OBJECTSTYLE", "3")).items[1].rect
    results, unequal = judged(item2=es.Seen("Button", (b"2",), [shown(2, rect)], True))
    assert unequal == ["Switch"]
    assert "do not look equal in C-more" in es.format_results(results, unequal)
    assert {result.finding for result in results} == {"cannot tell"}


def test_the_strips_have_the_name_and_the_changed_rows() -> None:
    change = es.Seen("Button", (b"1",), [shown(3, RECT, row10=9)], True)
    results, _ = judged(item3=change)
    (picture,) = es.strips(results, {n: change for n in range(1, 5)})
    assert picture.height == 2 * es.ROW


def sheet_of(count: int, gap: int = es.GAP) -> es.Sheet:
    """Return a sheet with *count* changed objects that all have the same size."""
    rows = [es.Row("Switch", "ONTEXTFORECOLOR", str(number)) for number in range(count)]
    return es.build_sheet(rows, TABLE, gap)


def seen_alike(sheet: es.Sheet) -> dict[int, es.Seen]:
    """Return what C-more shows if no setting has an effect. Only the positions differ."""
    return {
        item.number: es.Seen("Button", (b"1",), [shown(item.number, item.rect)], True)
        for item in sheet.items
    }


@pytest.mark.parametrize("count", [1, 2, 3, 16, 17, 18, 19, 20, 22, 23])
def test_the_position_of_an_object_is_no_effect(count: int) -> None:
    sheet = sheet_of(count)
    results, unequal = es.judge(sheet.items, seen_alike(sheet), {})
    assert unequal == []
    assert {result.finding for result in results} == {"nothing visible changed"}


def canvas_of(sheet: es.Sheet, screen: int, over: dict[int, int]) -> Capture:
    """Paint *screen* with each object as a box, which goes past its rectangle by the pixels
    that *over* has for its number. Later objects cover earlier ones."""
    pixels = [
        [WHITE if x % 10 and y % 10 else BLACK for x in range(es.PANEL_WIDTH)]
        for y in range(es.PANEL_HEIGHT)
    ]
    for item in sheet.items:
        if item.screen == screen:
            left, top, right, bottom = item.rect
            more = over.get(item.number, 0)
            for y in range(max(top - more, 0), min(bottom + more, es.PANEL_HEIGHT)):
                for x in range(max(left - more, 0), min(right + more, es.PANEL_WIDTH)):
                    pixels[y][x] = b"\x20\x20\x20\0"
    return Capture(es.PANEL_WIDTH, es.PANEL_HEIGHT, b"".join(b"".join(line) for line in pixels))


def look_at(sheet: es.Sheet, over: dict[int, int]) -> dict[int, es.Seen]:
    empty = canvas_of(sheet, sheet.empty, {})
    canvases = {n: canvas_of(sheet, n, over) for n in range(1, sheet.screens + 1)}
    seen = seen_alike(sheet)
    for item in sheet.items:
        canvas = canvases[item.screen]
        seen[item.number].picture = es._part(canvas, *item.cell)
        seen[item.number].painted = es.is_painted(canvas, empty, item.cell)
    return seen


def test_paint_past_a_cell_is_no_effect_of_a_neighbour() -> None:
    sheet = sheet_of(18, gap=20)
    results, unequal = es.judge(sheet.items, look_at(sheet, {14: 25}), {})
    assert unequal == []
    unknown = [r.item.number for r in results if r.finding == "cannot tell"]
    assert unknown == [8, 9, 10, 13, 14, 15, 18, 19, 20]
    others = {r.finding for r in results if r.item.number not in unknown}
    assert others == {"nothing visible changed"}
    warnings = es.find_warnings(results, [])
    assert len(warnings) == 2 and "8, 9, 10, 13, 14, 15, 18, 19, 20." in warnings[0]
    assert "Pass a larger --gap" in warnings[1]
    assert "paint at the edge of its cell" in es.format_results(results, unequal, warnings)
    # With more space, only object 14 looks different.
    wide = sheet_of(10, gap=80)
    results, _ = es.judge(wide.items, look_at(wide, {4: 25}), {})
    assert [r.item.number for r in results if r.finding == "picture changed"] == [4]
    assert "cannot tell" not in {r.finding for r in results}


@pytest.mark.parametrize("over", [1, 5, 10])
def test_an_object_can_paint_10_pixels_past_its_rectangle(over: int) -> None:
    sheet = sheet_of(18)
    results, unequal = es.judge(sheet.items, look_at(sheet, {14: over}), {})
    assert unequal == []
    changed = [r.item.number for r in results if r.finding != "nothing visible changed"]
    assert (changed, results[13].finding) == ([14], "picture changed")
    # The same holds if every object does so.
    results, unequal = es.judge(sheet.items, look_at(sheet, dict.fromkeys(range(1, 22), over)), {})
    assert unequal == []
    assert {r.finding for r in results} == {"nothing visible changed"}


def test_paint_at_the_edge_of_each_cell_names_the_remedy() -> None:
    sheet = sheet_of(3)
    results, unequal = es.judge(sheet.items, look_at(sheet, dict.fromkeys(range(1, 7), 16)), {})
    assert {r.doubt for r in results} == {es.PAINTED}
    text = es.format_results(results, unequal, es.find_warnings(results, []))
    assert "Pass a larger --gap" in text
    # Only the copies have paint there.
    results, _ = es.judge(sheet.items, look_at(sheet, dict.fromkeys((1, 2, 6), 16)), {})
    assert results[3].doubt == es.COPIES_PAINTED
    assert "Pass a larger --gap" in es.find_warnings(results, [])[-1]


def test_unequal_copies_do_not_ask_for_a_larger_gap() -> None:
    rect = switch(("OBJECTSTYLE", "3")).items[1].rect
    results, _ = judged(item2=es.Seen("Button", (b"2",), [shown(2, rect)], True))
    assert {r.doubt for r in results} == {es.COPIES_UNEQUAL}
    assert "--gap" not in " ".join(es.find_warnings(results, []))


def test_a_painted_copy_is_no_reference() -> None:
    sheet = sheet_of(3)
    seen = seen_alike(sheet)
    seen[1].picture, seen[1].painted = (b"2",), True
    results, unequal = es.judge(sheet.items, seen, {})
    assert unequal == []
    assert [r.finding for r in results] == ["cannot tell", *["nothing visible changed"] * 5]
    seen[2].painted = True
    results, unequal = es.judge(sheet.items, seen, {})
    assert unequal == ["Switch"]
    assert {r.finding for r in results} == {"cannot tell"}


def test_an_object_that_cmore_moves_makes_the_other_cell_unknown() -> None:
    sheet = sheet_of(6)
    seen = seen_alike(sheet)
    seen[4].pages = [shown(4, sheet.items[4].rect)]
    results, _ = es.judge(sheet.items, seen, {})
    assert results[4].doubt == "C-more put object 4 into its cell"
    assert results[3].finding == "nothing visible changed"
    assert "the rectangle is" in results[3].problems[0]


def test_another_cmore_type_is_a_problem() -> None:
    results, _ = judged(item3=es.Seen("Polygon", (b"1",), [shown(3, RECT)], True))
    assert results[2].problems == ["C-more made it a Polygon, not a Button"]


def test_numbers_in_rows_with_other_names_are_not_the_rectangle() -> None:
    other = shown(3, (1, 2, 4, 6))
    results, _ = judged(item3=es.Seen("Button", (b"1",), [other], True))
    assert results[2].rect == (1, 2, 4, 6)
    label = (es.RECT_ROWS[0] * es.ROW + 5) * other.width * 4
    changed = Capture(
        other.width, other.height, b"".join([other.bgra[:label], BLACK, other.bgra[label + 4 :]])
    )
    results, _ = judged(item3=es.Seen("Button", (b"1",), [changed], True))
    assert results[2].rect is None
    assert results[2].problems == ["the script cannot read the rectangle"]


def test_a_shorter_property_list_is_a_change() -> None:
    whole = shown(3, RECT)
    rows = (ROWS - 1) * es.ROW
    short = Capture(whole.width, rows, whole.bgra[: rows * whole.width * 4])
    results, _ = judged(item3=es.Seen("Button", (b"1",), [short], True))
    assert results[2].finding == "only the Property List changed"


@pytest.mark.parametrize("prompt", [es.CONVERSION_RESULTS, es.PANEL_RESOLUTION])
def test_a_window_that_convert_ea9_refuses_is_a_warning(prompt: object) -> None:
    results, unequal = judged()
    name = getattr(prompt, "name", "")
    (warning,) = es.find_warnings(results, [{"prompt": "Older version"}, {"prompt": name}])
    assert name in warning and "`convert_ea9` refuses" in warning
    assert es.format_results(results, unequal, [warning]).endswith(warning)


@pytest.mark.parametrize(
    ("prompt", "dumps"),
    [
        (es.CONVERSION_RESULTS, ["conversion_results"]),
        (es.PANEL_RESOLUTION, ["panel_resolution_difference"]),
        (cr.OLDER_VERSION, []),
    ],
)
def test_the_session_dumps_the_window_of_a_warning(
    prompt: Any, dumps: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    events: list[str] = []
    monkeypatch.setattr(cr.Session, "answer", lambda *_: events.append("answer"))
    monkeypatch.setattr(es._Session, "dump", lambda _, label: events.append(label))
    window: Any = None
    es._Session.answer(object.__new__(es._Session), "open", window, prompt)
    assert events == [*dumps, "answer"]


# ---------------------------------------------------------------- the pages of the Property List

PAGE_ROWS = 19


def list_page(rows: list[int], start: int) -> Capture:
    """Paint the page of a list that starts at the row *start*, below the rows that never scroll.

    *rows* has the shade of each row. The mark in the scroll bar is as C-more paints it.
    """
    height, fit = PAGE_ROWS * es.ROW + 14, PAGE_ROWS - es.HEAD
    shades = [*range(1, es.HEAD + 1), *rows[start : start + fit]]
    lines = [
        [bytes([shades[y // es.ROW] if y // es.ROW < len(shades) else 0] * 4)] * WIDTH
        for y in range(height)
    ]
    for y in range(es.HEAD * es.ROW, es.HEAD * es.ROW + 1):
        lines[y] = [BLACK] * WIDTH
    track = height - 2 * es.BAR_END
    size = track * fit // len(rows) if len(rows) > fit else 0
    top = es.BAR_END + (track - size) * start // max(len(rows) - fit, 1)
    for y in range(height):
        marked = size and top <= y < top + size
        lines[y][-es.SCROLL_BAR :] = [WHITE] * es.SCROLL_BAR
        if marked:
            lines[y][-9:-7] = [BLACK, BLACK]
    return Capture(WIDTH, height, b"".join(b"".join(line) for line in lines))


class FakeCmore:
    """A C-more with a Property List of *count* rows. It is the desktop and the system."""

    def __init__(self, count: int, wheel_rows: int = 3) -> None:
        self.rows = [10 + number for number in range(count)]
        self.wheel_rows = wheel_rows
        self.start = 0
        self.sent: list[str] = []
        self.dialog = False

    def windows(self, pid: int) -> list[SimpleNamespace]:
        main = SimpleNamespace(hwnd=1, cls="Afx:1", title="C-more", enabled=not self.dialog)
        box = SimpleNamespace(hwnd=2, cls="#32770", title="Error", enabled=True)
        return [main, box] if self.dialog else [main]

    def capture(self, hwnd: int) -> Capture:
        return list_page(self.rows, self.start)

    def scroll(self, hwnd: int, notches: int) -> bool:
        self.sent.append(f"scroll {notches}")
        most = max(len(self.rows) - (PAGE_ROWS - es.HEAD), 0)
        self.start = min(max(self.start + notches * self.wheel_rows, 0), most)
        return True

    def select(self, hwnd: int, text: str) -> None:
        self.sent.append(f"select {text}")

    def reader(self, out: Path = Path()) -> es._Reader:
        fake: Any = self
        target: Any = SimpleNamespace(editor=CM5, pid=1, main=SimpleNamespace(hwnd=1))
        return es._Reader(fake, fake, target, out)


@pytest.mark.parametrize("count", [3, 15, 16, 27, 28, 70, 100])
def test_the_script_reads_every_row_of_the_property_list(count: int) -> None:
    fake = FakeCmore(count)
    pages = [fake.capture(1)]
    pages += fake.reader()._more_pages(pages[0])
    found = [row[5][:1][0] for row in es.join_pages(pages)]
    assert [shade for shade in found if shade >= 10] == fake.rows
    assert fake.start == 0


def test_a_short_list_can_have_rows_up_to_the_right_edge() -> None:
    whole = list_page([10, 11, 12], 0)
    stride = whole.width * 4
    lines = [whole.bgra[n : n + stride] for n in range(0, len(whole.bgra), stride)]
    # No scroll bar: the background of each row goes on, and a row has a button at the edge.
    lines = [line[: -es.SCROLL_BAR * 4] + line[4:8] * es.SCROLL_BAR for line in lines]
    for y in (22, 24, 30):
        lines[y] = lines[y][:-24] + BLACK * 6
    page = Capture(whole.width, whole.height, b"".join(lines))
    assert es.read_bar(page) is None
    assert es.is_top(page) and es.is_end(page)


@pytest.mark.parametrize("wheel_rows", [4, 5, 10])
def test_a_page_that_skips_rows_stops_the_run(wheel_rows: int) -> None:
    fake = FakeCmore(70, wheel_rows)
    with pytest.raises(es.RunnerError, match="cannot read every row"):
        fake.reader()._more_pages(fake.capture(1))


def test_a_list_that_does_not_scroll_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(es, "PATIENCE", 0)
    fake = FakeCmore(70, 0)
    with pytest.raises(es.RunnerError, match="did not scroll"):
        fake.reader()._more_pages(fake.capture(1))


@pytest.mark.parametrize("which", ["first", "back to the top"])
def test_a_scroll_without_effect_is_sent_again_and_noted(
    which: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(es, "SCROLL_AGAIN", 0.2)
    fake = FakeCmore(70)
    reader = fake.reader()
    reader._more_pages(fake.capture(1))
    normal = [int(line.removeprefix("scroll ")) for line in fake.sent]
    assert reader.scrolled_again == []
    lost = 0 if which == "first" else len(normal) - 1
    sent: list[int] = []

    def scroll(hwnd: int, notches: int) -> bool:
        sent.append(notches)
        return len(sent) == lost + 1 or FakeCmore.scroll(fake, hwnd, notches)

    monkeypatch.setattr(fake, "scroll", scroll)
    reader.number = 7
    pages = [fake.capture(1)]
    pages += reader._more_pages(pages[0])
    assert sent == [*normal[: lost + 1], *normal[lost:]]
    assert reader.scrolled_again == [{"object": 7, "notches": normal[lost]}]
    assert fake.start == 0
    found = [row[5][:1][0] for row in es.join_pages(pages)]
    assert [shade for shade in found if shade >= 10] == fake.rows


def test_no_message_goes_out_while_cmore_shows_a_dialog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(es, "GRACE", 0)
    fake = FakeCmore(70)
    fake.dialog = True
    reader = fake.reader()
    screen: Any = "screen"
    camera: Any = SimpleNamespace(
        show=lambda *_: fake.sent.append("show"),
        close=lambda *_: fake.sent.append("close"),
        opened={screen},
    )
    for step in (
        lambda: reader._select(1, "0123456789 1|Button", 1),
        lambda: reader._scroll(3),
        lambda: reader._more_pages(fake.capture(1)),
        lambda: reader._show(camera, screen, screen),
        lambda: reader._close(camera, screen),
    ):
        with pytest.raises(es.RunnerError, match="C-more shows the window 'Error'"):
            step()
    assert fake.sent == []


def test_a_dialog_after_a_selection_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(es, "GRACE", 0)
    fake = FakeCmore(70)
    monkeypatch.setattr(fake, "select", lambda *_: setattr(fake, "dialog", True))
    with pytest.raises(es.RunnerError, match="main window is disabled"):
        fake.reader()._select(1, "0123456789 1|Button", 1)


@pytest.mark.parametrize("dumped", [False, True])
def test_a_failure_dumps_the_windows_while_cmore_runs(
    dumped: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = []

    class Desktop(es.SheetDesktop):
        def __init__(self) -> None:
            pass

        def file_version(self, exe: Path) -> tuple[int, int, int, int]:
            return 9, 3, 0, 0

    class Session:
        answered: list[dict] = []
        dumps: list[str] = []
        settings = None

        def __init__(self, desktop: object, pid: int, out: Path) -> None:
            self.out = out

        def dump(self, label: str) -> Path:
            events.append(f"dump {label}")
            return self.out / "record" / "01_stopped.json"

    @contextmanager
    def session(*_: object, **__: object):
        try:
            yield Desktop(), 1
        finally:
            events.append("C-more ended")

    def convert(*args: Any) -> None:
        args[-1].append({"object": 1, "notches": 3})
        raise es.RunnerError("The list is gone.", Path("earlier.json") if dumped else None)

    monkeypatch.setattr(cd, "cmore_session", session)
    monkeypatch.setattr(es, "_Session", Session)
    monkeypatch.setattr(es, "_convert", convert)
    monkeypatch.setattr(cr, "find_crashes", lambda *_, **__: [])
    monkeypatch.setattr(cr, "other_ea_pgm", lambda _: False)
    result = es.run_sheet(sheet_of(1), tmp_path, lock_path=tmp_path / "cmore.lock")
    assert events == (["C-more ended"] if dumped else ["dump stopped", "C-more ended"])
    assert "The list is gone." in result["error"]
    assert ("record/01_stopped.json" in result["error"]) != dumped
    saved = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert saved["scrolled_again"] == [{"object": 1, "notches": 3}]


# ---------------------------------------------------------------- the desktop and the command


def test_a_call_that_hangs_ends_cmore() -> None:
    ended = threading.Event()

    class Fake(es.SheetDesktop):
        def __init__(self) -> None:
            self._thread = ThreadPoolExecutor(max_workers=1)
            self._call_timeout = 0.05

        def _end_processes(self) -> None:
            ended.set()

    hanging: Any = SimpleNamespace(capture=lambda _: ended.wait(30))
    system = es._OnDesktop(Fake(), hanging)
    with pytest.raises(es.cd.DesktopError, match="did not answer"):
        system.capture(1)
    assert ended.is_set()


def test_scroll_refuses_a_window_of_another_process() -> None:
    class Fake(es.SheetDesktop):
        def __init__(self) -> None:
            pass

        def window_pid(self, hwnd: int) -> int:
            return 7

        def launched(self) -> set[int]:
            return {8}

    with pytest.raises(cr.RunnerError, match="scroll"):
        inspect.unwrap(es.SheetDesktop.scroll)(Fake(), 1, 5)


def test_a_dry_run_writes_the_project_and_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cd, "cmore_session", lambda *_, **__: pytest.fail("It started C-more."))
    sheet = tmp_path / "sheet.csv"
    sheet.write_text("type,setting,value\nRectangle,LINEWIDTH,3\n", encoding="utf-8")
    out = tmp_path / "out"
    assert es.main([str(sheet), "--dry-run", "--out", str(out)]) == 0
    assert capsys.readouterr().out.startswith("4 objects on 1 screens, with 0 tags.")
    screen, _ = parse_project((out / "sheet.eap9").read_bytes()).screens
    assert [obj.type_name for obj in screen.objects] == ["Rectangle"] * 4
    # The folder is not empty any more.
    assert es.main([str(sheet), "--dry-run", "--out", str(out)]) == 2
    assert "is not an empty folder" in capsys.readouterr().err


def test_a_wrong_sheet_ends_with_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert es.main(["--type", "Swich", "--out", str(tmp_path / "out")]) == 2
    assert "no type 'Swich'" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_a_held_lock_ends_with_2_and_leaves_the_folder_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = tmp_path / "cmore.lock"
    lock.write_text("another run\n", encoding="utf-8")
    monkeypatch.setattr(cd, "default_lock_path", lambda: lock)
    monkeypatch.setattr(cd, "cmore_session", lambda *_, **__: pytest.fail("It started C-more."))
    monkeypatch.setattr(sys, "platform", "win32")
    sheet = tmp_path / "sheet.csv"
    sheet.write_text("type,setting,value\nRectangle,LINEWIDTH,3\n", encoding="utf-8")
    assert es.main([str(sheet), "--out", str(tmp_path / "out")]) == 2
    assert "says 'another run'" in capsys.readouterr().err
    assert list((tmp_path / "out").iterdir()) == []
    assert lock.read_text(encoding="utf-8") == "another run\n"


@pytest.mark.cmore
def test_a_sheet_of_two_types_in_cmore(tmp_path: Path) -> None:
    rows = [
        es.Row("Switch", "TAGID", "", True),
        es.Row("Switch", "OBJECTSTYLE", "3"),
        es.Row("Switch", "DESCRIPTION", "Abc"),
        es.Row("Switch", "WIDTH", "137"),
        es.Row("Rectangle", "LINECOLOR", "9"),
        # The table has no node for it, and C-more shows no effect.
        es.Row("Rectangle", "TURN", "0"),
    ]
    result = es.run_sheet(es.build_sheet(rows, TABLE), tmp_path)
    assert result["error"] is None, result
    assert (result["status"], result["unequal_copies"]) == ("ok", [])
    objects = result["objects"]
    assert [o["problems"] for o in objects] == [[]] * 11
    assert [o["cmore_type"] for o in objects[:6]] == ["Button/Indicator"] * 6
    findings = {(o["type"], o["setting"]): o["finding"] for o in objects if o["setting"]}
    assert findings == {
        ("Switch", "OBJECTSTYLE"): "picture changed",
        ("Switch", "DESCRIPTION"): "only the Property List changed",
        ("Switch", "WIDTH"): "picture changed",
        ("Rectangle", "LINECOLOR"): "picture changed",
        ("Rectangle", "TURN"): "nothing visible changed",
    }
    saved = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert saved["status"] == "ok"
    assert (tmp_path / "changes1.png").is_file()
