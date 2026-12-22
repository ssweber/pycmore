"""Tests of the table of EA9 settings, devtools/ea9_settings.json, and of its generator.

Most tests read only the committed files. The test marked ``ea9`` reads the DLLs of the installed
EA9 editor. It runs only with ``PYCMORE_EA9=1`` set. It starts no EA-PGM.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

import pytest

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import cmore_desktop as cd  # noqa: E402
import ea9_bindings as eb  # noqa: E402

TEXT = eb.TABLE.read_text(encoding="utf-8")
TABLE = json.loads(TEXT)
KNOWN = json.loads((DEVTOOLS / "ea9_known_holes.json").read_text(encoding="utf-8"))
JUDGED = ["PushButton", "IndicatorLight", "NumericEntry"]


def rows() -> list[tuple[str, dict[str, Any]]]:
    return [(kind, row) for kind, entry in TABLE["kinds"].items() for row in entry["settings"]]


def test_the_known_holes_name_the_judged_kinds() -> None:
    assert sorted(KNOWN) == sorted(JUDGED)


@pytest.mark.parametrize("kind", JUDGED)
def test_each_hole_has_a_reason_and_each_reason_a_hole(kind: str) -> None:
    assert sorted(eb.find_holes(TABLE["kinds"][kind])) == sorted(KNOWN[kind])
    assert all(reason.endswith(".") for reason in KNOWN[kind].values())


def test_the_table_is_sorted_and_has_no_id_twice() -> None:
    assert list(TABLE["kinds"]) == sorted(TABLE["kinds"])
    assert not set(TABLE["kinds"]) & set(TABLE["not_loaded"])
    for kind, entry in TABLE["kinds"].items():
        ids = [row["id"] for row in entry["settings"]]
        assert ids, kind
        assert ids == sorted(set(ids)), kind
        assert entry["dialogs"] == sorted(set(entry["dialogs"])), kind
        assert entry["class"], kind


def test_the_file_has_the_format_of_the_generator() -> None:
    assert eb.format_table(TABLE) == TEXT


def test_type_and_array_agree_with_the_id() -> None:
    numbers = {"bool": 1, "byte": 2, "int16": 3, "int32": 4, "double": 5, "string": 6}
    for kind, row in rows():
        assert numbers[row["type"]] == row["id"] // 4096 % 8, (kind, row["id"])
        assert row["array"] is (row["id"] >= 0x8000), (kind, row["id"])


def test_each_node_has_a_path_and_each_choice_a_number() -> None:
    for kind, row in rows():
        for node in row["nodes"]:
            assert node["path"] and node["element"], (kind, row["id"])
            assert all(value.lstrip("-").isdigit() for value in node.get("values", {}))


def test_the_dlls_name_every_id_in_the_sample_projects() -> None:
    assert not [(kind, row["id"]) for kind, row in rows() if row["in_samples"] > row["in_dll"]]
    assert sum(row["in_samples"] for _, row in rows()) > 100


def test_find_holes_reports_every_sort_of_hole() -> None:
    entry = copy.deepcopy(TABLE["kinds"]["PushButton"])
    before = set(eb.find_holes(entry))
    entry["dialogs"].append("General/Edit")
    entry["tree_stopped"] = "exit 0xc0000005"
    by_id = {row["id"]: row for row in entry["settings"]}
    by_id[4606]["nodes"] = []
    by_id[4697]["in_dll"] = False
    by_id[9843]["nodes"][0]["values"] = {}
    assert set(eb.find_holes(entry)) - before == {
        "dialog: General/Edit",
        "tree stopped: exit 0xc0000005",
        "no node: 4606",
        "not in the DLL: 4697",
        "no choices: 9843 General/Object Type",
    }


def test_each_node_says_which_kind_of_value_it_has() -> None:
    unknown = {
        (kind, hole.removeprefix("unknown kind of value: "))
        for kind, entry in TABLE["kinds"].items()
        for hole in eb.find_holes(entry)
        if hole.startswith("unknown kind of value: ")
    }
    # Each of these is a check box for an ID whose type is not bool.
    assert unknown == {
        ("Circle", "14010 General/Fill (Bool)"),
        ("DataChart", "12583 X-Axis/Divisions/Tick Text/Tick Text Color (Bool)"),
        ("DataChart", "47160 Y-Axis 1/Divisions/Tick Text/Tick Text Color (Bool)"),
        ("DataChart", "47160 Y-Axis 2/Divisions/Tick Text/Tick Text Color (Bool)"),
        ("Line", "14010 General/Line Color (Bool)"),
        ("Rectangle", "14010 General/Fill (Bool)"),
        ("Triangle", "14010 General/Fill (Bool)"),
    }


@pytest.mark.parametrize(
    ("node", "holes"),
    [
        ({"element": "Novel"}, ["unknown kind of value: 9853 A (Novel)"]),
        # A choice of an unknown class stays a hole, also if the script read values for it.
        (
            {"element": "NovelCombo", "values": [[0, "A"]]},
            ["unknown kind of value: 9853 A (NovelCombo)"],
        ),
        ({"element": "Bool"}, ["unknown kind of value: 9853 A (Bool)"]),
        ({"element": "Alignment"}, ["no choices: 9853 A"]),
        ({"element": "DisplayFrameEx"}, ["no choices: 9853 A"]),
        ({"element": "Numeric"}, ["no limits: 9853 A"]),
        ({"element": "NumericSpin", "limits": "tag"}, ["no limits: 9853 A"]),
        ({"element": "NumericSpin", "min": 0, "max": 0}, []),
        ({"element": "Text"}, ["no limits: 9853 A"]),
        ({"element": "Tag"}, []),
        ({"element": "Color"}, ["no limits: 9853 A"]),
        ({"element": "Keypad", "keypad": "Numeric"}, ["no choices: 9853 A"]),
    ],
)
def test_a_value_that_the_generator_does_not_know_is_a_hole(
    node: dict[str, Any], holes: list[str]
) -> None:
    tree = make_tree({"id": 9853, "path": "A", "index": 0, **node})
    assert eb.find_holes(eb.make_kind([9853], [tree], {}, set(), {})) == holes


def test_a_new_kind_of_value_is_a_hole_until_the_table_has_its_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(eb.VALUES, "Novel", "novel thing")
    tree = make_tree({"id": 9853, "path": "A", "index": 0, "element": "Novel"})
    assert eb.find_holes(eb.make_kind([9853], [tree], {}, set(), {})) == ["no limits: 9853 A"]
    known = {"Novel": {"min": 0, "max": 3}}
    assert eb.find_holes(eb.make_kind([9853], [tree], {}, set(), known)) == []


@pytest.mark.parametrize(
    "change",
    [
        {"effects": [[0, None], [0, None]]},
        {"effects": [[0, "Solid"], [0, "Horizontal1"]]},
        {"effects": []},
        {"colors": []},
        {"colors": [0, 2]},
        {"no_fill": []},
    ],
)
def test_a_palette_with_a_gap_is_refused(
    change: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    palette = {"colors": [0, 1], "no_fill": [255], "effects": [[0, "Solid"], [16, "Horizontal1"]]}
    lines = ['[["DISPID_EZ_LOCK", 4606]]', json.dumps(palette)]
    monkeypatch.setattr(eb, "run_script", lambda *args: (lines, None))
    assert eb.read_library(Path())[0] == {4606: ["LOCK"]}
    lines[1] = json.dumps(palette | change)
    with pytest.raises(RuntimeError):
        eb.read_library(Path())


def test_a_color_and_its_effect_have_the_numbers_of_the_pickers() -> None:
    effects = TABLE["lists"]["fill effects"]
    assert len(effects) == 55 and effects["0"] == "Solid" and effects["3891"]
    assert not {"1", "20"} & set(effects)
    nodes = [node for _, row in rows() for node in row["nodes"]]
    colors = [node for node in nodes if node.get("value") == "color"]
    assert {(node["min"], node["max"]) for node in colors} == {(0, 127)}
    assert {node.get("no_fill") for node in colors} == {None, 255}
    assert {node["list"] for node in nodes if node.get("role") == "effect"} == {"fill effects"}


def test_read_frames_takes_the_frames_in_the_order_of_the_editor(tmp_path: Path) -> None:
    ini = tmp_path / "frame.ini"
    ini.write_bytes(
        b"[Group]\n0=Basic\n[FrameDefine]\n0=0,None,a.bmp,0\n2=200,Aqua,b.bmp,2\n"
        b"25=100,3D1,c.bmp,1\n3=broken\n'\x82\xdc\n[Frame]\n13=Emboss2,d.bmp,Emboss Frame\n"
    )
    frames = eb.read_frames(ini)
    assert list(frames.items()) == [("0", "None"), ("25", "3D1"), ("2", "Aqua")]
    assert eb.read_frames(tmp_path / "missing.ini") == {}


def test_an_alignment_with_three_choices_has_only_those() -> None:
    choices = {
        (node["mode"], tuple(node["values"]))
        for _, row in rows()
        for node in row["nodes"]
        if node["element"] == "Alignment"
    }
    assert choices == {("MODE_3WAY", ("3", "4", "5")), ("MODE_9WAY", tuple("012345678"))}


def test_a_kind_that_did_not_load_keeps_its_sample_ids() -> None:
    group = TABLE["not_loaded"]["Group"]
    assert group["reason"] == "no DLL"
    assert [(row["id"], row["in_dll"], row["in_samples"]) for row in group["settings"]] == [
        (25078, False, True)
    ]


@pytest.mark.parametrize("command", ["dump", "check"])
def test_a_failed_read_does_not_exit_like_a_difference(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> dict[str, Any]:
        raise RuntimeError("no sample projects")

    monkeypatch.setattr(eb, "build_table", fail)
    assert eb.main([command]) == 2


def test_check_exits_with_1_for_a_difference(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(eb, "build_table", lambda: {**TABLE, "editor": "6.80.0.1"})
    assert eb.main(["check"]) == 1


def make_node(number: int, path: str, **more: Any) -> dict[str, Any]:
    return {"id": number, "path": path, "index": 0, "element": "Bool", **more}


def make_tree(*nodes: dict[str, Any], stopped: str | None = None) -> dict[str, Any]:
    return {"class": "ObjDefine_Test", "stopped": stopped, "nodes": list(nodes)}


def test_the_second_tree_adds_what_follows_the_password_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lock, password = make_node(4606, "Lock"), make_node(5147, "Password")
    first = make_tree(lock, password, stopped="ArgumentOutOfRangeException")
    second = make_tree(lock, make_node(5097, "Visibility Option"))
    calls = []

    def read_tree(folder: Path, kind: str, *options: str) -> dict[str, Any]:
        calls.append(options)
        return second if options else first

    monkeypatch.setattr(eb, "read_tree", read_tree)
    trees = eb.read_trees(Path(), "Test")
    assert calls == [(), ("-NoPassword",)]
    entry = eb.make_kind([4606, 5097, 5147, 9245], trees, {4606: ["LOCK"]}, {4606}, {})
    assert entry["tree_stopped"] is None
    assert [(row["id"], len(row["nodes"])) for row in entry["settings"]] == [
        (4606, 1),
        (5097, 1),
        (5147, 1),
        (9245, 0),
    ]


def test_a_tree_that_stops_elsewhere_stays_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    stopped = make_tree(make_node(4606, "Lock"), stopped="NullReferenceException")
    monkeypatch.setattr(eb, "read_tree", lambda *args: stopped)
    trees = eb.read_trees(Path(), "Test")
    assert len(trees) == 1
    assert eb.make_kind([4606], trees, {}, set(), {})["tree_stopped"] == "NullReferenceException"


def test_a_crashed_process_costs_one_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(eb, "run_script", lambda *args: (['"ObjDefine_X"'], "exit 0xc0000005"))
    entry = eb.make_kind([4606], eb.read_trees(Path(), "X"), {}, set(), {})
    assert entry["class"] == "ObjDefine_X"
    assert eb.find_holes(entry) == ["tree stopped: exit 0xc0000005", "no node: 4606"]


def test_make_kind_keeps_effects_dialogs_and_ids_that_the_dll_lacks() -> None:
    tree = make_tree(
        make_node(12527, "Label/Back Color", element="Color", effect=12891),
        make_node(0, "General/Edit", dialog=True),
        make_node(0, "Position/Left"),
        make_node(9853, "Data Type", element="IntCombo", values=[]),
    )
    entry = eb.make_kind([12527, 12891], [tree], {}, {9860}, {})
    by_id = {row["id"]: row for row in entry["settings"]}
    assert list(by_id) == [9853, 9860, 12527, 12891]
    assert by_id[12891]["nodes"] == [
        {
            "path": "Label/Back Color",
            "index": 0,
            "element": "Color",
            "role": "effect",
            "value": "fill effect",
        }
    ]
    assert eb.find_holes(entry) == [
        "dialog: General/Edit",
        "not in the DLL: 9853",
        "no choices: 9853 Data Type",
        "not in the DLL: 9860",
        "no node: 9860",
        "no limits: 12527 Label/Back Color",
        "no limits: 12891 Label/Back Color",
    ]


def test_another_version_of_the_editor_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cd, "read_file_version", lambda exe: (6, 52, 0, 0))
    with pytest.raises(cd.VersionError):
        eb.build_table()


def test_compare_tables_names_what_differs() -> None:
    changed = copy.deepcopy(TABLE)
    changed["kinds"]["PushButton"]["settings"][0]["names"] = ["OTHER"]
    changed["kinds"]["QR"]["class"] = None
    del changed["kinds"]["Line"]
    first = TABLE["kinds"]["PushButton"]["settings"][0]["id"]
    assert eb.compare_tables(TABLE, TABLE) == []
    assert eb.compare_tables(TABLE, changed) == [
        "Line is only in the file",
        f"PushButton: settings {first} differ",
        "QR: class differs",
    ]


@pytest.mark.ea9
def test_the_table_equals_the_installed_editor(capsys: pytest.CaptureFixture[str]) -> None:
    code = eb.main(["check"])
    assert code == 0, capsys.readouterr()
