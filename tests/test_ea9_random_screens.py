"""Random old screens, their script, and what the operator then sees and can press.

A guess of `pycmore.ea9._script` may change nothing for the operator without a word in the script. The other tests
check the cases that somebody thought of. This one makes screens as a person could have drawn them, also careless
ones, writes them as an old project, runs its script, and compares the two projects object by object.

The test runs the script in memory, because each file of a project takes seconds in Jet. To search with more screens
and with files, call `faults` with a folder and other seeds.
"""

from __future__ import annotations

import contextlib
import os
import random
import re
import runpy
import warnings
from collections import Counter
from collections.abc import Generator, Iterable, Iterator, Mapping
from dataclasses import replace
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._object import Caption, Label, StyledObject, Unread, Visibility, get_field
from pycmore.ea9._overlaps import press_both
from pycmore.ea9._palette import hue
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._rows import has_middle
from pycmore.ea9._schema import Condition, Frame, LabelPosition
from pycmore.ea9._script import made_script
from pycmore.ea9._values import first_text
from pycmore.ea9.kinds.buttons import ButtonAction, IndicatorButton, PushButton
from pycmore.ea9.kinds.shapes import Rectangle
from pycmore.ea9.micro import ScreenProject, read_micro
from pycmore.ea9.objects import (
    ChangeScreen,
    IndicatorLight,
    NumericDisplay,
    RawObject,
    StaticText,
)
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    Font,
    LayoutWarning,
    Panel,
    PanelSize,
    Screen,
    read_ea9,
    write_ea9,
    write_micro,
)

from .test_ea9_script import execute, screens_of

BITS = [f"BIT_{n}" for n in range(1, 13)] + ["FAN_START", "FAN_STOP", "HORN_OFF", "STOP"]
WORDS = [f"WORD_{n}" for n in range(1, 7)]
TAGS = {name: Tag(name, TagDataType.DISCRETE) for name in BITS}
TAGS |= {name: Tag(name, TagDataType.SIGNED_INT_16) for name in WORDS}
RED, YELLOW, GREEN, BLUE = 16, 19, 32, 48
HEADINGS = ("LINE", "PUMP", "Mixer", "Washer", "Page", "TANK")
LINKS = (
    "Back",
    "Next",
    "<<",
    ">>",
    "Return",
    "Weiter",
    "Zurück",
    "Menu",
    "Main",
    "Alarms",
    "Setup",
)
PRESSES = (
    "Start",
    "Stop",
    "ON",
    "OFF",
    "Halt",
    "Fan ON",
    "Fan stop",
    "Horn off",
    "Go",
    "Reset",
    "Auto",
)
STATES = ("Runs", "ON", "OFF", "Leak", "Full")
# A button for a tag has a field for the password, and a button for a screen has not.
PROTECTIONS = {"PASSWORD": Property(0x141B, True), "INTERLOCK": Property(0x13ED, True)}
ARROWS = {"<<": "back", ">>": "next"}

# The old screens


def _shown(obj: StyledObject, *, micro: bool) -> StyledObject:
    """Return *obj* with the option that it needs for its condition. Without it, C-more turns the condition off."""
    if isinstance(obj, Rectangle | StaticText) and obj.visibility.enabled and not micro:
        return replace(obj, advanced=True)
    return obj


class _Artist:
    """Draws one screen."""

    def __init__(self, seed: int, number: int, count: int, size: PanelSize) -> None:
        self.random = random.Random(f"{seed} {number}")
        self.number, self.count, self.size = number, count, size
        self.objects: list[StyledObject] = []

    def chance(self, part: float) -> bool:
        return self.random.random() < part

    def rect(self, x: int, y: int, width: int, height: int, by: int = 4) -> Rect:
        """Return a rectangle that is out of line by up to *by* pixels, on the panel."""
        x, y = (max(0, side + self.random.randint(-by, by)) for side in (x, y))
        width, height = (max(12, side + self.random.randint(-by, by)) for side in (width, height))
        x, y = min(x, self.size.width - 12), min(y, self.size.height - 12)
        return Rect(x, y, min(width, self.size.width - x), min(height, self.size.height - y))

    def face(self, text: str | None, size: int = 9) -> Caption:
        colors: dict[str, Any] = {}
        if self.chance(0.25):
            colors["back_color"] = self.random.choice([RED, YELLOW, GREEN, BLUE, 12, 9])
        if self.chance(0.1):
            colors["text_color"] = self.random.choice([RED, BLUE, 0])
        shown: Any = text
        if text and self.chance(0.08):
            shown = (text, f"{text} DE", *[text] * 7)
        font = None if self.chance(0.03) else Font("Arial", size)
        return Caption(text=shown, font=font, **colors)

    def common(self) -> dict[str, Any]:
        """Return the settings that every object can have."""
        found: dict[str, Any] = {}
        if self.chance(0.12):
            tag, wanted = self.random.choice(BITS), float(self.chance(0.8))
            found["visibility"] = Visibility(True, tag, Condition.EQUAL, wanted)
        return found

    def add(self, kind: type[StyledObject], rect: Rect, **options: Any) -> StyledObject:
        name = f"{kind.__name__}{len(self.objects) + 1}"
        if self.chance(0.12):
            name = self.random.choice(
                ["Kessel {}", "ST_Page {}", "SB_Back{}", "ST_Title{}", "Box {}"]
            )
            name = name.format(len(self.objects) + 1)
        if kind is not Rectangle and self.chance(0.1):
            frames = (
                [Frame.SIMPLE, Frame.THREE_D_1] if self.size.micro else [Frame.NONE, Frame.SIMPLE]
            )
            options["frame"] = self.random.choice(frames)
        obj = _shown(kind(name, rect, **{**self.common(), **options}), micro=self.size.micro)
        self.objects.append(obj)
        return obj

    def text(self, text: str, rect: Rect, size: int = 9, **options: Any) -> None:
        self.add(StaticText, rect, content=self.face(text, size), **options)

    def link(self, text: str, rect: Rect) -> None:
        to = self.random.randint(1, self.count)
        self.add(ChangeScreen, rect, content=self.face(text), screen=to)

    def thing(self, rect: Rect) -> None:
        """Add an object for a tag, or a text."""
        kind = self.random.choice(
            ["press", "press", "press", "lit", "lamp", "lamp", "number", "text"]
        )
        known = self.random.choice(BITS)
        if kind == "press":
            face = self.face(self.random.choice(PRESSES))
            on = self.face(first_text(face.text)) if self.chance(0.2) else face
            action = self.random.choice([ButtonAction.MOMENTARY_ON, *ButtonAction])
            self.add(
                PushButton, rect, off=face, on=replace(on, text=face.text), tag=known, action=action
            )
        elif kind == "lit":
            word = self.random.choice(PRESSES)
            off, on = self.face(word), self.face(self.random.choice([word, "Runs"]))
            action = self.random.choice([*ButtonAction])
            lamp = self.random.choice([bit for bit in BITS if bit != known])
            self.add(IndicatorButton, rect, off=off, on=on, tag=known, lamp=lamp, action=action)
        elif kind == "lamp":
            word = self.random.choice(STATES)
            off, on = self.face(self.random.choice([word, "Idle"])), self.face(word)
            self.add(IndicatorLight, rect, off=off, on=on, tag=known, label=self.label())
        elif kind == "number":
            self.add(NumericDisplay, rect, tag=self.random.choice(WORDS), label=self.label())
        else:
            self.text(self.random.choice(["Speed", "rpm", "Note", "Water"]), rect)

    def label(self) -> Label:
        shown = self.chance(0.6)
        text = self.random.choice(["Pump", "Level", "Speed"]) if shown else None
        return Label(shown=shown, text=text, font=Font("Arial", 9))

    def cover(self, below: Rect) -> None:
        """Put an object on another one: in the same place, on a part of it, or as a mark on it."""
        way = self.random.choice(["same", "part", "mark", "larger", "strip"])
        x, y, width, height = below.x, below.y, below.width, below.height
        rect = {
            "same": self.rect(x, y, width, height, 2),
            "part": self.rect(x + width // 2, y + height // 3, width, height),
            "mark": self.rect(x + width // 2, y + height // 2, 14, 14, 2),
            "larger": self.rect(max(0, x - 15), max(0, y - 15), width + 30, height + 30, 2),
            "strip": self.rect(x, y + height - 8, width, 14, 2),
        }[way]
        shown = Visibility(True, self.random.choice(BITS), Condition.EQUAL, 1.0)
        options: dict[str, Any] = {"visibility": shown} if self.chance(0.8) else {}
        kind = self.random.choice(["text", "text", "press", "box", "link"])
        if kind == "text":
            self.text(self.random.choice(["LOCKED", "Wait"]), rect, **options)
        elif kind == "press":
            face = self.face("Save first")
            self.add(
                PushButton, rect, off=face, on=face, tag=self.random.choice(BITS),
                action=ButtonAction.SET_ON, **options,
            )  # fmt: skip
        elif kind == "box":
            self.add(Rectangle, rect, fill=self.chance(0.7), **options)
        else:
            self.link(self.random.choice(LINKS), rect)

    def draw(self) -> ea9_objects.Screen:
        wide, high = self.size.width, self.size.height
        top = 40
        has_bar = self.chance(0.1)
        if not (self.size.micro or has_bar) and self.chance(0.3):
            whole = Rect(0, 0, wide, high)
            name = self.random.choice(["Background", "ST_Page", "Text1"])
            area = Caption(text=" ", back_color=self.random.choice([7, 9, BLUE]))
            self.objects.append(StaticText(name, whole, content=area, frame=Frame.NONE))
        if has_bar:
            self.title_bar()
            top = 62
        elif self.chance(0.85):
            text = f"{self.random.choice(HEADINGS)} {self.number if self.chance(0.95) else 1}"
            left = self.random.choice([4, wide // 4])
            width = self.random.choice([100, 200, wide - left])
            beside = self.chance(0.3)
            if beside:
                width = min(width, wide - 110 - left)
            self.text(text, self.rect(left, 4, width, 26, 3), 14)
            if beside:
                self.link(self.random.choice(LINKS), self.rect(wide - 95, 3, 90, 48, 2))
                top = 60
        columns, rows = self.random.randint(1, 4), self.random.randint(1, 1 + (high > 300))
        cell, line = wide // columns, (high - top - 60) // rows
        for n in range(columns * rows):
            if self.chance(0.85):
                x, y = n % columns * cell, top + n // columns * line
                width = self.random.choice([cell - 14, min(cell - 14, 100)])
                self.thing(self.rect(x + 7, y + 6, width, min(line - 14, 100)))
        places = [8, wide - 98, 118, 228, 0]
        for x in self.random.sample(
            places[: 5 if self.chance(0.1) else 4], self.random.randint(0, 3)
        ):
            self.link(self.random.choice(LINKS), self.rect(x, high - 54, 90, 50))
        if self.objects and self.chance(0.35):
            buttons = [each for each in self.objects if isinstance(each, ChangeScreen)]
            below = self.random.choice(buttons if buttons and self.chance(0.6) else self.objects)
            if below.rect.width < wide:
                self.cover(below.rect)
        if self.objects and self.chance(0.15):
            inside = self.random.choice(self.objects).rect
            x, y = max(0, inside.x - 6), max(0, inside.y - 6)
            around = self.rect(x, y, inside.width + 12, inside.height + 12, 1)
            frame = Rectangle(f"Box{len(self.objects) + 1}", around, fill=self.chance(0.5))
            self.objects.insert(self.random.choice([0, len(self.objects)]), frame)
        if not self.objects:
            self.text("Empty", Rect(50, 50, 100, 30))
        return ea9_objects.Screen(
            self.number, f"Screen {self.number}", tuple(self.objects), panel=self.size
        )

    def title_bar(self) -> None:
        """Add the title bar that `Screen` makes, as in a project that pycmore wrote."""
        others = [number for number in range(1, self.count + 1) if number != self.number]
        ways = [way for way in ("back", "next") if others and self.chance(0.6)]
        links: dict[str, Any] = {way: self.random.choice(others) for way in ways}
        with Panel(self.size) as hmi:
            with Screen(self.number, f"Screen {self.number}", **links):
                pass
            for number in sorted({*links.values()}):
                with Screen(number, f"Page {number}"):
                    pass
        self.objects += [each for each in hmi.screens[0].objects if isinstance(each, StyledObject)]

    def protected(self, screen: ea9_objects.Screen) -> ea9_objects.Screen:
        """Return *screen*, as a reader returned it, with what pycmore reads and cannot write."""

        def changed(obj: Any) -> Any:
            if isinstance(obj, PushButton | IndicatorButton) and self.chance(0.1):
                obj = replace(obj, password=True)
            if isinstance(obj, ChangeScreen) and self.chance(0.1):
                extra = PROTECTIONS[self.random.choice([*PROTECTIONS])]
                obj = replace(obj, extra=(*obj.extra, extra))
            if self.chance(0.02):
                rect = (obj.rect.x, obj.rect.y, obj.rect.right, obj.rect.bottom)
                return RawObject(ObjectRecord("TxScrollText", rect, ()))
            if self.chance(0.03):
                obj = replace(obj, unread=(*obj.unread, Unread("NEW", 7, "It is 7.", None)))
            return obj

        return replace(screen, objects=tuple(map(changed, screen.objects)))


# The comparison


def overlap(one: Rect, other: Rect) -> bool:
    """Return whether the two rectangles overlap by more than their edges.

    Careless drawing makes two neighbours overlap by up to 12 pixels, and the script puts them side by side. It is no
    such edge if one of them is inside the other one in that direction, as a mark on a button is.
    """
    sides = ((one.x, one.right, other.x, other.right), (one.y, one.bottom, other.y, other.bottom))
    for start, end, first, last in sides:
        within = start <= first and last <= end or first <= start and end <= last
        shared = min(end, last) - max(start, first)
        if shared <= 0 or (shared <= 12 and not within):
            return False
    return True


def _word(obj: StyledObject, path: str) -> str:
    text = " ".join(first_text(get_field(obj, path)).casefold().split())
    return ARROWS.get(text, text)


TEXTS = ("content.text", "off.text", "on.text", "label.text")


def _texts(obj: StyledObject) -> list[str]:
    return [path for path in TEXTS if path in {prop.path for prop in obj.SETTINGS}]


def _what(obj: StyledObject) -> tuple[Any, ...]:
    """Return what *obj* is for the operator: its type, its tags, its action, its condition, its target and its texts."""
    shows = obj.visibility
    return (
        type(obj).__name__,
        tuple(name for _, name, _ in obj.used_tags()),
        getattr(obj, "action", None),
        (shows.tag, shows.condition, shows.value) if shows.enabled else None,
        (getattr(obj, "screen", None) or 0) % 100,
        tuple(_word(obj, path) for path in _texts(obj)),
        getattr(obj, "fill", None),
    )


def _colors_only(obj: StyledObject) -> bool:
    """Return whether *obj* only colors the page or the title bar. The theme decides that."""
    return isinstance(obj, StaticText) and not first_text(obj.content.text).strip()


# What may differ without a word at the object. Everything else needs one.
ALLOWED = {
    # The top of the script says for all objects that the theme decides these.
    "frame", "font", "text_color", "back_color", "back_effect", "alignment", "position", "on_color", "off_color",
    "line_color",
    # `_what` and the other checks here compare these.
    "name", "text", "screen", "enabled", "tag", "condition", "value", "action", "lamp",
    # `write_ea9` sets it for each shape that has a tag or a condition, and each text that has a condition.
    "advanced",
}  # fmt: skip


def _differences(old: StyledObject, new: StyledObject, said: str, top: str) -> Iterator[str]:
    """Yield what differs between two objects with the same `_what`, if the script does not say it.

    *said* has the comments and the code of the screen, and *top* the docstring.
    """
    listed = _colors_of(old, top)
    if old.name.startswith("Kessel") and new.name != old.name and "name was" not in said:
        yield f"the name is {new.name}"
    for prop in old.SETTINGS:
        before, after = get_field(old, prop.path), get_field(new, prop.path)
        last = prop.path.rpartition(".")[2]
        if last not in ALLOWED and before != after and before is not None:
            if f"{prop.path} was" not in said:
                yield f"{prop.path} was {before!r} and is {after!r}"
        if prop.path == "on.back_color" and hue(before) == "green":
            continue  # A lamp that is on is pale green in the theme. The check below finds one that never lights.
        if last.endswith("color") and (color := hue(before)) and color != hue(after):
            shown = last != "text_color" or _word(old, f"{prop.path.rpartition('.')[0]}.text")
            if shown and color not in listed:
                yield f"{prop.path} was {color}"
    if isinstance(old, PushButton | IndicatorButton | IndicatorLight):
        for part, default in (
            ("text_color", 0),
            ("back_color", 12),
        ):  # The colors that the editor starts with.
            colors = (get_field(old, f"{state}.{part}") for state in ("on", "off"))
            on, off = (default if color is None else color for color in colors)
            still = get_field(new, f"on.{part}") != get_field(new, f"off.{part}")
            if on != off and not still:
                # "red text when on" says already that the button showed its state.
                if not any(word and word in listed for word in ("when ", hue(on), hue(off))):
                    yield f"{part} no longer shows its state"
    if any(each.setting == "NEW" for each in old.unread) and "NEW was 7" not in said:
        yield "NEW"


def _colors_of(obj: StyledObject, top: str) -> str:
    """Return the colors that the list at the top of the script has for *obj*. An entry names its text or its name."""
    names = {
        obj.name,
        *(" ".join(first_text(get_field(obj, path)).split()) for path in _texts(obj)),
    }
    entries = top.partition("a color that the theme leaves out:")[2].split(" - ")
    pairs = (re.fullmatch(r'\w+ "(.*?)": (.*)', each.strip()) for each in entries)
    return ", ".join(found[2] for found in pairs if found and found[1] in names)


def _gone(obj: StyledObject) -> Iterator[str]:
    """Yield the password, the interlock and the translations of *obj*, which pycmore cannot write, as in a comment."""
    yield from (f"{name} was True" for name, item in PROTECTIONS.items() if item in obj.extra)
    if getattr(obj, "password", False):
        yield "password was True"
    for path in _texts(obj):
        text = get_field(obj, path)
        if isinstance(text, tuple) and len({*text}) > 1:
            yield f"{path} was ("


def _compare(
    old: ea9_objects.Screen, new: ea9_objects.Screen, code: str, top: str, size: PanelSize
) -> Iterator[str]:
    """Yield what an operator loses or gets with the screen *new*, if its *code* and the *top* do not say it."""
    said = re.sub(r"\s+", " ", re.sub(r"\n\s*#", " ", code))
    before = [o for o in old.objects if isinstance(o, StyledObject) and not _colors_only(o)]
    after = [o for o in new.objects if isinstance(o, StyledObject) and not _colors_only(o)]
    here = {}
    free = list(after)
    # Of two objects that are alike, the name says which is which.
    for obj in sorted(before, key=lambda o: all(o.name != each.name for each in after)):
        alike = [o for o in free if _what(o) == _what(obj)]
        found = next((o for o in alike if o.name == obj.name), alike[0] if alike else None)
        if found is not None:
            free.remove(found)
            here[id(obj)] = found
            yield from (f"{obj.name}: {each}" for each in _differences(obj, found, said, top))
        elif not _is_missing(obj, code):
            yield f"{obj.name} is gone: {_what(obj)}"
    yield from (f"{obj.name} is new: {_what(obj)}" for obj in free)
    listed = [each for each in top.split(" - ") if each.startswith(f"screen {new.number} ")]
    for what, times in Counter(w for o in before if id(o) in here for w in _gone(o)).items():
        if said.count(what) < times:
            yield f"{times} times {what}"
        found = [re.search(rf"{re.escape(what)}(?:.*, (\d+) times)?", each) for each in listed]
        if what.endswith("True") and sum(int(each[1] or 1) for each in found if each) < times:
            yield f"{times} times {what}, at the top"
    others = [each for each in old.objects if isinstance(each, RawObject)]
    if said.count("no call for ScrollText") != len(others):
        yield f"{len(others)} times ScrollText"
    counts = Counter(_what(obj) for obj in before)
    pairs = [
        (one, other)
        for n, one in enumerate(before)
        for other in before[n + 1 :]
        if id(one) in here and id(other) in here
        # Two objects that are alike can change places.
        if counts[_what(one)] == counts[_what(other)] == 1
    ]
    order = {id(obj): n for n, obj in enumerate(new.objects)}
    for one, other in pairs:
        lower, upper = here[id(one)], here[id(other)]
        names = f"{one.name} and {other.name}"
        if overlap(one.rect, other.rect):
            if isinstance(one, Rectangle) and not has_middle(one.rect, other.rect):
                continue  # A frame gets the size of the objects inside it, and it lies below this one.
            if not overlap(lower.rect, upper.rect):
                yield f"{names} no longer overlap"
            elif order[id(lower)] > order[id(upper)]:
                yield f"{names} have the other order"
        elif overlap(lower.rect, upper.rect):
            yield f"{names} overlap now"
    for obj in after:
        inside = obj.rect.right <= size.width and obj.rect.bottom <= size.height
        if not inside and "at=" not in said:
            yield f"{obj.name} is not on the panel"


def _is_missing(obj: StyledObject, code: str) -> bool:
    """Return whether the call of *obj* is only a comment. The call leaves out a text such as ON, the default."""
    calls = re.findall(r"Missing:.*?(?=\n *[a-z])", f"{code}\n    end", re.S)
    tags = [name for _, name, _ in obj.used_tags()]
    texts = [text for path in _texts(obj) if (text := first_text(get_field(obj, path)))]
    flat = (re.sub(r"\s*#\s*", " ", each) for each in calls)
    return any(
        all(f'"{tag}"' in each for tag in tags)
        and (not texts or any(f'"{text}"' in each for text in texts))
        for each in flat
    )


@contextlib.contextmanager
def _in_folder(folder: Path) -> Generator[None]:
    before = os.getcwd()
    os.chdir(folder)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", LayoutWarning)
            yield
    finally:
        os.chdir(before)


def faults(seed: int, count: int, *, micro: bool, folder: Path | None = None) -> list[str]:
    """Draw *count* random screens and run their script. Return what the script hides.

    With *folder*, write the old project there and read it, and do the same with the project of the script.
    """
    size = PANEL_EA3_4IN if micro else PANEL_7IN
    suffix, write, read = (
        (".mgp", write_micro, read_micro) if micro else (".eap9", write_ea9, read_ea9)
    )
    old = Path(f"old{suffix}")
    artists = [_Artist(seed, number, count, size) for number in range(1, count + 1)]
    with _in_folder(folder or Path.cwd()):
        drawn = [each.draw() for each in artists]
        if folder:
            write(old, drawn, TAGS)
            project = read(old)
        else:
            project = ScreenProject(size, tuple(drawn), TAGS, (), path=old)
        screens = [a.protected(s) for a, s in zip(artists, project.screens, strict=True)]
        project = replace(project, screens=tuple(screens))
        script = made_script(project)
        if script.problems:
            return [f"seed {seed}: {each}" for each in script.problems]
        if folder:
            Path("new.py").write_text(script.text, encoding="utf-8")
            runpy.run_path("new.py")
            after = read(f"old tidy{suffix}").screens
        else:
            after = screens_of(script, project)
    top, _, body = script.text.partition("\nfrom ")
    blocks = re.split(r"\n    with Screen\(", body.partition("\nhmi.")[0])[1:]
    found = []
    for one, other, block in zip(screens, after, blocks, strict=True):
        found += [
            f"seed {seed}, screen {one.number}: {each}"
            for each in _compare(one, other, block, " ".join(top.split()), size)
        ]
    return found


@pytest.mark.parametrize(("seed", "micro"), [(5, True), (4, False)], ids=["micro", "ea9"])
def test_the_script_hides_no_change_of_a_random_screen(seed: int, micro: bool) -> None:
    assert faults(seed, 25, micro=micro) == []


# Objects in nearly one place

PLACE = Rect(10, 10, 110, 60)
# Four buttons around a gap. No line goes between them, so rows and columns do not work.
AROUND = {
    "Go": Rect(10, 155, 150, 45),
    "Fill": Rect(170, 155, 60, 70),
    "Up": Rect(80, 235, 150, 33),
    "Down": Rect(10, 210, 60, 58),
}


def _crowd(seed: int, *, micro: bool) -> dict[str, StyledObject]:
    """Return two to four objects that somebody put into one place by hand, and maybe one that lies above or below them.

    The keys are their texts, or the names of the boxes. The lowest one comes first. Some screens have nothing else, so
    that rows and columns work there. Many buttons have a label, which is no part of what an operator can press.
    """
    rng = random.Random(f"crowd {seed}")

    def near() -> Rect:
        if alone:
            # Rows and columns also make a stack of objects that are 12 pixels apart.
            return Rect(PLACE.x, PLACE.y + rng.choice([0, 12]), PLACE.width, 44)
        off = [rng.choice([0, 0, 0, 0, 0, -2, -1, 1, 2]) for _ in range(4)]
        return Rect(PLACE.x + off[0], PLACE.y + off[1], PLACE.width + off[2], PLACE.height + off[3])

    proven, boxes = rng.random() < 0.3, rng.random() < 0.3
    texts = rng.sample(["Start", "Jog", "Reset", "Auto"], 4)
    # Only the first one of these three gets the role of a Stop.
    texts.insert(rng.choice([0, 0, 1, 4]), rng.choice(["Stop", "E-STOP", "Pump Stop"]))
    found: dict[str, StyledObject] = {}

    def button(text: str, rect: Rect, *, plain: bool = False, **options: Any) -> None:
        face = Caption(text=text, font=Font("Arial", 9))
        tag = f"BIT_{len(found) + 1}"
        plain = plain or text == "Stop"
        action = rng.choice(
            [ButtonAction.MOMENTARY_ON, ButtonAction.MOMENTARY_ON, ButtonAction.TOGGLE]
        )
        look: Any = {"on": face, "off": face, "tag": tag, **options}
        kind = rng.random()
        if 0.3 <= kind < 0.45 and not plain:
            found[text] = StaticText(text, rect, content=face, **options)
            return
        if not plain and rng.random() < 0.6:
            font = Font("Arial", rng.choice([9, 20]))
            position = rng.choice([LabelPosition.TOP, LabelPosition.BOTTOM])
            look["label"] = Label(True, text, font=font, position=position)
        if kind < 0.15 and not plain:
            found[text] = IndicatorLight(text, rect, **look)
        elif kind < 0.3 and not plain:
            found[text] = IndicatorButton(text, rect, lamp="BIT_8", action=action, **look)
        else:
            action = ButtonAction.MOMENTARY_ON if plain else action
            found[text] = PushButton(text, rect, action=action, **look)

    beside = Rect(PLACE.x + 60, PLACE.y + 40, PLACE.width, PLACE.height)
    crosses = None if micro or boxes else rng.choice([None, None, "below", "above"])
    alone = not (crosses or boxes) and rng.random() < 0.6
    if crosses == "below":
        button("Beside", beside)
    for n in range(rng.choice([2, 2, 3, 4])):
        shows = Visibility(True, f"BIT_{n + 7}", Condition.EQUAL, 1.0)
        if proven:
            shows = Visibility(True, "WORD_1", Condition.EQUAL, float(n))
        # `write_micro` refuses an object that always lies above another one.
        if rng.random() < 0.2 and not (micro and n):
            shows = Visibility()
        if boxes:
            found[f"R{n}"] = Rectangle(f"R{n}", near(), visibility=shows)
        else:
            button(texts[n], near(), visibility=shows)
    if boxes and not micro:
        button("Above", Rect(20, 20, 60, 40))
    if crosses == "above":
        button("Beside", beside)
    if not alone:
        for text, rect in AROUND.items():
            button(text, rect, plain=True)
    return {key: _shown(obj, micro=micro) for key, obj in found.items()}


def _named_pairs(warned: Iterable[str]) -> set[frozenset[str]]:
    """Return the texts of each two objects for which one of *warned* says that a press works only the upper one."""
    two = re.compile(
        r'Screen \d+ "[^"]*": \w+ "([^"]*)".* overlaps \w+ "([^"]*)".* A press there works only '
    )
    return {frozenset(found.groups()) for each in warned if (found := two.match(each))}


def _stacks(code: str, keys: Iterable[str]) -> Iterator[list[str]]:
    """Yield those of *keys* that are in each `stack` with ``at=`` of *code*, with the highest one first."""
    for _, inside in re.findall(r"^( *)with stack\(at=.*\n((?:\1 .*\n)*)", code, re.M):
        if inside:
            places = {key: inside.find(f'"{key}"') for key in keys}
            yield sorted((key for key in keys if places[key] >= 0), key=places.__getitem__)


def crowd_faults(seeds: Iterable[int], *, micro: bool, exact: bool) -> list[str]:
    """Run the script of a project with a screen for each `_crowd`. Return what the script says wrongly, or hides."""
    size = PANEL_EA3_4IN if micro else PANEL_7IN
    crowds = {seed: _crowd(seed, micro=micro) for seed in seeds}
    pages = [
        ea9_objects.Screen(n, f"Page {n}", tuple(old.values()), panel=size)
        for n, old in enumerate(crowds.values(), 1)
    ]
    path = Path("old.mgp" if micro else "old.eap9")
    project = ScreenProject(size, tuple(pages), TAGS, (), path=path)
    code = made_script(project, exact=exact).text
    top, _, body = code.partition("\nfrom ")
    blocks = body.partition("\nhmi.")[0].split("\n    with Screen(")[1:]
    names: dict[str, Any] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        execute(code.partition("\nhmi.save_preview")[0], project, names)
    hmi = names["hmi"]
    found = []
    for (seed, old), new, block in zip(crowds.items(), hmi.screens, blocks, strict=True):
        here = re.compile(rf"Screen {new.number} |on screen {new.number}\b")
        warned = [each for each in hmi.warnings if here.search(each)]
        objects = {_key(o): o for o in new.objects if isinstance(o, StyledObject)}
        said = _crowd_faults(old, objects, f"{block}\n", " ".join(top.split()), warned)
        found += [f"seed {seed}: {each}" for each in said]
        # A C-more Micro has one warning for all of them, also for those in a stack.
        named = _named_pairs(warned)
        for (one, first), (other, second) in combinations([] if micro else objects.items(), 2):
            pressed = press_both(first, second, micro=False)
            if pressed and not first.visibility.never_with(second.visibility):
                if {one, other} not in named:
                    found.append(f"seed {seed}: no warning about a press on {one} and {other}")
    return found


def _crowd_faults(
    old: Mapping[str, StyledObject],
    new: Mapping[str, StyledObject],
    code: str,
    top: str,
    warned: list[str],
) -> Iterator[str]:
    """Yield what is wrong with the objects *new*, which the *code* of a screen made from *old*."""

    def off(one: Rect, other: Rect) -> int:
        sides = ("x", "y", "width", "height")
        return max(abs(getattr(one, side) - getattr(other, side)) for side in sides)

    said = re.search(r"in a stack\(\) with one at=.*differed by at most (\d+) pixels", top)
    stacks = list(_stacks(code, old))
    stacked = {key for keys in stacks for key in keys}
    for key, obj in old.items():
        if key not in new:
            yield f"{key} is gone"
            return
        # Without the buttons around them, the objects are in rows.
        if "Go" in old and (moved := off(obj.rect, new[key].rect)) > (
            int(said[1]) if said and key in stacked else 0
        ):
            yield f"{key} moved by {moved} pixels"
    for upper, lower in (pair for keys in stacks for pair in combinations(keys, 2)):
        one, two = old[upper], old[lower]
        if (apart := off(one.rect, two.rect)) > 2:
            yield f"{upper} and {lower} are {apart} pixels apart"
        if not (one.visibility.enabled and two.visibility.enabled):
            yield f"{upper} or {lower} always shows"
        if "take turns" in top and not one.visibility.never_with(two.visibility):
            yield f"{upper} and {lower} do not take turns"
    order = [*new]
    for lower, upper in combinations(old, 2):
        if not overlap(old[lower].rect, old[upper].rect):
            continue
        if order.index(lower) > order.index(upper):
            yield f"{upper} no longer lies above {lower}"
        if lower == "Stop" and not old[upper].visibility.never_with(old[lower].visibility):
            words = r'(overlaps|lies above|can lie above) .*button "Stop"|button "Stop" \(\w+\) overlaps'
            if not any(re.search(words, each) for each in warned):
                yield f"no warning says that {upper} can cover the Stop"
        if upper == "Above" and any(
            '"Above"' in each and "overlaps box" in each for each in warned
        ):
            yield "a warning about a box behind a button"


def _key(obj: StyledObject) -> str:
    """Return the text of a button of `_crowd`, or the name of a box."""
    face = getattr(obj, "content", getattr(obj, "off", None))
    return first_text(face.text) if isinstance(face, Caption) else obj.name


@pytest.mark.parametrize("exact", [False, True], ids=["tidy", "exact"])
@pytest.mark.parametrize("micro", [True, False], ids=["micro", "ea9"])
def test_the_script_is_right_about_objects_in_nearly_one_place(micro: bool, exact: bool) -> None:
    assert crowd_faults(range(60), micro=micro, exact=exact) == []
