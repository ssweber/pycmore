"""Add a push button on a new CLICK tag, and a text, to a copy of a C-more Micro project.

    uv run python spike/micro/add_objects.py PROJECT.mgp ADDED.mgp [--number N] [--title TITLE]
    uv run python spike/micro/add_objects.py base ADDED.mgp [--number N] [--title TITLE]
    uv run python spike/micro/add_objects.py --check SAVED.mgp

The objects are built from values, and not copied from an object of the project. They go on the
first screen of the file. `--number` and `--title` change that screen. With `base`, the project is
`src/pycmore/ea9/base_ea3_t4cl.mgp.gz`. The project needs a CLICK device. The database is written through Jet,
as `pycmore.ea9.project` writes that of an `.eap9` file. `--check` prints the two objects and the
tag of a project that EA1-PGM saved.
"""

from __future__ import annotations

import argparse
import gzip
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "devtools"))

from micro_folder import with_folder

from pycmore import Tag
from pycmore.ea9._container import MICRO
from pycmore.ea9._fonts import Font, add_fonts
from pycmore.ea9._records import (
    ObjectRecord,
    ProjectRecord,
    Property,
    format_project,
    parse_project,
)
from pycmore.ea9.project import _list_screens
from pycmore.live._jet import JetDatabase
from pycmore.live._project import insert_tag

BASE = Path(__file__).parents[2] / "src" / "pycmore" / "ea9" / "base_ea3_t4cl.mgp.gz"
FONT = Font("Arial", 9)
DATABASE, DATABASE_HEAD = 6, 48  # The section with the Jet database, and the dates before it.
CLICK = (107, 113)  # The protocols of CLICK: serial and Ethernet.
SYSTEM_TAGS = 30001  # The first TagID of the system tags.
NAME, TAG, BUTTON, TEXT = 0x61F6, 0x3065, "PyButton", "PyText"
TAG_NAME, ADDRESS = "PY_START", "C0123"
LABEL_HEIGHT, FRAME = 14, 3


def texts(first: str) -> str:
    """Return the texts of the nine languages, with *first* for the first language."""
    return first + "\t" * 8


def push_button(tag_id: int, font: int, order: int, rect: tuple[int, int, int, int]) -> ObjectRecord:
    left, top, right, bottom = rect
    return ObjectRecord(
        "PushButton",
        rect,
        (
            Property(NAME, BUTTON),
            Property(TAG, tag_id),
            Property(0x6290, texts("Running")),  # ONTEXT
            Property(0x312E, font),  # ONTEXTFONTID
            Property(0x6295, texts("Start")),  # OFFTEXT
            Property(0x312F, font),  # OFFTEXTFONTID
            Property(0x1259, True),  # LABEL
            Property(0x625A, texts("Python")),  # LABELTEXT
            Property(0x3132, font),  # LABELFONTID
            Property(0x3772, left + FRAME),
            Property(0x3773, top + FRAME + LABEL_HEIGHT),
            Property(0x3774, right - FRAME),
            Property(0x3775, bottom - FRAME),
            Property(0x2778, order),
        ),
    )


def static_text(font: int, rect: tuple[int, int, int, int]) -> ObjectRecord:
    return ObjectRecord(
        "StaticText",
        rect,
        (Property(NAME, TEXT), Property(0x628B, texts("Made in Python")), Property(0x312D, font)),
    )


def add_tag(section: bytes) -> tuple[bytes, int]:
    """Return the database section with the new tag, and the TagID of the tag."""
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        path = Path(folder) / "tags.mdb"
        path.write_bytes(section[DATABASE_HEAD:])
        database = JetDatabase(path)
        devices = database.query("SELECT * FROM Device").dicts()
        device = next(d for d in devices if d["Protocol"] in CLICK)
        used = [int(r["TagID"]) for r in database.query("SELECT TagID FROM Tag").dicts()]
        tag_id = max((n for n in used if n < SYSTEM_TAGS), default=0) + 1
        tag = Tag(TAG_NAME, "Discrete", ADDRESS, device["DeviceName"], device["Protocol"])
        database.write([insert_tag(tag_id, device["DeviceID"], tag, 1).statement()])
        return section[:DATABASE_HEAD] + path.read_bytes(), tag_id


def added(project: ProjectRecord, number: int | None, title: str | None) -> ProjectRecord:
    sections = list(project.sections)
    first, database = sections[0], sections[DATABASE]
    assert first is not None and database is not None
    first, fonts = add_fonts(first, [FONT])
    font = fonts[FONT]
    sections[DATABASE], tag_id = add_tag(database)
    screen = project.screens[0]
    screen = replace(
        screen,
        number=screen.number if number is None else number,
        title=screen.title if title is None else title,
    )
    orders = [p.value for o in screen.objects for p in o.properties if p.id == 0x2778]
    order = max((v for v in orders if isinstance(v, int)), default=0) + 1
    button = push_button(tag_id, font, order, (10, 20, 120, 80))
    text = static_text(font, (130, 20, 260, 44))
    screens = (replace(screen, objects=(*screen.objects, button, text)), *project.screens[1:])
    # The runner opens only a project that stores a folder of EA1-PGM or of the run.
    sections[0] = with_folder(_list_screens(first, sorted(s.number for s in screens)))
    return replace(project, sections=tuple(sections), screens=screens)


def check(project: ProjectRecord) -> None:
    section = project.sections[DATABASE]
    assert section is not None
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        path = Path(folder) / "tags.mdb"
        path.write_bytes(section[DATABASE_HEAD:])
        rows = JetDatabase(path).query("SELECT * FROM Tag").dicts()
    print("tag", next(row for row in rows if row["TagName"] == TAG_NAME))
    found = [(s, o) for s in project.screens for o in s.objects if o.name in (BUTTON, TEXT)]
    for screen, obj in found:
        print(f"screen {screen.number} {screen.title!r}: {obj.type_name} {obj.rect}")
        for item in obj.properties:
            print(f"    {item.id:#06x} {item.value!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--number", type=int)
    parser.add_argument("--title")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    is_base = str(args.project) == "base"
    data = gzip.decompress(BASE.read_bytes()) if is_base else args.project.read_bytes()
    project = parse_project(data, MICRO)
    if args.check:
        check(project)
    elif args.out is None:
        parser.error("Name the file to write.")
    elif args.out.exists():
        parser.error(f"{args.out} exists. Name a file that does not exist.")
    else:
        args.out.write_bytes(format_project(added(project, args.number, args.title), MICRO))


if __name__ == "__main__":
    main()
