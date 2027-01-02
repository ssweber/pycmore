"""Say what is on the specimen sheet of an object: each way that it can look, and the code for it.

`sheet("button")` returns the sheet of `button`. `specimen_page.py` has the command that writes it as an HTML file, and
`specimen_pictures.py` takes the pictures in C-more's simulators.

Most of a sheet comes from the code. `Maker.of_settings` makes a variant for each setting that the function accepts. If a
setting has words, such as a frame, each word gets a variant. `LEFT_OUT` has the settings and the arguments of every
object that change no picture, each with the reason. `Sheet.left_out` has those of one object.

To add the sheet of another object, write a function like `_button` and add it to `SHEETS`. The function says what the
settings do not say:

- the arguments of the plain object
- the texts, sizes, fonts, roles and looks that are worth a picture
- the values of the settings in `Maker.own`, such as a number of digits, because no rule says which ones are worth a picture
- the states, as the numbers of the tags in `TAGS`
- what a simulator shows in another way than the preview

`tests/test_specimens.py` fails if a setting or an argument is neither on the sheet nor left out with a reason.
"""

from __future__ import annotations

import hashlib
import inspect
import re
import sys
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import IntEnum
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
from pycmore.ea9._schema import FillEffect, Flag, FontRef, Int, ObjectStyle, Setting, offered, words
from pycmore.ea9._sizes import Size
from pycmore.ea9.kinds.buttons import SwitchStyle
from pycmore.ea9.kinds.lamps import LampLook
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import STATES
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
BIT, OTHER, NUMBER, FLOAT, PLACES = "Bit", "Other", "Number", "Float", "Places"
TAGS = (
    Tag(BIT, TagDataType.DISCRETE),
    Tag(OTHER, TagDataType.DISCRETE),
    Tag(NUMBER, TagDataType.SIGNED_INT_16),
    Tag(FLOAT, TagDataType.FLOATING_PT_32),
    Tag(PLACES, TagDataType.UNSIGNED_INT_16),
)
"""The tags of the objects. A variant says which numbers they have in its picture."""
ON: Mapping[str, float] = {BIT: 1}

MARGIN = 4
"""How many pixels of the screen around the object each picture shows."""
LIST = "pictures.json"
"""The file beside the pictures of a program that says which call each one is of."""

# ---------------------------------------------------------------- what a sheet has


# Two variants are equal only if they are the same object, so `build` can keep what it built for each.
@dataclass(frozen=True, eq=False)
class Variant:
    """One look of the object. *caption* is the code for it, and *options* are all arguments of the call."""

    key: str
    caption: str
    text: str
    options: Mapping[str, Any]
    size: tuple[int, int]
    #: The number of each tag in the picture. A tag that is missing has 0.
    numbers: Mapping[str, float] = field(default_factory=dict)
    #: The bits that change while a finger is on the object, or None if the picture shows no finger.
    finger: Mapping[str, float] | None = None
    #: Whether the picture changes by itself. The sheet then has both pictures.
    blinks: bool = False
    #: The key of the variant without this setting. The two should look different.
    plain: str | None = None

    def all_numbers(self, *, finger: bool = True) -> dict[str, float]:
        """Return the number of every tag in the picture, or without *finger* those before the press."""
        pressed = (self.finger or {}) if finger else {}
        return {tag.tag_name: 0 for tag in TAGS} | dict(self.numbers) | dict(pressed)


@dataclass(frozen=True)
class Row:
    """Variants that belong together. *title* is the code that they share, or a few words."""

    title: str
    variants: tuple[Variant, ...]
    code: bool = True


@dataclass(frozen=True)
class Sheet:
    """Everything that one can see of the object that *function* adds, in groups."""

    function: str
    groups: Mapping[str, tuple[Row, ...]]
    #: Where the picture of a simulator differs from the preview for that program. The keys are the variant and the
    #: program. Somebody looked at the pictures and wrote it down. 1 or 2 pixels do not count.
    differs: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    #: The settings and the arguments of this object that are not on the sheet, each with the reason.
    left_out: Mapping[str, str] = field(default_factory=dict)
    #: The words of an enum that stand for all of them. The sheet has every word of an enum that is not here.
    some: Mapping[type[IntEnum], tuple[str, ...]] = field(default_factory=dict)
    #: Sentences for the top of the page about a difference that many variants have. Only some of them are in `differs`.
    remarks: tuple[str, ...] = ()

    def variants(self) -> Iterator[Variant]:
        for rows in self.groups.values():
            for row in rows:
                yield from row.variants

    def variant(self, key: str) -> Variant:
        return next(each for each in self.variants() if each.key == key)


GROUPS = ("Look", "Size", "Text", "Numbers", "Colors", "States")

SOME_EFFECTS: Mapping[type[IntEnum], tuple[str, ...]] = {
    FillEffect: ("horizontal_1", "diagonal_up_3", "vertical_2a", "mixed_4")
}
"""One fill effect of each kind, for `Sheet.some`. The sheet of `button` has all of them."""

LEFT_OUT: Mapping[str, str] = {
    "visibility.enabled": "It decides whether the object is there, and not how it looks.",
    "visibility.tag": "It decides when the object is there.",
    "visibility.condition": "It decides when the object is there.",
    "visibility.value": "It decides when the object is there.",
    "locked": "Only the editor uses it, when somebody moves the object.",
    "description": "Only the editor shows it.",
    "name": "Only the editor shows it.",
    "visible": "It decides when the object is there.",
    "settings": "Each setting has its own place on the sheet.",
    "style": "It sets the frame and the fonts, which are on the sheet.",
    **dict.fromkeys(
        ("grow", "at", "horizontal", "vertical", "on_top"),
        "It decides the place of the object or its size.",
    ),
}
"""The settings and the arguments of every object that are on no sheet, each with the reason.

`Sheet.left_out` has those of one object, because the reason can be another one for another object.
"""

# ---------------------------------------------------------------- the settings

_GROUP_OF = {
    **dict.fromkeys(("font", "alignment", "position"), "Text"),
    **dict.fromkeys(("justify", "comma_separator"), "Numbers"),
    **dict.fromkeys(("text_color", "back_color", "back_effect"), "Colors"),
    **dict.fromkeys(("text_blink", "back_blink"), "States"),
}
"""The group of a setting by the last part of its name. Every other one is in the group Look."""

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
    """Return *value* as a caller writes it. Settings are without their braces, as in the other captions."""
    if isinstance(value, Mapping):
        return ", ".join(f"{code(name)}: {code(each)}" for name, each in value.items())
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
    #: That of `Sheet`.
    left_out: Mapping[str, str] = field(default_factory=dict)
    #: The label of the variants that need one, if the object has the argument ``label=``.
    label: str = "Pump 1"
    #: The numbers of the tags in each picture that does not say other ones.
    numbers: Mapping[str, float] = field(default_factory=dict)
    #: The settings for which the function of the sheet makes the variants itself.
    own: frozenset[str] = frozenset()
    #: That of `Sheet`.
    some: Mapping[type[IntEnum], tuple[str, ...]] = field(default_factory=dict)
    #: The settings that need a larger object than the plain one: the size, and the key of a variant with that size.
    larger: Mapping[str, tuple[tuple[int, int], str]] = field(default_factory=dict)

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
        numbers: Mapping[str, float] | None = None,
        finger: Mapping[str, float] | None = None,
        blinks: bool = False,
        plain: str | None = "plain",
        **options: Any,
    ) -> Variant:
        settings = {**self.options.get("settings", {}), **options.pop("settings", {})}
        given = {**self.options, **options, **({"settings": settings} if settings else {})}
        size = size or self.size("label" in given)
        text = self.text if text is None else text
        plain = None if plain == key else plain
        numbers = self.numbers if numbers is None else numbers
        return Variant(key, caption, text, given, size, numbers, finger, blinks, plain)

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
            if {name} & (LEFT_OUT.keys() | self.left_out.keys() | self.kind.arguments | self.own):
                continue
            setting, part = settings[name], name.rpartition(".")[2]
            enum = getattr(setting.rule, "enum", None)
            values = self.some.get(enum) or _samples(setting)
            if enum in shown:
                values = values[1:2]
            shown.add(enum if enum is not None else name)
            group = "States" if name.startswith("on.") else _GROUP_OF.get(part, "Look")
            own = len(values) > _OWN_ROW
            size = _SWATCH if own and part == "back_effect" else None
            size, other = self.larger.get(name, (size, None))
            first = _key(name, values[0])
            made = [
                self._of_setting(
                    name,
                    value,
                    own,
                    size,
                    other or (first if size and value != values[0] else None),
                )
                for value in values
            ]
            if own:
                title = f'settings={{"{name}": …}}'
                rows[group].append(Row(title, tuple(made)))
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
        numbers = ON if name.startswith("on.") else None
        more: dict[str, Any] = {}
        plain = plain or ("plain-on" if numbers else "plain")
        if name.startswith("label.") and self.kind.labeled:
            plain, more = "label", dict[str, Any](label=self.label)
        return self.variant(
            _key(name, value),
            caption,
            size=size,
            numbers=numbers,
            blinks=name.endswith("_blink"),
            plain=plain,
            settings={name: value},
            **more,
        )

    def sizes(self) -> list[Variant]:
        """Return a variant for each standard size of the object, without a label and with one."""
        fonts = sc.PLANT_LIGHT.with_fonts()
        font = fonts.value_font if self.numbers else fonts.button_font
        large: dict[str, Any] = {"font": font}
        found = [
            self.variant("plain", "On a 4 inch panel"),
            self.variant(
                "large",
                f"On a larger panel, where the theme has {code(font)}",
                size=_whole(self.kind.size),
                **large,
            ),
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
    make = Maker("button", "Start", {"tag": BIT}, _LEFT_OUT_OF_A_BUTTON)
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
    stop = 'on="Runs", role="stop"'
    rows["States"] = [
        Row(
            "The bit is off, and on",
            (
                of("two-texts", 'on="Runs"', on="Runs", plain=None),
                of("two-texts-on", 'on="Runs"', on="Runs", numbers=ON),
                of("plain-on", "without on=", numbers=ON, plain=None),
                of(
                    "pressed",
                    'on="Runs"',
                    on="Runs",
                    tag=OTHER,
                    finger={OTHER: 1},
                    plain="two-texts",
                ),
            ),
            code=False,
        ),
        Row(
            "lamp=…",
            (
                of("lamp", 'on="Runs"', plain=None, **lamp),
                of("lamp-on", 'on="Runs"', numbers=ON, plain="lamp", **lamp),
                of("lamp-stop", stop, role="stop", plain="lamp", **lamp),
                of("lamp-stop-on", stop, role="stop", numbers=ON, plain="lamp-on", **lamp),
            ),
        ),
        *rows["States"],
    ]
    groups = {name: tuple(rows[name]) for name in GROUPS if rows[name]}
    sheet = Sheet("button", groups, {}, make.left_out)
    return replace(sheet, differs=_differs_of_a_button(sheet))


_OWN_OF_A_NUMBER = frozenset(
    (
        *("total_digits", "fractional_digits", "prefix"),
        *("use_decimal_point_tag", "decimal_point_tag", "use_display_tag", "display_tag"),
        *(f"scaling.{name}" for name in ("enabled", "plc1", "plc2", "display1", "display2")),
    )
)
"""The settings for which `_number_rows` makes the variants."""
_LEFT_OUT_OF_A_DISPLAY = {
    "tag": "It decides which number shows. The group Numbers has several of them.",
    "limits": "It is a promise about the numbers in the PLC, and C-more does not get it.",
}
_KEYPAD = "It changes what a press does."
_LEFT_OUT_OF_AN_ENTRY = {
    "tag": "It decides which number shows. The group Numbers has several of them.",
    "limits": "It decides which numbers the operator can enter.",
    **dict.fromkeys(("object_style", "keypad"), _KEYPAD),
    **dict.fromkeys(
        (f"range.{name}" for name in ("enabled", "minimum", "maximum")),
        "It decides which numbers the operator can enter.",
    ),
    **dict.fromkeys(
        (f"focus.{name}" for name in ("enabled", "tag", "condition", "value")),
        "It decides when an input device can enter a number.",
    ),
    **dict.fromkeys(
        (f"notification.{name}" for name in ("enabled", "tag", "handshake_tag", "timeout")),
        "It tells the PLC about a new number.",
    ),
}
_LEFT_OUT_OF_A_SWITCH = {
    "tag": "It decides which bit the switch shows. The group States has both states of the bit.",
    "press_delay": "It changes when the press counts.",
    "sound": "One can only hear it.",
}
_LEFT_OUT_OF_A_LAMP = {
    "tag": "It decides which bit the lamp shows. The group States has both states of the bit.",
}
_LEFT_OUT_OF_A_BUTTON = {
    "tag": "It decides which bit the button shows. The group States has both states of the bit.",
    "action": "It decides what a press does to the tag.",
    "press_delay": "It changes when the press counts.",
    "release_delay": "It changes when the release counts.",
    "sound": "One can only hear it.",
}
_STILL = "The text does not blink."


_BLINKS = (
    "It blinks between its color and the color 127 - n of the palette, where n is the number of its color. "
    "The preview does not draw that."
)
_CUT_LABEL = "The last word of the label is missing, and pycmore does not warn."
_PALE = "The text is paler, and 3 pixels higher."
_TWO = ("9.03", "6.80")


def _differs_of_blinking(sheet: Sheet) -> dict[str, dict[str, str]]:
    """Return the note for each variant that blinks. Without an exception, the two colors were always such a pair."""
    return {each.key: dict.fromkeys(_TWO, _BLINKS) for each in sheet.variants() if each.blinks}


_REMARK_ABOUT_LAMPS = (
    "In EA9, the edges of the colored drawings are rougher than in the preview, except those of the squares. "
    "The other drawings in a row have no yellow frame for that."
)
_REMARK_ABOUT_SWITCHES = (
    "On this page, each picture of a switch differs from the preview in the way that the notes of the row look=… say. "
    "Only the first picture of each look has the yellow frame for that."
)


def _differs_of_a_lamp(sheet: Sheet) -> dict[str, dict[str, str]]:
    round_lamp = {
        "9.03": "No letter shows outside the circle. pycmore warns about this size.",
        "6.80": "Only the first line shows. pycmore warns about this size.",
    }
    # One note for each family of drawings is enough, as `_REMARK_ABOUT_LAMPS` says.
    firsts = [row.variants[0].key for row in sheet.groups["Look"] if "…_" in row.title]
    rough = {
        key: {"6.80": "The edges of the drawings in this row are rougher than in the preview."}
        for key in firsts
        if "square" not in key
    }
    wide = {"6.80": "The edges of the drawing are rougher than in the preview."}
    return {
        **_differs_of_blinking(sheet),
        **rough,
        "drawing-wide": wide,
        "drawing-wide-on": wide,
        "round": round_lamp,
        "round-on": round_lamp,
        "frame-low": dict.fromkeys(_TWO, "No text shows. pycmore warns about this size."),
        "long-label": dict.fromkeys(("6.80", "4.51"), _CUT_LABEL),
    }


def _differs_of_a_switch(sheet: Sheet) -> dict[str, dict[str, str]]:
    simple = "The preview draws the picture of the switch in a simpler way."
    rough = {"9.03": simple, "6.80": f"{simple} Here, its edges are rough."}
    covered = (
        "Here, the strip at the bottom of the frame covers a part of the rocker, "
        "and the lamp on the rocker is brighter than in CM5."
    )
    rocker = {"9.03": simple, "6.80": f"{simple} {covered}"}
    broken = {"6.80": 'C-more breaks "Hand" into two lines, and pycmore does not warn.'}
    return {
        **_differs_of_blinking(sheet),
        # `_REMARK_ABOUT_SWITCHES` is about the other variants.
        **{
            _key("look", look): rocker if look.startswith("rocker") else rough
            for look in words(SwitchStyle)
        },
        "on-text-blink": {"9.03": _STILL, "6.80": _BLINKS},
        "long-label": {"6.80": _CUT_LABEL},
        "texts-slide-across": broken,
        "texts-lever-across": broken,
    }


def _differs_of_a_number(sheet: Sheet) -> dict[str, dict[str, str]]:
    keys = {each.key for each in sheet.variants()}
    right = (
        *("number-0", "decimals-2-of-5", "decimals-2-of-minus-5", "scaling", "display-tag"),
        *("float", "float-negative", "float-rounded", "float-whole", "float-zero"),
    )
    left = ("exponent-places", "exponent-very-large", "too-long-float")
    return {
        **_differs_of_blinking(sheet),
        # These numbers are at least 6 pixels from their place in the preview. We assume that the EA9 simulator gives
        # each unused digit the width of a digit, and not of a space.
        **{key: {"6.80": "The number is farther to the right."} for key in right if key in keys},
        **{key: {"6.80": "The number is farther to the left."} for key in left},
        "long-label": dict.fromkeys(("6.80", "4.51"), _CUT_LABEL),
        "font-courier-new-16": {"9.03": _PALE},
        "point-tag": dict.fromkeys(
            PROGRAMS, "The number in Places moves the point. The preview does not draw that."
        ),
    }


def _differs_of_a_button(sheet: Sheet) -> dict[str, dict[str, str]]:
    return {
        **_differs_of_blinking(sheet),
        "long": dict.fromkeys(
            ("6.80", "4.51"),
            "The letters are wider than in the preview. The text reaches the frame.",
        ),
        "font-courier-new-16": {"9.03": _PALE},
        "look-round": dict.fromkeys(
            PROGRAMS, "The edge of the ring is rougher than in the preview."
        ),
    }


def _words(make: Maker, argument: str, words: Iterable[str], **more: Any) -> tuple[Variant, ...]:
    """Return a variant for each of the *words* of *argument*. *more* is for `Maker.variant`."""
    options: list[dict[str, Any]] = [{argument: word} for word in words]
    return tuple(
        make.variant(_key(argument, each[argument]), code(each[argument]), **each, **more)
        for each in options
    )


def _both(make: Maker, key: str, caption: str, **more: Any) -> tuple[Variant, Variant]:
    """Return a variant while the bit is off, and the same one while it is on."""
    off = make.variant(key, caption, plain=None, **more)
    return off, make.variant(f"{key}-on", caption, plain=key, numbers=ON, **more)


def _fonts(make: Maker, *fonts: sc.Font) -> Row:
    """Return a variant for each of *fonts*, and one with the largest font that fits."""
    made = (make.variant(_key("font", font), code(font), font=font) for font in fonts)
    return Row("font=…", (*made, make.variant("font-grow", '"grow"', font="grow", plain=None)))


_SQUARE = (60, 60)


def _drawings_of_a_lamp(make: Maker) -> Iterator[Row]:
    """Yield a row for each family of drawings that `lamp` has, and one with other calls of a drawing."""
    make = replace(make, options={"tag": BIT}, text="")
    families: dict[str, list[str]] = {"look=…, in black and white": []}
    for look in LampLook:
        word = look.name.lower()
        if word in words(ObjectStyle):
            continue
        # The words of the drawings with colors are like "green_shiny_led".
        family = (
            word.partition("_")[2] if f"green_{word.partition('_')[2]}" in words(LampLook) else ""
        )
        title = f'look="…_{family}"' if family else "look=…, in black and white"
        families.setdefault(title, []).append(word)
    for title, looks in families.items():
        pairs = (
            _both(make, _key("look", look), code(look), look=look, size=_SQUARE) for look in looks
        )
        yield Row(title, tuple(each for pair in pairs for each in pair))
    framed = 'look="lock", settings={"frame": "raised"}'
    yield Row(
        "look=…, with a label, a frame or another shape",
        (
            *_both(make, "drawing-label", 'lamp("Clamp", look="lock")', text="Clamp", look="lock"),
            *_both(
                make,
                "drawing-frame",
                framed,
                look="lock",
                size=_SQUARE,
                settings={"frame": "raised"},
            ),
            *_both(
                make, "drawing-wide", 'look="green_led", width=110, height=60', look="green_led"
            ),
        ),
        code=False,
    )


def _lamp() -> Sheet:
    options: dict[str, Any] = {"tag": BIT, "on": "Runs", "off": "Stopped"}
    size = (110, 94)
    larger = {"frame": (size, "high")}
    left_out = _LEFT_OUT_OF_A_LAMP
    make = Maker("lamp", "Pump 1", options, left_out, some=SOME_EFFECTS, larger=larger)
    high: dict[str, Any] = {"size": size, "plain": "high"}
    of = make.variant
    rows = make.of_settings()
    low = of("frame-low", '"frame": "raised", height=60', settings={"frame": "raised"})
    shapes = (*_words(make, "look", ("rectangle",)), *_both(make, "round", '"round"', look="round"))
    rows["Look"] = [Row("look=…", shapes), *rows["Look"], *_drawings_of_a_lamp(make)]
    rows["Size"] = [
        Row("The standard sizes", tuple(make.sizes()), code=False),
        Row(
            "width=…, height=…",
            (
                of("wide", "width=228, height=60", size=(228, 60), plain=None),
                of("high", "width=110, height=94", size=size, plain=None),
                of("low", 'lamp("", …), height=30', text="", size=(110, 30), plain=None),
                low,
            ),
        ),
    ]
    rows["Text"] = [
        Row(
            "lamp(…)",
            (
                of("no-label", '""', text=""),
                of("two-line-label", r'"Pump 1\nhall 2"', text="Pump 1\nhall 2", **high),
                of("long-label", '"Transfer pump 1"', text="Transfer pump 1"),
                of("two-lines", r'off="Not\nready"', off="Not\nready", **high),
                of("long", 'off="Waits for the tank"', off="Waits for the tank", **high),
                of("no-text", 'on="", off=""', on="", off=""),
            ),
        ),
        _fonts(
            make, sc.Font("Arial", 9), sc.Font("Arial", 16, bold=True), sc.Font("KOYO16x16LO", 12)
        ),
        *rows["Text"],
    ]
    roles = _words(make, "role", STATES, numbers=ON, plain="plain-on")
    rows["Colors"].insert(0, Row("role=…", roles))
    both = of("off", 'off="Stopped"'), of("plain-on", 'on="Runs"', numbers=ON)
    rows["States"].insert(0, Row("The bit is off, and on", both, code=False))
    groups = {name: tuple(rows[name]) for name in GROUPS if rows[name]}
    sheet = Sheet("lamp", groups, {}, left_out, make.some)
    return replace(sheet, differs=_differs_of_a_lamp(sheet), remarks=(_REMARK_ABOUT_LAMPS,))


def _standard_size(function: str, *args: Any, **options: Any) -> tuple[int, int]:
    """Return the size that an object gets on a 4 inch CM5 if the call names none."""
    with sc.Panel(sc.PANEL_4IN, THEME, tags=TAGS) as hmi, sc.Screen(1, "One", title_bar=False):
        getattr(sc, function)(*args, **options)
    (*_, obj) = hmi.screens[0].objects
    assert isinstance(obj, StyledObject)
    rect = obj.rect
    return rect.width, rect.height


def _switch() -> Sheet:
    make = Maker("switch", "Pump 1", {"tag": BIT}, _LEFT_OUT_OF_A_SWITCH, some=SOME_EFFECTS)
    of = make.variant
    rows = make.of_settings()
    looks = {
        look: _standard_size("switch", "Pump 1", tag=BIT, look=look) for look in words(SwitchStyle)
    }
    pairs = (
        _both(make, _key("look", look), code(look), look=look, size=size)
        for look, size in looks.items()
    )
    rows["Look"].insert(0, Row("look=…", tuple(each for pair in pairs for each in pair)))
    rows["Size"] = [
        Row("The standard sizes", tuple(make.sizes()), code=False),
        Row(
            "width=…, height=…",
            (
                of("wide", "width=228, height=94", size=(228, 94), plain=None),
                of("low", "width=110, height=60", size=(110, 60), plain=None),
                of(
                    "wide-slide",
                    'look="slide_across", width=228, height=60',
                    look="slide_across",
                    size=(228, 60),
                    plain=None,
                ),
                of(
                    "high-lever",
                    'look="lever_up", width=60, height=128',
                    look="lever_up",
                    size=(60, 128),
                    plain=None,
                ),
            ),
        ),
    ]
    texts: dict[str, Any] = {"on": "Auto", "off": "Hand"}
    shown = 'on="Auto", off="Hand"'
    rows["Text"] = [
        Row(
            "switch(…)",
            (
                of("no-label", '""', text=""),
                of("long-label", '"Transfer pump 1"', text="Transfer pump 1"),
                of("texts", shown, **texts),
                *(
                    of(
                        _key("texts", look),
                        f"look={code(look)}, {shown}",
                        look=look,
                        size=looks[look],
                        plain=_key("look", look),
                        **texts,
                    )
                    for look in ("slide_across", "slide_up", "lever_across", "lever_up")
                ),
                of("no-texts", 'on="", off=""', on="", off=""),
            ),
        ),
        _fonts(make, sc.Font("Arial", 9), sc.Font("Arial", 16, bold=True)),
        *rows["Text"],
    ]
    rows["Colors"].insert(0, Row("role=…", _words(make, "role", make.kind.cls.ROLES)))
    both = of("off", "tag=…"), of("plain-on", "tag=…", numbers=ON)
    rows["States"].insert(0, Row("The bit is off, and on", both, code=False))
    groups = {name: tuple(rows[name]) for name in GROUPS if rows[name]}
    sheet = Sheet("switch", groups, {}, make.left_out, make.some)
    return replace(sheet, differs=_differs_of_a_switch(sheet), remarks=(_REMARK_ABOUT_SWITCHES,))


_LONG = (165, 60)
"""The size for a Floating_PT_32 number, which can have an exponent, and for a number with a unit."""


def _signed(number: int) -> tuple[object, ...]:
    """Return the parts of a key for *number*. A key cannot have a minus sign."""
    return ("minus", -number) if number < 0 else (number,)


def _number_rows(make: Maker) -> Iterator[Row]:
    """Yield the rows of a numeric display or a numeric entry that are about its number."""
    of = make.variant
    places = ((1, 1234), (2, 1234), (3, 1234), (2, 5), (2, -5))
    yield Row(
        "decimals=…",
        tuple(
            of(
                _key("decimals", n, "of", *_signed(number)),
                f"decimals={n}",
                decimals=n,
                numbers={NUMBER: number},
            )
            for n, number in places
        ),
    )
    yield Row(
        "Other numbers",
        tuple(
            of(_key("number", *_signed(number)), 'tag="Number"', numbers={NUMBER: number})
            for number in (0, -1234, 32767, -32768)
        ),
        code=False,
    )
    unit: dict[str, Any] = {"size": _LONG, "plain": "long-plain"}
    zeros, few = {"justify": "leading_zeros"}, {"total_digits": 4, "fractional_digits": 1}
    scaled = {"enabled": True, "plc1": 0, "plc2": 4095, "display1": 0, "display2": 100}
    scaling = {f"scaling.{name}": value for name, value in scaled.items()}
    point = {"use_decimal_point_tag": True, "decimal_point_tag": PLACES}
    yield Row(
        "What stands around the number",
        (
            of("long-plain", "without a unit", size=_LONG, plain=None),
            of("suffix", 'suffix=" rpm"', suffix=" rpm", **unit),
            of("suffix-degrees", 'suffix=" °C", decimals=1', suffix=" °C", decimals=1, **unit),
            of("prefix", '"prefix": "$"', settings={"prefix": "$"}, **unit),
            of("digits", "digits=4, limits=(0, 9999)", digits=4, limits=(0, 9999), plain=None),
            of("digits-settings", code(few), settings=few),
            of("zeros-negative", code(zeros), settings=zeros, numbers={NUMBER: -12}),
        ),
        code=False,
    )
    yield Row(
        "A number that is not that of the tag",
        (
            of("scaling", 'settings={"scaling.…": …}, from 0 … 4095 to 0 … 100', settings=scaling),
            of("point-tag", code(point), settings=point, numbers={NUMBER: 1234, PLACES: 2}),
        ),
        code=False,
    )

    def floating(key: str, number: float, **options: Any) -> Variant:
        given = "".join(f", {name}={value}" for name, value in options.items())
        options = {"tag": FLOAT, "size": _LONG, "plain": None, **options}
        return of(key, f'tag="Float"{given}', numbers={FLOAT: number}, **options)

    yield Row(
        "A Floating_PT_32 tag",
        (
            floating("float", 12.5, decimals=1),
            floating("float-negative", -0.25, decimals=2),
            floating("float-rounded", 0.126, decimals=2),
            floating("float-whole", 99.5),
            floating("float-zero", 0, decimals=3),
        ),
        code=False,
    )
    yield Row(
        "A Floating_PT_32 number that CM5 and EA9 show with an exponent. A Micro shows 0 for each of these",
        (
            floating("exponent-small", 0.004, decimals=1),
            floating("exponent-negative", -0.004, decimals=1),
            floating("exponent-places", 0.0004, decimals=3),
            floating("exponent-large", 12345678),
            floating("exponent-very-large", -3.0e20, decimals=2),
        ),
        code=False,
    )
    yield Row(
        "A number that is too long. pycmore warns about these",
        (
            of("too-long", "digits=3", digits=3),
            of("too-long-negative", "digits=3", digits=3, numbers={NUMBER: -1234}),
            of("too-long-decimals", "digits=3, decimals=1", digits=3, decimals=1),
            floating("too-long-float", 12345, digits=4),
        ),
        code=False,
    )


def _number(
    function: str, left_out: Mapping[str, str], some: Mapping[type[IntEnum], tuple[str, ...]]
) -> tuple[Maker, dict[str, list[Row]]]:
    """Return the maker and the rows that `numeric_display` and `numeric_entry` both have."""
    size = (110, 94)
    make = Maker(
        function,
        "Speed",
        {"tag": NUMBER},
        left_out,
        numbers={NUMBER: 1234},
        own=_OWN_OF_A_NUMBER,
        some=some,
        larger={"frame": (size, "high")},
    )
    of = make.variant
    rows = make.of_settings()
    rows["Size"] = [
        Row("The standard sizes", tuple(make.sizes()), code=False),
        Row(
            "width=…, height=…",
            (
                of("wide", "width=228, height=60", size=(228, 60), plain=None),
                of("high", "width=110, height=94", size=size, plain=None),
                of("low", f'{function}("", …), height=30', text="", size=(110, 30), plain=None),
                of("frame-low", '"frame": "raised", height=60', settings={"frame": "raised"}),
            ),
        ),
    ]
    rows["Text"] = [
        Row(
            f"{function}(…)",
            (
                of("no-label", '""', text=""),
                of(
                    "two-line-label",
                    r'"Speed\nhall 2"',
                    text="Speed\nhall 2",
                    size=size,
                    plain="high",
                ),
                of("long-label", '"Transfer pump 1"', text="Transfer pump 1"),
            ),
        ),
        _fonts(
            make,
            sc.Font("Arial", 12),
            sc.Font("Arial", 20, bold=True),
            sc.Font("Courier New", 16),
            sc.Font("KOYO16x16LO", 12),
        ),
        *rows["Text"],
    ]
    rows["Numbers"] = [*_number_rows(make), *rows["Numbers"]]
    return make, rows


def _numeric_display() -> Sheet:
    make, rows = _number("numeric_display", _LEFT_OUT_OF_A_DISPLAY, SOME_EFFECTS)
    groups = {name: tuple(rows[name]) for name in GROUPS if rows[name]}
    sheet = Sheet(make.function, groups, {}, make.left_out, make.some)
    return replace(sheet, differs=_differs_of_a_number(sheet))


def _numeric_entry() -> Sheet:
    # An entry is white, and `vertical_2a` mixes its color with white.
    effects = ("horizontal_1", "diagonal_up_3", "vertical_2", "mixed_4")
    make, rows = _number("numeric_entry", _LEFT_OUT_OF_AN_ENTRY, {FillEffect: effects})
    other = {"use_display_tag": True, "display_tag": FLOAT}
    shown = make.variant(
        "display-tag",
        code(other),
        settings=other,
        size=_LONG,
        plain="long-plain",
        numbers={NUMBER: 1234, FLOAT: 56},
    )
    rows["Numbers"].append(Row("It shows another tag than it writes", (shown,), code=False))
    groups = {name: tuple(rows[name]) for name in GROUPS if rows[name]}
    sheet = Sheet(make.function, groups, {}, make.left_out, make.some)
    return replace(sheet, differs=_differs_of_a_number(sheet))


SHEETS: Mapping[str, Callable[[], Sheet]] = {
    "button": _button,
    "lamp": _lamp,
    "switch": _switch,
    "numeric_display": _numeric_display,
    "numeric_entry": _numeric_entry,
}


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
    found = _build(function, variant, program, THEME)
    if isinstance(found, str):
        raise Lacks(found)
    return found


@cache
def _build(function: str, variant: Variant, program: str, theme: sc.Theme) -> Built | str:
    """Return what `build` returns, or the text of its `Lacks`."""
    size = PROGRAMS[program].panel
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with sc.Panel(size, theme, tags=TAGS) as hmi, sc.Screen(1, "One", title_bar=False):
                add(function, variant, (MARGIN, MARGIN))
    except sc.LayoutError as error:
        return _PLACE.sub("", error.problems[0])
    (screen,) = hmi.screens
    (obj,) = (each for each in screen.objects if getattr(each, "name", "") == variant.key)
    assert isinstance(obj, StyledObject)
    found = _INSTEAD.search("\n".join(hmi.warnings))
    return Built(screen, obj, found[1] if found else None)


def stamp(function: str, variant: Variant, program: str) -> str:
    """Return a short text that changes with the screen that pycmore builds for *variant* and with the numbers of its tags.

    The screen has the colors of the theme and every setting of the object. The text does not change if `write_ea9` or
    `write_micro` writes the same screen in another way. Take the pictures again after such a change.
    """
    screen = build(function, variant, program).screen
    numbers = variant.all_numbers(finger=False), variant.finger
    text = repr((screen, numbers, variant.blinks))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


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
    picture = to_svg(screen, PROGRAMS[program].panel, values=variant.all_numbers())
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
    _, *objects = picture.split("<g>")
    # On CM5 and EA9, the background of the screen is an object too. It is as large as the panel.
    drawings = "".join(each for each in objects if "<title>StaticText ST_Page</title>" not in each)
    return _LENGTH.sub("", _TITLE.sub("", drawings))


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


def programs(sheet: Sheet) -> dict[str, Program]:
    """Return the programs that have the object of *sheet*, by their version. C-more Micro has no `switch`."""
    return {version: found for version, found in PROGRAMS.items() if available(sheet, version)}


def is_standard(sheet: Sheet, variant: Variant) -> bool:
    """Return whether *variant* only names what the object has without it."""
    if variant.plain is None:
        return False
    plain = sheet.variant(variant.plain)
    same = plain.all_numbers() == variant.all_numbers() and plain.finger == variant.finger
    if not same or plain.text != variant.text:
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
    `Sheet.differs` has the variant, somebody has looked at it already. Then only a note about blinking can be wrong.
    """
    for variant in available(sheet, program):
        if not (shown := pictures.get(variant.key)):
            yield f"{variant.key} has no picture."
            continue
        note = sheet.differs.get(variant.key, {}).get(program)
        if note == _STILL and len(shown) > 1:
            yield f"{variant.key} blinks, but its note says that it does not."
        if note == _BLINKS and len(shown) < 2:
            yield f"{variant.key} does not blink."
        if note is not None or variant.plain is None:
            continue
        if variant.blinks and len(shown) < 2:
            yield f"{variant.key} does not blink."
        replaced = build(sheet.function, variant, program).instead is not None
        if replaced or is_standard(sheet, variant):
            continue
        if list(shown) == list(pictures.get(variant.plain, ())):
            yield f"{variant.key} looks the same as {variant.plain}."
