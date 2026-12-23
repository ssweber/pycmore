"""Read the screens and the tags of an `.eap9` file for a comparison with another project.

`read_source` uses only the container, the records of the screens and the rows of the tags. It does
not need the dataclass of any object type.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..live._jet import JetDatabase, JetError
from ..live._project import _QUERIES, CLICK_PROTOCOLS, devices_from_table, tag_from_row
from ..tags import Tag
from ._container import V6_52, parse_container, version_text
from ._records import ScreenRecord, parse_screen
from ._sheets import SHEETS, parse_sheets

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

    `devices` maps the name of each device to its `DeviceID`, and `sheets` the name of each recipe
    sheet to its text."""

    screens: tuple[SourceScreen, ...]
    tags: dict[str, Tag]
    devices: dict[str, int]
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
    section: bytes | None, open_database: Callable[[Path], JetDatabase]
) -> tuple[dict[str, Tag], dict[str, int]]:
    """Return the user's tags and the devices in *section*, the one that holds the database."""
    with tag_database(section, open_database) as database:
        table, rows = database.query_many([_QUERIES["Device"], _QUERIES["Tag"]])
    devices = devices_from_table(table)
    tags: dict[str, Tag] = {}
    names: dict[str, str] = {}
    for row in rows.dicts():
        if int(row["TagID"]) >= _FIRST_SYSTEM_TAG:
            continue
        tag, reason = tag_from_row(row, devices)
        if tag is None:
            raise ValueError(f"pycmore cannot read its tag {row['TagName']!r}, because {reason}.")
        if not tag.is_internal and tag.protocol_id not in CLICK_PROTOCOLS:
            raise ValueError(f"its device {tag.device_name} is not a CLICK.")
        if (other := names.setdefault(tag.tag_name.casefold(), tag.tag_name)) != tag.tag_name:
            raise ValueError(f"its tags {other} and {tag.tag_name} differ only in case.")
        tags[tag.tag_name] = tag
    return tags, {device.name: device.device_id for device in devices.values()}


def read_source(path: Path, open_database: Callable[[Path], JetDatabase] = JetDatabase) -> Source:
    """Return the screens and the tags of the `.eap9` file *path*.

    Raises:
        SourceError: The file cannot be read, or its layout is not the one that pycmore writes.
        JetError: This computer cannot read a Jet database.
    """
    try:
        data = path.read_bytes()
    except (OSError, ValueError) as error:  # ValueError: the path has a NUL.
        reason = getattr(error, "strerror", None) or error
        raise SourceError(f"pycmore could not read {path}: {reason}. Check the path.") from error
    try:
        container = parse_container(data)
        if container.version != V6_52:
            raise ValueError(f"it is a file of version {version_text(container.version)}.")
        if not container.screens:
            raise ValueError("it has no screens.")
        screens = []
        for position, part in enumerate(container.screens, 1):
            try:
                screens.append(_screen(parse_screen(part)))
            except ValueError as error:
                count = len(container.screens)
                raise ValueError(f"screen {position} of {count}: {error}") from None
        sheets = parse_sheets(container.sections[SHEETS] or bytes(2))
        return Source(tuple(screens), *_tags(container.sections[_DATABASE], open_database), sheets)
    except JetError:
        raise
    except ValueError as error:
        raise SourceError(
            f"{path} is not an .eap9 file that pycmore wrote: {error} Write it again with pycmore."
        ) from error
