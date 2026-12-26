"""Read an `.eap9` file that pycmore wrote.

`read_source` returns the screens and the tags for a comparison with another project. It uses only the
container, the records of the screens and the rows of the tags. It does not need the dataclass of any object
type. `read_screens` returns the screens with their objects.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..live._jet import JetDatabase, JetError
from ..live._project import (
    _QUERIES,
    CLICK_PROTOCOLS,
    DeviceRow,
    devices_from_table,
    tag_from_row,
)
from ..tags import Tag
from ._container import V6_52, Container, parse_container, version_text
from ._fonts import _font_map, _read_list
from ._records import ScreenRecord, parse_screen
from ._sheets import SHEETS, parse_sheets

if TYPE_CHECKING:
    from .objects import Screen

_DATABASE = 6  # The section that holds the Jet database.
_DATABASE_HEAD = 48  # The bytes before the database in that section.
_FIRST_SYSTEM_TAG = 30001  # The tags of the user have the numbers below this one.


class SourceError(ValueError):
    """Raised when a file is not an `.eap9` project that pycmore can read."""


@dataclass(frozen=True)
class SourceScreen:
    """A screen of the file. All its objects end at the column `right` and the row `bottom`."""

    number: int
    title: str
    right: int
    bottom: int


@dataclass(frozen=True)
class Source:
    """What an `.eap9` file adds to a project. `tags` leaves out the system tags of the editor.

    `devices` has the row of each device by name, and `sheets` the text of each recipe sheet by name."""

    screens: tuple[SourceScreen, ...]
    tags: dict[str, Tag]
    devices: dict[str, DeviceRow]
    sheets: dict[str, str]


def _screen(record: ScreenRecord) -> SourceScreen:
    # An edge is the first column or row after the object.
    right = max((obj.rect[2] for obj in record.objects), default=0)
    bottom = max((obj.rect[3] for obj in record.objects), default=0)
    return SourceScreen(record.number, record.title, right, bottom)


@contextmanager
def tag_database(
    section: bytes | None, open_database: Callable[[Path], JetDatabase] = JetDatabase
) -> Generator[JetDatabase]:
    """Yield a copy of the database in *section*, the one of an `.eap9` or `.mgp` file that holds it.

    Raises:
        ValueError: *section* has no database.
    """
    if section is None or len(section) <= _DATABASE_HEAD:
        raise ValueError("it has no tag database.")
    with tempfile.TemporaryDirectory(prefix="pycmore-", ignore_cleanup_errors=True) as folder:
        mdb = Path(folder) / "tags.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        yield open_database(mdb)


def _tags(
    path: Path, section: bytes | None, open_database: Callable[[Path], JetDatabase]
) -> tuple[dict[str, Tag], dict[str, DeviceRow]]:
    """Return the user's tags and the devices in *section*, the one that holds the database."""
    with tag_database(section, open_database) as database:
        table, settings, rows = database.query_many(
            [_QUERIES[name] for name in ("Device", "DeviceSettings", "Tag")]
        )
    # The tags get the device without its address, as those that `read_project` returns.
    devices = devices_from_table(table)
    tags: dict[str, Tag] = {}
    names: dict[str, str] = {}
    for row in rows.dicts():
        if int(row["TagID"]) >= _FIRST_SYSTEM_TAG:
            continue
        tag, reason = tag_from_row(row, devices)
        if tag is None:
            raise ValueError(f"pycmore cannot read its tag {row['TagName']!r}, because {reason}.")
        if tag.device is not None and tag.device.protocol not in CLICK_PROTOCOLS:
            raise SourceError(
                f"{path} has tags of {tag.device}, which is not a CLICK. add-screens can check only the tags of a "
                "CLICK. If you passed workspace= to write_ea9, the import uses the tags of your project. Import the "
                "file in C-more without add-screens."
            )
        if (other := names.setdefault(tag.tag_name.casefold(), tag.tag_name)) != tag.tag_name:
            raise ValueError(f"its tags {other} and {tag.tag_name} differ only in case.")
        tags[tag.tag_name] = tag
    return tags, {row.name: row for row in devices_from_table(settings).values()}


@contextmanager
def _named(path: Path) -> Generator[None]:
    """Turn a `ValueError` about the contents of the file *path* into a `SourceError` that names it."""
    try:
        yield
    except (JetError, SourceError):
        raise
    except ValueError as error:
        raise SourceError(
            f"{path} is not an .eap9 file that pycmore wrote: {error} Write it again with pycmore."
        ) from error


def _records(path: Path) -> tuple[Container, tuple[ScreenRecord, ...]]:
    """Return the contents of the `.eap9` file *path*, and the record of each of its screens."""
    try:
        data = path.read_bytes()
    except (OSError, ValueError) as error:  # ValueError: the path has a NUL.
        reason = getattr(error, "strerror", None) or error
        raise SourceError(f"pycmore could not read {path}: {reason}. Check the path.") from error
    container = parse_container(data)
    if container.version != V6_52:
        raise ValueError(f"it is a file of version {version_text(container.version)}.")
    if not container.screens:
        raise ValueError("it has no screens.")
    screens = []
    for position, part in enumerate(container.screens, 1):
        try:
            screens.append(parse_screen(part))
        except ValueError as error:
            count = len(container.screens)
            raise ValueError(f"screen {position} of {count}: {error}") from None
    return container, tuple(screens)


def read_source(path: Path, open_database: Callable[[Path], JetDatabase] = JetDatabase) -> Source:
    """Return the screens and the tags of the `.eap9` file *path*.

    Raises:
        SourceError: The file cannot be read, or its layout is not the one that pycmore writes.
        JetError: This computer cannot read a Jet database.
    """
    with _named(path):
        container, records = _records(path)
        sheets = parse_sheets(container.sections[SHEETS] or bytes(2))
        screens = tuple(_screen(record) for record in records)
        return Source(screens, *_tags(path, container.sections[_DATABASE], open_database), sheets)


def read_screens(path: Path) -> tuple[Screen, ...]:
    """Return the screens of the `.eap9` file *path* with their objects.

    This function does not open the database, so it works on every computer. The objects have no names of tags
    and no pictures. Their `extra` has the numbers of these.

    Raises:
        SourceError: The file cannot be read, or its layout is not the one that pycmore writes.
    """
    # The commands that need only `read_source` do not load the object types.
    from ._convert import screen_from_record

    with _named(path):
        container, records = _records(path)
        fonts = _font_map(_read_list(container.sections[0] or b"")[0])
        return tuple(screen_from_record(record, fonts=fonts) for record in records)
