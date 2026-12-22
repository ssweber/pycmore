"""Write changed copies of a C-more Micro project, and compare two projects.

    uv run python spike/micro/change.py change PROJECT.mgp --out DIR
    uv run python spike/micro/change.py compare FIRST.mgp SECOND.mgp

`change` moves the first push button of the project by (4, 4) and reverses the first text.
It writes `changed.mgp` with the right checksum, `wrong.mgp` with a wrong one and `zero.mgp` with
the checksum 0. Each copy stores the `Project` folder of EA1-PGM instead of the folder that the
project stored, so that the runner opens it. `compare` prints each part that differs, and for a
screen each object and each
property that differs. It opens no program.
"""

from __future__ import annotations

import argparse
import struct
import sys
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "devtools"))

from micro_folder import with_folder

from pycmore.ea9._container import MICRO, checksum, parse_container, version_text
from pycmore.ea9._records import (
    ObjectRecord,
    ProjectRecord,
    Property,
    ScreenRecord,
    format_project,
    parse_project,
)

TEXTS = 0x628B  # The texts of the languages, with a tab after each of the first eight.
# Left, top, right and bottom of the area inside the frame and under the label.
INNER = (0x3772, 0x3773, 0x3774, 0x3775)
STEP = 4


def moved(obj: ObjectRecord, dx: int, dy: int) -> ObjectRecord:
    """Return *obj* moved by (*dx*, *dy*), with the area inside its frame."""
    left, top, right, bottom = obj.rect
    steps = dict(zip(INNER, (dx, dy, dx, dy), strict=True))
    properties = tuple(
        Property(p.id, p.value + steps[p.id]) if p.id in steps else p  # ty: ignore
        for p in obj.properties
    )
    rect = (left + dx, top + dy, right + dx, bottom + dy)
    return replace(obj, rect=rect, properties=properties)


def reversed_text(obj: ObjectRecord) -> ObjectRecord:
    """Return *obj* with the text of its first language reversed. The length stays the same."""

    def change(item: Property) -> Property:
        if item.id != TEXTS:
            return item
        assert isinstance(item.value, str)
        first, tab, rest = item.value.partition("\t")
        return Property(item.id, first[::-1] + tab + rest)

    return replace(obj, properties=tuple(map(change, obj.properties)))


def changed(project: ProjectRecord) -> ProjectRecord:
    """Return *project* with its first push button moved and its first text reversed."""
    changes = {
        "push button": (lambda o: o.type_name == "PushButton", lambda o: moved(o, STEP, STEP)),
        "text": (lambda o: reversed_text(o) != o, reversed_text),
    }
    screens = []
    for screen in project.screens:
        objects = list(screen.objects)
        for number, obj in enumerate(objects):
            for name, (matches, change) in list(changes.items()):
                if matches(obj):
                    del changes[name]
                    objects[number] = change(obj)
        screens.append(replace(screen, objects=tuple(objects)))
    if changes:
        raise ValueError(f"The project has no {' and no '.join(changes)}.")
    first, *others = project.sections
    assert first is not None
    return replace(project, sections=(with_folder(first), *others), screens=tuple(screens))


def with_checksum(data: bytes, value: int) -> bytes:
    """Return the file *data* with *value* as its checksum."""
    at = struct.unpack_from("<I", data)[0] + 30
    return data[:at] + struct.pack("<H", value) + data[at + 2 :]


def _object_lines(where: str, a: ObjectRecord, b: ObjectRecord) -> Iterable[str]:
    where = f"{where}, {a.type_name}"
    if a.type_name != b.type_name:
        yield f"{where}: the type is {b.type_name}"
        return
    if a.rect != b.rect:
        yield f"{where}: rect {a.rect} -> {b.rect}"
    first = {p.id: p.value for p in a.properties}
    second = {p.id: p.value for p in b.properties}
    for key in sorted({*first, *second}):
        if first.get(key) != second.get(key):
            yield f"{where}: {key:#06x} {first.get(key)!r} -> {second.get(key)!r}"
    if [p.id for p in a.properties] != [p.id for p in b.properties] and {*first} == {*second}:
        yield f"{where}: the properties have another order"
    pairs = list(zip(a.children or (), b.children or (), strict=False))
    if len(a.children or ()) != len(b.children or ()):
        yield f"{where}: {len(a.children or ())} -> {len(b.children or ())} children"
    for one, two in pairs:
        yield from _object_lines(where, one, two)


def _bytes_lines(where: str, a: bytes, b: bytes) -> Iterable[str]:
    if a == b:
        return
    if len(a) != len(b):
        yield f"{where}: {len(a)} -> {len(b)} bytes"
        return
    at = [i for i in range(len(a)) if a[i] != b[i]]
    shown = ", ".join(f"{i}: {a[i]:02x} -> {b[i]:02x}" for i in at[:12])
    yield f"{where}: {len(at)} bytes differ. {shown}"


def _screen_lines(where: str, a: ScreenRecord, b: ScreenRecord) -> Iterable[str]:
    yield from _bytes_lines(f"{where}, head", a.head, b.head)
    yield from _bytes_lines(f"{where}, settings", a.settings, b.settings)
    for name in ("number", "title", "note"):
        if getattr(a, name) != getattr(b, name):
            yield f"{where}: {name} {getattr(a, name)!r} -> {getattr(b, name)!r}"
    if len(a.objects) != len(b.objects):
        yield f"{where}: {len(a.objects)} -> {len(b.objects)} objects"
    for number, (one, two) in enumerate(zip(a.objects, b.objects, strict=False), 1):
        yield from _object_lines(f"{where}, object {number}", one, two)


def differences(a: bytes, b: bytes) -> list[str]:
    """Return a line for each difference between the projects *a* and *b*."""
    first, second = parse_project(a, MICRO), parse_project(b, MICRO)
    versions = [version_text(parse_container(data, MICRO).version) for data in (a, b)]
    lines = [] if versions[0] == versions[1] else [f"version {versions[0]} -> {versions[1]}"]
    for number, (one, two) in enumerate(zip(first.sections, second.sections, strict=True)):
        if one is None or two is None:
            if one is not two:
                lines.append(f"section {number}: used in only one of them")
            continue
        lines += _bytes_lines(f"section {number}", one, two)
    # EA1-PGM reverses the order of the screens when it saves, so compare them by number.
    one, two = ({s.number: s for s in p.screens} for p in (first, second))
    if one.keys() != two.keys():
        lines.append(f"screens {sorted(one)} -> {sorted(two)}")
    if [*one] != [*two]:
        lines.append(f"order of the screens {[*one]} -> {[*two]}")
    for number in sorted(one.keys() & two.keys()):
        lines += _screen_lines(f"screen {number}", one[number], two[number])
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    changer = commands.add_parser("change")
    changer.add_argument("project", type=Path)
    changer.add_argument("--out", type=Path, required=True)
    comparer = commands.add_parser("compare")
    comparer.add_argument("first", type=Path)
    comparer.add_argument("second", type=Path)
    args = parser.parse_args()
    if args.command == "compare":
        lines = differences(args.first.read_bytes(), args.second.read_bytes())
        print("\n".join(lines) or "The projects are equal.")
        return
    data = format_project(changed(parse_project(args.project.read_bytes(), MICRO)), MICRO)
    right = checksum(data[struct.unpack_from("<I", data)[0] + 34 :])
    args.out.mkdir(parents=True)
    for name, value in (("changed", right), ("wrong", right ^ 0x0101), ("zero", 0)):
        (args.out / f"{name}.mgp").write_bytes(with_checksum(data, value))


if __name__ == "__main__":
    main()
