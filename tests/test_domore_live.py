"""Live test of the tags of a Do-more, from the file that Do-more Designer exports for C-more.

    PYCMORE_LIVE=1 uv run pytest tests/test_domore_live.py

It runs in C-more 9.03, in the EA9 editor 6.80 and in C-more Micro 4.51. Each program imports the export itself. The tags
of `Device.read_tags` then go into copies of the same project in three ways: with `push`, with an import of
`tags.csv` and with an import of screens. All give the rows of the program's own import.

There is one exception. Do-more Designer counts the bits of a DLV in decimal, and the import of its file reads them as
octal. The three ways give the bit of Designer.

C-more Micro cuts a string of the export to 40 characters. pycmore leaves that to the user, so the test does the same.
"""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from pycmore._addresses import address_cells
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    lamp,
    numeric_display,
    panel,
    row,
    screen,
    text_display,
    write_ea9,
    write_micro,
)
from pycmore.tags import Device, Tag, TagDataType, write_tags_csv
from tests import test_cli_ea9_live as ea9_live
from tests import test_cli_micro_live as micro_live
from tests.test_cli_ea9_live import rows, run
from tests.test_cmore_runner import cd, cr
from tests.test_plcs_live import Tables, count_uses, import_tags, session, tag_rows
from tests.test_undo_push_live import open_project

import import_screens as cm5_import  # isort: skip  # `tests.test_cmore_runner` puts devtools on the path.
import micro_import_screens  # isort: skip

pytestmark = pytest.mark.cmore

EXPORT = Path(__file__).parent / "fixtures" / "domore" / "line.csv"
BITS = EXPORT.with_name("bits.csv")
LINE = Device("do-more", "LINE", ip="192.0.2.12")
OLD = LINE.tag("LINE_OLD", "C99")
#: What a program says about a string that is too long for it.
CUT = ("C-more only supports 128 character Strings", "String tags only support 40 characters")


def export_tags(micro: bool) -> list[Tag]:
    """Return the tags of the two exports. For C-more Micro, they have what it can store."""
    tags = LINE.read_tags(EXPORT, system_tags=True) + LINE.read_tags(BITS)
    if not micro:
        return tags
    return [
        replace(tag, tag_name=tag.tag_name.upper(), data_count=min(tag.data_count, 40))
        for tag in tags
    ]


def import_export(s: cr.Session, path: Path = EXPORT) -> list[str]:
    """Import the export of Do-more Designer for `LINE`. Return the lines of the log, or none for a clean import."""
    if s.editor == cd.MICRO:
        return _import_in_micro(s, path)
    # The program greys the box for a header row out.
    choices = ("Do-more", LINE.name)
    kind = replace(cr.KINDS["tags"], choices=choices, options=(), import_texts=choices)
    if s.editor == cd.CM5:
        outcome = cr.import_file(s, "import", kind, path, True, s.out / f"{path.stem}.log.csv")
        return [" ".join(each.values()) for each in outcome["log"] or ()]
    with patch.dict(cr.KINDS, tags=kind):
        text = ea9_live.import_table(s, "tags", path)
    return [] if text == "Import Completed." else text.splitlines()


def _import_in_micro(s: cr.Session, path: Path) -> list[str]:
    """C-more Micro knows the file by itself. Its log shows the strings that it cut, and then its dialog stays."""
    step, log = "import", []
    s.command(micro_live.COMMANDS["tags"])
    s.file_dialog(step, "Open", path)
    title = micro_live.TITLES["tags"]
    dialog = s.settle(step, (), target=lambda w: w.title == title and w.enabled)
    s.choose(step, dialog, LINE.name)
    s.set_check(step, dialog, micro_live.OVERWRITE["tags"], True)
    s.click(step, dialog, "Import")

    def is_end(w: cd.Window) -> bool:
        return w.enabled and (w.cls == "#32770" or "LogView" in w.cls)

    end = s.settle(
        step,
        (),
        target=is_end,
        background=lambda w: w.hwnd == dialog.hwnd or w.cls.startswith("TfrmStatus"),
    )
    for control in s.desktop.controls(end.hwnd):
        if control.cls == "TMemo" or cd.is_class(control.cls, "edit"):
            log += (s.desktop.read_text(control.hwnd) or "").splitlines()
    s.click(step, end, "OK")
    s.wait_closed(step, end, "OK")
    if any(w.hwnd == dialog.hwnd for w in s._windows()):  # noqa: SLF001
        s.click(step, dialog, "Cancel")
        s.wait_closed(step, dialog, "Cancel")
    s.settle(step, (), finished=lambda main: main.enabled)
    return log


def write_screens(
    path: Path, number: int, tags: list[Tag], workspace: Path | None = None
) -> list[str]:
    """Write screens with an object for each of *tags*. Return their names."""
    micro, names = path.suffix == ".mgp", []
    with panel(
        PANEL_EA3_4IN if micro else PANEL_7IN, tags=tags if OLD in tags else [OLD, *tags]
    ) as hmi:
        for start in range(0, len(tags), 6):
            names.append(f"{number:03} - Part {number}")
            with screen(number, f"Part {number}"):
                for at in range(start, start + 6, 3):
                    with row():
                        for tag in tags[at : at + 3]:
                            label = tag.address[:6]
                            if tag.data_type == TagDataType.DISCRETE:
                                lamp(label, tag=tag)
                            elif tag.data_type == TagDataType.ASCII_STRING:
                                text_display(label, tag=tag, longest_text=4)
                            else:
                                numeric_display(label, tag=tag)
            number += 1
    (write_micro if micro else write_ea9)(path, hmi, workspace=workspace)
    return names


def tags_in(tables: Tables) -> dict[str, dict[str, Any]]:
    """Return the rows of the tags without the numbers that depend on the order of an import."""
    found = {
        name: {k: "" if v is None else v for k, v in each.items() if k != "TagID"}
        for name, each in tag_rows(tables).items()
    }
    return {name: each for name, each in found.items() if each["DeviceID"] != 1}


def correct_bits(own: dict[str, dict[str, Any]], tags: list[Tag]) -> int:
    """Give each bit of a DLV in *own*, an import of Designer's file, the bit of Designer. Return how many differed."""
    wrong = 0
    for tag in tags:
        cells = address_cells(tag)
        if cells.memory == "DLV" and cells.bit != 255:
            # The import stops at the digits 8 and 9.
            read = 0 if cells.bit in (8, 9) else int(str(cells.bit), 8)
            assert own[tag.tag_name]["Bit"] == read, tag
            own[tag.tag_name]["Bit"] = cells.bit
            wrong += read != cells.bit
    return wrong


@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
@pytest.mark.parametrize("program", ["cm5", "ea9", "micro"])
def test_the_tags_of_an_export_are_those_of_the_import_of_the_program(
    tmp_path: Path, program: str
) -> None:
    editor = cd.EDITORS[program]
    micro = editor == cd.MICRO
    suffix = ".mgp" if micro else ".eap9"
    project, screens = tmp_path / f"project{suffix}", tmp_path / f"screens{suffix}"
    workspace, table = tmp_path / "workspace", tmp_path / "table.csv"
    tags = export_tags(micro)
    write_screens(project, 1, [OLD])
    names = write_screens(screens, 101, tags, project)
    write_tags_csv(table, tags)

    with session(editor, tmp_path / "out") as s:
        if editor == cd.CM5:
            for path in (project, screens):
                open_project(s, path)
                s.save_as(path.with_suffix(".cmpv"))
                s.close()
            project, screens = (path.with_suffix(".cmpv") for path in (project, screens))
        copies = [project.with_stem(name) for name in ("own", "pushed", "imported", "added")]
        for copy in copies:
            shutil.copyfile(project, copy)

        open_project(s, copies[0])
        log = import_export(s)
        assert all(any(why in line for why in CUT) for line in log if line.strip()), log
        assert not any(line.strip() for line in import_export(s, BITS))
        own = tags_in(rows(s))
        assert correct_bits(own, tags) == 8
        s.close()

        open_project(s, copies[1])
        before = rows(s)
        run(s, "pull", str(workspace))
        write_tags_csv(workspace / "tags.csv", [OLD, *tags])
        run(s, "push", str(workspace))
        pushed = tags_in(rows(s))
        run(s, "pull", str(tmp_path / "again"))
        run(s, "undo", str(workspace))
        assert tag_rows(rows(s)) == tag_rows(before)
        s.close()

        open_project(s, copies[2])
        import_tags(s, table)
        count_uses(s)
        imported = tags_in(rows(s))
        s.close()

        open_project(s, copies[3])
        if micro:
            micro_import_screens.import_screens(s, screens, names, ["Tag Name Database"])
        else:
            assert len(cm5_import.import_screens(s, screens, True)) == len(names)
        after = rows(s)
        added = tags_in(after)
        s.close()

    assert after["Device"] == before["Device"]
    assert set(own) == {OLD.tag_name, *(tag.tag_name for tag in tags)}
    assert pushed == own
    assert imported == own
    assert added == own
