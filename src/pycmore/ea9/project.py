"""Write an `.eap9` project from screens and tags.

`write_ea9` copies a blank project, `base_t7cl.eap9.gz`, and replaces its screens. It adds the
fonts to the first section and the tags to the Jet database. The base is a project for a 7 inch
panel and one CLICK. `devtools/ea9_base.py` makes it.

Bytes that pycmore does not decode stay as they are in the base. Each screen gets the undecoded
bytes of the base's blank screen, unless it has its own `head` and `settings`.
"""

from __future__ import annotations

import errno
import gzip
import operator
import os
import struct
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any

from .._common import unique_records
from ..live._jet import JetDatabase, JetError
from ..live._project import (
    _QUERIES,
    CLICK_PROTOCOLS,
    MAX_SMALL_INT,
    devices_from_table,
    insert_tag,
    read_tag_rows,
    tag_problems,
)
from ..tags import Tag, TagDataType, _unique_tags
from ._click import DEFAULT_CLICK, Click, workspace_click
from ._container import EA9, Container, Format, format_container, parse_container
from ._convert import screen_fonts, screen_pictures, screen_to_record
from ._fonts import EA9_FONTS, PanelFonts, _read_list, add_fonts
from ._images import Picture, add_pictures
from ._object import ProjectContents, StyledObject
from ._records import Kind, ScreenRecord, _cut, format_screen, parse_screen
from ._schema import (
    LAST_SCREEN,
    LIBRARY_SOUND,
    NO_PASSWORD_GROUP,
    UNKNOWN,
    WHOLE_NUMBERS,
    Condition,
    FontRef,
    Prop,
    SoundType,
)
from ._values import character_problem, shown
from .objects import RawObject, Screen, ScreenObject

PANEL_WIDTH, PANEL_HEIGHT = 800, 480

_BASE = Path(__file__).with_name("base_t7cl.eap9.gz")
_PICTURES = 3  # The section that holds the pictures.
_DATABASE = 6  # The section that holds the Jet database.
_DATABASE_HEAD = 48  # The bytes before the database in that section. They are six dates.
_FIRST_SYSTEM_TAG = 30001  # User tags count from 1, and the system tags follow at 30001.
# `extra` can have only settings that have no field in the dataclass of the object.
# A setting whose value is a 16-bit number has an ID of the kind `Kind.WORD`, such as 0x3065.
# The numbers of tags, fonts, keypads and screens are such settings. So `write_ea9` refuses each
# of them in `extra`, also one that pycmore does not know, except these.
_PLAIN_NUMBERS = frozenset(
    {
        # Colors. Each is one of the 128 colors of the editor's palette, in every project.
        0x30D9,  # TEXTFORECOLOR
        0x30DA,  # TEXTBACKCOLOR
        0x30DB,  # ONTEXTFORECOLOR
        0x30DC,  # ONTEXTBACKCOLOR
        0x30DD,  # OFFTEXTFORECOLOR
        0x30DE,  # OFFTEXTBACKCOLOR
        0x30EE,  # LABELFORECOLOR
        0x30EF,  # LABELBACKCOLOR
        # Fill effects. Each is a number of the list "fill effects" of the editor.
        0x325B,  # LABELBACKEFFECT
        0x328D,  # TEXTBACKEFFECT
        0x3292,  # ONTEXTBACKEFFECT
        0x3297,  # OFFTEXTBACKEFFECT
    }
)
# TABINDEX, UPDATEINTERVAL and UPDATETIME are not in the list. Their names suggest plain numbers,
# but devtools/ea9_settings.json does not show what they hold.
# Settings that are not 16-bit numbers and can still name a thing of another project.
_EXPRESSION = "An expression can name the tags of another project."
_OTHER_PROJECT_IDS = {
    0x6747: _EXPRESSION,  # EXPRSTRING
    0x1748: _EXPRESSION,  # CALCSTR, which turns the expression on
    0x63BE: "It can name a sound of another project.",  # SOUNDNAME
    0x241D: "It can name a password group of another project.",  # PASSWORDGROUP
    0xE194: "It can name a picture of another project.",  # BMPNAMEARRAY
    0x6192: "It can name a picture of another project.",  # ONBMPNAME
    0x6193: "It can name a picture of another project.",  # OFFBMPNAME
}
_PASSWORDS = (0x141B, 0x141C)  # PASSWORD and PASSWORDMASTER
_SOUND = 0x23BD  # SOUNDLIBRARY. Some types have a field for it.


def write_ea9(
    path: str | Path,
    screens: Iterable[Screen],
    tags: Mapping[str, Tag] | Iterable[Tag],
    *,
    workspace: str | Path | None = None,
    click: Click | None = None,
) -> None:
    """Write the `.eap9` project with *screens* and *tags* to *path*.

    The panel is 800 x 480 pixels. The file has every tag of *tags*, also those that no screen
    uses. A tag is an internal tag or a tag of the CLICK of the file, the only PLC that it has.
    This function refuses a tag that `pycmore push` refuses, except that it accepts the tags of a
    CLICK on the serial port.

    Pass *workspace* if you import the screens into a project of yours. It is the folder that
    `pycmore pull` wrote for that project. The file then has the CLICK that is the `device_name` of
    the tags, with its number in the project. So the import adds no device, and can find the tags of
    the project. If the devices of the project change, pull again and write the file again.

    Without *workspace*, the file has the CLICK `DEV001` with the number 2, on Ethernet. *click*
    sets another one without a workspace. The settings of the connection, such as the IP address,
    are never those of your project. The IP address is empty.

    The `head` and `settings` of a `Screen` that was read from a file are bytes that pycmore does
    not decode. They are copied as they are, and they may refer to things of that file's
    project.

    `extra` is for the settings that have no field in the dataclass of the object. This
    function refuses the property of a field in `extra`, also with a value that the field
    cannot hold. It also refuses a property that has the key of a field and another ID.

    A number of a tag, a font, a keypad or a screen is right only in its own project. So this
    function refuses every `RawObject`. It also refuses these settings in the `extra` of an
    object:

    - A setting whose value is a 16-bit number, with an ID such as 0x3065, unless it is a color
      or a fill effect. This includes an ID that pycmore does not know.
    - EXPRSTRING (0x6747) and CALCSTR (0x1748). An expression can name tags.
    - SOUNDNAME (0x63BE) and PASSWORDGROUP (0x241D). They can name a sound and a password group
      of another project.
    - PASSWORD (0x141B) and PASSWORDMASTER (0x141C), unless they are False.
    - SOUNDLIBRARY (0x23BD) with the value 1, a sound from the library.
    - A setting of `REFUSED_EXTRA` of the type, such as GOTOSCREEN of a `ChangeScreen`.

    A text cannot have half of a surrogate pair, or an ASCII control character other than a tab
    and a line break. This rule also covers `extra`.

    Both editors accept a file in which two objects of a screen have the same name. This function
    refuses it. Case does not count.

    It also refuses a tag of a data type that a field does not accept. `SETTINGS` of each object
    type has a `TagRef` for each such field, with the data types. Both editors accept a push button,
    a lamp or a numeric entry whose own tag has another type. The property list of the editor does
    not offer such a tag for the other fields, and nobody has tested whether the editors accept
    the file. If a builder function got ``visible="N"``, the tag N must be Discrete. For a number,
    pass a condition of `when`. A comparison of `visibility` or `focus` that is always or never true
    for the type of its tag is refused too, and so is a fraction for a tag that holds whole numbers.

    For a Discrete tag, C-more 9.03 shows only ON or OFF, and not the comparison. So this function
    writes ``when("Fault", "!=", 1)`` as equal to 0. It refuses another comparison than equal that
    does not come from `when`.

    It refuses `password` for every object type. pycmore cannot set the password group yet, and nobody
    knows whether a panel asks for a password without a group. Set the password in C-more after the
    import.

    An object type can have more rules. The docstring of its class in `pycmore.ea9.kinds` lists
    them.

    If this function raises, it writes no file, and a file that is already at *path* stays as
    it was.

    Raises:
        TypeError: An item of *screens* is not a `Screen`, or an item of *tags* is not a `Tag`, or
            *click* is not a `Click`.
        ValueError: The project is not valid. Each line of the message names one problem, with
            its screen and object or its tag. Or the caller passed both *workspace* and *click*,
            or the project of *workspace* has no CLICK that matches the tags.
        JetError: This is not Windows and there are tags or another CLICK than `DEV001`, or the Jet
            database refused them, or it does not hold them as they were passed.
        OSError: The file cannot be written.
    """
    path = Path(path)
    if path.suffix.lower() != ".eap9":
        raise ValueError(f"{path.name!r} does not end in .eap9. C-more opens no other name.")
    if workspace is not None and click is not None:
        raise ValueError("Pass workspace or click, not both. The workspace has the CLICK.")
    if click is not None and not isinstance(click, Click):
        raise TypeError(f"click is {type(click).__name__}. Pass a Click, or pass workspace.")
    pages = unique_records(screens, Screen, lambda screen: screen.number, "number")
    records = _unique_tags(tags)
    if workspace is not None:
        click = workspace_click(workspace, records.values())
    click = click or DEFAULT_CLICK
    if problems := click.problems():
        raise ValueError("\n".join(problems))
    system = _system_tags() if records and sys.platform == "win32" else {}
    whole = tuple(pages.values())
    _check(whole, records, system, click)
    contents = ProjectContents(records, set(pages))
    fitted = tuple(_fitted(screen, contents) for screen in whole)
    if fitted != whole:
        _check(fitted, records, system, click)
    _replace_file(path, format_container(_build(_base(), fitted, records, click=click)))


def _check(
    screens: tuple[Screen, ...], tags: Mapping[str, Tag], system: Mapping[str, str], click: Click
) -> None:
    """Raise `ValueError` with every problem of the project."""
    problems = [
        *_tag_problems(tags, _count_uses(screens), system, click),
        *_click_problems(tags, click),
        *_screen_problems(screens, tags),
        *_font_problems(screens, EA9_FONTS),
    ]
    if problems:
        raise ValueError("\n".join(problems))


def _base() -> Container:
    return parse_container(gzip.decompress(_BASE.read_bytes()))


@lru_cache(maxsize=1)
def _system_tags() -> dict[str, str]:
    """Return the names of the tags that the base has, keyed by the name without case."""
    return _tag_names(_base())


def _tag_names(project: Container) -> dict[str, str]:
    """Return the names of the tags of *project*, keyed by the name without case."""
    section = project.sections[_DATABASE]
    assert section is not None
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "tags.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        rows = JetDatabase(mdb).query("SELECT TagName FROM Tag").rows
    return {row[0].casefold(): row[0] for row in rows}


def _count_uses(screens: Iterable[Screen]) -> Counter[str]:
    """Return how many fields name each tag."""
    return Counter(name for s in screens for obj in s.objects for _, name in _references(obj))


def _references(obj: ScreenObject) -> Iterator[tuple[str, str]]:
    """Yield the path of each field of *obj* that names a tag, and the name."""
    if isinstance(obj, RawObject):
        return
    for path, name, _ in obj.used_tags():
        yield path, name


def _tag_problems(
    tags: Mapping[str, Tag], uses: Mapping[str, int], system: Mapping[str, str], click: Click
) -> Iterator[str]:
    """Yield a problem for each tag that the project cannot have.

    *system* has the names of the system tags, keyed by the name without case.
    """
    folded: dict[str, str] = {}
    devices = click.devices()
    for name, tag in tags.items():
        owner = f"Tag {name!r}"
        problems = tag_problems(tag, devices, CLICK_PROTOCOLS)
        yield from problems
        # A tag name can have a control character that is in cp1252, such as a zero.
        if not problems and (problem := character_problem(name)):
            yield f"{owner}: its name is not valid. {problem}"
        if taken := system.get(name.casefold()):
            yield f"{owner}: {taken!r} is a system tag. Rename the tag."
        if uses.get(name, 0) > MAX_SMALL_INT:
            yield f"{owner}: {uses[name]} fields name it. The most is {MAX_SMALL_INT}."
        other = folded.setdefault(name.casefold(), name)
        if other != name:
            yield f"{owner}: its name differs from the tag {other!r} only in case. Rename one."
    if len(tags) >= _FIRST_SYSTEM_TAG:
        yield f"There are {len(tags)} tags. A project holds at most {_FIRST_SYSTEM_TAG - 1}."


def _click_problems(tags: Mapping[str, Tag], click: Click) -> Iterator[str]:
    """Yield how to write the tags of another PLC than *click*, if there are any."""
    known = {(device.name, device.protocol) for device in click.devices().values()}
    if any((t.device_name, t.protocol_id) not in known for t in tags.values() if not t.is_internal):
        yield (
            f"The CLICK of the file is {click.name!r} with the protocol {click.protocol}. If the "
            "tags are those of a project, pass the folder that pycmore pull wrote for it as "
            "workspace."
        )


def _type_problems(obj: StyledObject, tags: Mapping[str, Tag]) -> Iterator[str]:
    """Yield a problem for each field of *obj* whose tag has a wrong data type."""
    for path, name, types in obj.used_tags():
        tag = tags.get(name)
        if tag is not None and tag.data_type not in types.types:
            yield f"{path} is {name!r}, a tag of the type {tag.data_type}. {types.choose}"


_COMPARE: dict[Condition, Callable[[float, float], bool]] = {
    Condition.EQUAL: operator.eq,
    Condition.NOT_EQUAL: operator.ne,
    Condition.LESS: operator.lt,
    Condition.GREATER: operator.gt,
    Condition.LESS_OR_EQUAL: operator.le,
    Condition.GREATER_OR_EQUAL: operator.ge,
}


def _comparisons(obj: StyledObject, tags: Mapping[str, Tag]) -> Iterator[tuple[str, Any, Tag]]:
    """Yield the name, the group and the tag of each comparison of *obj* that is on.

    A comparison is a group with `tag`, `condition` and `value`, such as `visibility`.
    """
    for name in obj.groups():
        group = getattr(obj, name)
        if not all(hasattr(group, item) for item in ("enabled", "tag", "condition", "value")):
            continue
        tag = tags.get(group.tag or "")
        if group.enabled and tag is not None:
            yield name, group, tag


def _bit_value(group: Any) -> int | None:
    """Return the one value of a bit, 0 or 1, for which the comparison of *group* is true, or None."""
    compare = _COMPARE[Condition.EQUAL if group.condition is None else group.condition]
    value = 1 if group.value is None else group.value
    found = [bit for bit in (0, 1) if compare(bit, value)]
    return found[0] if len(found) == 1 else None


def _comparison_problems(obj: StyledObject, tags: Mapping[str, Tag]) -> Iterator[str]:
    """Yield a problem for each comparison of *obj* that its tag does not allow.

    Such a comparison is the same for every value of the tag, or C-more ignores it.
    """
    for name, group, tag in _comparisons(obj, tags):
        if (
            tag.data_type == TagDataType.DISCRETE
            and group.condition not in (None, Condition.EQUAL)
            and not getattr(group, "from_when", False)
            and (bit := _bit_value(group)) is not None
        ):
            yield (
                f"{name}.condition is {Condition(group.condition).name}. The tag {group.tag!r} is "
                f"of the type {tag.data_type}, and C-more compares such a tag only with ON or OFF. "
                f"Set {name}.condition to Condition.EQUAL and {name}.value to {bit}."
            )
            continue
        value, known = group.value, shown(group.value)
        if value is None and tag.data_type == TagDataType.DISCRETE:
            value, known = 1, "None, and C-more then uses 1"
        if value is None or tag.data_type not in WHOLE_NUMBERS:
            continue
        what = f"{name}.value is {known}. The tag {group.tag!r} is of the type"
        if value != int(value):
            yield f"{what} {tag.data_type}, which holds whole numbers. Pass a whole number."
            continue
        low, high = WHOLE_NUMBERS[tag.data_type]
        sometimes, always = {
            Condition.EQUAL: (low <= value <= high, False),
            Condition.NOT_EQUAL: (True, not low <= value <= high),
            Condition.LESS: (value > low, value > high),
            Condition.GREATER: (value < high, value < low),
            Condition.LESS_OR_EQUAL: (value >= low, value >= high),
            Condition.GREATER_OR_EQUAL: (value <= high, value <= low),
        }[Condition.EQUAL if group.condition is None else group.condition]
        if always or not sometimes:
            yield (
                f"{what} {tag.data_type}, which holds {low} to {high}. So the comparison is "
                f"{'always' if always else 'never'} true. Change the value or the comparison."
            )


def _fitted(screen: Screen, contents: ProjectContents) -> Screen:
    """Return *screen* with each object as the project with *contents* needs it."""
    return replace(
        screen,
        objects=tuple(
            obj
            if isinstance(obj, RawObject)
            else _with_bit_values(obj.fitted(contents), contents.tags)
            for obj in screen.objects
        ),
    )


def _with_bit_values(obj: StyledObject, tags: Mapping[str, Tag]) -> StyledObject:
    """Return *obj* with each comparison of `when` with a Discrete tag as equal to 0 or 1."""
    changes = {}
    for name, group, tag in _comparisons(obj, tags):
        if (
            tag.data_type == TagDataType.DISCRETE
            and getattr(group, "from_when", False)
            and (bit := _bit_value(group)) is not None
        ):
            changes[name] = replace(group, condition=Condition.EQUAL, value=bit)
    return replace(obj, **changes)


def _field_problem(prop: Prop, value: object) -> str:
    """Return what to say about the property of a field in `extra`, with the value *value*."""
    # The number of a tag or a font is right only in its own project, so the field takes the
    # name of the tag, or the font.
    if prop.rule.refers or prop.rule.decode(value) is not UNKNOWN:
        return f"Set the field {prop.path} instead."
    if value is False:
        return f"The field {prop.path} is False without it."
    # The property holds a text in nine languages, and the field also takes one string.
    if isinstance(value, str) and prop.rule.check(value) is None:
        return f"Set the field {prop.path} instead."
    reason = character_problem(value) if isinstance(value, str) else None
    return f"The field {prop.path} cannot hold {_cut(shown(value))}. {reason or prop.rule.accepts}"


def _screen_problems(
    screens: Iterable[Screen],
    tags: Mapping[str, Tag],
    size: tuple[int, int] = (PANEL_WIDTH, PANEL_HEIGHT),
) -> Iterator[str]:
    """Yield a problem for each thing that *screens* cannot have on a panel of *size* pixels."""
    width, height = size
    screens = tuple(screens)
    if not screens:
        yield "There are no screens. Pass at least one."
    contents = ProjectContents(tags, {screen.number for screen in screens})
    for screen in screens:
        where = f"Screen {screen.number} {screen.title!r}"
        if not 1 <= screen.number <= LAST_SCREEN:
            yield f"{where}: number must be 1 to {LAST_SCREEN}."
        for field, value in (("title", screen.title), ("note", screen.note)):
            if problem := character_problem(value):
                yield f"{where}: {field} is not valid. {problem}"
        names: dict[str, str] = {}
        for obj in screen.objects:
            if isinstance(obj, RawObject):
                yield (
                    f"{where}: {obj.record.type_name} {obj.name!r} is a RawObject. Its tags, "
                    "fonts and pictures are numbers of another project."
                )
                continue
            owner = f"{where}, {type(obj).__name__} {obj.name!r}"
            if (folded := obj.name.casefold()) in names:
                yield (
                    f"{owner}: it has the same name as the {names[folded]} of that screen. "
                    "Case does not count. Rename one."
                )
            names.setdefault(folded, f"{type(obj).__name__} {obj.name!r}")
            rect = obj.rect
            if min(rect.x, rect.y) < 0 or rect.right > width or rect.bottom > height:
                yield (
                    f"{owner}: its rectangle goes from ({rect.x}, {rect.y}) to ({rect.right}, "
                    f"{rect.bottom}). It must lie inside the {width} x {height} panel."
                )
            for path, name in _references(obj):
                if name not in tags:
                    yield f"{owner}: {path} is {name!r}. There is no tag with that name in tags."
            for problem in (*_type_problems(obj, tags), *_comparison_problems(obj, tags)):
                yield f"{owner}: {problem}"
            for problem in (*obj.problems(contents), *obj.ignored_problems()):
                yield f"{owner}: {problem}"
            if problem := obj.password_problem():
                yield f"{owner}: password is True. {problem}"
            yield from _extra_problems(owner, obj)


def _font_problems(screens: Iterable[Screen], fonts: PanelFonts) -> Iterator[str]:
    """Yield a problem for each font of *screens* that the panel of *fonts* does not have.

    `Font` refuses the name of such a font, but a screen that pycmore read from a file can have it.
    """
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, RawObject):
                continue
            for path, rule, value in obj.items():
                if isinstance(rule, FontRef) and (problem := fonts.missing(value)):
                    owner = f"Screen {screen.number} {screen.title!r}, {type(obj).__name__}"
                    yield f"{owner} {obj.name!r}: {path} is not valid. {problem}"


def _extra_problems(owner: str, obj: StyledObject) -> Iterator[str]:
    """Yield a problem for each setting in `extra` that the project cannot have."""
    fields = {prop.id & 0xFFF: prop for prop in obj.SETTINGS}
    for item in obj.extra:
        if item in obj.FIXED:
            continue
        name = obj.setting_name(item.id)
        named = "" if name is None else f", {name}"
        what = f"{owner}: extra has the property {item.id:#06x}{named}."
        values = [v for _, v in item.value] if isinstance(item.value, tuple) else [item.value]
        characters = [
            problem
            for value in values
            if isinstance(value, str) and (problem := character_problem(value))
        ]
        if (prop := fields.get(item.key)) is not None:
            if item.id == prop.id:
                why = _field_problem(prop, item.value)
            else:
                why = f"It has the key of the field {prop.path}. Set that field instead."
        elif item.id == _SOUND and item.value == SoundType.SOUND_LIBRARY:
            why = LIBRARY_SOUND
        elif item.id in _PASSWORDS and item.value is not False:
            why = NO_PASSWORD_GROUP
        elif item.id in obj.REFUSED_EXTRA and item.value is not False:
            why = obj.REFUSED_EXTRA[item.id]
        elif item.id in _OTHER_PROJECT_IDS:
            why = _OTHER_PROJECT_IDS[item.id]
        elif item.kind == Kind.WORD and item.id not in _PLAIN_NUMBERS:
            why = (
                f"Its value {item.value!r} can be the number of a tag, font, keypad or screen "
                "of another project."
            )
        elif characters:
            why = characters[0]
        else:
            continue
        yield f"{what} {why} Remove it from extra."


def _build(
    base: Container,
    screens: tuple[Screen, ...],
    tags: Mapping[str, Tag],
    *,
    click: Click = DEFAULT_CLICK,
    form: Format = EA9,
    convert: Callable[[Screen, ScreenRecord], ScreenRecord] = lambda screen, record: record,
) -> Container:
    """Return *base* with *screens* and *click* instead of its own, and with their fonts, their
    pictures and *tags*.

    With `DEFAULT_CLICK`, the CLICK of *base* stays as it is. *base* has the format *form*. *convert*
    returns the record to write for a screen and its record for EA9.
    """
    template = parse_screen(base.screens[0], form)
    sections = list(base.sections)
    project, database = sections[0], sections[_DATABASE]
    assert project is not None and database is not None  # The base has both.
    project, fonts = add_fonts(
        project, (font for screen in screens for font in screen_fonts(screen))
    )
    sections[0] = _list_screens(project, [screen.number for screen in screens])
    pictures: dict[Picture, int] = {}
    if shown := [picture for screen in screens for picture in screen_pictures(screen)]:
        # `add_pictures` reads only the section of an `.eap9` file. `write_micro` refuses pictures.
        images = sections[_PICTURES]
        assert images is not None  # The base has it.
        sections[_PICTURES], pictures = add_pictures(images, shown)
    numbers = {name: number for number, name in enumerate(tags, 1)}
    records = tuple(
        format_screen(
            convert(
                screen,
                screen_to_record(
                    screen, tags=numbers, fonts=fonts, pictures=pictures, template=template
                ),
            ),
            form,
        )
        for screen in screens
    )
    sections[_DATABASE] = _add_tags(database, tags, _count_uses(screens), click)
    return Container(tuple(sections), records)


def _list_screens(section: bytes, numbers: list[int]) -> bytes:
    """Return the first section with *numbers* as its list of screens.

    The list follows the fonts. It is a 16-bit count and the number of each screen.
    """
    _, at = _read_list(section)
    count = struct.unpack_from("<H", section, at)[0]
    listed = struct.pack(f"<{len(numbers) + 1}H", len(numbers), *numbers)
    return section[:at] + listed + section[at + 2 + 2 * count :]


def _add_tags(
    section: bytes, tags: Mapping[str, Tag], uses: Mapping[str, int], click: Click
) -> bytes:
    """Return the database section with *click* as its CLICK and *tags* added.

    *uses* counts the uses of each tag."""
    set_click = click.statements()
    if not tags and not set_click:
        return section
    if sys.platform != "win32":
        raise JetError(
            "write_ea9 can write tags, or another CLICK than DEV001, only on Windows, because an "
            ".eap9 file holds them in a Jet database.",
            nothing_written=True,
        )
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "tags.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        database = JetDatabase(mdb)
        devices = click.devices()
        database.write(
            [
                *set_click,
                *(
                    insert_tag(n, devices[tag.device_name].device_id, tag, uses[name]).statement()
                    for n, (name, tag) in enumerate(tags.items(), 1)
                ),
            ]
        )
        if set_click:
            written = devices_from_table(database.query(_QUERIES["Device"]))
            if list(written.values()) != list(devices.values()):
                raise JetError(
                    f"The database holds the devices {list(written.values())!r} after the write, "
                    f"not {list(devices.values())!r}."
                )
        stored = read_tag_rows(database)
        changed = []
        for number, (name, tag) in enumerate(tags.items(), 1):
            got = stored.get(number)
            if got != (tag, uses[name]):
                changed.append(
                    f"Tag {name!r}: the database holds {got!r} after the write, not "
                    f"{(tag, uses[name])!r}."
                )
        if changed:
            raise JetError("\n".join(changed))
        return section[:_DATABASE_HEAD] + mdb.read_bytes()


def _partial_path(path: Path) -> Path:
    """Return the path that `_replace_file` writes to before it gives the file the name *path*."""
    return path.with_name(f"{path.name}.{os.getpid()}.tmp")


def _replace_file(path: Path, data: bytes, *, overwrite: bool = True) -> None:
    """Write *data* to a new file next to *path*, and then give it the name *path*.

    Raise FileExistsError if there is a file at *path* and *overwrite* is False.
    """
    partial = _partial_path(path)
    try:
        partial.write_bytes(data)
        if overwrite:
            os.replace(partial, path)
        elif path.exists():
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(path))
        else:
            # On Windows, this raises FileExistsError if the file has appeared since the check.
            os.rename(partial, path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
