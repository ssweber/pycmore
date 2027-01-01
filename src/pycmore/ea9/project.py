"""Write an `.eap9` project from screens and tags.

`write_ea9` copies a blank project, `base_t7cl.eap9.gz`, and replaces its screens. It adds the
fonts to the first section and the tags to the Jet database. The base is a project for a 7 inch
panel and one CLICK. `devtools/ea9_base.py` makes it.

Bytes that pycmore does not decode stay as they are in the base. Each screen gets the undecoded
bytes of the base's blank screen, unless it has its own `head` and `settings`.

The `head` and `settings` of a `Screen` that was read from a file are such bytes. They are copied as
they are, and they may refer to things of that file's project.

`_check` and the functions that it calls refuse what a project cannot have. Two of their rules are
stricter than the editors. Both editors accept a file in which two objects of a screen have the same
name. Both also accept a push button, a lamp or a numeric entry whose own tag has a data type that the
property list of the editor does not offer. For the other fields, nobody has tested whether the editors
accept such a tag.

For a Discrete tag, C-more 9.03 shows only ON or OFF, and not the comparison. So `write_ea9`
writes ``when("Fault", "!=", 1)`` as equal to 0.
"""

from __future__ import annotations

import errno
import gzip
import json
import os
import struct
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .._addresses import address_cells
from ..live._jet import JetDatabase, JetError
from ..live._project import (
    _QUERIES,
    MAX_SMALL_INT,
    DeviceRow,
    devices_from_table,
    insert_tag,
    stored_tags,
)
from ..tags import CLICK_PROTOCOL, Tag, _unique_tags, device_name, same_row
from ._checks import (
    address_warnings,
    changed_type_problems,
    comparison_problems,
    machine_problems,
    needed_tag_problems,
    one_project,
    panel_problems,
    with_bit_values,
)
from ._checks import tag_problems as object_tag_problems
from ._container import EA9, MICRO, Container, Format, format_container, parse_container
from ._convert import screen_fonts, screen_pictures, screen_to_record
from ._decimals import Meant
from ._devices import FilePlan, ProjectDevices, first_plc, plan_file, standard_rows, target_project
from ._fonts import EA9_FONTS, PanelFonts, _read_list, add_fonts
from ._images import Picture, add_pictures
from ._micro import WRITTEN_TYPES
from ._micro_alarms import MicroAlarm, alarm_uses, tags_with
from ._object import ProjectContents, StyledObject
from ._overlaps import screen_warnings
from ._panels import CM5_PANELS, EA9_PANELS, PANEL_7IN, PanelSize
from ._protections import protection_warnings
from ._records import Kind, Property, ScreenRecord, format_screen, parse_screen
from ._schema import (
    LAST_SCREEN,
    LIBRARY_SOUND,
    NO_PASSWORD_GROUP,
    UNKNOWN,
    Condition,
    FontRef,
    Prop,
    SoundType,
)
from ._sheets import SHEETS, format_sheets
from ._tag_numbers import number_warnings
from ._values import character_problem, cut, shown
from ._warned import (
    NOWHERE,
    Flaw,
    Warned,
    flaw_of,
    issue,
    site_of,
)
from .kinds.popup_windows import shown_in_windows
from .kinds.recipe_table_buttons import CallRecipe, RecipeSheet
from .objects import RawObject, Screen, ScreenObject

if TYPE_CHECKING:
    from .build import Panel

PANEL_WIDTH, PANEL_HEIGHT = 800, 480  # The panel of `_BASE`.

_BASE = Path(__file__).with_name("base_t7cl.eap9.gz")
PANEL_MANAGER = 1  # The section that starts with "EA-ATR". It has the boxes of the Panel Manager.
_BOXES = 67  # The byte with eight of these boxes.
_NO_EXPONENTS = 0x20  # The bit of the box Disable Exponent Notation.
_PICTURES = 3  # The section that holds the pictures.
_DATABASE = 6  # The section that holds the Jet database.
_DATABASE_HEAD = 48  # The bytes before the database in that section. They are six dates.
_ALL_DEVICES = "SELECT * FROM [Device] ORDER BY [DeviceID]"
_MOST_SHEETS = 99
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
        0x30D6,  # The color of a line, and of the target line of a bar on a C-more Micro.
        0x30EC,  # The color of a band of a gauge, and of a bar above its target.
        0x30ED,  # The same, and the track of a bar above its target.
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


# The bytes of the first section, which has the fonts and the list of the screens. C-more 9.03 opened the converted
# file of a project with this many, and refused one with 3912. The EA9 editor 6.80 opened the file with 3912.
_MOST_BYTES = 3894
# For a screen that does not say its panel, so nobody knows where the right and the lower edge are.
_ANY_PANEL = PanelSize(0x7FFF, 0x7FFF)


def file_path(function: str, path: object, screens: object, suffix: str) -> Path:
    """Return *path* as a `Path`. *function* got it before *screens*, and its files end in *suffix*.

    Raises:
        TypeError: *path* is not a path, for example because the caller passed the screens first.
    """
    if isinstance(path, str | os.PathLike):
        return Path(path)
    name = os.fspath(screens) if isinstance(screens, str | os.PathLike) else f"line{suffix}"
    raise TypeError(
        f"The first argument of {function} is not a path. Pass the path of the file first and then the screens, as in "
        f"{function}({json.dumps(str(name), ensure_ascii=False)}, hmi)."
    )


def panel_contents(
    screens: Panel | Iterable[Screen],
    tags: Mapping[str, Tag] | Iterable[Tag] | None,
    *,
    micro: bool,
    alarms: Collection[MicroAlarm] = (),
    target: ProjectDevices | None = None,
) -> tuple[dict[int, Screen], dict[str, Tag], ProjectDevices | None]:
    """Return the screens by number, the tags and the project for `write_ea9`, or `write_micro` with *micro*.

    The tags include those of *alarms*. The project says which numbers the PLCs have. It is *target*, that of
    ``workspace=``. Without one it is the old project of the screens and the tags, if that is for the same kind of
    panel.

    Raises:
        ValueError: The screens, the tags and the alarms are from two old projects, or not valid. Or an object
            would use the tag of another PLC than the one that it got.
    """
    # `pycmore convert-screens` imports this module. It never needs `build`, which reads `pycmore.toml`.
    from .build import Panel, screens_by_number

    if isinstance(screens, Panel):
        found = screens._tags_with(tags)
    else:
        found = _unique_tags(() if tags is None else tags)
    pages = screens_by_number(screens, "write_micro" if micro else "write_ea9")
    if not pages:
        raise ValueError("There are no screens. Pass at least one.")
    check_panels(pages.values(), micro=micro)
    # With the Panel block itself, the user replaces its tags on purpose, and may do so for another machine.
    drawn = () if isinstance(screens, Panel) else pages.values()
    source = one_project(drawn, found.values(), alarms, target)
    if problems := [*machine_problems(drawn, found, alarm_uses(alarms), target)]:
        raise ValueError("\n".join(problems))
    if target is None and source and source.micro == micro:
        target = source
    return pages, tags_with(found, alarms), target


def check_panels(screens: Iterable[Screen], *, micro: bool) -> None:
    """Raise `ValueError` if `write_ea9`, or `write_micro` with *micro*, cannot write for the panel of *screens*.

    `write_ea9` accepts a screen that names no panel, because its file is the same for every CM5 and EA9 panel.
    """
    sizes: dict[tuple[int, int, bool], int] = {}
    for screen in screens:
        if (size := screen.panel) is not None:
            sizes.setdefault((size.width, size.height, size.micro), screen.number)
        elif micro:
            raise ValueError(
                f"Screen {screen.number} does not say which panel it is for. Pass panel=PANEL_EA3_4IN or "
                "panel=PANEL_EA3_6IN to pycmore.ea9.objects.Screen, or build the screen in a Panel() block."
            )
    if len(sizes) > 1:
        found = " and ".join(
            f"{width} x {height} pixels ({'C-more Micro, ' if is_micro else ''}screen {number})"
            for (width, height, is_micro), number in sizes.items()
        )
        raise ValueError(f"The screens are for panels of {found}. Write a file for each panel.")
    for width, height, is_micro in sizes:
        if is_micro and not micro:
            raise ValueError(
                "write_ea9 cannot write the screens of a C-more Micro. Use write_micro, or pass another "
                "size to Panel, such as PANEL_4IN."
            )
        if micro and not is_micro:
            raise ValueError(
                "write_micro writes only the screens of a C-more Micro. Pass PANEL_EA3_4IN or "
                "PANEL_EA3_6IN to Panel, or use write_ea9 for these screens."
            )
        if micro and (width, height) not in WRITTEN_TYPES:
            raise ValueError(
                f"The screens are for a C-more Micro of {width} x {height} pixels. write_micro writes only "
                "for the EA3-T4CL and the EA3-T6CL. Build the screens for PANEL_EA3_4IN, PANEL_EA3_6IN or "
                "the .portrait of one of them."
            )


def shows_exponents(sections: Sequence[bytes | None]) -> bool:
    """Return whether the box Disable Exponent Notation is clear in the project with *sections*."""
    section = sections[PANEL_MANAGER] or b""
    return not (len(section) > _BOXES and section[_BOXES] & _NO_EXPONENTS)


def with_exponents(section: bytes, exponents: bool) -> bytes:
    """Return the *section* `PANEL_MANAGER` with the box Disable Exponent Notation clear, or checked."""
    changed = bytearray(section)
    if len(changed) > _BOXES:
        changed[_BOXES] = changed[_BOXES] & ~_NO_EXPONENTS | (0 if exponents else _NO_EXPONENTS)
    return bytes(changed)


def _same_exponents(screens: Iterable[Screen]) -> tuple[tuple[Screen, ...], bool, Flaw | None]:
    """Return *screens* as they show in one file, whether it shows exponents, and a warning about old screens.

    A file has one setting for all screens. The `Panel` blocks decide it. Without one, the old project does.

    Raises:
        ValueError: Two `Panel` blocks differ.
    """
    screens = tuple(screens)
    panels: dict[bool, Screen] = {}
    old: dict[bool, Screen] = {}
    for screen in screens:
        if screen.panel is not None:
            found = panels if screen.project is None else old
            found.setdefault(screen.panel.exponents, screen)
    if len(panels) > 1:
        raise ValueError(
            f"The Panel of screen {panels[False].number} has exponents=False, and the Panel of screen "
            f"{panels[True].number} does not. A file has one setting for all screens. Pass exponents=False to both, or "
            "to none, or write a file for each panel."
        )
    exponents = next(iter(panels or old), True)
    flaw = None
    # A C-more Micro has no such setting, so its screens say nothing about it.
    if (other := old.get(not exponents)) and not other.project.micro:
        now, was = ("shows", "does not") if exponents else ("does not show", "does")
        short = f"The file {now} numbers with an exponent, and the old project of screen {other.number} {was}"
        advice = f"Pass exponents={not exponents} to Panel to keep the numbers of the old screens."
        if not exponents and any(screen.panel.ea9 for screen in screens if screen.panel):
            advice = f"An EA9 panel then leaves out the first digits of a number that is too long. {advice}"
        flaw = Flaw(f"{short}. {advice}", kind="digits", short=short, advice=advice)
    same = tuple(
        screen
        if (size := screen.panel or _ANY_PANEL).exponents == exponents
        else replace(screen, panel=replace(size, exponents=exponents))
        for screen in screens
    )
    return same, exponents, flaw


def _about_import(
    path: Path, screens: Iterable[Screen], exponents: bool, target: ProjectDevices | None
) -> str | None:
    """Return what to do in the project that gets the *screens* of the file *path*, or None if there is nothing.

    An import keeps the box Disable Exponent Notation of the project that gets the screens. *target* is the project of
    ``workspace=``. pycmore can read the box only in an `.eap9` file.
    """
    box = "Disable Exponent Notation"
    there = None if target is None else target.exponents
    if target is None or there is None:
        if exponents:
            return None
        return (
            f"{path.name}: If you import these screens, check {box} in the Panel Manager of your project. An import "
            "does not bring it."
        )
    if there == exponents:
        return None
    name = target.file.name if target.file else target.where
    if exponents:
        said = f"{path.name}: {box} is checked in {name}, so your screens show no exponents there."
        # Without a `Panel`, all screens are from an old project.
        from_panel = any(screen.panel and screen.project is None for screen in screens)
        return f"{said} Pass exponents=False to Panel." if from_panel else said
    return f"{path.name}: Check {box} in the Panel Manager of {name}. An import does not bring it."


def write_ea9(
    path: str | Path,
    screens: Panel | Iterable[Screen],
    tags: Mapping[str, Tag] | Iterable[Tag] | None = None,
    *,
    workspace: str | Path | None = None,
) -> None:
    """Write a project with *screens* to *path*, an `.eap9` file for C-more 9.03 or the EA9 editor 6.80:

        write_ea9("conveyor.eap9", hmi, workspace="plant")

    *screens* is the `hmi` of a `Panel` block, and the file gets its tags too. These are the tags of
    ``Panel(tags=...)`` and each `Tag` that you passed to an object.

    *tags*, a list or a dict by name, replaces the tags of ``Panel(tags=...)``, so it needs each of them that
    a screen uses. A `Tag` that the panel has only from an object stays, unless *tags* has one with its name.
    So you can add the address of a tag that the panel knows only by its name, or write the same screens for
    a second machine with other addresses. The data type and the length of a text must be those that the
    panel used. You can also pass the screens without the `hmi`, and then *tags* needs all tags. Each of them must
    then be of the same PLC as in the panel, or in the old project that the screens are from.

    *screens* can be those of several `Panel` blocks. If two of the panels have different tags with one name,
    it is an error, whatever *tags* has.

    The file can have the screens and the tags of one old project, from `read_ea9` or `read_micro`, plus your own.
    This function refuses the parts of two, because a button for one machine could then run the other. Write a file
    for each project, and import both. You can also use the tags of the file that you pass as *workspace*. The
    names on old screens then mean these tags. If you make a tag with the `device` of an old one, it counts as your
    own, so pycmore cannot refuse it.

    The screens can be for any CM5 or EA9 panel, but all of them must be for the same one. The panel of the
    file always has 800 x 480 pixels. Both programs also import the objects outside that area, and keep their
    places. An object can extend past the right or the lower edge of your panel, and C-more
    draws that part on the gray area around it.

    The file has every tag of *tags*, also those that no screen uses, and each PLC that these tags have. Make
    the tags of a PLC with `Device.tag`, `Device.read_nicknames` or `Device.read_tags`.

    Pass *workspace* if you import the screens into a project of yours. It is the folder that `pycmore pull` wrote
    for that project. For a project of the EA9 editor, it can also be the `.eap9` file. The PLCs of your tags then
    get their numbers and settings from the project, so the import adds no PLC and no tag that is there already. An
    import also compares some settings of a tag that have no effect. pycmore copies these from the project, unless
    your code has a value for them that is not the default of `Device.tag`. The import keeps the address that the
    project has for a PLC. If your code has another `ip` or `station`, that is in the file, and `pycmore
    add-screens` refuses it. The tags of ``read_tags_csv("plant/tags.csv")`` work for every kind of PLC, because
    pycmore copies them from the project. If the project changes, pull again and write the file again.

    With *workspace*, a tag that pycmore cannot write is left out if no screen uses it, and you get a warning. If
    your tags have a PLC that the project lacks, the import adds it, and you get a warning too.

    If *workspace* is a project file, you get a warning if one of your screens takes the place of an old one that has a
    password, an interlock or a press delay, and yours does not. It takes the place of the old screen with the same
    title. If no new screen has that title, the one with the same number counts. An object takes the place of one of the
    same kind with the same tag on such a screen. If the old screen has a setting that pycmore does
    not know, the warning says that it may have a password.

    Without *workspace*, the PLCs have the numbers of the old project if the screens or the tags are from one for a
    CM5 or an EA9 panel. If they are not, `DEV001` has the number 2, as in a new project of C-more. Each other PLC
    has a number that follows from its name. An import compares these numbers, not the names. If your project has
    the PLC with another number, the import adds a second tag for each of its tags that the project has, such as `Run(1)`, on
    the right PLC. If your project has another PLC with the number, the screens use the tags of that PLC that have
    the same name and address. So a button can run the wrong machine. This happens if the number 2 is another PLC
    than `DEV001`. It also happens if two names give the same number, as about 1 in 190 pairs of names do. If both
    are in one file, pycmore gives one of them the next number, which can be that of a third name. *workspace*
    avoids all this.

    A file without a tag of a PLC has the CLICK `DEV001`. Without *workspace*, the settings of the connection are
    those of a new project in C-more, with the `ip` or the `station` of your `Device`.

    This function also refuses what a screen cannot have, such as two objects with the same name, or an
    object whose tag has the wrong data type. It refuses the setting `password`. Nobody knows whether a
    panel asks for a password without a password group, which pycmore cannot set for an object. Pass
    ``password=`` to `Screen`, or set the password of the object in C-more after the import.

    You get a warning if you made objects without a `Panel` block, or read them from an old project, and they lie on
    each other and can show at the same time. There is none about a shape or a `picture` below other objects, unless
    it shows a tag and a filled box hides half of it or more. There is none if two objects share only 1 or 2
    pixels of their edges. A `Panel` block warns about its own objects.

    C-more 9.03 cannot open a file with too many fonts, and each size and each style of a text counts as one. In a
    project with few screens, 90 to 190 are possible, and a font with a long name leaves room for fewer. If the
    panel is only a CM5 panel, more are an error. Otherwise you get a warning, because the EA9 editor can open such
    a file.

    With ``Panel(exponents=False)``, this function prints a line that tells you to check Disable Exponent Notation in
    the project that gets the screens. It is no warning. If *workspace* is an `.eap9` file, pycmore reads the box there,
    and prints a line only if the box and the panel differ.

    This function replaces a file that is already at *path* without asking, also one that pycmore did
    not write. If it raises, it writes no file, and the old file stays as it was.

    Raises:
        TypeError: *path* is not a path, *screens* is not a panel or a list of screens from `hmi.screens` or from a reader,
            or *tags* is not a collection of `Tag` objects.
        ValueError: The project is not valid. Each line of the message names one problem, with
            its screen and object, its tag or its PLC. Or *workspace* is no `.eap9` file and no folder
            that this version of `pycmore pull` wrote for a CM5 or an EA9 project.
        RuntimeError: This is not Windows and there are tags or *workspace*, or the Jet database refused
            them, or it does not hold them as they were passed.
        OSError: The file cannot be written.
    """
    path = file_path("write_ea9", path, screens, ".eap9")
    if path.suffix.lower() != ".eap9":
        raise ValueError(f"{path.name!r} does not end in .eap9. C-more opens no other name.")
    target = None if workspace is None else target_project(workspace, path, micro=False)
    pages, found, project = panel_contents(screens, tags, micro=False, target=target)
    whole, exponents, changed = _same_exponents(pages.values())
    plan = plan_file(found, _count_uses(whole), project)
    records = plan.tags
    system = _system_tags() if records and sys.platform == "win32" else {}
    fitted = checked(
        whole,
        records,
        lambda each, _: _check(each, plan, system),
        plan.notes,
        more=[
            *screen_warnings(whole, micro=False),
            *protection_warnings(whole, target, micro=False),
            *([Warned(NOWHERE, changed)] if changed else []),
        ],
    )
    built = _build(_base(), fitted, plan)
    if not exponents:
        sections = list(built.sections)
        sections[PANEL_MANAGER] = with_exponents(sections[PANEL_MANAGER] or b"", False)
        built = replace(built, sections=tuple(sections))
    if problem := _too_many_fonts(built):
        if any(_only_cm5(screen.panel) for screen in fitted):
            raise ValueError(problem)
        flaw = problem.but(f"{problem} The EA9 editor 6.80 opened a file with 176 fonts.")
        issue([Warned(NOWHERE, flaw)], "write_ea9", depth=1)
    _replace_file(path, format_container(built))
    if (note := _about_import(path, whole, exponents, target)) and sys.stderr is not None:
        # The file is complete. So a closed stderr must not look like an error of this function.
        with suppress(OSError, ValueError):
            print(note, file=sys.stderr)


def _too_many_fonts(project: Container) -> Flaw | None:
    """Return why C-more 9.03 cannot open *project*, or None if it can."""
    section = project.sections[0]
    assert section is not None  # The base has it.
    if len(section) <= _MOST_BYTES:
        return None
    short = (
        f"The project has {len(_read_list(section)[0])} fonts and {len(project.screens)} screens, and C-more 9.03 "
        "cannot open a file with so many"
    )
    advice = "Use fewer sizes and styles of text, or fewer screens."
    text = f"{short}. Each size and each style of a text counts as a font. {advice}"
    return Flaw(text, kind="file", short=short, advice=advice)


def _only_cm5(panel: PanelSize | None) -> bool:
    """Return whether *panel* is a CM5 panel. It is False for 7 and 10 inches, which EA9 panels have too."""
    if panel is None:
        return False
    long, short = max(panel.width, panel.height), min(panel.width, panel.height)
    landscape = replace(panel, width=long, height=short)
    return landscape in CM5_PANELS and landscape not in EA9_PANELS.values()


def checked(
    screens: tuple[Screen, ...],
    tags: Mapping[str, Tag],
    check: Callable[[tuple[Screen, ...], bool], None],
    notes: Iterable[str] = (),
    *,
    micro: bool = False,
    alarms: Iterable[tuple[str, str, Condition, float, Meant | None, bool]] = (),
    more: Iterable[Warned] = (),
) -> tuple[Screen, ...]:
    """Check *screens*, give the warnings about them, and return them as the file needs them.

    *check* raises an error for what the project cannot have. It also gets True for the screens to return. The
    warnings are *notes*, each of the `number_warnings` and `address_warnings` that no panel has given, *more*, and
    those of the objects. One `LayoutWarning` has them all. It names the line that called `write_ea9` or
    `write_micro`, which must call this directly.
    """
    check(screens, False)
    given = {each for screen in screens for each in screen.warned}
    found, to_check, wrong_points, _ = number_warnings(screens, tags, given, alarms)
    if wrong_points:
        raise ValueError("\n".join(wrong_points))
    numbers = [each.text for each in found]
    if to_check:
        text = to_check.text
        if to_check.on_screens:
            tip = "If you pass the tags to Panel() too, index.html of save_preview() lists all of them."
            parts = tuple(each.but(each, advice=(*each.advice, tip)) for each in text.parts)
            text = text.but(text, parts=parts)
        numbers.append(text)
    addresses = [text for text in address_warnings(screens, tags) if text not in given]
    warned = [Warned(NOWHERE, flaw_of(text, "file")) for text in (*notes, *numbers, *addresses)]
    warned += more
    numbered = {screen.number for screen in screens}
    fitted: tuple[Screen, ...] = ()
    for screen in screens:
        panel = screen.panel or _ANY_PANEL
        contents = ProjectContents(tags, numbered, micro, panel)
        warned += _object_warnings(screen, contents)
        fitted += (_fitted(screen, contents),)
    issue(warned, "write_micro" if micro else "write_ea9", depth=2)
    if fitted != screens:
        check(fitted, True)
    return fitted


def _check(screens: tuple[Screen, ...], plan: FilePlan, system: Mapping[str, str]) -> None:
    """Raise `ValueError` with every problem of the project."""
    problems = [
        *plan.problems,
        *_tag_problems(plan.tags, _count_uses(screens), system),
        *_screen_problems(screens, plan.tags),
        *_font_problems(screens, EA9_FONTS),
        *_sheet_problems(screens),
    ]
    if problems:
        raise ValueError("\n".join(problems))


@lru_cache(maxsize=1)
def _base() -> Container:
    # Every caller gets the same object. A Container is frozen and has only tuples of bytes, so none can change it.
    return parse_container(gzip.decompress(_BASE.read_bytes()))


@lru_cache(maxsize=1)
def _base_rows() -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return what `devices_and_tag_names` does for the base."""
    return devices_and_tag_names(_base())


def _system_tags() -> dict[str, str]:
    """Return the names of the tags that the base has, keyed by the name without case."""
    return _base_rows()[1]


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
    tags: Mapping[str, Tag], uses: Mapping[str, int], system: Mapping[str, str]
) -> Iterator[str]:
    """Yield a problem for each tag whose name or number of uses the project cannot have.

    *system* has the names of the system tags, keyed by the name without case.
    """
    folded: dict[str, str] = {}
    for name in tags:
        owner = f"Tag {name!r}"
        if taken := system.get(name.casefold()):
            yield f"{owner}: {taken!r} is a system tag. Rename the tag."
        if uses.get(name, 0) > MAX_SMALL_INT:
            yield f"{owner}: {uses[name]} fields name it. The most is {MAX_SMALL_INT}."
        other = folded.setdefault(name.casefold(), name)
        if other != name:
            yield f"{owner}: its name differs from the tag {other!r} only in case. Rename one."
    if len(tags) >= _FIRST_SYSTEM_TAG:
        yield f"There are {len(tags)} tags. A project holds at most {_FIRST_SYSTEM_TAG - 1}."


def _fitted(screen: Screen, contents: ProjectContents) -> Screen:
    """Return *screen* with each object as the project with *contents* needs it."""
    objects = (
        with_bit_values(obj.fitted(contents), contents.tags)
        if isinstance(obj, StyledObject)
        else obj
        for obj in screen.objects
    )
    return replace(screen, objects=tuple(objects))


def _object_warnings(screen: Screen, contents: ProjectContents) -> Iterator[Warned]:
    """Yield each warning about a number of an object that the call that added it could not give."""
    for obj in screen.objects:
        if not isinstance(obj, StyledObject):
            continue
        for text in obj.in_file(contents)[2]:
            flaw = flaw_of(text)
            said = f"Screen {screen.number} {screen.title!r}, {obj.described()} {text}"
            # The text names the object, so these have no table.
            flaw = flaw.but(said, short=flaw.line(named=True), row=None, what="")
            site = site_of(obj, screen.number)
            yield Warned(site.source, flaw, stop=site.stop, called=site.name)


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
    return f"The field {prop.path} cannot hold {cut(shown(value))}. {reason or prop.rule.accepts}"


def _screen_problems(
    screens: Iterable[Screen], tags: Mapping[str, Tag], *, micro: bool = False
) -> Iterator[str]:
    """Yield a problem for each thing that *screens* cannot have."""
    screens = tuple(screens)
    numbers, windows = {screen.number for screen in screens}, shown_in_windows(screens)
    for screen in screens:
        contents = ProjectContents(tags, numbers, micro, screen.panel or PANEL_7IN, windows)
        where = f"Screen {screen.number} {screen.title!r}"
        if not 1 <= screen.number <= LAST_SCREEN:
            yield f"{where}: number must be 1 to {LAST_SCREEN}."
        for field, value in (("title", screen.title), ("note", screen.note)):
            if problem := character_problem(value):
                yield f"{where}: {field} is not valid. {problem}"
        names: dict[str, str] = {}
        found: list[str] = []
        wrong: dict[int, bool] = {}
        for obj in screen.objects:
            if isinstance(obj, RawObject):
                yield (
                    f"{where}: {obj.record.type_name} {obj.name!r} is a RawObject. Its tags, "
                    "fonts and pictures are numbers of another project."
                )
                continue
            owner = f"{where}, {obj.described()}"
            if (folded := obj.name.casefold()) in names:
                yield (
                    f"{owner}: it has the same name as the {names[folded]} of that screen. "
                    "Case does not count. Rename one."
                )
            names.setdefault(folded, f"{type(obj).__name__} {obj.name!r}")
            if (whole := obj.whole) is not None and whole.placed is not None:
                if id(whole) not in wrong:
                    said = list(_object_problems(whole.placed, contents))
                    wrong[id(whole)] = bool(said)
                    yield from (f"{where}, {whole.placed.described()}: {each}" for each in said)
                if wrong[id(whole)]:
                    continue  # Its parts would have the same fault once more.
            # A label comes after the object that it belongs to, and has the same condition.
            said = found if obj.is_label else []
            found = list(_object_problems(obj, contents))
            for problem in found:
                if problem not in said:
                    yield f"{owner}: {problem}"
            yield from _extra_problems(owner, obj, micro=micro)
    yield from panel_problems(screens)


def _object_problems(obj: StyledObject, contents: ProjectContents) -> Iterator[str]:
    """Yield a problem for each thing of *obj* that the project with *contents* cannot have.

    `_extra_problems` and `_font_problems` check the rest of the object.
    """
    rect, tags = obj.rect, contents.tags
    if min(rect.x, rect.y) < 0:
        yield (
            f"its rectangle starts at ({rect.x}, {rect.y}). Each number must be 0 or more, because "
            "C-more does not show what is left of the panel or above it."
        )
    if changed := [*changed_type_problems(obj, tags)]:
        yield from changed
        return  # The other checks would judge numbers that are for another type.
    yield from object_tag_problems(obj, tags)
    yield from needed_tag_problems(obj)
    yield from comparison_problems(obj, tags)
    yield from obj.all_problems(contents)
    yield from obj.ignored_problems()
    if problem := obj.password_problem():
        yield f"password is True. {problem}"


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
                    owner = f"Screen {screen.number} {screen.title!r}, {obj.described()}"
                    yield f"{owner}: {path} is not valid. {problem}"


def _recipe_sheets(screens: Iterable[Screen]) -> Iterator[tuple[str, str, RecipeSheet]]:
    """Yield the place, the sheet name and the recipes of each object that has a recipe sheet."""
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, CallRecipe) and obj.sheet and obj.recipes:
                where = f"Screen {screen.number} {screen.title!r}, {obj.described()}"
                yield where, obj.sheet, obj.recipes


def _sheet_problems(screens: Iterable[Screen]) -> Iterator[str]:
    """Yield a problem for each two recipe sheets with the same name, and one for too many."""
    sheets: dict[str, tuple[str, str, RecipeSheet]] = {}
    for where, name, recipes in _recipe_sheets(screens):
        # C-more makes a file for each sheet, so upper and lower case do not count.
        first = sheets.setdefault(name.casefold(), (where, name, recipes))
        if first[1:] != (name, recipes):
            advice = "Pass the same recipes in the same order, or another name."
            if first[1] != name:
                advice = (
                    "The names differ only in upper and lower case, and Windows treats them as one "
                    "file. Use one spelling, or two names that differ in more."
                )
            yield (
                f"{where}: the sheet {name!r} is not the same as the sheet {first[1]!r} of {first[0]}. "
                f"{advice}"
            )
    if len(sheets) > _MOST_SHEETS:
        yield f"There are {len(sheets)} recipe sheets. A project holds at most {_MOST_SHEETS}."


def _extra_problems(owner: str, obj: StyledObject, *, micro: bool = False) -> Iterator[str]:
    """Yield a problem for each setting in `extra` that the project cannot have."""
    for item, why in extra_refusals(obj, micro=micro):
        name = obj.setting_name(item.id)
        named = "" if name is None else f", {name}"
        yield f"{owner}: extra has the property {item.id:#06x}{named}. {why} Remove it from extra."


def extra_refusals(obj: StyledObject, *, micro: bool = False) -> Iterator[tuple[Property, str]]:
    """Yield each setting in `extra` that the project cannot have, with the reason."""
    fields = {prop.id & 0xFFF: prop for prop in obj.SETTINGS}
    for item in obj.extra:
        if item in obj.fixed_settings(micro):
            continue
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
        yield item, why


def _build(
    base: Container,
    screens: tuple[Screen, ...],
    plan: FilePlan,
    *,
    form: Format = EA9,
    protocol: int = CLICK_PROTOCOL,
    new_plcs: Callable[[], Mapping[int, Mapping[str, Any]]] | None = None,
    convert: Callable[[Screen, ScreenRecord], ScreenRecord] = lambda screen, record: record,
    also_used: Iterable[str] = (),
) -> Container:
    """Return *base* with *screens* and the PLCs of *plan* instead of its own, and with their fonts, their
    pictures and the tags of *plan*.

    *base* has the format *form* and a CLICK with the driver *protocol*. *new_plcs* returns what `_new_plcs` does
    for that format. *convert* returns the record to write for a screen and its record for EA9.
    *also_used* has the name of a tag for each use that is not on a screen.
    """
    tags, new_plcs = plan.tags, new_plcs or _new_plcs
    template = parse_screen(base.screens[0], form)
    sections = list(base.sections)
    project, database = sections[0], sections[_DATABASE]
    assert project is not None and database is not None  # The base has both.
    project, fonts = add_fonts(
        project, (font for screen in screens for font in screen_fonts(screen))
    )
    project = _list_screens(project, [screen.number for screen in screens])
    sections[0] = _list_protocols(project, plan.protocols, form)
    pictures: dict[Picture, int] = {}
    if shown := [picture for screen in screens for picture in screen_pictures(screen)]:
        images = sections[_PICTURES]
        assert images is not None  # The base has it.
        sections[_PICTURES], pictures = add_pictures(images, shown, form)
    if sheets := {name: recipes.text(tags) for _, name, recipes in _recipe_sheets(screens)}:
        sections[SHEETS] = format_sheets(sheets)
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
    uses = _count_uses(screens) + Counter(also_used)
    sections[_DATABASE] = _add_tags(database, plan, uses, first_plc(protocol), new_plcs)
    return Container(tuple(sections), records)


def _list_screens(section: bytes, numbers: list[int]) -> bytes:
    """Return the first section with *numbers* as its list of screens.

    The list follows the fonts. It is a 16-bit count and the number of each screen.
    """
    _, at = _read_list(section)
    count = struct.unpack_from("<H", section, at)[0]
    listed = struct.pack(f"<{len(numbers) + 1}H", len(numbers), *numbers)
    return section[:at] + listed + section[at + 2 + 2 * count :]


_PROTOCOL_AT = 65  # The byte of the first section with the first driver of the list.


def protocol_list(section: bytes, form: Format) -> tuple[int, int]:
    """Return where the list of the drivers starts and ends in the first *section* of a project.

    The list follows the numbers of the screens, and in an `.eap9` file those of the keypads too.
    """
    _, end = _read_list(section)
    at = end
    for _ in range(2 if form is MICRO else 3):
        at, end = end, end + 2 + 2 * struct.unpack_from("<H", section, end)[0]
    return at, end


def _list_protocols(section: bytes, protocols: list[int], form: Format) -> bytes:
    """Return the first section with *protocols* as its list of the drivers."""
    at, end = protocol_list(section, form)
    listed = struct.pack(f"<{len(protocols) + 1}H", len(protocols), *protocols)
    first = struct.pack("<H", protocols[0])
    return section[:_PROTOCOL_AT] + first + section[_PROTOCOL_AT + 2 : at] + listed + section[end:]


def read_devices(project: Container) -> list[dict[str, Any]]:
    """Return the rows of the devices of *project*, with every column."""
    return devices_and_tag_names(project)[0]


def devices_and_tag_names(project: Container) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return the rows of the devices of *project*, and the names of its tags, keyed by the name without case.

    Each request to a database starts a PowerShell, so this function makes only one for both.
    """
    section = project.sections[_DATABASE]
    assert section is not None  # The base has it.
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "tags.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        devices, tags = JetDatabase(mdb).query_many([_ALL_DEVICES, "SELECT TagName FROM Tag"])
    return devices.dicts(), {row[0].casefold(): row[0] for row in tags.rows}


@lru_cache(maxsize=1)
def _new_plcs() -> dict[int, dict[str, Any]]:
    """Return the row of a new PLC by its driver, and at 0 that of the internal device."""
    return standard_rows(_base_rows()[0], micro=False)


def _add_tags(
    section: bytes,
    plan: FilePlan,
    uses: Mapping[str, int],
    only: DeviceRow,
    new_plcs: Callable[[], Mapping[int, Mapping[str, Any]]],
) -> bytes:
    """Return the database section with the PLCs and the tags of *plan*. *uses* counts the uses of each tag.

    *only* is the PLC of *section*, and *new_plcs* returns what `_new_plcs` does.
    """
    tags, devices = plan.tags, plan.devices
    set_plcs = plan.plcs != (only,) or any(plc.settings for plc in plan.plcs)
    if not tags and not set_plcs:
        return section
    if sys.platform != "win32":
        raise JetError(
            "pycmore can write tags and PLCs only on Windows, because an .eap9 or .mgp file holds them in a Jet "
            "database.",
            nothing_written=True,
        )
    statements = plan.statements(only, new_plcs()) if set_plcs else []
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "tags.mdb"
        mdb.write_bytes(section[_DATABASE_HEAD:])
        database = JetDatabase(mdb)
        numbered = list(enumerate(tags.items(), 1))
        for number, (name, tag) in numbered:
            device = devices[device_name(tag)].device_id
            row = insert_tag(number, device, tag, uses[name], plan.cells.get(name))
            statements.append(row.statement())
        database.write(statements)
        device_table, tag_table = database.query_many([_QUERIES["Device"], _QUERIES["Tag"]])
        written = devices_from_table(device_table)
        if set_plcs:
            if list(written.values()) != sorted(devices.values(), key=lambda row: row.device_id):
                raise JetError(
                    f"The database holds the devices {list(written.values())!r} after the write, "
                    f"not {list(devices.values())!r}."
                )
        stored = stored_tags(tag_table, written)
        changed = []
        for number, (name, tag) in numbered:
            got, own = stored.get(number), plan.cells.get(name) or address_cells(tag)
            # The address can have another spelling than `tag_from_row` gives it, so the cells count.
            row = replace(got.tag, address=tag.address) if got and got.tag else None
            if not (same_row(row, tag) and got and (got.ref, got.cells) == (uses[name], own)):
                changed.append(
                    f"Tag {name!r}: the database holds {got!r} after the write, not "
                    f"{(tag, uses[name], own)!r}."
                )
        if changed:
            raise JetError("\n".join(changed))
        return section[:_DATABASE_HEAD] + mdb.read_bytes()


def _partial_path(path: Path) -> Path:
    """Return the path that `_replace_file` writes to before it gives the file the name *path*."""
    return path.with_name(f"{path.name}.{os.getpid()}.tmp")


def _replace_file(
    path: Path,
    data: bytes,
    *,
    overwrite: bool = True,
    last_check: Callable[[], object] | None = None,
) -> None:
    """Write *data* to a new file next to *path*, and then give it the name *path*.

    Call *last_check* just before that. If it raises, a file that is already at *path* stays as it is.

    Raise FileExistsError if there is a file at *path* and *overwrite* is False.
    """
    partial = _partial_path(path)
    try:
        partial.write_bytes(data)
        if last_check is not None:
            last_check()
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
