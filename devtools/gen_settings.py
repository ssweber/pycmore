"""Write the types of `settings=`, from which an editor suggests its names and words.

    uv run python devtools/gen_settings.py

The command writes `src/pycmore/ea9/_settings.py` from the settings of `KINDS`. Run it after you
change a setting, a word or an argument. `tests/test_ea9_settings_types.py` fails if the file is out
of date. pycmore never imports the file at run time, so the command works with any version of it.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "src" / "pycmore" / "ea9" / "_settings.py"

sys.path.insert(0, str(ROOT / "docs"))

import gen_reference  # noqa: E402

from pycmore.ea9 import kinds  # noqa: E402, F401  # This import fills `KINDS`.
from pycmore.ea9._calls import KINDS  # noqa: E402
from pycmore.ea9._schema import Choice, Each, FrameChoice, One, Rule, offered  # noqa: E402

HEAD = '''"""The types of `settings=`: a `TypedDict` for each function, with its names and their words.

`devtools/gen_settings.py` writes this file. Do not change it by hand. A name that starts with `_`
is a group of settings that several functions share, or the rest of the settings of one function.

Only a type checker imports this file. So `typing.get_type_hints` of a function such as `button`
raises a `NameError`, unless you pass `localns=vars(_settings)`.
"""

from typing import Literal, TypedDict

from ..tags import Tag
from ._fonts import Font
from ._images import Picture
from ._schema import FrameName
'''
TYPES = {
    "Angle": "int",
    "FillColor": "int",
    "Flag": "bool",
    "FontRef": "Font",
    "Int": "int",
    "LanguageText": "str | tuple[str, ...]",
    "Number": "float",
    "OnOff": "bool",
    "PictureRef": "Picture",
    "Seconds": "float",
    "TagRef": "str | Tag",
    "Text": "str",
    "_BackColor": "int",
    "_OnOffNumber": "bool",
    "_Rgb": "tuple[int, int, int]",
}


def class_name(function: str) -> str:
    """Return the name of the type for *function*, such as `ScreenButtonSettings`."""
    return function.title().replace("_", "") + "Settings"


def _type(rule: Rule, choices: dict[str, str]) -> str:
    """Return the type of the values of *rule*, and add the words of an enum to *choices*."""
    if isinstance(rule, One):
        return _type(rule.rule, choices)
    if isinstance(rule, Each):
        return f"tuple[{_type(rule.rule, choices)} | None, ...]"
    if isinstance(rule, FrameChoice):
        return "FrameName"
    if isinstance(rule, Choice) and rule.enum is not None:
        name = rule.enum.__name__.lstrip("_")
        text = "Literal[" + ", ".join(f'"{word}"' for word in offered(rule.enum)) + "]"
        if choices.setdefault(name, text) != text:
            raise ValueError(f"Two enums with different words have the name {name}.")
        return name
    if isinstance(rule, Choice):
        return f"Literal[{', '.join(map(str, sorted(rule.values)))}]"
    return TYPES[type(rule).__name__]


def source() -> str:
    """Return the text of `_settings.py`."""
    choices: dict[str, str] = {}
    # The functions that have each group. A group is the part of a name before the dot.
    groups: dict[tuple[str, tuple[tuple[str, str], ...]], list[str]] = defaultdict(list)
    for function in sorted(KINDS):
        found: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for name, setting in gen_reference.accepted(function).items():
            group = name.partition(".")[0] if "." in name else ""
            found[group].append((name, _type(setting.rule, choices)))
        for group, rows in found.items():
            groups[group, tuple(rows)].append(function)

    lines = [HEAD, *(f"{name} = {choices[name]}" for name in sorted(choices)), ""]
    bases: dict[str, list[str]] = defaultdict(list)
    numbers: dict[str, int] = defaultdict(int)
    for (group, rows), functions in groups.items():
        title = group.title().replace("_", "") or class_name(functions[0])
        numbers[title] += 1
        name = f"_{title}{numbers[title] if numbers[title] > 1 else ''}"
        lines += [f'{name} = TypedDict("{name}", {{']
        lines += [f'    "{path}": {annotation},' for path, annotation in rows]
        lines += ["}, total=False)"]
        for function in functions:
            bases[function].append(name)
    for function in sorted(bases):
        lines += ["", "", f"class {class_name(function)}({', '.join(bases[function])}):"]
        lines += [f'    """The settings of `{function}`."""']
    return "\n".join(lines) + "\n"


def main() -> int:
    TARGET.write_text(source(), encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
