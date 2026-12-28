"""What an author calls a setting: the argument for a field, and what to pass in place of an unknown argument."""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import TYPE_CHECKING

from .._common import word_list
from ._decimals import Numbers

if TYPE_CHECKING:
    from ._object import StyledObject

# Each row has the names that somebody may try, and what to pass in their place. If a row has several entries,
# the first one that the call accepts counts.
_ROWS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("unit units", ("suffix",)),
    ("min max minimum maximum range scale", ("limits=(0, 100)",)),
    ("precision places", ("decimals",)),
    ("color colour background background_color bg", ("role", "roles", "zones")),
    ("direction orientation shape", ("look",)),
    ("toggle", ('action="toggle"',)),
    ("momentary", ('action="momentary_on"',)),
    ("size font font_size fontsize text_size bold", ('font=Font("Arial", 20)',)),
    ("x y pos position left top place", ("at=(x, y, width, height)",)),
    ("text title caption heading header", ("label", "text")),
    ("value", ("values", "tag")),
    ("values", ("states",)),
    ("tag_name tagname address variable bit register nickname command", ("tag",)),
    ("state status feedback running indicator", ("lamp", "states", "tag")),
    ("options choices items", ("states", "tags")),
    ("open", ("opened",)),
    ("close shut", ("closed",)),
    ("screen target page goto link", ("to",)),
    ("path filename image icon", ("file",)),
    ("on_text text_on", ("on",)),
    ("off_text text_off", ("off",)),
    ("increment change", ("step",)),
    ("time duration period", ("minutes",)),
    ("lang", ("language",)),
    ("delay hold hold_time", ("press_delay",)),
    ("show shown show_if show_when condition enabled", ("visible",)),
    ("hide hidden hide_if hide_when disabled", ('visible=when("Fault", "==", 0)',)),
    ("access editable", ("edit=True",)),
)
MEANT: dict[str, tuple[str, ...]] = {
    name: codes for names, codes in _ROWS for name in names.split()
}


@dataclass
class Faults:
    """What is wrong with the arguments of a call, before anybody looks at their values."""

    problems: list[str] = field(default_factory=list)
    #: The arguments that the call needs and does not have, and those that a problem advises.
    missing: set[str] = field(default_factory=set)
    #: Each `Decimal` of the call.
    numbers: Numbers = field(default_factory=Numbers)


def in_build(argument: str) -> str:
    """Return a sentence with the argument that sets a field in `pycmore.screens`."""
    return f" In pycmore.screens, that is {argument}=."


def written(obj: StyledObject, path: str) -> str:
    """Return the words of the caller for the field at *path*, if they differ, or *path*."""
    if argument := obj.argument_at(path) or obj.ARGUMENTS.get(path.partition("[")[0]):
        return argument
    group, _, last = path.partition(".")
    if group != "visibility" or not (obj.visibility.bit or obj.visibility.from_when):
        return path
    return "visible" if last == "tag" else f"visible.{last}"


def replacement(name: str, accepted: Collection[str]) -> str:
    """Return the code to pass in place of the argument *name*, or "" if there is no good advice.

    *accepted* are the arguments that can still go into the call.
    """
    if name not in MEANT:
        return next(iter(get_close_matches(name, accepted, n=1, cutoff=0.75)), "")
    return next((code for code in MEANT[name] if code.partition("=")[0] in accepted), "")


OFF_NAMES = ("off", "off_text", "text_off")
"""What somebody may call the text that an object shows while its tag is off."""


def off_problem(function: str, name: str, off: object, text: object) -> str:
    """Return the problem about ``off=`` for a *function* such as `button`, which has only ``on=``.

    *name* is the argument that the caller used for the text *off*, and *text* is the first argument.
    """
    first = json.dumps(off if isinstance(off, str) else "Off", ensure_ascii=False)
    on = json.dumps(text if isinstance(text, str) else "On", ensure_ascii=False)
    return (
        f"{name}= is not an argument of {function}. The first argument is the text while the tag is off, and "
        f"on= is the text while it is on. Write {function}({first}, on={on}, ...)."
    )


def unknown_problems(
    function: str, unknown: Mapping[str, str], others: Mapping[str, Collection[str]], listing: str
) -> list[str]:
    """Return the problems about the arguments *unknown*, with the `replacement` of each.

    *others* has the arguments of every function. *listing* names those of *function*.
    """
    names: dict[str, list[str]] = {}
    for name, code in unknown.items():
        having = [other for other, arguments in others.items() if name in arguments]
        if code:
            argument, _, value = code.partition("=")
            advice = f"Pass {code}, for example." if value else f"Pass {argument}=."
            if argument == "visible":
                advice += f" It hides the {function} while its condition is false."
        elif 0 < len(having) <= 3 and name not in MEANT:
            advice = f"Only {' and '.join(having)} accept{'s' * (len(having) == 1)} it."
        else:
            advice = listing
        names.setdefault(advice, []).append(f"{name}=")
    return [
        f"{word_list(each)} {'are not arguments' if len(each) > 1 else 'is not an argument'} of {function}. "
        f"{advice}"
        for advice, each in names.items()
    ]
