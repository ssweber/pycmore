"""Print how much of real EA9 projects pycmore can write.

    uv run python devtools/ea9_coverage.py [PATH ...] [--counts FILE] [--settings N]

PATH is an `.eap9` file, or a folder with `.eap9` files. Without a PATH and without `--counts`,
the script reads the sample projects that the EA9 editor 6.80 installs. It only reads files.

`--counts FILE` adds projects that are not `.eap9` files. FILE is JSON: the name of each project
with the number of its objects of each EA9 type.

    {"line 1": {"PushButton": 8, "NumericEntry": 5}}

The script knows no properties and no screens of such a project. So the project counts only
where the output is about types.

Each project counts the same, whatever its size. A share is the average of the shares of the
projects. The script prints these numbers:

- The share of objects whose type is supported. That means that `pycmore.ea9.kinds` has a
  dataclass for it.
- The share of objects with every property. Such an object has a supported type, and a field of
  its dataclass holds each of its properties.
- The share of screens and the number of projects where that is true of every object.
- The types to add next. The first one raises the share of supported objects the most, and each
  line has the share after it.
- The settings of supported types that have no field, and those whose field cannot hold the value.
- The objects of supported types that pycmore reads as `RawObject`, if there are any. No dataclass
  holds their name, their rectangle or their number of digits. They do not count as objects with
  every property.

A `Group` is an object, and so is each object in it. A property that is False needs no field value,
because a field that is False writes no property. DISPLAYFRAME does not count either. C-more 9.03 drew
a StaticText, a Switch, a KeyButton and a Recipe the same with it on and off. The script assumes the
same for the other types.

The output has the names of files as you passed them. A project from a folder or from FILE has a
position instead of a name. The output has no text, tag or object name of a project.

The exit code is 1 if a file could not be read, and 2 if there is no project.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from pycmore.ea9._convert import screen_from_record
from pycmore.ea9._fonts import add_fonts
from pycmore.ea9._images import Picture, parse_images
from pycmore.ea9._records import ObjectRecord, ProjectRecord, parse_project
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.objects import RawObject

SAMPLES = Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project")
SETTINGS = Path(__file__).with_name("ea9_settings.json")
_DISPLAYFRAME = 0x11F9
GOALS = (80, 95, 99)
"""The shares, in percent, that the list of types marks."""
_IMAGES = 3  # The section with the pictures.
_GROUP = "Group"  # The one type of object that ea9_settings.json does not have.

Gap = tuple[str, int, bool]
"""A setting that an object loses: its type, its property ID, and whether there is a field for it."""


@dataclass(frozen=True)
class ObjectUse:
    """One object of a project: its type and the settings that pycmore has no place for.

    `raw` is True if pycmore reads the object as `RawObject` although it supports the type. Then
    the fault is not a setting, and `gaps` is empty.
    """

    type_name: str
    gaps: tuple[Gap, ...] = ()
    raw: bool = False


@dataclass(frozen=True)
class Project:
    """The objects of one project. `screens` is None if only the types are known."""

    name: str
    objects: tuple[ObjectUse, ...]
    screens: tuple[tuple[ObjectUse, ...], ...] | None = None


@dataclass(frozen=True)
class Step:
    """A type to add, and what pycmore covers after it."""

    type_name: str
    share: float
    whole: int


def flat(objects: Iterable[ObjectRecord]) -> Iterator[ObjectRecord]:
    """Yield each object, and after a group the objects in it."""
    for obj in objects:
        yield obj
        yield from flat(obj.children or ())


def read_project(name: str, project: ProjectRecord) -> Project:
    """Return the objects of *project* with the settings that its dataclasses do not hold."""
    section = project.sections[0]
    fonts = {} if section is None else add_fonts(section, [])[1]
    # The names of the tags are in a Jet database. Any name tells whether a field holds the number.
    tags = {f"tag {number}": number for number in range(0x10000)}
    # The same goes for the pictures, so do not decode them.
    images = project.sections[_IMAGES]
    stored = () if images is None else parse_images(images).pictures
    pictures = {Picture(1, 1, item.number.to_bytes(3)): item.number for item in stored}
    maps = {"tags": tags, "fonts": fonts, "pictures": pictures}
    screens = []
    for record in project.screens:
        records = tuple(flat(record.objects))
        read = screen_from_record(replace(record, objects=records), **maps)
        uses = []
        for item, obj in zip(records, read.objects, strict=True):
            if isinstance(obj, RawObject):
                uses.append(ObjectUse(item.type_name, raw=item.type_name in CLASSES))
                continue
            fields = {prop.id for prop in CLASSES[item.type_name].SETTINGS}
            gaps = {
                (item.type_name, prop.id, prop.id in fields)
                for prop in obj.extra
                if prop.id != _DISPLAYFRAME and not (prop.id in fields and prop.value is False)
            }
            uses.append(ObjectUse(item.type_name, tuple(sorted(gaps))))
        screens.append(tuple(uses))
    return Project(name, tuple(use for screen in screens for use in screen), tuple(screens))


def read_counts(name: str, text: str, types: Collection[str]) -> list[Project]:
    """Return the projects of the JSON *text*, which has the number of objects of each type.

    Raise ValueError if it has another form. The message names a project by its position.
    """
    try:
        data = json.loads(text)
    except ValueError:
        raise ValueError(f"{name} is not valid JSON.") from None
    if not isinstance(data, dict):
        raise ValueError(f'{name}: pass {{"a project": {{"PushButton": 8}}}}.')
    projects = []
    for number, counts in enumerate(data.values(), 1):
        where = f"{name}, project {number}"
        if not isinstance(counts, dict) or not counts:
            raise ValueError(f"{where}: pass the number of objects of each type.")
        for position, (type_name, count) in enumerate(counts.items(), 1):
            if type_name not in types:
                raise ValueError(f"{where}: entry {position} is not the name of an EA9 type.")
            if type(count) is not int or count < 1:
                raise ValueError(f"{where}: the number of entry {position} must be 1 or more.")
        objects = tuple(ObjectUse(kind) for kind, count in counts.items() for _ in range(count))
        projects.append(Project(where, objects))
    return projects


def average(values: Iterable[float]) -> float:
    """Return the average of *values*, or 0 if there are none."""
    listed = list(values)
    return sum(listed) / len(listed) if listed else 0.0


def share(items: Sequence[ObjectUse], good: Callable[[ObjectUse], bool]) -> float:
    """Return the share of *items* that are *good*. A project with no objects is covered."""
    return average(good(item) for item in items) if items else 1.0


def next_types(projects: Sequence[Project], supported: Collection[str]) -> list[Step]:
    """Return the types to add. Each one raises the average share the most at its place."""
    have = set(supported)
    weights: dict[str, float] = defaultdict(float)
    used = [Counter(obj.type_name for obj in project.objects) for project in projects]
    for counts in used:
        for type_name, count in counts.items():
            weights[type_name] += count / counts.total() / len(projects)
    steps = []
    # Adding one type does not change what another adds, so the order is that of the weights.
    for type_name in sorted(weights.keys() - have, key=lambda kind: (-weights[kind], kind)):
        have.add(type_name)
        covered = 1.0 - sum(weight for kind, weight in weights.items() if kind not in have)
        whole = sum(counts.keys() <= have for counts in used)
        steps.append(Step(type_name, covered, whole))
    return steps


def setting_names(text: str) -> tuple[frozenset[str], dict[tuple[str, int], str]]:
    """Return the types of `ea9_settings.json` and the name of each setting of a type."""
    kinds = json.loads(text)["kinds"]
    names = {
        (kind, setting["id"]): "/".join(setting["names"])
        for kind, table in kinds.items()
        for setting in table["settings"]
    }
    return frozenset(kinds) | {_GROUP}, names


def report(
    projects: Sequence[Project], names: dict[tuple[str, int], str], settings: int = 10
) -> str:
    """Return the text that the script prints for *projects*."""
    read = [(project, project.screens) for project in projects if project.screens is not None]

    def is_supported(obj: ObjectUse) -> bool:
        return obj.type_name in CLASSES

    def is_complete(obj: ObjectUse) -> bool:
        return is_supported(obj) and not obj.gaps and not obj.raw

    objects = sum(len(project.objects) for project in projects)
    screens = sum(len(found) for _, found in read)
    lines = [f"{len(projects)} projects with {objects} objects. Each project counts the same."]
    if read:
        lines.append(f"{len(read)} of them are .eap9 files, with {screens} screens.")
    lines += ["", f"{'':28}{'objects':>9}{'screens':>9}{'projects':>12}"]
    # A project from a file of counts has no properties and no screens.
    for title, good, group in (
        ("The type is supported", is_supported, projects),
        ("Every property has a field", is_complete, [project for project, _ in read]),
    ):
        if not group:
            continue
        covered = average(share(project.objects, good) for project in group)
        pages = [average(all(map(good, page)) for page in found) for _, found in read if found]
        whole = sum(all(map(good, project.objects)) for project in group)
        in_screens = f"{100 * average(pages):8.1f}%" if pages else f"{'-':>9}"
        lines.append(f"{title:28}{100 * covered:8.1f}%{in_screens}{f'{whole} of {len(group)}':>12}")

    now = average(share(project.objects, is_supported) for project in projects)
    whole = sum(all(map(is_supported, project.objects)) for project in projects)
    lines += ["", f"{'Types to add next':28}{'objects':>9}{'projects':>12}"]
    lines.append(f"{'  (now)':28}{100 * now:8.1f}%{whole:12}")
    before = now
    for step in next_types(projects, CLASSES):
        reached = [f"{goal}%" for goal in GOALS if before < goal / 100 <= step.share + 1e-9]
        mark = f"  {', '.join(reached)} reached" if reached else ""
        lines.append(f"  {step.type_name:26}{100 * step.share:8.1f}%{step.whole:12}{mark}")
        before = step.share

    found: dict[Gap, float] = defaultdict(float)
    raw: dict[str, float] = defaultdict(float)
    for project, _ in read:
        for obj in project.objects:
            if obj.raw:
                raw[obj.type_name] += 1 / len(project.objects) / len(read)
            for gap in obj.gaps:
                found[gap] += 1 / len(project.objects) / len(read)
    if found and settings:
        lines += ["", f"{'Settings to add next':46}{'objects that have it':>22}"]
        for (type_name, number, has_field), weight in sorted(
            found.items(), key=lambda item: (-item[1], item[0])
        )[:settings]:
            name = names.get((type_name, number), "no name")
            what = f"  {type_name} {number:#06x} {name}"
            note = "  The field cannot hold the value." if has_field else ""
            lines.append(f"{what:46}{100 * weight:21.1f}%{note}")

    if raw:
        lines += ["", "Objects with a name, a rectangle or a number of digits that no field holds"]
        for type_name, weight in sorted(raw.items(), key=lambda item: (-item[1], item[0])):
            lines.append(f"  {type_name:44}{100 * weight:21.1f}%")

    lines += ["", f"{'objects':>9}{'type':>9}{'properties':>12}  project"]
    for project in projects:
        full = f"{100 * share(project.objects, is_complete):11.1f}%"
        lines.append(
            f"{len(project.objects):9}{100 * share(project.objects, is_supported):8.1f}%"
            f"{full if project.screens is not None else '-':>12}  {project.name}"
        )
    return "\n".join(lines)


def find_files(paths: Iterable[str]) -> Iterator[tuple[str, Path]]:
    """Yield each `.eap9` file of *paths* and the name that the output may use for it."""
    for given in paths:
        path = Path(given)
        if path.is_dir():
            files = sorted(p for p in path.iterdir() if p.suffix.lower() == ".eap9")
            for number, file in enumerate(files, 1):
                yield f"{given}, file {number}", file
        else:
            yield given, path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print how much of EA9 projects pycmore writes.")
    parser.add_argument("paths", nargs="*", metavar="PATH", help="an .eap9 file or a folder")
    parser.add_argument(
        "--counts", action="append", default=[], metavar="FILE", help="JSON with counts of types"
    )
    parser.add_argument(
        "--settings", type=int, default=10, metavar="N", help="list N settings to add (default 10)"
    )
    args = parser.parse_args(argv)
    types, names = setting_names(SETTINGS.read_text(encoding="utf-8"))

    if args.paths or args.counts:
        files = list(find_files(args.paths))
    else:
        found = [file for _, file in find_files([str(SAMPLES)])]
        files = [(f"sample {number}", file) for number, file in enumerate(found, 1)]
    projects: list[Project] = []
    problems = []
    for name, file in files:
        try:
            projects.append(read_project(name, parse_project(file.read_bytes())))
        except OSError as error:
            problems.append(f"Could not read {name}: {error.strerror}.")
        except ValueError:
            # The message of the reader can hold a text of the project.
            problems.append(f"{name} is not an .eap9 file that pycmore can read.")
    for given in args.counts:
        try:
            text = Path(given).read_text(encoding="utf-8")
            projects += read_counts(given, text, types)
        except OSError as error:
            problems.append(f"Could not read {given}: {error.strerror}.")
        except UnicodeDecodeError:
            problems.append(f"{given} is not a UTF-8 file.")
        except ValueError as error:
            problems.append(str(error))
    for problem in problems:
        print(problem, file=sys.stderr)
    if not projects:
        print("There is no project to measure. Pass an .eap9 file.", file=sys.stderr)
        return 2
    print(report(projects, names, args.settings))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
