"""See which tag of a project an import uses, in the EA9 editor and in C-more Micro.

    uv run python spike/eap9/import_values.py {ea9,micro} OUT

OUT is a new folder. The run makes a project and a file of screens there, changes the rows of their tags as
the table V says, and imports the file on the hidden desktop. It prints the tags after the import with their
uses, and writes OUT/result.json. docs/research/screen-import-tags.md has the results.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools")]

import import_screens as ea9_import  # noqa: E402
import micro_import_screens  # noqa: E402

from pycmore.ea9._container import EA9, MICRO, format_container, parse_container  # noqa: E402
from pycmore.live._add_screens import panel_size  # noqa: E402
from pycmore.live._cmore import canvas, select_target  # noqa: E402
from pycmore.live._jet import JetDatabase, Param, Statement  # noqa: E402
from pycmore.live._project import DATA_TYPES  # noqa: E402
from pycmore.live._screenshot import png  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    Panel,
    Screen,
    box,
    lamp,
    numeric_display,
    recipe_table_button,
    row,
    text_display,
    text_lookup,
    write_ea9,
    write_micro,
)
from pycmore.tags import Tag, TagDataType  # noqa: E402
from tests.test_cli_live import live_system, on_desktop, press_ok_in_tag_name_database  # noqa: E402
from tests.test_cli_programs_live import opened  # noqa: E402
from tests.test_cmore_runner import cd  # noqa: E402
from tests.test_undo_push_live import working_database  # noqa: E402

T = TagDataType
D, S16, U16, S32, TEXT = T.DISCRETE, T.SIGNED_INT_16, T.UNSIGNED_INT_16, T.SIGNED_INT_32, T.ASCII_STRING

# name: (type of the object, the project's cells or None, the file's cells). "n" is the name there.
Cells = dict[str, Any]


def c(memory: str, address: str, **more: Any) -> Cells:
    return {"d": 2, "MemoryType": memory, "Address": address, **more}


INT: Cells = {"d": 1, "MemoryType": "", "Address": ""}
V: dict[str, tuple[TagDataType, Cells | None, Cells]] = {
    "SAME": (D, c("C", "1"), c("C", "1")),
    "LOWER": (D, c("C", "2", n="Lower"), c("C", "2")),
    "ZEROS": (D, c("X", "001"), c("X", "1")),
    "ADDR": (D, c("C", "3"), c("C", "4")),
    "TYPE": (S16, c("DS", "1", t=S16), c("DS", "1", t=U16)),
    "COUNT": (TEXT, c("TXT", "1", DataCount=8), c("TXT", "1", DataCount=6)),
    "COUNT INT": (S16, c("DS", "2", DataCount=1), c("DS", "2", DataCount=2)),
    "RET": (S16, c("DS", "3"), c("DS", "3", Retentive=True)),
    "RET INT": (S16, {**INT, "Retentive": True}, dict(INT)),
    "INT SAME": (S16, dict(INT), dict(INT)),
    "INT PLC": (D, dict(INT), c("C", "5")),
    "PLC INT": (D, c("C", "6"), dict(INT)),
    "INT CELL": (D, {**INT, "MemoryType": "C", "Address": "7"}, dict(INT)),
    "ARRAY FILE": (S16, c("DS", "4"), c("DS", "4", ArrayStart=0, ArrayEnd=5)),
    "ARRAY SAME": (S16, c("DS", "5", ArrayEnd=5), c("DS", "5", ArrayEnd=5)),
    "ARRAY END": (S16, c("DS", "6", ArrayEnd=5), c("DS", "6", ArrayEnd=6)),
    "ARRAY START": (S16, c("DS", "7", ArrayStart=1, ArrayEnd=5), c("DS", "7", ArrayEnd=5)),
    "BIT SAME": (D, c("DS", "8", Bit=3), c("DS", "8", Bit=3)),
    "BIT": (D, c("DS", "9", Bit=3), c("DS", "9", Bit=4)),
    "FLAG SAME": (D, c("T", "1", Flag=2), c("T", "1", Flag=2)),
    "FLAG": (D, c("T", "2", Flag=2), c("T", "2", Flag=1)),
    "SPLIT": (S16, c("DS1", "0"), c("DS", "10")),
    "NEW": (D, None, c("C", "20")),
    "NEW INT": (S16, None, dict(INT)),
    "SAME PLACE": (D, None, c("C", "1")),
    # Another PLC in the project and in the file, both with the number 3.
    "OTHER SAME": (S16, c("S16", "000001", d=3), c("S16", "000001", d=3)),
    "OTHER NEW": (S16, None, c("S16", "000009", d=3)),
}
DEVICES = {1: 1, 2: 2, 3: 3}


def param(value: object) -> Param:
    kinds = ((bool, "Boolean"), (int, "Integer"), (str, "VarWChar"))
    return Param(next(k for t, k in kinds if isinstance(value, t)), value)


def rewrite(path: Path, micro: bool, change: Any) -> None:
    form = MICRO if micro else EA9
    box = parse_container(path.read_bytes(), form)
    sections = list(box.sections)
    section = sections[6]
    with tempfile.TemporaryDirectory() as folder:
        mdb = Path(folder) / "x.mdb"
        mdb.write_bytes(section[48:])
        db = JetDatabase(mdb)
        db.write(change(db))
        sections[6] = section[:48] + mdb.read_bytes()
    path.write_bytes(format_container(replace(box, sections=tuple(sections)), form))



RECIPES = {"Cola": {"Q": 1}, "Water": {"Q": 2}}


def make(path: Path, micro: bool, in_file: bool, number: int, title: str, size: Any = None) -> None:
    size = size or (PANEL_EA3_4IN if micro else PANEL_7IN)
    names = list(V)
    tags = [
        Tag(f"T{n}", V[name][0], data_count=8 if V[name][0] == TEXT else 1)
        for n, name in enumerate(names, 1)
    ]
    messages = None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with Panel(size, tags=tags if micro else [*tags, Tag("Q", S16)]) as hmi:
            with Screen(number, title):
                w, h = (90, 38) if micro else (150, 60)
                if in_file:
                    for n, tag in enumerate(tags):
                        at = (2 + (w + 4) * (n % 5), 2 + (h + 4) * (n // 5), w, h)
                        if tag.data_type == D:
                            lamp("", tag=tag.tag_name, at=at)
                        elif tag.data_type == TEXT:
                            text_display("", longest_text=4, tag=tag.tag_name, at=at)
                        else:
                            numeric_display("", tag=tag.tag_name, digits=2, at=at)
                else:
                    box(at=(2, 2, w, h))
            if not micro:
                with Screen(number + 1, "Recipe"), row():
                    values = RECIPES if in_file else {**RECIPES, "Cola": {"Q": 7}}
                    recipe_table_button("Sheet", sheet="Drinks", recipes=values)
            elif in_file:
                with Screen(number + 1, "Lookup"), row():
                    text_lookup("Step", tag="T10")
        if micro:
            messages = {1: "Idle", 2: "Running", 5: "New"} if in_file else {1: "Idle", 2: "Old", 9: "Nine"}
            write_micro(path, hmi, messages=messages)
        else:
            write_ea9(path, hmi)

    def change(db: JetDatabase) -> list[Statement]:
        device = db.query("SELECT * FROM [Device] ORDER BY [DeviceID]").dicts()
        base = next(r for r in device if r["DeviceID"] == 2) if len(list(device)) > 1 else None
        rows = db.query("SELECT * FROM [Device] WHERE [DeviceID] = 2").dicts()
        found = list(rows)
        out: list[Statement] = []
        source = found[0] if found else dict(base or {})
        row3 = {**source, "DeviceID": 3, "DeviceName": "PACK", "Protocol": 212}
        row3 = {k: v for k, v in row3.items() if v is not None}
        columns = ", ".join(f"[{k}]" for k in row3)
        out.append(
            Statement(
                f"INSERT INTO [Device] ({columns}) VALUES ({', '.join('?' * len(row3))})",
                [param(v) for v in row3.values()],
            )
        )
        for tag_id, name in enumerate(names, 1):
            cells = V[name][2 if in_file else 1]
            if cells is None:
                out.append(Statement(f"DELETE FROM [Tag] WHERE [TagID] = {tag_id}", []))
                continue
            cells = dict(cells)
            sets = {"TagName": cells.pop("n", name), "DeviceID": cells.pop("d")}
            if kind := cells.pop("t", None):
                sets["DataType"] = DATA_TYPES.index(kind)
            sets.update(cells)
            text = ", ".join(f"[{k}] = ?" for k in sets)
            out.append(
                Statement(f"UPDATE [Tag] SET {text} WHERE [TagID] = {tag_id}", [param(v) for v in sets.values()])
            )
        return out

    rewrite(path, micro, change)


def user_tags(s: Any) -> dict[int, dict[str, Any]]:
    db = JetDatabase(working_database(s.desktop, s.pid))
    return {r["TagID"]: r for r in db.query("SELECT * FROM [Tag] WHERE [TagID] < 30001").dicts()}


def messages(s: Any) -> list[Any]:
    db = JetDatabase(working_database(s.desktop, s.pid))
    return [(r["MsgID"], r["String1"]) for r in db.query("SELECT * FROM [Message] ORDER BY [MsgID]").dicts()]


def devices(s: Any) -> list[Any]:
    db = JetDatabase(working_database(s.desktop, s.pid))
    return [(r["DeviceID"], r["DeviceName"], r["Protocol"]) for r in db.query("SELECT * FROM [Device] ORDER BY [DeviceID]").dicts()]


def slim(r: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in r.items() if k not in ("TagID",)}


def keep_folder(s: Any, out: Path, label: str) -> None:
    root = s.desktop.temp_folder
    listing = []
    for file in sorted(root.rglob("*")):
        if file.is_file():
            listing.append(f"{file.stat().st_size:9} {file.relative_to(root)}")
            if file.stat().st_size < 400_000 and file.suffix.lower() != ".mdb":
                copy = out / f"folder_{label}" / file.relative_to(root)
                copy.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copyfile(file, copy)
                except OSError as error:
                    listing.append(f"   not copied: {error}")
    (out / f"folder_{label}.txt").write_text("\n".join(listing), encoding="utf-8")


def measured(s: Any, out: Path, label: str) -> Any:
    system = live_system(s.desktop)

    def look() -> Any:
        target = select_target(system, pid=s.pid)
        hwnd, title = canvas(system, target)
        capture = system.capture(hwnd)
        if capture:
            (out / f"canvas_{label}.png").write_bytes(png(capture))
        return panel_size(system, target), title, capture and (capture.width, capture.height)

    try:
        return on_desktop(s.desktop, look)
    except Exception as error:  # noqa: BLE001
        return repr(error)


def main() -> None:
    micro, out = sys.argv[1] == "micro", Path(sys.argv[2])
    out.mkdir(parents=True)
    editor = cd.MICRO if micro else cd.EA9
    end = editor.suffix
    project, source = out / f"project{end}", out / f"source{end}"
    make(project, micro, False, 1, "Main")
    make(source, micro, True, 1, "Taken")
    result: dict[str, Any] = {}
    if sys.argv[3:] == ["--files"]:  # Only make the files.
        return

    def bring(s: Any, boxes: list[str]) -> None:
        if micro:
            micro_import_screens.import_screens(s, source, ["001 - Taken", "002 - Lookup"], boxes)
        else:
            result["listed"] = ea9_import.import_screens(s, source, True)

    with opened(editor, project, out / "session") as s:
        result["devices_before"] = devices(s)
        keep_folder(s, out, "before")
        result["size"] = measured(s, out, "before")
        before = user_tags(s)
        result["messages"] = [messages(s)]
        bring(s, ["Tag Name Database"])
        result["messages"].append(messages(s))
        on_desktop(s.desktop, lambda: press_ok_in_tag_name_database(s.desktop, s.pid))
        after = user_tags(s)
        keep_folder(s, out, "after")
        result["devices_after"] = devices(s)
        by_name = {r["TagName"]: r for r in after.values()}
        old = {r["TagName"] for r in before.values()}
        table = {}
        for name in V:
            hits = {
                n: {"old": n in old, "ref": r["Ref"], "device": r["DeviceID"],
                    "cells": [r[k] for k in ("MemoryType", "Address", "Bit", "Flag", "ArrayStart", "ArrayEnd", "DataType", "DataCount", "Retentive")]}
                for n, r in by_name.items()
                if n.partition("(")[0].upper() == name
            }
            table[name] = hits
        result["tags"] = table
        if micro:
            bring(s, ["Tag Name Database", "Message Database"])
            result["messages"].append(messages(s))
        saved = out / f"merged{end}"
        s.save_as(saved)
        keep_folder(s, out, "saved")
    text = json.dumps(result, indent=1, default=str)
    (out / "result.json").write_text(text, encoding="utf-8")
    for name, hits in result["tags"].items():
        print(name, "|", "; ".join(f"{n} {'old' if h['old'] else 'ADDED'} ref={h['ref']} dev={h['device']} {h['cells']}" for n, h in hits.items()))
    for key in result:
        if key != "tags":
            print(key, result[key])


if __name__ == "__main__":
    main()
