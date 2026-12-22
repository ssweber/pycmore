"""Write an `.mgp` project for C-more Micro from screens and tags.

`write_micro` copies a blank project that EA1-PGM 4.51 made, and replaces its screens. The screens are
those that `pycmore.ea9.project.write_ea9` takes. `_micro.py` has the differences between the two
programs.
"""

from __future__ import annotations

import gzip
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Literal

from .._common import unique_records
from ..live._jet import JetError
from ..live._project import CLICK_PROTOCOL
from ..tags import Tag, TagDataType, _unique_tags
from ._click import DEFAULT_CLICK, PLC_DEVICE
from ._container import MICRO, Container, format_container, parse_container
from ._fonts import MICRO_FONTS
from ._layout import PANEL_EA3_4IN
from ._micro import (
    BEHIND,
    MAX_DYNAMIC,
    MAX_STATIC,
    MAX_STRING,
    MAX_TAG_NAME,
    MAX_USED_TAGS,
    TYPES,
    micro_record,
    only_fill_hides,
    overlaps,
    refusals,
    title_problem,
)
from ._object import ProjectContents, StyledObject, get_field, with_fields
from ._records import ScreenRecord
from ._values import shown
from .objects import RawObject, Screen
from .project import (
    _build,
    _count_uses,
    _fitted,
    _font_problems,
    _replace_file,
    _screen_problems,
    _tag_names,
    _tag_problems,
)

__all__ = ["write_micro"]

Click = Literal["serial", "ethernet"]

# The protocol of the CLICK, and the blank project with it. devtools/micro_base.py makes the files.
_CLICKS: dict[str, tuple[int, str]] = {
    "serial": (107, "base_ea3_t4cl.mgp.gz"),
    "ethernet": (CLICK_PROTOCOL, "base_ea3_t4cl_ethernet.mgp.gz"),
}
_PROTOCOLS = {protocol for protocol, _ in _CLICKS.values()}


def write_micro(
    path: str | Path,
    screens: Iterable[Screen],
    tags: Mapping[str, Tag] | Iterable[Tag],
    *,
    click: Click,
) -> None:
    """Write the `.mgp` project with *screens* and *tags* to *path*, for an EA3-T4CL in landscape.

    Build the screens with ``panel(PANEL_EA3_4IN)`` of `pycmore.ea9.build`. The project has one PLC, a
    CLICK with the device name `DEV001`. *click* says how it is connected: ``"serial"`` or
    ``"ethernet"``. A tag is an internal tag or a tag of that CLICK. The `protocol_id` of such a tag can
    be 107 (serial) or 113 (Ethernet). The project gets the tag with the protocol of *click*.

    This function refuses what `write_ea9` refuses. It also refuses these:

    - An object type, a setting, a value or a font that C-more Micro does not have.
    - A press delay or a release delay. EA1-PGM does not show them, so nobody knows what a
      panel does with them.
    - An object outside 480 x 272 pixels.
    - Two objects that overlap, because EA1-PGM warns that they may not work on the panel. Only a shape
      without a fill or a condition may lie behind other objects. The frame of a `group` is such a
      shape.
    - A screen without a title, or with a title of more than 32 characters.
    - A tag name of more than 40 characters, and a string tag for more than 40 characters.
    - More than 2046 tags that a screen uses.
    - A screen with more than 255 texts and shapes, or more than 64 other objects.

    It does not check these limits of C-more Micro:

    - The tags have 32 KB of memory. The help of EA1-PGM counts 18 bytes for an internal Discrete tag, so
      about 1820 of them fill it.
    - The help says that the letters of a tag name must be capitals. This function writes the name as it
      is, and EA1-PGM 4.51 keeps small letters.

    The project has the IP address of a blank project. Set the address of your CLICK in the Panel Manager of
    EA1-PGM.

    pycmore calculates three settings that EA9 does not have or does not need. They are the order of the
    objects that an operator can press, the data type of a number, and the page color of a screen from
    `pycmore.ea9.build`.

    As in `write_ea9`, a condition of `when` on a Discrete tag becomes equal to 1 or equal to 0.

    If this function raises, it writes no file, and a file that is already at *path* stays as it was.

    Raises:
        TypeError: An item of *screens* is not a `Screen`, or an item of *tags* is not a `Tag`.
        ValueError: *click* is not valid, or the project is not valid. Each line of the message names
            one problem, with its screen and object or its tag.
        JetError: This is not Windows and there are tags, or the Jet database refused the tags, or it
            does not hold them as they were passed.
        OSError: The file cannot be written.
    """
    path = Path(path)
    if path.suffix.lower() != ".mgp":
        raise ValueError(f"{path.name!r} does not end in .mgp. EA1-PGM opens no other name.")
    if not isinstance(click, str) or click not in _CLICKS:
        raise ValueError(f"click is {shown(click)}. Pass 'serial' or 'ethernet'.")
    base = _base(click)
    pages = unique_records(screens, Screen, lambda screen: screen.number, "number")
    records = {
        name: _with_protocol(tag, CLICK_PROTOCOL) for name, tag in _unique_tags(tags).items()
    }
    if records and sys.platform != "win32":
        raise JetError(
            "write_micro can write tags only on Windows, because an .mgp file holds them in a Jet "
            "database.",
            nothing_written=True,
        )
    system = _system_tags(click) if records else {}
    whole = tuple(pages.values())
    _check(whole, records, system)
    contents = ProjectContents(records, set(pages))
    fitted = tuple(_fitted(screen, contents) for screen in whole)
    if fitted != whole:
        _check(fitted, records, system, fitted=True)
    protocol, _ = _CLICKS[click]
    written = {name: _with_protocol(tag, protocol) for name, tag in records.items()}
    project = _build(
        base,
        fitted,
        written,
        # The base already has the CLICK with this protocol. DEFAULT_CLICK leaves it as EA1-PGM made it.
        click=DEFAULT_CLICK,
        form=MICRO,
        convert=lambda screen, record: _converted(screen, record, records),
    )
    _replace_file(path, format_container(project, MICRO))


def _base(click: str) -> Container:
    file = Path(__file__).with_name(_CLICKS[click][1])
    return parse_container(gzip.decompress(file.read_bytes()), MICRO)


@lru_cache(maxsize=2)
def _system_tags(click: str) -> dict[str, str]:
    """Return the names of the tags that the base for *click* has, keyed by the name without case."""
    return _tag_names(_base(click))


def _with_protocol(tag: Tag, protocol: int) -> Tag:
    """Return *tag* with *protocol* if it is a tag of the CLICK, on either connection."""
    if tag.device_name == PLC_DEVICE and tag.protocol_id in _PROTOCOLS:
        return replace(tag, protocol_id=protocol)
    return tag


def _check(
    screens: tuple[Screen, ...],
    tags: Mapping[str, Tag],
    system: Mapping[str, str],
    *,
    fitted: bool = False,
) -> None:
    """Raise `ValueError` with every problem of the project.

    *fitted* says that the objects of *screens* come from `StyledObject.fitted`.
    """
    kept = [_without_refusals(screen, fitted) for screen in screens]
    uses = _count_uses(kept)
    problems = [
        *_tag_problems(tags, uses, system, DEFAULT_CLICK),
        *_limit_problems(tags, uses),
        *_screen_problems(
            kept,
            tags,
            (PANEL_EA3_4IN.width, PANEL_EA3_4IN.height),
        ),
        *_font_problems(kept, MICRO_FONTS),
        *_micro_problems(screens, fitted),
    ]
    if problems:
        raise ValueError("\n".join(problems))


def _without_refusals(screen: Screen, fitted: bool) -> Screen:
    """Return *screen* without the objects and the settings that `_micro_problems` refuses.

    The rules of `write_ea9` for them can give advice that is wrong for C-more Micro, such as to set a
    password after the import.
    """
    objects = []
    for obj in screen.objects:
        if isinstance(obj, StyledObject):
            found = list(refusals(obj, fitted=fitted))
            if any(r.path is None for r in found):  # C-more Micro does not have the type.
                continue
            blank = type(obj)(obj.name, obj.rect)
            paths = {
                r.path: get_field(blank, r.path) for r in found if r.path not in (None, "extra")
            }
            refused = [r.value for r in found if r.path == "extra"]
            obj = replace(
                with_fields(obj, paths), extra=tuple(p for p in obj.extra if p not in refused)
            )
        objects.append(obj)
    return replace(screen, objects=tuple(objects))


def _limit_problems(tags: Mapping[str, Tag], uses: Mapping[str, int]) -> Iterator[str]:
    """Yield a problem for each limit of the tags in C-more Micro."""
    for name, tag in tags.items():
        if len(name) > MAX_TAG_NAME:
            yield (
                f"Tag {name!r}: its name has {len(name)} characters. The most in C-more Micro is "
                f"{MAX_TAG_NAME}."
            )
        if tag.data_type == TagDataType.ASCII_STRING and tag.data_count > MAX_STRING:
            yield (
                f"Tag {name!r}: data_count is {tag.data_count}. A string has at most {MAX_STRING} "
                "characters in C-more Micro."
            )
    if len(uses) > MAX_USED_TAGS:
        yield (
            f"The screens use {len(uses)} tags. The most in a project for C-more Micro is "
            f"{MAX_USED_TAGS}."
        )


def _micro_problems(screens: Iterable[Screen], fitted: bool) -> Iterator[str]:
    """Yield a problem for each thing of *screens* that C-more Micro does not have."""
    for screen in screens:
        where = f"Screen {screen.number} {screen.title!r}"
        if reason := title_problem(screen.title):
            yield f"{where}: {reason}"
        counts: Counter[bool] = Counter()
        for obj in screen.objects:
            if isinstance(obj, RawObject):  # `_screen_problems` refuses it.
                continue
            name = type(obj).__name__
            for refusal in refusals(obj, fitted=fitted):
                yield f"{where}, {name} {obj.name!r}: {refusal}"
            if name in TYPES:
                counts[TYPES[name].static] += 1
        for static, most, what in (
            (True, MAX_STATIC, "texts and shapes"),
            (False, MAX_DYNAMIC, "objects that are not texts or shapes"),
        ):
            if counts[static] > most:
                yield f"{where}: it has {counts[static]} {what}. The most in C-more Micro is {most}."
        yield from _overlap_problems(where, screen)


def _overlap_problems(where: str, screen: Screen) -> Iterator[str]:
    """Yield a problem for each object of *screen* that lies behind others and may not.

    An object of a type that C-more Micro does not have does not count, because the caller has to remove
    it.
    """
    objects = [
        obj
        for obj in screen.objects
        if isinstance(obj, StyledObject) and type(obj).__name__ in TYPES
    ]
    for lower, above in overlaps(objects):
        names = [f"{type(obj).__name__} {obj.name!r}" for obj in above[:3]]
        if len(above) > 3:
            names.append(f"{len(above) - 3} more")
        listed = f"{', '.join(names[:-1])} and {names[-1]}" if len(names) > 1 else names[0]
        advice = "Move one of them."
        if only_fill_hides(lower):
            advice = "Move one of them, or set its fill to False."
        if (lower.rect.width, lower.rect.height) == (PANEL_EA3_4IN.width, PANEL_EA3_4IN.height):
            advice = "To color the page, build the screen with panel(PANEL_EA3_4IN)."
        yield (
            f"{where}, {type(lower).__name__} {lower.name!r}: it lies behind {listed}. {BEHIND} "
            f"{advice}"
        )


def _converted(screen: Screen, record: ScreenRecord, tags: Mapping[str, Tag]) -> ScreenRecord:
    """Return the record for C-more Micro of *screen*, whose record for EA9 is *record*."""
    objects, order = [], 0
    for obj, item in zip(screen.objects, record.objects, strict=True):
        assert isinstance(obj, StyledObject)  # `_check` refused every RawObject.
        order += obj.PRESSABLE
        objects.append(micro_record(obj, item, tags, order))
    return replace(record, objects=tuple(objects))
