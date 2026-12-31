"""Check that every function that adds an object to a screen feels the same.

Somebody who knows `button` and `lamp` must be able to guess the call of another function. The tests
find the functions in `pycmore.ea9.kinds`, so a function that you add there needs no change here.

`WORDS` has the arguments that the functions may have. A word means the same and has the same
annotation in each function. A word that is not in the table needs a decision of the person who
leads the work, so do not add one only to pass the test.
"""

from __future__ import annotations

import functools
import inspect
import itertools
import operator
import re
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from types import NoneType
from typing import Any, ClassVar, Literal, Unpack, get_args, get_origin, get_type_hints

import pytest

from pycmore.ea9 import _settings, build, project
from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._calls import KINDS, Call, Common, adds
from pycmore.ea9._convert import screen_from_record
from pycmore.ea9._draw import Face, text_lines
from pycmore.ea9._fonts import Font, _font_map, _read_list
from pycmore.ea9._images import Picture, data_address, decode_picture, parse_images
from pycmore.ea9._micro import IN_PARTS, TYPES
from pycmore.ea9._object import (
    Caption,
    Label,
    ProjectContents,
    StyledObject,
    colored,
    get_field,
    with_fields,
)
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN
from pycmore.ea9._records import parse_project
from pycmore.ea9._schema import (
    DISCRETE,
    END,
    FRAME_TYPE,
    LABEL,
    NAME,
    OFF,
    ON,
    VISIBILITY,
    ActionName,
    Choice,
    Condition,
    Each,
    Press,
    Prop,
    TagRef,
    tag_row,
)
from pycmore.ea9._values import shown
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    when,
)
from pycmore.ea9.kinds import CLASSES, FUNCTIONS
from pycmore.ea9.kinds.trends import LineTrendGraph
from pycmore.ea9.objects import NumericDisplay, Screen, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Device, Tag, TagDataType

from .ea9_reports import cut_texts, report
from .test_ea9_images import png

THEMES = {
    "light": PLANT_LIGHT.with_fonts(),
    "plain": PLANT_LIGHT_PLAIN_BUTTONS.with_fonts(),
    "dark": PLANT_DARK.with_fonts(),
    "classic": CLASSIC.with_fonts(),
    "material": MATERIAL_LIGHT.with_fonts(),
}
LONG = "x" * 501 + "°"  # A QR code can hold 501 letters, but no degree sign.
SCREENS = frozenset(range(1, 100))
_FOLDER = tempfile.TemporaryDirectory(prefix="pycmore-")  # Python deletes it at the end.


def _picture(name: str, color: tuple[int, int, int]) -> str:
    """Write a picture of 64 x 48 pixels and return its path."""
    path = Path(_FOLDER.name) / name
    path.write_bytes(png(64, 48, 8, 2, (b"\0" + bytes(color) * 64) * 48))
    return str(path)


PICTURES = (_picture("pump.png", (0, 128, 0)), _picture("tank.png", (0, 0, 128)))
POSITIONAL = {"text", "label", "file"}

# The functions whose object shows the texts of *on* and *off* side by side. Its picture points at
# one of them. The test file of the type checks which text is at which position.
SHOWS_BOTH_TEXTS = {"switch", "selector"}


# The words that a function can require. Any other argument needs a default.
REQUIRED = {"label", "text", "file", "tag", "tags", "states", "to", "limits"}
REQUIRED |= {"step", "values", "language", "sheet", "recipes"}
# `button` has a default for `action`. For `system_button`, no action is more usual than the others.
REQUIRED |= {"action"}
# The words that only a form can require. Without a form they need a default.
IN_A_FORM = {"on", "off", "opened", "closed", "lamp", "look", "values_from"}


@dataclass(frozen=True)
class Word:
    """An argument: two good values for each annotation that it can have, and two bad values.

    An annotation is without None. The two good values must give two different objects. The first
    bad value has a wrong type.
    """

    good: dict[Any, tuple[Any, Any]]
    bad: tuple[Any, Any]


WORDS = {
    # What the operator reads on the object or above it, or the picture that the operator sees. Only
    # these can be positional.
    "text": Word({str: ("Start", "Stop")}, (None, LONG)),
    "label": Word({str: ("Speed", "Flow")}, (None, LONG)),
    "file": Word({str | Path: PICTURES}, (5, "no such file.png")),
    # The tag that the object shows or changes, the bit that lights a button instead, and several tags.
    "tag": Word({object: ("The tag", "Another tag")}, (5, "")),
    "lamp": Word({object: ("The lamp", "Another lamp")}, (5, "")),
    # The tags of the two limit switches of a valve.
    "opened": Word({object: ("Opened", "Other opened")}, (5, "")),
    "closed": Word({object: ("Closed", "Other closed")}, (5, "")),
    # A mapping gives each tag its text.
    "tags": Word(
        {
            Sequence[object]: (("The tag",), ("The tag", "Other")),
            Mapping[Any, str]: ({"A": "Hand", "B": "Auto"}, {"A": "Hand", "C": "Off"}),
            Sequence[object] | Mapping[Any, str]: (("The tag",), {"The tag": "Hand"}),
        },
        (5, ()),
    ),
    # What the object shows in each state of a bit, and for each value of a number: its text, or for a
    # picture its file.
    "on": Word({str: ("ON", "OPEN"), str | Path: PICTURES}, (5, LONG)),
    "off": Word({str: ("OFF", "SHUT"), str | Path: PICTURES}, (5, "a\tb")),
    "states": Word(
        {
            Mapping[int, str]: ({1: "Hand", 2: "Auto"}, {1: "Hand", 2: "Off", 4: "Auto"}),
            Mapping[int, str | Path]: (dict(enumerate(PICTURES)), {0: PICTURES[1]}),
        },
        (5, {}),
    ),
    # The screen that a press shows, or several: a number or a title. `_add` has a screen "Test".
    "to": Word(
        {int | str: (2, "Test"), Sequence[int | str]: ((2,), ("Test", 2))}, (1.5, "No such title")
    ),
    # `check_roles` passes each role of the type.
    "role": Word({str: (None, None)}, (5, "no such role")),
    # The role of some of the numbers of `states`.
    "roles": Word({Mapping[int, str]: ({1: "warning"}, {2: "danger"})}, (5, {1: "no such role"})),
    "action": Word(
        {
            ActionName: ("toggle", "set_on"),
            Literal["screen_off", "hour_up", "hour_down"]: ("screen_off", "hour_up"),
        },
        (7, "TOGGLE"),
    ),
    # A number: its lowest and highest value, how it is written, and how much one press changes it.
    "limits": Word({tuple[float | Decimal, float | Decimal]: ((0, 100), (0, 50))}, (5, (5, 5))),
    "digits": Word({int: (4, 3)}, (1.5, 12)),
    # With the limits above, 2 needs a number that a BCD_int_16 tag cannot hold.
    "decimals": Word({int: (1, 0)}, ("1", -1)),
    "suffix": Word({str: ("rpm", "bar")}, (5, "x" * 9)),
    "step": Word({float | Decimal: (1, 5)}, ("a", 0)),
    # Parts of `limits` for each role, one or several.
    "zones": Word(
        {
            Mapping[str, tuple[float, float] | tuple[tuple[float, float], ...]]: (
                {"warning": (80, 100)},
                {"warning": ((0, 10), (80, 100))},
            )
        },
        (5, {"no such role": (0, 1)}),
    ),
    # What a press writes to each of several tags.
    "values": Word({Mapping[Any, float | Decimal | bool | str]: ({"A": 1}, {"B": 1})}, (5, {})),
    # The tag whose value a press writes to each of several tags.
    "values_from": Word({Mapping[Any, object]: ({"A": "S"}, {"A": "S", "B": "R"})}, (5, {})),
    # The name of a table in C-more, the values of each of its rows, and whether an operator can
    # change them.
    "sheet": Word({str: ("Drinks", "Juices")}, (5, "a/b")),
    "recipes": Word(
        {
            Mapping[str, Mapping[Any, float | Decimal | bool | str]]: (
                {"Cola": {"A": 1}},
                {"Cola": {"A": 1}, "Water": {"A": 2}},
            )
        },
        (5, {}),
    ),
    "edit": Word({bool: (True, False)}, (1, None)),
    # The time that a trend shows.
    "minutes": Word({float: (1, 60)}, ("a", 0)),
    # Past alarms, or the active ones.
    "history": Word({bool: (True, False)}, (1, None)),
    # The number of characters of the longest text that a tag will hold.
    "longest_text": Word({int: (8, 12)}, ("a", 0)),
    # How C-more draws the object. Each function has its own words, and `_values` returns two.
    "look": Word({}, (5.5, "no such look")),
    # The seconds of a press before the object reacts.
    "press_delay": Word({float: (0.5, 10)}, (True, 10.5)),
    # The number of a language of the project.
    "language": Word({int: (1, 2)}, ("a", 10)),
}
COMMON_BAD = {
    "width": ("a", 0),
    "height": ("a", 0),
    "grow": ("a", -1),
    "at": (5, (0, 0, 0, 0)),
    "horizontal": (5, "middle"),
    "vertical": (5, "middle"),
    "on_top": (None, 2),
    "name": (5, "n" * 41),
    "visible": (5, ""),
    "settings": ("a", 5),
    "style": (5, "simple"),
    "font": (5, Font("DSEG7 Classic", 24)),
}


def _parameters(function: str) -> list[inspect.Parameter]:
    """Return the arguments of *function* that not every function has."""
    parameters = inspect.signature(KINDS[function].function).parameters.values()
    return [p for p in parameters if p.kind is not p.VAR_KEYWORD]


def _hints(function: str) -> dict[str, Any]:
    """Return the types of the arguments. The types of `settings=` are not there at run time."""
    return get_type_hints(KINDS[function].function, localns=vars(_settings))


def _annotation(function: str, parameter: inspect.Parameter) -> Any:
    """Return the annotation of *parameter*, without the None of a default that is None."""
    annotation = _hints(function)[parameter.name]
    if parameter.default is None and NoneType in get_args(annotation):
        items = [item for item in get_args(annotation) if item is not NoneType]
        annotation = functools.reduce(operator.or_, items)
    return annotation


def _values(function: str, parameter: inspect.Parameter) -> tuple[Any, Any]:
    """Return two good values of *parameter*. Those of ``look=`` are the first two words of its type."""
    annotation = _annotation(function, parameter)
    if parameter.name == "look" and get_origin(annotation) is Literal:
        first, second, *_ = get_args(annotation)
        return first, second
    return WORDS[parameter.name].good[annotation]


# With these values, the functions add another type of object. So the tests call them with those too.
OTHER_TYPE: dict[str, dict[str, Any]] = {
    "button": {"lamp": "The lamp"},
    "clock": {"look": "analog"},
    "system_button": {"action": "hour_up"},
}
# The functions whose call needs one of these arguments, and can also have both.
ANY_OF = {"recipe_button": (("values",), ("values_from",))}
# The arguments that only one form accepts, with the number of that form. `_accepted` finds those that a form
# needs in `Kind.forms`.
ONLY_IN = {
    ("button", "lamp"): 1,
    ("system_button", "look"): 0,
    ("text_display", "longest_text"): 0,
    ("text_display", "roles"): 2,
}


def _forms(function: str) -> tuple[tuple[str, ...], ...]:
    """Return the groups of arguments of which each call needs one. Most functions have none."""
    other = OTHER_TYPE.get(function)
    alone = ((), tuple(other)) if other else ((),)
    return KINDS[function].forms or ANY_OF.get(function) or alone


# Each form of each function, by its name in the tests: the function and the number of the form.
EACH_FORM = {
    f"{function}-{'+'.join(form)}" if form else function: (function, n)
    for function in FUNCTIONS
    for n, form in enumerate(_forms(function))
}
# The settings without which a call is an error on a C-more Micro.
NEEDED_ON_MICRO: dict[str, dict[str, Any]] = {
    "screen_list": {"object_type": "popup", "content.text": "Screens"}
}
# The shortest calls of each function.
SHORTEST = [pytest.param(*each, id=name) for name, each in EACH_FORM.items()]


def _good(function: str, form: int = 0) -> dict[str, Any]:
    """Return the arguments that *function* needs, with those of its form number *form*."""
    good = {
        p.name: _values(function, p)[0]
        for p in _parameters(function)
        if p.default is p.empty or p.name in _forms(function)[form]
    }
    return good | OTHER_TYPE.get(function, {}) if form else good


def _accepted(function: str, form: int) -> list[inspect.Parameter]:
    """Return the arguments of *function* without those that only its other forms have."""
    others = {name for (f, name), n in ONLY_IN.items() if f == function and n != form}
    if forms := KINDS[function].forms or ANY_OF.get(function):
        others |= {name for each in forms for name in each} - set(forms[form])
    return [p for p in _parameters(function) if p.name not in others]


def _type(function: str, form: int) -> type[StyledObject]:
    """Return the type of the object that *function* adds in its form number *form*."""
    return type(_add(function, _good(function, form)))


def _add(
    function: str, arguments: dict[str, Any], theme: str = "light", tags: list[Tag] | None = None
) -> Any:
    """Return the object of a screen that only *function* fills."""
    adds = KINDS[function].function
    positional = [p.name for p in _parameters(function) if p.kind is not p.KEYWORD_ONLY]
    first = [arguments[name] for name in positional if name in arguments]
    rest = {k: v for k, v in arguments.items() if k not in positional}
    with build.Panel(PANEL_7IN, THEMES[theme], tags=tags) as hmi:
        with build.Screen(1, "Test", title_bar=False):
            adds(*first, **rest)  # The call.
    ((_, obj),) = [screen.objects for screen in hmi.screens]
    return obj


def _call_line() -> int:
    lines, first = inspect.getsourcelines(_add)
    return next(n for n, line in enumerate(lines, first) if line.endswith("# The call.\n"))


def _tags(obj: StyledObject) -> list[Tag]:
    """Return a tag of a type that fits for each tag that *obj* names."""
    types: dict[str, frozenset[TagDataType]] = {}
    for _, name, accepted in obj.used_tags():
        types[name] = types.get(name, accepted.types) & accepted.types
    text, real = TagDataType.ASCII_STRING, TagDataType.FLOATING_PT_32
    if isinstance(obj, LineTrendGraph) and obj.decimals is not None:
        # Only a tag of this type can have decimals in a trend.
        types = {name: fitting & {real} or fitting for name, fitting in types.items()}
    return [
        Tag(name, kind, data_count=12 if kind == text else 1)
        for name, kind in ((name, min(fitting)) for name, fitting in types.items())
    ]


def _fitted(obj: Any, tags: list[Tag]) -> Any:
    """Return *obj* as `write_ea9` writes it. A type can set a field that depends on its tag."""
    return obj.fitted(ProjectContents({tag.tag_name: tag for tag in tags}, SCREENS))


def _screens(obj: Any) -> list[Screen]:
    """Return a screen with *obj*, and a second one that it can refer to."""
    return [Screen(1, "Test", (obj,)), Screen(2, "Other")]


def _written(path: Path, screens: list[Screen], tags: list[Tag]) -> list[Any]:
    """Return the objects of the project that `write_ea9` writes."""
    write_ea9(path, screens, tags)
    file = parse_project(path.read_bytes())
    first, images = file.sections[0], file.sections[3]
    assert first is not None and images is not None
    maps: dict[str, Any] = {
        "tags": {tag.tag_name: n for n, tag in enumerate(tags, 1)},
        "fonts": _font_map(_read_list(first)[0]),
        "pictures": {item.picture(): item.number for item in parse_images(images).pictures},
    }
    return [obj for record in file.screens for obj in screen_from_record(record, **maps).objects]


_base = functools.cache(project._base)


@pytest.fixture
def without_jet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let `write_ea9` leave the tags out of the database, so that it needs no Windows.

    It then reads its base project only once for all tests.
    """
    monkeypatch.setattr(project, "_base", _base)
    monkeypatch.setattr(project, "_system_tags", dict)
    monkeypatch.setattr(project, "_add_tags", lambda section, *_: section)


def test_the_functions_of_the_catalog_are_found() -> None:
    known = {"button", "lamp", "numeric_display", "numeric_entry", "screen_button", "text"}
    assert set(FUNCTIONS) >= known
    assert set(FUNCTIONS) <= set(build.__all__)


def check_signature(function: str) -> None:
    """Check that the arguments of *function* are words that all functions share."""
    hints = _hints(function)
    parameters = _parameters(function)

    assert re.fullmatch(r"[a-z]+(_[a-z]+)*", function)
    assert inspect.getdoc(KINDS[function].function)
    positional = [p for p in parameters if p.kind is not p.KEYWORD_ONLY]
    assert len(positional) <= 1, "Only what the operator sees first is positional."
    assert {p.name for p in positional} <= POSITIONAL
    # A label is the first argument, or an option of an object that shows a text of its own.
    others = {p.name for p in parameters if p not in positional and p.default is p.empty}
    assert not POSITIONAL & others
    in_forms = {name for form in _forms(function) for name in form}
    if function in OTHER_TYPE:
        # Each call needs the `action` of `system_button`, so it has no default.
        in_forms -= {p.name for p in parameters if p.default is p.empty}
    for p in parameters:
        assert p.name in WORDS, f"{p.name} is not a word that all functions share."
        assert len(_values(function, p)) == 2, p.name
        if p.name in in_forms:
            assert p.default is None, "An argument of a form needs the default None."
        if p.name in in_forms or p.default is p.empty:
            words = REQUIRED | (IN_A_FORM if p.name in in_forms else set())
            assert p.name in words, f"{p.name} needs a default that works."
    # Every function gets the same common arguments, and none has a default of its own.
    (rest,) = [name for name in hints if name not in {p.name for p in parameters} | {"return"}]
    # A type checker then knows the settings of the function.
    (common,) = get_args(hints[rest])
    assert get_origin(common) is Common
    settings = getattr(_settings, function.title().replace("_", "") + "Settings", Any)
    assert get_args(common) == (settings,)
    assert not {p.name for p in parameters} & set(Common.__annotations__)


# A role of the type that another function uses.
OF_ANOTHER = {("lamp", "reading")}


def check_roles(function: str, theme: str, form: int = 0) -> None:
    """Check that each role of the type has a look in *theme*, and that ``role=`` gives it."""
    good = _good(function, form)
    plain = _add(function, good, theme)
    # The colors of the caller win over those of a role, so the object must not have any yet.
    plain = with_fields(plain, dict.fromkeys(plain.look(THEMES[theme], plain.ROLES[0])))
    for role in plain.ROLES:
        look = plain.look(THEMES[theme], role)
        with_fields(plain, look)  # Each value must fit its field.
        if (function, role) in OF_ANOTHER:
            with pytest.raises(LayoutError, match=f"role is '{role}'. Pass one of "):
                _add(function, good | {"role": role}, theme)
        elif any(p.name == "role" for p in _parameters(function)):
            obj = _add(function, good | {"role": role}, theme)
            assert {path: get_field(obj, path) for path in look} == look, role
    if {"secondary", "stop"} <= set(plain.ROLES):
        assert len({str(plain.look(THEMES[theme], role)) for role in ("secondary", "stop")}) == 2


def check_effect(function: str, argument: str, folder: Path, form: int = 0) -> None:
    """Check that two good values of *argument* work and give two different objects."""
    (parameter,) = [p for p in _parameters(function) if p.name == argument]
    found = []
    for value in _values(function, parameter):
        obj = _add(function, _good(function, form) | {argument: value})
        tags = _tags(obj)
        assert _written(folder / "a.eap9", _screens(obj), tags) == [_fitted(obj, tags)]
        # The name and `added_by` come from the text, so they do not count. `vars` also has a field
        # that only the checks of `write_ea9` use, and that `==` leaves out.
        found.append(vars(replace(obj, name="X", added_by=None)))
    assert found[0] != found[1], f"{argument} has no effect."


def _displayed(obj: StyledObject, state: str) -> set[str]:
    """Return the texts of the preview and the addresses of its pictures."""
    svg = to_svg(Screen(1, "Test", (obj,)), PANEL_7IN, state=state)
    return {*re.findall(r"<text[^>]*>([^<]*)</text>", svg), *re.findall('href="([^"]*)"', svg)}


def _held(value: str) -> str | Picture:
    """Return what an object has for *value* of an argument: the text, or the picture of a file."""
    return decode_picture(Path(value).read_bytes()) if value in PICTURES else value


def _seen(value: str) -> str:
    """Return what `_displayed` has for *value* of an argument."""
    held = _held(value)
    return data_address(held) if isinstance(held, Picture) else held


def check_text(function: str, form: int) -> None:
    """Check that the operator sees the first argument, and the text of each state of a bit."""
    arguments = _good(function, form)
    obj = _add(function, arguments)
    for word in POSITIONAL & arguments.keys():
        assert _seen(arguments[word]) in _displayed(obj, "off"), (
            f"The preview does not show {word}."
        )
    other_forms = {name for group in _forms(function) for name in group} - arguments.keys()
    states = [p for p in _parameters(function) if p.name in {"on", "off"} - other_forms]
    for state, annotation in ((p.name, _annotation(function, p)) for p in states):
        value = WORDS[state].good[annotation][1]
        obj = _add(function, arguments | {state: value})
        shown = [name for name in ("off", "on") if _seen(value) in _displayed(obj, name)]
        expected = ["off", "on"] if function in SHOWS_BOTH_TEXTS else [state]
        assert shown == expected, f"The text of {state} shows in the states {shown}."


def check_tags(function: str, form: int) -> None:
    """Check that the object has the tags of the caller and no other, and the texts of a mapping."""
    arguments = _good(function, form)
    obj = _add(function, arguments)
    expected = {
        arguments[word] for word in ("tag", "lamp", "opened", "closed") if word in arguments
    }
    for word in ("tags", "values", "values_from"):
        expected |= set(arguments.get(word, ()))
    expected |= set(arguments.get("values_from", {}).values())
    for values in arguments.get("recipes", {}).values():
        expected |= set(values)
    assert {name for _, name, _ in obj.used_tags()} == expected
    held = {value for _, _, value in obj.items() if isinstance(value, str | Picture)}
    for word in ("tags", "states"):
        if isinstance(mapping := arguments.get(word), Mapping):
            wanted = {_held(value) for value in mapping.values()}
            assert wanted <= held, f"The object does not have the texts or pictures of {word}."


@pytest.mark.parametrize("function", FUNCTIONS)
def test_the_signature_has_only_shared_words(function: str) -> None:
    check_signature(function)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(("function", "form"), SHORTEST)
@pytest.mark.filterwarnings("ignore:.* has lamp=")
def test_each_role_has_a_look(function: str, form: int, theme: str) -> None:
    check_roles(function, theme, form)


@pytest.mark.parametrize(
    ("function", "form", "argument"),
    [
        pytest.param(function, form, p.name, id=f"{name}-{p.name}")
        for name, (function, form) in EACH_FORM.items()
        for p in _accepted(function, form)
        if p.name != "role"
    ],
)
@pytest.mark.filterwarnings("ignore:.* has lamp=")
def test_each_argument_has_an_effect(
    function: str, form: int, argument: str, tmp_path: Path, without_jet: None
) -> None:
    check_effect(function, argument, tmp_path, form)


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_the_operator_sees_the_texts(function: str, form: int) -> None:
    check_text(function, form)


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_the_object_has_the_tags_of_the_caller(function: str, form: int) -> None:
    check_tags(function, form)


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_the_written_object_knows_each_tag_as_the_panel_does(function: str, form: int) -> None:
    good = _good(function, form)
    bare = [*_tags(_add(function, good)), Tag("Shown", TagDataType.DISCRETE)]
    tags = [replace(tag, address=f"DS{n}", device=Device("click")) for n, tag in enumerate(bare, 1)]
    obj = replace(_add(function, good, tags=tags), known_tags={tag.tag_name: tag for tag in tags})
    assert _fitted(obj, tags).known_tags == obj.known_tags


def _written_tags(function: str, form: int) -> set[str]:
    """Return the tags of `_good` that an operator changes with the object."""
    # An operator also moves a slider, and cannot change the tags of a trend.
    if not {"slider": True, "trend": False}.get(function, KINDS[function].cls.PRESSABLE):
        return set()
    arguments = _good(function, form)
    written = {arguments["tag"]} if "tag" in arguments else set()
    for word in ("tags", "values", "values_from"):
        written |= set(arguments.get(word, ()))
    for values in arguments.get("recipes", {}).values():
        written |= set(values)
    return written


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_a_tag_that_an_object_writes_has_no_read_only_address(function: str, form: int) -> None:
    arguments = _good(function, form)
    tags = [
        replace(tag, address=f"X{n:03}", device=Device("click", "A"))
        for n, tag in enumerate(_tags(_add(function, arguments)), 1)
    ]
    errors = report(lambda: _add(function, arguments, tags=tags)).errors

    text = r"(?:is|has) '([^']+)'\. The address X[0-9]+ is read-only in C-more\. Pass another tag\."
    assert set(re.findall(text, "\n".join(errors))) == _written_tags(function, form)


# The operator chooses which bit turns on. So the button for one of them cannot be a Stop.
CHOOSES_A_BIT = {"selector"}


def check_press(function: str, form: int) -> None:
    """Check that the object says what a press writes, and that ``role=`` offers ``stop`` for it."""
    obj = _add(function, _good(function, form))
    effect = obj.press_effect()
    assert set(effect) == _written_tags(function, form), "Set `writes` of the `TagRef`."
    for path, name, types in obj.used_tags():
        if obj.writes(path) and types.types == DISCRETE.types and function not in CHOOSES_A_BIT:
            assert effect[name] is not Press.ANY, "Say in `press_effect` what a press writes."
    if effect and Press.ANY not in effect.values():
        assert "stop" in obj.ROLES
        assert any(p.name == "role" for p in _parameters(function))


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_an_object_says_what_a_press_writes(function: str, form: int) -> None:
    check_press(function, form)


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_a_number_in_place_of_a_word_is_an_error(function: str, form: int) -> None:
    kind = KINDS[function]
    values: list[tuple[dict[str, Any], str]] = []
    for name, setting in kind.settings(_type(function, form)).items():
        rule = setting.rule
        if isinstance(each := rule.rule if isinstance(rule, Each) else rule, Choice) and each.enum:
            member = next(iter(each.enum))
            number = (int(member),) if type(rule) is Each else int(member)
            values.append(({"settings": {name: number}}, shown(member)))
            if name in kind.arguments:
                values.append(({name: number}, shown(member)))
    if "action" in kind.arguments and function != "system_button":  # It has no enum.
        values.append(({"action": 3}, "'set_on'"))
    for argument, word in values:
        with pytest.raises(LayoutError) as caught:
            _add(function, _good(function, form) | argument)
        text = str(caught.value)
        # An argument can decide the setting, and then the error names the argument.
        refused = "decides. Use " in text or "A switch always toggles" in text
        refused |= "A text_display is always a rectangle" in text
        refused |= (
            "Only a bar on a C-more Micro has a target line." in text
        )  # `_add` builds for a CM5.
        refused |= "Pass edit=True instead." in text  # The next run would refuse the word too.
        assert f"Pass the word {word}." in text or refused, text


# What a call only suggests. These settings have no argument, and the call chooses what is most useful with
# the value of the other argument.
SUGGESTED = {
    ("alarm_list", "history"): {"columns.confirmed", "columns.deactivated", "sort.order"},
    ("recipe_table_button", "recipes"): {"sheet_rows"},
    ("screen_button", "to"): {"content.text_color", "content.back_color"},
    ("selector", "states"): {"on_texts"},
    ("selector", "tags"): {"on_texts"},
    ("trend", "tag"): {"line_names"},
    ("trend", "tags"): {"line_names"},
    ("trend", "minutes"): {"stored_points", "time_format"},
}


@pytest.mark.parametrize(("function", "form"), SHORTEST)
@pytest.mark.filterwarnings("ignore:.* has lamp=")
def test_a_setting_cannot_contradict_an_argument(function: str, form: int) -> None:
    """Pass one value of each argument, and what another value of it sets as a setting."""
    kind = KINDS[function]
    # A setting may replace a color of a role.
    good = _good(function, form)
    for p in (p for p in _accepted(function, form) if p.name not in ("role", "roles")):
        added = [(value, _add(function, good | {p.name: value})) for value in _values(function, p)]
        for (value, obj), (_, other) in itertools.permutations(added, 2):
            if type(obj) is not type(other):
                assert p.name in OTHER_TYPE[function]
                continue
            for name, setting in kind.settings(type(obj)).items():
                if not setting.props:
                    continue
                path = setting.props[-1].path
                held = get_field(other, path)
                if held is None or held == get_field(obj, path):
                    continue
                try:
                    found = _add(function, good | {p.name: value, "settings": {name: held}})
                except LayoutError:
                    continue
                assert name in SUGGESTED.get((function, p.name), ()), (p.name, value, name, held)
                assert get_field(found, path) == held


# The start of a name, if it is not the one of the function.
OTHER_PREFIX = {"IndicatorButton": "LB"}
# The standard size of an object, if it is not the one of the function.
OTHER_SIZE = {"AnalogClock": (160, 184)}


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_the_standard_size_and_the_name(function: str, form: int) -> None:
    kind, arguments = KINDS[function], _good(function, form)

    assert all(side is None or side >= 1 for side in kind.size)
    obj = _add(function, arguments)
    prefix = OTHER_PREFIX.get(type(obj).__name__, kind.prefix)
    assert re.fullmatch(r"[A-Z]{2,3}", prefix)
    assert [*(k.prefix for k in KINDS.values()), *OTHER_PREFIX.values()].count(prefix) == 1
    assert obj.name.partition("_")[0] == prefix
    tags = [arguments[word] for word in ("tag", "opened") if word in arguments]
    tags += arguments.get("tags", ())
    words = [arguments[word] for word in ("text", "label") if word in arguments]
    if named := tags or words:
        assert obj.name == f"{prefix}_{re.sub('[^A-Za-z0-9]+', '_', named[0])}"


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_the_shortest_call_works(
    function: str, form: int, theme: str, tmp_path: Path, without_jet: None
) -> None:
    obj = _add(function, _good(function, form), theme)

    assert CLASSES[type(obj).__name__] is type(obj)
    width, height = OTHER_SIZE.get(type(obj).__name__, KINDS[function].size)
    # The object fills a side that has no standard size. The screen has a padding of 16. A call with
    # several buttons can be larger than the standard size.
    assert obj.rect.width >= (width or 768) and obj.rect.height >= (height or 448)
    # The object has the look of its default role, or of one of its roles if it has no argument for
    # it.
    defaults = [p.default for p in _parameters(function) if p.name == "role" and p.default]
    roles = defaults or obj.ROLES
    looks = [obj.look(THEMES[theme], role) for role in roles]
    assert any(all(get_field(obj, p) == v for p, v in look.items()) for look in looks)
    for state in ("off", "on"):
        svg = to_svg(Screen(1, "Test", (obj,)), PANEL_7IN, state=state)
        assert 'stroke="#ff0000"' not in svg, "A text does not fit the standard size."
        assert "Not shown" not in svg and "Nothing to show" not in svg
    tags = _tags(obj)
    assert _written(tmp_path / "a.eap9", _screens(obj), tags) == [_fitted(obj, tags)]


CUT_TEXT = "Unconfirmed alarms of the raw water station"
NINE = ("Go", *(CUT_TEXT[:40],) * 8)
BIG = Font("Arial", 24, bold=True)


def _looks(function: str, form: int) -> list[dict[str, Any]]:
    """Return settings for each style of the object, for each of its fonts and for a second language."""
    names = KINDS[function].settings(_type(function, form))
    good = _good(function, form)
    looks: list[dict[str, Any]] = [
        {name: value}
        for name in ("look", "object_style", "object_type")
        if name in names and name not in good
        if isinstance(rule := names[name].rule, Choice) and rule.enum
        for value in rule.enum
    ]
    looks = [{}, *looks]
    if "content.text" in names:
        looks += [look | {"content.text": text} for look in looks for text in (CUT_TEXT[:40], NINE)]
    if "label" in names:
        looks.append({"label": NINE})
    return looks + [{name: BIG} for name in names if name.endswith(".font")]


# These three have no small sizes.
LARGE_ONLY = {"bar", "gauge", "slider"}


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_the_red_marks_of_the_preview_and_the_warnings_agree(function: str, form: int) -> None:
    """Try many looks and sizes. Every object with a red mark has a warning, and no other object has one."""
    large = {"label_font": BIG, "button_font": BIG, "value_font": BIG, "note_font": BIG}
    raised, thick = replace(PLANT_LIGHT, frame="raised"), replace(PLANT_LIGHT, **large)
    small = [] if function in LARGE_ONLY else [(40, 40), (70, 160), (160, 70)]
    sizes = [
        dict(zip(("width", "height"), size, strict=False)) for size in ((), *small, (300, 200))
    ]
    good = _good(function, form)
    if "label" in good:
        good["label"] = "The raw water pump of the north station"
    names = [p.name for p in _parameters(function) if p.kind is not p.KEYWORD_ONLY]
    first = [good.pop(name) for name in names if name in good]
    all_looks = _looks(function, form)
    compared = cut = translated = 0
    for size, theme in ((PANEL_7IN, raised), (PANEL_4IN, thick), (PANEL_EA3_4IN, thick)):
        if size.micro and _type(function, form).__name__ not in {*TYPES, *IN_PARTS}:
            continue
        for look, rect in itertools.product(all_looks, sizes):
            screens: list[Screen] = []

            def fill(
                size: Any = size, theme: Any = theme, look: Any = look, rect: Any = rect
            ) -> None:
                with build.Panel(size, theme) as hmi, build.Screen(1, "Test", title_bar=False):
                    KINDS[function].function(*first, **good, **rect, settings=look)
                screens.extend(hmi.screens)  # noqa: B023

            found = cut_texts(screens, size, report(fill).warnings)
            compared, cut = compared + len(screens), cut + len(found)
            if look.get("label") == NINE and screens:
                assert all("In language 2, " in text for text in found.values())
                translated += len(found)
    assert compared
    assert cut or function in ("box", "circle", "line", "picture", "picture_button")
    looks = [look for look in all_looks if "label" in look]
    assert translated or not looks or "label" in good or "label" in names


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has Jet.")
def test_a_project_with_every_function_has_its_tags(tmp_path: Path) -> None:
    objects = [
        _add(function, _good(function, form) | {"visible": f"Shown {function}"})
        for function in FUNCTIONS
        for form in range(len(_forms(function)))
    ]
    renamed = [_add(f, _good(f) | {"name": f"N {n}"}) for n, f in enumerate(FUNCTIONS)]
    # Each object has its own tag of a type that fits.
    tags: dict[str, Tag] = {}
    screens = []
    for n, obj in enumerate([*objects, *renamed], 1):
        names = {tag.tag_name: f"{n} {tag.tag_name}" for tag in _tags(obj)}
        changed: dict[str, Any] = {}
        for prop in obj.SETTINGS:
            value = get_field(obj, prop.path)
            if isinstance(prop.rule, TagRef) and value is not None:
                changed[prop.path] = names[value]
            elif isinstance(prop.rule, Each) and isinstance(prop.rule.rule, TagRef) and value:
                changed[prop.path] = tuple(None if name is None else names[name] for name in value)
        obj = with_fields(obj, changed)
        tags |= {tag.tag_name: tag for tag in _tags(obj)}
        screens.append(Screen(n, "Test", (obj,)))

    whole = list(tags.values())
    written = _written(tmp_path / "a.eap9", screens, whole)

    assert written == [_fitted(obj, whole) for screen in screens for obj in screen.objects]


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_an_object_shows_while_a_condition_is_true(
    function: str, form: int, tmp_path: Path, without_jet: None
) -> None:
    good = _good(function, form)
    bit = _add(function, good | {"visible": "Shown"})
    number = _add(function, good | {"visible": when("Step", ">=", 3)})

    assert bit.visibility == Visibility(True, "Shown", Condition.EQUAL, 1)
    assert number.visibility == Visibility(True, "Step", Condition.GREATER_OR_EQUAL, 3)
    tags = [t for t in _tags(number) if t.tag_name != "Step"]
    screens = _screens(number)
    whole = [*tags, Tag("Step", TagDataType.SIGNED_INT_16)]
    assert _written(tmp_path / "a.eap9", screens, whole) == [_fitted(number, whole)]
    with pytest.raises(ValueError, match="visible is 'Step', a tag of the type Floating"):
        write_ea9(tmp_path / "b.eap9", screens, [*tags, Tag("Step", TagDataType.FLOATING_PT_32)])


@pytest.mark.parametrize(("function", "form"), SHORTEST)
def test_settings_set_a_field_that_no_argument_sets(function: str, form: int) -> None:
    settings = {"locked": True, "description": "a\nb"}
    obj = _add(function, _good(function, form) | {"settings": settings})

    assert (obj.locked, obj.description) == (True, "a\r\nb")


def _optional(function: str) -> list[inspect.Parameter]:
    """Return the arguments of *function* that have a default."""
    return [p for p in _parameters(function) if p.default is not p.empty]


def _bad_arguments() -> list[Any]:
    cases = []
    for name, (function, form) in EACH_FORM.items():
        words = {p.name: WORDS[p.name].bad for p in _accepted(function, form) if p.name in WORDS}
        if "label" in {p.name for p in _optional(function)}:
            words["label"] = (5, LONG)  # None is no label.
        for argument, values in (words | COMMON_BAD).items():
            for kind, value in zip(("type", "value"), values, strict=True):
                case = f"{name}-{argument}-{kind}"
                cases.append(pytest.param(function, form, argument, value, id=case))
    return cases


def test_every_common_argument_has_bad_values() -> None:
    assert set(COMMON_BAD) == set(Common.__annotations__)


@pytest.mark.parametrize(("function", "form", "argument", "value"), _bad_arguments())
@pytest.mark.filterwarnings("ignore:.*(horizontal|vertical)=")
def test_a_bad_argument_is_named_with_the_line_of_the_call(
    function: str, form: int, argument: str, value: Any
) -> None:
    with pytest.raises(LayoutError) as caught:
        _add(function, _good(function, form) | {argument: value})

    named = re.compile(rf"\b{argument}(\.\w+)?( is |=)")
    where = f"{__file__}:{_call_line()}"
    problems = caught.value.problems
    assert any(named.search(p) and where in p for p in problems), problems


@pytest.mark.parametrize("name", CLASSES)
def test_each_class_describes_its_type(name: str) -> None:
    cls = CLASSES[name]

    assert cls.__name__ == name
    assert cls.SETTINGS[0] is NAME[0]
    assert cls.ROLES
    paths = {prop.path for prop in cls.SETTINGS}
    assert {path for path in cls.NO_LOOK if isinstance(path, str)} | cls.DRAWN <= paths
    # `EXTRA_NAMES`, `REFUSED_EXTRA` and the IDs of `NO_LOOK` name settings, not misspelled ones.
    for key in [*cls.REFUSED_EXTRA, *(key for key in cls.NO_LOOK if isinstance(key, int))]:
        assert key in {prop.id for prop in cls.SETTINGS} or cls.setting_name(key), hex(key)


def test_each_function_names_every_type_that_it_adds() -> None:
    for function, kind in KINDS.items():
        found = {type(_add(function, _good(function, n))) for n in range(len(_forms(function)))}
        if function == "picture":
            found.add(type(_add(function, _good(function) | {"visible": "Shown"})))
        if function == "lamp":  # A CM5 has no drawings of its own.
            with build.Panel(PANEL_EA3_4IN) as hmi, build.Screen(1, "Test", title_bar=False):
                kind.function("Clamp", tag="Clamp", look="lock")
            found.add(type(hmi.screens[0].objects[0]))
        assert found == set(kind.classes)
        assert kind.classes[0] is kind.cls
    # `Popup` is a block, and adds the last type.
    assert {cls for kind in KINDS.values() for cls in kind.classes} == {
        cls for name, cls in CLASSES.items() if name != "ShowPopupWindow"
    }


def test_every_dataclass_of_a_type_is_in_the_list() -> None:
    found = {
        item
        for module in {sys.modules[cls.__module__] for cls in CLASSES.values()}
        for item in vars(module).values()
        if isinstance(item, type) and issubclass(item, StyledObject) and "SETTINGS" in vars(item)
    }
    assert found == set(CLASSES.values())


# The tests of the tests above. `glow` breaks one rule at a time, and `level` breaks three.

FAULT = {"glow": ""}


@dataclass(frozen=True)
class Glow(StyledObject):
    """A lamp."""

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(DISCRETE, writes=False),
        *ON,
        *OFF,
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("success", "danger")

    _: KW_ONLY
    tag: str | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)

    def look(self, theme: Any, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            **colored("on", colors, theme.button_font),
            **colored("off", theme.idle, theme.button_font),
        }

    def face(self, state: str) -> Face:
        shown, other = (self.on, "off") if state == "on" else (self.off, "on")
        text = None if FAULT["glow"] == "no text in the preview" else shown.text
        return Face(text_lines(text, shown.font), shown, unused=frozenset({other}))


def glow(
    label: str,
    *,
    tag: object,
    on: str = "ON",
    off: str = "OFF",
    role: str = "success",
    **common: Unpack[Common[Any]],
) -> None:
    """Add a lamp."""
    fault = FAULT["glow"]
    call = Call("glow", label, common)
    if fault == "hidden label":
        call.set("label", label, {"label.text": label})
    else:
        call.label(label)
    swapped = fault == "swapped texts"
    call.text("on", on, "off.text" if swapped else "on.text")
    call.text("off", off, "on.text" if swapped else "off.text")
    call.tag("Another" if fault == "other tag" else tag)
    call.place("success" if fault == "ignored role" else role)


def level(
    label: str,
    *,
    tag: object,
    digits: int,
    suffix: str | None = None,
    **common: Unpack[Common[Any]],
) -> None:
    """Add a number. This function requires digits, ignores them and refuses each suffix."""
    call = Call("level", label, common)
    call.label(label)
    call.tag(tag)
    if suffix is not None:
        call.wrong("suffix", suffix, "Leave it out.")
    call.place("reading")


@pytest.fixture
def bad_functions(monkeypatch: pytest.MonkeyPatch, without_jet: None) -> Iterator[None]:
    monkeypatch.setitem(CLASSES, "Glow", Glow)
    monkeypatch.setitem(FAULT, "glow", "")
    adds(Glow, size=(160, 80), prefix="GL")(glow)
    adds(NumericDisplay, size=(200, 96), prefix="LV")(level)
    yield
    del KINDS["glow"], KINDS["level"]


def _check_glow(folder: Path) -> None:
    check_signature("glow")
    for theme in THEMES:
        check_roles("glow", theme)
    for argument in ("label", "tag", "on", "off"):
        check_effect("glow", argument, folder)
    check_text("glow", 0)
    check_tags("glow", 0)


def test_the_checks_accept_a_good_function(bad_functions: None, tmp_path: Path) -> None:
    _check_glow(tmp_path)


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("hidden label", "The preview does not show label"),
        ("no text in the preview", "The text of on shows in the states"),
        ("swapped texts", r"The text of on shows in the states \['off'\]"),
        ("other tag", "tag has no effect"),
        ("ignored role", "danger"),
    ],
)
def test_the_checks_find_each_fault(
    fault: str, message: str, bad_functions: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(FAULT, "glow", fault)

    with pytest.raises(AssertionError, match=message):
        _check_glow(tmp_path)


def test_the_checks_find_a_tag_that_is_not_the_callers(
    bad_functions: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(FAULT, "glow", "other tag")

    with pytest.raises(AssertionError, match="Another"):
        check_tags("glow", 0)


def test_the_checks_find_a_press_that_the_type_does_not_describe(
    bad_functions: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    check_press("glow", 0)

    monkeypatch.setattr(Glow, "PRESSABLE", True)
    with pytest.raises(AssertionError, match="Set `writes` of the `TagRef`"):
        check_press("glow", 0)

    monkeypatch.setattr(Glow, "writes", lambda self, path: path == "tag")
    with pytest.raises(AssertionError, match="Say in `press_effect` what a press writes"):
        check_press("glow", 0)

    monkeypatch.setattr(Glow, "press_effect", lambda self: {self.tag: True})
    with pytest.raises(AssertionError, match="'stop' in"):
        check_press("glow", 0)


def test_the_checks_find_a_role_that_no_theme_has(
    bad_functions: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Glow, "ROLES", ("success", "glowing"))

    with pytest.raises(AttributeError, match="glowing"):
        check_roles("glow", "light")


def test_the_checks_find_the_faults_of_an_argument(bad_functions: None, tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="digits needs a default"):
        check_signature("level")
    with pytest.raises(AssertionError, match="digits has no effect"):
        check_effect("level", "digits", tmp_path)
    with pytest.raises(LayoutError, match="suffix is 'rpm'"):
        check_effect("level", "suffix", tmp_path)
