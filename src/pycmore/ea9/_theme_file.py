"""Read the theme of a project from `pycmore.toml`, or from `[tool.pycmore]` in `pyproject.toml`.

`pycmore.ea9.build` shows such a file, and `panel` there says which file counts. The key `theme` names one of
the themes of pycmore. Each other key is a field of `Theme` and changes that theme. The table `panel_4in` has
the same keys except `theme`, and changes the theme again for a 4 inch panel.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Iterator, Mapping
from dataclasses import MISSING, dataclass, field, fields, replace
from difflib import get_close_matches
from pathlib import Path
from typing import Any

from ._fonts import Font
from ._values import shown
from .themes import CLASSIC, PLANT_DARK, PLANT_LIGHT, PLANT_LIGHT_PLAIN_BUTTONS, Colors, Theme

_THEMES = {
    "plant_light": PLANT_LIGHT,
    "plant_light_plain_buttons": PLANT_LIGHT_PLAIN_BUTTONS,
    "plant_dark": PLANT_DARK,
    "classic": CLASSIC,
}
_SMALL = "panel_4in"
# The first word of the type of each field, such as "Font" for `Font | None`.
_TYPES = {item.name: str(item.type).split()[0] for item in fields(Theme)}
# The types that the file writes as a table, each with an example.
_TABLES: Mapping[str, tuple[type[Colors] | type[Font], str]] = {
    "Colors": (Colors, "{ text = 0, back = 90 }"),
    "Font": (Font, '{ name = "Verdana", size = 16, bold = true }'),
}
_Keys = tuple[str, ...]


@dataclass(frozen=True)
class ThemeFile:
    """The theme that `read_theme` found, and the file that it is from. `path` is None without a file."""

    theme: Theme = PLANT_LIGHT
    path: Path | None = None
    text: str = field(default="", repr=False)
    #: The names that lead to each field that the file sets, such as ("panel_4in", "frame").
    keys: Mapping[str, _Keys] = field(default_factory=dict, hash=False)
    problems: tuple[str, ...] = ()

    def place(self, name: str) -> str:
        """Return the place of the field *name*, such as " (pycmore.toml:5)", or "" if the file lacks it."""
        if self.path is None or name not in self.keys:
            return ""
        return f" ({self.path.name}:{_line(self.text, self.keys[name])})"


def read_theme(script: str, *, small: bool) -> ThemeFile:
    """Return the theme for the file *script*, which calls `panel`. *small* is `PanelSize.small`."""
    for folder in _folders(script):
        for name in ("pycmore.toml", "pyproject.toml"):
            path = folder / name
            if os.path.isfile(path) and (found := _read(path, small)) is not None:
                return found
    return ThemeFile()


def _folders(script: str) -> Iterator[Path]:
    """Yield the folder of *script* and those above it, up to the root of the repository."""
    path = Path(script)
    # A script in a zip file has the folder of the zip file. Code from `exec`, a prompt or a notebook has
    # no file.
    file = next((each for each in (path, *path.parents) if os.path.isfile(each)), None)
    start = Path.cwd() if file is None else file.resolve().parent
    for folder in (start, *start.parents):
        yield folder
        if _is_last(folder):
            return


def _is_last(folder: Path) -> bool:
    if any(os.path.exists(folder / name) for name in (".git", ".hg")):
        return True
    return folder == Path(os.path.expanduser("~")).resolve()


def _read(path: Path, small: bool) -> ThemeFile | None:
    """Return the theme in *path*, or None for a `pyproject.toml` that is not about pycmore."""

    def refused(problem: str, line: object = None) -> ThemeFile:
        place = path if line is None else f"{path}:{line}"
        return ThemeFile(path=path, problems=(f"{place}: {problem}",))

    try:
        # tomllib names no line for a mistake at the end of the text, so end with an empty line.
        text = path.read_text(encoding="utf-8-sig") + "\n"
    except OSError as error:
        return refused(f"pycmore cannot read this file: {error.strerror}. Check its permissions.")
    except UnicodeDecodeError:
        return refused("This file is not in UTF-8. Save it with that encoding.")
    is_pyproject = path.name == "pyproject.toml"
    if is_pyproject and "pycmore" not in text:
        return None
    try:
        table: Any = tomllib.loads(text)
    except (ValueError, RecursionError) as error:
        at = re.search(r"at line (\d+)", str(error))
        help = ""
        if "Invalid value" in str(error):
            help = ' Write a text in quotes, such as "raised", and true or false in small letters.'
        return refused(f"This is not valid TOML: {error}.{help}", at and at[1])
    above: _Keys = ()
    if is_pyproject:
        above = ("tool", "pycmore")
        tool = table.get("tool")
        if not isinstance(tool, dict) or "pycmore" not in tool:
            return None
        table = tool["pycmore"]
        if not isinstance(table, dict):
            return refused("Write [tool.pycmore] and the keys below it.", _line(text, above))
    return _applied(ThemeFile(path=path, text=text), table, above, small)


def _applied(file: ThemeFile, table: Mapping[str, Any], above: _Keys, small: bool) -> ThemeFile:
    """Return *file* with the theme of *table*. The names in *above* lead to that table."""
    problems: list[tuple[int, str]] = []

    def report(keys: _Keys, problem: str) -> None:
        problems.append((_line(file.text, (*above, *keys)), problem))

    header = f"[{'.'.join((*above, _SMALL))}]"
    rest = dict(table)
    name, own = rest.pop("theme", "plant_light"), rest.pop(_SMALL, {})
    theme = large = (isinstance(name, str) and _THEMES.get(name)) or PLANT_LIGHT
    if not isinstance(name, str) or name not in _THEMES:
        names = ", ".join(map(repr, _THEMES))
        report(("theme",), f"theme is {shown(name)}. Use one of {names}.")
    if not isinstance(own, dict):
        report((_SMALL,), f"Write {header} and the keys below it.")
        own = {}
    # Every panel applies both tables, so that it finds the mistakes in both.
    for part, inside in ((rest, ()), (own, (_SMALL,))):
        for name, value in part.items():
            if name not in _TYPES:
                report((*inside, name), _unknown(name, value, bool(inside), header))
                continue
            try:
                theme = replace(theme, **{name: _value(name, value)})
            except (TypeError, ValueError) as error:
                report((*inside, name), f"{name} is not valid. {_as_toml(str(error))}")
        if not inside:
            large = theme
    keys = {name: (*above, name) for name in rest}
    if small:
        keys |= {name: (*above, _SMALL, name) for name in own}
    found = tuple(f"{file.path}:{line}: {problem}" for line, problem in sorted(problems))
    return replace(file, theme=theme if small else large, keys=keys, problems=found)


def _value(name: str, value: Any) -> Any:
    """Return *value* from the file as the field *name* holds it."""
    if _TYPES[name] not in _TABLES:
        return value
    cls, example = _TABLES[_TYPES[name]]
    allowed = {item.name for item in fields(cls)}
    needed = {item.name for item in fields(cls) if item.default is MISSING}
    if not isinstance(value, dict) or not needed <= value.keys() <= allowed:
        raise ValueError(f"Write it as {example}.")
    return cls(**value)


def _unknown(name: str, value: object, inside: bool, header: str) -> str:
    """Return that *name* is not a key, and what to write instead. *inside* is for the table of *header*."""
    if name == "theme":
        return f"theme is for every panel. Write it above {header}."
    if name == "tool":
        return "The keys of pycmore.toml have no header. Remove [tool.pycmore]."
    if name.startswith("panel_") and isinstance(value, dict):
        return f"[{name}] is not a table of this file. Only 4 inch panels have one, {header}."
    names = [*_TYPES] if inside else ["theme", _SMALL, *_TYPES]
    close = get_close_matches(name, names, n=1)
    help = f"Did you mean {close[0]}?" if close else f"Use one of {', '.join(names)}."
    return f"{shown(name)} is not a key of this file. {help}"


def _as_toml(message: str) -> str:
    """Return *message*, which shows a value in Python, with the value as the file writes it."""
    message = re.sub(r'Font\("(.+?)", (\d+)(.*?)\)', r'{ name = "\1", size = \2\3 }', message)
    return message.replace("=True", " = true").replace("True or False", "true or false")


def _line(text: str, keys: _Keys) -> int:
    """Return the number of the line where *text* sets the key that the names *keys* lead to."""
    lines = text.split("\n")
    # The second pass is for a key that the file writes with an escape, such as "fr\u0061me".
    for name in (keys[-1], ""):
        for start, line in enumerate(lines):
            if name not in line:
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
