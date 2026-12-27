"""Random old screens, their tidy script, and what the operator then sees and can press.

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
from collections.abc import Generator, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9._object import Caption, Label, StyledObject, Unread, Visibility, get_field
from pycmore.ea9._palette import hue
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._rows import has_middle
from pycmore.ea9._schema import Condition, Frame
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
    Screen,
    StaticText,
)
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    Font,
    LayoutWarning,
    PanelSize,
    panel,
    read_ea9,
    screen,
    write_ea9,
    write_micro,
)

from .test_ea9_script import screens_of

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


class _Artist:
    """Draws one screen."""

    def __init__(self, seed: int, number: int, count: int, size: PanelSize) -> None:
        self.random = random.Random(f"{seed} {number}")
        self.number, self.count, self.size = number, count, size
        self.objects: list[StyledObject] = []
        #: The condition of each object that has another one in the file, by its position.
        self.shows: dict[int, Visibility] = {}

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
        obj = kind(name, rect, **{**self.common(), **options})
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

    def draw(self) -> Screen:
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
        return Screen(self.number, f"Screen {self.number}", tuple(self.writable()), panel=self.size)

    def title_bar(self) -> None:
        """Add the title bar that `screen` makes, as in a project that pycmore wrote."""
        others = [number for number in range(1, self.count + 1) if number != self.number]
        ways = [way for way in ("back", "next") if others and self.chance(0.6)]
        links: dict[str, Any] = {way: self.random.choice(others) for way in ways}
        with panel(self.size) as hmi:
            with screen(self.number, f"Screen {self.number}", **links):
                pass
            for number in sorted({*links.values()}):
                with screen(number, f"Page {number}"):
                    pass
        self.objects += [each for each in hmi.screens[0].objects if isinstance(each, StyledObject)]

    def writable(self) -> Iterator[StyledObject]:
        """Yield the objects. `write_micro` refuses an object that always covers another one, but C-more does not.

        So such an object gets a condition for the file, and `protected` takes it away again.
        """
        for n, obj in enumerate(self.objects):
            if self.size.micro and any(_touch(obj.rect, other.rect) for other in self.objects[:n]):
                self.shows[n] = obj.visibility
                shown = Visibility(True, "WORD_6", Condition.EQUAL, float(n))
                obj = replace(obj, visibility=shown)
            yield obj

    def protected(self, screen: Screen) -> Screen:
        """Return *screen*, as a reader returned it, with what pycmore reads and cannot write."""
        hidden = {id(screen.objects[n]): shows for n, shows in self.shows.items()}

        def changed(obj: Any) -> Any:
            if id(obj) in hidden:
                obj = replace(obj, visibility=hidden[id(obj)])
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


def _touch(one: Rect, other: Rect) -> bool:
    return (
        one.x < other.right
        and other.x < one.right
        and one.y < other.bottom
        and other.y < one.bottom
    )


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


def _compare(old: Screen, new: Screen, code: str, top: str, size: PanelSize) -> Iterator[str]:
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
    blocks = re.split(r"\n    with screen\(", body.partition("\nhmi.")[0])[1:]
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
