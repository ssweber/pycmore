"""Read `pycmore.toml`, or `[tool.pycmore]` in `pyproject.toml`: the theme and the program folders.

`docs/guides/screens-look.md` has an example. The docstring of `Panel` says which file pycmore reads.
The key `theme` names one of the themes of pycmore. Each other key is a field of `Theme` and changes that
theme. The table `panel_4in` has the same keys except `theme`, and changes the theme again for a 4 inch panel.
Its table `roles` adds to the roles above it, or changes the colors of one.

The table `programs` is not part of the theme. It names the folders of the installed C-more programs, and
`read_programs` returns them. `Panel` and `read_programs` report a misplaced or misspelled table with the
same words.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import MISSING, dataclass, field, fields, replace
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from . import themes
from ._fonts import Font
from ._values import shown
from .themes import BUTTONS, CLOSE, LIMITS, PLANT_LIGHT, TYPO, Colors, Theme, meant_role

_THEMES = {
    "plant_light": PLANT_LIGHT,
    "plant_light_plain_buttons": themes.PLANT_LIGHT_PLAIN_BUTTONS,
    "plant_dark": themes.PLANT_DARK,
    "classic": themes.CLASSIC,
    "material_light": themes.MATERIAL_LIGHT,
    "material_dark": themes.MATERIAL_DARK,
}
_SMALL = "panel_4in"
_PROGRAMS = "programs"
_ROLES = "roles"
#: The keys of the table `programs`. They are the keys of `pycmore.live._editors.EDITORS`.
PROGRAM_KEYS = ("cm5", "ea9", "micro")
# The first word of the type of each field, such as "Font" for `Font | None`.
_TYPES = {item.name: str(item.type).split()[0] for item in fields(Theme)}
# The types that the file writes as a table, each with an example.
_TABLES: Mapping[str, tuple[type[Colors] | type[Font], str]] = {
    "Colors": (Colors, "{ text = 0, back = 90 }"),
    "Font": (Font, '{ name = "Verdana", size = 16, bold = true }'),
}
# The help for each mistake that tomllib finds. Its own messages do not say what to write.
_FORM = (
    "Write each key and each header once, a text in quotes, true and false in small letters, and { ... } on "
    "one line without a comma at the end."
)
_Keys = tuple[str, ...]


@dataclass(frozen=True)
class ThemeFile:
    """The theme that `read_theme` found, and the file that it is from. `path` is None without a file."""

    theme: Theme = PLANT_LIGHT
    path: Path | None = None
    #: The place of each field that the file sets, such as " (pycmore.toml:5)".
    places: Mapping[str, str] = field(default_factory=dict, hash=False)
    problems: tuple[str, ...] = ()

    def place(self, name: str) -> str:
        """Return the place of the field *name* for a message, or "" if the file does not set it."""
        return self.places.get(name, "")


def read_theme(script: str, *, small: bool) -> ThemeFile:
    """Return the theme for the file *script*, which calls `Panel`. *small* is `PanelSize.small`."""
    for folder in _folders(script):
        for name in ("pycmore.toml", "pyproject.toml"):
            path = folder / name
            if os.path.isfile(path) and (found := _read(path, small)) is not None:
                return found
    return ThemeFile()


@dataclass(frozen=True)
class ProgramsFile:
    """The table `programs` that `read_programs` found.

    `folders` has each folder that the table sets and its place, such as " (pycmore.toml:2)".
    """

    folders: Mapping[str, tuple[Path, str]] = field(default_factory=dict, hash=False)
    problems: tuple[str, ...] = ()


def read_programs(script: str) -> ProgramsFile:
    """Return the table `programs` of the nearest file that has one.

    The files are those that `read_theme` reads, in the same order. Pass "" as *script* to start at the
    current folder. A relative folder counts from the folder of the file. A file on the way whose program
    folders are misplaced or misspelled is a problem. A mistake in its theme is not.
    """
    for folder in _folders(script):
        for name in ("pycmore.toml", "pyproject.toml"):
            path = folder / name
            if not os.path.isfile(path) or (found := _load(path)) is None:
                continue
            if isinstance(found, str):
                return ProgramsFile(problems=(found,))
            problems = [(line, text) for line, text, programs in _key_problems(found) if programs]
            if problems:
                return ProgramsFile(problems=_placed(path, problems))
            if _PROGRAMS not in found.table:
                continue
            value = found.table[_PROGRAMS]
            folders = {
                key: (
                    path.parent / text,
                    f" ({path}:{_line(found.text, (*found.above, _PROGRAMS, key))})",
                )
                for key, text in value.items()
            }
            return ProgramsFile(folders)
    return ProgramsFile()


def _key_problems(found: _Loaded) -> list[tuple[int, str, bool]]:
    """Return the line and the text of each key that has no place in the file, and of each mistake in the
    table `programs`. The third value is True if the mistake is about the program folders.
    """
    header = f"[{'.'.join((*found.above, _SMALL))}]"
    problems = []
    if _PROGRAMS in found.table:
        value = found.table[_PROGRAMS]
        problems += [(line, text, True) for line, text in _program_problems(found, value)]
    small = found.table.get(_SMALL)
    tables = [(found.table, (), {"theme", _SMALL, _PROGRAMS})]
    if isinstance(small, dict):
        tables.append((small, (_SMALL,), set()))
    for table, inside, others in tables:
        for name, value in table.items():
            if name in _TYPES or name in others:
                continue
            line = _line(found.text, (*found.above, *inside, name))
            text = _unknown(name, value, bool(inside), header)
            programs = name in (*PROGRAM_KEYS, "tool", "pycmore") or _means_programs(name, value)
            problems.append((line, text, programs))
    return problems


def _means_programs(name: str, value: object) -> bool:
    """Return whether the unknown key *name* looks like the table `programs`."""
    if _has_colors(value):
        return False
    if get_close_matches(name.lower(), [_PROGRAMS], n=1):
        return True
    return isinstance(value, dict) and not value.keys().isdisjoint(PROGRAM_KEYS)


def _has_colors(value: object) -> bool:
    """Return whether *value* is a table with a color, so that its key can be a role of the user's own."""
    return isinstance(value, dict) and not value.keys().isdisjoint(("text", "back"))


def _program_problems(found: _Loaded, value: object) -> list[tuple[int, str]]:
    """Return the line and the text of each mistake in the table `programs`, which is *value*."""
    above = (*found.above, _PROGRAMS)
    if not isinstance(value, dict):
        header = f"[{'.'.join(above)}]"
        return [(_line(found.text, above), f"Write {header} and the keys below it.")]
    problems = []
    for key, folder in value.items():
        line = _line(found.text, (*above, key))
        if key not in PROGRAM_KEYS:
            close = get_close_matches(key, PROGRAM_KEYS, n=1)
            help = (
                f"Did you mean {close[0]}?" if close else f"Use one of {', '.join(PROGRAM_KEYS)}."
            )
            problems.append((line, f"{shown(key)} is not a key of [{'.'.join(above)}]. {help}"))
        elif not isinstance(folder, str):
            text = f'{key} is {shown(folder)}. Write the folder in quotes, such as "D:/HMI/C-more".'
            problems.append((line, text))
    return problems


def _placed(path: Path, problems: list[tuple[int, str]]) -> tuple[str, ...]:
    return tuple(f"{path}:{line}: {problem}" for line, problem in sorted(problems))


def _folders(script: str) -> list[Path]:
    """Return the folder of *script* and those above it, up to the repository or the home folder.

    If neither is above *script*, return only its own folder. A file at the root of a drive or a share can be
    from somebody else.
    """
    path = Path(script)
    # A script in a zip file has the folder of the zip file. Code from `exec`, a prompt or a notebook has
    # no file.
    file = next((each for each in (path, *path.parents) if os.path.isfile(each)), None)
    start = Path.cwd() if file is None else file.resolve().parent
    folders = [start, *start.parents]
    last = next((n for n, folder in enumerate(folders) if _is_last(folder)), 0)
    return folders[: last + 1]


def _is_last(folder: Path) -> bool:
    if any(os.path.exists(folder / name) for name in (".git", ".hg")):
        return True
    return folder == Path(os.path.expanduser("~")).resolve()


@dataclass(frozen=True)
class _Loaded:
    """The part of a file that is about pycmore. The names in *above* lead to *table*."""

    text: str
    table: Mapping[str, Any]
    above: _Keys


def _read(path: Path, small: bool) -> ThemeFile | None:
    """Return the theme in *path*, or None for a file that says nothing about a theme."""
    found = _load(path)
    if found is None:
        return None
    if isinstance(found, str):
        return ThemeFile(path=path, problems=(found,))
    # A file that only names program folders does not end the search for a theme.
    if found.table.keys() == {_PROGRAMS} and not _program_problems(found, found.table[_PROGRAMS]):
        return None
    return _applied(path, found, small)


def _load(path: Path) -> _Loaded | str | None:
    """Return the part of *path* about pycmore, or a problem, or None for a `pyproject.toml` without one."""

    def refused(problem: str, line: object = None) -> str:
        place = path if line is None else f"{path}:{line}"
        return f"{place}: {problem}"

    is_pyproject = path.name == "pyproject.toml"
    try:
        data = path.read_bytes()
        if is_pyproject and b"pycmore" not in data:
            return None
        # tomllib names no line for a mistake at the end of the text, so end with an empty line.
        text = data.decode("utf-8-sig").replace("\r\n", "\n") + "\n"
    except OSError as error:
        return refused(f"pycmore cannot read this file: {error.strerror}. Check its permissions.")
    except UnicodeDecodeError:
        return refused("This file is not in UTF-8. Save it with that encoding.")
    try:
        table: Any = tomllib.loads(text)
    except (ValueError, RecursionError) as error:
        at = re.search(r"at line (\d+)", str(error))
        return refused(f"This is not valid TOML: {error}. {_FORM}", at and at[1])
    above: _Keys = ()
    if is_pyproject:
        above = ("tool", "pycmore")
        if isinstance(table.get("pycmore"), dict):
            return refused("Write [tool.pycmore].", _line(text, ("pycmore",)))
        tool = table.get("tool")
        if not isinstance(tool, dict) or "pycmore" not in tool:
            return None
        table = tool["pycmore"]
        if not isinstance(table, dict):
            return refused("Write [tool.pycmore] and the keys below it.", _line(text, above))
    return _Loaded(text, table, above)


def _applied(path: Path, found: _Loaded, small: bool) -> ThemeFile:
    """Return the theme of *found*, a part of the file *path*."""
    text, above = found.text, found.above
    problems = [(line, text) for line, text, _ in _key_problems(found)]
    places: dict[str, str] = {}
    header = f"[{'.'.join((*above, _SMALL))}]"
    rest = dict(found.table)
    rest.pop(_PROGRAMS, None)
    name, own = rest.pop("theme", "plant_light"), rest.pop(_SMALL, {})
    theme = _THEMES.get(name) if isinstance(name, str) else None
    if theme is None:
        problem = f"theme is {shown(name)}. Use one of {', '.join(map(repr, _THEMES))}."
        problems.append((_line(text, (*above, "theme")), problem))
        theme = PLANT_LIGHT
    if not isinstance(own, dict):
        problem = f"Write {header} and the keys below it."
        problems.append((_line(text, (*above, _SMALL)), problem))
        own = {}
    # A larger panel checks the table for 4 inch panels too, so that it finds every mistake.
    for part, inside in ((rest, ()), (own, (_SMALL,))):
        for name, value in part.items():
            if name not in _TYPES:
                continue
            keys = (*above, *inside, name)
            line = _line(text, keys)
            try:
                if name == _ROLES:
                    changed, wrong = _with_roles(theme, value, text, keys)
                    problems += wrong
                else:
                    changed = replace(theme, **{name: _value(name, value)})
            except (TypeError, ValueError) as error:
                problems.append((line, f"{name} is not valid. {error}"))
                continue
            if small or not inside:
                theme = changed
                places[name] = f" ({path.name}:{line})"
    return ThemeFile(theme, path, places, _placed(path, problems))


def _with_roles(
    theme: Theme, roles: object, text: str, keys: _Keys
) -> tuple[Theme, list[tuple[int, str]]]:
    """Return *theme* with the *roles* of the table that *keys* lead to, and the line and the text of each mistake."""
    header = f"[{'.'.join(keys)}]"
    if not isinstance(roles, dict):
        return theme, [(_line(text, keys), f"Write {header} and the keys below it.")]
    problems = []
    for name, value in roles.items():
        line = _line(text, (*keys, name))
        if name in _TYPES or name == "theme":
            # In TOML, every key below a header belongs to it. So a key of the theme can get here by accident.
            above = [key for key in keys[:-1] if (name, key) != ("theme", _SMALL)]
            place = f"directly below [{'.'.join(above)}]" if above else "above the first header"
            what = f"{name} is a key of the theme, and cannot be a role of your own"
            problems.append((line, f"{what}. To change it, write it {place}, not below {header}."))
            continue
        try:
            theme = replace(theme, roles={**theme.roles, name: _table("Colors", value)})
        except (TypeError, ValueError) as error:
            problems.append((line, f"The role {name} is not valid. {error}"))
    return theme, problems


def _value(name: str, value: Any) -> Any:
    """Return *value* from the file as the field *name* holds it."""
    return _table(_TYPES[name], value) if _TYPES[name] in _TABLES else value


def _table(kind: str, value: Any) -> Any:
    """Return the `Colors` or the `Font` that the file writes as the table *value*. *kind* is a key of `_TABLES`."""
    cls, example = _TABLES[kind]
    allowed = [item.name for item in fields(cls)]
    needed = {item.name for item in fields(cls) if item.default is MISSING}
    extra = [key for key in value if key not in allowed] if isinstance(value, dict) else []
    if not isinstance(value, dict) or extra or not needed <= value.keys():
        problem = f"It cannot have {', '.join(map(repr, extra))}. " if extra else ""
        raise ValueError(f"{problem}Write it as {example}.")
    try:
        return cls(**value)
    except (TypeError, ValueError) as error:
        # An error about a font can show the font as Python writes it.
        note = f" In this file, write it as in {example}." if cls is Font else ""
        raise ValueError(f"{error}{note}") from None


def _unknown(name: str, value: object, inside: bool, header: str) -> str:
    """Return the message for the unknown key *name*. *inside* is True if the key is in the table *header*."""
    if name == "theme":
        return f"theme is for every panel. Write it above {header}."
    if name in ("tool", "pycmore"):
        return "The keys of pycmore.toml have no header such as [tool.pycmore]. Remove it."
    programs = header.replace(_SMALL, _PROGRAMS)
    if name in PROGRAM_KEYS:
        return f"Write {name} below the header {programs}."
    if name == _PROGRAMS:
        return f"{programs} is for every panel. Do not write it inside {header}."
    names = [*_TYPES] if inside else ["theme", _SMALL, *_TYPES]
    if _has_colors(value):
        typos = get_close_matches(name.lower(), names, n=1, cutoff=TYPO)
        meant = meant_role(name, BUTTONS) or (typos[0] if typos else None)
        guess = f"Did you mean {meant}? If not, write" if meant else "Write"
        roles = f"{header[:-1]}.{_ROLES}]" if inside else header.replace(_SMALL, _ROLES)
        return f"{shown(name)} is not a key of this file. {guess} a role of your own below the header {roles}."
    if name.startswith("panel_") and isinstance(value, dict):
        return f"[{name}] is not a table of this file. Only 4 inch panels have one, {header}."
    close = (
        [meant] if (meant := meant_role(name, names)) else get_close_matches(name, names, 1, CLOSE)
    )
    if _means_programs(name, value):
        close = [_PROGRAMS]
    if name == "font":
        names, close = [*LIMITS], []
    help = f"Did you mean {close[0]}?" if close else f"Use one of {', '.join(names)}."
    return f"{shown(name)} is not a key of this file. {help}"


def _line(text: str, keys: _Keys) -> int:
    """Return the number of the line where *text* sets the key that the names *keys* lead to."""
    lines = text.split("\n")
    for start, line in enumerate(lines):
        if keys[-1] not in line:
            continue
        # A value can have several lines. Read on until the text is complete.
        for end in range(start + 1, len(lines) + 1):
            try:
                found: Any = tomllib.loads("\n".join(lines[:end]))
            except ValueError:
                continue
            for key in keys:
                found = found.get(key) if isinstance(found, dict) else None
            if found is not None:
                return start + 1
            break
    return 0
