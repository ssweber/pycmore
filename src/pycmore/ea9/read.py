"""Read the `.eap9` projects of the EA9 editor.

`read_ea9` returns the screens and the tags of a project, and lists what it could not read. It shares its steps
with `pycmore.ea9.micro.read_micro`. `read_project` reads a file of either program.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any
from zlib import crc32

from ..colors import Color
from ..live._project import _STRINGS
from ..messages import Message
from ._container import EA9, MICRO, parse_container, version_text
from ._devices import ProjectDevices
from ._images import read_images
from ._micro_messages import read_messages
from ._palette import PALETTE
from ._panel_manager import without_settings
from ._panels import CM5_PANELS, EA9_MODELS, EA9_PANELS, PANEL_7IN, PANEL_EA3_4IN, PanelSize
from ._program import PROGRAMS
from ._records import ProjectRecord, parse_project
from ._sheets import SHEETS, parse_sheets
from ._warned import Flaw
from .build import _PAGE_NAME
from .kinds.recipe_table_buttons import CallRecipe, RecipeSheet
from .micro import (
    Loss,
    ScreenProject,
    named_errors,
    of_project,
    picture_losses,
    plc_losses,
    read_devices_of,
    read_micro,
    read_pages,
    read_tables,
    read_tags,
    setting_losses,
    table_losses,
)
from .project import (
    _BOXES,
    _DATABASE,
    _PICTURES,
    PANEL_HEIGHT,
    PANEL_MANAGER,
    PANEL_WIDTH,
    _base,
    protocol_list,
    shows_exponents,
    with_exponents,
)

__all__ = ["read_ea9", "read_project"]

# If a CM5 and an EA9 panel have the same pixels, this has the one of the CM5.
_PANELS = {
    (size.width, size.height): size
    for panel in (*EA9_PANELS.values(), *CM5_PANELS)
    for size in (panel, panel.portrait)
}
# What the sections without a name of their own hold, and those whose names say too little.
_SECTIONS = {
    4: "Sounds",
    5: "Videos",
    7: "Section 7",
    9: "Filters of the editor's lists",
}
_UNREAD = "It has bytes that pycmore does not decode, and they are not those of a blank project."
_CUT = (
    "It is missing or too short, so pycmore cannot tell whether Disable Exponent Notation is checked. It reads the "
    "project as if it is not."
)
# Where the first section has the version of the editor and the number of the panel.
_VERSION, _PANEL_TYPE = slice(10, 12), 60
_RHMI = 100  # The number of an EA9-RHMI in `EA9_MODELS`.
_PULL = "Open the project in the EA9 editor 6.80 or in C-more 9.03. `pycmore pull` then reads"


def read_ea9(path: str | Path) -> ScreenProject:
    """Return the screens and the tags of the `.eap9` project at *path*.

    `write_script` makes a Python script from the result. The screens have the same dataclasses that you write
    by hand::

        old = read_ea9("line3.eap9")
        for loss in old.losses:
            print(loss)
        write_ea9("copy.eap9", old.screens, old.tags)

    It reads the files of the EA9 editor 6.52 and 6.80, and those of `write_ea9`.

    Each setting of an object is in its field, in its `extra`, or in `losses`. The editor 6.80 leaves out a
    setting that has its default. The field is then None, except where `write_ea9` needs a value or would choose
    another one, such as the `total_digits` of a `NumericEntry`. The field then has the default itself.

    A field is also None, or False for a flag, if it cannot hold what the file has. `losses` then has the value,
    and `write_ea9` refuses the object. Each object also has in `unread` what its fields could not hold.

    An object is a `RawObject` if pycmore has no dataclass for its type, such as ``KeyButton``. The objects of a
    group are on the screen without the group.

    `model` is the panel of the project, such as ``EA9-T10CL``. A file of `write_ea9` does not say it, so `model` is
    then None. It is also None for an EA9-T7CL project of the editor 6.52, because that file looks the same. For a
    file of `write_ea9`, `panel` is the size of the screens. It can be wrong if the file has only popup windows. If a
    CM5 and an EA9 panel have that size, `panel` is that of the CM5, such as `PANEL_7IN`. If Disable Exponent
    Notation is checked in the project, `panel.exponents` is False. `write_ea9` then checks the box for these screens
    too.

    `messages` has the messages of the project as `pycmore.Message`. The `text_size` is the number in the file.

    `losses` also names what the project has besides screens and tags: events, messages, sounds and the settings
    of the Panel Manager. A setting that differs from that of a new project has a note, such as Start Screen Number. If
    pycmore does not know the setting, `losses` only names the section ``EA-ATR``.

    `losses` does not name the version, the dates and the backup folder of the file. It names what `write_ea9`
    refuses of a single object. It does not name what `write_ea9` refuses of a tag or of a whole screen, such as two
    objects with the same name. `write_ea9` then raises an error with the names.

    Raises:
        ValueError: The file is not an `.eap9` project that pycmore can read. The message names the file.
        JetError: This is not Windows, or the Jet database of the tags cannot be read. The message names
            the file.
        OSError: The file cannot be read.
    """
    path = Path(path)
    program = PROGRAMS[False]
    with named_errors(path):
        project = parse_project(path.read_bytes())
        sections = project.sections
        first = sections[0]
        assert first is not None  # parse_project checked it.
        width, height = _panel(first)
        size, model = _size_and_model(project, first)
        panel = _PANELS.get(size) or PanelSize(*size)
        if model is not None:
            panel = replace(panel, ea9=True)
        if not shows_exponents(sections):
            panel = replace(panel, exponents=False)
        images = sections[_PICTURES]
        _, pictures, unread = (b"", {}, {}) if images is None else read_images(images, EA9)
        sheets = parse_sheets(sections[SHEETS] or bytes(2))
        devices, rows, texts, counts = read_tables(sections[_DATABASE], program)
    found_devices, losses = read_devices_of(path, devices, micro=False)
    if (width, height) != (PANEL_WIDTH, PANEL_HEIGHT):
        reason = (
            f"The file of write_ea9 always has a panel of {PANEL_WIDTH} x {PANEL_HEIGHT} pixels. C-more imports "
            "the screens for another panel too, and keeps the places of the objects."
        )
        losses.append(Loss(None, "Panel", f"{width} x {height}", reason, note=True))
    losses += setting_losses(sections[PANEL_MANAGER], micro=False)
    losses += _section_losses(sections)
    losses += _count_losses(counts)
    messages, found = _read_messages(texts.dicts())
    losses += found
    tags, tag_names, found = read_tags(rows, found_devices)
    losses += found
    losses += plc_losses(found_devices, tags, program)

    losses += picture_losses(unread)
    recipes: dict[str, RecipeSheet] = {}
    for name, text in sheets.items():
        try:
            recipes[name] = RecipeSheet.read(text)
        except ValueError as error:
            losses.append(Loss(None, "Recipe sheet", name, f"pycmore cannot read it. {error}"))
    names = {"tags": tag_names, "pictures": pictures}
    screens, found = read_pages(project, tags, names, panel, recipes)
    losses += found
    used = {obj.sheet for s in screens for obj in s.objects if isinstance(obj, CallRecipe)}
    losses += [
        Loss(None, "Recipe sheet", name, "No button opens it, so write_ea9 does not write it.")
        for name in recipes
        if name not in used
    ]
    screens = of_project(screens, found_devices)
    return ScreenProject(panel, screens, tags, tuple(losses), model, messages, path)


def _size_and_model(project: ProjectRecord, first: bytes) -> tuple[tuple[int, int], str | None]:
    """Return the size of the panel of *project*, and its model such as "EA9-T10CL" or None.

    A file of `write_ea9` always names the EA9-T7CL, also if its screens are for another panel. But `Screen` adds a
    text in the size of the real one. The text of a popup window is smaller, and does not count. *first* is the first
    section.
    """
    size, base = _panel(first), _base().sections[0]
    assert base is not None
    model, _ = EA9_MODELS.get(first[_PANEL_TYPE], (None, ""))
    if first[_PANEL_TYPE] != base[_PANEL_TYPE]:
        return size, model
    if first[_VERSION] == base[_VERSION]:
        model = None
    texts = [screen.objects[0] for screen in project.screens if screen.objects]
    ours = len(texts) == len(project.screens) and all(text.name == _PAGE_NAME for text in texts)
    if not ours:
        return size, model
    sides = ((right - left, bottom - top) for left, top, right, bottom in (t.rect for t in texts))
    page = max((each for each in sides if min(each) >= 240 and max(each) >= 320), default=size)
    return page, model if page == size else None


def read_project(path: str | Path) -> ScreenProject:
    """Return the result of `read_micro` or `read_ea9` for the project at *path*. The contents of the file decide.

    Raises:
        ValueError: The file is not a project that pycmore can read.
    """
    path = Path(path)
    return read_micro(path) if _is_micro(path) else read_ea9(path)


def read_target(path: Path) -> ProjectDevices:
    """Return the devices, the tags, the messages and the screens of the project at *path*, for ``workspace=``.

    A project of the EA9 editor has no messages in the result. If pycmore cannot read the screens, the result has a
    note about it, because the writers need only the rest.

    Raises:
        ValueError: The file is not a project that pycmore can read.
        JetError: This is not Windows, or the Jet database of the tags cannot be read.
    """
    micro = _is_micro(path)
    with named_errors(path):
        data = path.read_bytes()
        container = parse_container(data, PROGRAMS[micro].form)
        devices, rows, texts, _ = read_tables(container.sections[_DATABASE], PROGRAMS[micro])
    project, _ = read_devices_of(path, devices, micro=micro)
    tags, names, _ = read_tags(rows, project)
    messages, losses = read_messages(texts.dicts()) if micro else ({}, [])
    # `read_messages` gives these another font, so nobody knows whether they show whole.
    unknown = {number for number, column, *_ in losses if column == "TextSize"}
    screens, notes = (), ()
    try:
        record = parse_project(data, PROGRAMS[micro].form)
        # Only the protections of the screens count, so any panel of the program does.
        panel = PANEL_EA3_4IN if micro else PANEL_7IN
        screens, _ = read_pages(record, tags, {"tags": names, "pictures": {}}, panel)
    except (ValueError, struct.error) as error:
        text = (
            f"pycmore cannot read the screens of {path.name}, so it does not know whether they have a password. "
            f"{error}"
        )
        advice = ("Open the project in its editor and check the screens that yours replace.",)
        notes = (Flaw(f"{text} {advice[0]}", kind="access", short=text, advice=advice),)
    return replace(
        project,
        tags={name: (t, t._origin.cells) for name, t in tags.items() if t._origin},
        messages={n: each for n, each in messages.items() if str(n) not in unknown},
        screens=screens,
        notes=notes,
        exponents=None if micro else shows_exponents(container.sections),
    )


def _is_micro(path: Path) -> bool:
    """Return whether the project at *path* is for a C-more Micro, by its contents.

    Raises:
        ValueError: The file is not a project that pycmore can read.
    """
    # The header starts with the offset of the first section, and the version is a word of that section. The header
    # has an entry for each screen, so it has no fixed length.
    with path.open("rb") as file:
        file.seek(int.from_bytes(file.read(4), "little"))
        first = file.read(12)
    if path.suffix.lower() == ".cmpv":
        raise ValueError(
            f"pycmore cannot read {path}: C-more 9.03 encrypts the screens of a .cmpv file. If you still have the "
            ".eap9 file or the .mgp file that the project came from, pass that one."
        )
    version = int.from_bytes(first[10:12], "little")
    if not first.startswith(b"EA-PRJ  "):
        raise ValueError(
            f"pycmore cannot read {path}: It is not a project of the EA9 editor or of C-more Micro. Pass an "
            f"{EA9.suffix} file or an {MICRO.suffix} file."
        )
    if version in MICRO.slots or version in EA9.slots:
        return version in MICRO.slots
    raise ValueError(
        f"pycmore cannot read {path}: Its version is {version_text(version)}. pycmore reads the versions "
        f"{EA9.versions()} of {EA9.suffix} files and {MICRO.versions()} of {MICRO.suffix} files. Open a copy of "
        "the project in the newest version of its editor and save it."
    )


def _panel(first: bytes) -> tuple[int, int]:
    """Return the width and the height of the panel in the *first* section."""
    width, height = struct.unpack_from("<II", first, protocol_list(first, EA9)[1] + 14)
    if not (1 <= width <= 0x7FFF and 1 <= height <= 0x7FFF):
        raise ValueError(f"its panel has {width} x {height} pixels.")
    return width, height


def _section_losses(sections: Sequence[bytes | None]) -> Iterator[Loss]:
    """Yield a loss for each of *sections* that nothing here reads and that is not that of a blank project."""
    base, first = _base().sections, sections[0]
    assert first is not None  # parse_project checked it.
    for number, own in enumerate(sections):
        blank = base[number] if number < len(base) else None
        if number == PANEL_MANAGER and blank and first[_PANEL_TYPE] == _RHMI:
            # A new project for this panel has another number here.
            blank = blank[:68] + bytes([blank[68] | 0x01]) + blank[69:]
        if number in (_DATABASE, _PICTURES, SHEETS):
            continue
        if number == PANEL_MANAGER and len(own or b"") <= _BOXES:
            yield Loss(None, "Section", "EA-ATR", _CUT)
            continue
        body = _undecoded(number, own)
        if not body.strip(b"\0") or body == _undecoded(number, blank):
            continue
        if crc32(body) == _LATER.get(number):
            continue
        name = (own or b"")[:8].decode("latin-1").strip()
        name = _SECTIONS.get(number, name if name.startswith("EA-") else f"Section {number}")
        yield Loss(None, "Section", name, _UNREAD)


def _undecoded(number: int, section: bytes | None) -> bytes:
    """Return the bytes of section *number* that say something about the project and that pycmore does not decode.

    They are not the version, the dates, the backup folder, the drivers of the PLCs, the size of the panel and
    the settings of the Panel Manager that pycmore knows.
    """
    section = section or b""
    if number == PANEL_MANAGER and section:
        section = without_settings(with_exponents(section, True), micro=False)
    if number:
        return section[60:] if section.startswith(b"EA-") else section
    _, at = protocol_list(section, EA9)
    # Byte 60 is another number for each size of the panel, and the word at byte 65 is the driver of a PLC.
    return section[67:70] + section[at + 8 : at + 14] + section[at + 24 : at + 84]


# The CRC-32 of `_undecoded` for the sections of a blank project that the editor 6.80 saved, if it differs from
# the project of the editor 6.52. The first one adds the name "Web Server", and the second one "SM.txt".
_LATER = {2: 0x56FC18ED, 15: 0xE25E329D}


def _count_losses(counts: Mapping[str, int]) -> Iterator[Loss]:
    """Yield a loss for the events and for each other table that has rows."""
    if events := counts.get("Alarm", 0):
        what = f"{events} event{'' if events == 1 else 's'} of the Event Manager."
        yield Loss(None, "Events", None, f"{what} write_ea9 writes none. {_PULL} them.")
    # The other tables with this name have the triggers and the actions of the events.
    yield from table_losses({n: count for n, count in counts.items() if not n.startswith("Alarm")})


def _read_messages(
    rows: Iterable[Mapping[str, Any]],
) -> tuple[dict[int, Message], list[Loss]]:
    """Return the messages in *rows* by number, and the losses."""
    messages: dict[int, Message] = {}
    losses = []
    for row in rows:
        try:
            message = Message(
                row["MsgID"],
                tuple(row[column] or "" for column in _STRINGS),
                text_color=_color(row["TextForeColor"]),
                text_blink=bool(row["TextForeBlink"]),
                back_color=_color(row["TextBackColor"]),
                back_blink=bool(row["TextBackBlink"]),
                text_size=row["TextSize"],
                log=bool(row["Log"]),
                sound=bool(row["Sound"]),
                sound_file=row["SoundFile"] or "",
                sound_repeat=row["SoundRepeat"],
            )
        except (TypeError, ValueError) as error:
            reason = f"It is not in messages. {error}"
            losses.append(
                Loss(None, "Message", str(row["MsgID"]), reason, "String1", row["String1"])
            )
        else:
            messages[message.number] = message
    if count := len(messages):
        what = f"{count} message{'' if count == 1 else 's'} of the Message Database."
        reason = f"{what} write_ea9 writes none. {_PULL} them."
        losses.append(Loss(None, "Messages", None, reason))
    return messages, losses


def _color(number: object) -> Color:
    """Return the color of the palette with *number*."""
    if type(number) is not int or not 0 <= number < len(PALETTE):
        raise ValueError(f"It has the color {number}, and the palette has 0 to {len(PALETTE) - 1}.")
    return Color(*bytes.fromhex(PALETTE[number].removeprefix("#")[:6]))
