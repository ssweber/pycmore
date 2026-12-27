"""Live test of the tags of ten kinds of PLC, from `pycmore pull` through a screen and `push` to `undo`.

    PYCMORE_LIVE=1 uv run pytest tests/test_plcs_live.py

It runs in C-more 9.03, in the EA9 editor 6.80 and in C-more Micro 4.51. The project has a PLC of each kind that the
program has, with two tags each. C-more Micro has at most four kinds on Ethernet, so its PLCs are in two projects.

- `push` adds a tag for each form of an address and changes one, and its rows are those of the program's own import.
- The program's export has the texts of `tags.csv`, except for the forms that `Row.export` names.
- An import of that export, and one of screens with the tags, adds no second tag.
- `undo` takes everything out again.

With `PYCMORE_FIXTURES=1` too, it writes the exports of C-more 9.03 to `tests/fixtures/cmore/v9.03/plcs/`.
"""

from __future__ import annotations

import json
import os
import shutil
import warnings
from collections.abc import Generator
from contextlib import contextmanager, nullcontext
from dataclasses import astuple
from pathlib import Path
from typing import Any

import pytest

from pycmore._addresses import address_cells
from pycmore._plcs import micro_problem
from pycmore.live._project import read_project
from pycmore.live._workspace import pull
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutWarning,
    lamp,
    panel,
    row,
    screen,
    write_ea9,
    write_micro,
)
from pycmore.tags import Cells, Device, Tag, TagDataType, read_tags_csv, write_tags_csv
from tests import plc_addresses as plcs
from tests import plc_spellings as spellings
from tests import test_cli_ea9_live as ea9_live
from tests import test_cli_micro_live as micro_live
from tests.live_fakes import FakeDatabase, _tag, project_tables
from tests.test_cli_ea9_live import rows, run, without_uses
from tests.test_cli_live import on_desktop, press_ok_in_tag_name_database
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_undo_push_live import open_project

import import_screens as cm5_import  # isort: skip  # `tests.test_cmore_runner` puts devtools on the path.
import micro_import_screens  # isort: skip
import micro_state  # isort: skip

pytestmark = pytest.mark.cmore

T = TagDataType
Tables = dict[str, list[str]]
KINDS = {"cm5": cr.KINDS, "ea9": cr.EA9_KINDS, "micro": cr.MICRO_KINDS}
CLICK, CLICK_SERIAL, PRODUCTIVITY, PRODUCTIVITY_SERIAL = 113, 107, 212, 201
_CLICK_TAGS = [
    (T.DISCRETE, "C77"),
    (T.DISCRETE, "X001"),
    (T.SIGNED_INT_16, "DS100"),
    (T.FLOATING_PT_32, "DF5"),
    (T.ASCII_STRING, "TXT9"),
]
_PRODUCTIVITY_TAGS = [
    (T.DISCRETE, "C000010"),
    (T.DISCRETE, "S16000003/04"),
    (T.DISCRETE, "AR2US8000007(8)(9)/01"),
    (T.DISCRETE, "DI0.1.1.5"),
    (T.SIGNED_INT_16, "S16000001"),
    (T.UNSIGNED_INT_16, "S16000002"),
    (T.BCD_INT_32, "BCD32000004"),
    (T.FLOATING_PT_32, "AR1F32000005(6)"),
    (T.ASCII_STRING, "STR000010"),
]
#: The data type and the text of each tag that the push adds, by the protocol.
ADDED = {
    **dict.fromkeys((CLICK, CLICK_SERIAL), _CLICK_TAGS),
    **dict.fromkeys((PRODUCTIVITY, PRODUCTIVITY_SERIAL), _PRODUCTIVITY_TAGS),
    **{p: [(each.data_type, each.text) for each in found] for p, found in plcs.ADDRESSES.items()},
}
#: The address of the tag that the push changes, before and after.
CHANGED = {
    **dict.fromkeys((CLICK, CLICK_SERIAL), ("C5", "C6")),
    **dict.fromkeys((PRODUCTIVITY, PRODUCTIVITY_SERIAL), ("S16000009/03", "US16000009/15")),
    **dict.fromkeys((plcs.ECOM, plcs.K_SEQUENCE), ("V3000/03(03)", "V3001/09(11)")),
    plcs.DO_MORE: ("V50/03", "T5.Done"),
    plcs.MODBUS: ("40050/03", "30051/12"),
    plcs.MICROLOGIX: ("T4:5.DN", "N7:5/12"),
    plcs.S7: ("DB.DBX5.0/03", "M50/07"),
}
#: The texts that the export has in place of those of `tags.csv`.
EXPORTED = {
    (protocol, each.text): each.export
    for protocol, found in plcs.ADDRESSES.items()
    for each in found
    if each.export
}
SERIAL = [CLICK_SERIAL, PRODUCTIVITY_SERIAL, plcs.K_SEQUENCE]
RUNS = [
    pytest.param("cm5", list(ADDED), id="cm5"),
    pytest.param("ea9", list(ADDED), id="ea9"),
    pytest.param("micro", [CLICK, PRODUCTIVITY, plcs.ECOM, *SERIAL], id="micro-1"),
    pytest.param("micro", [plcs.DO_MORE, plcs.MODBUS, plcs.MICROLOGIX], id="micro-2"),
]


def make(protocol: int, name: str, data_type: TagDataType, address: str) -> Tag:
    count = 20 if data_type == T.ASCII_STRING else 1
    return Tag(name, data_type, address, Device(protocol, f"P{protocol}"), data_count=count)


def old_tags(protocols: list[int]) -> list[Tag]:
    """Return the tags of the project. A screen uses KEPT, and nothing uses CHANGED."""
    return [
        make(p, f"{name}_{p}", T.DISCRETE, address)
        for p in protocols
        for name, address in (("KEPT", CHANGED[p][1]), ("CHANGED", CHANGED[p][0]))
    ]


def pushed_tags(protocols: list[int]) -> tuple[list[Tag], list[Tag]]:
    """Return the tags that the push adds, and those that it changes."""
    added = [
        make(p, f"NEW_{p}_{n:02}", data_type, address)
        for p in protocols
        for n, (data_type, address) in enumerate(ADDED[p], 1)
    ]
    return added, [make(p, f"CHANGED_{p}", T.DISCRETE, CHANGED[p][1]) for p in protocols]


def write_screens(path: Path, number: int, tags: list[Tag], workspace: Path) -> list[str]:
    """Write a screen for each PLC with a lamp for each bit in *tags*. Return the names of the screens."""
    micro, names = path.suffix == ".mgp", []
    # The rows are too wide, and two tags have one address. An import does not care.
    warnings.simplefilter("ignore", LayoutWarning)
    with panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=tags) as hmi:
        for plc in dict.fromkeys(tag.device for tag in tags if tag.device):
            title = f"{plc.name} {number}"
            names.append(f"{number:03} - {title}")
            bits = [t for t in tags if t.device == plc and t.data_type == T.DISCRETE]
            with screen(number, title):
                for start in range(0, len(bits), 5):
                    with row():
                        for tag in bits[start : start + 5]:
                            lamp(tag.tag_name[-2:], tag=tag)
            number += 1
    (write_micro if micro else write_ea9)(path, hmi, workspace=workspace)
    return names


def source_workspace(folder: Path, protocols: list[int], editor: cd.Editor) -> list[Tag]:
    """Write the workspace of a project with the PLCs and `old_tags`, and return the tags.

    No project has them yet. The function that writes screens copies the PLCs from this folder.
    """
    tables = project_tables()
    numbers = {protocol: number for number, protocol in enumerate(protocols, 2)}
    tables["Device"][1:] = [
        {"DeviceID": n, "DeviceName": f"P{protocol}", "Protocol": protocol}
        for protocol, n in numbers.items()
    ]
    for name in ("Tag", "Message", "Alarm", "AlarmEventTag", "AlarmActionAlarm"):
        tables[name] = []
    tags = old_tags(protocols)
    for number, tag in enumerate(tags, editor.user_tag_ids.start):
        assert tag.device is not None
        cells = address_cells(tag)
        more = {"Bit": cells.bit, "Flag": cells.flag}
        plc = numbers[tag.device.protocol]
        tables["Tag"].append(
            _tag(number, plc, tag.tag_name, 0, cells.memory, cells.address, **more)
        )
    db: Any = FakeDatabase(tables)
    project = read_project(db, editor)
    assert list(project.tags.values()) == tags
    pull(folder, "source", project)
    return tags


@contextmanager
def session(editor: cd.Editor, out: Path) -> Generator[cr.Session]:
    """Yield a session of the hidden program. In C-more Micro, check that it changes no file of the user."""
    if not editor.exe.is_file():
        pytest.fail(f"This test needs {editor.full_name}, and there is no {editor.exe}.")
    out.mkdir()
    micro = editor == cd.MICRO
    factory = {"desktop_factory": micro_live.ImportDesktop} if micro else {}
    guard: dict[str, Any] = {}
    with (
        cd.CmoreLock(
            cd.default_lock_path(), "live test of tags of other PLCs", micro=micro
        ) as lock,
        micro_state.guard(guard) if micro else nullcontext(),
        cd.cmore_session("tags of other PLCs", editor=editor, held=lock, **factory) as (d, pid),
    ):
        s = cr.Session(d, pid, out, cr.Settings(timeout=240), False, editor)
        s.start()
        yield s
    if micro:
        assert guard["changed_outside"]["files"] == []


def import_tags(s: cr.Session, path: Path) -> None:
    """Import *path* with Overwrite on. No row may be refused."""
    if s.editor == cd.CM5:
        log = path.with_suffix(".log.csv")
        outcome = cr.import_file(s, "import", cr.KINDS["tags"], path, True, log)
        assert outcome["log"] is None and cr.import_errors(outcome) == [], outcome
    elif s.editor == cd.EA9:
        assert ea9_live.import_table(s, "tags", path) == "Import Completed."
    else:
        micro_live.import_table(s, "tags", path)


def count_uses(s: cr.Session) -> None:
    """Let the program set `Tag.Ref`, as `push` does."""
    on_desktop(s.desktop, lambda: press_ok_in_tag_name_database(s.desktop, s.pid))


def comparable(tables: Tables) -> Tables:
    """Return *tables* with an empty text for null. The import of C-more Micro writes null for some."""
    result = {}
    for name, found in tables.items():
        plain = [{k: "" if v is None else v for k, v in json.loads(each).items()} for each in found]
        result[name] = sorted(json.dumps(each, sort_keys=True) for each in plain)
    return result


def tag_rows(tables: Tables) -> dict[str, dict[str, Any]]:
    """Return the rows of the table Tag by name, without the count of the uses."""
    found = map(json.loads, without_uses(tables)["Tag"])
    return {each["TagName"]: each for each in found}


def without_mark(text: str) -> str:
    """Return *text* without the character ' that C-more Micro exports before a Modbus address."""
    return text.removeprefix("'")


@pytest.mark.parametrize(("program", "protocols"), RUNS)
def test_the_tags_of_a_plc_go_the_whole_way(
    tmp_path: Path, program: str, protocols: list[int]
) -> None:
    editor = cd.EDITORS[program]
    suffix = ".mgp" if editor == cd.MICRO else ".eap9"
    out, source, workspace = (tmp_path / name for name in ("out", "source", "workspace"))
    old = source_workspace(source, protocols, editor)
    pushed = tmp_path / f"pushed{suffix}"
    kept = [tag for tag in old if tag.tag_name.startswith("KEPT")]
    write_screens(pushed, 1, old, source)
    added, changed = pushed_tags(protocols)
    wanted = {tag.tag_name: tag for tag in [*old, *added, *changed]}
    files = {"added": added, "changed": changed}
    for name, tags in files.items():
        write_tags_csv(tmp_path / f"{name}.csv", tags)

    with session(editor, out) as s:
        if editor == cd.CM5:
            open_project(s, pushed)
            pushed = tmp_path / "pushed.cmpv"
            s.save_as(pushed)
            s.close()
        imported = pushed.with_stem("imported")
        shutil.copyfile(pushed, imported)

        open_project(s, pushed)
        before = rows(s)
        assert set(tag_rows(before)) >= {tag.tag_name for tag in old}
        run(s, "pull", str(workspace))
        assert read_tags_csv(workspace / "tags.csv") == {tag.tag_name: tag for tag in old}
        write_tags_csv(workspace / "tags.csv", wanted)
        run(s, "push", str(workspace))
        by_push = rows(s)
        assert run(s, "diff", str(workspace))["changes"] == []
        run(s, "undo", str(workspace))
        assert without_uses(rows(s)) == without_uses(before)
        run(s, "push", str(workspace))
        assert rows(s) == by_push

        # A fresh pull has the texts of the export, and an import of the export changes only the forms of `EXPORTED`.
        run(s, "pull", str(tmp_path / "again"))
        assert read_tags_csv(tmp_path / "again" / "tags.csv") == wanted
        exported = cr.export_kind(s, "export", KINDS[program]["tags"], "exported")
        texts = {n: without_mark(t.address) for n, t in read_tags_csv(exported).items()}
        assert texts == {
            name: EXPORTED.get((tag.device.protocol, tag.address), tag.address)
            for name, tag in wanted.items()
            if tag.device
        }
        if program == "cm5" and os.environ.get("PYCMORE_FIXTURES") == "1":
            write_fixtures(exported, tag_rows(by_push))

        # Screens that use the tags add none.
        screens = tmp_path / f"screens{suffix}"
        names = write_screens(screens, 101, list(wanted.values()), tmp_path / "again")
        saved = out / f"saved{pushed.suffix}"
        s.save_as(saved)
        s.close()
        if editor == cd.CM5:
            open_project(s, screens)
            screens = screens.with_suffix(".cmpv")
            s.save_as(screens)
            s.close()
        open_project(s, saved)
        assert tag_rows(rows(s)) == tag_rows(by_push)
        if editor == cd.MICRO:
            micro_import_screens.import_screens(s, screens, names, ["Tag Name Database"])
        else:
            assert len(cm5_import.import_screens(s, screens, True)) == len(names)
        after_screens = rows(s)
        assert tag_rows(after_screens) == tag_rows(by_push)
        assert after_screens["Device"] == by_push["Device"]
        import_tags(s, exported)
        now, then = tag_rows(rows(s)), tag_rows(by_push)
        assert now.keys() == then.keys()
        assert {name for name in now if now[name] != then[name]} == {
            name
            for name, tag in wanted.items()
            if tag.device and (tag.device.protocol, tag.address) in EXPORTED
        }
        s.close()

        # The program's own import of the same records, into the project from before the push.
        open_project(s, imported)
        assert rows(s) == before
        for name in files:
            import_tags(s, tmp_path / f"{name}.csv")
        count_uses(s)
        by_import = rows(s)
        s.close()
    assert comparable(by_push) == comparable(by_import)
    assert {tag.tag_name for tag in kept} <= set(tag_rows(by_import))


@pytest.mark.parametrize(("program", "protocols"), RUNS)
def test_the_program_reads_each_spelling_that_push_accepts(
    tmp_path: Path, program: str, protocols: list[int]
) -> None:
    """An import of the small changes in `tests/plc_spellings.py` stores the cells that pycmore would write."""
    editor = cd.EDITORS[program]
    out, source = tmp_path / "out", tmp_path / "source"
    project = tmp_path / f"project{'.mgp' if editor == cd.MICRO else '.eap9'}"
    write_screens(project, 1, source_workspace(source, protocols, editor), source)
    # C-more Micro stores another number for some of the Modbus addresses, and `push` refuses them there.
    tags = [
        tag
        for protocol in protocols
        for tag in spellings.accepted(protocol)
        if editor != cd.MICRO
        or tag.device
        and tag.device.protocol != plcs.MODBUS
        or not micro_problem(tag)
    ]
    path = tmp_path / "spellings.csv"
    write_tags_csv(path, tags)
    with session(editor, out) as s:
        open_project(s, project)
        import_tags(s, path)
        stored = tag_rows(rows(s))
        s.close()
    columns = ("MemoryType", "Address", "Bit", "Flag")
    found = {tag.tag_name: Cells(*(stored[tag.tag_name][c] for c in columns)) for tag in tags}
    wrong = {t.address: found[t.tag_name] for t in tags if found[t.tag_name] != address_cells(t)}
    assert wrong == {}
    if program == "cm5" and os.environ.get("PYCMORE_FIXTURES") == "1":
        write_spellings(tags, found)


def write_spellings(tags: list[Tag], found: dict[str, Cells]) -> None:
    """Keep the cells that C-more stores for each spelling, by the protocol."""
    known: dict[int, list[str]] = {}
    for tag in tags:
        assert tag.device is not None
        line = f"  {json.dumps(tag.address)}: {json.dumps(astuple(found[tag.tag_name]))}"
        known.setdefault(tag.device.protocol, []).append(line)
    plc_texts = [f' "{p}": {{\n' + ",\n".join(lines) + "\n }" for p, lines in sorted(known.items())]
    text = "{\n" + ",\n".join(plc_texts) + "\n}\n"
    spellings.SPELLINGS.write_text(text, encoding="utf-8", newline="\n")


def write_fixtures(exported: Path, stored: dict[str, dict[str, Any]]) -> None:
    """Keep the export of C-more, and the cells that C-more stores for each tag."""
    folder = FIXTURES / "plcs"
    folder.mkdir(exist_ok=True)
    shutil.copyfile(exported, folder / "plcs_tags.CSV")
    columns = ("MemoryType", "Address", "Bit", "Flag")
    cells = {name: [each[c] for c in columns] for name, each in stored.items() if "_" in name}
    lines = [f" {json.dumps(name)}: {json.dumps(each)}" for name, each in cells.items()]
    text = "{\n" + ",\n".join(lines) + "\n}\n"
    (folder / "plcs_cells.json").write_text(text, encoding="utf-8", newline="\n")
