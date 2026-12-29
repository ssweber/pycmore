"""The warnings about objects that lie on each other.

`_layout` uses this module for the objects of a `panel` block for a C-more Micro. `write_micro` and `write_ea9` use it
for the objects that no `panel` block made.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Container, Iterable, Iterator, Mapping
from itertools import combinations
from typing import TYPE_CHECKING, Any, NamedTuple

from ._micro import TYPES
from ._object import StyledObject, get_field
from ._rect import shared_size
from ._values import LISTED, some_of, word_list
from ._warned import NAME, OTHERS, Flaw, Site, Warned, site_of

if TYPE_CHECKING:
    from .objects import Screen

_FILL = 0x36BA
ONE_PRESS = "A press works only the upper one."
MAY_NOT_WORK = (
    "EA1-PGM warns that they may not work on the panel. The owner of an EA3-T6CL reported that the upper object "
    "covered only a part of the others."
)
"""What pycmore knows about objects that lie on each other. In the simulator of EA1-PGM they work."""
_WITH_S = ("button", "lamp", "screen_button", "recipe_button", "picture", "line", "circle", "text")
"""The functions whose name with an s at its end is a word for several of their objects."""


PASSES_PRESS = frozenset(
    "AnalogMeter BarMeter Circle DigitalClock DynamicText IncDecValue IndicatorLight Line LookupText NumericDisplay QR "
    "Rectangle StaticBitmap StaticText ValveIndicator".split()
)
"""The types that let a press through to a button below them, in the simulator of a CM5-T4W of C-more 9.03.

An IncDecValue does that only on its label. Nobody has tried this on a panel, and it is an assumption that an EA9 panel
does the same. A type that is neither here nor in `STOPS_PRESS` has not been tried. So `stack` says that it may let a
press through.
"""

STOPS_PRESS = frozenset(
    "ActiveScreenSaver AdjustContrast AlarmMessage2 BitmapButton CallRecipe IndicatorButton LineTrendGraph "
    "NumericEntry PushButton RadioButton Recipe ScreenSelector SetLanguage Slider Switch TextEntry Thumbwheel "
    "VolumeControl".split()
)
"""The types that let no press through in the same trial, also not on the label. Add a type only after a trial."""


def may_cover_later(obj: StyledObject) -> bool:
    """Return True if a panel can have to draw the shape *obj* again below other objects.

    That happens if its condition or its tag changes it. Nobody has tried on a panel whether the objects above it then
    stay whole. A shape that never changes is drawn once, before the others, and the samples of AutomationDirect have
    such pictures and rectangles behind objects of many types. A shape without a fill hides nothing.
    """
    kind = TYPES.get(type(obj).__name__)
    if kind is None or (kind.has(_FILL) and not has_fill(obj)):
        return False
    return obj.visibility.enabled or not kind.static


def has_fill(obj: StyledObject) -> bool:
    """Return whether *obj* is a shape with a fill."""
    kind = TYPES.get(type(obj).__name__)
    # EA9 fills a shape without this setting. It is an assumption that EA1-PGM does the same.
    return kind is not None and kind.has(_FILL) and getattr(obj, "fill", None) is not False


def _covered(obj: StyledObject) -> tuple[float, float, float, float]:
    """Return the left, top, right and bottom edge of the area that *obj* can cover.

    That is its rectangle. If the object has an angle, it is the smallest upright rectangle around the
    turned one. EA1-PGM turns a line around its middle, and no other shape can have an angle.
    """
    rect = obj.rect
    angle = math.radians(getattr(obj, "angle", None) or 0)
    along, across = abs(math.cos(angle)), abs(math.sin(angle))
    # The rounding removes the error of the cosine of a right angle.
    wide = round(rect.width * along + rect.height * across, 6) / 2
    high = round(rect.width * across + rect.height * along, 6) / 2
    x, y = rect.x + rect.width / 2, rect.y + rect.height / 2
    return x - wide, y - high, x + wide, y + high


def is_outline(obj: StyledObject) -> bool:
    """Return whether *obj* is a shape without a fill, or a line. A line is at most 4 pixels wide."""
    name = type(obj).__name__
    return name == "Line" or (name in ("Rectangle", "Circle") and not has_fill(obj))


def hides_state(lower: StyledObject, upper: StyledObject, size: tuple[float, float]) -> bool:
    """Return whether the filled box *upper* covers half or more of the shape or picture *lower*, which shows a state.

    *lower* shows a state with its tag. It also shows one by its condition, unless *upper* has the same condition.
    *size* is the size of what they share.
    """
    condition = lower.visibility.enabled and lower.visibility != upper.visibility
    if not lower.SHAPE or (getattr(lower, "tag", None) is None and not condition):
        return False
    filled_box = type(upper).__name__ == "Rectangle" and has_fill(upper)
    return filled_box and 2 * size[0] * size[1] >= lower.rect.width * lower.rect.height


def _is_plain(obj: StyledObject) -> bool:
    """Return whether *obj* only colors an area: a text without letters, as below a page and a title bar of `screen`."""
    if type(obj).__name__ != "StaticText" or obj.visibility.enabled:
        return False
    text = get_field(obj, "content.text") or ""
    return not "".join([text] if isinstance(text, str) else text).strip()


def press_text(where: str, more: int) -> str:
    """Return the text about two objects that an operator can press at *where*, and about *more* such pairs."""
    text = f"A press {where} works only the upper one."
    if not more:
        return text
    pairs = "1 more pair" if more == 1 else f"{more} more pairs"
    return f"{text} The same is true of {pairs} there."


class Pair(NamedTuple):
    """Two objects that lie on each other, by their numbers in the order of drawing."""

    lower: int
    upper: int
    size: tuple[float, float]  # Of what they share.
    #: The lower and the upper object if an operator can press both there. They can be objects of a group.
    pressed: tuple[int, int] | None
    #: Each Stop below another object there. It can be an object of a group.
    stops: tuple[int, ...] = ()


def pair_in(
    objects: Mapping[int, StyledObject],
    low: int,
    high: int,
    size: tuple[float, float],
    *,
    micro: bool,
) -> Pair | None:
    """Return the `Pair` of the objects *low* and *high*, which share *size*, or None if *low* is only a background."""
    lower, upper = objects[low], objects[high]
    if lower.SHAPE and not (may_cover_later(lower) if micro else hides_state(lower, upper, size)):
        return None
    return Pair(low, high, size, (low, high) if press_both(lower, upper, micro=micro) else None)


def press_both(one: StyledObject, other: StyledObject, *, micro: bool) -> bool:
    """Return True if an operator can press a point of both objects."""
    area, other_area = one.area_to_press(micro=micro), other.area_to_press(micro=micro)
    return area is not None and other_area is not None and shared_size(area, other_area) is not None


def pairs_of(objects: Mapping[int, StyledObject], *, micro: bool) -> Iterator[Pair]:
    """Yield the objects of a screen that lie on each other. *objects* has them by their places in the order of drawing.

    Two objects whose conditions never show both do not count, and neither does the window of a popup.
    """
    areas = {
        number: _covered(obj)
        for number, obj in objects.items()
        if type(obj).__name__ != "ShowPopupWindow"
    }
    for low, high in combinations(sorted(areas), 2):
        lower, upper = objects[low], objects[high]
        size = shared_size(areas[low], areas[high])
        if size is None or lower.visibility.never_with(upper.visibility):
            continue
        if not micro and (_is_plain(lower) or is_outline(upper)):
            continue
        if lower.whole is not None and upper.whole == lower.whole:
            continue  # The names of a trend that is far too low. `panel` already warned about its size.
        if pair := pair_in(objects, low, high, size, micro=micro):
            yield pair


def screen_warnings(screens: Iterable[Screen], *, micro: bool) -> Iterator[Warned]:
    """Yield a warning for each place where objects lie on each other.

    A `panel` block has already warned about its own objects.
    """
    for screen in screens:
        objects = {n: o for n, o in enumerate(screen.objects) if isinstance(o, StyledObject)}
        names = {n: obj.described() for n, obj in objects.items()}
        pairs = list(pairs_of(objects, micro=micro))
        behind = {
            pair.upper: f"Or put {names[pair.upper]} before the others in the screen, so that it lies behind."
            for pair in pairs
            # On a C-more Micro, a shape that can cover later objects gets a warning there too.
            if objects[pair.upper].SHAPE and not (micro and may_cover_later(objects[pair.upper]))
        }
        sites = {n: site_of(obj, screen.number) for n, obj in objects.items()}
        both = _named(names), sites.__getitem__
        for place, flaw in place_warnings(pairs, objects, both, behind, micro=micro):
            if any(objects[n].added_by is None for n in place):
                text = f"Screen {screen.number} {screen.title!r}, {names[place[0]]} {flaw}"
                site = sites[place[0]]
                yield Warned(site.source, flaw.but(text), stop=site.stop, called=site.name)


def _named(names: Mapping[int, str]) -> Callable[[int, int], str]:
    """Return the `name_in` of `place_warnings` for objects that have the same name in each warning."""
    return lambda number, _: names[number]


def place_warnings(
    pairs: Iterable[Pair],
    objects: Mapping[int, StyledObject],
    names: tuple[Callable[[int, int], str], Callable[[int], Site]],
    behind: Mapping[int, str],
    *,
    micro: bool = True,
    stacked: Container[int] | None = None,
    groups: Container[int] = (),
    kinds: Mapping[int, str] | None = None,
) -> Iterator[tuple[list[int], Flaw]]:
    """Yield a warning for each place where objects lie on each other: their numbers, and the text.

    The text is about the first number, the object that overlaps the most others. So a box behind twenty objects has one
    warning, which names each Stop of `Pair.stops`. *names* has two functions. The first gets the number of an object and
    that first number, and returns the name of the object for the text. The second returns the `Site` of an object.
    *behind* has the advice for each shape that lies above others and could lie behind them. *stacked* has the
    numbers of the objects in a `stack`, or is None for objects that no `panel` block made. *groups* has the numbers of
    the panels that stand for a whole `group`. *kinds* has the function that added each object.
    """
    name_in, site_in = names
    kinds = kinds or {}
    left = list(pairs)
    while left:
        count = Counter(n for pair in left for n in pair[:2])
        most = max(count, key=lambda n: (count[n], n))
        others = {n for pair in left if most in pair[:2] for n in pair[:2]} - {most}
        place = {most, *others}
        here = [pair for pair in left if place.issuperset(pair[:2])]
        left = [pair for pair in left if pair not in here]
        # A group can have objects above and below another object.
        sides = {pair.upper == most for pair in here if most in pair[:2]}
        how = "overlaps" if len(sides) > 1 else "lies above" if True in sides else "lies behind"
        upper_first = sorted(others, reverse=True)
        named = {most, *upper_first[:LISTED]}
        says = [f"{how} {some_of([name_in(n, most) for n in upper_first])}."]
        if len(others) == 1:
            wide, high = (math.ceil(side) for side in here[0].size)
            says = [f"{says[0][:-1]}, and they share {wide} x {high} pixels."]
        all_stops = {n for pair in here for n in pair.stops}
        both = [pair.pressed for pair in here if pair.pressed]
        if both:
            lower, upper = (name_in(n, most) for n in both[-1])
            named |= {*both[-1]}
            alone = place == set(both[-1])
            where = "there" if alone else f"where {upper} lies above {lower}"
            says.append(press_text(where, len(both) - 1))
        # Neither the list nor the example may leave out a Stop.
        if stops := all_stops - named:
            lie = "lies" if len(stops) == 1 else "lie"
            listed = word_list([name_in(n, most) for n in sorted(stops)])
            says.append(f"{listed} also {lie} below another object.")
        together = any(objects[n].visibility.enabled for n in place)
        if together:
            says.append("More than one can show at a time.")
        says.append(MAY_NOT_WORK if micro else "The upper one hides what lies below it.")
        # A group has no visible=.
        steps = ["Move them apart, or let visible= show only one at a time, as in a stack."]
        if stacked is not None and all(n in stacked for n in place):
            steps = ["Let visible= show only one at a time."]
        elif any(n in groups for n in place):
            steps = ["Move them apart."]
        says += steps
        says += dict.fromkeys(text for pair in here if (text := behind.get(pair.upper, "")))
        filled = [n for n in dict.fromkeys(pair.lower for pair in here) if has_fill(objects[n])]
        if micro and filled:
            name = name_in(filled[0], most)
            way = f"set the fill of {name} to False"
            if stacked is not None:
                way = f'pass settings={{"fill": False}} to {name}'
            says.append(f"Or {way}, so that it hides nothing.")
        if micro:
            says.append("If they must stay there, try them on the panel.")
            steps = ["EA1-PGM warns that objects that overlap may not work on the panel.", *steps]
            steps.append("If they must stay there, try them on the panel.")
        # The short line.
        same = {objects[n].rect for n in place}
        if len(place) > 2 and len(same) == 1:
            one = {kinds.get(n, "") for n in place}
            # The name of the function has no plural of its own, such as that of a switch.
            kind = one.pop() if len(one) == 1 else ""
            short = f"{len(place)} {kind + 's' if kind in _WITH_S else 'objects'} share one place"
            in_line = sorted(all_stops)
            if in_line:
                short += f", and {OTHERS} can be below another one"
        else:
            how = {"lies above": "lies on", "lies behind": "lies under"}.get(how, how)
            in_line = sorted(upper_first, key=lambda n: n not in all_stops)
            short = f"{NAME} {how} {OTHERS}"
        if together:
            many = "both" if len(place) == 2 else "more than one"
            short += f", and {many} can show at once"
        parts: dict[str, Any] = {
            "kind": "overlap",
            "short": short,
            "others": tuple(map(site_in, in_line)),
            "advice": (*[ONE_PRESS] * bool(both), *steps),
        }
        text = " ".join(says)
        flaw = Flaw(text, **parts)
        # A Stop in a group has a line of its own, because the line above names only the group.
        if hidden := sorted(all_stops - {most, *in_line}):
            short = f"{NAME} is a Stop, and lies below another object"
            stops = [flaw.but(text, short=short, others=(), place=site_in(n)) for n in hidden]
            flaw = flaw.but(text, parts=(flaw, *stops))
        yield [most, *sorted(others)], flaw
