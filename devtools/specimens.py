"""Say what is on the specimen sheet of an object: each way that it can look, and the code for it.

`sheet("button")` returns the sheet of `button`. `specimen_page.py` has the command that writes it as an HTML file, and
`specimen_pictures.py` takes the pictures in C-more's simulators.

Most of a sheet comes from the code. `_of_settings` makes a variant for each setting that the function accepts. If a
setting has words, such as a frame, each word gets a variant. `LEFT_OUT` has the settings and the arguments that change
no picture, each with the reason.

To add the sheet of another object, add an entry to `SHEETS`. It needs only what the settings do not say: the
arguments of the plain object, its texts and its states. `tests/test_specimens.py` fails if a setting or an argument
is neither on the sheet nor in `LEFT_OUT`.
"""

from __future__ import annotations

import inspect
import re
import sys
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from html import unescape
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docs"))

import gen_reference

from pycmore import screens as sc
from pycmore.ea9._calls import KINDS, Common, Kind
from pycmore.ea9._ea9_defaults import ea9_defaults
from pycmore.ea9._object import StyledObject, get_field, with_fields
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._schema import FillEffect, Flag, FontRef, Int, Setting, offered
from pycmore.ea9._sizes import Size
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType


class Program(NamedTuple):
    """One of the three programs: a short name, the panel of the pictures, and how a sentence names it."""

    name: str
    panel: PanelSize
    long: str


PROGRAMS: Mapping[str, Program] = {
    "9.03": Program("CM5", sc.PANEL_4IN, "C-more 9.03"),
    "6.80": Program("EA9", sc.PANEL_EA9_7IN, "the EA9 editor 6.80"),
    "4.51": Program("Micro", sc.PANEL_EA3_4IN, "C-more Micro 4.51"),
}
"""The programs by their version, as in `tests/value_matrix.py`."""

# The same fonts on each panel, so that the pictures of the three programs compare.
THEME = sc.PLANT_LIGHT.with_fonts(small=True)
BIT, OTHER = "Bit", "Other"
TAGS = (Tag(BIT, TagDataType.DISCRETE), Tag(OTHER, TagDataType.DISCRETE))
"""`BIT` is on in the pictures with the state ``on``. `OTHER` is on only while a finger is on its button."""

MARGIN = 4
"""How many pixels of the screen around the object each picture shows."""
LIST = "pictures.json"
"""The file beside the pictures of a program that says which call each one is of."""

# ---------------------------------------------------------------- what a sheet has


@dataclass(frozen=True)
class Variant:
    """One look of the object. *caption* is the code for it, and *options* are all arguments of the call."""

    key: str
    caption: str
    text: str
    options: Mapping[str, Any]
    size: tuple[int, int]
    #: ``off`` or ``on`` for the tag, or ``pressed`` for a finger on the object while the tag is off.
    state: str = "off"
    #: Whether the picture changes by itself. The sheet then has both pictures.
    blinks: bool = False
    #: The key of the variant without this setting. The two should look different.
    plain: str | None = None

    def call(self, function: str) -> str:
        """Return what decides the pictures, to find out whether an old picture is still right."""
        return f"{function}({self.text!r}, {dict(self.options)!r}) {self.size} {self.state} {self.blinks}"


@dataclass(frozen=True)
class Row:
    """Variants that belong together. *title* is the code that they share, or a few words."""

    title: str
    variants: tuple[Variant, ...]
    code: bool = True
    #: A sentence about several of the variants. `Sheet.differs` has the same text for each one that it is about.
    note: str = ""


@dataclass(frozen=True)
class Sheet:
    """Everything that one can see of the object that *function* adds, in groups."""

    function: str
    groups: Mapping[str, tuple[Row, ...]]
    #: What a simulator shows in another way than the preview, or in another way than the other simulators, by the key of
    #: the variant and the program. Somebody looked at the pictures and wrote it down. 1 or 2 pixels do not count.
    differs: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: What differs in every picture of a program.
    everywhere: Mapping[str, str] = field(default_factory=dict)

    def variants(self) -> Iterator[Variant]:
        for rows in self.groups.values():
            for row in rows:
                yield from row.variants

    def variant(self, key: str) -> Variant:
        return next(each for each in self.variants() if each.key == key)


GROUPS = ("Look", "Size", "Text", "Colors", "States")

LEFT_OUT: Mapping[str, str] = {
    "press_delay": "It changes when the press counts.",
    "release_delay": "It changes when the release counts.",
    "sound": "One can only hear it.",
    "visibility.enabled": "It decides whether the object is there, and not how it looks.",
    "visibility.tag": "It decides when the object is there.",
    "visibility.condition": "It decides when the object is there.",
    "visibility.value": "It decides when the object is there.",
    "locked": "Only the editor uses it, when somebody moves the object.",
    "description": "Only the editor shows it.",
    "tag": "It decides which bit the object shows. The group States has both states of the bit.",
    "action": "It decides what a press does to the tag.",
    "name": "Only the editor shows it.",
    "visible": "It decides when the object is there.",
    "settings": "Each setting has its own place on the sheet.",
    "style": "It sets the frame and the fonts, which are on the sheet.",
    **dict.fromkeys(
        ("grow", "at", "horizontal", "vertical", "on_top"),
        "It decides the place of the object or its size.",
    ),
}
"""The settings and the arguments that are on no sheet, each with the reason."""

# ---------------------------------------------------------------- the settings

_GROUP_OF = {
    **dict.fromkeys(("font", "alignment", "position"), "Text"),
    **dict.fromkeys(("text_color", "back_color", "back_effect"), "Colors"),
    **dict.fromkeys(("text_blink", "back_blink"), "States"),
}
"""The group of a setting by the last part of its name. Every other one is in the group Look."""

_AT_THE_EDGE = "At the left and at the right, the text is closer to the frame than in the preview."
_DARK = 'On a C-more Micro, a word with an "a" is as dark as the one without it.'
_ROW_NOTES = {"alignment": _AT_THE_EDGE, "back_effect": _DARK}
"""The note of a row, by the last part of the name of its setting."""

_COLORS = {"text_color": 17, "back_color": 24}
_OWN_ROW = 4
"""A setting with more words than this has a row of its own."""
_SWATCH = (76, 44)
"""The size of an object in a row with many fill effects."""


def _samples(setting: Setting) -> tuple[Any, ...]:
    """Return the values of *setting* that are worth a picture: each word, or one example."""
    rule = setting.rule
    if (enum := getattr(rule, "enum", None)) is not None:
        return tuple(offered(enum))
    if isinstance(rule, Flag):
        return (True,)
    if isinstance(rule, FontRef):
        return (sc.Font("Arial", 16, bold=True),)
    if isinstance(rule, Int) and (color := _COLORS.get(setting.name.rpartition(".")[2])):
        return (color,)
    raise ValueError(f"{setting.name}: say here which values are worth a picture.")


def code(value: object) -> str:
    """Return *value* as a caller writes it."""
    if isinstance(value, sc.Font):
        style = "".join(f", {name}=True" for name in ("bold", "italic") if getattr(value, name))
        return f'Font("{value.name}", {value.size}{style})'
    if isinstance(value, str):
        return '"' + value.replace("\n", "\\n") + '"'
    return repr(value)


def _key(*parts: object) -> str:
    """Return the name of a variant, which is also that of its files and of its object in C-more."""
    words = []
    for part in parts:
        if isinstance(part, sc.Font):
            words += [part.name, str(part.size), "bold" * part.bold, "italic" * part.italic]
        else:
            words.append("" if part is True else str(part))
    return re.sub(r"[^a-z0-9]+", "-", " ".join(words).lower()).strip("-")


@dataclass(frozen=True)
class Maker:
    """Makes the variants of one object from its plain one."""

    function: str
    text: str
    options: Mapping[str, Any]
    #: The label of the variants that need one.
    label: str = "Pump 1"

    @property
    def kind(self) -> Kind:
        return KINDS[self.function]

    def size(self, label: bool = False) -> tuple[int, int]:
        """Return the standard size on a 4 inch panel."""
        size = self.kind.labeled[1] if label and self.kind.labeled else self.kind.small
        return _whole(size)

    def variant(
        self,
        key: str,
        caption: str,
        *,
        text: str | None = None,
        size: tuple[int, int] | None = None,
        state: str = "off",
        blinks: bool = False,
        plain: str | None = "plain",
        **options: Any,
    ) -> Variant:
        settings = {**self.options.get("settings", {}), **options.pop("settings", {})}
        given = {**self.options, **options, **({"settings": settings} if settings else {})}
        size = size or self.size("label" in given)
        text = self.text if text is None else text
        return Variant(
            key, caption, text, given, size, state, blinks, None if plain == key else plain
        )

    def of_settings(self) -> dict[str, list[Row]]:
        """Return the rows of every setting that changes the picture, by their group.

        Settings of several texts can have the same words, such as ``off.alignment`` and ``on.alignment``. Then the first
        one has all words, and the others have one.
        """
        rows: dict[str, list[Row]] = {name: [] for name in GROUPS}
        few: dict[str, list[Variant]] = {name: [] for name in GROUPS}
        shown: set[Any] = set()
        settings = gen_reference.accepted(self.function)
        # What the object shows while its tag is off comes first, because the other variants show that too.
        for name in sorted(settings, key=lambda name: name.startswith(("on.", "label."))):
            if name in LEFT_OUT or name in self.kind.arguments:
                continue
            setting, part = settings[name], name.rpartition(".")[2]
            values = _samples(setting)
            enum = getattr(setting.rule, "enum", None)
            if enum in shown:
                values = values[1:2]
            shown.add(enum if enum is not None else name)
            group = "States" if name.startswith("on.") else _GROUP_OF.get(part, "Look")
            own = len(values) > _OWN_ROW
            size = _SWATCH if own and part == "back_effect" else None
            first = _key(name, values[0])
            made = [
                self._of_setting(
                    name, value, own, size, first if size and value != values[0] else None
                )
                for value in values
            ]
            if own:
                title = f'settings={{"{name}": …}}'
                rows[group].append(Row(title, tuple(made), note=_ROW_NOTES.get(part, "")))
            else:
                few[group] += made
        for group, variants in few.items():
            if variants:
                rows[group].append(Row("settings={…}", tuple(variants)))
        return rows

    def _of_setting(
        self, name: str, value: object, own: bool, size: tuple[int, int] | None, plain: str | None
    ) -> Variant:
        caption = code(value) if own else f'"{name}": {code(value)}'
        state, more = "on" if name.startswith("on.") else "off", {}
        plain = plain or ("plain" if state == "off" else "plain-on")
        if name.startswith("label."):
            plain, more = "label", {"label": self.label}
        return self.variant(
            _key(name, value),
            caption,
            size=size,
            state=state,
            blinks=name.endswith("_blink"),
            plain=plain,
            settings={name: value},
            **more,
        )

    def sizes(self) -> list[Variant]:
        """Return a variant for each standard size of the object, without a label and with one."""
        fonts = sc.PLANT_LIGHT.with_fonts()
        large: dict[str, Any] = {"font": fonts.button_font}
        found = [
            self.variant("plain", "On a 4 inch panel"),
            self.variant("large", "On a larger panel", size=_whole(self.kind.size), **large),
        ]
        if self.kind.labeled:
            found += [
                self.variant("label", f"label={code(self.label)}", label=self.label),
                self.variant(
                    "large-label",
                    f"label={code(self.label)}, on a larger panel",
                    label=self.label,
                    size=_whole(self.kind.labeled[0]),
                    plain="large",
                    **large,
                ),
            ]
        return found


def _whole(size: Size | None) -> tuple[int, int]:
    """Return *size* with a number for a side that an object fills."""
    width, height = size or (None, None)
    return width or 228, height or 60


# ---------------------------------------------------------------- the sheets


def _button() -> Sheet:
    make = Maker("button", "Start", {"tag": BIT})
    of = make.variant
    rows = make.of_settings()
    rows["Look"].insert(0, Row("look=…", _words(make, "look", ("rectangle", "round"))))
    rows["Size"] = [
        Row("The standard sizes", tuple(make.sizes()), code=False),
        Row(
            "width=…, height=…",
            (
                of("wide", "width=228, height=60", size=(228, 60), plain=None),
                of("square", "width=60, height=60", size=(60, 60), plain=None),
                of("high", "width=110, height=94", size=(110, 94), plain=None),
            ),
        ),
    ]
    fonts = [
        *(sc.Font("Arial", size, bold=True) for size in (12, 16, 20, 24)),
        sc.Font("Arial", 16),
        sc.Font("Arial", 16, italic=True),
        sc.Font("Courier New", 16),
        sc.Font("KOYO16x16LO", 12),
    ]
    rows["Text"] = [
        Row(
            "button(…)",
            (
                of("two-lines", r'"Start\npump"', text="Start\npump"),
                of("long", '"Start the transfer pump"', text="Start the transfer pump"),
                of("no-text", '""', text=""),
            ),
        ),
        Row(
            "font=…",
            (
                *(of(_key("font", font), code(font), font=font) for font in fonts),
                of("font-grow", '"grow"', font="grow"),
            ),
        ),
        *rows["Text"],
    ]
    rows["Colors"].insert(0, Row("role=…", _words(make, "role", make.kind.cls.ROLES)))
    lamp: dict[str, Any] = {"tag": OTHER, "lamp": BIT, "on": "Runs"}
    rows["States"] = [
        Row(
            "The bit is off, and on",
            (
                of("two-texts", 'on="Runs"', on="Runs", plain=None),
                of("two-texts-on", 'on="Runs"', on="Runs", state="on"),
                of("plain-on", "without on=", state="on", plain=None),
                of(
                    "pressed",
                    "a finger on it",
                    on="Runs",
                    tag=OTHER,
                    state="pressed",
                    plain="two-texts",
                ),
            ),
            code=False,
        ),
        Row(
            "lamp=…",
            (
                of("lamp", 'on="Runs"', plain=None, **lamp),
                of("lamp-on", 'on="Runs"', state="on", plain="lamp", **lamp),
                of("lamp-stop", 'role="stop"', role="stop", plain="lamp", **lamp),
                of("lamp-stop-on", 'role="stop"', role="stop", state="on", plain="lamp-on", **lamp),
            ),
        ),
        *rows["States"],
    ]
    groups = {name: tuple(rows[name]) for name in GROUPS}
    return Sheet("button", groups, _differs_of_a_button(make), _EVERYWHERE)


_EVERYWHERE = {
    "4.51": 'The frame "simple" is a thin black line without the shading at the lower edge, which the preview draws.'
}


def _differs_of_a_button(make: Maker) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {
        "frame-raised": {"4.51": "The frame has a black shadow at the right and below."},
        "frame-double": {"4.51": "The frame is two thin lines."},
        "long": dict.fromkeys(
            ("6.80", "4.51"),
            "The letters are wider than in the preview. The text reaches the frame.",
        ),
        "font-courier-new-16": {"9.03": "The text is paler, and 3 pixels higher."},
        "label-position-bottom": dict.fromkeys(
            ("9.03", "6.80"),
            "The label has the shading at its lower edge too, and not only the button.",
        ),
        **dict.fromkeys(("off-text-blink", "on-text-blink"), {"4.51": "The text does not blink."}),
    }
    for side in ("left", "right"):
        for key in (
            "off-alignment",
            "off-alignment-top",
            "off-alignment-bottom",
            "label-alignment",
        ):
            found[f"{key}-{side}"] = dict.fromkeys(PROGRAMS, _AT_THE_EDGE)
    for word in offered(FillEffect):
        if word.endswith("a") and not word.startswith("mixed"):
            found[_key("off.back_effect", word)] = {"4.51": _DARK}
    return found


def _words(make: Maker, argument: str, words: Iterable[str]) -> tuple[Variant, ...]:
    """Return a variant for each of the *words* of *argument*."""
    options: list[dict[str, Any]] = [{argument: word} for word in words]
    return tuple(
        make.variant(_key(argument, each[argument]), code(each[argument]), **each)
        for each in options
    )


SHEETS: Mapping[str, Callable[[], Sheet]] = {"button": _button}


@cache
def sheet(function: str) -> Sheet:
    """Return the specimen sheet of the object that *function* adds."""
    return SHEETS[function]()


def arguments(function: str) -> list[str]:
    """Return the names of all arguments of *function*, also those that every object has."""
    own = inspect.signature(getattr(sc, function)).parameters.values()
    return [p.name for p in own if p.kind is not p.VAR_KEYWORD] + list(Common.__annotations__)


# ---------------------------------------------------------------- what pycmore does with a variant


class Lacks(Exception):
    """Raised when a program cannot have a variant. The text is what pycmore says about it."""


class Built(NamedTuple):
    """A variant on a screen of its own."""

    screen: Any
    obj: StyledObject
    #: The frame that the object has in place of the one in its call, or None.
    instead: str | None


_INSTEAD = re.compile(r"so it gets the nearest one, '(\w+)'")
_PLACE = re.compile(r"^Screen 1 .*?\): ")


def add(function: str, variant: Variant, at: tuple[int, int]) -> None:
    """Call *function* on the open screen, for an object at *at*."""
    call: Callable[..., None] = getattr(sc, function)
    call(variant.text, **variant.options, name=variant.key, at=(*at, *variant.size))


def build(function: str, variant: Variant, program: str) -> Built:
    """Return *variant* on a screen for *program*. Raise `Lacks` if the program does not have it."""
    size = PROGRAMS[program].panel
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with sc.Panel(size, THEME, tags=TAGS) as hmi, sc.Screen(1, "One", title_bar=False):
                add(function, variant, (MARGIN, MARGIN))
    except sc.LayoutError as error:
        raise Lacks(_PLACE.sub("", error.problems[0])) from None
    (screen,) = hmi.screens
    (obj,) = (each for each in screen.objects if getattr(each, "name", "") == variant.key)
    assert isinstance(obj, StyledObject)
    found = _INSTEAD.search("\n".join(hmi.warnings))
    return Built(screen, obj, found[1] if found else None)


def same_settings(one: StyledObject, two: StyledObject) -> bool:
    """Return whether two objects have the same settings, also if only one of them names a default."""

    def held(obj: StyledObject) -> dict[str, Any]:
        plain = with_fields(obj, ea9_defaults(obj))
        # What has no default is off, such as blinking. An effect is then solid, which is 0.
        values = {prop.path: get_field(plain, prop.path) or None for prop in obj.SETTINGS}
        return values | {"name": None}

    return held(one) == held(two)


_HEAD = re.compile(r'width="\d+" height="\d+" viewBox="[^"]*"')
_TITLE = re.compile(r"<title>(.*?)</title>", re.DOTALL)
_LENGTH = re.compile(r' textLength="[^"]*"')
_NOT_SHOWN = re.compile(r"Not shown: (.*?)\.(?: |$)")


def preview(function: str, variant: Variant, program: str) -> str:
    """Return the part of the preview of pycmore with *variant*, as SVG. Raise `Lacks` if there is none."""
    screen, _, _ = build(function, variant, program)
    # A finger on a button with the standard action turns its bit on.
    state = "off" if variant.state == "off" else "on"
    picture = to_svg(screen, PROGRAMS[program].panel, state=state)
    width, height = (side + 2 * MARGIN for side in variant.size)
    head = f'width="{width}" height="{height}" viewBox="0 0 {width} {height}"'
    return _HEAD.sub(head, picture, count=1)


def not_drawn(picture: str) -> str | None:
    """Return the settings that a preview does not draw, as its title says, or None."""
    for title in _TITLE.findall(picture):
        if found := _NOT_SHOWN.search(unescape(title)):
            return found[1]
    return None


def drawn(picture: str) -> str:
    """Return the objects of *picture*, without what differs between two panels or only names an object."""
    _, _, objects = _TITLE.sub("", picture).rpartition("<g>")
    return _LENGTH.sub("", objects)


def available(sheet: Sheet, program: str) -> Sequence[Variant]:
    """Return the variants of *sheet* that *program* has."""
    found = []
    for variant in sheet.variants():
        try:
            build(sheet.function, variant, program)
        except Lacks:
            continue
        found.append(variant)
    return found


def is_standard(sheet: Sheet, variant: Variant) -> bool:
    """Return whether *variant* only names what the object has without it."""
    if variant.plain is None:
        return False
    plain = sheet.variant(variant.plain)
    if (plain.state, plain.text) != (variant.state, variant.text):
        return False
    for program in PROGRAMS:
        try:
            one, two = (build(sheet.function, each, program).obj for each in (variant, plain))
        except Lacks:
            continue
        return same_settings(one, two)
    return False


def problems(sheet: Sheet, program: str, pictures: Mapping[str, Sequence[bytes]]) -> Iterator[str]:
    """Yield what is wrong in *pictures*, which a simulator of *program* showed.

    Each variant needs another picture than the one without its setting. One that blinks needs two pictures. If
    `Sheet.differs` has the variant, somebody has looked at it already.
    """
    for variant in available(sheet, program):
        if not (shown := pictures.get(variant.key)):
            yield f"{variant.key} has no picture."
            continue
        if program in sheet.differs.get(variant.key, {}) or variant.plain is None:
            continue
        if variant.blinks and len(shown) < 2:
            yield f"{variant.key} does not blink."
        replaced = build(sheet.function, variant, program).instead is not None
        if replaced or is_standard(sheet, variant):
            continue
        if list(shown) == list(pictures.get(variant.plain, ())):
            yield f"{variant.key} looks the same as {variant.plain}."
