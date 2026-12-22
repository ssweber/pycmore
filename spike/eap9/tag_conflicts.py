"""Import tags that almost match those of a project, and record which tags C-more 9.03 uses.

uv run python spike/eap9/tag_conflicts.py tags --out DIR
uv run python spike/eap9/tag_conflicts.py devices --out DIR
uv run python spike/eap9/tag_conflicts.py ids --out DIR
uv run python spike/eap9/tag_conflicts.py internal --out DIR

The project is a copy of `tests/fixtures/cmore/v9.03/fixture.cmpv`. Each source has one screen with
one object for each tag, so `Tag.Ref` shows which tag the imported object uses. The script imports
the sources one after the other, with Tag Name Database ticked. After each import it presses OK in
the Tag Name Database, because C-more counts the uses then. It saves no project.

The run `internal` imports a file with only internal tags twice into each of two projects. The
fixture lacks the device of the file. The second project is a copy of a sample of the EA9 editor,
whose device `DEV001` has the protocol 100, so it is not a CLICK.

DIR/result.json lists, for each import, the tags that C-more added and the tags whose count of uses
grew. The run `tags` also records the files in C-more's working folder, the text of `_Header.ini` and
the texts of the main window, for the fixture (800 x 480) and for `base_T4W.cmpv` (480 x 272).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "devtools"), str(Path(__file__).resolve().parent)]

import cmore_desktop as cd
import cmore_runner as cr
from import_screens import import_screens

from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._rect import Rect
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import NumericEntry, PushButton, Screen
from pycmore.ea9.project import write_ea9
from pycmore.live._jet import JetDatabase, Param, Statement
from pycmore.tags import Tag, TagDataType

FIXTURES = ROOT / "tests" / "fixtures" / "cmore" / "v9.03"
T = TagDataType
DATABASE, DATABASE_HEAD = 6, 48  # The section with the Jet database, and the bytes before it.


def click(name: str, data_type: TagDataType, address: str, count: int = 1) -> Tag:
    return Tag(name, data_type, address, "DEV001", 113, data_count=count)


# The comments say what the fixture has under that name.
FIRST = [
    click('Bit "Q"', T.DISCRETE, "C3"),  # The same tag.
    click("Start PB", T.DISCRETE, "X1"),  # X001.
    click("run, lamp", T.DISCRETE, "Y002"),  # "Run, Lamp" at the same address.
    click("total count", T.SIGNED_INT_32, "DD99"),  # "Total Count" at DD9.
    click("Speed SP", T.BCD_INT_16, "DS7"),  # Signed_int_16.
    click("Batch U32", T.SIGNED_INT_32, "DD12"),  # Unsigned_int_32.
    Tag("Timer Done", T.DISCRETE),  # T4 on DEV001.
    click("Int Bit", T.DISCRETE, "C200"),  # An internal tag.
    Tag("Int Signed16", T.UNSIGNED_INT_16),  # Signed_int_16, internal too.
    Tag("Int Float", T.FLOATING_PT_32),  # Retentive.
    click("Hex Word", T.UNSIGNED_INT_16, "DH99"),  # DH11.
    click("Other DS", T.SIGNED_INT_16, "TD8"),  # "Timer Acc" has this address.
    click("New bit", T.DISCRETE, "C300"),  # No tag.
    click("SYS Volume Level", T.UNSIGNED_INT_16, "DH5"),  # A system tag of CM5, not of EA9.
]
UNUSED = [
    click("Unused new", T.DISCRETE, "C301"),  # No tag.
    click("Ctr Done", T.DISCRETE, "CT99"),  # CT5.
    click("Recipe Name", T.ASCII_STRING, "TXT16", 8),  # 6 characters.
]
# `Hex Word(1)` is at DH99 after the first import.
SECOND = [click("Hex Word", T.UNSIGNED_INT_16, "DH98")]
THIRD = [
    click('Bit "Q"', T.DISCRETE, "C3"),
    click("Ctr Acc", T.SIGNED_INT_32, "CTD11"),  # CTD10.
    click("Device bit", T.DISCRETE, "C310"),  # No tag.
]
FOURTH = [click('Bit "Q"', T.DISCRETE, "C3"), click("Last bit", T.DISCRETE, "C320")]

# The second run. The fixture has every tag of the first source, on DEV001.
KNOWN = [click('Bit "Q"', T.DISCRETE, "C3"), click("Speed SP", T.SIGNED_INT_16, "DS7")]
OTHER = [
    click("Device bit", T.DISCRETE, "C310"),  # No tag.
    click("Hex Word", T.UNSIGNED_INT_16, "DH99"),  # DH11.
]
BOTH = [
    click("Device bit", T.DISCRETE, "C310"),  # The project has it on PLC9.
    click("Hex Word", T.UNSIGNED_INT_16, "DH11"),  # The same tag. There is a `Hex Word(1)` too.
    click('Bit "Q"', T.DISCRETE, "C003"),  # C3.
    replace(click("Timer Acc", T.SIGNED_INT_16, "TD8"), retentive=True),  # Not retentive.
]
INTERNAL = [
    Tag("Int Signed16", T.SIGNED_INT_16),  # The fixture has this tag, and the sample does not.
    Tag("Int Added", T.DISCRETE),  # No tag.
]
SAMPLE = Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project") / (
    "sample_alarms_events.eap9"
)
# For each run: the name, the tags and the device of each source, and the order of the imports
# into each project.
# The first source of `tags` comes twice, so that `Hex Word(1)` exists at its address.
RUNS = {
    "tags": (
        [
            ("first", FIRST, UNUSED, "DEV001"),
            ("second", SECOND, [], "DEV001"),
            ("third", THIRD, [], "PLC9"),
            ("fourth", FOURTH, [], "DEV001"),
        ],
        {
            "fixture.cmpv": ("first", "first", "second", "third", "fourth"),
            "base/base_T4W.cmpv": (),
        },
    ),
    "devices": (
        [
            ("known", KNOWN, [], "PLC9"),
            ("other", OTHER, [], "PLC9"),
            ("both", BOTH, [], "DEV001"),
        ],
        {"fixture.cmpv": ("known", "other", "both")},
    ),
    # In a source, the CLICK always has the DeviceID 2. In the project, PLC9 gets the DeviceID 3.
    "ids": (
        [
            ("other", OTHER, [], "PLC9"),
            ("seven", FOURTH[:1] + OTHER[:1], [], "PLC7"),
            ("known", KNOWN, [], "PLC9"),
        ],
        {"fixture.cmpv": ("other", "other", "seven", "known")},
    ),
    "internal": (
        [("no_device", INTERNAL, [], "PLC9"), ("other_plc", INTERNAL, [], "DEV001")],
        {
            "fixture.cmpv": ("no_device", "no_device"),
            str(SAMPLE): ("other_plc", "other_plc"),
        },
    ),
}


def make_source(path: Path, number: int, used: list[Tag], unused: list[Tag], device: str) -> None:
    """Write an `.eap9` with an object for each tag of *used*. Its CLICK is named *device*."""
    objects = []
    for n, tag in enumerate(used):
        rect = Rect(10 + 196 * (n % 4), 10 + 100 * (n // 4), 186, 90)
        kind = PushButton if tag.data_type == T.DISCRETE else NumericEntry
        digits = {} if kind is PushButton else {"total_digits": 4}
        objects.append(kind(f"Object {n + 1}", rect, tag=tag.tag_name, **digits))
    write_ea9(path, [Screen(number, f"Source {number}", tuple(objects))], [*used, *unused])
    if device == "DEV001":
        return
    container = parse_container(path.read_bytes())
    sections = list(container.sections)
    section = sections[DATABASE]
    assert section is not None
    with tempfile.TemporaryDirectory() as folder:
        mdb = Path(folder) / "source.mdb"
        mdb.write_bytes(section[DATABASE_HEAD:])
        sql = "UPDATE [Device] SET [DeviceName] = ? WHERE [DeviceID] = ?"
        params = (Param("VarWChar", device), Param("Integer", 2))
        JetDatabase(mdb).write([Statement(sql, params)])
        sections[DATABASE] = section[:DATABASE_HEAD] + mdb.read_bytes()
    path.write_bytes(format_container(Container(tuple(sections), container.screens)))


def read_rows(s: cr.Session, label: str) -> tuple[list[tuple], dict[int, dict[str, Any]]]:
    """Return the devices and the tags of the open project, from a copy of its database."""
    copy = s.out / f"{label}.mdb"
    shutil.copyfile(next(s.desktop.temp_folder.glob("CMv9 (*)/EA_.mdb")), copy)
    devices, tags = JetDatabase(copy).query_many(
        [
            "SELECT [DeviceID], [DeviceName], [Protocol] FROM [Device] ORDER BY [DeviceID]",
            "SELECT * FROM [Tag] ORDER BY [TagID]",
        ]
    )
    return list(devices.rows), {row["TagID"]: row for row in tags.dicts()}


def count_uses(s: cr.Session) -> None:
    """Open the Tag Name Database and close it with OK."""
    title = "Tag Name Database"
    s.command(cd.TAG_NAME_DATABASE)
    window = s.settle("count", (), target=lambda w: w.title == title and w.enabled)
    s.answer("count", window, cr.Prompt(title, title, "OK", cls=None))
    s.settle("count", (), finished=lambda m: m.enabled)


def panel_facts(s: cr.Session) -> dict[str, Any]:
    """Return the files of the working folder, its plain header and the texts of the main window."""
    folder = next(s.desktop.temp_folder.glob("CMv9 (*)"))
    files = {p.relative_to(folder).as_posix(): p.stat().st_size for p in folder.rglob("*")}
    header = folder / "_Header.ini"
    main = next(w for w in s.desktop.windows(s.pid) if w.title.startswith("C-more HMI"))
    texts = [(c.cls, c.text) for c in s.desktop.controls(main.hwnd) if c.text]
    return {
        "files": files,
        "header": header.read_bytes().decode("utf-16") if header.is_file() else None,
        "title": main.title,
        "texts": texts,
    }


def changes(before: dict[int, dict[str, Any]], after: dict[int, dict[str, Any]]) -> dict[str, Any]:
    return {
        "added": [row for tag_id, row in after.items() if tag_id not in before],
        "removed": [row["TagName"] for tag_id, row in before.items() if tag_id not in after],
        "changed": [
            [row["TagName"], key, before[tag_id][key], row[key]]
            for tag_id, row in after.items()
            if tag_id in before
            for key in row
            if row[key] != before[tag_id][key]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", choices=list(RUNS))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    sources, projects = RUNS[args.run]
    result: dict[str, Any] = {"git": cr.git_state(), "imports": []}
    with cd.CmoreLock(cd.default_lock_path(), "tag_conflicts") as lock:
        for number, (name, used, unused, device) in enumerate(sources, 11):
            make_source(out / f"{name}.eap9", number, used, unused, device)
            with cd.StartTurn(lock.path):
                convert_ea9(out / f"{name}.eap9", out / f"{name}.cmpv")
        with cd.cmore_session("tag_conflicts", held=lock) as (desktop, pid):
            result["ea_pgm"] = desktop.file_version(cd.CM5.exe)
            s = cr.Session(desktop, pid, out, cr.Settings(timeout=25))
            s.start()
            for name, order in projects.items():
                copy = out / Path(name).name
                shutil.copyfile(FIXTURES / name, copy)
                s.open(copy)
                result[copy.stem] = panel_facts(s)
                if order:
                    count_uses(s)
                    result[copy.stem]["devices"], before = read_rows(s, f"{copy.stem}_0")
                    for n, label in enumerate(order, 1):
                        import_screens(s, out / f"{label}.cmpv", True)
                        count_uses(s)
                        devices, after = read_rows(s, f"{copy.stem}_{n}")
                        step = {
                            "project": copy.name,
                            "source": label,
                            "devices": devices,
                            **changes(before, after),
                        }
                        result["imports"].append(step)
                        text = json.dumps(result, indent=1, ensure_ascii=False, default=str)
                        (out / "result.json").write_text(text + "\n", encoding="utf-8")
                        before = after
                s.close()
    text = json.dumps(result, indent=1, ensure_ascii=False, default=str)
    (out / "result.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
