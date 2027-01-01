"""Put each object that the EA9 editor made next to the one that `read_ea9` and `write_ea9` make of it.

`write_pairs` writes a project with both. The object of the editor has the settings of its file, also in what it
leaves out. Only its name, its place and the numbers of its tags, fonts and pictures are others.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pycmore.ea9 import micro, project
from pycmore.ea9._images import Picture
from pycmore.ea9._object import StyledObject
from pycmore.ea9._records import ObjectRecord, Property, ScreenRecord
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import UNKNOWN, Maps
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.objects import Screen
from pycmore.screens import PANEL_4IN, PANEL_7IN, Panel, PanelSize, read_ea9, write_ea9
from pycmore.screens import Screen as Block

from . import editor_differences as found
from . import editor_objects as made

NAME = 0x61F6
TRIGGER = 0x3074
COLORS = (
    *((255, 255, 0), (255, 255, 255), (0, 0, 0), (255, 0, 255)),
    *((255, 0, 0), (192, 192, 192), (0, 255, 0), (0, 0, 255), (255, 255, 255), (0, 0, 0)),
)
"""The colors of `PICTURE`, from the left to the right. The first one is at the top left corner."""
_BAND = 2
PICTURE = Picture(20, 20, b"".join(bytes(color) * _BAND for color in COLORS) * 20)
"""It has the size of the picture in the fixture, because the file of the editor has sizes that depend on it."""


@dataclass(frozen=True)
class Room:
    """The part of a screen for the pairs. The buttons that set the tags are below."""

    panel: PanelSize
    height: int
    gap: int


EA9_ROOM = Room(PANEL_7IN, 410, 4)
CM5_ROOM = Room(PANEL_4IN, 240, 0)
"""The simulator of C-more 9.03 runs a CM5-T4W. Four objects of the EA9 editor are as wide as its panel."""

Change = Mapping[int | str, Any]
"""What differs from the object of the editor: the value in the file by its ID, or that of a field by its path. None
is no setting."""


@dataclass(frozen=True)
class Pair:
    """An object of the editor and what pycmore makes of it."""

    name: str
    record: ObjectRecord
    obj: StyledObject
    losses: tuple[micro.Loss, ...] = field(default=(), compare=False)

    @property
    def editor(self) -> str:
        return f"E {self.name}"

    @property
    def pycmore(self) -> str:
        return f"P {self.name}"


@cache
def _reader(name: str) -> dict[str, Any]:
    """Return what `read_ea9` passes with each object of the fixture *name*, but with `PICTURE` for each picture."""
    with patch.object(micro, "_read_object", wraps=micro._read_object) as read:
        read_ea9(made.fixture(name, False))
    options = dict(read.call_args.kwargs)
    pictures = dict.fromkeys(options["names"]["pictures"], PICTURE)
    return {**options, "names": {**options["names"], "pictures": pictures}}


@cache
def _old_project() -> Any:
    return read_ea9(made.fixture("numbers", False)).screens[0].project


def read_pair(name: str, project_name: str, record: ObjectRecord, change: Change) -> Pair:
    """Return the pair for *record* with *change*."""
    props = {prop.path: prop for prop in CLASSES[record.type_name].SETTINGS}
    own = {
        key: value
        if value is None or isinstance(key, int)
        else Property(props[key].id, props[key].rule.encode(value)).value
        for key, value in change.items()
    }
    by_id = {key if isinstance(key, int) else props[key].id: value for key, value in own.items()}
    items = [item for item in record.properties if item.id not in by_id]
    items += [Property(key, value) for key, value in by_id.items() if value is not None]
    changed = replace(record, properties=tuple(items))
    obj, losses = micro._read_object(changed, **_reader(project_name))
    assert isinstance(obj, StyledObject)
    # A file can have the objects of only one old project.
    obj = replace(obj, project=_old_project())
    return Pair(name, changed, obj, tuple(losses))


def pairs(project_name: str) -> Iterator[Pair]:
    """Yield a pair for each object in a fixture of the EA9 editor. Its name has the type and the first tag."""
    for entry, record in found.of_the_editor(project_name, False):
        name = " ".join((entry.type_name, *entry.tags[:1]))
        yield read_pair(name, project_name, record, {})


def variant(name: str, type_name: str, tag: str | None, change: Change) -> Pair:
    """Return the pair for the object of the editor with this type and this tag, and with *change*."""
    for project_name in made.projects(False):
        for entry, record in found.of_the_editor(project_name, False):
            if entry.type_name == type_name and (tag is None or entry.tags[0] == tag):
                return read_pair(name, project_name, record, change)
    raise LookupError(f"The editor made no {type_name} with {tag}.")


def placed(items: Iterable[Pair], room: Room) -> Iterator[list[tuple[Pair, Rect, Rect]]]:
    """Yield the pairs for each screen, with the places of the two objects."""
    page: list[tuple[Pair, Rect, Rect]] = []
    gap = room.gap
    x = y = gap
    high = 0
    for pair in sorted(items, key=lambda pair: pair.obj.rect.height):
        width, height = pair.obj.rect.width, pair.obj.rect.height
        across = 2 * (width + gap)
        if x + across > room.panel.width:
            x, y, high = gap, y + high + gap, 0
        if y + height > room.height:
            yield page
            page, x, y, high = [], gap, gap, 0
        at = Rect(x, y, width, height), Rect(x + width + gap, y, width, height)
        page.append((pair, *at))
        x, high = x + across, max(high, height)
    if page:
        yield page


def screens_of(
    items: Iterable[Pair], first: int, below: Callable[[], None], room: Room = EA9_ROOM
) -> list[Screen]:
    """Return the screens with *items*. *below* adds the objects at the bottom of each one."""
    result = []
    for number, page in enumerate(placed(items, room), first):
        with Panel(room.panel, tags=made.TAGS) as hmi, Block(number, f"S{number}", title_bar=False):
            below()
        (screen,) = hmi.screens
        twins = (
            replace(pair.obj, name=name, rect=rect)
            for pair, left, right in page
            for name, rect in ((pair.editor, left), (pair.pycmore, right))
        )
        result.append(replace(screen, objects=(*screen.objects, *twins)))
    return result


def _renumbered(item: Property, pair: Pair, maps: Maps) -> Property:
    """Return *item* with the number that its tag, font or picture has in *maps*."""
    names = _reader("numbers" if pair.record in _records("numbers") else "others")["names"]
    if item.id == TRIGGER:
        return Property(item.id, maps.tags[names["tags"][item.value]])
    cls = CLASSES[pair.record.type_name]
    rule = next((prop.rule for prop in cls.SETTINGS if prop.id == item.id), None)
    if rule is None or not rule.refers:
        return item
    value = rule.load(item.value, names)
    assert value is not UNKNOWN, (pair.name, item)
    return Property(item.id, rule.store(value, maps))


@cache
def _records(name: str) -> frozenset[ObjectRecord]:
    return frozenset(record for _, record in found.of_the_editor(name, False))


def write_pairs(path: Path, screens: Iterable[Screen], items: Iterable[Pair]) -> None:
    """Write *screens* to *path*. The objects of the editor in them get the settings of their files."""
    by_name = {pair.editor: pair for pair in items}
    convert = project.screen_to_record

    def converted(screen: Screen, **options: Any) -> ScreenRecord:
        record = convert(screen, **options)
        maps = Maps(options["tags"], options["fonts"], options["pictures"])
        objects = []
        for obj in record.objects:
            if (pair := by_name.get(obj.name or "")) is not None:
                kept = (item for item in pair.record.properties if item.id != NAME)
                own = (_renumbered(item, pair, maps) for item in kept)
                obj = replace(obj, properties=(Property(NAME, pair.editor), *own))
            objects.append(obj)
        return replace(record, objects=tuple(objects))

    with patch.object(project, "screen_to_record", converted), warnings.catch_warnings():
        warnings.simplefilter("ignore")
        write_ea9(path, screens, made.TAGS)
