"""Find what keeps an operator from a screen or from a press in an old project.

`made_script` lists these protections at the top of a script. It leaves out the password groups of a screen, because the
script passes them to `Screen` as ``password=``. `protection_warnings` names each protection that is gone, each time that
`write_ea9` or `write_micro` writes a file whose screens take the place of old ones. Both use `unknown_settings` for a
screen and `protections` for an object.

pycmore never reads the password itself. A text here can name the password groups of an old screen, and has no other value
of the old project.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterator, Mapping, Sequence

from ._calls import KINDS
from ._devices import ProjectDevices
from ._micro import SCRIPT_ADDS, page_settings
from ._object import StyledObject, get_field, with_fields
from ._passwords import NO_WINDOW_PASSWORD, NOT_FROM_START, PasswordGroups
from ._program import PROGRAMS
from ._records import ObjectRecord
from ._schema import SETTING_NAMES
from ._values import cut, one_line, word_list
from ._warned import NAME, NOWHERE, Flaw, Warned, site_of
from .kinds.popup_windows import ShowPopupWindow
from .objects import RawObject, Screen, ScreenObject

PASSWORD, INTERLOCK, PRESS_DELAY = "a password", "an interlock", "a press delay"


# What the old project has


def protection_of(path: str) -> str | None:
    """Return the protection that the setting at *path* belongs to, or None.

    *path* is the path of a field, or the editor's name of a setting. A release delay is no protection.
    """
    name = path.lower()
    if "password" in name:
        return PASSWORD
    if "interlock" in name:
        return INTERLOCK
    if "delay" in name and "release" not in name and not name.startswith("offdelay"):
        return PRESS_DELAY
    return None


def protections(obj: ScreenObject) -> set[str]:
    """Return the protections that *obj* has: `PASSWORD`, `INTERLOCK` or `PRESS_DELAY`."""
    return {kind for name in protecting(obj) if (kind := protection_of(name))}


def protecting(obj: ScreenObject) -> list[str]:
    """Return the settings that protect *obj*, each by the path of its field or by the editor's name.

    A switch that is off counts as none, also if its other settings are there, such as the seconds of a delay or the
    master password.
    """
    if isinstance(obj, RawObject):
        found = [*_raw_settings(obj.record)]
    else:
        paths = {prop.id: prop.path for prop in obj.SETTINGS}
        found = [(path, get_field(obj, path)) for path in paths.values()]
        found += [
            (paths.get(item.id) or obj.setting_name(item.id) or "", item.value)
            for item in obj.extra
        ]
        found += [(each.setting, each.value) for each in obj.unread if not each.no_effect]
    names = [name for name, on in found if on is True and name != "PASSWORDMASTER"]
    return [*dict.fromkeys(name for name in names if protection_of(name))]


def _raw_settings(record: ObjectRecord) -> Iterator[tuple[str, object]]:
    """Yield the editor's name and the value of each setting of *record*, and of the objects in a group."""
    yield from ((SETTING_NAMES.get(item.id, ""), item.value) for item in record.properties)
    for child in record.children or ():
        yield from _raw_settings(child)


# The bytes of `Screen.settings` that pycmore reads or that the editor calculates. Byte 0 is for `PasswordGroups`. Byte 1
# is the page color, bytes 2 and 3 are the background screen, and byte 5 counts the numeric entries and the text entries.
# In an `.eap9` file, byte 7 counts the buttons for popup windows and byte 9 the trends.
_KNOWN = {True: (0, 1, 2, 3, 5), False: (0, 1, 2, 3, 5, 7, 9)}


def unknown_settings(settings: bytes | None, *, micro: bool) -> dict[int, int]:
    """Return each byte of *settings* that pycmore cannot read and that differs from a blank screen.

    The key is its position. One of these bytes can say that the screen has a password.
    """
    blank = page_settings(0)
    found = settings or blank
    if int.from_bytes(found[2:4], "little"):
        # The EA9 editor also sets bit 1 of byte 4 for a background screen.
        found = found[:4] + bytes([found[4] & ~2]) + found[5:]
    pairs = enumerate(zip(found, blank, strict=True))
    return {n: own for n, (own, usual) in pairs if own != usual and n not in _KNOWN[micro]}


# What the new file lacks


def protection_warnings(
    screens: Sequence[Screen], target: ProjectDevices | None, *, micro: bool
) -> Iterator[Warned]:
    """Yield a warning for each protection of the old project that *screens* lack.

    *target* is the project of ``workspace=``. An old screen counts only if one of *screens* takes its place. A folder
    of `pycmore pull` has no screens.
    """
    if target is None or target.file is None:
        return
    old, file = target.screens, target.file
    places = {n: _successors(each, old, screens, micro=micro) for n, each in enumerate(old)}
    titles = {_title(each) for each in old}
    opened_by = _openers(screens)
    sure: dict[str, PasswordGroups] = {}
    windows: dict[str, PasswordGroups] = {}
    unsure: dict[str, None] = {}
    for n, new in places.items():
        groups = PasswordGroups.of(old[n].settings)
        unknown = unknown_settings(old[n].settings, micro=micro).items()
        for each in new:
            if groups and not _asks(each, opened_by):
                found = windows if each.number in opened_by else sure
                found[_named(old[n], each, titles)] = groups
            elif unknown and not unknown <= unknown_settings(each.settings, micro=micro).items():
                unsure[_named(old[n], each, titles)] = None
    advice = _advice(micro=micro)
    has = ("has", "have")
    lines = (
        ([*sure], has, _to_keep([*sure.values()])),
        ([*windows], has, _to_keep([*windows.values()], windows=True)),
        ([*unsure], ("may have", "may have"), advice[PASSWORD]),
    )
    for names, verbs, helps in lines:
        if not names:
            continue
        several = len(names) > 1
        have = "The new screens have none." if several else "The new screen has none."
        # The line names each screen, because nobody looks for the others elsewhere.
        said = f"{word_list(names)} {verbs[several]} a password in {file.name}. {have}"
        yield Warned(NOWHERE, _flaw(said, said, helps))
    # A button for another screen can have the new number of that screen.
    numbers: dict[int, set[int]] = defaultdict(set)
    for n, new in places.items():
        numbers[old[n].number] |= {each.number for each in new}
    for n, new in places.items():
        for each in new:
            for before, after in _pairs(_styled(old[n]), _styled(each), numbers, micro=micro):
                had = {kind for obj in before for kind in protections(obj)}
                if not (lost := had - protections(after)):
                    continue
                kinds = [kind for kind in advice if kind in lost]
                said = f"{word_list(kinds)} in {file.name}. The new one does not."
                site = site_of(after, each.number)
                yield Warned(
                    site.source,
                    _flaw(
                        f"Screen {each.number} {each.title!r}, {after.described()}: The old one has {said}",
                        f"{NAME} has {said}",
                        tuple(sentence for kind in kinds for sentence in advice[kind]),
                    ),
                    stop=site.stop,
                    called=site.name,
                )


def _flaw(text: str, short: str, advice: tuple[str, ...]) -> Flaw:
    return Flaw(" ".join((text, *advice)), kind="access", short=short, advice=advice)


def _openers(screens: Sequence[Screen]) -> dict[int, list[Screen]]:
    """Return the ones of *screens* that open another screen as a window, by the number of that other screen."""
    found: dict[int, list[Screen]] = {}
    for screen in screens:
        for obj in _styled(screen):
            if isinstance(obj, ShowPopupWindow) and obj.screen is not None:
                found.setdefault(obj.screen, []).append(screen)
    return found


def _asks(screen: Screen, opened_by: Mapping[int, list[Screen]]) -> bool:
    """Return whether *screen* has a password group, or is a window and each screen that opens it has one."""
    openers = opened_by.get(screen.number, [])
    return bool(PasswordGroups.of(screen.settings)) or (
        bool(openers) and all(PasswordGroups.of(each.settings) for each in openers)
    )


def _to_keep(groups: Sequence[PasswordGroups], *, windows: bool = False) -> tuple[str, ...]:
    """Return the advice that keeps the password groups. *groups* has those of each old screen.

    With *windows*, the new ones are windows.
    """
    if not groups:
        return ()
    if windows:
        same = len(set(groups)) == 1
        what = groups[0].argument if same else "password= with the old groups"
        window = "the window" if len(groups) == 1 else "such a window"
        return (
            NO_WINDOW_PASSWORD,
            f"Pass {what} to each Screen that opens {window}.",
            NOT_FROM_START,
        )
    if len(groups) == 1:
        keep = f"Pass {groups[0].argument} to Screen to keep it."
    else:
        same = len(set(groups)) == 1
        what = groups[0].argument if same else "password= with its old groups"
        keep = f"Pass {what} to each Screen to keep them."
    return (keep, "Without a password, anyone at the panel can open the screen.")


def _advice(*, micro: bool) -> dict[str, tuple[str, ...]]:
    """Return what helps for each protection, in the order in which a warning names them."""
    delay = "For a press delay, pass press_delay=, such as press_delay=2."
    if micro:
        delay = (
            "pycmore writes no press delay for a C-more Micro, so a short touch presses the button."
        )
    return {
        PASSWORD: (
            f"Set each password again in {PROGRAMS[micro].name} after the import. Until then, anyone at the panel "
            "can use what it protected.",
        ),
        INTERLOCK: (
            "pycmore writes no interlock. Let the PLC program check the condition of the interlock.",
        ),
        PRESS_DELAY: (delay,),
    }


def _title(screen: Screen) -> str:
    """Return the title of *screen* as an operator compares it, without case and spaces."""
    return "".join(screen.title.split()).casefold()


def _successors(
    old: Screen, project: Sequence[Screen], screens: Sequence[Screen], *, micro: bool
) -> list[Screen]:
    """Return the ones of *screens* that take the place of *old*, because they have its title or its number.

    A screen with the title counts more than one with only the number, because a script can number its screens again.
    An empty title says nothing.

    For a C-more Micro, `write_script` can change the title and the number of a screen. So if no screen has either of
    them, the one with the number that `write_script` gives to *old* counts. It does not count if another screen of the
    old *project* has its title or its number.
    """
    found = [each for each in screens if _title(old) and _title(each) == _title(old)]
    same = [each for each in screens if each.number == old.number]
    if found or same or not micro:
        return [each for each in found if each in same] or found or same
    titles, numbers = {_title(each) for each in project} - {""}, {each.number for each in project}
    return [
        each
        for each in screens
        if each.number == old.number + SCRIPT_ADDS
        and each.number not in numbers
        and _title(each) not in titles
    ]


def _named(old: Screen, new: Screen, titles: Collection[str]) -> str:
    """Return the name of the screen *old*, and that of *new* if it has another title.

    *titles* has the `_title` of each old screen. If *new* has the title of another old screen, it is probably that
    one with another number. So its name is left out.
    """
    first, second = (
        f'"{cut(one_line(each.title))}"' if each.title.strip() else f"Screen {each.number}"
        for each in (old, new)
    )
    known = _title(new) and _title(new) in titles
    return first if known or _title(old) == _title(new) else f"{first} (now {second})"


def _styled(screen: Screen) -> list[StyledObject]:
    return [obj for obj in screen.objects if isinstance(obj, StyledObject)]


def _pairs(
    old: Sequence[StyledObject],
    new: Sequence[StyledObject],
    numbers: Mapping[int, set[int]],
    *,
    micro: bool,
) -> list[tuple[list[StyledObject], StyledObject]]:
    """Return each object of *new* that takes the place of objects of *old*, after those objects.

    Two buttons can have the same tag, such as ON and OFF. So the two objects that have the most settings in common
    belong together. If an old object with a protection is left over, the new one that is most like it can replace both,
    such as one toggle button for ON and OFF. It does not if a press does what the first old one did without that
    protection.
    """
    if not any(map(protections, old)):
        return []
    has, now = ([_settings(obj, micro=micro) for obj in each] for each in (old, new))
    found = [
        # Of two old ones that are equally like the new one, the one with a protection goes first.
        (
            -sum(now[m].get(path, NAME) == value for path, value in has[n].items()),
            not protections(before),
            n,
            m,
        )
        for n, before in enumerate(old)
        for m, after in enumerate(new)
        if _takes_place(before, after, numbers, micro=micro)
    ]
    found.sort()
    pairs: dict[int, int] = {}
    for *_, n, m in found:
        if n not in pairs and m not in pairs.values():
            pairs[n] = m
    first = {m: n for n, m in pairs.items()}
    for *_, n, m in found:
        if n not in pairs and protections(old[n]):
            pairs[n] = m
    replaced: dict[int, list[StyledObject]] = {}
    for n, m in sorted(pairs.items()):
        if n == first[m] or _effect(new[m]) != _effect(old[first[m]]):
            replaced.setdefault(m, []).append(old[n])
    return [(before, new[m]) for m, before in replaced.items()]


def _effect(obj: StyledObject) -> dict[str, object]:
    """Return what a press of *obj* does to each tag, by the name of the tag without case."""
    return {name.casefold(): value for name, value in obj.press_effect().items()}


def _settings(obj: StyledObject, *, micro: bool) -> dict[str, object]:
    """Return the value of each field of *obj* that is not about a protection, by its path. The name is left out."""
    whole = with_fields(obj, PROGRAMS[micro].defaults(obj))
    paths = (prop.path for prop in obj.SETTINGS)
    return {
        path: get_field(whole, path) for path in paths if path != "name" and not protection_of(path)
    }


def _takes_place(
    old: StyledObject, new: StyledObject, numbers: Mapping[int, set[int]], *, micro: bool
) -> bool:
    """Return whether *new* is of the same kind as *old* and has the same tag.

    Two objects are of the same kind if one function makes both, such as `button` with a lamp and without one. If
    neither object writes a tag, they must have the same type and do the same, such as open the same screen or show the
    same language. *numbers* has the new numbers of each old screen.
    """
    kinds = [
        {type(obj).__name__} | {name for name, kind in KINDS.items() if type(obj) in kind.classes}
        for obj in (old, new)
    ]
    if kinds[0].isdisjoint(kinds[1]):
        return False
    tags = [_tags(obj) for obj in (old, new)]
    if any(tags):
        return not tags[0].isdisjoint(tags[1])
    # `system_button` makes buttons of several types.
    if type(old) is not type(new):
        return False
    one, two = (with_fields(obj, PROGRAMS[micro].defaults(obj)) for obj in (old, new))
    if any(
        getattr(one, name, None) != getattr(two, name, None)
        for name in ("sheet", "language_index", "operation")
    ):
        return False
    target, screen = getattr(old, "screen", None), getattr(new, "screen", None)
    return target == screen or screen in numbers.get(target or 0, ())


def _tags(obj: StyledObject) -> set[str]:
    """Return the tags that *obj* writes, without case. A tag in a group, such as that of a condition, is not one.

    The tags of a recipe sheet do not count either, because `ProjectDevices.screens` has no sheets.
    """
    return {
        name.casefold()
        for path, name, _ in obj.used_tags()
        if "." not in path and path != "recipes" and obj.writes(path)
    }
