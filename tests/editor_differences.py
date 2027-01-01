"""Put the objects that the editors made by themselves beside those of pycmore for the same tags.

An editor leaves out a setting that has its default. `both` gives such a setting the default that pycmore knows.
"""

from __future__ import annotations

import warnings
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pycmore.ea9 import _ea9_defaults, _micro
from pycmore.ea9._container import EA9, MICRO
from pycmore.ea9._object import StyledObject
from pycmore.ea9._records import ObjectRecord, parse_project
from pycmore.ea9._schema import SETTING_NAMES, Each, One
from pycmore.ea9.kinds import CLASSES
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    Panel,
    Popup,
    Screen,
    alarm_list,
    bar,
    box,
    brightness,
    button,
    circle,
    clock,
    gauge,
    lamp,
    language_button,
    line,
    numeric_display,
    numeric_entry,
    picture,
    picture_button,
    qr,
    recipe_button,
    recipe_table_button,
    screen_button,
    screen_list,
    selector,
    slider,
    switch,
    system_button,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    trend,
    up_down,
    valve,
    volume,
    when,
    write_ea9,
    write_micro,
)

from . import editor_objects as made

FIRST = 10
"""The number of the screen of `write_plain` with the first object."""
LIMITS = (0, 100)
UNKNOWN = "?"
"""The value of a setting that the editor left out, if pycmore does not know its default."""


Call = Callable[[tuple[str, ...], Path, Any], None]
PLAIN: Mapping[str, Call] = {
    "NumericEntry": lambda t, f, at: numeric_entry("L", tag=t[0], at=at),
    "NumericDisplay": lambda t, f, at: numeric_display("L", tag=t[0], at=at),
    "IncDecValue": lambda t, f, at: up_down("L", tag=t[0], step=1, at=at),
    "Slider": lambda t, f, at: slider("L", tag=t[0], limits=LIMITS, at=at),
    "AnalogMeter": lambda t, f, at: gauge("L", tag=t[0], limits=LIMITS, at=at),
    "BarMeter": lambda t, f, at: bar("L", tag=t[0], limits=LIMITS, at=at),
    "Thumbwheel": lambda t, f, at: thumbwheel("L", tag=t[0], at=at),
    "RadioButton": lambda t, f, at: selector("L", tag=t[0], states={1: "a", 2: "b"}, at=at),
    "LookupText": lambda t, f, at: text_lookup("L", tag=t[0], at=at),
    "MultiStateIndicator": lambda t, f, at: text_display("L", tag=t[0], states={1: "a"}, at=at),
    "MultiStateBitmap": lambda t, f, at: picture(tag=t[0], states={1: f}, at=at),
    "LineTrendGraph": lambda t, f, at: trend("L", tag=t[0], limits=LIMITS, minutes=1, at=at),
    "Recipe": lambda t, f, at: recipe_button("L", values=dict.fromkeys(t or ("S16",), 0), at=at),
    "PushButton": lambda t, f, at: button("L", tag=t[0], at=at),
    "Switch": lambda t, f, at: switch("L", tag=t[0], at=at),
    "IndicatorButton": lambda t, f, at: button("L", tag=t[0], lamp=t[1], at=at),
    "TriStateSwitch": lambda t, f, at: selector("L", tags={t[0]: "a", t[1]: "b"}, off="o", at=at),
    "IndicatorLight": lambda t, f, at: lamp("L", tag=t[0], at=at),
    "GraphicIndicatorLight": lambda t, f, at: lamp("L", tag=t[0], look="lock", at=at),
    "ValveIndicator": lambda t, f, at: valve("L", opened=t[0], closed=t[1], at=at),
    "TextEntry": lambda t, f, at: text_entry("L", tag=t[0], at=at),
    "DynamicText": lambda t, f, at: text_display("L", tag=t[1], at=at),
    "Line": lambda t, f, at: line(at=at),
    "Rectangle": lambda t, f, at: box(at=at),
    "Circle": lambda t, f, at: circle(at=at),
    "StaticText": lambda t, f, at: text("L", at=at),
    "AnalogClock": lambda t, f, at: clock("L", look="analog", at=at),
    "DigitalClock": lambda t, f, at: clock("L", at=at),
    "ChangeScreen": lambda t, f, at: screen_button("L", to=1, at=at),
    "ScreenSelector": lambda t, f, at: screen_list(to=[1], at=at),
    "AdjustContrast": lambda t, f, at: brightness("L", at=at),
    "SetLanguage": lambda t, f, at: language_button("L", language=1, at=at),
    "VolumeControl": lambda t, f, at: volume("L", at=at),
    "ActiveScreenSaver": lambda t, f, at: system_button("L", action="screen_off", at=at),
    "IncDecHour": lambda t, f, at: system_button("L", action="hour_up", at=at),
    "AlarmMessage2": lambda t, f, at: alarm_list(at=at),
    "QR": lambda t, f, at: qr("https://example.com", at=at),
    "CallRecipe": lambda t, f, at: recipe_table_button(
        "L", sheet=made.SHEET, recipes={"White": {"S16": 1}, "Rye": {"S16": 2}}, at=at
    ),
    # `write_plain` adds the window that this button opens.
    "ShowPopupWindow": lambda t, f, at: button("Open", tag=t[0], action="set_on", at=at),
    "StaticBitmap": lambda t, f, at: picture(f, at=at),
    "AnimationBitmap": lambda t, f, at: picture(f, visible=when("BIT_1", "==", 1), at=at),
    "DynamicBitmap": lambda t, f, at: picture(tag=t[0], on=f, off=f, at=at),
    "BitmapButton": lambda t, f, at: picture_button(f, tag=t[0], lamp=t[1], at=at),
}
"""The simplest call of pycmore for each type, with the tags of the entry."""
NAMES = {kind.name: name for name, kind in _micro.TYPES.items()}
"""The name in EA9 of each type of C-more Micro."""


@dataclass(frozen=True)
class Both:
    """The settings of two objects of one type, with the same tags: the one of the editor and the one of pycmore."""

    type_name: str
    tags: tuple[str, ...]
    editor: Mapping[str, Any]
    pycmore: Mapping[str, Any]

    @property
    def tag(self) -> str:
        return self.tags[0] if self.tags else ""

    def pair(self, setting: str) -> tuple[Any, Any]:
        """Return the value of the editor and that of pycmore. It is None if a file does not have the setting."""
        return self.editor.get(setting), self.pycmore.get(setting)

    def differences(self) -> set[str]:
        return {
            setting
            for setting in {*self.editor, *self.pycmore}
            if self.pair(setting)[0] != self.pair(setting)[1]
        }


def type_of(entry: made.Entry) -> str:
    return NAMES.get(entry.type_name, entry.type_name)


def has_call(entry: made.Entry, micro: bool) -> bool:
    """Return False for an object that no call of pycmore makes."""
    if micro and entry.type_name == "ScreenSelector":
        return False  # pycmore makes a button for each screen instead.
    return type_of(entry) != "Recipe" or bool(entry.tags)  # A recipe needs a tag.


def objects(file: Path, micro: bool) -> dict[int, list[ObjectRecord]]:
    """Return the objects of each screen in *file*."""
    project = parse_project(file.read_bytes(), MICRO if micro else EA9)
    return {screen.number: list(screen.objects) for screen in project.screens}


def of_the_editor(project: str, micro: bool) -> list[tuple[made.Entry, ObjectRecord]]:
    """Return each entry of *project* with the object that the editor made."""
    entries = made.entries(project, micro)
    # The objects before these are the text and the background of `write_blank`.
    found = objects(made.fixture(project, micro), micro)[1][-len(entries) :]
    assert [obj.type_name for obj in found] == [entry.type_name for entry in entries]
    return list(zip(entries, found, strict=True))


def write_plain(path: Path, entries: list[made.Entry], micro: bool) -> None:
    """Write a project with a screen for each of *entries* that `PLAIN` can make."""
    file = path.with_name("picture.bmp")
    file.write_bytes(made.picture())
    at = (4, 4, 300, 220) if micro else (4, 4, 400, 300)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with Panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=made.TAGS) as hmi:
            with Screen(1, "One", title_bar=False):
                text("x", at=(2, 2, 40, 30))
            for number, entry in enumerate(entries, FIRST):
                if has_call(entry, micro):
                    with Screen(number, f"S{number}", title_bar=False):
                        PLAIN[type_of(entry)](entry.tags, file, at)
                if type_of(entry) == "ShowPopupWindow":
                    with Popup(4, "Plain", tag=entry.tags[0]):
                        text("y", at=(2, 2, 40, 30))
        (write_micro if micro else write_ea9)(path, hmi)


def values_of(record: ObjectRecord, micro: bool) -> dict[str, Any]:
    """Return the value of each setting of *record*, with the default of each one that the file does not have."""
    values: dict[int, Any] = {item.id: item.value for item in record.properties}
    name = NAMES.get(record.type_name, record.type_name)
    cls = CLASSES[name]
    kind = _micro.TYPES.get(name)
    for prop in cls.SETTINGS:
        array = isinstance(prop.rule, Each) and not isinstance(prop.rule, One)
        if prop.id in values or array or (micro and not (kind and kind.accepts(prop.id))):
            continue
        default = _default(cls, prop.path, prop.id, micro)
        values[prop.id] = UNKNOWN if default is None else _raw(prop.rule, default)
    named = {_setting(cls, key): value for key, value in values.items()}
    assert len(named) == len(values)
    return named


def _default(cls: type[StyledObject], path: str, key: int, micro: bool) -> Any:
    if not micro:
        return _ea9_defaults._default(cls, path)
    kind = _micro.TYPES[cls.__name__]
    usual = _micro._DEFAULTS.get(path, _micro._DEFAULTS.get(path.rpartition(".")[2]))
    return kind.defaults.get(key, kind.unusual_defaults.get(key, usual))


def _raw(rule: Any, value: Any) -> Any:
    try:
        return rule.encode(value)
    except (TypeError, ValueError, AttributeError):
        return value  # A font or a text, which every call sets.


def _setting(cls: type[StyledObject], key: int) -> str:
    """Return the path of the setting *key*, or else its name or its ID."""
    path = next((prop.path for prop in cls.SETTINGS if prop.id == key), None)
    return path or SETTING_NAMES.get(key, f"{key:#06x}")


def both(project: str, micro: bool, folder: Path) -> Iterator[Both]:
    """Yield each object of the editor in *project* with that of pycmore. *folder* gets the project of pycmore."""
    found = of_the_editor(project, micro)
    path = folder / ("plain.mgp" if micro else "plain.eap9")
    write_plain(path, [entry for entry, _ in found], micro)
    screens = objects(path, micro)
    for number, (entry, theirs) in enumerate(found, FIRST):
        if has_call(entry, micro):
            # A `StaticText` of the background can come first.
            ours = [obj for obj in screens[number] if obj.type_name == entry.type_name][-1]
            yield Both(type_of(entry), entry.tags, values_of(theirs, micro), values_of(ours, micro))
