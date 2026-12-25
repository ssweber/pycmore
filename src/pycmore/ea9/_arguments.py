"""What to say about an argument that a function does not have, such as ``color=`` of a `lamp`."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from difflib import get_close_matches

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


def replacement(name: str, accepted: Collection[str]) -> str:
    """Return the code to pass in place of the argument *name*, or "" if there is no good advice.

    *accepted* are the arguments that can still go into the call.
    """
    if name not in MEANT:
        return next(iter(get_close_matches(name, accepted, n=1, cutoff=0.75)), "")
    return next((code for code in MEANT[name] if code.partition("=")[0] in accepted), "")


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
    problems = []
    for advice, (*some, last) in names.items():
        what = f"{last} is not an argument"
        if some:
            what = f"{', '.join(some)} and {last} are not arguments"
        problems.append(f"{what} of {function}. {advice}")
    return problems
