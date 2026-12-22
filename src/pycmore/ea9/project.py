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
import os
import struct
import sys
import tempfile
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from .._common import unique_records
from ..live._jet import JetDatabase, JetError
from ..live._project import (
    CLICK_PROTOCOL,
    MAX_SMALL_INT,
    Device,
    insert_tag,
    read_tag_rows,
    tag_problems,
)
from ..tags import INTERNAL_DEVICE, Tag, TagDataType, _unique_tags
from ._container import Container, format_container, parse_container
from ._convert import screen_fonts, screen_to_record
from ._fonts import _read_list, add_fonts
from ._records import Kind, _cut, format_screen, parse_screen
from ._schema import (
    LAST_SCREEN,
    SCHEMA,
    SETTING_NAMES,
    UNKNOWN,
    FontRef,
    Prop,
    SoundType,
    TagRef,
)
from ._values import character_problem, shown
from .objects import (
    ChangeScreen,
    IndicatorLight,
    NumericDisplay,
    NumericEntry,
    PushButton,
    RawObject,
    Screen,
    ScreenObject,
    _get,
    _is_set,
    _ScreenObject,
)

PANEL_WIDTH, PANEL_HEIGHT = 800, 480
PLC_DEVICE = "DEV001"
"""The name of the CLICK in the base project."""

_BASE = Path(__file__).with_name("base_t7cl.eap9.gz")
_DATABASE = 6  # The section that holds the Jet database.
_DATABASE_HEAD = 48  # The bytes before the database in that section. They are six dates.
# The rows of the base's Device table.
_DEVICES = {
    INTERNAL_DEVICE: Device(1, INTERNAL_DEVICE, 0),
    PLC_DEVICE: Device(2, PLC_DEVICE, CLICK_PROTOCOL),
}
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
# GOTOSCREEN and SCREENNAME of a `ChangeScreen` can send the button to another screen than
# `screen`.
_OTHER_TARGET_IDS = frozenset({0x26A4, 0x66A6})
# Settings that are not 16-bit numbers and can still name a thing of another project.
_EXPRESSION = "An expression can name the tags of another project."
_OTHER_PROJECT_IDS = {
    0x6747: _EXPRESSION,  # EXPRSTRING
    0x1748: _EXPRESSION,  # CALCSTR, which turns the expression on
    0x63BE: "It can name a sound of another project.",  # SOUNDNAME
    0x241D: "It can name a password group of another project.",  # PASSWORDGROUP
}
_SOUND = 0x23BD  # SOUNDLIBRARY, the property of `PushButton.sound`.
_LIBRARY_SOUND = "A sound from the library has a name that pycmore cannot check."
# The data types that each field accepts. devtools/ea9_settings.json has the `tag_group` of
# each setting, which limits the tags that the editor offers for it. The bits of a group are
# in the enum TagGroup of the editor's PPGLIB_Managed.dll. BT_NUM is 254, BT_VISIBLE is 127
# and BT_BCD16_UINT16 is 40.
_DISCRETE = frozenset({TagDataType.DISCRETE})
_NUMBERS = frozenset(TagDataType) - {TagDataType.DISCRETE, TagDataType.ASCII_STRING}
_DECIMAL_POINTS = frozenset({TagDataType.BCD_INT_16, TagDataType.UNSIGNED_INT_16})
_CONDITIONS = frozenset(TagDataType) - {
    TagDataType.FLOATING_PT_32,
    TagDataType.ASCII_STRING,
}
_CONDITION_TYPES = (
    _CONDITIONS,
    "Pass a Discrete tag, or a tag that holds a whole number.",
)
_DISCRETE_TYPES = (_DISCRETE, "Pass a Discrete tag.")
_NUMBER_TYPES = (_NUMBERS, "Pass a tag that holds a number.")
_TAG_TYPES = {
    "display_tag": _NUMBER_TYPES,
    "decimal_point_tag": (
        _DECIMAL_POINTS,
        f"Pass a tag of the type {TagDataType.BCD_INT_16} or {TagDataType.UNSIGNED_INT_16}.",
    ),
    "visibility.tag": _CONDITION_TYPES,
    "focus.tag": _CONDITION_TYPES,
    "notification.tag": _DISCRETE_TYPES,
    "notification.handshake_tag": _DISCRETE_TYPES,
}
# The most digits of a number of each data type, as the editor's Total Digits allows. The
# limits are those of SetTotalFractMinMax and Define_TotalFract in the editor's
# Manage_PropertyList.dll.
_TYPE_DIGITS = {
    TagDataType.SIGNED_INT_16: 5,
    TagDataType.SIGNED_INT_32: 10,
    TagDataType.UNSIGNED_INT_16: 5,
    TagDataType.UNSIGNED_INT_32: 10,
    TagDataType.BCD_INT_16: 4,
    TagDataType.BCD_INT_32: 8,
    TagDataType.FLOATING_PT_32: 7,
}
# DATATYPE (0x267D) says how an unsigned integer is shown: 2 is octal and 3 is hex.
_DATATYPE = 0x267D
_FORMAT_DIGITS = {
    (TagDataType.UNSIGNED_INT_16, 2): 6,
    (TagDataType.UNSIGNED_INT_16, 3): 4,
    (TagDataType.UNSIGNED_INT_32, 2): 11,
    (TagDataType.UNSIGNED_INT_32, 3): 8,
}
# The editor's own keypads for numbers. The files Keypad_*.scr of the EA9 editor 6.80 have the
# numbers 11000 to 11005 (EA9 style) and 11400 to 11405 (Classic). Its help says that the last
# digit 0 is for a password, 1 to 4 are for numbers and 5 is for a text. Any other number is a
# keypad that a user drew, and the base has none of those.
_KEYPADS = (*range(11001, 11005), *range(11401, 11405))
# The help of the editor (CM098) says that the keypad for floating point tags ends in 4.
_FLOAT_KEYPAD = 11404
_FLOAT_KEYPADS = (11004, _FLOAT_KEYPAD)


def write_ea9(
    path: str | Path, screens: Iterable[Screen], tags: Mapping[str, Tag] | Iterable[Tag]
) -> None:
    """Write the `.eap9` project with *screens* and *tags* to *path*.

    The panel is 800 x 480 pixels. The project has one PLC, a CLICK with the device name
    `DEV001`. Its IP address is empty. A tag is an internal tag or a tag of that CLICK. The
    file has every tag of *tags*, also those that no screen uses. This function refuses a tag
    that `pycmore push` refuses.

    A `NumericEntry` on a Floating_PT_32 tag needs another keypad than `NumericEntry.keypad` has
    by default. If its keypad is that default (11401) or None, the file has the keypad 11404.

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
    - GOTOSCREEN (0x26A4) and SCREENNAME (0x66A6) of a `ChangeScreen`. With one of them, the
      button can show another screen than `screen`.
    - EXPRSTRING (0x6747) and CALCSTR (0x1748). An expression can name tags.
    - SOUNDNAME (0x63BE) and PASSWORDGROUP (0x241D). They can name a sound and a password group
      of another project.
    - SOUNDLIBRARY (0x23BD) with the value 1, a sound from the library.

    For the same reason, it refuses `sound=SoundType.SOUND_LIBRARY`.

    A text cannot have half of a surrogate pair, or an ASCII control character other than a tab
    and a line break. This rule also covers `extra`.

    These rules are pycmore's. Both editors accept a file that breaks them:

    - Two objects of a screen cannot have the same name. Case does not count.
    - The tag of a `PushButton` or an `IndicatorLight` is Discrete.
    - The tag of a `NumericEntry` is not Discrete and not an Ascii_String.
    - The keypad of a `NumericEntry` is one of the editor's keypads for numbers: 11001 to 11004
      or 11401 to 11404.

    pycmore also refuses a `NumericEntry` on a Floating_PT_32 tag if its keypad is not 11004,
    11404 or the default. C-more 9.03 converted a file with keypad 11403 on such a tag.

    pycmore refuses these too. Nobody has tested whether the editors accept such a file:

    - The `screen` of a `ChangeScreen` is not the number of one of *screens*.
    - The tag of a `NumericDisplay`, or a `display_tag`, is Discrete or an Ascii_String.
    - `decimal_point_tag` is not BCD_int_16 and not Unsigned_int_16.
    - `visibility.tag` or `focus.tag` is a Floating_PT_32 or an Ascii_String.
    - `notification.tag` or `notification.handshake_tag` is not Discrete.
    - `total_digits` is more than the data type of the tag allows. The data type is that of
      `display_tag` if `use_display_tag` is True. The most is 4 for BCD_int_16, 5 for a 16-bit
      integer, 7 for Floating_PT_32, 8 for BCD_int_32 and 10 for a 32-bit integer. If
      DATATYPE (0x267D) in `extra` shows an unsigned integer as octal, the most is 6 for 16
      bits and 11 for 32 bits. As hex, it is 4 and 8.
    - `fractional_digits` is more than that limit, if `total_digits` is None.

    The property list of the editor does not allow the last six.

    If this function raises, it writes no file, and a file that is already at *path* stays as
    it was.

    Raises:
        TypeError: An item of *screens* is not a `Screen`, or an item of *tags* is not a `Tag`.
        ValueError: The project is not valid. Each line of the message names one problem, with
            its screen and object or its tag.
        JetError: This is not Windows and there are tags, or the Jet database refused the tags,
            or it does not hold them as they were passed.
        OSError: The file cannot be written.
    """
    path = Path(path)
    if path.suffix.lower() != ".eap9":
        raise ValueError(f"{path.name!r} does not end in .eap9. C-more opens no other name.")
    pages = unique_records(screens, Screen, lambda screen: screen.number, "number")
    records = _unique_tags(tags)
    system = _system_tags() if records and sys.platform == "win32" else {}
    uses = _count_uses(pages.values())
    problems = [
        *_tag_problems(records, uses, system),
        *_screen_problems(pages.values(), records),
    ]
    if problems:
        raise ValueError("\n".join(problems))
    fitted = tuple(_with_keypads(screen, records) for screen in pages.values())
    _replace_file(path, format_container(_build(_base(), fitted, records)))


def _base() -> Container:
    return parse_container(gzip.decompress(_BASE.read_bytes()))


@lru_cache(maxsize=1)
def _system_tags() -> dict[str, str]:
    """Return the names of the tags that the base has, keyed by the name without case."""
    section = _base().sections[_DATABASE]
    assert section is not None
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "tags.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        rows = JetDatabase(mdb).query("SELECT TagName FROM Tag").rows
    return {row[0].casefold(): row[0] for row in rows}


def _count_uses(screens: Iterable[Screen]) -> Counter[str]:
    """Return how many fields name each tag."""
    return Counter(name for s in screens for obj in s.objects for _, name in _references(obj))


def _references(obj: ScreenObject | _ScreenObject) -> Iterator[tuple[str, str]]:
    """Yield the path of each field of *obj* that names a tag, and the name."""
    if isinstance(obj, RawObject):
        return
    for prop in SCHEMA[type(obj).__name__]:
        if isinstance(prop.rule, TagRef) and _is_set(name := _get(obj, prop.path)):
            yield prop.path, name


def _tag_problems(
    tags: Mapping[str, Tag], uses: Mapping[str, int], system: Mapping[str, str]
) -> Iterator[str]:
    """Yield a problem for each tag that the project cannot have.

    *system* has the names of the system tags, keyed by the name without case.
    """
    folded: dict[str, str] = {}
    for name, tag in tags.items():
        owner = f"Tag {name!r}"
        problems = tag_problems(tag, _DEVICES)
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


def _type_problems(obj: _ScreenObject, tags: Mapping[str, Tag]) -> Iterator[str]:
    """Yield a problem for each field of *obj* whose tag has a wrong data type."""
    for path, name in _references(obj):
        if (tag := tags.get(name)) is None:
            continue
        if path != "tag":
            types, choose = _TAG_TYPES[path]
        elif isinstance(obj, PushButton | IndicatorLight):
            types, choose = _DISCRETE_TYPES
        else:
            types, choose = _NUMBER_TYPES
        if tag.data_type not in types:
            yield f"{path} is {name!r}, a tag of the type {tag.data_type}. {choose}"


def _digits_problem(obj: _ScreenObject, tags: Mapping[str, Tag]) -> str | None:
    """Return why the number of *obj* cannot have its digits, or None."""
    if not isinstance(obj, NumericEntry | NumericDisplay):
        return None
    # A dataclass holds no more fractional than total digits. So the fraction needs its own
    # check only without a total.
    field = "total_digits" if obj.total_digits is not None else "fractional_digits"
    if (digits := getattr(obj, field)) is None:
        return None
    name = obj.tag
    if isinstance(obj, NumericEntry) and obj.use_display_tag and obj.display_tag:
        name = obj.display_tag
    tag = tags.get(name or "")
    if tag is None or (most := _TYPE_DIGITS.get(tag.data_type)) is None:
        return None
    shown_as = next((item.value for item in obj.extra if item.id == _DATATYPE), None)
    if isinstance(shown_as, int):
        most = _FORMAT_DIGITS.get((tag.data_type, shown_as), most)
    if digits <= most:
        return None
    build = (
        " In pycmore.ea9.build, lower digits, decimals or limits."
        if field == "total_digits"
        else ""
    )
    return (
        f"{field} is {digits}. The tag {name!r} is of the type {tag.data_type}, and its number "
        f"has at most {most} digits. Pass {field} of at most {most}.{build}"
    )


def _is_on_float(obj: ScreenObject, tags: Mapping[str, Tag]) -> bool:
    """Return True if *obj* is a numeric entry on a Floating_PT_32 tag."""
    if not isinstance(obj, NumericEntry):
        return False
    tag = tags.get(obj.tag or "")
    return tag is not None and tag.data_type == TagDataType.FLOATING_PT_32


def _with_keypads(screen: Screen, tags: Mapping[str, Tag]) -> Screen:
    """Return *screen* with the keypad for floating point tags on each entry that needs it."""
    return replace(
        screen,
        objects=tuple(
            replace(obj, keypad=_FLOAT_KEYPAD)
            if isinstance(obj, NumericEntry)
            and _is_on_float(obj, tags)
            and obj.keypad in (None, NumericEntry.keypad)
            else obj
            for obj in screen.objects
        ),
    )


def _keypad_problem(obj: _ScreenObject, tags: Mapping[str, Tag]) -> str | None:
    """Return why *obj* cannot have its keypad, or None."""
    if not isinstance(obj, NumericEntry) or obj.keypad is None:
        return None
    if obj.keypad not in _KEYPADS:
        why, choices = "The project has only the editor's keypads.", _KEYPADS
    elif _is_on_float(obj, tags) and obj.keypad not in (*_FLOAT_KEYPADS, NumericEntry.keypad):
        why, choices = f"The tag {obj.tag!r} is of the type Floating_PT_32.", _FLOAT_KEYPADS
    else:
        return None
    return f"keypad is {obj.keypad}. {why} Pass one of {', '.join(map(str, choices))}."


def _sound_problem(obj: _ScreenObject) -> str | None:
    """Return why *obj* cannot have its sound, or None."""
    if not isinstance(obj, PushButton) or obj.sound != SoundType.SOUND_LIBRARY:
        return None
    return f"sound is SOUND_LIBRARY. {_LIBRARY_SOUND} Pass SoundType.BEEP, or leave sound out."


def _field_problem(prop: Prop, value: object) -> str:
    """Return what to say about the property of a field in `extra`, with the value *value*."""
    # The number of a tag or a font is right only in its own project, so the field takes the
    # name of the tag, or the font.
    if isinstance(prop.rule, TagRef | FontRef) or prop.rule.decode(value) is not UNKNOWN:
        return f"Set the field {prop.path} instead."
    if value is False:
        return f"The field {prop.path} is False without it."
    # The property holds a text in nine languages, and the field also takes one string.
    if isinstance(value, str) and prop.rule.check(value) is None:
        return f"Set the field {prop.path} instead."
    reason = character_problem(value) if isinstance(value, str) else None
    return f"The field {prop.path} cannot hold {_cut(shown(value))}. {reason or prop.rule.accepts}"


def _target_problem(obj: _ScreenObject, numbers: Collection[int]) -> str | None:
    """Return why the project cannot have the target of a `ChangeScreen`, or None."""
    if not isinstance(obj, ChangeScreen) or obj.screen in numbers:
        return None
    if obj.screen is None:
        return "screen is None. Pass the number of a screen."
    return f"screen is {obj.screen}. There is no screen with that number in screens."


def _screen_problems(screens: Iterable[Screen], tags: Mapping[str, Tag]) -> Iterator[str]:
    screens = tuple(screens)
    if not screens:
        yield "There are no screens. Pass at least one."
    numbers = {screen.number for screen in screens}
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
                    f"{where}: {obj.record.type_name} {obj.name!r} is a RawObject. Its tags and "
                    "fonts are numbers of another project."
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
            if min(rect.x, rect.y) < 0 or rect.right > PANEL_WIDTH or rect.bottom > PANEL_HEIGHT:
                yield (
                    f"{owner}: its rectangle goes from ({rect.x}, {rect.y}) to ({rect.right}, "
                    f"{rect.bottom}). It must lie inside the {PANEL_WIDTH} x {PANEL_HEIGHT} panel."
                )
            for path, name in _references(obj):
                if name not in tags:
                    yield f"{owner}: {path} is {name!r}. There is no tag with that name in tags."
            for problem in _type_problems(obj, tags):
                yield f"{owner}: {problem}"
            for problem in (
                _digits_problem(obj, tags),
                _keypad_problem(obj, tags),
                _sound_problem(obj),
                _target_problem(obj, numbers),
            ):
                if problem is not None:
                    yield f"{owner}: {problem}"
            yield from _extra_problems(owner, obj)


def _extra_problems(owner: str, obj: _ScreenObject) -> Iterator[str]:
    """Yield a problem for each setting in `extra` that the project cannot have."""
    fields = {prop.id & 0xFFF: prop for prop in SCHEMA[type(obj).__name__]}
    for item in obj.extra:
        name = SETTING_NAMES.get(item.id)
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
            why = _LIBRARY_SOUND
        elif isinstance(obj, ChangeScreen) and item.id in _OTHER_TARGET_IDS:
            why = "With it, the button can show another screen than `screen`."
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


def _build(base: Container, screens: tuple[Screen, ...], tags: Mapping[str, Tag]) -> Container:
    """Return *base* with *screens* instead of its own, and with their fonts and *tags*."""
    template = parse_screen(base.screens[0])
    sections = list(base.sections)
    project, database = sections[0], sections[_DATABASE]
    assert project is not None and database is not None  # The base has both.
    project, fonts = add_fonts(
        project, (font for screen in screens for font in screen_fonts(screen))
    )
    sections[0] = _list_screens(project, [screen.number for screen in screens])
    numbers = {name: number for number, name in enumerate(tags, 1)}
    records = tuple(
        format_screen(screen_to_record(screen, tags=numbers, fonts=fonts, template=template))
        for screen in screens
    )
    sections[_DATABASE] = _add_tags(database, tags, _count_uses(screens))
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
        database.write(
            [
                insert_tag(n, _DEVICES[tag.device_name].device_id, tag, uses[name]).statement()
                for n, (name, tag) in enumerate(tags.items(), 1)
            ]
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
