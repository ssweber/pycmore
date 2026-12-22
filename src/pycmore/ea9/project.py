"""Write an `.eap9` project from screens and tags.

`write_ea9` copies a blank project, `base_t7cl.eap9.gz`, and replaces its screens. It adds the
fonts to the first section and the tags to the Jet database. The base is a project for a 7 inch
panel and one CLICK. `devtools/ea9_base.py` makes it.

Bytes that pycmore does not decode stay as they are in the base. Each screen gets the undecoded
bytes of the base's blank screen, unless it has its own `head` and `settings`.
"""

from __future__ import annotations

import gzip
import os
import struct
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path

from .._common import unique_records
from ..live._jet import JetDatabase, JetError
from ..live._project import CLICK_PROTOCOL, check_address, insert_tag
from ..tags import (
    INTERNAL_DEVICE,
    MAX_STRING_CHARS,
    MAX_TAG_NAME,
    MIN_STRING_CHARS,
    Tag,
    TagDataType,
    _unique_tags,
)
from ._container import Container, format_container, parse_container
from ._convert import screen_fonts, screen_to_record
from ._fonts import _read_list, add_fonts
from ._records import format_screen, parse_screen
from ._schema import SCHEMA, FontRef, TagRef
from .objects import RawObject, Screen, ScreenObject, _get, _is_set, _ScreenObject

PANEL_WIDTH, PANEL_HEIGHT = 800, 480
PLC_DEVICE = "DEV001"
"""The name of the CLICK in the base project."""

_BASE = Path(__file__).with_name("base_t7cl.eap9.gz")
_DATABASE = 6  # The section that holds the Jet database.
_DATABASE_HEAD = 48  # The bytes before the database in that section. They are six dates.
_DEVICES = {INTERNAL_DEVICE: 1, PLC_DEVICE: 2}  # The rows of the base's Device table.
_LAST_SCREEN = 999  # The editor refuses a screen number outside 1 to 999.
_FIRST_SYSTEM_TAG = 30001  # User tags count from 1, and the system tags follow at 30001.
# The settings that hold the number of a tag and that have no field: INTERLOCKTAGID and SOUNDTAGID.
_OTHER_TAG_IDS = frozenset({0x307B, 0x307C})


def write_ea9(
    path: str | Path, screens: Iterable[Screen], tags: Mapping[str, Tag] | Iterable[Tag]
) -> None:
    """Write the `.eap9` project with *screens* and *tags* to *path*.

    The panel is 800 x 480 pixels. The project has one PLC, a CLICK with the device name
    `DEV001`. Its IP address is empty. A tag is an internal tag or a tag of that CLICK. The
    file has every tag of *tags*, also those that no screen uses.

    If this function raises, it writes no file, and a file that is already at *path* stays as
    it was.

    Raises:
        TypeError: An item of *screens* is not a `Screen`, or an item of *tags* is not a `Tag`.
        ValueError: The project is not valid. Each line of the message names one problem, with
            its screen and object or its tag.
        JetError: This is not Windows and there are tags, or the Jet database refused the tags.
        OSError: The file cannot be written.
    """
    path = Path(path)
    if path.suffix.lower() != ".eap9":
        raise ValueError(f"{path.name!r} does not end in .eap9. C-more opens no other name.")
    pages = unique_records(screens, Screen, lambda screen: screen.number, "number")
    records = _unique_tags(tags)
    problems = [*_tag_problems(records), *_screen_problems(pages.values(), records)]
    if problems:
        raise ValueError("\n".join(problems))
    base = parse_container(gzip.decompress(_BASE.read_bytes()))
    _replace_file(path, format_container(_build(base, tuple(pages.values()), records)))


def _references(obj: ScreenObject) -> Iterator[tuple[str, str]]:
    """Yield the path of each field of *obj* that names a tag, and the name."""
    if isinstance(obj, RawObject):
        return
    for prop in SCHEMA[type(obj).__name__]:
        if isinstance(prop.rule, TagRef) and _is_set(name := _get(obj, prop.path)):
            yield prop.path, name


def _tag_problems(tags: Mapping[str, Tag]) -> Iterator[str]:
    folded: dict[str, str] = {}
    for name, tag in tags.items():
        owner = f"Tag {name!r}"
        if not 1 <= len(name) <= MAX_TAG_NAME:
            yield f"{owner}: its name has {len(name)} characters. Pass 1 to {MAX_TAG_NAME}."
        other = folded.setdefault(name.casefold(), name)
        if other != name:
            yield f"{owner}: its name differs from the tag {other!r} only in case. Rename one."
        count = tag.data_count
        if tag.data_type == TagDataType.ASCII_STRING and (
            count % 2 or not MIN_STRING_CHARS <= count <= MAX_STRING_CHARS
        ):
            yield (
                f"{owner}: data_count is {count}. Pass an even number from {MIN_STRING_CHARS} "
                f"to {MAX_STRING_CHARS}."
            )
        if (tag.device_name, tag.protocol_id) == (INTERNAL_DEVICE, 0):
            if tag.address:
                yield f"{owner}: it has the address {tag.address!r}. An internal tag has none."
        elif (tag.device_name, tag.protocol_id) != (PLC_DEVICE, CLICK_PROTOCOL):
            yield (
                f"{owner}: its device is {tag.device_name!r} with the protocol "
                f"{tag.protocol_id}. The project has only the internal device "
                f"{INTERNAL_DEVICE!r} (0) and the CLICK {PLC_DEVICE!r} ({CLICK_PROTOCOL})."
            )
        elif why := check_address(tag):
            yield f"{owner}: {why}."
    if len(tags) >= _FIRST_SYSTEM_TAG:
        yield f"There are {len(tags)} tags. A project holds at most {_FIRST_SYSTEM_TAG - 1}."


def _screen_problems(screens: Iterable[Screen], tags: Mapping[str, Tag]) -> Iterator[str]:
    screens = tuple(screens)
    if not screens:
        yield "There are no screens. Pass at least one."
    for screen in screens:
        where = f"Screen {screen.number} {screen.title!r}"
        if not 1 <= screen.number <= _LAST_SCREEN:
            yield f"{where}: number must be 1 to {_LAST_SCREEN}."
        for obj in screen.objects:
            if isinstance(obj, RawObject):
                yield (
                    f"{where}: {obj.record.type_name} {obj.name!r} is a RawObject. Its tags and "
                    "fonts are numbers of another project."
                )
                continue
            owner = f"{where}, {type(obj).__name__} {obj.name!r}"
            rect = obj.rect
            if (
                min(rect.x, rect.y) < 0
                or rect.right > PANEL_WIDTH
                or rect.bottom > PANEL_HEIGHT
            ):
                yield (
                    f"{owner}: its rectangle goes from ({rect.x}, {rect.y}) to ({rect.right}, "
                    f"{rect.bottom}). It must lie inside the {PANEL_WIDTH} x {PANEL_HEIGHT} panel."
                )
            for path, name in _references(obj):
                if name not in tags:
                    yield f"{owner}: {path} is {name!r}. There is no tag with that name in tags."
            yield from _extra_problems(owner, obj)


def _extra_problems(owner: str, obj: _ScreenObject) -> Iterator[str]:
    """Yield a problem for each number in `extra` that refers to a tag or font by position."""
    references = _OTHER_TAG_IDS | {
        prop.id
        for prop in SCHEMA[type(obj).__name__]
        if isinstance(prop.rule, TagRef | FontRef)
    }
    for item in obj.extra:
        if item.id in references:
            yield (
                f"{owner}: extra has the property {item.id:#06x}. Its value {item.value!r} is "
                "the number of a tag or font of another project."
            )


def _build(base: Container, screens: tuple[Screen, ...], tags: Mapping[str, Tag]) -> Container:
    """Return *base* with *screens* instead of its own, and with their fonts and *tags*."""
    template = parse_screen(base.screens[0])
    sections = list(base.sections)
    project, database = sections[0], sections[_DATABASE]
    assert project is not None and database is not None  # The base has both.
    project, fonts = add_fonts(project, (font for screen in screens for font in screen_fonts(screen)))
    sections[0] = _list_screens(project, [screen.number for screen in screens])
    numbers = {name: number for number, name in enumerate(tags, 1)}
    records = tuple(
        format_screen(screen_to_record(screen, tags=numbers, fonts=fonts, template=template))
        for screen in screens
    )
    uses = Counter(name for s in screens for obj in s.objects for _, name in _references(obj))
    sections[_DATABASE] = _add_tags(database, tags, uses)
    return Container(tuple(sections), records)


def _list_screens(section: bytes, numbers: list[int]) -> bytes:
    """Return the first section with *numbers* as its list of screens.

    The list follows the fonts. It is a 16-bit count and the number of each screen.
    """
    _, at = _read_list(section)
    count = struct.unpack_from("<H", section, at)[0]
    listed = struct.pack(f"<{len(numbers) + 1}H", len(numbers), *numbers)
    return section[:at] + listed + section[at + 2 + 2 * count :]


def _add_tags(section: bytes, tags: Mapping[str, Tag], uses: Mapping[str, int]) -> bytes:
    """Return the database section with *tags* added. *uses* counts the uses of each tag."""
    if not tags:
        return section
    if sys.platform != "win32":
        raise JetError(
            "write_ea9 can write tags only on Windows, because an .eap9 file holds them in a "
            "Jet database.",
            nothing_written=True,
        )
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "tags.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        database = JetDatabase(mdb)
        taken = {row[0].casefold(): row[0] for row in database.query("SELECT TagName FROM Tag").rows}
        problems = [
            f"Tag {name!r}: {taken[name.casefold()]!r} is a system tag. Rename the tag."
            for name in tags
            if name.casefold() in taken
        ]
        if problems:
            raise ValueError("\n".join(problems))
        database.write(
            [
                insert_tag(number, _DEVICES[tag.device_name], tag, uses[name]).statement()
                for number, (name, tag) in enumerate(tags.items(), 1)
            ]
        )
        return section[:_DATABASE_HEAD] + mdb.read_bytes()


def _replace_file(path: Path, data: bytes) -> None:
    """Write *data* to a new file next to *path*, and then give it the name *path*."""
    partial = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        partial.write_bytes(data)
        os.replace(partial, path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
