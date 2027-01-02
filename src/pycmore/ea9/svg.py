"""Draw a preview of a `Screen` as SVG.

The preview is an approximation of what the editor draws. Use it to check the layout, the texts
and the colors without C-more. `to_svg` describes what the preview does not show.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import fields, replace
from functools import cache
from itertools import pairwise
from typing import Any

from ..tags import Tag, TagDataType
from ._calls import COMPARISONS, KINDS
from ._checks import held_problem
from ._draw import (
    FRAME_NONE,
    PAD,
    Box,
    Canvas,
    Face,
    Lines,
    clean,
    hex_color,
    rect_element,
    stroke_element,
)
from ._drawings import check_settings
from ._fonts import Font
from ._layout import WINDOW_EDGE
from ._micro import background, micro_defaults
from ._object import TEXT_GROUPS, StyledObject, get_field, with_fields
from ._panels import PanelSize
from ._records import ObjectRecord
from ._schema import STYLE, VISIBILITY, Condition, LanguageText
from ._shapes import MICRO_FRAMES
from ._values import shown, word_list
from .kinds.popup_windows import ShowPopupWindow
from .objects import RawObject, Screen

__all__ = ["to_svg"]


# An object gets a mark for each setting that it has, unless the preview draws the setting or the
# setting is proven not to change the look. So a setting that is in neither list is marked, also
# one that pycmore does not know. `StyledObject.DRAWN` and `StyledObject.NO_LOOK` have the settings
# that only some types have.
_DRAWN = {"name", "frame", "label.shown", "label.position"}
_DRAWN_IN_GROUP = {"text", "text_color", "back_color", "font", "alignment"}
_NO_LOOK = {
    # These are not drawing settings by definition: the description, the tag that the object shows
    # or changes, and the password.
    "description",
    "tag",
    "password",
    # The lock stops the user of the editor from moving the object.
    "locked",
    # These are the parts of the condition of `visibility.enabled`. The title names the condition,
    # or `visibility.enabled` has a mark.
    "visibility.tag",
    "visibility.condition",
    "visibility.value",
}
_CONDITION = {prop.id for prop in VISIBILITY}
_DISPLAYFRAME = 0x11F9

_MARK = "#ff00ff"  # The color of the marks for what the preview does not draw.
_CUT = "#ff0000", ' stroke-dasharray="3 2"'  # The mark of an object with a cut text.
_STACK = "#0060ff", ' stroke-dasharray="1 5"'  # The mark of a place with several objects.
_NAME_FONT = Font("Arial", 9)  # The font of a type and name on a mark.
_AROUND = 16  # The pixels to show beyond an object that extends past the panel.


@cache
def _drawn(cls: type[StyledObject]) -> frozenset[str]:
    """Return the paths of the fields of *cls* that the preview draws."""
    texts = {
        f"{group}.{item.name}"
        for group, group_class in cls.groups().items()
        if group_class in TEXT_GROUPS
        for item in fields(group_class)
        if item.name in _DRAWN_IN_GROUP
    }
    # `StyledObject.draw` draws both shapes of a button and of a lamp.
    shapes = {prop.path for prop in STYLE if prop in cls.SETTINGS}
    return frozenset(_DRAWN | cls.DRAWN | texts | shapes)


@cache
def _effects(cls: type[StyledObject]) -> frozenset[str]:
    """Return the paths of the fill effects of *cls*."""
    groups = cls.groups().items()
    return frozenset(f"{name}.back_effect" for name, group in groups if group in TEXT_GROUPS)


def _shows_effect(obj: StyledObject, path: str, state: str, micro: bool) -> bool:
    """Return whether the preview draws the fill effect at *path*. Some types draw their background themselves."""
    pictures = []
    for each in (obj, with_fields(obj, {path: 0})):
        each.draw(canvas := Canvas(micro=micro), state)
        pictures.append(canvas.out)
    return pictures[0] != pictures[1]


def _unused_groups(obj: StyledObject, face: Face | None) -> set[str]:
    """Return the groups of fields that the picture with *face* does not use."""
    unused = set() if face is None else set(face.unused)
    if obj.shown_label() is None:
        unused.add("label")
    return unused


def _used(path: str, unused: set[str]) -> bool:
    return path == "label.shown" or path.partition(".")[0] not in unused


def _condition(obj: StyledObject) -> str | None:
    """Return the condition that *obj* shows on, or None if it has none or the fields do not say it.

    In the editor's samples, an object whose tag is compared with 1 has no value, and none has a
    condition. So the editor's defaults are 1 and equal.
    """
    visibility = obj.visibility
    if not visibility.enabled or visibility.tag is None:
        return None
    if any(item.id in _CONDITION for item in obj.extra):
        return None
    condition = Condition.EQUAL if visibility.condition is None else visibility.condition
    sign = next(sign for sign, item in COMPARISONS.items() if item == condition)
    value = 1 if visibility.value is None else visibility.value
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        value = int(value)
    return f"{visibility.tag} {sign} {value}"


def _differences(obj: StyledObject, face: Face | None, state: str, micro: bool) -> list[str]:
    """Return the settings of *obj* that the picture with *face* may not show."""
    cls = type(obj)
    drawn, effects = _drawn(cls) | obj.drawn_now(micro), _effects(cls)
    unused = _unused_groups(obj, face)
    no_look = _NO_LOOK | cls.NO_LOOK
    paths = {prop.id: prop.path for prop in cls.SETTINGS}
    # What `settings=` calls each field, such as `look`.
    kinds = [kind for kind in KINDS.values() if cls in kind.classes]
    known = [setting for kind in kinds for setting in kind.settings(cls).values()]
    names = {prop.path: setting.name for setting in known for prop in setting.props}
    if _condition(obj) is not None:
        no_look |= {"visibility.enabled"}
    frame = obj.shown_frame()

    found = []
    for prop in cls.SETTINGS:
        value = get_field(obj, prop.path)
        # A field that is not set is not a setting of the object.
        if not prop.rule.is_set(value) or not _used(prop.path, unused):
            continue
        each = set(value) if isinstance(value, tuple) else {value}
        if each == {cls.PLAIN.get(prop.path, ...)}:
            continue
        if prop.path in drawn or prop.path in no_look:
            continue
        if prop.path in effects and (value == 0 or _shows_effect(obj, prop.path, state, micro)):
            continue
        found.append(names.get(prop.path, prop.path))
    for item in obj.extra:
        if item in obj.fixed_settings(micro):
            continue
        name = paths.get(item.id) or cls.setting_name(item.id) or f"property {item.id:#06x}"
        if not _used(name, unused):
            continue
        if name in drawn or name in effects:
            # The preview draws this setting, but no field has the value.
            found.append(f"{name} (not read)")
        elif name in no_look or item.id in no_look:
            continue
        # The frame type says which frame to draw. Without one, C-more 9.03 drew four types the same
        # with and without DISPLAYFRAME. No test has covered the other types, so it gets a mark.
        elif item.id == _DISPLAYFRAME and frame is not None:
            continue
        else:
            found.append(name)

    # Without a back color, the preview draws a thin border in place of the frame.
    bare = face is not None and face.back is None
    if frame not in (None, FRAME_NONE) and (bare or (micro and frame not in MICRO_FRAMES)):
        found.append(f"frame {shown(frame)}")
    return list(dict.fromkeys(found))


def _languages_differ(obj: StyledObject, face: Face | None) -> bool:
    """Return True if a text of the picture has another text in another language.

    A text that the editor put there, such as ``STATIC TEXT``, does not count.
    """
    unused = _unused_groups(obj, face)
    placeholders = obj.placeholders()
    for path, rule, value in obj.items():
        if not isinstance(rule, LanguageText) or not _used(path, unused):
            continue
        if isinstance(value, tuple) and not set(value[1:]) <= placeholders | {value[0]}:
            return True
    return False


def _nothing_to_show(obj: StyledObject, face: Face | None) -> bool:
    """Return True if *obj* has no text, no picture, no label, no background and no border."""
    return (
        face is not None
        and face.back is None
        and face.picture is None
        and not any(line.strip() for line in face.lines.lines)
        and obj.shown_frame() == FRAME_NONE
        and obj.shown_label() is None
    )


def _outline(box: Box) -> str:
    """Return a thin dashed outline of *box*, at least 8 pixels wide and tall."""
    box = Box(box.x, box.y, max(box.width, 8), max(box.height, 8))
    return stroke_element(box, _MARK, ' stroke-dasharray="4 2"')


def _name_mark(what: str, box: Box, size: PanelSize, taken: list[Box]) -> str:
    """Return *what* as a text at the top left of *box*, moved inside the panel.

    The text also moves up or down until it does not cover a text of *taken*. Add it to *taken*.
    """
    width = int(Lines((what,), _NAME_FONT).width(what)[0]) + 1
    x = max(0, min(box.x + PAD, size.width - width - PAD))
    y = max(11, min(box.y + 12, size.height - PAD))
    step = 12 if y < size.height / 2 else -12
    while 11 <= y + step <= size.height - PAD and any(
        x < other.right and other.x < x + width and abs(y - other.y) < 12 for other in taken
    ):
        y += step
    taken.append(Box(x, y, width, 12))
    return (
        f'<text x="{x}" y="{y}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="11" fill="{_MARK}" stroke="#ffffff" stroke-width="3" '
        f'paint-order="stroke">{clean(what)}</text>'
    )


def _box(obj: StyledObject) -> Box:
    return Box(obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height)


def _outside(box: Box, size: PanelSize) -> bool:
    return box.x >= size.width or box.y >= size.height or box.right <= 0 or box.bottom <= 0


def _edge_mark(what: str, box: Box, size: PanelSize, taken: list[Box]) -> list[str]:
    """Return a mark at the edge of the panel that is nearest to *box*, with *what*."""
    x = max(0, min(box.x, size.width - 8))
    y = max(0, min(box.y, size.height - 8))
    mark = Box(x, y, 8, 8)
    return [_outline(mark), _name_mark(what, mark, size, taken)]


def _raw(record: ObjectRecord) -> tuple[Box, str]:
    left, top, right, bottom = record.rect
    box = Box(min(left, right), min(top, bottom), abs(right - left), abs(bottom - top))
    name = record.name
    what = record.type_name if name is None else f"{record.type_name} {name}"
    if record.children is not None:
        count = len(record.children)
        what += f" with {count} {'child' if count == 1 else 'children'}"
    return box, what


def _with_values(objects: Iterable[Any], values: Mapping[str, Any]) -> list[Any]:
    """Return *objects* with *values*, without those that *values* hide.

    In a `stack`, the lowest object that is left shows, and each one above it whose condition is true.
    """
    found: list[Any] = []
    lowest = 0
    for obj in objects:
        if isinstance(obj, StyledObject):
            value, shows = values.get(obj.visibility.tag or ""), not obj.visibility.enabled
            if value is not None and _condition(obj) is not None:
                if not obj.visibility.is_true(value):
                    lowest = len(found) if obj.above else lowest
                    continue
                shows = True
            obj = replace(obj, seen=values)
            if obj.above or (obj.in_stack and lowest == len(found)):
                lowest, obj = len(found), replace(obj, above=0, in_stack=False)
            elif obj.in_stack and shows:
                obj = replace(obj, in_stack=False)
            elif obj.in_stack and not obj.is_label:
                found[lowest] = replace(found[lowest], above=found[lowest].above + 1)
        found.append(obj)
    return found


def _in_state_on(objects: Iterable[Any]) -> list[Any]:
    """Return *objects* with the second text of each `text_display` of a C-more Micro in place of the first.

    A CM5 has one object for these texts, and its state ``on`` is the second one.
    """
    found = list(objects)
    for n, (first, second) in enumerate(pairwise(objects)):
        if not isinstance(first, StyledObject) or not isinstance(second, StyledObject):
            continue
        # Two displays in one place can be equal, so only the same `Whole` says that both are of one display.
        if first.whole is None or first.whole.placed is None or first.whole is not second.whole:
            continue
        if second.in_stack and not first.in_stack:
            found[n] = replace(first, in_stack=True, above=0)
            found[n + 1] = replace(second, in_stack=False, above=first.above)
    return found


_DIGITS = re.compile('<g class="digits">(.*?)</g>', re.DOTALL)


def _number_only(digits: re.Match[str]) -> str:
    """Return the text of *digits*, a match of `_DIGITS`, without its box."""
    return re.sub("<[^>]*>", "", digits[1])


def _with_type(obj: StyledObject, state: str, micro: bool) -> tuple[StyledObject, bool]:
    """Return *obj* with a type for each tag that has a value and that nobody knows.

    Return also whether the picture is another one with another type that can have the value. Other spaces before
    a number do not count, and neither does the box that they make wider.
    """
    depends = False
    for _, name, types in obj.used_tags():
        if name not in obj.seen or name in obj.known_tags:
            continue
        value, pictures = obj.seen[name], {}
        for kind in (each for each in TagDataType if each in types.types):
            if held_problem(value, {kind}) is None:
                tried = replace(obj, known_tags={**obj.known_tags, name: Tag(name, kind)})
                tried.draw(canvas := Canvas(micro=micro), state)
                text = _DIGITS.sub(_number_only, "".join(canvas.out))
                text = re.sub(r' textLength="[^"]*"|(?<=>) +', "", text)
                pictures.setdefault(text, tried)
        obj, depends = next(iter(pictures.values()), obj), depends or len(pictures) > 1
    return obj, depends


def popup_svg(
    below: Screen, window: ShowPopupWindow, screen: Screen, size: PanelSize, **options: Any
) -> str:
    """Return the picture of *screen* in its *window* over the screen *below*, which is paler."""
    rect, edge = window.rect, WINDOW_EDGE
    inside = replace(size, width=rect.width - 2 * edge, height=rect.height - 2 * edge)
    place = f'<svg x="{rect.x + edge}" y="{rect.y + edge}" '
    return "\n".join(
        [
            to_svg(below, size, **options).removesuffix("</svg>\n").rstrip(),
            f'<rect width="{size.width}" height="{size.height}" fill="#ffffff" fill-opacity="0.6"/>',
            to_svg(screen, inside, **options).replace("<svg ", place, 1).rstrip(),
            stroke_element(_box(window), hex_color(window.frame_color or 0)),
            "</svg>\n",
        ]
    )


def to_svg(
    screen: Screen,
    size: PanelSize,
    *,
    state: str = "off",
    values: Mapping[str, Any] | None = None,
) -> str:
    """Return an approximate picture of *screen* on a panel of *size* as SVG.

    The picture shows the layout, the texts and the colors. The editor and the panel draw some
    pixels differently. *state* is ``off`` or ``on``, and it chooses the texts and the
    colors of the buttons and the lamps. *values* has the values of tags by their names, as
    `hmi.save_preview` passes them. An object that they hide is not in the picture.

    An object gets a magenta dashed outline on top of all objects if it has a setting that the
    preview does not draw and that may change the look. The `<title>` of the object names the
    settings. The preview draws the texts, the colors, the fonts, the alignment, the label, the
    digits and the frames, and the fill effects of buttons, lamps, texts, numbers and labels. Of a frame or
    a fill effect, some pixels can have another shade than on the panel. For a C-more Micro, it draws the
    five frames that `write_micro` writes.
    These settings have no mark, because they do not change the look: the name, the description,
    the tags, the action, the screen that a button shows, the delays, the sound, the password, the
    lock, the keypad, the range, scaling, focus, notification and the style of a numeric entry. The
    screen that a button shows includes GOTOSCREEN and SCREENNAME in `extra`. `write_ea9` refuses
    those two. `StyledObject.NO_LOOK` of each type has the complete list. Every other setting that
    an object has is marked, also if its value is 0. Examples are:

    - blinking or interlock
    - a fill effect that the picture does not show, such as that of a slider or of a text without a back color
    - `visibility.enabled` without a tag, or with a part of the condition that no field can hold
    - DATATYPE, a decimal point that comes from a tag, or on a CM5 `justify` without a value of the tag
    - the frame of a static text without a back color, or of a picture that shows one of several files
    - DISPLAYFRAME on an object with no frame type
    - a value in `extra` that the field cannot hold, such as a font number that was not in
      the font map

    If *values* has no value for the tag of its condition, an object is drawn as if the condition is true.
    The `<title>` names the condition, such as "Shown while Step >= 3." If the values do not say which objects of a
    `stack` show, only the last one in the code is drawn, because it shows if no other condition is true. It
    has a dotted blue outline, and the `<title>` says how many objects the picture leaves out.

    A `ShowPopupWindow` is not drawn. `hmi.save_preview` draws each popup in its place, with the screen
    below it.

    Other marks:

    - An object with a value has the magenta outline if pycmore does not know how C-more shows that value, or if
      nobody knows the data type of the tag and the picture depends on it. It also has one if its look depends
      on several tags, such as that of `visible=`, and *values* has only some of them. The `<title>` says why.
    - A slider, a bar or a gauge has the magenta outline too if its numbers depend on the data type
      of its tag, or if the numbers of its scale reach outside it. The `<title>` says which.
    - An object with a label on an EA9 panel has the magenta outline too if it is so small for its frame that its
      middle can be gray. The picture shows the color of its state.
    - A `RawObject` is an outline with its type and name. A group does not show its children.
    - A static text with no text, no background and no frame is an outline.
    - An object that extends past the right or the lower edge of the panel is drawn in full. The area
      around the panel is then gray, and a dashed line on top of all objects shows the edge.
    - C-more cuts off what is left of the panel or above it, and so does the picture. An object that lies
      wholly left of the panel or above it is a small outline at the nearest edge, with its type and name.
    - The preview breaks a long text where C-more does, at a space or in a word that is too wide.
      A label stays on its lines. A red dashed rectangle marks a text or a label that C-more does
      not show whole, and a word that it breaks. The picture shows all of it.
    - The picture shows one state and the first language, and not every object of a `stack`. If C-more does not
      show a text whole in another state or language, or in another object of the stack, the red dashed
      rectangle is around the object. The `<title>` names the text, and the state or the language.
    - The functions of `pycmore.ea9.build` give a warning about a text for each object that has a red
      rectangle here, and for no other object. If the middle of the object can be gray, they warn about that instead.
    - `Message`, `Text` and the names on the buttons of a static screen list are examples, because the
      preview does not know the texts that C-more shows there. They get a red rectangle only if there is
      no room for one line.
    - A gray dashed rectangle at the right of an alarm list means that more columns are out of view.
    - The red rectangle also marks a number that is too wide or too tall. C-more 9.03 breaks such a
      number into two lines, and the second line can be cut off.

    A picture is inside the SVG as a PNG. Without a value, a `MultiStateBitmap` shows the picture of its
    lowest value, also if *state* is ``on``. C-more's editor shows the picture of the value 0, or nothing if there
    is none.

    These have no mark:

    - A thumbwheel without a value and without a number of wheels shows 5. For a tag of the type BCD_int_16, C-more
      shows 4. The `<title>` says so.
    - The picture shows the first of the nine languages of a text. The `<title>` says so if
      another language has a text of its own. A text that the editor puts there itself, such as
      `On` or `STATIC TEXT`, does not count.
    - A color, a font or a frame that is None is a guess: black text, a light gray button,
      lamp and label, a white numeric entry or display, no background for a static text, Arial 12
      and a thin border. The white behind all objects is also a guess. A screen of
      `pycmore.ea9.build` sets these on each object. For a C-more Micro, it is no guess: the picture has the
      defaults of EA1-PGM and the background color of the screen.
    - For a C-more Micro, the picture shows ``simple`` as the simple frame of EA9. EA1-PGM draws it
      differently, and it can take a few pixels more. The size of the letters is that of C-more 9.03. So a
      number without a red mark can still be too high or too wide for EA1-PGM. The functions of
      `pycmore.ea9.build` and `write_micro` check that.
    - A screen list shows "Screen 3" in place of the name of screen 3. All its buttons look as if
      another screen is open.
    - A switch is a simple drawing of the picture that C-more shows. It points at the same text.
    - Without a value in *values*, a number shows digits, such as 1234. If `total_digits` is None and
      the call knew the data type, the number has the most digits of that type. The call knows it from a
      `Tag` or from ``Panel(tags=...)``. Otherwise the number has 4 digits, or `fractional_digits` if that
      is larger. The `<title>` then says so. How the editor writes a number with no digit before the point
      is an assumption.

    Raises:
        TypeError: *screen* is not a screen from `hmi.screens` or from a reader, or *size* is not a `PanelSize`.
        ValueError: *state* is not ``off`` or ``on``, or a side of *size* is not at least 1. Or a lamp has a
            drawing of C-more Micro, and `pycmore.toml` sets a folder without that program.
    """
    if not isinstance(screen, Screen):
        raise TypeError(f"Pass a screen such as hmi.screens[0], not {screen!r}.")
    if not isinstance(size, PanelSize):
        raise TypeError(f"Pass size as a PanelSize, not {type(size).__name__}.")
    if not all(type(side) is int and side >= 1 for side in (size.width, size.height)):
        raise ValueError(
            f"The size {shown(size.width)} x {shown(size.height)} must be at least 1 x 1."
        )
    if state not in ("off", "on"):
        raise ValueError(f"state is {shown(state)}. Pass 'off' or 'on'.")
    check_settings([screen])

    page = background(screen.settings) if size.micro else None
    micro = size.micro
    if micro:
        # `read_micro` gives None for a setting that has its default.
        objects = (
            with_fields(obj, micro_defaults(obj)) if isinstance(obj, StyledObject) else obj
            for obj in screen.objects
        )
        screen = replace(screen, objects=tuple(objects))
    if size.ea9 or not size.exponents:
        # A reader does not set these on its objects.
        on_panel: Any = {"ea9": size.ea9, "exponents": size.exponents}
        objects = (
            replace(obj, **on_panel) if isinstance(obj, StyledObject) else obj
            for obj in screen.objects
        )
        screen = replace(screen, objects=tuple(objects))
    if values:
        screen = replace(screen, objects=tuple(_with_values(screen.objects, values)))
    if state == "on":
        screen = replace(screen, objects=tuple(_in_state_on(screen.objects)))
    panel, ea9 = Box(0, 0, size.width, size.height), size.ea9
    boxes = [
        _raw(obj.record)[0] if isinstance(obj, RawObject) else _box(obj) for obj in screen.objects
    ]
    right = max([panel.right, *(box.right for box in boxes)])
    bottom = max([panel.bottom, *(box.bottom for box in boxes)])
    extends = (right, bottom) != (panel.right, panel.bottom)
    if extends:
        # From here, *size* is that of the picture.
        size = PanelSize(right + _AROUND, bottom + _AROUND)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size.width}" height="{size.height}" '
        f'viewBox="0 0 {size.width} {size.height}" xml:space="preserve">',
    ]
    if extends:
        out.append(rect_element(Box(0, 0, size.width, size.height), "#c0c0c0"))
    out.append(rect_element(panel, "#ffffff" if page is None else hex_color(page)))
    marks: list[str] = []
    taken: list[Box] = []  # The names on the marks.
    asked = state
    for obj in screen.objects:
        if isinstance(obj, StyledObject):
            state, usual = obj.value_state(asked), replace(obj, seen={}) if obj.seen else obj
        if isinstance(obj, StyledObject) and obj.in_stack:
            flaws = ["".join(flaw) for flaw in usual.text_flaws(state, micro=micro)]
            if flaws and not _outside(box := _box(obj), size):
                what = f"{type(obj).__name__} {obj.name}. {' '.join(flaws)}"
                out.append(f"<g><title>{clean(what)}</title></g>")
                marks.append(stroke_element(box, *_CUT))
            continue
        if isinstance(obj, RawObject):
            box, what = _raw(obj.record)
            out.append(f"<g><title>{clean(what)}</title></g>")
            if _outside(box, size):
                marks += _edge_mark(what, box, size, taken)
            else:
                marks += [_outline(box), _name_mark(what, box, size, taken)]
            continue
        box = _box(obj)
        what = f"{type(obj).__name__} {obj.name}"
        notes = []
        obj, depends = _with_type(obj, state, micro)
        if condition := _condition(obj):
            notes.append(f"Shown while {condition}.")
        shown_while = len(notes)
        face = obj.face(state)
        if differences := _differences(obj, face, state, micro):
            notes.append(f"Not shown: {', '.join(differences)}.")
        if guess := obj.guess():
            notes.append(guess)
        if ea9 and obj.can_be_gray():
            notes.append(
                "Its middle can be gray on the panel, because it is too small for its frame."
            )
        if depends:
            notes.append(
                "C-more shows this value differently for each data type. Pass Panel(tags=...)."
            )
        needed = dict.fromkeys([*obj.look_tags(), *([obj.visibility.tag] if condition else [])])
        missing = [repr(tag) for tag in needed if tag not in obj.seen]
        if missing and len(missing) < len(needed):
            notes.append(f"values= has no value for {word_list(missing)}.")
        # With a value, C-more can show nothing too.
        if _nothing_to_show(obj, face) and not any(tag in obj.seen for tag in obj.look_tags()):
            notes.append("Nothing to show.")
        outlined = len(notes) > shown_while
        if obj.above:
            notes.append(
                f"The picture leaves out {obj.above} of the objects in this stack, because values= does not "
                "say whether they show."
                if values
                else f"This is a stack of {obj.above + 1} objects. The picture shows only the last one in "
                "your code."
            )
            marks.append(stroke_element(box, *_STACK))
        if remark := obj.remark():
            notes.append(remark)
        if _languages_differ(obj, face):
            notes.append("The other languages differ from the first.")
        outside = _outside(box, size)
        hidden = [start + flaw for start, flaw in usual.text_flaws(state, micro=micro) if start]
        notes += hidden
        title = f"{what}. {' '.join(notes)}" if notes else what
        out.append(f"<g><title>{clean(title)}</title>")
        # An object outside the panel has its edge mark, and no mark for its texts.
        obj.draw(Canvas(out, [] if outside else marks, micro, ea9=ea9), state)
        out.append("</g>")
        if outside:
            marks += _edge_mark(what, box, size, taken)
            continue
        if outlined:
            marks.append(_outline(box))
        if hidden:
            marks.append(stroke_element(box, *_CUT))
    out += marks
    if extends:
        # Dark dashes on a light line can be seen on every color.
        out.append(stroke_element(panel, "#ffffff", ' stroke-width="2"'))
        out.append(stroke_element(panel, "#000000", ' stroke-width="2" stroke-dasharray="6 6"'))
    out.append("</svg>")
    return "\n".join(out) + "\n"
