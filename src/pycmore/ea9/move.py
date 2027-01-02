"""Move the screens that `read_micro` read to a CM5 or an EA9 panel, so that `write_ea9` can write them."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from fractions import Fraction
from typing import Any, Literal

from .._common import OPT_OUT
from ..messages import Message, check_message_limits
from ..tags import ETHERNET_KINDS, KINDS, Device, Tag, TagDataType, _unique_tags
from ._checks import one_project
from ._draw import PAD, Canvas, fit_text, size_flaws, text_lines, text_room
from ._drawings import check_settings
from ._fonts import EA9_FONTS, LAST_SIZE, Font, FontName
from ._micro import (
    _DATATYPE,
    BLANK_COLOR,
    _other_target,
    background,
    blinks,
    data_type_property,
    is_effect,
    micro_defaults,
    page_settings,
)
from ._micro_messages import MicroMessage
from ._object import Caption, ProjectContents, StyledObject, get_field, held, with_fields
from ._panel_manager import EA9_NAMES, EA9_STYLES
from ._panels import CM5_PANELS, EA9_PANELS, RHMI_SIZES, PanelSize
from ._passwords import PasswordGroups
from ._records import Property
from ._rect import Rect
from ._schema import LANGUAGES, FontRef, Frame
from ._sizes import SMALLEST as READABLE
from ._values import shown, some_of
from .build import _BLANK, _PAGE_NAME, _free_name, with_free_names
from .kinds.numbers import Pointed
from .kinds.shapes import RectangleStyle
from .kinds.texts import StaticText
from .micro import Loss, ScreenProject, _without_refusals, of_project, refusals
from .objects import RawObject, Screen, ScreenObject
from .project import _count_uses, _object_problems

__all__ = ["MoveError", "move_screens"]

# The fields that only change the look, by the last part of the path, and InnerLine. `is_effect` names the fill
# effects. Every other field can change what the object does.
_LOOK = {"frame", "text_color", "back_color", "font", "alignment", "position"}
_LOOK |= {"text_blink", "back_blink", "justify", "line_width", "line_color", "line_style", "corner"}
_LOOK |= {"stretch", "keep_ratio", "transparent_color"}
_LOOK |= {
    "sides",
    "ellipse",
    "on_color",
    "off_color",
    "angle",
    "transparent",
    "locked",
    "INNERLINE",
}
# The smallest font in points that a text gets so that it fits.
_SMALLEST = 6


class MoveError(ValueError):
    """Raised by `move_screens` if an object or a function would be lost. `losses` has them."""

    def __init__(self, losses: Iterable[Loss]) -> None:
        self.losses = tuple(losses)
        advice = "Pass allow_loss=True to move the rest, and read losses then."
        super().__init__("\n".join([f"These would be lost. {advice}", *map(str, self.losses)]))


def move_screens(
    project: ScreenProject,
    panel: PanelSize,
    *,
    fit: Literal["keep", "stretch"] = "keep",
    fonts: Mapping[str, str] | None = None,
    tags: Mapping[str, Tag] | Iterable[Tag] | None = None,
    allow_loss: bool = False,
) -> ScreenProject:
    """Return the screens and the tags of *project*, from `read_micro`, for *panel*.

    `write_ea9` accepts the result. *panel* is a CM5 or an EA9 panel, such as `PANEL_7IN`,
    ``PANEL_7IN.portrait`` or `PANEL_EA9_10IN`. *project* must be for a color panel of the EA3 series that is
    turned the same way.

    Everything changes its size by one factor. The screen is in the middle of the panel, and the rest has the
    page color. With ``fit="stretch"``, the screen fills the panel, and a circle can become an ellipse. If a
    number or a text does not fit in every language, its font gets smaller. A font that EA9 and CM5 panels do not
    have becomes Arial. ``fonts={"Calibri": "Tahoma"}`` chooses another one. On a panel with fewer pixels than
    the old one, such as `PANEL_EA9_6IN`, texts can become too small to read. `losses` then has a note for each
    screen with a text below 12 points.

    Each tag keeps its PLC and its address, and `losses` has a note for each PLC. A CLICK on the serial port stays
    there. For another connection, pass your own *tags*, such as
    ``[Device("click", ip="192.0.2.10").tag("RUN", "C1")]``. They replace all tags of the PLCs by name, and internal
    tags stay. For a PLC that is no CLICK, Productivity or Do-more, `write_ea9` needs a CM5 project with the same
    tags as `workspace`.

    An object is lost if *tags* makes its internal tag a tag of a PLC, or the reverse. It is also lost if the tag
    has another kind of number, such as a float, or 16 bits instead of 32.

    `messages` of the result has the messages of *project* that C-more 9.03 accepts. A message with a number
    below 1 or above 999, or with a text of more than 200 characters, is lost.

    A screen keeps the password groups that can open it. The passwords of the groups stay in the old project. Set them
    in C-more after the import.

    Nothing blinked on a C-more Micro, so the result has no blinking text or background. `losses` has one note with the
    names of these objects.

    `losses` of the result lists what differs from *project*. A `Loss` with `note` is a changed look, or
    something to set or check in C-more. Any other `Loss` is a lost object or function. `move_screens` returns
    such a loss only with ``allow_loss=True``. Otherwise it raises `MoveError`. An object that could then do
    something else than before is left out.

    Raises:
        MoveError: An object or a function would be lost. The message has a line for each.
        ValueError: An argument is not valid, *tags* lacks a tag that a screen uses, a screen is for
            another panel than *project*, or only one of the two panels is in portrait. Or *project* and *tags*
            have parts of two old projects. Or a lamp has a
            drawing of C-more Micro, and `pycmore.toml` sets a folder without that program.
    """
    old = project.panel
    if not old.micro:
        raise ValueError(
            "Pass what read_micro returned. A project from read_ea9 needs no move, because write_ea9 accepts its "
            "screens as they are."
        )
    if project.model is None:
        needed = "Pass what read_micro returned for an EA3-T4CL, EA3-T6CL, EA3-T8CL or EA3-T10CL"
        raise ValueError(f"{needed}. This one is for another panel, {old.width} x {old.height}.")
    for screen in project.screens:
        size = screen.panel
        if size and (size.width, size.height, size.micro) != (old.width, old.height, old.micro):
            raise ValueError(
                f"Screen {screen.number} is for a panel of {size.width} x {size.height} pixels, and the project "
                f"is for one of {old.width} x {old.height}. Move the screens of each project on their own."
            )
    sizes = {(size.width, size.height) for size in (*CM5_PANELS, *EA9_PANELS.values())}
    sizes |= set(RHMI_SIZES)
    if (
        not isinstance(panel, PanelSize)
        or panel.micro
        or not {(panel.width, panel.height), (panel.height, panel.width)} & sizes
    ):
        raise ValueError(f"panel is {shown(panel)}. Pass a CM5 or an EA9 panel, such as PANEL_7IN.")
    ways = ["portrait" if size.height > size.width else "landscape" for size in (old, panel)]
    if ways[0] != ways[1]:
        advice = "PANEL_7IN.portrait" if ways[0] == "portrait" else "PANEL_7IN"
        raise ValueError(
            f"The screens are {ways[0]}, and the panel is {ways[1]}. The moved screens would be small or out "
            f"of shape. Pass a panel such as {advice}, or build new screens with pycmore.screens."
        )
    if fit not in ("keep", "stretch"):
        raise ValueError(f"fit is {shown(fit)}. Pass 'keep' or 'stretch'.")
    for name in (fonts or {}).values():
        if name not in EA9_FONTS.text:
            raise ValueError(f"fonts has {shown(name)}. Use one of {', '.join(EA9_FONTS.text)}.")
    given = None if tags is None else _unique_tags(tags)
    source = one_project(project.screens, [*project.tags.values(), *(given or {}).values()])
    new_tags = _move_tags(project, given)
    check_settings(project.screens)
    mover = _Mover(project, panel, fit, fonts or {}, new_tags)
    mover.about_project()
    screens = tuple(mover.screen(screen) for screen in project.screens)
    mover.about_blinks()
    errors = [loss for loss in mover.losses if not loss.note]
    if errors and not allow_loss:
        raise MoveError(errors)
    losses = (*errors, *(loss for loss in mover.losses if loss.note))
    screens = of_project(screens, source)
    return ScreenProject(
        panel, screens, new_tags, losses, messages=mover.messages, alarms=project.alarms
    )


def _move_tags(project: ScreenProject, given: dict[str, Tag] | None) -> dict[str, Tag]:
    """Return the tags for the new project. *given* is the argument `tags` of `move_screens`."""
    if given is None:
        return project.tags
    internal = {name: tag for name, tag in project.tags.items() if tag.is_internal}
    used = [n for n in _count_uses(project.screens) if n in project.tags.keys() - internal.keys()]
    if lacking := ", ".join(name for name in used if name not in given):
        raise ValueError(f"The screens use {lacking}, and tags= lacks them. Case counts.")
    return internal | given


def _about_plc(plc: Device) -> str:
    """Return what the user has to do about *plc* in the new project."""
    if plc.kind not in KINDS:
        return (
            "pycmore copies the tags of this PLC only from a CM5 project that has them. Make them there in C-more, "
            "run pycmore pull, and pass its folder as workspace to write_ea9."
        )
    lacks = " It has no IP address." if plc.kind in ETHERNET_KINDS and plc.ip is None else ""
    return f"It is {plc} in the new file.{lacks} Check its other settings in C-more."


def _check_on_cm5(message: MicroMessage) -> None:
    """Raise `ValueError` if C-more 9.03 refuses the number or the length of the text of *message*."""
    check_message_limits(Message(message.number, (message.text,)))


class _Mover:
    """Moves the objects of *old* to *panel*, and collects the losses."""

    def __init__(
        self, old: ScreenProject, panel: PanelSize, fit: str, fonts: Mapping, tags: dict[str, Tag]
    ) -> None:
        self.old, self.panel, self.fonts = old, panel, fonts
        self.across = Fraction(panel.width, old.panel.width)
        self.down = Fraction(panel.height, old.panel.height)
        self.factor = min(self.across, self.down)
        if fit == "keep":
            self.across = self.down = self.factor
        numbers = {screen.number for screen in old.screens}
        self.contents = ProjectContents(tags, numbers, panel=panel)
        self.messages: dict[int, MicroMessage] = {}
        self.losses: list[Loss] = []
        # Why an object with this tag would do something else.
        self.changed: dict[str, str] = {}
        # The names of the objects with a blink that the C-more Micro did not show.
        self.still: list[str] = []

    def _loser(self, *what: Any) -> Callable:
        """Return a function that adds a loss of *what*: the screen, the kind and the name."""
        return lambda *why, **more: self.losses.append(Loss(*what, *why, **more))

    def _shows_floats(self) -> bool:
        """Return whether an object shows the number of a Floating_PT_32 tag."""
        tags = self.contents.tags
        return any(
            isinstance(obj, Pointed)
            and obj.shows_number()
            and any(
                name in tags and tags[name].data_type == TagDataType.FLOATING_PT_32
                for _, name, _ in obj.used_tags()
            )
            for screen in self.old.screens
            for obj in screen.objects
        )

    def about_project(self) -> None:
        """Add the losses that belong to no screen, and compare the tags."""
        lose, old, tags = self._loser(None), self.old.tags, self.contents.tags
        if messages := self.old.messages:
            reason = (
                f"write_ea9 writes no messages. The old project has {len(messages)}. Those that C-more accepts are in "
                "`messages` of the result. Add them to the Message Database in C-more, or a text_lookup "
                "shows an error text."
            )
            lose("Messages", None, reason, note=True)
            # `losses` of the old project says what a C-more Micro refuses, and a CM5 allows more.
            for message in messages.values():
                try:
                    _check_on_cm5(message)
                except ValueError as err:
                    reason = (
                        str(err).removeprefix(f"Message {message.number}: ").removesuffix(OPT_OUT)
                    )
                    lose("Message", str(message.number), reason.rstrip())
                else:
                    self.messages[message.number] = message
        if alarms := self.old.alarms:
            reason = (
                f"write_ea9 writes no alarms. The old project has {len(alarms)}. They are in `alarms` of the "
                "result. Write an Event for each with write_events_xls, and import the file in the Event "
                "Manager of C-more. For a beep, use write_events_all_xls, and add a SoundAction() to the Event. "
                "The color of the backlight and the LED stay behind. Nobody has tested such a file in the EA9 editor."
            )
            lose("Alarms", None, reason, note=True)
        supplied = tags.keys() - old.keys()
        for loss in self.old.losses:
            if loss.kind == "Message" and loss.setting is None:
                continue  # The loop above judges the message for a CM5.
            if loss.kind in ("Table", "Message") or (
                loss.kind == "Tag" and loss.name not in supplied
            ):
                self.losses.append(loss)
            elif loss.kind == "Alarm" and loss.setting is not None:
                self.losses.append(replace(loss, note=True))
            elif loss.kind == "Panel Manager":
                if name := EA9_NAMES.get(str(loss.setting)):
                    reason = "That is the setting of the old project. Set it in the new one too."
                    if isinstance(loss.value, str) and loss.value not in EA9_STYLES:
                        reason = "That is the style of the old project. The new one has no such style, so choose another."
                    self.losses.append(replace(loss, reason=reason, setting=name))
            elif loss.kind in ("Section", "Alarms"):
                reason = "A part that pycmore cannot read does not move. A function may be missing."
                self.losses.append(replace(loss, reason=reason, note=True))
        for name in sorted(_count_uses(self.old.screens).keys() & old.keys() & tags.keys()):
            pair = old[name], tags[name]
            was, now = (f"{'internal' if t.is_internal else 'PLC'}, {t.data_type}" for t in pair)
            reason = f"Tag {name!r} was {was}. In tags=, it is {now}."
            # 32 bits hold each number of the same type with 16 bits, but not the reverse.
            if now == was.replace("_16", "_32") != was:
                lose("Tag", name, reason, note=True)
            elif now != was:
                self.changed[name] = reason
        if missing := ", ".join(name for name in old if name not in tags):
            lose("Tags", None, f"tags= lacks tags that no moved object uses: {missing}.", note=True)
        for plc in dict.fromkeys(tag.device for tag in tags.values() if tag.device):
            lose("PLC", plc.name, _about_plc(plc), note=True)
        reason = "Frames look different in C-more 9.03 and in the EA9 editor. A number is in the middle of its object."
        lose("Look", None, reason, note=True)
        if self.contents.exponents and self._shows_floats():
            reason = (
                "A C-more Micro never shows an exponent. C-more shows a very small or a very large Floating_PT_32 "
                "number with one, such as 1e+04, unless you check Disable Exponent Notation in the Panel Manager."
            )
            lose("Numbers", None, reason, note=True)
        if self.factor < 1:
            reason = f"Everything gets smaller, to {float(self.factor):.0%} of its size."
            lose("Panel", None, reason, note=True)

    def about_blinks(self) -> None:
        """Add one note about all moved objects with a blink."""
        if self.still:
            names = some_of([shown(name) for name in dict.fromkeys(self.still)])
            reason = f"Nothing blinked on the C-more Micro, so the blink of {names} is off."
            self._loser(None)("Look", None, reason, note=True)

    def screen(self, screen: Screen) -> Screen:
        """Return *screen* for the new panel."""
        lose = self._loser(screen.number, "Screen", screen.title)
        found = [loss for loss in self.old.losses if loss.screen == screen.number]
        self.losses += [replace(loss, note=True) for loss in found if loss.kind == "Group"]
        if any(loss.kind == "Controls" for loss in found):
            lose("The Tab Index of its objects does not move.", note=True)
        blank = page_settings(BLANK_COLOR)
        settings = screen.settings or blank
        if number := int.from_bytes(settings[2:4], "little"):
            lose(f"Screen {number} is its background screen. The objects of that one do not show.")
        # Byte 1 is the page color, and byte 5 counts the numeric entries.
        if any(settings[n] != blank[n] for n in (4, *range(6, len(blank)))):
            lose("It has a setting that pycmore cannot read. It may be a password.")
        if (color := background(settings)) is None:
            color = 15
            lose("pycmore cannot read its page color. It is white.", note=True)

        taken: set[str] = set()
        moved: list[tuple[StyledObject, ...]] = []
        for obj in screen.objects:
            if isinstance(obj, RawObject):
                kind = obj.record.type_name.removeprefix("Tx")
                self._loser(screen.number, kind, obj.name)("pycmore cannot move this object.")
                continue
            lose = self._loser(screen.number, type(obj).__name__, obj.name)
            if parts := self._object(obj, lose):
                name = _free_name(parts[0].name, taken)
                if name != parts[0].name:
                    lose(f"Another object has the same name. This one is {name!r}.", note=True)
                moved.append((replace(parts[0], name=name), *parts[1:]))
        objects = [obj for parts in moved for obj in with_free_names(parts, taken)]
        self._note_small_texts(objects, self._loser(screen.number, "Screen", screen.title))
        content = Caption(_BLANK, text_color=0, back_color=color, font=Font(FontName.ARIAL, 10))
        whole = Rect(0, 0, self.panel.width, self.panel.height)
        page = StaticText(_free_name(_PAGE_NAME, taken), whole, frame=Frame.NONE, content=content)
        groups = PasswordGroups.of(settings)
        return replace(
            screen,
            objects=(page, *objects),
            head=None,
            settings=page_settings(BLANK_COLOR, groups) if groups else None,
            panel=self.panel,
        )

    def _note_small_texts(self, objects: Iterable[ScreenObject], lose: Callable) -> None:
        """Add a note if the smaller panel gives *objects* of one screen a font below `READABLE`."""
        if self.factor >= 1:
            return
        found = {
            obj.name: min(sizes)
            for obj in objects
            if isinstance(obj, StyledObject) and (sizes := _shown_sizes(obj))
        }
        small = {name: size for name, size in found.items() if size < READABLE}
        if small:
            name = min(small, key=small.__getitem__)
            reason = (
                f"{len(small)} of its objects {'has' if len(small) == 1 else 'have'} a text below {READABLE} "
                f"points. The smallest is that of {name!r}, with {small[name]} points. An operator may not be able "
                "to read it. Pass a panel with more pixels, or build the screen again with pycmore.screens."
            )
            lose(reason, note=True)

    def _object(self, obj: StyledObject, lose: Callable) -> tuple[StyledObject, ...] | None:
        """Return *obj* for the new panel as its `parts`, or None if it cannot move."""
        targets = (_other_target(item) for item in obj.extra) if hasattr(obj, "screen") else ()
        if target := next(filter(None, targets), None):
            return lose(f"{target} pycmore cannot move such a button.")
        if why := next((self.changed[n] for _, n, _ in obj.used_tags() if n in self.changed), None):
            return lose(f"{why} The object would do something else.")

        # EA1-PGM leaves out the number of an unsigned tag, which is 1.
        natural = data_type_property(obj, self.old.tags) or Property(_DATATYPE, 1)
        paths = {prop.id: prop.path for prop in obj.SETTINGS}
        if still := blinks(obj):
            obj = with_fields(obj, dict.fromkeys(still, False))
        # The object does the same without these, so it still moves.
        only = {path: obj.MICRO_ONLY[key] for key, path in paths.items() if key in obj.MICRO_ONLY}
        for path, reason in only.items():
            if (value := get_field(obj, path)) not in (None, False):
                lose(reason, path, value)
        obj = with_fields(obj, dict.fromkeys(only))
        whole = replace(obj, extra=(), unread=(), micro=False)
        # The value of each setting that cannot move, and why.
        cannot = "pycmore cannot move it."
        refused = [*refusals(whole)]
        if why := next((r.reason for r in refused if r.path is None), None):
            return lose(f"{cannot} {why}")
        faults = {r.path or "": (r.value, cannot) for r in refused}
        fields = {path: get_field(obj, path) for path in paths.values()}
        unused, explained = set(), set()
        for setting, value, why, has, no_effect in obj.unread:
            if setting in only:
                continue
            # If the field has another value than `read_micro` gave it, the user has chosen that value.
            if has in obj.extra if isinstance(has, Property) else held(obj, setting) == has:
                faults[setting] = value, why
                if isinstance(has, Property):
                    explained.add(setting)
                if no_effect:
                    unused.add(setting)
        for item in obj.extra:
            path = paths.get(item.id) or obj.setting_name(item.id) or f"{item.id:#06x}"
            if item != natural:
                if (reason := obj.MICRO_ONLY.get(item.id)) is not None:
                    lose(reason, path, item.value)
                    continue
                faults.setdefault(path, (item.value, cannot))
        effects = {prop.path for prop in obj.SETTINGS if is_effect(prop.rule)}
        functions = [
            path
            for path in faults
            if path.rpartition(".")[2] not in _LOOK and path not in {*effects, *unused}
        ]
        for path in functions:
            value, why = faults[path]
            if path not in explained:
                why = f"{cannot} The object could do something else without it."
            lose(why, path, value)
        if functions:
            return None

        new = _without_refusals(whole, fitted=False)
        assert new is not None  # The types that `read_micro` reads are in `TYPES`.
        if "frame" in faults:
            new = replace(new, frame=Frame.THREE_D_1)
        new, changes = with_fields(new, micro_defaults(new)).moved_to_cm5(self.contents)
        left, top = max(obj.rect.x, 0), max(obj.rect.y, 0)
        width = min(obj.rect.right, self.old.panel.width) - left
        height = min(obj.rect.bottom, self.old.panel.height) - top
        if min(width, height) < 1:
            return lose("It is outside the old panel, so nobody sees it. It stays out.", note=True)
        if (inside := Rect(left, top, width, height)) != obj.rect:
            lose("It reaches past the edge of the old panel. It ends at that edge.", note=True)
        new = self._sized(new, inside, lose)
        parts = new.parts()
        found = [each for part in parts for each in _object_problems(part, self.contents)]
        problems = list(dict.fromkeys(found))
        if hasattr(new, "value") and not self._fits(new, new, "value.font"):
            what = "The text of its tag does" if new.cuts_text(self.contents) else "Its digits do"
            problems.append(f"{what} not fit in it, not even with the smallest font.")
        if problems:
            return lose(" ".join(problems))
        for path, value, why in changes:
            lose(why, path, value, note=True)
        for path, (value, why) in faults.items():
            has = get_field(new, path) if path in fields else None
            has = f"{has.name} {has.size}" if isinstance(has, Font) else shown(has)
            has = f"The object has {has}."
            says = path in fields and path not in unused and has not in why
            lose(why + f" {has}" * says, path, value, note=True)
        if flaw := new.moved_flaw():
            lose(flaw, note=True)
        for flaw in new.wrong_shows(self.contents):
            lose(f"It {flaw}", note=True)
        if parts != (new,):
            text = ", and a text for its label" if len(parts) > 1 else ""
            reason = f"A CM5 has no such object. A picture takes its place{text}."
            lose(reason, note=True)
            if warning := new.size_warning(new.rect, touch=0):
                lose(warning, note=True)
        if still:
            self.still.append(obj.name)
        return parts

    def _sized(self, obj: StyledObject, old: Rect, lose: Callable) -> StyledObject:
        """Return *obj*, which is at *old* on the old panel, with the new place, fonts and lines."""

        def span(start: int, size: int, factor: Fraction, panel: int, new: int) -> tuple[int, int]:
            offset = int(new - panel * factor) // 2
            # The edges move and not the sizes, so that objects that touch still do.
            first, last = (offset + round(at * factor) for at in (start, start + size))
            # A line that is 1 pixel high is level. With 2 pixels, it would slope.
            return first, 1 if size == 1 else max(1, last - first)

        x, width = span(old.x, old.width, self.across, self.old.panel.width, self.panel.width)
        y, height = span(old.y, old.height, self.down, self.old.panel.height, self.panel.height)
        new = replace(obj, rect=Rect(x, y, width, height))
        if (line := getattr(obj, "line_width", None)) is not None:
            new = with_fields(new, {"line_width": min(4, max(1, int(line * self.factor)))})
        if getattr(obj, "object_style", None) is RectangleStyle.ROUNDED:
            new = with_fields(new, {"corner": float(get_field(obj, "corner") * self.factor)})

        paths = [path for path, rule, _ in obj.items() if isinstance(rule, FontRef)]
        labels = [path for path in paths if path.startswith("label")]
        new = wanted = with_fields(new, {path: self._font(get_field(obj, path)) for path in paths})
        # First the label alone, and then all fonts together, so that they keep their proportions.
        for shrink, check in ((labels, labels), (paths, [p for p in paths if p not in labels])):
            was = [get_field(new, path) for path in shrink]
            sizes = dict.fromkeys(tuple(_smaller(f, n) for f in was) for n in range(100, 0, -2))
            tries = (with_fields(new, dict(zip(shrink, each, strict=True))) for each in sizes)
            new = next(
                (t for t in tries if all(self._fits(t, obj, p, strict=True) for p in check)), new
            )
        for path in paths:
            font = get_field(new, path)
            text = "texts" if path == "font" else path.replace(".font", ".text")
            if path == "divisions.font":
                if not self._fits(new, obj, path):
                    reason = "The numbers of its scale have little room on the new panel. Look at it in C-more."
                    lose(reason, note=True)
            elif not path.startswith("value") and not self._fits(new, obj, path):
                reason = "It does not fit on the new panel, also in a small font. C-more cuts it."
                lose(reason, text, get_field(new, text), note=True)
            elif font != get_field(wanted, path):
                reason = f"It needs a smaller font on the new panel, {font.name} {font.size}."
                lose(reason, path, get_field(obj, path), note=True)
        return new.grown(self.across, self.down)

    def _font(self, font: Font) -> Font:
        """Return *font* in the new size, or the one that takes its place."""
        name = self.fonts.get(font.name, font.name)
        if name not in EA9_FONTS.text:
            reason = (
                "EA9 and CM5 panels do not have it. Its texts are in Arial. fonts= chooses another."
            )
            if (loss := Loss(None, "Font", name, reason, note=True)) not in self.losses:
                self.losses.append(loss)
            name = FontName.ARIAL
        return replace(font, name=name, size=min(LAST_SIZE, max(1, int(font.size * self.factor))))

    def _fits(
        self, new: StyledObject, old: StyledObject, path: str, *, strict: bool = False
    ) -> bool:
        """Return True if the number or the text with the font at *path* fits in *new* in every language.

        If *strict*, a text must also fit by some pixels, and it may not have more lines than in *old*. The
        texts of a `TriStateSwitch` may have more lines.
        """
        if path == "font":
            return all(_buttons_fit(each, strict=strict) for _, each in new.languages())
        if path in ("value.font", "divisions.font"):
            texts = {path: value for path, _, value in new.items() if isinstance(value, tuple)}
            count = LANGUAGES if texts else 1
            each = ({key: value[n] for key, value in texts.items()} for n in range(count))
            numbers = (with_fields(new, fields) for fields in each)
            return not new.cuts_text(self.contents) and not any(
                n.size_problem(n.rect, touch=0, project=self.contents) for n in numbers
            )
        group = path.removesuffix(".font")
        texts, label = getattr(new, group).text, getattr(new.shown_label(), "text", None)
        # The lines of the label change the room of the text, so both are in the same language.
        both = [t if isinstance(t, tuple) else (t,) * LANGUAGES for t in (texts, label)]
        pairs = set(zip(*both, strict=True))
        return all(_text_fits(new, old, group, *pair, strict=strict) for pair in pairs)


def _buttons_fit(new: StyledObject, *, strict: bool) -> bool:
    """Return True if each text of *new*, which draws several texts with one font, fits in one language."""
    if (label := new.shown_label()) is not None:
        # The label keeps its height, but its own text does not count here.
        lines = text_lines(label.text, label.font).lines
        new = with_fields(new, {"label.text": "\n".join(" " for _ in lines)})
    canvas = Canvas(strict=strict)
    for state in new.states():
        new.draw(canvas, state)
    return not size_flaws(canvas.flaws)


def _text_fits(
    new: StyledObject, old: StyledObject, group: str, text: Any, label: Any, *, strict: bool
) -> bool:
    """Do the work of `_Mover._fits` for *text* and the text *label* of the label, in one language."""
    caption, groove = getattr(new, group), not new.PRESSABLE
    lines = text_lines(text, caption.font, kerned=not isinstance(new, StaticText))
    if not "".join(lines.lines).strip() or not getattr(caption, "shown", True):
        return True
    labels = [part and replace(part, text=label) for part in (new.shown_label(), old.shown_label())]
    canvas, size, named = Canvas(strict=strict), (new.rect.width, new.rect.height), group == "label"
    # The room of the label is the whole object between the sides of the frame.
    above = None if named else labels[0]
    space = text_room(
        size,
        new.shown_frame(),
        above,
        groove=groove and not named,
        circle=new.is_round() and not named,
        micro=False,
    )
    column, row = caption.alignment % 3, caption.alignment // 3
    room = (
        space[0] - PAD * (strict and column != 1),
        space[1] - PAD * (strict and row != 1),
    )
    # `fit_text` judges a text in a circle more exactly. This call uses no message, so any size will do.
    grow = (lambda *_: size) if new.is_round() and not named else None
    lines, flaw = fit_text(canvas, lines, room, size, breaks=not named, label=named, grow=grow)
    if flaw or named or not strict:
        return flaw is None
    before = text_room(
        (old.rect.width, old.rect.height),
        old.shown_frame(),
        labels[1],
        groove=groove,
        circle=old.is_round(),
        micro=True,
    )
    # The text may not have more lines than in *old*, the object of the Micro.
    was, broken = text_lines(text, getattr(old, group).font).wrapped(before[0], micro=True)
    return broken is not None or len(lines.lines) <= len(was.lines)


def _shown_sizes(obj: StyledObject) -> list[int]:
    """Return the size in points of each font with which *obj* shows a text or a number."""
    sizes = []
    for path, rule, font in obj.items():
        if not isinstance(rule, FontRef) or font is None:
            continue
        group = getattr(obj, path.rpartition(".")[0], None)
        texts = getattr(group, "text", None)
        # The font of a number or of the texts of a selector has no `text` beside it.
        blank = isinstance(texts, str | tuple) and not "".join(texts).strip()
        if not blank and getattr(group, "shown", True) is not False:
            sizes.append(font.size)
    return sizes


def _smaller(font: Font, percent: int) -> Font:
    """Return *font* in *percent* of its size, but not below `_SMALLEST`."""
    return replace(font, size=max(min(_SMALLEST, font.size), font.size * percent // 100))
