"""Write Python code: values, calls, `with` blocks and comments, for `pycmore.ea9._script`.

A text of an old project gets into the script only through `code`, for a string, or through `filled`, for a
comment or the docstring. Both use `printable`. So no text can start a line of its own.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from enum import IntEnum
from textwrap import indent, wrap
from typing import Any

from ._calls import When
from ._fonts import Font
from ._values import shown
from .themes import Colors

WIDTH = 100
"""The most characters of a line of the script."""
HERE = "HERE"
"""The variable for the folder of the script, so that the script works from any folder and after a move."""
BREAK, INNER = "\0", "\1"
"""Mark the places where `broken` may break the line of a call: between its arguments, and inside of one.

`printable` lets neither through.
"""


class Beside(str):
    """The name of a file in the folder of the script, such as ``line3.mgp``, or its path from there."""


def printable(text: str) -> str:
    """Return *text* with an escape such as ``\\n`` or ``\\u2028`` for each character that does not print."""
    return "".join(each if each.isprintable() else repr(each)[1:-1] for each in text)


def code(value: Any) -> str:
    """Return the Python code for *value*."""
    if isinstance(value, IntEnum):
        value = shown(value).strip("'")
    if isinstance(value, Beside):
        return f"{HERE} / {code(str(value))}"
    if isinstance(value, str):
        text = value.replace("\r\n", "\n").replace("\\", "\\\\").replace('"', '\\"')
        return f'"{printable(text)}"'
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(value) if math.isfinite(value) else f'"{value}"'  # pycmore refuses "nan".
    if isinstance(value, Font):
        styles = [f"{name}=True" for name in ("bold", "italic") if getattr(value, name)]
        return call("Font", [code(value.name), str(value.size), *styles])
    if isinstance(value, Colors):
        return call("Colors", named({"text": value.text, "back": value.back}))
    if isinstance(value, When):
        return call("when", map(code, (value.tag, value.comparison, value.value)))
    if isinstance(value, dict):
        return call("", (f"{code(key)}: {code(item)}" for key, item in value.items()), "{}")
    if isinstance(value, list):
        return call("", map(code, value), "[]")
    if isinstance(value, tuple):
        return call("", map(code, value), "()" if len(value) != 1 else ("(", ",)"))
    return printable(repr(value))


def named(options: Mapping[str, Any]) -> list[str]:
    return [f"{name}={code(value)}" for name, value in options.items()]


def call(name: str, arguments: Iterable[str], ends: str | tuple[str, str] = "()") -> str:
    """Return a call in one line. `broken` breaks it at the end, when its indent is known."""
    parts = (each.replace(BREAK, INNER) for each in arguments)
    return f"{name}{ends[0]}{f', {BREAK}'.join(parts)}{ends[1]}"


def flat(line: str) -> str:
    """Return *line* without the marks of `call`."""
    return line.replace(BREAK, "").replace(INNER, "")


def broken(line: str) -> str:
    """Return *line* without the marks of `call`. If it is longer than `WIDTH`, it gets a break at some of them."""
    if len(flat(line)) <= WIDTH or BREAK not in line:
        return flat(line)
    start = line[: len(line) - len(line.lstrip(" #"))]
    # The first parenthesis is that of the call, because its name has none.
    head, _, rest = line.partition("(")
    inside, _, end = rest.rpartition(")")
    lines, before = [f"{head}("], f"{start}    "
    for part in f"{inside},".split(BREAK):
        # An argument that is longer than a line starts on a line of its own.
        pieces = part.split(INNER) if len(before + flat(part)) > WIDTH else ["", flat(part)]
        for number, piece in enumerate(map(str.strip, pieces)):
            if not piece:
                continue
            if number and len(lines) > 1 and len(f"{lines[-1]} {piece}") <= WIDTH:
                lines[-1] += f" {piece}"
            else:
                lines.append(before + piece)
    return "\n".join([*lines, f"{start}){end}"])


def with_block(head: str, body: Iterable[str]) -> str:
    """Return a ``with`` block. *head* is its call."""
    inside = "\n".join(part for part in body if part)
    if all(line.startswith("#") for line in inside.split("\n") if line):
        inside = f"{inside}\npass".strip("\n")
    return f"with {head}:\n{indent(inside, '    ')}"


def filled(text: str, start: str = "", width: int = WIDTH) -> str:
    """Return *text* in lines of *width* that begin with *start*. A line after the first one lies below its text."""
    return "\n".join(wrap(start + printable(text), width, subsequent_indent=" " * len(start)))


def comment(text: str) -> str:
    return "\n".join(f"# {line}" for line in filled(text, width=70).split("\n"))
