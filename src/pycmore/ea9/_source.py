"""Read an `.eap9` or `.mgp` file that pycmore wrote.

`read_source` returns the screens, the tags and the messages for a comparison with another project. It uses
only the container, the records of the screens and the rows of the database. It does not need the dataclass of
any object type. `read_screens` returns the screens of an `.eap9` file with their objects.
"""

from __future__ import annotations

import struct
import tempfile
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from ..live._editors import MICRO as MICRO_PROGRAM
from ..live._jet import JetDatabase, JetError
from ..live._project import (
    _QUERIES,
    DeviceRow,
    cells_from_row,
    devices_from_table,
    project_from_tables,
    tag_from_row,
    with_every_table,
)
from ..messages import Message
from ..tags import CLICK_PROTOCOL, Cells, Tag
from ._container import EA9, MICRO, V6_52, Container, Format, parse_container, version_text
from ._fonts import _font_map, _read_list
from ._records import ScreenRecord, parse_screen
from ._sheets import SHEETS, parse_sheets

if TYPE_CHECKING:
    from .objects import Screen

_DATABASE = 6  # The section that holds the Jet database.
_DATABASE_HEAD = 48  # The bytes before the database in that section.
_FIRST_SYSTEM_TAG = 30001  # The tags of the user have the numbers below this one.


class SourceError(ValueError):
    """Raised when a file is not an `.eap9` or `.mgp` project that pycmore can read."""


@dataclass(frozen=True)
class SourceScreen:
    """A screen of the file. All its objects end at the column `right` and the row `bottom`."""

    number: int
    title: str
    right: int
    bottom: int


@dataclass(frozen=True)
class Source:
    """What a file adds to a project. `tags` leaves out the system tags of the editor.

    `devices` has the row of each device by name, and `sheets` the text of each recipe sheet by name. `cells`
    says how the file stores the address of each tag.

    Only an `.mgp` file has the last three. `messages` has its messages by number, and `panel` the width and the
    height of the panel that it is for. `alarms` is the number of its alarms, or None if pycmore cannot read them.
    """

    screens: tuple[SourceScreen, ...]
    tags: dict[str, Tag]
    devices: dict[str, DeviceRow]
    sheets: dict[str, str]
    cells: dict[str, Cells]
    messages: dict[int, Message] = field(default_factory=dict)
    panel: tuple[int, int] | None = None
    alarms: int | None = 0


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


@dataclass(frozen=True)
class _Rows:
    """What `_read_rows` read from the database of a file. `names` has the name of each tag by its `TagID`."""

    tags: dict[str, Tag]
    cells: dict[str, Cells]
    names: dict[int, str]
    devices: dict[str, DeviceRow]
    messages: dict[int, Message]


def _read_rows(
    section: bytes | None, form: Format, open_database: Callable[[Path], JetDatabase]
) -> _Rows:
    """Return the user's tags, the devices and the messages in *section*, the one that holds the database.

    Only a file for C-more Micro has messages. `write_ea9` writes none."""
    wanted = ["Device", "DeviceSettings", "Tag", *(["Message"] if form is MICRO else [])]
    with tag_database(section, open_database) as database:
        found = dict(
            zip(wanted, database.query_many([_QUERIES[name] for name in wanted]), strict=True)
        )
    # The tags get the device without its address, as those that `read_project` returns.
    devices = devices_from_table(found["Device"])
    tags: dict[str, Tag] = {}
    cells: dict[str, Cells] = {}
    names: dict[int, str] = {}
    folded: dict[str, str] = {}
    for row in found["Tag"].dicts():
        names[int(row["TagID"])] = str(row["TagName"])
        if int(row["TagID"]) >= _FIRST_SYSTEM_TAG:
            continue
        tag, reason = tag_from_row(row, devices)
        if tag is None:
            raise ValueError(f"pycmore cannot read its tag {row['TagName']!r}, because {reason}.")
        if (other := folded.setdefault(tag.tag_name.casefold(), tag.tag_name)) != tag.tag_name:
            raise ValueError(f"its tags {other} and {tag.tag_name} differ only in case.")
        tags[tag.tag_name] = tag
        cells[tag.tag_name] = cells_from_row(row)
    messages: dict[int, Message] = {}
    if form is MICRO:
        project = project_from_tables(
            with_every_table({"Message": found["Message"]}), MICRO_PROGRAM
        )
        for number, reason in project.skipped["messages"].items():
            raise ValueError(f"pycmore cannot read its message {number}, because {reason}.")
        messages = project.messages
    settings = devices_from_table(found["DeviceSettings"])
    return _Rows(tags, cells, names, {row.name: row for row in settings.values()}, messages)


@contextmanager
def _named(path: Path) -> Generator[None]:
    """Turn a `ValueError` about the contents of the file *path* into a `SourceError` that names it."""
    try:
        yield
    except (JetError, SourceError):
        raise
    except ValueError as error:
        raise SourceError(
            f"{path} is not an {_form(path).suffix} file that pycmore wrote: {error} Write it again with pycmore."
        ) from error


def _form(path: Path) -> Format:
    """Return the format that the name of the file *path* says."""
    return MICRO if path.suffix.lower() == MICRO.suffix else EA9


def _records(path: Path) -> tuple[Container, tuple[ScreenRecord, ...]]:
    """Return the contents of the file *path*, and the record of each of its screens."""
    form = _form(path)
    try:
        data = path.read_bytes()
    except (OSError, ValueError) as error:  # ValueError: the path has a NUL.
        reason = getattr(error, "strerror", None) or error
        raise SourceError(f"pycmore could not read {path}: {reason}. Check the path.") from error
    container = parse_container(data, form)
    if form is EA9 and container.version != V6_52:
        raise ValueError(f"it is a file of version {version_text(container.version)}.")
    if not container.screens:
        raise ValueError("it has no screens.")
    screens = []
    for position, part in enumerate(container.screens, 1):
        try:
            screens.append(parse_screen(part, form))
        except ValueError as error:
            count = len(container.screens)
            raise ValueError(f"screen {position} of {count}: {error}") from None
    return container, tuple(screens)


def read_source(path: Path, open_database: Callable[[Path], JetDatabase] = JetDatabase) -> Source:
    """Return the screens, the tags and the messages of the `.eap9` or `.mgp` file *path*.

    Raises:
        SourceError: The file cannot be read, or its layout is not the one that pycmore writes.
        JetError: This computer cannot read a Jet database.
    """
    with _named(path):
        container, records = _records(path)
        screens = tuple(_screen(record) for record in records)
        form = _form(path)
        rows = _read_rows(container.sections[_DATABASE], form, open_database)
        if form is EA9:
            sheets = parse_sheets(container.sections[SHEETS] or bytes(2))
            return Source(screens, rows.tags, rows.devices, sheets, rows.cells)
        panel, alarms = _panel_and_alarms(container, rows)
        return Source(
            screens, rows.tags, rows.devices, {}, rows.cells, rows.messages, panel, alarms
        )


def _panel_and_alarms(
    container: Container, rows: _Rows
) -> tuple[tuple[int, int] | None, int | None]:
    """Return the size of the panel of *container*, an `.mgp` file, and the number of its alarms.

    Each is None if pycmore cannot tell."""
    # A command that reads only an `.eap9` file does not load the object types.
    from ._micro import PANEL_TYPE_AT, PANELS
    from ._micro_alarms import read_alarms
    from .micro import _ALARMS, _base

    first, own = container.sections[0], container.sections[_ALARMS]
    blank = _base(CLICK_PROTOCOL).sections[_ALARMS]
    # Every file has the first section, and the base has both.
    assert first is not None and blank is not None
    panel = PANELS.get(struct.unpack_from("<H", first, PANEL_TYPE_AT)[0])
    found = None if own is None else read_alarms(own, blank, rows.names, rows.tags)
    if found is None:
        return panel, None
    # An alarm whose tag is missing is only in the losses, without a setting that the alarm has.
    return panel, len(found.alarms) + sum(lost.setting == "TagID" for lost in found.losses)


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
