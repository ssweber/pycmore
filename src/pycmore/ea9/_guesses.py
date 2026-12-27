"""Guess what the objects of an old screen are for: its title, its way back, and what starts or stops something.

The user reads the script, but does not compare each line with the old project. So a function here guesses only
where a wrong guess is hard to imagine. Otherwise it returns nothing, and `pycmore.ea9._script` writes the objects
as they were.

Every guess keeps this rule: **a guess may move or replace an object only if nothing changes that the operator sees or
can press, or the script says what changed.** So the parts of the code have these duties:

- `heading_of` and `links` take no object that overlaps another one. A cover with a condition can lock a button, and
  it would stay behind.
- `start_or_stop` gives no role to a button whose lamp shows a color, because the role has one color for both states.
- `Item.is_plain` keeps a button with any other setting out of ``back=`` and ``next=``.
- `_Writer.check` compares each new object with the old one, also those of the title bar, and writes a comment for
  each setting that differs.
- `_overlaps_hold` refuses a screen on which other objects overlap than before.

`tests/test_ea9_random_screens.py` draws random screens and checks the rule without this code.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from ._palette import hue
from ._rows import SLACK, cut, lie_apart
from ._schema import ButtonAction
from ._values import first_text
from .kinds.shapes import Circle, Line, Rectangle
from .kinds.texts import StaticText
from .objects import ChangeScreen

if TYPE_CHECKING:
    from ._script import Item


def _words(**rows: str) -> dict[str, frozenset[str]]:
    return {name: frozenset(words.split(", ")) for name, words in rows.items()}


_ROLE_WORDS = _words(
    start="start, on, run, starten, ein, einschalten, marche, démarrer, marcha, arrancar, encender, marcia, avvio",
    stop="stop, off, halt, stopp, stoppen, aus, ausschalten, arrêt, arret, arrêter, paro, parar, apagar, arresto",
)
"""The words on a button that starts or stops something."""
_OTHER_SENSE = frozenset(
    "no not non auto delay delayed enable disable reset time timer temp temperature position level speed value count "
    "mode screen page nicht kein zeit verzögert verzögerung sans pas sin".split()
)
"""With one of these words, a text such as "Start delay" does not say that the button starts something."""
_ROLE_TAG = re.compile(r"(?:^|[^a-z])(start|stop)$", re.IGNORECASE)
"""The end of a tag that starts or stops something, such as FAN_START. "Restart" is another word."""
_LINK_WORDS = _words(
    back="back, return, previous, prev, zurück, zurueck, retour, précédent, atrás, atras, volver, regresar, indietro",
    next="next, weiter, suivant, siguiente, avanti, próximo, proximo",
    home="main, menu, main menu, main screen, home, hauptmenü, menü, accueil, menu principal, inicio, menú, "
    "menú principal",
)
"""The texts of a button that opens the screen before, the next one or the first one."""
_MONTHS = frozenset(
    "jan feb mar mär apr abr avr may mai jun jul aug ago sep sept oct okt nov dec dez dic déc "
    "january february march april june july august september october november december "
    "januar februar märz juni juli oktober dezember "
    "janvier février mars avril juin juillet août septembre octobre novembre décembre "
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
)
_NO_TITLE = re.compile(
    r"\d\s*(?:/|of|von|sur|de|di)\s*\d"  # 3 of 60
    r"|\b(?:page|seite|página|pagina|pág|screen|bild)\b[\s.]*\d"
    r"|\d[./-]\d+[./-]\d|\d:\d\d"  # A date or a time.
    r"|[:!?]$"
)
"""A page number, a date or a time, or the end of a text such as "Speed:", which belongs to what is below it."""
_ARROWS = {"back": "<←◄◀«", "next": ">→►▶»"}


def start_or_stop(has: Mapping[str, Any]) -> str | None:
    """Return "start" or "stop" for a button that clearly does it, or None. *has* is the `meaning` of the button.

    Its whole text is a word such as "Start", "ON" or "Halt". Or its text has such a word and the tag agrees, as
    with "Fan ON" and FAN_START. So "Horn off" alone gives None, and so does "Start delay" with any tag.

    The result is also None if the tag, the action or the color says something else. The same holds for a toggle
    and for a button whose text changes, because they can do both. A button with a lamp whose colors change gets
    None too, because the color of the role would hide the lamp.
    """
    text, pressed = first_text(has["off.text"]), first_text(has["on.text"])
    if pressed not in ("", text) or has["action"] == ButtonAction.TOGGLE:
        return None
    if has["lamp"] and any(has[f"on.{c}"] != has[f"off.{c}"] for c in ("text_color", "back_color")):
        return None
    words = text.casefold().strip(" .!").split()
    # "Start" can stand anywhere in the text. The other words mean it only at the end, and "On hold" does not.
    said = [
        role
        for role, known in _ROLE_WORDS.items()
        if role in words or (words and words[-1] in known)
    ]
    if len(said) != 1 or not _OTHER_SENSE.isdisjoint(words):
        return None
    [role] = said
    tag = (has["tag"] or "").casefold()
    if tag.endswith(tuple(each for each in _ROLE_WORDS if each != role)):
        return None
    if len(words) > 1 and not _ROLE_TAG.search(tag):
        return None
    if role == "start" and has["action"] in (ButtonAction.MOMENTARY_OFF, ButtonAction.SET_OFF):
        return None
    by_color = {"red": "stop", "green": "start"}.get(hue(has["off.back_color"]) or "", role)
    return role if by_color == role else None


def heading_of(items: Sequence[Item], height: int) -> Item | None:
    """Return the text that is the title of an old screen, or None. *items* are all its objects.

    It is the only text in the highest row, and only buttons that open a screen are beside it. It is in the top
    quarter of the *height* of the panel, and no other text is as large. It always shows, and it has no translation.
    It has no page number and no date. No object of its row overlaps another object, except for the edges of
    the text.

    A text that could be the name of an object is no title, because the object would lose its name. That is so in
    two cases:

    - The object has no name of its own, nothing lies between it and the text, and no other text is at its left.
    - The text lies directly above the object and is not wider. For the first or the last object of a row, that also
      holds for a text a little further up.
    """
    rows = cut(items, 1)
    if len(rows) < 2:
        return None
    links = [item for item in rows[0] if isinstance(item.obj, ChangeScreen)]
    texts = [item for item in rows[0] if isinstance(item.obj, StaticText)]
    if len(texts) != 1 or len(texts) + len(links) < len(rows[0]):
        return None
    [heading] = texts
    has, text = heading.has, heading.has["content.text"]
    if not isinstance(text, str) or not any(map(str.isalpha, text)) or "\n" in text.strip():
        return None
    if _is_no_title(text.strip().casefold()):
        return None
    if has["visibility.enabled"] or has["content.text_blink"]:
        return None
    others = [item for item in items if item is not heading]
    if any(not lie_apart(heading.rect, item.rect) for item in others):
        return None
    if any(_overlaps_any(link, others) for link in links):
        return None
    fonts = [
        item.has["content.font"]
        for item in others
        if isinstance(item.obj, StaticText) and first_text(item.has["content.text"]).strip()
    ]
    # The file of an old text can lack the font. Then nobody knows which text is the largest.
    if has["content.font"] is None or None in fonts:
        return None
    middle = heading.rect.y + heading.rect.height / 2
    if any(font.size >= has["content.font"].size for font in fonts) or middle > height / 4:
        return None
    if any(_could_name(heading, item, others) for item in others if item not in links):
        return None
    return heading


def _overlaps_any(item: Item, others: Sequence[Item]) -> bool:
    return any(item.rect.overlaps(other.rect) for other in others if other is not item)


def _is_no_title(text: str) -> bool:
    """Return whether *text*, in small letters, is no name of a screen, such as "3 of 60" or "12 March 2019"."""
    words = re.findall(r"[^\W\d_]+|\d+", text)
    has_date = not _MONTHS.isdisjoint(words) and any(map(str.isdigit, words))
    return has_date or _NO_TITLE.search(text) is not None


def _could_name(text: Item, item: Item, others: Sequence[Item]) -> bool:
    """Return whether an operator can read *text* as the name of *item*. *others* are the objects besides *text*."""
    if _decorates(item):
        return False
    above, below = text.rect, item.rect
    within = below.x - SLACK <= above.x and above.right <= below.right + SLACK
    middle = below.y + below.height / 2
    row = [o.rect for o in others if o.rect.y < middle < o.rect.bottom and not _is_shape(o)]
    before, after = (any(r.right <= above.x for r in row), any(r.x >= above.right for r in row))
    if within and below.y - above.bottom <= (SLACK if before == after else 2 * SLACK):
        return True
    if _has_name(item):
        return False
    left, right = min(above.x, below.x), max(above.right, below.right)
    beside = []
    for other in others:
        rect = other.rect
        between = above.bottom - SLACK <= rect.y and rect.bottom <= below.y + SLACK
        if between and rect.x < right and left < rect.right and not _is_shape(other):
            return False
        if rect.right <= below.x + SLACK and below.y < rect.y + rect.height / 2 < below.bottom:
            beside.append(other)
    nearest = max(beside, key=lambda other: other.rect.right, default=None)
    return nearest is None or not isinstance(nearest.obj, StaticText)


def _has_name(item: Item) -> bool:
    """Return whether *item* has a label, or a text that is the same in each state."""
    if item.has["label.shown"] and first_text(item.has["label.text"]).strip():
        return True
    texts = (item.has[path] for path in ("content.text", "off.text", "on.text"))
    return len({first_text(text).strip() for text in texts if text} - {""}) == 1


def _decorates(item: Item) -> bool:
    return _is_shape(item) or isinstance(item.obj, StaticText)


def _is_shape(item: Item) -> bool:
    """Return whether *item* is a frame, a line or another shape that shows no tag."""
    return isinstance(item.obj, Rectangle | Circle | Line) and not item.has["tag"]


def links(items: Sequence[Item], heading: Item) -> tuple[dict[str, Item], list[Item]]:
    """Return the buttons for ``back=`` and ``next=`` by the argument, and the others that go into the title bar.

    *items* are all objects of a screen, and *heading* is its title. A button gets into ``back=`` or ``next=``
    only if it says Back or Next or has only an arrow, and if it loses nothing there (`Item.is_plain`).

    These buttons go into the title bar and keep their text:

    - each other button beside the title
    - one that says the same in another way or in another language, such as "Return" or "Weiter"
    - one that says "Menu" or "Main", if the only other buttons that open a screen are for back and next

    If two buttons say the same, both stay where they are. So does a button that overlaps another object, such as a
    frame around it or a cover that locks it, and one that opens its own screen.
    """
    beside = [item for item in cut(items, 1)[0] if item is not heading]
    others = [item for item in items if item is not heading]
    said: dict[str, list[Item]] = {"back": [], "next": [], "home": [], "": []}
    for item in items:
        if not isinstance(item.obj, ChangeScreen) or not item.made:
            continue
        stays = _overlaps_any(item, others) or item.has["screen"] == item.page.old.number
        said["" if stays else _link_word(item)[0]].append(item)
    found, in_bar = {}, []
    for kind in ("back", "next"):
        if len(said[kind]) == 1:
            [item] = said[kind]
            if _link_word(item)[1] in ("", kind) and item.is_plain:
                found[kind] = item
            else:
                in_bar.append(item)
    if len(said["home"]) == 1 and not said[""]:
        in_bar += said["home"]
    in_bar += [item for item in beside if item not in in_bar and item not in found.values()]
    return found, sorted(in_bar, key=lambda item: item.rect.x)


def _link_word(item: Item) -> tuple[str, str]:
    """Return which row of `_LINK_WORDS` has the whole text of *item*, or "", and the text without its arrows."""
    text = " ".join((item.text or "").casefold().split())
    ways = {way for way, arrows in _ARROWS.items() if any(each in text for each in arrows)}
    word = text.strip("".join(_ARROWS.values()) + "- ")
    kinds = {kind for kind, known in _LINK_WORDS.items() if word in known} if word else ways
    # A text such as "Back >" says two things.
    if len(kinds) != 1 or not ways <= kinds:
        return "", word
    return next(iter(kinds)), word
